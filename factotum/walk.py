"""The walk engine (the assistant, stage 1, design §5): an ordered list of item keys with one cursor, held on the server in
`walks` / `walk_items`, which the page, the connector, the stdio skill server and Review aloud move alike. Review's pass
is its first KIND (`review_pass.REVIEW`); later stages walk other lists of tasks with the same machinery.

A walk holds the ORDER and WHERE THE OWNER STANDS, never what an item says (every read builds the items from the kind's
`source`) and never what was decided (the tray's `decides` column through the kind's `state`). What is particular to a
kind reaches the engine only through its hooks (`Kind`): the engine imports none of `review_queue`, `review_pass`,
`suggestions`, `recommend` or `lifecycle`, and a hook looks its callee up when it is called, so a patched callee is
reached.

This module holds the kind, the plan of states (`plan`: a pure reading of a walk against its source and the tray) and
the reads. Every read writes nothing and works on a connection with `PRAGMA query_only = ON`."""
from __future__ import annotations

import json
import math
import sqlite3
from dataclasses import dataclass, field
from datetime import date
from typing import Callable

from . import definitions, review_decide, tray
from .db import rows

UNDECIDED = ("waiting", "passed")
SETTLED = ("decided", "answered")             # counted as decided for moving and counting
MOVES = ("next", "back", "goto", "first", "continue", "end")
MAX_ITEMS = 500                               # the most items one walk holds
SAID_KEPT = 40                                # what a driver last read out (with the answer each suggested), newest kept

Refused = review_decide.Refused
Gone = review_decide.Gone
Stale = review_decide.Stale

NOT_FOUND = "no walk {id}"                    # a walk asked for by id alone that does not exist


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
    """What is particular to one kind of walk. Every callable looks its own callee up when called."""
    name: str
    shared: bool                              # one live walk for every device, session_id NULL
    day_bound: bool                           # a write on another day's walk raises Ended; the next begin ends it another_day
    arrivals: bool                            # source items the walk does not hold arrive (False: only the keys given at begin)
    ends: tuple[str, ...]
    drivers: tuple[str, ...]
    words: dict[str, str]                     # not_found, ended, no_item, moved_meanwhile, not_group, not_member, …
    source: Callable[[sqlite3.Connection, dict, date, dict], dict]   # {"tasks": [entry], "cards": [entry]}, each entry with "key"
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


KINDS: dict[str, Kind] = {}


def register(kind: Kind) -> Kind:
    """Makes `kind` readable by its name. The same object again is nothing new; another kind under a name already
    registered is refused (ValueError): two modules must never share a name, or one would read the other's walks."""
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
    return {"t": "task", "s": "card", "g": "group"}.get(str(key)[:1], "task")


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
    entries = {e["key"]: e for e in list(source.get("tasks") or []) + list(source.get("cards") or [])}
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
