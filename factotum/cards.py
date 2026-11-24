"""The holding place (the assistant's design §5.12, stage 3): one table, `cards`, for what the assistant makes that is not a task
change. In stage 3 its one kind is `task`: a task the MODEL composed (its words were not one run of what the owner said) waits
here as a card until he accepts or discards it. It is never an `evidence` row, so the planner and Review never read it.

A card's title and body are a model's or a stranger's words (`others` 1): stored as given (the title one line, at most
TITLE_MAX; the body as `chat.clean_draft` keeps a draft), handed out as data with `from_others`, never said as Factotum's.

Accept is ONE batch through `batches.apply`: a `create` keyed `card:<id>` (Source "Assistant", cause {card, applied_by,
session}). History's undo of that batch drops the task, and the card then reads `waiting` again (derived, never written:
Planner's call 16); accepting it again reopens the dropped task in one batch, as Create on a Review suggestion card does
(`review_cards.card_changes`). Accept, discard and their undo are compare-and-set on `rev`. Waiting cards expire after
EXPIRE_DAYS; decided cards are pruned after the file-only `assistant.cards.keep_days` (`prune`, the nightly expire job)."""
from __future__ import annotations

import contextlib
import json
from datetime import datetime, timedelta, timezone

from . import batches
from .db import begin_write, now_iso

KINDS = ("task",)                                   # finding (stage 4) and prompt (stage 5) join later
STATES = ("waiting", "accepted", "discarded")
HOWS = ("tap", "said", "expired")                   # decided_how; a person decides by tap or said, the nightly job by expired
MADE_BY = ("assistant", "said", "reader")
TITLE_MAX = 80
REMINDERS_MAX = 3
EXPIRE_DAYS = 30
KEEP_DAYS = 90                                      # assistant.cards.keep_days (file-only); the example, the starter and the fixture say the same
KEEP_MAX = 3650
CREATED_SOURCE = "Assistant"                        # the Source of a task a card's accept makes

# Every fixed sentence of the holding place (the forbidden-words checks read this table: tests/test_holding_cards.py).
WORDS = {
    "gone": "That card is gone.",
    "stale": "That card changed just now, so nothing was done.",
    "not_waiting": "That card was already decided.",
    "nothing_to_undo": "That card has nothing to take back.",
}


class NoCard(LookupError):
    """No card with that id."""
    def __init__(self):
        super().__init__(WORDS["gone"])
        self.why = "gone"


class Stale(Exception):
    """The card is not as the caller saw it: `why` is stale (its `rev` moved), not_waiting (accept or discard of a card that
    was decided) or nothing_to_undo (undo of a card that waits)."""
    def __init__(self, why: str = "stale"):
        super().__init__(WORDS[why])
        self.why = why


_UNDONE = "c.batch_id IN (SELECT id FROM batches WHERE undone_at IS NOT NULL)"
_WAITING = f"(c.state = 'waiting' OR (c.state = 'accepted' AND {_UNDONE}))"


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def _out(cur, r) -> dict:
    d = dict(zip([x[0] for x in cur.description], r))
    undone = d.pop("_undone", None)
    if d["state"] == "accepted" and undone:
        d["state"] = "waiting"                      # its batch was undone (History, or the card's own undo): it waits again
    try:
        body = json.loads(d.get("body_json") or "{}")
    except ValueError:
        body = {}
    d["body"] = body if isinstance(body, dict) else {}
    d["from_others"] = ["title", "body"] if d.get("others") else []
    return d


def get(conn, card_id: int) -> dict | None:
    """The card, its body parsed and its `state` derived (an accepted card whose batch was undone reads waiting); None when
    there is none. `from_others` names the fields that are others' words. Reads only."""
    if type(card_id) is not int:
        return None
    cur = conn.execute("SELECT c.*, b.undone_at AS _undone FROM cards c LEFT JOIN batches b ON b.id = c.batch_id WHERE c.id = ?", (card_id,))
    r = cur.fetchone()
    return _out(cur, r) if r is not None else None


def waiting(conn, *, kinds=("task",), task_id=None, limit: int = 50) -> list[dict]:
    """The cards that wait (derived, as `get`), oldest first; of `kinds`, and about `task_id` when given. Reads only."""
    kinds = [k for k in kinds if k in KINDS]
    if not kinds:
        return []
    sql = (f"SELECT c.*, b.undone_at AS _undone FROM cards c LEFT JOIN batches b ON b.id = c.batch_id "
           f"WHERE {_WAITING} AND c.kind IN ({','.join('?' * len(kinds))})")
    args: list = list(kinds)
    if task_id is not None:
        sql += " AND c.task_id = ?"
        args.append(task_id)
    sql += " ORDER BY c.id LIMIT ?"
    args.append(max(1, min(200, int(limit))))
    cur = conn.execute(sql, args)
    return [_out(cur, r) for r in cur.fetchall()]


def _id_or_none(name: str, v):
    if v is not None and type(v) is not int:
        raise ValueError(f"{name} must be an integer")
    return v


def _reminders(given) -> list[dict]:
    """A card's reminders ({fire_at, label?, repeat?}), each checked as `batches` checks an add_reminder; ValueError else."""
    if given is None:
        return []
    if not isinstance(given, list) or len(given) > REMINDERS_MAX:
        raise ValueError(f"reminders must be a list of at most {REMINDERS_MAX}")
    out = []
    for r in given:
        if not isinstance(r, dict):
            raise ValueError("a reminder must be an object with fire_at")
        out.append({k: v for k, v in batches._reminder_fields({"fields": r}).items() if v is not None})
    return out


def make(w, kind: str, *, title: str, body: dict, made_by: str, cfg: dict, session_id=None, turn_seq=None, task_id=None,
         others: bool = True) -> int:
    """A waiting card; its id. `title`: one line, at most TITLE_MAX characters (cut); `body`: a task's draft, kept as
    `chat.clean_draft` keeps one (needs `cfg` for the projects and sizes), with its reminders checked. Inside the caller's
    write (begun here if none is open); no commit. ValueError for a kind, a maker, a title or a value it cannot hold."""
    from . import chat                                       # lazy: chat pulls in the MCP server and the runner
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}")
    if made_by not in MADE_BY:
        raise ValueError(f"made_by must be one of {MADE_BY}")
    t = " ".join(title.split())[:TITLE_MAX].rstrip() if isinstance(title, str) else ""
    if not t:
        raise ValueError("a card needs a title")
    if not isinstance(body, dict):
        raise ValueError("a card's body must be an object")
    kept = chat.clean_draft(w, cfg, body)
    rems = _reminders(body.get("reminders"))
    if rems:
        kept["reminders"] = rems
    for name, v in (("session_id", session_id), ("turn_seq", turn_seq), ("task_id", task_id)):
        _id_or_none(name, v)
    begin_write(w)
    cur = w.execute("INSERT INTO cards (kind, state, made_at, made_by, session_id, turn_seq, task_id, title, body_json, others, rev) "
                    "VALUES (?, 'waiting', ?, ?, ?, ?, ?, ?, ?, ?, 1)",
                    (kind, now_iso(), made_by, session_id, turn_seq, task_id, t, json.dumps(kept), 1 if others else 0))
    return cur.lastrowid


def _derive(cfg: dict, f: dict) -> dict:
    """What follows from the cleaned fields, as Create on a suggestion card does it: `due_is_datetime` from the due, no firm
    date without a date, the project's area."""
    from .sync_file import _clean_task_fields
    f = dict(f)
    if f.get("due"):
        f["due_is_datetime"] = 1 if "T" in str(f["due"]) else 0
    elif "due" in f:
        f["due"], f["hard"] = None, 0
    if "project" in f:
        f["area"] = _clean_task_fields(cfg, {"project": f["project"]}).get("area") if f["project"] else None
    return f


def _fields(conn, cfg: dict, card: dict, draft: dict | None) -> tuple[dict, dict, list | None]:
    """(the new task's fields: the card's body with the draft laid over it; the draft's own fields, for a reopen; the links),
    each part through `chat.clean_draft`."""
    from . import chat
    base = chat.clean_draft(conn, cfg, card["body"])
    over = chat.clean_draft(conn, cfg, draft) if draft is not None else {}
    if isinstance(draft, dict) and "name" in draft and not over.get("name"):
        raise ValueError("a task needs a name")
    links = over.pop("links", None) if "links" in over else base.pop("links", None)
    base.pop("links", None)
    f = dict(base, **over)
    f["name"] = f.get("name") or card["title"]
    if not f.get("due"):
        f.pop("due", None)
        f.pop("hard", None)
    return _derive(cfg, f), _derive(cfg, over), links


def accept(conn, cfg: dict, card_id, *, how: str, rev: int, today, draft: dict | None = None, device=None, session_id=None,
           lock=None) -> dict:
    """Accept a waiting task card in ONE batch (source `ui`, cause {card, applied_by: how, session}): a `create` keyed
    `card:<id>` with Source "Assistant", its fields the card's body with `draft` laid over it (both through
    `chat.clean_draft`), its links and reminders; or, when a create of this card was undone, the `reopen` of that dropped task
    with the draft as one `set`. The card's own write rides in the batch's transaction, compare-and-set on `rev`. Commits.
    {"status": "made" | "reopened" | "already", "task_id", "batch_id", "card"}; "already" (no batch) only when the card's task
    is open again by other means. Raises NoCard, Stale ("stale", "not_waiting"), ValueError; never writes an evidence row.
    `lock`: the API's commit_lock."""
    if how not in ("tap", "said"):
        raise ValueError("how must be tap or said")
    with lock or contextlib.nullcontext():
        try:
            begin_write(conn)
            card = get(conn, card_id)
            if card is None:
                raise NoCard()
            if card["rev"] != rev:
                raise Stale("stale")
            if card["state"] != "waiting":
                raise Stale("not_waiting")
            if card["kind"] != "task":
                raise ValueError("only a task card makes a task")
            f, over, links = _fields(conn, cfg, card, draft)
            key = f"card:{card_id}"
            t = conn.execute("SELECT id, status, closed_by FROM tasks WHERE source_key = ?", (key,)).fetchone()
            if t is None:
                create = dict(f, **({"links": links} if links else {}))
                ch = {"op": "create", "fields": create, "source_key": key, "created_source": CREATED_SOURCE}
                if card["body"].get("reminders"):
                    ch["reminders"] = card["body"]["reminders"]
                changes, status = [ch], "made"
            elif t[1] == "dropped" and t[2] == "undo":
                changes = [{"op": "reopen", "task_id": t[0]}] + ([{"op": "set", "task_id": t[0], "fields": over}] if over else []) + \
                          [{"op": "link", "task_id": t[0], "fields": l} for l in (links or [])]
                status = "reopened"
            else:
                changes, status = [], "already"
            n = conn.execute("UPDATE cards SET state = 'accepted', decided_at = ?, decided_by = ?, decided_how = ?, batch_id = NULL, rev = rev + 1 "
                             "WHERE id = ? AND rev = ?", (now_iso(), device, how, card_id, rev)).rowcount
            if n != 1:
                raise Stale("stale")
            if not changes:
                conn.commit()
                return {"status": status, "task_id": t[0], "batch_id": None, "card": get(conn, card_id)}
        except Exception:
            conn.rollback()
            raise
        res = batches.apply(conn, changes, "ui", today, cause={"card": card_id, "applied_by": how, "session": session_id})  # commits the card's write with it
        tid = res["created"][0] if status == "made" and res.get("created") else (t[0] if t is not None else None)
        if res["batch_id"] is None or tid is None:      # every change skipped: the card waits again, as it was
            begin_write(conn)
            conn.execute("UPDATE cards SET state = 'waiting', decided_at = NULL, decided_by = NULL, decided_how = NULL, rev = rev + 1 WHERE id = ?", (card_id,))
            conn.commit()
            raise ValueError(res["skipped"][0]["why"] if res.get("skipped") else "the task was not made")
        begin_write(conn)
        conn.execute("UPDATE cards SET batch_id = ? WHERE id = ?", (res["batch_id"], card_id))
        conn.commit()
        return {"status": status, "task_id": tid, "batch_id": res["batch_id"], "card": get(conn, card_id)}


def discard(w, card_id, *, how: str, rev: int, device=None) -> dict:
    """Discard a waiting card: state discarded, rev + 1. Inside the caller's write (begun here if none is open); no commit.
    Raises NoCard, Stale ("stale", "not_waiting"). The card as it now reads."""
    if how not in ("tap", "said"):
        raise ValueError("how must be tap or said")
    begin_write(w)
    card = get(w, card_id)
    if card is None:
        raise NoCard()
    if card["rev"] != rev:
        raise Stale("stale")
    if card["state"] != "waiting":
        raise Stale("not_waiting")
    w.execute("UPDATE cards SET state = 'discarded', decided_at = ?, decided_by = ?, decided_how = ?, rev = rev + 1 WHERE id = ? AND rev = ?",
              (now_iso(), device, how, card_id, rev))
    return get(w, card_id)


def undo_decision(conn, card_id, *, rev: int) -> dict:
    """Take back a card's decision, compare-and-set on `rev` (rev + 1): an accepted card's batch through `batches.undo` (which
    skips what changed since and says so; when nothing could be taken back the card stays accepted, status "kept"), a
    discarded card back to waiting. Commits. {"status": "undone" | "kept", "card", "undo"?}. Raises NoCard, Stale ("stale",
    "nothing_to_undo")."""
    try:
        begin_write(conn)
        card = get(conn, card_id)
        if card is None:
            raise NoCard()
        if card["rev"] != rev:
            raise Stale("stale")
        if card["state"] == "accepted" and card["batch_id"] is not None:
            conn.execute("UPDATE cards SET rev = rev + 1 WHERE id = ? AND rev = ?", (card_id, rev))
            res = batches.undo(conn, card["batch_id"])         # commits the rev with it, or rolls both back
            return {"status": "undone" if res["undone"] else "kept", "card": get(conn, card_id), "undo": res}
        if card["state"] == "discarded":
            conn.execute("UPDATE cards SET state = 'waiting', decided_at = NULL, decided_by = NULL, decided_how = NULL, rev = rev + 1 "
                         "WHERE id = ? AND rev = ?", (card_id, rev))
            conn.commit()
            return {"status": "undone", "card": get(conn, card_id)}
        raise Stale("nothing_to_undo")
    except Exception:
        conn.rollback()
        raise


def mark_said(w, card_id) -> None:
    """The card was said aloud now. Inside the caller's write; no commit."""
    begin_write(w)
    w.execute("UPDATE cards SET said_at = ? WHERE id = ?", (now_iso(), card_id))


def mark_heard(w, card_id) -> bool:
    """The card's sentence was heard (the holding page's report, or a typed turn): `heard_at` set the first time. False, and
    nothing written, when there is no such card or it does not wait. Inside the caller's write; no commit."""
    begin_write(w)
    card = get(w, card_id)
    if card is None or card["state"] != "waiting":
        return False
    w.execute("UPDATE cards SET heard_at = COALESCE(heard_at, ?) WHERE id = ?", (now_iso(), card_id))
    return True


def last_named(conn, session_id: int) -> int | None:
    """The card the session said last (`aloud_sessions.card_said_json`'s id), while that card waits; else None. Reads only."""
    r = conn.execute("SELECT card_said_json FROM aloud_sessions WHERE id = ?", (session_id,)).fetchone()
    if r is None or not r[0]:
        return None
    try:
        said = json.loads(r[0])
    except ValueError:
        return None
    cid = said.get("id") if isinstance(said, dict) else None
    card = get(conn, cid) if type(cid) is int else None
    return cid if card is not None and card["state"] == "waiting" else None


def keep_days(cfg) -> int:
    """The file-only `assistant.cards.keep_days`: an int from 1 to KEEP_MAX, else KEEP_DAYS."""
    node = cfg
    for part in ("assistant", "cards", "keep_days"):
        node = node.get(part) if isinstance(node, dict) else None
    return node if type(node) is int and 1 <= node <= KEEP_MAX else KEEP_DAYS


def prune(conn, *, now=None, keep: int) -> dict:
    """The nightly pass: a card waiting more than EXPIRE_DAYS (made before the cut, or waiting again after an undo before it)
    is discarded as `expired`; a decided card decided more than `keep` days ago is deleted (never one that waits again). Inside
    the caller's write (begun here if none is open); no commit. {"expired": n, "pruned": n}."""
    now = now or datetime.now(timezone.utc)
    begin_write(conn)
    stamp, cut, old = _iso(now), _iso(now - timedelta(days=EXPIRE_DAYS)), _iso(now - timedelta(days=keep))
    pruned = conn.execute("DELETE FROM cards WHERE decided_at < ? AND (state = 'discarded' OR (state = 'accepted' AND (batch_id IS NULL "
                          "OR batch_id NOT IN (SELECT id FROM batches WHERE undone_at IS NOT NULL))))", (old,)).rowcount
    expired = conn.execute("UPDATE cards SET state = 'discarded', decided_at = ?, decided_by = 'expiry', decided_how = 'expired', rev = rev + 1 "
                           "WHERE made_at < ? AND (state = 'waiting' OR (state = 'accepted' AND batch_id IN "
                           "(SELECT id FROM batches WHERE undone_at IS NOT NULL AND undone_at < ?)))", (stamp, cut, cut)).rowcount
    return {"expired": expired, "pruned": pruned}
