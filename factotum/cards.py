"""The holding place (the assistant's design §5.12, stage 3): one table, `cards`, for what the assistant makes that is not a task
change. In stage 3 its one kind is `task`: a task the MODEL composed (its words were not one run of what the owner said) waits
here as a card until he accepts or discards it. It is never an `evidence` row, so the planner and Review never read it.

A card's title is a model's or a stranger's words (`others` 1): stored as given (one line, at most TITLE_MAX), handed out
as data with `from_others`, never said as Factotum's. A task card's body is an ALLOWLIST (`allowed`): the name IS the title,
a day, a configured project, at most one bare reminder ahead; nothing else survives `make`, and `accept` checks it again, so
what an accept makes is exactly what the card said.

Accept is ONE batch through `batches.apply`: a `create` keyed `card:<id>` (Source "Assistant", cause {card, applied_by,
session}). History's undo of that batch drops the task, and the card then reads `waiting` again (derived, never written:
Planner's call 16); accepting it again reopens the dropped task in one batch, as Create on a Review suggestion card does
(`review_cards.card_changes`). Accept, discard and their undo are compare-and-set on `rev`. Waiting cards expire after
EXPIRE_DAYS; decided cards are pruned after the file-only `assistant.cards.keep_days` (`prune`, the nightly expire job).

A `prompt` card (stage 5) holds only its hand-off's id (`prompt_body`); it never expires; accepting it keeps it and never sends
(only the owner's tap on Send does, `api.handoff_send`); discarding it discards its hand-off while that is a draft."""
from __future__ import annotations

import contextlib
import json
import re
from datetime import date, datetime, timedelta, timezone

from . import batches, config as C
from .db import begin_write, now_iso

KINDS = ("task", "finding", "prompt")               # a finding: what a web lookup came back with (stage 4); a prompt: a hand-off's draft (stage 5)
STATES = ("waiting", "accepted", "discarded")
HOWS = ("tap", "said", "expired")                   # decided_how; a person decides by tap or said, the nightly job by expired
MADE_BY = ("assistant", "said", "reader")
TITLE_MAX = 80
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
    "reminder_not_set": "The reminder was not set.",
    "sent": "That prompt was sent, so its card stays.",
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


# A task card's batch: the one its accept stored, else (the accept's batch committed and the process ended before the card's
# second write stored its id: stage 3's carried crash window) the newest batch made since that accept whose cause names the
# card. Derived on every read, so the window is closed without writing anything. Since 2026-12-11 the accept stores the id in
# the batch's own transaction, so only a row an older build left needs this.
_BATCH = ("COALESCE(c.batch_id, CASE WHEN c.kind = 'task' AND c.state = 'accepted' THEN (SELECT MAX(b2.id) FROM batches b2 "
          "WHERE b2.created_at >= c.decided_at AND json_valid(b2.cause_json) AND json_extract(b2.cause_json, '$.card') = c.id) END)")
_UNDONE = f"{_BATCH} IN (SELECT id FROM batches WHERE undone_at IS NOT NULL)"
_WAITING = f"(c.state = 'waiting' OR (c.state = 'accepted' AND {_UNDONE}))"


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def _out(cur, r) -> dict:
    d = dict(zip([x[0] for x in cur.description], r))
    undone = d.pop("_undone", None)
    found = d.pop("_batch", None)
    if d.get("batch_id") is None and found is not None:
        d["batch_id"] = found                       # the accept's batch, found by its cause (the crash window, above)
    if d["state"] == "accepted" and undone:
        d["state"] = "waiting"                      # its batch was undone (History, or the card's own undo): it waits again
    try:
        body = json.loads(d.get("body_json") or "{}")
    except ValueError:
        body = {}
    d["body"] = body if isinstance(body, dict) else {}
    if d.get("kind") == "finding":
        d["body"] = finding_body(d["body"])           # what another writer left in the row is cut back on every read
    elif d.get("kind") == "prompt":
        d["body"] = prompt_body(d["body"])
    d["from_others"] = ["title", "body"] if d.get("others") else []
    return d


def get(conn, card_id: int) -> dict | None:
    """The card, its body parsed and its `state` derived (an accepted card whose batch was undone reads waiting); None when
    there is none. `from_others` names the fields that are others' words. Reads only."""
    if type(card_id) is not int:
        return None
    cur = conn.execute(f"SELECT c.*, {_BATCH} AS _batch, b.undone_at AS _undone FROM cards c LEFT JOIN batches b ON b.id = {_BATCH} WHERE c.id = ?",
                       (card_id,))
    r = cur.fetchone()
    return _out(cur, r) if r is not None else None


def waiting(conn, *, kinds=("task",), task_id=None, limit: int = 50) -> list[dict]:
    """The cards that wait (derived, as `get`), oldest first; of `kinds`, and about `task_id` when given. Reads only."""
    kinds = [k for k in kinds if k in KINDS]
    if not kinds:
        return []
    sql = (f"SELECT c.*, {_BATCH} AS _batch, b.undone_at AS _undone FROM cards c LEFT JOIN batches b ON b.id = {_BATCH} "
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


# A task card's body is this allowlist and nothing else (fix round 1 of Task 2): what an accept makes is what the card SAID.
# The owner hears only the title, so the name IS the title; a day said; a configured project; at most one bare reminder ahead.
BODY_KEYS = ("name", "due", "project", "reminders")
_DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_AT = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}")


def _owner_now(cfg: dict, now) -> datetime:
    """The owner's clock, naive (as a reminder's fire_at is stored): `now` when given, else `reminders.local_now`."""
    if now is not None:
        return now.replace(tzinfo=None)
    from .reminders import local_now
    return local_now(cfg)


def _fire_at(v, now: datetime) -> str | None:
    """A reminder's time kept only as `YYYY-MM-DDTHH:MM`, strictly after `now` and within a year (as `review_mcp._remind_at`
    bounds a spoken one); else None."""
    if not isinstance(v, str) or not _AT.fullmatch(v):
        return None
    try:
        t = datetime.fromisoformat(v)
    except ValueError:
        return None
    return v if now < t <= now + timedelta(days=366) else None


def allowed(cfg: dict, title: str, body, now: datetime) -> tuple[dict, bool]:
    """(a task card's body on the allowlist, whether a reminder it asked for was not kept). `name` is `title`, always; `due` a
    day (YYYY-MM-DD that is a date); `project` a configured project's name; `reminders` at most one, `[{"fire_at"}]` and no
    label, no repeat, nothing else, its time ahead of `now`. Everything else is dropped, whatever the caller passed."""
    b = body if isinstance(body, dict) else {}
    out: dict = {"name": title}
    d = b.get("due")
    if isinstance(d, str) and _DAY.fullmatch(d):
        try:
            out["due"] = date.fromisoformat(d).isoformat()
        except ValueError:
            pass
    p = b.get("project")
    if isinstance(p, str) and p in C.project_names(cfg):
        out["project"] = p
    given = b.get("reminders")
    first = given[0] if isinstance(given, list) and given else None
    fa = _fire_at(first.get("fire_at"), now) if isinstance(first, dict) else None
    if fa:
        out["reminders"] = [{"fire_at": fa}]
    return out, bool(given) and not fa


# A finding card's body is this allowlist and nothing else (stage 4, Task 3): the question, the findings as
# `outside.clean_findings` keeps them (each finding exactly its seven fixed fields, cut back again here), whether the reader
# said it answered, and how many it dropped.
FINDING_KEYS = ("question", "findings", "answered", "dropped")
FINDING_FIELDS = ("claim", "host", "path", "date", "confidence", "disagree", "basis")


def finding_body(body) -> dict:
    """A finding card's body on its allowlist, whatever the caller passed (a row other code wrote is cut back): `question`
    one line of at most 200 characters; `findings` at most `outside.MAX_FINDINGS`, each exactly FINDING_FIELDS with the values
    `clean_findings` could have written (a claim of at most CLAIM_CHARS, a host and a path as strings within their caps, a
    real day or None, high | medium | low, a bool, fetched | search), any other finding dropped and counted in `dropped`;
    `answered` a bool; `dropped` a whole number."""
    from . import outside
    from .prompts import one_line
    b = body if isinstance(body, dict) else {}
    q = one_line(b.get("question")) if isinstance(b.get("question"), str) else ""
    kept, bad = [], 0
    for f in (b.get("findings") if isinstance(b.get("findings"), list) else [])[:outside.SEEN_MAX]:
        ok = (isinstance(f, dict) and set(f) == set(FINDING_FIELDS) and isinstance(f["claim"], str) and 0 < len(f["claim"]) <= outside.CLAIM_CHARS
              and isinstance(f["host"], str) and len(f["host"]) <= 253 and outside.HOST_RE.fullmatch(f["host"]) is not None and isinstance(f["path"], str) and len(f["path"]) <= outside.PATH_MAX
              and (f["date"] is None or (isinstance(f["date"], str) and outside._day(f["date"]) == f["date"]))
              and f["confidence"] in ("high", "medium", "low") and type(f["disagree"]) is bool and f["basis"] in ("fetched", "search"))
        if ok and len(kept) < outside.MAX_FINDINGS:
            kept.append({k: f[k] for k in FINDING_FIELDS})
        else:
            bad += 1
    d = b.get("dropped")
    return {"question": q[:outside.QUESTION_MAX], "findings": kept, "answered": b.get("answered") is True,
            "dropped": (d if type(d) is int and 0 <= d <= 10_000 else 0) + bad}


def prompt_body(body) -> dict:
    """A prompt card's body on its allowlist (stage 5): {handoff: the hand-off's id} and nothing else; anything else is {}."""
    h = body.get("handoff") if isinstance(body, dict) else None
    return {"handoff": h} if type(h) is int and 0 < h < 2 ** 63 else {}


def make(w, kind: str, *, title: str, body: dict, made_by: str, cfg: dict, session_id=None, turn_seq=None, task_id=None,
         others: bool = True, now=None, lookup_id=None) -> int:
    """A waiting card; its id. `title`: one line, at most TITLE_MAX characters (cut). `body`: a task's, reduced to the
    allowlist (`allowed`: the name is the title; a day; a configured project; at most one bare reminder ahead of `now`, the
    owner's clock, `reminders.local_now` when None); a finding's to its own (`finding_body`); nothing else the caller passed
    survives. Inside the caller's write (begun here if none is open); no commit. ValueError for a kind, a maker, a title or
    an id that is not an int."""
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}")
    if made_by not in MADE_BY:
        raise ValueError(f"made_by must be one of {MADE_BY}")
    t = " ".join(title.split())[:TITLE_MAX].rstrip() if isinstance(title, str) else ""
    if not t:
        raise ValueError("a card needs a title")
    if not isinstance(body, dict):
        raise ValueError("a card's body must be an object")
    if kind == "prompt":
        kept = prompt_body(body)
        if not kept or made_by != "assistant":
            raise ValueError("a prompt card is the assistant's and holds its hand-off's id")
    else:
        kept = finding_body(body) if kind == "finding" else allowed(cfg, t, body, _owner_now(cfg, now))[0]
    for name, v in (("session_id", session_id), ("turn_seq", turn_seq), ("task_id", task_id), ("lookup_id", lookup_id)):
        _id_or_none(name, v)
    begin_write(w)
    cur = w.execute("INSERT INTO cards (kind, state, made_at, made_by, session_id, turn_seq, task_id, lookup_id, title, body_json, others, rev) "
                    "VALUES (?, 'waiting', ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)",
                    (kind, now_iso(), made_by, session_id, turn_seq, task_id, lookup_id, t, json.dumps(kept), 1 if others else 0))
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


def _fields(conn, cfg: dict, card: dict, draft: dict | None, now: datetime) -> tuple[dict, dict, list | None, list, bool]:
    """(the new task's fields: the card's body checked against the allowlist again, with the owner's draft laid over it through
    `chat.clean_draft`; the draft's own fields, for a reopen; the draft's links; the reminders kept; whether one was dropped)."""
    from . import chat
    base, dropped = allowed(cfg, card["title"], card["body"], now)
    rems = base.pop("reminders", [])
    over = chat.clean_draft(conn, cfg, draft) if draft is not None else {}
    if isinstance(draft, dict) and "name" in draft and not over.get("name"):
        raise ValueError("a task needs a name")
    links = over.pop("links", None)
    f = dict(base, **over)
    if not f.get("due"):
        f.pop("due", None)
        f.pop("hard", None)
    return _derive(cfg, f), _derive(cfg, over), links, rems, dropped


def accept(conn, cfg: dict, card_id, *, how: str, rev: int, today, draft: dict | None = None, device=None, session_id=None, now=None,
           lock=None) -> dict:
    """Accept a waiting card. A finding is KEPT: state accepted, rev + 1, no batch, status "kept" (nothing is ever made from
    a finding). A task card in ONE batch (source `ui`, cause {card, applied_by: how, session}): a `create` keyed
    `card:<id>` with Source "Assistant", its fields the stored body checked against the allowlist again (`allowed`, at `now`,
    the owner's clock: a row other code wrote, or a reminder whose time has passed since, is cut back) with the owner's
    `draft` laid over it through `chat.clean_draft` (its links too); or, when a create of this card was undone, the `reopen` of
    that dropped task with the draft as one `set` and the card's reminder (still ahead) added again. The card's own write AND
    its `batch_id` ride in the batch's transaction (`batches.apply`'s `before_commit`), compare-and-set on `rev`: a crash or an
    error anywhere leaves the card waiting with no task, or accepted with its batch named; when every change is skipped
    nothing is kept (ValueError, the card as it was). Commits. {"status": "made" | "reopened" | "already", "task_id",
    "batch_id", "card", "reminder_not_set"}:
    `reminder_not_set` True when the card asked for a reminder this accept did not make (its time passed, or "already"), said
    with WORDS["reminder_not_set"]; "already" (no batch) only when the card's task is open again by other means. Raises NoCard,
    Stale ("stale", "not_waiting"), ValueError; never writes an evidence row. `lock`: the API's commit_lock."""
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
            if card["kind"] in ("finding", "prompt"):     # kept: nothing is made from a finding (Planner's call 16), and a prompt's
                                                          # accept never sends it (stage 5: only his tap on Send does)
                n = conn.execute("UPDATE cards SET state = 'accepted', decided_at = ?, decided_by = ?, decided_how = ?, batch_id = NULL, "
                                 "rev = rev + 1 WHERE id = ? AND rev = ?", (now_iso(), device, how, card_id, rev)).rowcount
                if n != 1:
                    raise Stale("stale")
                conn.commit()
                return {"status": "kept", "task_id": None, "batch_id": None, "card": get(conn, card_id), "reminder_not_set": False}
            if card["kind"] != "task":
                raise ValueError("only a task card makes a task")
            f, over, links, rems, dropped = _fields(conn, cfg, card, draft, _owner_now(cfg, now))
            key = f"card:{card_id}"
            t = conn.execute("SELECT id, status, closed_by FROM tasks WHERE source_key = ?", (key,)).fetchone()
            if t is None:
                create = dict(f, **({"links": links} if links else {}))
                ch = {"op": "create", "fields": create, "source_key": key, "created_source": CREATED_SOURCE}
                if rems:
                    ch["reminders"] = rems
                changes, status = [ch], "made"
            elif t[1] == "dropped" and t[2] == "undo":
                armed = {r[0] for r in conn.execute("SELECT fire_at FROM reminders WHERE task_id = ? AND status IN ('pending', 'snoozed')", (t[0],))}
                changes = [{"op": "reopen", "task_id": t[0]}] + ([{"op": "set", "task_id": t[0], "fields": over}] if over else []) + \
                          [{"op": "link", "task_id": t[0], "fields": l} for l in (links or [])] + \
                          [{"op": "add_reminder", "task_id": t[0], "fields": r} for r in rems if r.get("fire_at") not in armed]
                status = "reopened"
            else:
                changes, status = [], "already"
            n = conn.execute("UPDATE cards SET state = 'accepted', decided_at = ?, decided_by = ?, decided_how = ?, batch_id = NULL, rev = rev + 1 "
                             "WHERE id = ? AND rev = ?", (now_iso(), device, how, card_id, rev)).rowcount
            if n != 1:
                raise Stale("stale")
            not_set = dropped or (bool(rems) and status == "already")   # a made or reopened task gets the card's reminder
            if not changes:
                conn.commit()
                return {"status": status, "task_id": t[0], "batch_id": None, "card": get(conn, card_id), "reminder_not_set": not_set}
        except Exception:
            conn.rollback()
            raise
        made: dict = {}

        def link(cur, batch_id, created, skipped):
            made["tid"] = created[0] if status == "made" and created else (t[0] if t is not None else None)
            made["why"] = skipped[0]["why"] if skipped else None
            _link_batch(cur, card_id, batch_id, made["tid"])
        try:
            res = batches.apply(conn, changes, "ui", today, cause={"card": card_id, "applied_by": how, "session": session_id},
                                before_commit=link)     # the card's write and its batch_id commit with the batch, or neither does
        except _NotMade:
            raise ValueError(made.get("why") or "the task was not made") from None
        return {"status": status, "task_id": made["tid"], "batch_id": res["batch_id"], "card": get(conn, card_id), "reminder_not_set": not_set}


class _NotMade(Exception):
    """Every change of an accept was skipped: raised inside the batch's transaction so the card's write rolls back with it."""


def _link_batch(cur, card_id: int, batch_id, tid) -> None:
    """Inside the accept's batch, before its commit: the card names its batch. With no batch or no task (every change
    skipped) nothing may be kept: _NotMade rolls the card's write back with the batch."""
    if batch_id is None or tid is None:
        raise _NotMade()
    cur.execute("UPDATE cards SET batch_id = ? WHERE id = ?", (batch_id, card_id))


def discard(w, card_id, *, how: str, rev: int, device=None) -> dict:
    """Discard a waiting card: state discarded, rev + 1. Inside the caller's write (begun here if none is open); no commit.
    Raises NoCard, Stale ("stale", "not_waiting"; "sent" for a prompt card whose hand-off is no longer a draft: its hand-off is
    discarded in this same write otherwise). The card as it now reads."""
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
    if card["kind"] == "prompt":                    # its hand-off discarded in this same write, only while a draft (else "sent")
        from . import handoff
        try:
            handoff.discard_draft(w, card["body"].get("handoff"))
        except handoff.Stale:
            raise Stale("sent") from None
    w.execute("UPDATE cards SET state = 'discarded', decided_at = ?, decided_by = ?, decided_how = ?, rev = rev + 1 WHERE id = ? AND rev = ?",
              (now_iso(), device, how, card_id, rev))
    return get(w, card_id)


def undo_decision(conn, card_id, *, rev: int) -> dict:
    """Take back a card's decision, compare-and-set on `rev` (rev + 1): an accepted card's batch through `batches.undo` (which
    skips what changed since and says so; when nothing could be taken back the card stays accepted, status "kept"), a
    discarded card, or a kept finding, back to waiting. Commits. {"status": "undone" | "kept", "card", "undo"?}. Raises NoCard, Stale ("stale",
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
        if card["kind"] == "prompt":                # stage 5: a discard taken back makes its hand-off a draft again; a sent one stays sent
            from . import handoff
            h = handoff.get(conn, card["body"].get("handoff"))
            if h is None or h["state"] not in ("draft", "discarded"):
                raise Stale("sent")
            handoff.undiscard(conn, h["id"])
        if card["state"] == "discarded" or (card["kind"] in ("finding", "prompt") and card["state"] == "accepted"):   # a kept card waits again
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


def next_finding(conn, session_id: int) -> dict | None:
    """The finding to say at the session's next gap (Planner's call 11): the oldest waiting finding of THAT session (its lookup
    was asked there: `cards.session_id`) not yet said (`said_at` NULL), as `get` gives it; None when there is none. A task card
    is never one (the turn that makes it says it). Reads only."""
    if type(session_id) is not int:
        return None
    cur = conn.execute("SELECT c.*, b.undone_at AS _undone FROM cards c LEFT JOIN batches b ON b.id = c.batch_id "
                       "WHERE c.kind = 'finding' AND c.state = 'waiting' AND c.session_id = ? AND c.said_at IS NULL ORDER BY c.id LIMIT 1",
                       (session_id,))
    r = cur.fetchone()
    return _out(cur, r) if r is not None else None


def said_finding(conn, session_id: int) -> bool:
    """Whether a finding of the session was said already (the once-a-session hint rides on the first one). Reads only."""
    return conn.execute("SELECT 1 FROM cards WHERE kind = 'finding' AND session_id = ? AND said_at IS NOT NULL LIMIT 1",
                        (session_id,)).fetchone() is not None


def last_finding(conn, session_id: int) -> int | None:
    """The finding "add that to the task" means (Planner's calls 13, 17): the session's card just said when it is a waiting
    finding, else the waiting finding of that session said most recently (`said_at`), else None. Reads only."""
    cid = last_named(conn, session_id)
    if cid is not None:
        c = get(conn, cid)
        return cid if c is not None and c["kind"] == "finding" else None
    if type(session_id) is not int:
        return None
    r = conn.execute("SELECT id FROM cards WHERE kind = 'finding' AND state = 'waiting' AND session_id = ? AND said_at IS NOT NULL "
                     "ORDER BY said_at DESC, id DESC LIMIT 1", (session_id,)).fetchone()
    return r[0] if r is not None else None


def heard(w, card_id: int, *, session_id: int, cut: bool) -> bool:
    """The holding page's report on a finding said at a gap (Planner's call 12): with `cut` False (its clips ended) the card
    is said (`said_at`), heard (`heard_at`, the first time) and becomes the session's card just said (`card_said_json` {id,
    kind: finding, heard: true}), so "accept", "discard" and "add that to the task" may act on it; with `cut` True (a press
    cut it short) only `said_at` is set: it is not offered again at a gap, "what's waiting" still reaches it, and nothing may
    act on it as heard. Only a waiting finding of that session, or the one the session said last. False, nothing written,
    otherwise. Inside the caller's write (begun here when none is open); no commit."""
    if type(card_id) is not int or type(session_id) is not int:
        return False
    begin_write(w)
    card = get(w, card_id)
    if card is None or card["kind"] != "finding" or card["state"] != "waiting":
        return False
    if card.get("session_id") != session_id and last_named(w, session_id) != card_id:
        return False
    at = now_iso()
    if cut:
        w.execute("UPDATE cards SET said_at = COALESCE(said_at, ?) WHERE id = ?", (at, card_id))
        return True
    w.execute("UPDATE cards SET said_at = COALESCE(said_at, ?), heard_at = COALESCE(heard_at, ?) WHERE id = ?", (at, at, card_id))
    w.execute("UPDATE aloud_sessions SET card_said_json = ? WHERE id = ? AND ended_at IS NULL",
              (json.dumps({"id": card_id, "kind": "finding", "heard": True}), session_id))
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
                           "WHERE kind != 'prompt' AND made_at < ? AND (state = 'waiting' OR (state = 'accepted' AND batch_id IN "
                           "(SELECT id FROM batches WHERE undone_at IS NOT NULL AND undone_at < ?)))", (stamp, cut, cut)).rowcount
    return {"expired": expired, "pruned": pruned}
