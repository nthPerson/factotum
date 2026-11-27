"""The walk engine (the assistant, stage 1, design §5): an ordered list of item keys with one cursor, held on the server in
`walks` / `walk_items`, which the page, the connector, the stdio skill server and Review aloud move alike. Review's pass
is its first KIND (`review_pass.REVIEW`); later stages walk other lists of tasks with the same machinery.

A walk holds the ORDER and WHERE THE OWNER STANDS, never what an item says (every read builds the items from the kind's
`source`) and never what was decided (the tray's `decides` column through the kind's `state`). What is particular to a
kind reaches the engine only through its hooks (`Kind`): the engine imports none of `review_queue`, `review_pass`,
`suggestions`, `recommend` or `lifecycle`, and a hook looks its callee up when it is called, so a patched callee is
reached.

This module holds the kind, the plan of states (`plan`: a pure reading of a walk against its source and the tray), the
reads and the writes. Every read writes nothing and works on a connection with `PRAGMA query_only = ON`. Every write
starts with `db.begin_write(conn)` and reads after it, never commits (the caller does), never calls Claude or the
network, and saves the walk row once, compare-and-set on `rev` (`cursor_rev` rises in the same statement exactly when the
walk's state or the item in front changed)."""
from __future__ import annotations

import json
import math
import sqlite3
import sys
from dataclasses import dataclass, field
from datetime import date
from typing import Callable

from . import definitions, review_decide, tray, views
from .db import begin_write, now_iso, rows

UNDECIDED = ("waiting", "passed")
SETTLED = ("decided", "answered")             # counted as decided for moving and counting
MOVES = ("next", "back", "goto", "first", "continue", "end")
MAX_ITEMS = 500                               # the most items one walk holds
REGROUPS = ("take_out", "one_by_one")         # what a regroup does to a group: changes of the walk, not options
SAID_KEPT = 40                                # what a driver last read out (with the answer each suggested), newest kept

Refused = review_decide.Refused
Gone = review_decide.Gone
Stale = review_decide.Stale

NOT_FOUND = "no walk {id}"                    # a walk asked for by id alone that does not exist
WORDS_NEEDED = ("not_found", "ended", "no_item", "moved_meanwhile", "no_move", "no_decisions")   # what the engine can say
GROUP_WORDS_NEEDED = ("not_group", "not_member")              # for any kind: `register` refuses a kind without one; and these
                                                              # too for a kind with groups


class NoWalk(LookupError):
    """No walk with that id (of that kind). → 404. Its text is the kind's `not_found` words."""


class Ended(Exception):
    """The walk has ended, or (a day-bound kind) is from another day. → 409. Its text is the kind's `ended` words."""


class UnknownKind(LookupError):
    """A walk row whose kind no module registered here (a database written by a newer build, or a kind a test took
    away): it cannot be read."""


@dataclass(frozen=True)
class Groups:
    """How a kind groups alike items: `alike(conn, cfg, source, today)` → {member key: {base, prov}}; `form(cfg)` whether
    new groups are made now; a group holds `min` to `max` members (more split)."""
    alike: Callable[[sqlite3.Connection, dict, dict, date], dict[str, dict]]
    form: Callable[[dict], bool]
    min: int
    max: int


@dataclass(frozen=True)
class Kind:
    """What is particular to one kind of walk. Every callable looks its own callee up when called, and none ever commits
    or rolls back the caller's transaction (the engine never does; a hook that did would break `after_apply`'s savepoints
    and commit or lose the caller's half-done writes)."""
    name: str
    shared: bool                              # one live walk for every device, session_id NULL
    day_bound: bool                           # a write on another day's walk raises Ended; the next begin ends it another_day
                                              #   (shared or a session's)
    arrivals: bool                            # source items the walk does not hold arrive (False: only the keys given at begin)
    ends: tuple[str, ...]                     # what a CALLER may pass to `walk.end` for this kind; the engine's own ends
                                              #   (a begin's replaced / another_day, a move's finished, an Apply's applied) are
                                              #   always written
    drivers: tuple[str, ...]
    words: dict[str, str]                     # every key of WORDS_NEEDED (and GROUP_WORDS_NEEDED with groups): `register` checks
    source: Callable[[sqlite3.Connection, dict, date, dict], dict]   # {"tasks": [entry], "cards": [entry], "followups": [entry]}, each entry with "key"
    state: Callable[[str, dict | None, dict | None, dict, set, set], str]   # (key, stored, entry, deciding, keys, evs)
    place: Callable[[dict, date, dict | None], tuple] | None = None         # arrivals' order; urgent when place(...)[0] == 0
    groups: Groups | None = None
    cap: Callable[[dict], int | None] = lambda cfg: None                     # the checkpoint after this many; None: none
    on_open: Callable[[sqlite3.Connection, dict, date], None] | None = None
    on_arrive: Callable[[sqlite3.Connection, date, list, dict], None] | None = None   # (conn, today, keys, entries)
    stage: Callable[..., tuple[dict, object]] | None = None   # (conn, cfg, today, P, key, option, args, *, from_chat, origin, device)
                                                               #   -> ({keys, removed, said}, what moves_on judges)
    moves_on: Callable[[dict | None, str, object], bool] = lambda entry, key, decision: False
    ends_after_apply: Callable[["Plan"], bool] = lambda P: False
    steps: bool = False                       # a decision that settles an undecided item in front moves on, as Next does
                                              #   (Review); False: only what moves_on says (a list before stepping, a one)
    steps_when: Callable[[dict], bool] | None = None   # a kind that can step (stage 3: a session's list): True while its
                                              #   row steps (its `walks` row), and then a decision moves on as with
                                              #   `steps`; None (Review, a one): never read, and `step` refuses the walk
    moves: Callable[[dict], tuple[str, ...]] = lambda row: MOVES   # the moves the walk takes now (row: its `walks` row); a move
                                              #   not among them is refused in the kind's `no_move` words before any write
    undecide: str | None = None               # the option that puts its item back in front (Review: "undecide"); None: no
                                              #   option does, and every option goes to `stage` alike
    first_in_front: bool = False              # a new walk's first key comes in front whatever its state (a session's list
                                              #   and one: the task heard first is the focus); False: the first undecided
    own: Callable[[sqlite3.Connection, dict], dict] | None = None   # a kind that keeps a record of its own doing (the
                                              #   column `own_json`, for `snapshot`'s `changed`): {task field: the JSON value a
                                              #   tray entry it staged writes, or None for the Apply's own}; None (Review): no
                                              #   record, and its `own_json` stays NULL


KINDS: dict[str, Kind] = {}
# A walk's record of its own doing lives in its own column, `walks.own_json` (never in `drivers_json`, which holds drivers
# only): {item key: {"rows": {tray key: [tray rev, {field: JSON value or None}]}, "applied": [[batch id, [fields]]]}}.


def register(kind: Kind) -> Kind:
    """Makes `kind` readable by its name. The same object again is nothing new; another kind under a name already
    registered is refused (ValueError): two modules must never share a name, or one would read the other's walks. A kind
    whose `words` lack a sentence the engine can say for it (WORDS_NEEDED; GROUP_WORDS_NEEDED too for a kind with groups;
    an empty one counts as missing) is refused (ValueError naming the keys): the engine has no words of its own."""
    need = WORDS_NEEDED + (GROUP_WORDS_NEEDED if kind.groups is not None else ())
    missing = [x for x in need if not (kind.words or {}).get(x)]
    if missing:
        raise ValueError(f"a walk kind named {kind.name!r} has no words for {', '.join(missing)}")
    have = KINDS.get(kind.name)
    if have is not None and have is not kind:
        raise ValueError(f"a walk kind named {kind.name!r} is registered already")
    KINDS[kind.name] = kind
    return kind


def unregister(name: str) -> None:
    """Takes a kind away (for tests)."""
    KINDS.pop(name, None)


def kind_of(row: dict) -> Kind:
    """The registered kind of a walk row; UnknownKind when none is."""
    name = row.get("kind")
    k = KINDS.get(name)
    if k is None:
        raise UnknownKind(f"walk {str(row.get('id'))[:20]} is of kind {str(name)[:40]!r}, which nothing here can read")
    return k


# --- the plan: a pure reading of a walk against its source and the tray ---------------------------------------

@dataclass
class Plan:
    order: list[str]                         # every item, stored and arriving, in `pos` order
    pos: dict[str, float]
    kinds: dict[str, str]
    states: dict[str, str]                   # waiting | passed | decided | answered | gone (§6.2), or a kind's own
    arrivals: list[tuple[str, float, str]]   # (key, pos, kind): source items the walk does not hold yet
    entries: dict[str, dict]                 # the source's entries by key
    state: str                               # the walk's state as it reads now (an end with something undecided is back on an item)
    cursor: str | None
    members: dict[str, list[str]] = field(default_factory=dict)     # a group's members (t:<id>) in order (2d)
    member_of: dict[str, str] = field(default_factory=dict)         # a member's group
    mstates: dict[str, str] = field(default_factory=dict)           # a member's state: waiting | decided | gone
    regrouped: dict[str, list[int]] = field(default_factory=dict)   # a stored group whose members changed: its ids now
    dissolved: dict[str, str | None] = field(default_factory=dict)  # a stored group left with one member (that one), or none
    batch: dict[str, int] = field(default_factory=dict)             # an arrival out of a group that carries its done_batch_id
    alike: dict[str, dict] = field(default_factory=dict)            # groups.alike(): the groupable source tasks' group and provenance

    def undecided(self) -> list[str]:
        return [k for k in self.order if self.states[k] in UNDECIDED]

    def shown(self) -> list[str]:
        return [k for k in self.order if self.states[k] != "gone"]


def item_kind(key: str) -> str:
    """An item's kind by its key: t → task, s → card, g → group."""
    return {"t": "task", "s": "card", "g": "group", "f": "followup"}.get(str(key)[:1], "task")


def trows(tray_entries) -> list[tuple[str, dict, dict]]:
    """The tray's entries as (key, entry, meta), whatever shape each came in."""
    out = []
    for r in tray_entries or []:
        r = list(r) + [None, None]
        out.append((str(r[0]), r[1] if isinstance(r[1], dict) else {}, r[2] if isinstance(r[2], dict) else {}))
    return out


def _ids(text) -> list[int]:
    """The task ids of a `members_json`; [] for none or unreadable."""
    try:
        ids = json.loads(text or "[]")
    except ValueError:
        return []
    return [i for i in ids if type(i) is int] if isinstance(ids, list) else []


def _member_ids(row: dict) -> list[int]:
    return _ids(row.get("members_json"))


def _mstate(m: str, grow: dict | None, entries: dict, deciding: dict) -> str:
    """A group member's state: decided (a tray row decides it, or it left the source after this group's Apply), waiting
    (in the source), else gone."""
    if m in deciding:
        return "decided"
    if m in entries:
        return "waiting"
    return "decided" if grow and grow.get("done_batch_id") else "gone"


def _gstate(ms: list[str], mst: dict, grow: dict | None) -> str:
    """A group's state from its members': gone when every one is, decided when every one left is, else waiting or
    passed (Next left the group, `passes`)."""
    live = [m for m in ms if mst[m] != "gone"]
    if not live:
        return "gone"
    if all(mst[m] in SETTLED for m in live):
        return "decided"
    return "passed" if grow and grow.get("passes") else "waiting"


def _by_due(entries: dict, cfg: dict | None = None):
    def k(m):
        t = (entries.get(m) or {}).get("task") or {}
        return (definitions.due_sort(t, cfg), int(m[2:]))
    return k


def plan(kind: Kind, row: dict, stored: list[dict], source: dict, tray_entries, today: date, alike: dict | None = None,
         form: bool = False, cfg: dict | None = None) -> Plan:
    """Every stored item's state (the kind's `state`) and the arrivals: source items the walk does not hold, each placed at
    the end (in the kind's `place` order among themselves) or, when urgent (`place(...)[0] == 0`) while an item is in
    front, right after it. A walk in the state `end` or `empty` with something undecided reads as back on its first
    undecided item, and a checkpoint with nothing undecided as the end. Pure. A kind without `arrivals` takes no source
    item it does not hold; a kind without `groups` groups and dissolves nothing.

    Groups (2d, design §6.9): a stored group holds its members; a member in the source that is no longer groupable
    (`alike` has no entry for it) leaves it and arrives as itself right after the group; a group left with one member is
    that task, in its place (and the cursor with it); a group's state is its members'. With `form`, arrivals alike in
    `alike` (groups.min to groups.max of one base, more split) arrive as a new group; without it nothing new is grouped and
    the groups the walk holds stay."""
    alike = alike or {}
    entries = {e["key"]: e for e in list(source.get("tasks") or []) + list(source.get("cards") or []) + list(source.get("followups") or [])}
    trows_ = trows(tray_entries)
    deciding: dict[str, list[str]] = {}
    for k, _, m in trows_:
        if m.get("decides"):
            deciding.setdefault(m["decides"], []).append(k)
    keys = {k for k, _, _ in trows_}
    evs = {e.get("ev") for _, e, _ in trows_ if type(e.get("ev")) is int}
    stored_ = {r["key"]: r for r in stored}
    P = Plan([], {}, {}, {}, [], entries, row.get("state") or "item", row.get("cursor_key"), alike=alike)
    spos = sorted(float(r["pos"]) for r in stored_.values())
    placed: list[tuple[str, float, str]] = []
    old_pos: dict[str, float] = {}
    for k in sorted(stored_, key=lambda k: (float(stored_[k]["pos"]), k)):
        r, p = stored_[k], float(stored_[k]["pos"])
        if r["kind"] != "group" or kind.groups is None:
            P.pos[k], P.kinds[k] = p, r["kind"]
            P.states[k] = kind.state(k, r, entries.get(k), deciding, keys, evs)
            continue
        mkeys = [f"t:{i}" for i in _member_ids(r)]
        outs = [m for m in mkeys if m in entries and m not in alike and m not in stored_]
        kept = [m for m in mkeys if m not in outs and m not in stored_]
        mst = {m: _mstate(m, r, entries, deciding) for m in kept}
        live_ = [m for m in kept if mst[m] != "gone"]
        nxt = min((q for q in spos if q > p), default=p + 1)
        if len(live_) == 1 or not kept:
            P.dissolved[k] = live_[0] if live_ else None
            old_pos[k] = p
            if live_:
                placed.append((live_[0], p, "task"))
                if r.get("done_batch_id"):
                    P.batch[live_[0]] = r["done_batch_id"]
        else:
            P.pos[k], P.kinds[k], P.members[k] = p, "group", kept
            for m in kept:
                P.member_of[m], P.mstates[m] = k, mst[m]
            if kept != mkeys:
                P.regrouped[k] = [int(m[2:]) for m in kept]
            P.states[k] = _gstate(kept, mst, r)
        placed += [(m, p + (nxt - p) * (i + 1) / (len(outs) + 1), "task") for i, m in enumerate(outs)]
    for k, p, ikind in placed:
        P.pos[k], P.kinds[k] = p, ikind
        P.states[k] = kind.state(k, {"done_batch_id": P.batch.get(k)}, entries.get(k), deciding, keys, evs)
    P.arrivals += placed
    covered = set(P.pos) | set(P.member_of) | set(stored_)
    new = [k for k in entries if k not in covered] if kind.arrivals else []
    units: list[tuple[str, dict]] = []                      # (key, the entry `place` reads)
    grouped: set[str] = set()
    if form and kind.groups is not None:
        by_base: dict[str, list[str]] = {}
        for k in new:
            if k in alike:
                by_base.setdefault(alike[k]["base"], []).append(k)
        used = set(stored_) | set(P.pos)
        for base, ks in by_base.items():
            if len(ks) < kind.groups.min:
                continue
            ks = sorted(ks, key=_by_due(entries, cfg))
            n = math.ceil(len(ks) / kind.groups.max)
            size = math.ceil(len(ks) / n)
            for j in range(0, len(ks), size):
                ch = ks[j:j + size]
                gk, i = base, 2
                while gk in used:
                    gk, i = f"{base}:{i}", i + 1
                used.add(gk)
                P.members[gk] = ch
                for m in ch:
                    P.member_of[m], P.mstates[m] = gk, _mstate(m, None, entries, deciding)
                P.states[gk] = _gstate(ch, P.mstates, None)
                units.append((gk, {"key": gk, "members": [entries[m] for m in ch]}))
                grouped |= set(ch)
    units += [(k, entries[k]) for k in new if k not in grouped]
    if kind.place is not None:
        units.sort(key=lambda u: kind.place(u[1], today, cfg))
    st, cursor = P.state, P.cursor
    if cursor in P.dissolved:                                # the group in front became its one task, or nothing
        cursor = P.dissolved[cursor]
        if cursor is None:
            after_ = [k for k in sorted(P.pos, key=lambda k: (P.pos[k], k)) if P.pos[k] > old_pos[row.get("cursor_key")] and P.states[k] in UNDECIDED]
            cursor = after_[0] if after_ else None
            if cursor is None:
                st = "end"
    urgent = [k for k, e in units if kind.place(e, today, cfg)[0] == 0] \
        if kind.place is not None and cursor in P.pos and st in ("item", "checkpoint") else []
    if urgent:
        c = P.pos[cursor]
        nxt = min((p for p in P.pos.values() if p > c), default=c + 1)
        P.arrivals += [(k, c + (nxt - c) * (i + 1) / (len(urgent) + 1), item_kind(k)) for i, k in enumerate(urgent)]
    last = math.floor(max(P.pos.values(), default=0.0))
    P.arrivals += [(k, last + i + 1.0, item_kind(k)) for i, k in enumerate(k for k, _ in units if k not in urgent)]
    for k, p, ikind in P.arrivals:
        P.pos[k], P.kinds[k] = p, ikind
        if k not in P.states:
            P.states[k] = kind.state(k, None, entries[k], deciding, keys, evs)
    P.order = sorted(P.pos, key=lambda k: (P.pos[k], k))
    undecided = [k for k in P.order if P.states[k] in UNDECIDED]
    if st in ("end", "empty") and undecided:
        st, cursor = "item", undecided[0]
    elif st == "checkpoint" and not undecided:              # decided meanwhile elsewhere: nothing to keep going over
        st, cursor = "end", None
    P.state, P.cursor = st, cursor
    return P


def after(P: Plan, cur: str | None, skip_cur: bool = False) -> tuple[str | None, bool]:
    """The next undecided item after `cur`; with none after it, the first undecided from the start (came round,
    possibly `cur` itself unless `skip_cur`). (None, False) when nothing is undecided."""
    und = set(P.undecided())
    i = P.order.index(cur) if cur in P.order else -1
    for k in P.order[i + 1:]:
        if k in und:
            return k, False
    for k in P.order:
        if k in und and not (skip_cur and k == cur):
            return k, True
    return None, False


# --- reading the tables (every one reads only) -----------------------------------------------------------------

def live(conn: sqlite3.Connection, kind: str, *, session_id: int | None = None) -> dict | None:
    """The live walk (ended_at NULL) of a kind and session (None: the one shared by every device), whatever its day, or
    None. Through `idx_walk_live`."""
    r = rows(conn, "SELECT * FROM walks WHERE kind = ? AND IFNULL(session_id, 0) = ? AND ended_at IS NULL ORDER BY id DESC LIMIT 1",
             (kind, session_id or 0))
    return r[0] if r else None


def row(conn: sqlite3.Connection, walk_id, *, kind: str | None = None) -> dict:
    """One walk by id; NoWalk when there is none, or (with `kind`) when it is of another kind, in that kind's words."""
    if kind is None:
        r = rows(conn, "SELECT * FROM walks WHERE id = ?", (walk_id,))
        if not r:
            raise NoWalk(NOT_FOUND.format(id=str(walk_id)[:20]))
        return r[0]
    r = rows(conn, "SELECT * FROM walks WHERE id = ? AND kind = ?", (walk_id, kind))
    if not r:
        k = KINDS.get(kind)
        raise NoWalk(((k.words.get("not_found") if k else None) or NOT_FOUND).format(id=str(walk_id)[:20]))
    return r[0]


def items(conn: sqlite3.Connection, walk_id: int) -> list[dict]:
    """A walk's stored items in `pos` order."""
    return rows(conn, "SELECT * FROM walk_items WHERE walk_id = ? ORDER BY pos", (walk_id,))


def read(conn: sqlite3.Connection, cfg: dict, today: date, row: dict, *, source: dict | None = None,
         tray_entries=None) -> tuple[dict, Plan]:
    """(source, plan) of a walk row: the kind found by `row["kind"]` (UnknownKind when none is registered), its source
    read unless given, the tray read unless given, and the kind's groups asked when it has any."""
    kind = kind_of(row)
    source = kind.source(conn, cfg, today, row) if source is None else source
    return source, plan(kind, row, items(conn, row["id"]), source, tray.read(conn)["entries"] if tray_entries is None else tray_entries,
                        today, alike=kind.groups.alike(conn, cfg, source, today) if kind.groups is not None else None,
                        form=bool(kind.groups.form(cfg)) if kind.groups is not None else False, cfg=cfg)


def drivers(row: dict) -> dict:
    """What each driver has seen (`drivers_json`); {} for none or unreadable."""
    try:
        d = json.loads(row.get("drivers_json") or "{}")
    except ValueError:
        return {}
    return d if isinstance(d, dict) else {}


def said_by(row: dict, driver: str) -> dict:
    """What a driver read out: {item key: {steps, members}}; {} for none."""
    s = (drivers(row).get(driver) or {}).get("said")
    return s if isinstance(s, dict) else {}


def members(conn: sqlite3.Connection, walk_id: int, key: str) -> list[int]:
    """The task ids a stored group holds (`members_json`); [] for none, no such item or unreadable members."""
    r = conn.execute("SELECT members_json FROM walk_items WHERE walk_id = ? AND key = ?", (walk_id, key)).fetchone()
    return _ids(r[0]) if r else []


def arrived(conn: sqlite3.Connection, walk_id: int, key: str) -> bool:
    """Whether the item came in front in this walk (`arrived_at` is set)."""
    r = conn.execute("SELECT arrived_at FROM walk_items WHERE walk_id = ? AND key = ?", (walk_id, key)).fetchone()
    return bool(r and r[0])


def started_at(conn: sqlite3.Connection, walk_id: int) -> str:
    """When the walk began; "" when there is none."""
    return (conn.execute("SELECT started_at FROM walks WHERE id = ?", (walk_id,)).fetchone() or [""])[0] or ""


# --- one write to a walk ----------------------------------------------------------------------------------------

def _w(kind: Kind, name: str) -> str:
    """A sentence a person reads: the kind's own (`register` saw that it has it)."""
    return kind.words[name]


class _Write:
    """What one call changes on a walk: the arrivals persisted, the items arrived at (with the kind's `on_arrive`), the
    row's columns; saved once with `rev + 1` where `rev` is still what was read (compare-and-set), and `cursor_rev + 1`
    in the same statement when the saved state or cursor differs from the row's."""

    def __init__(self, conn: sqlite3.Connection, cfg: dict, today: date, row: dict, P: Plan, by: str | None, kind: Kind):
        self.conn, self.cfg, self.today, self.row, self.P, self.by, self.kind = conn, cfg, today, row, P, by, kind
        self.upd: dict = {}
        self.dirty = False

    def get(self, col):
        return self.upd.get(col, self.row[col])

    def set(self, **cols):
        self.upd.update(cols)
        self.dirty = True

    def persist(self):
        """The plan as it reads: groups left with one member removed, members that left a group written, the arrivals
        inserted (a new group with its members), and an end with something undecided back on an item."""
        now = now_iso()
        wid = self.row["id"]
        for g in self.P.dissolved:
            self.conn.execute("DELETE FROM walk_items WHERE walk_id = ? AND key = ?", (wid, g))
            self.dirty = True
        for g, ids in self.P.regrouped.items():
            self.conn.execute("UPDATE walk_items SET members_json = ? WHERE walk_id = ? AND key = ?", (json.dumps(ids), wid, g))
            self.dirty = True
        for k, p, ikind in self.P.arrivals:
            mem = json.dumps([int(m[2:]) for m in self.P.members[k]]) if ikind == "group" else None
            self.conn.execute("INSERT OR IGNORE INTO walk_items (walk_id, key, pos, kind, members_json, done_batch_id, added_at)"
                              " VALUES (?, ?, ?, ?, ?, ?, ?)", (wid, k, p, ikind, mem, self.P.batch.get(k), now))
            self.dirty = True
        replaced = self.get("cursor_key") in self.P.dissolved           # the group in front became its one task: not a step forward
        self.P.dissolved, self.P.regrouped, self.P.arrivals = {}, {}, []      # written: a second persist writes only what is new
        if self.P.state != self.get("state") or self.P.cursor != self.get("cursor_key"):
            if self.P.cursor and self.P.state == "item":
                self.arrive(self.P.cursor, forward=not replaced)
            else:
                self.set(state=self.P.state, cursor_key=self.P.cursor)

    def arrive(self, key: str, forward: bool):
        """The item comes in front: arrived_at if null, the kind's `on_arrive` (Review: the offered stamp on its task; a
        card: none), and on a forward move one more looked at."""
        self.set(cursor_key=key, state="item")
        if forward:
            self.set(looked=self.get("looked") + 1)
        self.conn.execute("UPDATE walk_items SET arrived_at = COALESCE(arrived_at, ?) WHERE walk_id = ? AND key = ?",
                          (now_iso(), self.row["id"], key))
        mem = self.P.members.get(key, [key] if key.startswith("t:") else [])     # a group: every member
        if self.kind.on_arrive is not None:
            self.kind.on_arrive(self.conn, self.today, mem, self.P.entries)

    def forward(self, target: str):
        """A forward move to `target`: the checkpoint (the cursor already on it, not yet in front) once `looked`
        reached the kind's cap, else arrival. A kind with no cap has no checkpoint."""
        cap = self.kind.cap(self.cfg)
        if cap is not None and self.get("looked") >= cap:
            self.set(state="checkpoint", cursor_key=target)
        else:
            self.arrive(target, forward=True)

    def save(self, moved: bool = True) -> bool:
        cols = dict(self.upd)
        if moved:
            cols.update(moved_at=now_iso(), moved_by=self.by)
        sets = "".join(f"{c} = ?, " for c in cols)
        front = (self.get("state"), self.get("cursor_key")) != (self.row["state"], self.row["cursor_key"])
        n = self.conn.execute(f"UPDATE walks SET {sets}rev = rev + 1{', cursor_rev = cursor_rev + 1' if front else ''} WHERE id = ? AND rev = ?",
                              (*cols.values(), self.row["id"], self.row["rev"])).rowcount
        return n == 1


def _live_row(conn: sqlite3.Connection, walk_id, today: date, kind: str | None) -> tuple[dict, Kind]:
    """The walk to write on and its kind: NoWalk when there is none by that id (of `kind`), Ended when it has ended or (a
    day-bound kind) is from another day (a move never ends it: the next begin does, as `another_day`)."""
    r = row(conn, walk_id, kind=kind)
    k = kind_of(r)
    if r["ended_at"] or (k.day_bound and r["day"] != today.isoformat()):
        raise Ended(_w(k, "ended"))
    return r, k


def _close(conn: sqlite3.Connection, walk_id, why: str) -> None:
    """Every end written (a begin's `replaced` / `another_day`, a move's `finished`, an Apply's `applied`, a caller's
    `end`): `rev + 1` and `cursor_rev + 1` in the same UPDATE (an ended walk is a state change a focus token must see);
    a walk ended already: nothing."""
    conn.execute("UPDATE walks SET ended_at = ?, end_why = ?, rev = rev + 1, cursor_rev = cursor_rev + 1 WHERE id = ? AND ended_at IS NULL",
                 (now_iso(), why, walk_id))


def _first(conn: sqlite3.Connection, cfg: dict, today: date, r: dict, source: dict, by: str, k: Kind) -> tuple[dict, dict]:
    """A new walk's first write: every item it holds or that arrives, persisted, and the first undecided in front."""
    _, P = read(conn, cfg, today, r, source=source)          # every item arrives, in the kind's order, alike items grouped
    first = k.first_in_front and bool(P.order)
    if first:                                                # a session's walk: its first key, decided or closed or not
        P.state, P.cursor = "item", P.order[0]
    w = _Write(conn, cfg, today, r, P, by, k)
    w.persist()                                              # and the first undecided (or that first key) comes in front
    if not first and not P.undecided():
        w.set(state="end" if P.shown() else "empty", cursor_key=None)
    w.save()
    return row(conn, r["id"], kind=k.name), source


# --- begin, persist, move, decide, regroup, end ----------------------------------------------------------------------

def begin(conn: sqlite3.Connection, cfg: dict, today: date, kind: str, *, by: str, session_id: int | None = None,
          keys: list[str] | None = None, view: dict | None = None, parent_id: int | None = None, fresh: bool = False) -> tuple[dict, dict]:
    """(row, source). A shared kind: its live walk resumed (`persist`: nothing rebuilt, arrivals written), or a new one:
    a live walk from another day (a day-bound kind) ends `another_day` first, and `fresh` ends a live one `replaced`.
    Beginning writes, in one transaction, the kind's `on_open` (before the source is read), the walk and its items in the
    kind's order, and the arrival of the first undecided item; a resume asks `on_open` again. Two begins at once make one
    walk: the second waits for the write lock and resumes (and on a connection already inside a transaction the unique
    index refuses the second row, and it resumes).

    A shared kind takes no `session_id` and no `keys` (ValueError); a kind that is not shared takes a positive
    `session_id` (ValueError without one, or with 0, which `live` would read as the shared walk).

    A session kind (not shared): the session's live walk of the kind ends `replaced` (`another_day` when the kind is
    day-bound and that walk is from another day), and a new walk over `keys` (pos 1, 2, … in the order given; ValueError,
    nothing written, with none, more than MAX_ITEMS or a key twice: each a caller's bug; a key whose item does not
    exist is held and reads as the kind's state says) stores `view` and `parent_id`; the first undecided key arrives. No
    arrivals, ever. No commit."""
    k = KINDS.get(kind)
    if k is None:
        raise UnknownKind(f"no walk kind {str(kind)[:40]!r} is registered")
    if k.shared:
        if session_id is not None or keys is not None:
            raise ValueError(f"a {k.name} walk is shared: no session, no keys")
        return _begin_shared(conn, cfg, today, k, by=by, fresh=fresh)
    if type(session_id) is not int or session_id < 1:        # 0 would read as the shared walk (`live`'s IFNULL(session_id, 0))
        raise ValueError(f"a {k.name} walk belongs to a session (a positive id)")
    keys = list(keys or [])                                   # the caller's bugs, never a person's: ValueError
    if not keys:
        raise ValueError(f"a {k.name} walk needs at least one key")
    if len(keys) > MAX_ITEMS:
        raise ValueError(f"a {k.name} walk holds at most {MAX_ITEMS} keys, not {len(keys)}")
    if not all(isinstance(x, str) and x for x in keys):
        raise ValueError("a walk's keys are non-empty strings")
    if len(set(keys)) != len(keys):
        raise ValueError(f"a {k.name} walk holds each key once; a key was given twice")
    begin_write(conn)
    old = live(conn, k.name, session_id=session_id)
    if old is not None:
        _close(conn, old["id"], "another_day" if k.day_bound and old["day"] != today.isoformat() else "replaced")
    if k.on_open is not None:
        k.on_open(conn, cfg, today)
    now = now_iso()
    wid = conn.execute("INSERT INTO walks (kind, session_id, parent_id, view_json, day, started_at, started_by, state, moved_at, moved_by)"
                       " VALUES (?, ?, ?, ?, ?, ?, ?, 'empty', ?, ?)",
                       (k.name, session_id, parent_id, json.dumps(view) if view is not None else None, today.isoformat(), now, by, now, by)).lastrowid
    conn.executemany("INSERT INTO walk_items (walk_id, key, pos, kind, added_at) VALUES (?, ?, ?, ?, ?)",
                     [(wid, x, float(i + 1), item_kind(x), now) for i, x in enumerate(keys)])
    r = row(conn, wid, kind=k.name)
    return _first(conn, cfg, today, r, k.source(conn, cfg, today, r), by, k)


def _begin_shared(conn: sqlite3.Connection, cfg: dict, today: date, k: Kind, *, by: str, fresh: bool) -> tuple[dict, dict]:
    begin_write(conn)
    r = live(conn, k.name)
    if r is not None and k.day_bound and r["day"] != today.isoformat():
        _close(conn, r["id"], "another_day")
        r = None
    elif r is not None and fresh:
        _close(conn, r["id"], "replaced")
        r = None
    if r is None:
        if k.on_open is not None:
            k.on_open(conn, cfg, today)
        source = k.source(conn, cfg, today, None)                # a shared kind's source does not read the walk
        now = now_iso()
        try:
            wid = conn.execute("INSERT INTO walks (kind, day, started_at, started_by, state, moved_at, moved_by) VALUES (?, ?, ?, ?, 'empty', ?, ?)",
                               (k.name, today.isoformat(), now, by, now, by)).lastrowid
        except sqlite3.IntegrityError:                # another process began one inside our transaction: resume it
            r = live(conn, k.name)
            if r is None:
                raise
        else:
            return _first(conn, cfg, today, row(conn, wid, kind=k.name), source, by, k)
    if k.on_open is not None:                                     # a resume tops up what opening adds (Review: the day's
        k.on_open(conn, cfg, today)                               # link suggestions): what was found since the begin arrives
    return _persist(conn, cfg, today, r, k, by)[1:]                # a lost compare-and-set here is dropped, as Review's resume always did


def _persist(conn: sqlite3.Connection, cfg: dict, today: date, r: dict, k: Kind, by: str | None) -> tuple[bool, dict, dict]:
    """A resume on the row the write read after its lock: what a read of the walk finds (arrivals, groups changed, an end
    with something undecided again) written, saved only when something was. (saved, the row read again, the source); saved
    False only when the compare-and-set was lost."""
    source, P = read(conn, cfg, today, r)
    w = _Write(conn, cfg, today, r, P, by, k)
    w.persist()
    ok = w.save(moved=False) if w.dirty else True
    return ok, row(conn, r["id"], kind=k.name), source


def persist(conn: sqlite3.Connection, cfg: dict, today: date, walk, *, by: str | None, kind: str | None = None) -> tuple[dict, dict]:
    """A resume of a live walk, named by its id or by a row of it (only its id and kind are read from a row: the walk is
    read again inside the write lock, so a stale row places nothing behind the real cursor and stamps nothing): what a
    read finds (arrivals, groups changed, an end with something undecided again) written, saved only when something was;
    (the row read again, the source). Raises NoWalk, Ended (an ended walk, or a day-bound one of another day), and Stale in
    the kind's words when its compare-and-set is lost, after its item writes: the caller rolls back, as after `move`'s
    `moved: False` or `decide`'s Stale. `kind`: a walk of another kind is NoWalk, by id or by row. No commit."""
    wid, kind = (walk["id"], kind if kind is not None else walk.get("kind")) if isinstance(walk, dict) else (walk, kind)
    begin_write(conn)
    r, k = _live_row(conn, wid, today, kind)
    ok, out, source = _persist(conn, cfg, today, r, k, by)
    if not ok:
        raise Stale(_w(k, "moved_meanwhile"))
    return out, source


def move(conn: sqlite3.Connection, cfg: dict, today: date, walk_id: int, to: str, *, key: str | None = None,
         from_key: str | None = None, by: str | None, kind: str | None = None) -> dict:
    """One move of the cursor. `next` and `back` must name the item in front (`from_key`; None at the end), else {moved:
    False, why: "moved", by} and nothing is written. Next marks an undecided item in front passed and goes to the next
    undecided item, coming round to the first from the start ({came_round, left}); from a checkpoint it goes on. Back goes
    to the previous item that is not gone ({moved: False, why: "first"} at the first). `goto` names an item that is not
    gone (Refused otherwise); `first` the first undecided; `continue` leaves a checkpoint; `end` ends the walk `finished`
    and leaves the tray. A move the kind does not take now (`kind.moves(row)`, asked right after the row is read inside
    the write) is Refused in the kind's `no_move` words before anything is written. `kind`: a walk of another kind is
    NoWalk. Raises NoWalk, Ended, Refused. No commit (a caller rolls back a `moved: False` or a refusal)."""
    if to not in MOVES:
        raise Refused(f"unknown move {str(to)[:20]!r}")
    begin_write(conn)
    r, k = _live_row(conn, walk_id, today, kind)
    if to not in k.moves(r):                                   # the row read first: the one a lost compare-and-set is forced on
        raise Refused(_w(k, "no_move"))
    if to == "end":
        _close(conn, walk_id, "finished")
        return {"moved": True, "ended": True}
    _, P = read(conn, cfg, today, r)
    cur = P.cursor
    if to in ("next", "back") and (from_key or None) != cur:
        return {"moved": False, "why": "moved", "by": r["moved_by"] or r["started_by"]}
    w = _Write(conn, cfg, today, r, P, by, k)
    w.persist()
    out: dict = {"moved": True}
    if to in ("next", "continue") and P.state == "checkpoint":
        w.set(looked=0)
        w.arrive(cur, forward=True)
    elif to == "next":
        if cur and P.states.get(cur) in UNDECIDED:
            conn.execute("UPDATE walk_items SET passes = passes + 1, passed_at = ? WHERE walk_id = ? AND key = ?", (now_iso(), r["id"], cur))
            P.states[cur] = "passed"
        target, came = after(P, cur)
        if target is None:
            w.set(state="end", cursor_key=None)
        else:
            if came:
                w.set(lap=r["lap"] + 1)
                out.update(came_round=True, left=len(P.undecided()))
            w.forward(target)
    elif to == "back":
        shown = P.shown()
        if P.state == "end" or cur is None:
            target = shown[-1] if shown else None
        else:
            before = [x for x in shown if P.pos[x] < P.pos[cur]]
            target = before[-1] if before else None
        if target is None:
            return {"moved": False, "why": "first"}
        w.arrive(target, forward=False)
    elif to == "goto":
        key = P.member_of.get(key, key) if isinstance(key, str) else key       # a group's member: the group
        if not isinstance(key, str) or key not in P.pos or P.states[key] == "gone":
            raise Refused(_w(k, "no_item"))
        w.arrive(key, forward=False)
    elif to == "first":
        und = P.undecided()
        if und:
            w.arrive(und[0], forward=True)
        else:
            w.set(state="end", cursor_key=None)
    if not w.save():
        return {"moved": False, "why": "moved", "by": r["moved_by"] or r["started_by"]}
    return out


def step(conn: sqlite3.Connection, cfg: dict, today: date, walk_id: int, *, by: str | None, kind: str | None = None) -> dict:
    """The walk starts stepping, as Review's pass does (the assistant, stage 3: "step through them"): `stepping` 1, `looked`
    0, `lap` 0, and the walk's first undecided item comes in front, from the top whatever was in front (decided and closed
    items are passed over); with none undecided the walk is at its end. One compare-and-set write, so `cursor_rev` rises
    exactly when the item in front or the state changed. A walk that steps already starts again from the top. Answers
    {stepping: True, state: "item" | "end", cursor_key, left (undecided), total (every item)}.

    ValueError, before anything is written or a transaction begun, for a kind without `steps_when` (Review's, a `one`): a
    caller's bug. `kind`: a walk of another kind is NoWalk. Raises NoWalk, Ended, Stale (in the kind's words, after
    nothing but its own reads and the walk's arrivals: the caller rolls back). No commit."""
    k0 = kind_of(row(conn, walk_id, kind=kind))                  # read first, outside the write: a refusal begins nothing
    if k0.steps_when is None:
        raise ValueError(f"a {k0.name} walk does not step")
    begin_write(conn)
    r, k = _live_row(conn, walk_id, today, kind)
    _, P = read(conn, cfg, today, r)
    w = _Write(conn, cfg, today, r, P, by, k)
    w.persist()
    w.set(stepping=1, looked=0, lap=0)
    und = P.undecided()
    if und:
        w.arrive(und[0], forward=True)
    else:
        w.set(state="end", cursor_key=None)
    if not w.save():
        raise Stale(_w(k, "moved_meanwhile"))
    return {"stepping": True, "state": w.get("state"), "cursor_key": w.get("cursor_key"), "left": len(und), "total": len(P.order)}


def decide(conn: sqlite3.Connection, cfg: dict, today: date, walk_id: int, key: str, option, *, args: dict | None = None,
           note: str | None = None, from_chat: dict | None = None, origin: str, device: str | None = None, by: str | None,
           kind: str | None = None) -> dict:
    """One option on one item, staged by the kind (`stage`), then the cursor: on an undecided item in front, a stage that
    settles it moves on by the rule of Next (nothing marked passed; the checkpoint as Next) when the kind `steps` (or,
    asked only then, its `steps_when` holds for the walk's row: a session's list while it steps); on one
    settled before the call only what `moves_on` calls a decision moves on (a group's member never: its group is the
    item); the kind's `undecide` option (Review: `undecide`; none for a kind without one) puts the item in front; anything
    else moves nothing. A kind with no `stage` is Refused in its `no_decisions` words. Answers the stage's {keys, removed,
    said} and `advanced`. `kind`: a walk of another kind is NoWalk. Raises NoWalk, Ended, Refused, Gone, Stale. No commit."""
    begin_write(conn)
    r, k = _live_row(conn, walk_id, today, kind)
    if k.stage is None:
        raise Refused(_w(k, "no_decisions"))
    args = dict(args or {})
    if note is not None:
        args["note"] = note
    source, P = read(conn, cfg, today, r)
    w = _Write(conn, cfg, today, r, P, by, k)
    w.persist()
    group = P.member_of.get(key)                         # a member decided by itself: its group is the item
    item = group or key
    front = P.state == "item" and P.cursor == item
    out, judged = k.stage(conn, cfg, today, P, key, option, args, from_chat=from_chat, origin=origin, device=device)
    if k.own is not None:                                # the rows this walk just staged on the item: its own doing, saved in
        w.set(own_json=_own_staged(conn, k, r, key, out))   # the same UPDATE as the move (not a change of front: no cursor_rev)
    P2 = read(conn, cfg, today, dict(r, **w.upd), source=source)[1]
    w.P = P2
    advanced = False
    back_to = P2.member_of.get(key, key)
    if from_chat is None and k.undecide is not None and option == k.undecide and back_to in P2.pos and P2.states[back_to] != "gone":   # from a conversation
        # the option staged is the stored proposal's, never `undecide`, whatever the request names (pinned by a test)
        w.arrive(back_to, forward=False)
    elif front and P2.states.get(item) in SETTLED and (((k.steps or (k.steps_when is not None and k.steps_when(r)))
                                                         and P.states.get(item) in UNDECIDED) or
                                                        (group is None and k.moves_on(P.entries.get(key), key, judged))):
        target, _ = after(P2, item)
        if target is None:
            w.set(state="end", cursor_key=None)
        else:
            w.forward(target)
        advanced = True
    if not w.save():
        raise Stale(_w(k, "moved_meanwhile"))
    return dict(out, advanced=advanced)


def regroup(conn: sqlite3.Connection, cfg: dict, today: date, walk_id: int, key: str, op: str, *, task_id: int | None = None,
            by: str | None, kind: str | None = None) -> dict:
    """Change a group of the walk: `take_out` one member (`task_id`, or `key` naming the member): it becomes its own item
    right after the group; `one_by_one`: the group becomes its members in its place, and when it was in front the first
    undecided of them comes in front. `key` is the group or one of its members. A group left with one member is that task
    (the plan's rule, written here too). Nothing is staged and the tray is untouched. A kind without groups refuses. Answers
    {regrouped, key}: the member taken out, or the item now in its place. Raises NoWalk, Ended, Refused, Stale. No commit."""
    if op not in REGROUPS:
        raise Refused(f"unknown change {str(op)[:20]!r}")
    begin_write(conn)
    r, k = _live_row(conn, walk_id, today, kind)
    if k.groups is None:                                       # no route offers it: a caller's bug, no person's words
        raise ValueError(f"a {k.name} walk has no groups")
    source, P = read(conn, cfg, today, r)
    w = _Write(conn, cfg, today, r, P, by, k)
    w.persist()
    gk = key if isinstance(key, str) and key in P.members else P.member_of.get(key) if isinstance(key, str) else None
    if gk is None or P.states.get(gk) == "gone":
        raise Refused(_w(k, "not_group"))
    ms = P.members[gk]
    p = P.pos[gk]
    nxt = min((q for q in P.pos.values() if q > p), default=p + 1)
    grow = next((x for x in items(conn, r["id"]) if x["key"] == gk), {})
    carry = lambda m: grow.get("done_batch_id") if m not in P.entries else None       # an applied member keeps its Apply
    if op == "take_out":
        m = f"t:{task_id}" if type(task_id) is int else key if key in P.member_of else None
        if m not in ms:
            raise Refused(_w(k, "not_member"))
        conn.execute("UPDATE walk_items SET members_json = ? WHERE walk_id = ? AND key = ?",
                     (json.dumps([int(x[2:]) for x in ms if x != m]), r["id"], gk))
        conn.execute("INSERT OR IGNORE INTO walk_items (walk_id, key, pos, kind, done_batch_id, added_at) VALUES (?, ?, ?, 'task', ?, ?)",
                     (r["id"], m, p + (nxt - p) / 2, carry(m), now_iso()))
        out = {"regrouped": op, "key": m}
    else:
        live_ = [m for m in ms if P.mstates[m] != "gone"]
        conn.execute("DELETE FROM walk_items WHERE walk_id = ? AND key = ?", (r["id"], gk))
        conn.executemany("INSERT OR IGNORE INTO walk_items (walk_id, key, pos, kind, done_batch_id, added_at) VALUES (?, ?, ?, 'task', ?, ?)",
                         [(r["id"], m, p + (nxt - p) * i / (len(live_) + 1), carry(m), now_iso()) for i, m in enumerate(live_)])
        first = next((m for m in live_ if P.mstates[m] in UNDECIDED), live_[0] if live_ else None)
        out = {"regrouped": op, "key": first}
        if P.cursor == gk and first is not None:
            w.P = read(conn, cfg, today, dict(r, **w.upd), source=source)[1]
            w.arrive(first, forward=False)
    w.P = read(conn, cfg, today, dict(r, **w.upd), source=source)[1]
    w.persist()
    if not w.save():
        raise Stale(_w(k, "moved_meanwhile"))
    return out


def end(conn: sqlite3.Connection, walk_id: int, why: str, *, kind: str | None = None) -> None:
    """Ends the walk `why`, one of its kind's `ends` (what a caller may end it with; ValueError otherwise, before anything
    is written when `kind` is given). A missing walk, or (with `kind`) one of another kind: nothing; an ended one:
    nothing (`_close`). A kind nothing registered (named, or the row's): UnknownKind. Never touches the tray or a task.
    No commit."""
    if kind is not None:
        k = KINDS.get(kind)
        if k is None:
            raise UnknownKind(f"no walk kind {str(kind)[:40]!r} is registered")
        if why not in k.ends:
            raise ValueError(f"unknown end {why!r}")
        begin_write(conn)
        if rows(conn, "SELECT * FROM walks WHERE id = ? AND kind = ?", (walk_id, kind)):     # the row read first, by id
            _close(conn, walk_id, why)
        return
    begin_write(conn)
    r = conn.execute("SELECT id, kind FROM walks WHERE id = ?", (walk_id,)).fetchone()
    if r is None:
        return
    if why not in kind_of({"id": r[0], "kind": r[1]}).ends:
        raise ValueError(f"unknown end {why!r}")
    _close(conn, walk_id, why)


def after_apply(conn: sqlite3.Connection, decided, batch_id: int | None, *, cfg: dict | None = None, today: date | None = None,
                kinds: tuple[str, ...] | None = None) -> None:
    """tray.apply's follow-up: every live walk (of `kinds`; None: of every kind registered) whose items' decisions the batch
    applied gets its `done_batch_id` on them (they stay decided once they leave the source; if the batch is undone and they
    come back, they are undecided again), and so does a group holding such a member. With `cfg` and `today`, a walk whose
    kind's `ends_after_apply` holds after the Apply (a day-bound walk only on its own day) ends `applied`; else `rev + 1`
    when something changed. Starts its own write. No commit.

    Each walk is told inside a savepoint of its own (`walk_after_apply_<id>`): one whose source, plan or kind raises is
    rolled back to it, so it keeps none of its writes, and passed over with one stderr line naming the exception's type
    only (its text could hold a task's), and the others are told. A call that names at most one kind (Review's own, kinds
    ("review",), or None) and has ONE walk of a registered kind to tell lets that walk's exception go to the caller after
    the rollback to its savepoint, with no line, as before the savepoints (tray._after_apply's savepoint takes it and the
    Apply stands); a call that names several kinds (a session's, `session_walks.KINDS`) always passes a failing walk over
    with its line, also when it is the only one live. A live walk of a kind nothing here registered (a process that never
    imported `factotum.kinds`, a newer build's row) is passed over with the same line (`UnknownKind`) and never counted.
    Never ROLLBACK or COMMIT: the caller's transaction and its savepoints stay as they were. A hook must never commit or
    roll back either: the next statement would open a new transaction, this walk's `RELEASE` would raise "no such
    savepoint" and the walks after it would not be told (so would the caller's own `RELEASE`, after its batch committed).

    A walk of a kind that keeps a record of its own doing (`Kind.own`: a session's) has its `own_json` brought up to date
    (`_own_applied`), also when it has ENDED while its session still has a live walk (`_tell_ended`), since a session's
    walks leave out one another's own doing; Review's own call (no such kind) reads no ended walk."""
    begin_write(conn)
    if kinds is None:
        walks = rows(conn, "SELECT * FROM walks WHERE ended_at IS NULL ORDER BY id")
    else:
        walks = rows(conn, f"SELECT * FROM walks WHERE ended_at IS NULL AND kind IN ({','.join('?' * len(kinds))}) ORDER BY id", tuple(kinds)) if kinds else []
    told = [r for r in walks if r["kind"] in KINDS]
    one = len(told) == 1 and (kinds is None or len(kinds) <= 1)     # Review's own call: its failure goes to the caller
    for r in walks:
        k = KINDS.get(r["kind"])
        if k is None:                                    # a kind nothing here can read: left as it is, and said
            print(f"factotum: walk {r['id']} not told of batch {batch_id}: {UnknownKind.__name__}", file=sys.stderr)
            continue
        sp = f"walk_after_apply_{int(r['id'])}"
        conn.execute(f"SAVEPOINT {sp}")
        try:
            _tell(conn, r, k, decided, batch_id, cfg, today)
        except Exception as e:
            if not conn.in_transaction:                  # SQLite ended the transaction itself: no savepoint is left to undo to
                raise
            conn.execute(f"ROLLBACK TO {sp}")
            conn.execute(f"RELEASE {sp}")
            if one:
                raise
            print(f"factotum: walk {r['id']} not told of batch {batch_id}: {type(e).__name__}", file=sys.stderr)
            continue
        conn.execute(f"RELEASE {sp}")
    _tell_ended(conn, kinds, batch_id)


def _own_of(row: dict) -> dict:
    """A walk's record of its own doing (`own_json`), {} for none or unreadable."""
    try:
        own = json.loads(row.get("own_json") or "{}")
    except (TypeError, ValueError):
        return {}
    return own if isinstance(own, dict) else {}


def _own_staged(conn: sqlite3.Connection, k: Kind, row: dict, key: str, out: dict) -> str:
    """`own_json` with the item's own record brought up to date after `decide` staged on it: the rows it removed leave
    the record, the rows it put (read back from the tray: their revision, and the task fields each writes, the kind's
    `own`) join it."""
    own = _own_of(row)
    rec = own.get(key) if isinstance(own.get(key), dict) else {}
    rows_ = dict(rec.get("rows") or {})
    for tk in out.get("removed") or []:
        rows_.pop(str(tk), None)
    now = {str(tk): (e, m) for tk, e, m in tray.read(conn)["entries"]}
    for tk in out.get("keys") or []:
        if str(tk) in now:
            e, m = now[str(tk)]
            rows_[str(tk)] = [m.get("rev"), dict(k.own(conn, e))]
    own[key] = {"rows": rows_, "applied": list(rec.get("applied") or [])}
    return json.dumps(own)


def note_own(conn: sqlite3.Connection, walk_id: int, key: str, keys=(), *, removed=()) -> bool:
    """Rows a session staged on the item `key` of its walk OUTSIDE `decide` (Assist mode's fast path: a due date, a
    reminder, firm or soft, a project, a note; the editor's keys), noted as the walk's own doing, so `snapshot`'s `changed`
    never reads the owner's own change as someone else's (Ruling 6): `own_json` brought up to date as `decide` does it
    (`_own_staged`: the tray keys `removed` leave the item's record; the tray keys `keys` join it at the revision and with
    the fields they now have in the tray). Only the record is written, as `_tell` writes it: neither `rev` nor `cursor_rev`
    rises (a record, not a move, so a focus token is never changed by it). Inside the caller's write (`db.begin_write`;
    no commit). True when noted; False, nothing written, for no such walk, an ended one, or one of a kind that keeps no
    record (Review's: `Kind.own` None). ValueError, nothing written, when called outside a write (no transaction open)."""
    if not conn.in_transaction:
        raise ValueError("a walk's own record is noted inside a write the caller began")
    r = rows(conn, "SELECT * FROM walks WHERE id = ?", (walk_id,))
    if not r or r[0]["ended_at"] or not isinstance(key, str):
        return False
    k = KINDS.get(r[0]["kind"])
    if k is None or k.own is None:
        return False
    own = _own_staged(conn, k, r[0], key, {"keys": [str(x) for x in keys], "removed": [str(x) for x in removed]})
    conn.execute("UPDATE walks SET own_json = ? WHERE id = ?", (own, r[0]["id"]))
    return True


def _own_rows(own: dict) -> bool:
    """Whether a record still holds a staged row of its own (a row an Apply may take)."""
    return any(isinstance(rec, dict) and rec.get("rows") for rec in own.values())


def _own_applied(conn: sqlite3.Connection, r: dict, batch_id: int) -> str | None:
    """After an Apply: each own row no longer in the tray at its revision leaves the record; a field of one that is gone
    which this batch changed on the item's task, to the value the row writes (or to any value where the value is the
    Apply's own), is recorded as this walk's own ([batch, fields]), so neither the Apply nor anything later reads it as
    changed by someone else. A row someone replaced while it was staged is not this walk's: seen as another revision
    while it is still in the tray, or after the Apply by the value written (a Done replaced by a Drop wrote "dropped").
    The tray keeps no history, so a field the Apply sets to the very value the walk's row would have set, from a row
    someone else put in its place, counts as the walk's own. The new `own_json`, or None when nothing changed (the
    caller writes it: reads only)."""
    own = _own_of(r)
    if not _own_rows(own):                               # nothing of it still staged: nothing an Apply can change, nothing read
        return None
    left = {str(tk): m.get("rev") for tk, _, m in tray.read(conn)["entries"]}
    chg = {(t, f): new for t, f, new in conn.execute("SELECT task_id, field, new FROM changes WHERE batch_id = ? ORDER BY id", (batch_id,))}
    dirty = False
    for item, rec in own.items():
        if not isinstance(rec, dict):
            continue
        tid = _task_id(item)
        took: set[str] = set()
        for tk, v in list((rec.get("rows") or {}).items()):
            if left.get(tk) == v[0]:
                continue                                 # still staged as this walk left it
            del rec["rows"][tk]
            dirty = True
            if tk not in left:
                took |= {f for f, want in (v[1] or {}).items() if (tid, f) in chg and (want is None or chg[(tid, f)] == want)}
        if took:
            rec.setdefault("applied", []).append([batch_id, sorted(took)])
    return json.dumps(own) if dirty else None


def _tell(conn: sqlite3.Connection, r: dict, k: Kind, decided, batch_id: int | None, cfg: dict | None, today: date | None) -> None:
    """One live walk told of an Apply (after_apply's body for one walk). Its own record (`own_json`) is written in the
    walk's one UPDATE of this follow-up: beside `rev + 1` when an item got the batch, alone otherwise (a record, not a
    move: neither `rev` nor `cursor_rev` rises for it), and before a close."""
    own = _own_applied(conn, r, batch_id) if k.own is not None and batch_id is not None else None
    keys = sorted(x for x in (decided or ()) if isinstance(x, str))
    changed = False
    if keys and batch_id is not None:
        groups = [i["key"] for i in items(conn, r["id"]) if i["kind"] == "group" and any(f"t:{n}" in keys for n in _member_ids(i))]
        keys = sorted(set(keys) | set(groups))               # a group whose member's decision it applied: the member stays decided
        changed = conn.execute(f"UPDATE walk_items SET done_batch_id = ? WHERE walk_id = ? AND key IN ({','.join('?' * len(keys))})",
                               (batch_id, r["id"], *keys)).rowcount > 0
    if cfg is not None and today is not None and (not k.day_bound or r["day"] == today.isoformat()):
        _, P = read(conn, cfg, today, r)
        if k.ends_after_apply(P):
            if own is not None:
                conn.execute("UPDATE walks SET own_json = ? WHERE id = ?", (own, r["id"]))
            _close(conn, r["id"], "applied")
            return
    if changed and own is not None:
        conn.execute("UPDATE walks SET own_json = ?, rev = rev + 1 WHERE id = ?", (own, r["id"]))
    elif changed:
        conn.execute("UPDATE walks SET rev = rev + 1 WHERE id = ?", (r["id"],))
    elif own is not None:
        conn.execute("UPDATE walks SET own_json = ? WHERE id = ?", (own, r["id"]))


def _tell_ended(conn: sqlite3.Connection, kinds: tuple[str, ...] | None, batch_id: int | None) -> None:
    """The own record of an ENDED walk of a kind that keeps one (`Kind.own`), of a session that still has a live walk,
    brought up to date after an Apply (`_own_applied`): the session's walks leave out one another's own doing
    (`snapshot`), so a Pin made through a `one` the owner has since left must read as his own in his list after the Apply
    too. Only the record is written (no item, no rev, no end). Each in a savepoint of its own; a failure is passed over
    with one stderr line naming the exception's type. A call whose kinds keep no record (Review's own) reads nothing.

    The cost does not grow with history: one statement finds the walks (only sessions with a live walk: a session's end
    ends all its walks, so an ended session's are never read), and only a walk whose record still holds a row staged in the
    tray costs more (a savepoint, the tray and the batch's changes read, its record written: five statements), so an
    Apply costs at most 1 + 5 x the ended walks of live sessions that still hold an own row in the tray, a number bounded
    by the tray's rows, not by the taps a session has made."""
    names = [n for n in (KINDS if kinds is None else kinds) if KINDS.get(n) is not None and KINDS[n].own is not None]
    if not names or batch_id is None:
        return
    qs = ",".join("?" * len(names))
    ended = rows(conn, f"SELECT * FROM walks WHERE ended_at IS NOT NULL AND own_json IS NOT NULL AND kind IN ({qs}) AND session_id IN"
                       f" (SELECT session_id FROM walks WHERE ended_at IS NULL AND session_id IS NOT NULL AND kind IN ({qs})) ORDER BY id",
                 (*names, *names))
    for r in ended:
        if not _own_rows(_own_of(r)):                    # no row of its own left in the tray: no statement for it
            continue
        sp = f"walk_after_apply_{int(r['id'])}"
        conn.execute(f"SAVEPOINT {sp}")
        try:
            own = _own_applied(conn, r, batch_id)
            if own is not None:
                conn.execute("UPDATE walks SET own_json = ? WHERE id = ?", (own, r["id"]))
        except Exception as e:
            if not conn.in_transaction:
                raise
            conn.execute(f"ROLLBACK TO {sp}")
            conn.execute(f"RELEASE {sp}")
            print(f"factotum: walk {r['id']} not told of batch {batch_id}: {type(e).__name__}", file=sys.stderr)
            continue
        conn.execute(f"RELEASE {sp}")


def seen(conn: sqlite3.Connection, walk_id: int, driver: str, *, said: dict | None = None, kind: str | None = None) -> None:
    """What a driver has now seen (Review's stage 3 reads it to say what changed on the screen meanwhile): the tray's
    revision, the decided items and the cursor, with the time; and `said`, {item key: {steps, members} or {}}: every item
    it read out and the suggested answer each carried, merged over what it said before, the newest SAID_KEPT kept. Not a
    move: `rev` stays. Refused for a driver the kind does not name (before anything is written when `kind` is given).
    No commit."""
    k = KINDS.get(kind) if kind is not None else None
    if k is not None and driver not in k.drivers:
        raise Refused(f"unknown driver {str(driver)[:20]!r}")
    begin_write(conn)
    r = row(conn, walk_id, kind=kind)
    if k is None and driver not in kind_of(r).drivers:          # with `kind` it was checked before the lock
        raise Refused(f"unknown driver {str(driver)[:20]!r}")
    d = drivers(r)
    old = (d.get(driver) or {}).get("said")
    old = dict(old) if isinstance(old, dict) else {}
    for x, v in (said or {}).items():
        old.pop(x, None)
        old[x] = v
    d[driver] = {"tray_rev": tray.rev(conn), "decided": sorted(tray.decided(conn)), "cursor": r["cursor_key"], "at": now_iso(),
                 "said": dict(list(old.items())[-SAID_KEPT:])}
    conn.execute("UPDATE walks SET drivers_json = ? WHERE id = ?", (json.dumps(d), walk_id))


# --- a session's walks (stage 2): ending them, listing them, the cursor, what was read out, the snapshot ---------------

def end_session(conn: sqlite3.Connection, session_id: int, why: str = "session_ended") -> int:
    """Ends every live walk of that session `why` (each through `_close`, so `cursor_rev` rises once each) and answers how
    many. The shared walk (session_id NULL) and every other session's walks are never touched; a session with no live walk
    writes nothing and answers 0. ValueError, nothing written, for a session id that is not a positive int (a caller's bug:
    0 or None would name the shared walk) or for a `why` a registered kind of one of those walks does not take (a walk of
    a kind nothing here registered is ended all the same: ending needs no hook). No commit."""
    if type(session_id) is not int or session_id < 1:
        raise ValueError("a session's walks are named by a positive session id")
    begin_write(conn)
    live_ = rows(conn, "SELECT id, kind FROM walks WHERE session_id = ? AND ended_at IS NULL ORDER BY id", (session_id,))
    for r in live_:
        k = KINDS.get(r["kind"])
        if k is not None and why not in k.ends:
            raise ValueError(f"unknown end {str(why)[:40]!r}")
    for r in live_:
        _close(conn, r["id"], why)
    return len(live_)


# A walk with no session (Review's) has no row to join; a NULL `ended_at` (a live walk, a session that never ended) compares
# as nothing, so only an ENDED walk of an ENDED session is ever named.
_PRUNABLE = ("SELECT w.id FROM walks w JOIN aloud_sessions s ON s.id = w.session_id "
             "WHERE w.kind IN (SELECT value FROM json_each(?)) AND w.ended_at < ? AND s.ended_at < ?")


def prune_ended(conn: sqlite3.Connection, kinds: tuple[str, ...], before: str) -> int:
    """Deletes the ENDED walks of `kinds` (each a registered kind that is not shared: a session's `list` and `one`) that ended
    before `before` (a stamp in `now_iso`'s form) and whose session (`walks.session_id`) has ended before it too, their
    `walk_items` first (foreign_keys is on). A live walk, a walk of a live session or of one that ended at or after `before`,
    and a walk with no session are never touched. ValueError, nothing written, for kinds given as one string or none, or a
    kind that is shared (Review's `review`: its pass is never pruned) or not registered. Inside the caller's write (it
    begins one when none is open); no commit. Answers how many walks were deleted."""
    if isinstance(kinds, str) or not kinds or not all(isinstance(k, str) for k in kinds):
        raise ValueError("prune_ended takes a tuple of kind names")
    for name in kinds:
        k = KINDS.get(name)
        if k is None or k.shared:
            raise ValueError(f"a {str(name)[:40]} walk is never pruned")
    if not isinstance(before, str) or not before:
        raise ValueError("prune_ended needs a stamp to prune before")
    begin_write(conn)
    args = (json.dumps(list(kinds)), before, before)
    conn.execute(f"DELETE FROM walk_items WHERE walk_id IN ({_PRUNABLE})", args)
    return conn.execute(f"DELETE FROM walks WHERE id IN ({_PRUNABLE})", args).rowcount


def of_session(conn: sqlite3.Connection, session_id: int) -> list[dict]:
    """Every walk of a session, live or ended, oldest first (whole rows). Reads only."""
    return rows(conn, "SELECT * FROM walks WHERE session_id = ? ORDER BY id", (session_id,))


def _front(state: str | None, cursor: str | None) -> str:
    if cursor and state == "checkpoint":
        return f"checkpoint:{cursor}"
    if cursor and state == "item":
        return cursor
    return state or "none"


def front(conn: sqlite3.Connection, walk_id: int) -> str:
    """The walk's STORED cursor in `aloud.session.front_of`'s format: "checkpoint:<key>", the key in front, else its state
    (end, empty); "none" for a walk that has ended or does not exist. Reads only."""
    r = conn.execute("SELECT state, cursor_key, ended_at FROM walks WHERE id = ?", (walk_id,)).fetchone()
    if r is None or r[2]:
        return "none"
    return _front(r[0], r[1])


def front_seen(conn: sqlite3.Connection, cfg: dict, today: date, walk_id: int) -> str:
    """The cursor as the plan draws it now (`read`), in `front`'s format: a cursor the stored row has not caught up with
    is where the screen has it. "none" for a walk that has ended, does not exist, or (a day-bound kind) is from another
    day. UnknownKind for a row of a kind nothing registered. Reads only."""
    r = rows(conn, "SELECT * FROM walks WHERE id = ?", (walk_id,))
    if not r or r[0]["ended_at"]:
        return "none"
    r = r[0]
    if kind_of(r).day_bound and r["day"] != today.isoformat():
        return "none"
    _, P = read(conn, cfg, today, r)
    return _front(P.state, P.cursor if P.state in ("item", "checkpoint") else None)


def mark_read(conn: sqlite3.Connection, walk_id: int, keys) -> None:
    """`read_at` on those of `keys` the walk holds whose `read_at` is empty (an earlier read stays as it was); a key it
    does not hold, or one that is not text, is passed over (one key may be given as a bare string). Not a move: `rev`
    stays. No commit."""
    ks = sorted({k for k in ((keys,) if isinstance(keys, str) else (keys or ())) if isinstance(k, str)})
    if not ks:
        return
    begin_write(conn)
    conn.execute("UPDATE walk_items SET read_at = ? WHERE walk_id = ? AND read_at IS NULL AND key IN (SELECT value FROM json_each(?))",
                 (now_iso(), walk_id, json.dumps(ks)))


def _task_id(key: str) -> int | None:
    k = str(key)
    return int(k[2:]) if k.startswith("t:") and k[2:].isdigit() and not k[2:].startswith("0") and len(k) <= 18 else None


def _session_own(conn: sqlite3.Connection, r: dict) -> dict:
    """What `views.changed_since` leaves out as the session's own doing (Ruling 6 of stage 2): the union of the own
    records (`own_json`) of EVERY walk of the walk's session, live or ended, in one statement (a walk with no session:
    its own record alone, no statement): {"rows": {(tray key, revision)}, "applied": {(task id, batch id, field)}}. So a Pin
    the owner made through a tap-focused `one` is his own in his working list too."""
    if r.get("session_id") is None:
        recs = [_own_of(r)]
    else:
        recs = [_own_of({"own_json": x}) for (x,) in conn.execute("SELECT own_json FROM walks WHERE session_id = ? AND own_json IS NOT NULL",
                                                                 (r["session_id"],))]
    out_rows: set = set()
    out_applied: set = set()
    for own in recs:
        for item, rec in own.items():
            if not isinstance(rec, dict):
                continue
            for tk, v in (rec.get("rows") or {}).items():
                if isinstance(v, list) and v:
                    out_rows.add((str(tk), v[0]))
            tid = _task_id(item)
            for entry in rec.get("applied") or []:
                if isinstance(entry, list) and len(entry) == 2 and isinstance(entry[1], list):
                    out_applied |= {(tid, entry[0], f) for f in entry[1]}
    return {"rows": out_rows, "applied": out_applied}


def _changed(conn: sqlite3.Connection, cfg: dict, r: dict, ids: list[int], view, tray_entries) -> set[int]:
    """The tasks among `ids` changed since the walk began by anything that is not the session's own doing
    (`_session_own`), read by `views.changed_since`, as `views.still` reads a list made earlier: APPLIED, a field of
    STILL_FIELDS or a link a batch applied after `started_at` and not undone, unless one of the session's walks recorded
    that batch and that field on that task as its own; STAGED, a tray row written after the stored view's `tray_rev` (else
    after `started_at`) that changes a compared field once laid over, unless it is a row one of the session's walks staged,
    at the revision it staged it (one someone replaced is theirs). So a row staged elsewhere reads as changed at once, as
    on every list since stage 0 (Ruling 8). Reads only; a fixed number of statements whatever the number of ids or
    Applies."""
    if not ids:
        return set()
    from . import relations
    want = json.dumps(sorted(set(ids)))
    since_rev = view.get("tray_rev") if isinstance(view, dict) and type(view.get("tray_rev")) is int else None
    rows_ = relations.annotate(conn, rows(conn, "SELECT * FROM tasks WHERE id IN (SELECT value FROM json_each(?)) ORDER BY id", (want,)), cfg)
    ch, _ = views.changed_since(conn, rows_, since=r["started_at"], since_rev=since_rev, skip=_session_own(conn, r),
                                compared_only=True, tray_entries=tray_entries)
    return {i for i, fs in ch.items() if fs}


def snapshot(conn: sqlite3.Connection, cfg: dict, today: date, walk_id: int) -> dict:
    """A session's walk (a `list` or a `one`) as the page and the voice read it, live or ended: {id, kind, rev,
    cursor_rev, state, cursor_key, ended, end_why, stepping, view (the stored view, or None), counts {total, waiting,
    passed, decided, closed, left, read}, items: [{key, n, task_id, state, changed, read}]} with the items in their stored
    order and `n` their 1-based place in it: an item is never removed from such a walk, so `n` never changes (a closed
    task keeps its place and its number). `state` and `cursor_key` as the plan draws them while the walk lives; once it
    has ended, `state` as stored and no cursor (as `front` answers "none"). `changed` (`_changed`): the task changed since
    the walk began by anything that is not the session's own doing (any of its walks', Ruling 6). NoWalk for no such walk; ValueError for a shared walk
    (Review's has its own View). Reads only, so it works on `PRAGMA query_only = ON`."""
    r = row(conn, walk_id)
    k = kind_of(r)
    if k.shared:
        raise ValueError(f"a {k.name} walk has no snapshot: it is read through its own view")
    stored = items(conn, r["id"])
    source = k.source(conn, cfg, today, r)
    tr = tray.read(conn)["entries"]
    P = plan(k, r, stored, source, tr, today, cfg=cfg)
    try:
        view = json.loads(r["view_json"]) if r["view_json"] else None
    except ValueError:
        view = None
    changed = _changed(conn, cfg, r, [t for t in (_task_id(it["key"]) for it in stored) if t is not None], view, tr)
    out_items = []
    for n, it in enumerate(sorted(stored, key=lambda x: (float(x["pos"]), x["key"])), start=1):
        tid = _task_id(it["key"])
        out_items.append({"key": it["key"], "n": n, "task_id": tid, "state": P.states.get(it["key"], "closed"),
                          "changed": tid in changed, "read": bool(it["read_at"])})
    counts = {"total": len(out_items), "read": sum(1 for x in out_items if x["read"])}
    for s in ("waiting", "passed", "decided", "closed"):
        counts[s] = sum(1 for x in out_items if x["state"] == s)
    counts["left"] = counts["waiting"] + counts["passed"]
    ended = bool(r["ended_at"])
    state = r["state"] if ended else P.state
    cursor = None if ended or state not in ("item", "checkpoint") else P.cursor
    return {"id": r["id"], "kind": r["kind"], "rev": r["rev"], "cursor_rev": r["cursor_rev"], "state": state,
            "cursor_key": cursor, "ended": ended, "end_why": r["end_why"], "stepping": bool(r["stepping"]), "view": view,
            "counts": counts, "items": out_items}
