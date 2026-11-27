"""Task stats, stage 1a: the follow-up rows (design §4.3, §4.5). A row in `followups` is a question owed about a closed task:
how long it took (`took`) or why it went (`dropped`). This module is the one maker of rows in that table: the scheduler's
job (`make_rows`, with the catch-up `seed` it calls) and the toast's route (`toast_offer`). Whether a row is waiting is
read, never stored (`waiting_all`). Since stage 1f the first ten waiting (`waiting`) are Review's third kind of item, read
as keys (`waiting_keys`) and entries (`items`, `item`); nothing is stamped when one is shown. The table holds no task text.

Stage 1t adds the third kind, `tag`: a question about a finished task's tag that his own answers have not yet proven
(`doubt`, which reads only his answers through `trust` and the tags' derived state through `tags.state`, never anything a
model wrote), at most `tag_per_week` made a week and `tag_share` a day on Review. Its answer is the record Check tags
writes (`tag_stage`). This module reads tags (`tags.state`, `tags.lists`) and names no tag table."""
from __future__ import annotations

import json
import re
import sqlite3
from datetime import date, datetime, timedelta, timezone
from fractions import Fraction

from . import config as C, definitions, tags, task_records
from .dates import parse_date
from .db import get_settings, get_task, rows, set_setting

KINDS = ("took", "dropped", "tag")
SINCE_KEY = "state.followups.since_batch"      # the highest batch id the job has looked at; written at its first run
WHY = {"took": "close", "dropped": "drop"}     # a tag row's why: "close" (a close batch) or "tagged" (a tagging batch)
SIZE_RANK = {"L": 0, "M": 1, "S": 2, "XS": 3}  # the toast's order: the largest first, an unsized task last
_FAR = datetime.max.replace(tzinfo=timezone.utc)
# Stage 1t: the tag question's fixed answers; a kind named is "kind:<key>". What an entry offers is `answer_ids`.
TAG_ANSWERS = ("right", "not_right", "none", "unsure")
KIND = "kind:"
TAG_WHY = ("nothing_fits", "unproven", "weak")
TAG_LISTS = ("type", "signal")                 # the lists a tag question asks about; skills are never asked
TAG_LABELS = {"right": "the tag: right", "none": "the tag: no kind fits", "unsure": "the tag: not sure",
              "kind": "the tag: it was {name}", "not_signal": "the tag: not {name}",
              "type_row": "kind: {name}", "signal_row": "signals: {names}", "no_signals": "none"}
_RIGHT = Fraction(str(definitions.TAG_RIGHT))  # 4/5: "under 80 % right" compared in whole numbers
# Stage 1f: Review's third kind of item, `f:<kind>:<task id>`, and the answers it offers, in the order drawn and said.
ANSWERS = {"took": definitions.TIME_BUCKETS + (definitions.TIME_UNSURE,),
           "dropped": definitions.DROP_REASONS + ("unsure",),
           "tag": TAG_ANSWERS}                 # so no reader of ANSWERS[kind] raises; a tag entry offers `answer_ids`
KEY_RE = re.compile(r"f:(took|dropped|tag):([1-9][0-9]{0,15})")
SEEDED_KEY = "state.followups.seeded"          # the catch-up (spec 4.8.5), written once: {"at", "rows"}
CATCHUP_DAYS = 30                              # medium tasks closed this many days back join the catch-up


def _pos_int(cfg, key: str, default: int) -> int:
    v = C.get(cfg, key, None) if isinstance(cfg, dict) else None
    return v if isinstance(v, int) and not isinstance(v, bool) and v > 0 else default


def per_sitting(cfg) -> int:
    return _pos_int(cfg, "review.followups.per_sitting", definitions.FOLLOWUPS_PER_SITTING)


def keep_days(cfg) -> int:
    return _pos_int(cfg, "review.followups.keep_days", definitions.FOLLOWUPS_KEEP_DAYS)


def delay_minutes(cfg) -> int:
    return _pos_int(cfg, "review.followups.delay_minutes", definitions.FOLLOWUPS_DELAY_MINUTES)


def ask_per_day(cfg) -> int:
    return _pos_int(cfg, "stats.time.ask_per_day", definitions.ASK_PER_DAY)


def _whole(cfg, key: str, default: int) -> int:
    v = C.get(cfg, key, None) if isinstance(cfg, dict) else None
    return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else default


def tag_share(cfg) -> int:
    """`review.followups.tag_share`: at most this many tag questions on Review a day (0: none)."""
    return _whole(cfg, "review.followups.tag_share", definitions.FOLLOWUPS_TAG_SHARE)


def tag_per_week(cfg) -> int:
    """`review.followups.tag_per_week`: at most this many tag rows made in seven owner days (0: none made)."""
    return _whole(cfg, "review.followups.tag_per_week", definitions.FOLLOWUPS_TAG_PER_WEEK)


def _ask_on(cfg) -> bool:
    return bool(C.value(cfg, "stats.time.ask"))


def _at(stamp) -> datetime | None:
    """A stored stamp as an aware instant (one with no offset is UTC), or None for what is not one."""
    if not isinstance(stamp, str):
        return None
    try:
        d = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _day(stamp, cfg) -> date | None:
    """The owner's day of a stored stamp."""
    d = _at(stamp)
    return d.astimezone(definitions.owner_zone(cfg) or timezone.utc).date() if d else None


def _now(now_utc: datetime | None) -> datetime:
    n = now_utc or datetime.now(timezone.utc)
    return (n if n.tzinfo else n.replace(tzinfo=timezone.utc)).replace(microsecond=0)


def _has_steps(conn, task_id: int) -> bool:
    return conn.execute("SELECT 1 FROM relations WHERE dst = ? AND kind = 'part_of' AND removed_at IS NULL LIMIT 1", (task_id,)).fetchone() is not None


def _canvas_zero(conn, task_id: int) -> bool:
    r = conn.execute("SELECT zero_unsubmitted FROM canvas_states WHERE task_id = ?", (task_id,)).fetchone()
    return bool(r) and r[0] == 1


def _took_ok(conn, cfg, t: dict) -> bool:
    return definitions.took_eligible(t, cfg, has_steps=_has_steps(conn, t["id"]), canvas_zero=_canvas_zero(conn, t["id"]))


def _closed_to(conn, batch_id: int, status: str) -> list[int]:
    """The tasks this batch set to `status`, in the order it wrote them."""
    out: list[int] = []
    for r in conn.execute("SELECT task_id, new FROM changes WHERE batch_id = ? AND field = 'status' ORDER BY id", (batch_id,)):
        try:
            new = json.loads(r[1]) if r[1] is not None else None
        except (TypeError, ValueError):
            continue
        if new == status and r[0] not in out:
            out.append(r[0])
    return out


def make_rows(conn, cfg: dict, now_utc: datetime | None = None) -> str | None:
    """The scheduler's job; no commit. At its first run it marks the highest batch id there is and makes nothing. After that
    it walks the batches above the mark in id order while each was applied at least `review.followups.delay_minutes`
    before now, stops at the first that was not, passes over an undone one, and for each task such a batch closed reads the
    task as it is now: a `took` row when `stats.time.ask` is on and the task is eligible, a `dropped` row when the drop is.
    One row per task and kind, ever (INSERT OR IGNORE). "N questions made", or None when nothing was made. Each run starts
    with the catch-up (`seed`) while it has not been made; on that run the line adds "; N catch-up questions made"."""
    now = _now(now_utc)
    st = get_settings(conn)
    seeded = seed(conn, cfg, now) if SEEDED_KEY not in st and _ask_on(cfg) else 0
    mark = st.get(SINCE_KEY)
    if not isinstance(mark, int) or isinstance(mark, bool):
        top = conn.execute("SELECT COALESCE(MAX(id), 0) FROM batches").fetchone()[0]
        set_setting(conn, SINCE_KEY, int(top))
        return _made_line(0, seeded)
    cutoff = now - timedelta(minutes=delay_minutes(cfg))
    ask = _ask_on(cfg)
    stamp = now.isoformat()
    last, made = mark, 0
    asks_tags = tag_per_week(cfg) > 0                       # 1t: with the weekly cap at 0 the walk reads nothing for tags
    cands: dict[int, tuple[int, str]] = {}                  # 1t: task -> (batch, why) of its LAST walked event, in walk order
    for b in rows(conn, "SELECT id, source, created_at, applied_at, undone_at FROM batches WHERE id > ? ORDER BY id", (mark,)):
        when = _at(b["applied_at"]) or _at(b["created_at"])
        if when is not None and when > cutoff:
            break                                           # too young: this one and everything after it wait for a later run
        last = b["id"]
        if b["undone_at"]:
            continue
        for status, kind in (("done", "took"), ("dropped", "dropped")):
            for tid in _closed_to(conn, b["id"], status):
                if kind == "took" and asks_tags:
                    cands.pop(tid, None)
                    cands[tid] = (b["id"], "close")
                t = get_task(conn, tid)
                if not t:
                    continue
                ok = (ask and _took_ok(conn, cfg, t)) if kind == "took" else definitions.dropped_eligible(t, cfg)
                if ok:
                    made += conn.execute("INSERT OR IGNORE INTO followups (kind, task_id, made_at, why, batch_id) VALUES (?, ?, ?, ?, ?)",
                                         (kind, tid, stamp, WHY[kind], b["id"])).rowcount
        if asks_tags and b["source"] == "tagging":
            for (tid,) in conn.execute("SELECT task_id FROM changes WHERE batch_id = ? AND field = 'tags' GROUP BY task_id ORDER BY MIN(id)",
                                       (b["id"],)).fetchall():
                cands.pop(tid, None)
                cands[tid] = (b["id"], "tagged")
    if cands:
        made += _tag_rows(conn, cfg, now, cands)
    if last != mark:
        set_setting(conn, SINCE_KEY, last)
    return _made_line(made, seeded)


def _tag_rows(conn, cfg: dict, now: datetime, cands: dict[int, tuple[int, str]]) -> int:
    """Stage 1t, called by `make_rows` only, with the tasks the walk saw finished or tagged (each with the batch and the `why`
    of its last event); no commit. While fewer than `tag_per_week` tag rows were made in the last seven owner days (today and
    the six before), in walk order: a task still done, not closed by a merge or an undo, not a Canvas zero, closed (its owner
    day of `completed_at`) at most `keep_days` before today, with no live tag answer (Review's or Check tags') and no tag row
    ever, gets a row when `doubt` asks something; `asks_json` holds the list, the key and the code, never a name. A candidate
    passed over by the cap is never asked: the mark has moved on. First ONE read of the candidates' status: those not done
    (arrival tagging touches open tasks) are dropped before anything else is read, so a run with no finished candidate reads
    no week, no lists, no answers and no tags. Answers how many rows it made."""
    done = {r[0] for r in conn.execute("SELECT id FROM tasks WHERE status = 'done' AND id IN (SELECT value FROM json_each(?))",
                                       (json.dumps(list(cands)),)).fetchall()}
    cands = {tid: v for tid, v in cands.items() if tid in done}
    if not cands:
        return 0
    stamp = now.isoformat()
    today = _day(stamp, cfg)
    cap = tag_per_week(cfg)
    since = today - timedelta(days=6)
    made_week = sum(1 for (s,) in conn.execute("SELECT made_at FROM followups WHERE kind = 'tag'").fetchall()
                    if (d := _day(s, cfg)) is not None and d >= since)
    if made_week >= cap:
        return 0
    eff = tags.lists(cfg, conn)
    versions = {lst: tags.version(es) for lst, es in eff.items()}
    names = {lst: {e.key: e.name for e in es} for lst, es in eff.items()}
    proof = trust(conn, versions)
    st = tags.state(conn, list(cands))
    keep, made = keep_days(cfg), 0
    for tid, (batch_id, why) in cands.items():
        if made_week >= cap:
            break
        t = get_task(conn, tid)
        if not t or t["status"] != "done" or t.get("closed_by") in definitions.NOT_ASKED_CLOSERS or _canvas_zero(conn, tid):
            continue
        d = definitions.owner_day(t.get("completed_at"), cfg)
        if d is None or (today - d).days > keep:
            continue
        if task_records.answered(conn, tid, "tag"):
            continue
        if conn.execute("SELECT 1 FROM followups WHERE kind = 'tag' AND task_id = ?", (tid,)).fetchone():
            continue
        asks = doubt(st[tid], proof, versions, names)
        if asks is None:
            continue
        n = conn.execute("INSERT OR IGNORE INTO followups (kind, task_id, made_at, why, batch_id, asks_json) VALUES ('tag', ?, ?, ?, ?, ?)",
                         (tid, stamp, why, batch_id, json.dumps({"list": asks["list"], "key": asks["key"], "why": asks["why"]}))).rowcount
        made += n
        made_week += n
    return made


# --- the tag question's rule (stage 1t): his answers and the tags' derived state, never a model's words ------------------

_TAG_ANSWERS_SQL = ("SELECT a.answer, a.detail_json FROM task_answers a JOIN batches b ON b.id = a.batch_id WHERE a.kind = 'tag' "
                    "AND a.removed_batch_id IS NULL AND b.undone_at IS NULL ORDER BY a.at DESC, a.id DESC")


def _load(raw):
    try:
        return json.loads(raw) if isinstance(raw, str) and raw else None
    except ValueError:
        return None


def trust(conn, versions: dict) -> dict[tuple[str, str], tuple[int, int, int]]:
    """What his answers prove: {(list, key): (counted, right_newest, newest)} for the lists a tag question asks about (type,
    signal). ONE SELECT of the live tag answers (as `task_records.live` reads live: not removed, batch not undone), newest
    `at` first, then newest id; Check tags' and Review's alike, whose `detail_json` is {list: {"was", "now"}, "versions":
    {list: v}}. A row counts for (list, key) when its answer is not `unsure`, `key` is in `was`, and the version it names
    for the list is today's (`versions[list]`): an answer under an earlier wording of the list proves nothing. Right: for
    `type`, `now == was`; for `signal`, `key in now`. `newest` = min(counted, TAG_NEWEST), `right_newest` the right ones
    among those newest. A part of a detail that is not of that shape is skipped."""
    out: dict[tuple[str, str], tuple[int, int, int]] = {}
    for answer, raw in conn.execute(_TAG_ANSWERS_SQL).fetchall():
        if answer == "unsure":
            continue
        d = _load(raw)
        vers = d.get("versions") if isinstance(d, dict) else None
        if not isinstance(vers, dict):
            continue
        for lst in TAG_LISTS:
            part = d.get(lst)
            v = vers.get(lst)
            if not isinstance(part, dict) or not isinstance(v, str) or v != versions.get(lst):
                continue
            was, now = part.get("was"), part.get("now")
            if not isinstance(was, list) or not isinstance(now, list):
                continue
            for key in dict.fromkeys(k for k in was if isinstance(k, str)):
                right = now == was if lst == "type" else key in now
                counted, r, n = out.get((lst, key), (0, 0, 0))
                if counted < definitions.TAG_NEWEST:
                    r, n = r + bool(right), n + 1
                out[(lst, key)] = (counted + 1, r, n)
    return out


def _doubt_of(proof: dict, lst: str, key: str) -> str | None:
    """"unproven" under TAG_PROVEN counted answers, "weak" when under TAG_RIGHT of the newest are right (whole numbers), else
    None."""
    counted, right, newest = proof.get((lst, key), (0, 0, 0))
    if counted < definitions.TAG_PROVEN:
        return "unproven"
    if right * _RIGHT.denominator < newest * _RIGHT.numerator:
        return "weak"
    return None


def doubt(st: dict, trust_: dict, versions: dict, names: dict) -> dict | None:
    """The tag question one task's tags call for (§4.8.12), or None; pure. `st` is the task's `tags.state` ({list:
    ListState}); a list is asked about only while it is set, not his, and tagged against today's version of the list
    (`versions`); `names` is {list: {key: name}} of the effective lists. First that holds: the kind set empty ("nothing_fits");
    the one kind, in the effective list, unproven or weak; else the first signal (live order) in the effective list that is
    unproven or weak. Skills are never asked. {"list", "key", "why", "name", "version", "keys", "names"}: `name` the key's
    configured name (None for nothing fits), `keys` the list's live keys now, `names` {key: name} of those in the list."""
    def model(lst):
        s = st.get(lst) if isinstance(st, dict) else None
        return s if s is not None and s.set and not s.owner and s.version is not None and s.version == versions.get(lst) else None

    def asks(lst, key, why):
        s, known = st[lst], names.get(lst, {})
        return {"list": lst, "key": key, "why": why, "name": known.get(key) if key is not None else None, "version": s.version,
                "keys": list(s.keys), "names": {k: known[k] for k in s.keys if k in known}}
    s = model("type")
    if s is not None:
        if s.keys == ():
            return asks("type", None, "nothing_fits")
        if len(s.keys) == 1 and s.keys[0] in names.get("type", {}):
            why = _doubt_of(trust_, "type", s.keys[0])
            if why:
                return asks("type", s.keys[0], why)
    s = model("signal")
    if s is not None:
        for k in s.keys:
            if k in names.get("signal", {}):
                why = _doubt_of(trust_, "signal", k)
                if why:
                    return asks("signal", k, why)
    return None


def tag_asked(conn) -> set[int]:
    """The tasks with a `followups` row of kind tag, answered or not, waiting or long gone: Check tags never samples one
    (`tagging._check_pool`), so Review and Check tags never ask about one task twice. One SELECT."""
    return {r[0] for r in conn.execute("SELECT task_id FROM followups WHERE kind = 'tag'").fetchall()}


def _made_line(made: int, seeded: int) -> str | None:
    """The job's line in the Log: "N questions made", "M catch-up questions made" on the seeding run, both joined by "; "
    when both are some; None when neither is."""
    parts = ([f"{made} questions made"] if made else []) + ([f"{seeded} catch-up questions made"] if seeded else [])
    return "; ".join(parts) or None


def seed(conn, cfg: dict, now_utc: datetime) -> int:
    """The catch-up (spec 4.8.5), called only by `make_rows`, while `SEEDED_KEY` is unset and `stats.time.ask` is on; no
    commit. `took` rows marked `catchup`, made now (so their three weeks run from the seed and they wait for the owner's
    next day), with no batch: first every finished large task that `_took_ok` passes, newest close first (no close day
    last), then the finished medium ones closed within CATCHUP_DAYS before the owner's today, newest first; inserted in
    that order, so their ids order them. Writes `SEEDED_KEY` = {"at", "rows"}; answers how many rows it made."""
    now = _now(now_utc)
    stamp = now.isoformat()
    today = _day(stamp, cfg)
    since = today - timedelta(days=CATCHUP_DAYS)

    def newest(ts):
        return sorted(ts, key=lambda t: (parse_date(t.get("completed_at")) is None, -(parse_date(t.get("completed_at")) or date.min).toordinal(), -t["id"]))

    done = rows(conn, "SELECT * FROM tasks WHERE status = 'done' AND effort IN ('L', 'M') ORDER BY id")
    large = [t for t in done if t["effort"] == "L" and _took_ok(conn, cfg, t)]
    medium = [t for t in done if t["effort"] == "M" and (parse_date(t.get("completed_at")) or date.min) >= since and _took_ok(conn, cfg, t)]
    n = 0
    for t in newest(large) + newest(medium):
        n += conn.execute("INSERT OR IGNORE INTO followups (kind, task_id, made_at, why, batch_id) VALUES ('took', ?, ?, 'catchup', NULL)",
                          (t["id"], stamp)).rowcount
    set_setting(conn, SEEDED_KEY, {"at": stamp, "rows": n})
    return n


def _still(r: dict) -> bool:
    """Whether the row's task is still in its kind's state (a tag row: still done, as a took row, and not merge or undo
    closed; whether its tag is still the model's is `_tag_now`)."""
    if r["kind"] == "took":
        return r["status"] == "done" and r["zero"] != 1
    if r["kind"] == "tag":
        return r["status"] == "done" and r["zero"] != 1 and r["closed_by"] not in definitions.NOT_ASKED_CLOSERS
    return r["status"] == "dropped" and r["closed_by"] not in definitions.NOT_ASKED_CLOSERS


_ROWS = ("SELECT f.id, f.kind, f.task_id, f.made_at, f.why, f.batch_id, f.toast_at, f.asks_json, t.status, t.closed_by, "
         "cs.zero_unsubmitted AS zero FROM followups f JOIN tasks t ON t.id = f.task_id "
         "LEFT JOIN canvas_states cs ON cs.task_id = f.task_id")


def _asked(r: dict, cfg: dict, today: date, ask: bool, keep: int) -> bool:
    """Whether the row's question is still one that would be asked today, answered or not: its kind's switch (`took`:
    `stats.time.ask`), the owner's day of `made_at` before `today` and at most `keep` days before it, its task still in
    the kind's state. A tag row also needs `_tag_now` (read only for the rows that pass this)."""
    if r["kind"] == "took" and not ask:
        return False
    d = _day(r["made_at"], cfg)
    return d is not None and d < today and (today - d).days <= keep and _still(r)


def _row_asks(raw) -> dict | None:
    """A tag row's `asks_json` ({"list", "key", "why"}), or None when it is not of that shape."""
    a = _load(raw)
    if not isinstance(a, dict) or a.get("list") not in TAG_LISTS or a.get("why") not in TAG_WHY:
        return None
    key = a.get("key")
    if not (isinstance(key, str) or (key is None and a["list"] == "type")):
        return None
    return {"list": a["list"], "key": key, "why": a["why"]}


def _tag_ctx(conn, cfg: dict, tag_rows: list[dict]) -> dict | None:
    """What the tag rows that passed `_asked` are checked against, read ONCE per call and only when there is one: the
    effective lists (one SELECT) and the tasks' `tags.state` (two)."""
    if not tag_rows:
        return None
    eff = tags.lists(cfg, conn)
    return {"st": tags.state(conn, [r["task_id"] for r in tag_rows]),
            "versions": {lst: tags.version(es) for lst, es in eff.items()},
            "names": {lst: {e.key: e.name for e in es} for lst, es in eff.items()},
            "kinds": [{"key": e.key, "name": e.name} for e in eff["type"]]}


def _tag_now(r: dict, ctx: dict | None) -> dict | None:
    """The tag row's question as it stands, or None when it is no longer asked: its list still set, not his, tagged against
    today's version of the list, and the asked tag still the model's (for `type` its keys exactly (key,), or () for nothing
    fits; for `signal` the key among its keys), the key still in the effective list. The asks of `doubt` (name, version,
    keys, names) with the row's why."""
    a = _row_asks(r.get("asks_json"))
    if a is None or ctx is None:
        return None
    s = ctx["st"].get(r["task_id"], {}).get(a["list"])
    known = ctx["names"].get(a["list"], {})
    if s is None or not s.set or s.owner or s.version is None or s.version != ctx["versions"].get(a["list"]):
        return None
    key = a["key"]
    if a["list"] == "type":
        ok = s.keys == () if key is None else (s.keys == (key,) and key in known)
    else:
        ok = key in s.keys and key in known
    if not ok:
        return None
    return {"list": a["list"], "key": key, "name": known.get(key) if key is not None else None, "why": a["why"],
            "version": s.version, "keys": list(s.keys), "names": {k: known[k] for k in s.keys if k in known}}


def still_asked(conn, cfg: dict, today: date, key) -> bool:
    """Whether the follow-up `key` ("f:took:412") is still a question that would be asked (`_asked`, and for a tag row
    `_tag_now`), whether or not it is among today's ten and whether or not it was answered: what `tray.changes_for` checks
    before it writes an answer staged on Review (stage 1f's fix pass). False for a key `parse_key` refuses, a task with no
    row of that kind, and a database file with no table of 1a's. Reads only."""
    p = parse_key(key)
    if p is None:
        return False
    try:
        found = rows(conn, _ROWS + " WHERE f.kind = ? AND f.task_id = ?", p)
    except sqlite3.OperationalError as e:
        if "no such table" in str(e):
            return False
        raise
    ask, keep = _ask_on(cfg), keep_days(cfg)
    found = [r for r in found if _asked(r, cfg, today, ask, keep)]
    ctx = _tag_ctx(conn, cfg, [r for r in found if r["kind"] == "tag"])
    return any(r["kind"] != "tag" or _tag_now(r, ctx) is not None for r in found)


def waiting_all(conn, cfg: dict, today: date) -> list[dict]:
    """Every waiting row, in the one order `(catch-up last, made_at, id)`; reads only. A row waits while its kind has no live
    answer, its task is still in the kind's state, the owner's day of `made_at` is before `today` and at most
    `review.followups.keep_days` before it, and, for `took`, while `stats.time.ask` is on; a tag row while `_tag_now` asks
    it, and it carries `asks` (and `kinds`, the effective kinds {key, name} in list order, when it asks about the kind).
    With no tag row in the window the statements are as before 1t."""
    ask, keep = _ask_on(cfg), keep_days(cfg)
    found = [r for r in rows(conn, _ROWS + f" WHERE f.kind IN ({','.join('?' * len(KINDS))})", KINDS) if _asked(r, cfg, today, ask, keep)]
    ctx = _tag_ctx(conn, cfg, [r for r in found if r["kind"] == "tag"])
    out = []
    for r in found:
        asks = _tag_now(r, ctx) if r["kind"] == "tag" else None
        if (r["kind"] == "tag" and asks is None) or task_records.answered(conn, r["task_id"], r["kind"]):
            continue
        o = {k: r[k] for k in ("id", "kind", "task_id", "made_at", "why", "batch_id", "toast_at")}
        if asks is not None:
            o["asks"] = asks
            if asks["list"] == "type":
                o["kinds"] = [dict(k) for k in ctx["kinds"]]
        out.append(o)
    out.sort(key=lambda r: (r["why"] == "catchup", _at(r["made_at"]) or _FAR, r["id"]))
    return out


def _answered_today(conn, cfg: dict, today: date) -> int:
    """The live tag answers given on Review (`how` review) whose owner day of `at` is today. One SELECT."""
    return sum(1 for (s,) in conn.execute("SELECT a.at FROM task_answers a JOIN batches b ON b.id = a.batch_id WHERE a.kind = 'tag' "
                                          "AND a.how = 'review' AND a.removed_batch_id IS NULL AND b.undone_at IS NULL").fetchall()
               if _day(s, cfg) == today)


def waiting(conn, cfg: dict, today: date) -> list[dict]:
    """Review's source since 1f: `waiting_all` in its order, at most `review.followups.per_sitting`; since 1t a tag row is
    kept only while the tag rows kept are fewer than `tag_share` less the tag answers given on Review today, so an Apply in
    the middle of a sitting never lets a third in (the answers are read only when a tag row waits)."""
    n = per_sitting(cfg)
    every = waiting_all(conn, cfg, today)
    if not any(r["kind"] == "tag" for r in every):
        return every[:n]
    left = max(0, tag_share(cfg) - _answered_today(conn, cfg, today))
    out: list[dict] = []
    for r in every:
        if len(out) >= n:
            break
        if r["kind"] == "tag":
            if left <= 0:
                continue
            left -= 1
        out.append(r)
    return out


# --- Review's third kind of item (stage 1f): the ten as keys and entries, read through `waiting` only -----------------

def key_of(kind: str, task_id: int) -> str:
    """A follow-up's Review key: "f:took:412"."""
    return f"f:{kind}:{task_id}"


def parse_key(key) -> tuple[str, int] | None:
    """("took", 412) for a follow-up key, None for anything else."""
    m = KEY_RE.fullmatch(key) if isinstance(key, str) else None
    return (m.group(1), int(m.group(2))) if m else None


def _ten(conn, cfg: dict, today: date) -> list[dict]:
    """`waiting`, or [] on a database file with no table of 1a's (an older file the frozen harness may build)."""
    try:
        return waiting(conn, cfg, today)
    except sqlite3.OperationalError as e:
        if "no such table" in str(e):
            return []
        raise


def waiting_keys(conn, cfg: dict, today: date) -> list[str]:
    """The keys of the ten waiting today, in their order: what every count adds. Reads only."""
    return [key_of(r["kind"], r["task_id"]) for r in _ten(conn, cfg, today)]


def _entry(r: dict, t: dict, order: int) -> dict:
    reason = f"followup_{r['kind']}"
    closed = parse_date(t.get("completed_at"))
    about = {"id": t["id"], "name": t.get("name"), "effort": t.get("effort"), "project": t.get("project"), "status": t.get("status"),
             "closed_on": closed.isoformat() if closed else None, "context": t.get("context")}
    e = {"key": key_of(r["kind"], t["id"]), "followup": r["kind"], "about": about, "why": r["why"], "order": order,
         "reasons": [reason], "primary": reason, "recommendation": None, "rec_held": None, "evidence_lines": []}
    if r["kind"] == "tag":
        e["asks"] = dict(r["asks"], keys=list(r["asks"]["keys"]), names=dict(r["asks"]["names"]))
        if "kinds" in r:
            e["kinds"] = [dict(k) for k in r["kinds"]]
    return e


def items(conn, cfg: dict, today: date) -> list[dict]:
    """Review's source of follow-ups: the ten of `waiting`, in their order, each as an entry {key, followup, about: {id,
    name, effort, project, status, closed_on, context}, why, order, reasons, primary, recommendation, rec_held,
    evidence_lines}, and no `task` key (so nothing that asks "is this a task item" takes it for one). A tag entry (1t)
    also has `asks` {list, key, name, why, version, keys, names} and, when it asks about the kind, `kinds` [{key, name}] in
    the effective list's order; its reason is `followup_tag`. A row whose task is gone is left out. Built in memory, never
    stored. Reads only."""
    out = []
    for i, r in enumerate(_ten(conn, cfg, today)):
        t = get_task(conn, r["task_id"])
        if t:
            out.append(_entry(r, t, i))
    return out


def item(conn, cfg: dict, today: date, key: str) -> dict | None:
    """One entry of `items`, only while its question is among the ten waiting today, else None. Reads only."""
    if parse_key(key) is None:
        return None
    return next((e for e in items(conn, cfg, today) if e["key"] == key), None)


def stage_entry(kind: str, task_id: int, answer: str) -> dict:
    """The tray entry an answer stages (Review's rule, stage 1f): a `time_answer` for `took`, a `followup_answer` for
    `dropped`, labelled with History's words."""
    if kind == "took":
        return {"task_id": task_id, "op": "time_answer", "fields": {"bucket": answer, "how": "review"},
                "label": "your time: " + definitions.TIME_LABELS[answer]}
    return {"task_id": task_id, "op": "followup_answer", "fields": {"kind": "dropped", "answer": answer, "how": "review"},
            "label": "why it went: " + definitions.DROP_LABELS[answer]}


def answer_ids(entry) -> tuple[str, ...]:
    """What a follow-up entry offers, in order: `took` / `dropped` their ANSWERS; a tag question about the one kind
    ("right", "not_right", "unsure") then each kind as "kind:<key>"; about a signal the three alone; "nothing fits" the kinds,
    then "none" and "unsure". A tag entry without its `asks` offers the four fixed answers."""
    kind = entry.get("followup") if isinstance(entry, dict) else None
    if kind != "tag":
        return tuple(ANSWERS.get(kind, ()))
    a = entry.get("asks")
    if not isinstance(a, dict):
        return TAG_ANSWERS
    kinds = tuple(KIND + k["key"] for k in entry.get("kinds") or ())
    if a.get("list") == "signal":
        return ("right", "not_right", "unsure")
    if a.get("key") is None:
        return kinds + ("none", "unsure")
    return ("right", "not_right", "unsure") + kinds


def tag_stage(entry: dict, option: str) -> list[tuple[str, dict]] | None:
    """The tray rows an answer to a tag question stages, in order, as (row key, tray entry); pure. The record row is a
    `followup_answer` of kind tag, how review, whose detail is Check tags' shape {list: {"was", "now"}, "versions": {list:
    version}}; a kind he names that is not the filed one (or any kind, on "nothing fits") adds the `tag` row that makes it
    his, and "not right" on a signal adds the row that leaves it out. None for an option the entry does not offer
    (`answer_ids`) and for "not right" on a question about the kind (the caller refuses: which kind is it?)."""
    if not isinstance(entry, dict) or entry.get("followup") != "tag" or not isinstance(entry.get("asks"), dict):
        return None
    if not isinstance(option, str) or option not in answer_ids(entry):
        return None
    a = entry["asks"]
    tid, key, lst = entry["about"]["id"], entry["key"], a["list"]
    was = list(a["keys"]) if lst == "type" else [a["key"]]

    def record(answer, now, label):
        det = {"kind": "tag", "answer": answer, "how": "review",
               "detail": {lst: {"was": was, "now": now}, "versions": {lst: a["version"]}}}
        return (key, {"task_id": tid, "op": "followup_answer", "fields": det, "label": label})
    if option == "unsure":
        return [record("unsure", list(was), TAG_LABELS["unsure"])]
    if option == "right" or option == "none" or (option.startswith(KIND) and option[len(KIND):] == a["key"]):
        return [record("right", list(was), TAG_LABELS["none" if option == "none" else "right"])]
    if option.startswith(KIND):
        k = option[len(KIND):]
        name = next(x["name"] for x in entry["kinds"] if x["key"] == k)
        return [record("not_right", [k], TAG_LABELS["kind"].format(name=name)),
                (f"{tid}:tags:type", {"task_id": tid, "op": "tag", "fields": {"lists": {"type": [k]}},
                                      "label": TAG_LABELS["type_row"].format(name=name)})]
    if option == "not_right" and lst == "signal":
        names = a.get("names") or {}
        rest = [x for x in a["keys"] if x != a["key"] and x in names]
        return [record("not_right", [], TAG_LABELS["not_signal"].format(name=a["name"])),
                (f"{tid}:tags:signal", {"task_id": tid, "op": "tag", "fields": {"lists": {"signal": rest}},
                                        "label": TAG_LABELS["signal_row"].format(names=", ".join(names[x] for x in rest) or TAG_LABELS["no_signals"])})]
    return None


def toast_offer(conn, cfg: dict, batch_id: int, now_utc: datetime | None = None) -> dict | None:
    """The toast's route; no commit. Which task of a `ui` batch to ask how long it took, at most `stats.time.ask_per_day`
    a day where the owner is: among the tasks this batch set to done that are still done, eligible, unanswered and never
    offered, the largest first, then the oldest. Its `took` row is made or given `toast_at`. {"task_id", "name"} or None."""
    if not _ask_on(cfg) or not isinstance(batch_id, int) or isinstance(batch_id, bool):
        return None
    b = conn.execute("SELECT source, undone_at FROM batches WHERE id = ?", (batch_id,)).fetchone()
    if b is None or b["undone_at"] or b["source"] != "ui":
        return None
    now = _now(now_utc)
    today = _day(now.isoformat(), cfg)
    shown = sum(1 for (s,) in conn.execute("SELECT toast_at FROM followups WHERE toast_at IS NOT NULL") if _day(s, cfg) == today)
    if shown >= ask_per_day(cfg):
        return None
    cands = []
    for tid in _closed_to(conn, batch_id, "done"):
        t = get_task(conn, tid)
        if not t or t["status"] != "done" or not _took_ok(conn, cfg, t) or task_records.answered(conn, tid, "took"):
            continue
        if conn.execute("SELECT 1 FROM followups WHERE kind = 'took' AND task_id = ? AND toast_at IS NOT NULL", (tid,)).fetchone():
            continue
        cands.append(t)
    if not cands:
        return None
    t = min(cands, key=lambda t: (SIZE_RANK.get(t.get("effort"), len(SIZE_RANK)), _at(t.get("created_at")) or _FAR, t["id"]))
    stamp = now.isoformat()
    conn.execute("INSERT INTO followups (kind, task_id, made_at, why, batch_id, toast_at) VALUES ('took', ?, ?, ?, ?, ?) "
                 "ON CONFLICT (kind, task_id) DO UPDATE SET toast_at = excluded.toast_at",
                 (t["id"], stamp, WHY["took"], batch_id, stamp))
    return {"task_id": t["id"], "name": t["name"]}
