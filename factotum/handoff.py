"""A hand-off to Claude Code (the assistant, stage 5): drafting it, the send, its row, its states, and the scheduler's poll.

A hand-off is one row of `handoffs`. Drafting writes a draft row and a `prompt` card and sends nothing; the ONE send is
the page's tap (`api.handoff_send`: `take` in one write with the egress row and a new `handoff_requests` row, then
`request`, outside every lock, then `requested`): the machine stores the request, starts nothing and answers a challenge;
the row is `awaiting`. Only his passkey's signature over that challenge starts a run: the approve route passes the page's
assertion on (`approve`, outside every lock, then `approved`). Refuse (`refuse`) and a lapse (`lapse`, from the poll)
make the card a draft again. The rest of this module follows a sent one. The
scheduler pulls each live hand-off's `status` from its machine through the ONE seam (`handoff_machines.call`), never
under a lock or inside a transaction (commit, call, write: as the mail sweep does with Mailbird), and turns the
wrapper's answer into Python's state in one short write. What a session reports is text a stranger wrote: it is cut,
cleaned and stored, and it never acts. An end writes one `runs` row and, when the hand-off has a task, one `evidence`
row of kind `handoff_finished`, which brings the task to Review with the reason `handoff`. No batch is ever written
here: nothing closes the task but the owner.

    get(conn, hid) -> dict | None              the row
    for_task(conn, task_id) -> [dict]          a task's hand-offs, newest first, in brief
    poll(db_path, cfg, now=) -> int            every live hand-off once; the number whose state changed
    apply_status(w, cfg, row, st, now=) -> str the state machine (plan, call 12), in the caller's write
    end(w, cfg, row, st, now=)                 what an end records: the result, a runs row, an evidence row

The states (Python's): draft, awaiting (the machine holds the request; waiting for his approval), starting, running, stalled (alive, no new event for `handoff.stall_minutes`; reported,
never killed), finished (ended by itself with a result of subtype success), failed (any other end), stopped (ended by
Stop), lost (the wrapper never knew it two minutes after the send: it did not start; or LOST_AFTER_FAILURES polls in a
row got no answer), discarded (a draft thrown away). The time limit is the wrapper's: Factotum only reports."""
from __future__ import annotations

import contextlib
import hashlib
import hmac
import json
import re
import secrets
import threading
import uuid
from datetime import datetime, timedelta, timezone

from . import cards, config as C, db as DB, egress, handoff_brief as HB, handoff_machines as HM
from .claude import runner

STATES = ("draft", "awaiting", "starting", "running", "stalled", "finished", "failed", "stopped", "lost", "discarded")
WAITING = ("awaiting",)                           # the machine holds the request; nothing runs until his passkey approves it
LIVE = ("starting", "running", "stalled")
ENDS = ("finished", "failed", "stopped", "lost")
REPORT_MAX = 4000
LOST_AFTER_FAILURES = 5
NOT_STARTED_AFTER = timedelta(minutes=2)          # the wrapper does not know the hid this long after the send: it did not start
POLL_SECONDS = 60                                 # handoff.poll_seconds (file only)
STALL_MINUTES = 20                                # handoff.stall_minutes (file only)
RUN_KIND = "handoff"                              # runs.kind; not a runner kind (no budget, timeout or model there)
EVIDENCE_KIND = "handoff_finished"
ACCOUNT = "handoff"                               # evidence.account of the row an end writes
# Why a hand-off failed, was lost or was not reached, or why a request came back a draft: a fixed key in `handoffs.error`,
# never a machine's own words (a machine's refusal is a key of handoff_machines.REQUEST_WHY, else bad_reply).
ERRORS = ("auth", "time_limit", "gone", "not_started", "reboot", "no_result", "error", "unreachable", "unknown", "identity",
          "lapsed", "bad_reply", "refused", "off", "machine_off", "no_route", "no_key", "copy_only", "folder_changed") \
    + tuple(HM.REQUEST_WHY)

SAID = {
    "st_draft": "That prompt has not been sent.", "st_starting": "The session on {machine} is starting.",
    "st_running": "The session on {machine} is running. It started {when}.",
    "st_stalled": "The session on {machine} has sent nothing for {n} minutes.",
    "st_finished": "The session on {machine} finished. Its report is on the card.",
    "st_failed": "The session on {machine} stopped with an error.",
    "st_stopped": "The session on {machine} was stopped.", "st_lost": "Factotum lost track of the session on {machine}.",
    "st_none": "No prompt has been sent yet.", "not_started": "It did not start. Nothing ran.", "cost": "It cost {amount} at API prices.",
    "st_awaiting": "Waiting for your approval.", "not_approved": "Not approved. Nothing ran.",
    "not_sent": "It was not sent. Nothing ran.",
    "req_lost": "{machine} did not answer clearly, so the request was dropped. Nothing ran.",
    "folder_changed": "That folder changed in Settings. Nothing ran.",
    "not_indexed": "That machine's sessions are not in Claude Context.",
    "ev_finished": "The Claude Code session on {machine} finished",
    "ev_failed": "The Claude Code session on {machine} stopped with an error",
    "ev_stopped": "The Claude Code session on {machine} was stopped",
    "ev_lost": "Factotum lost track of the Claude Code session on {machine}",
    "ev_moved": ", and the default branch moved during this run",
    "moved": "The default branch moved during this run.",
    # Task 4: drafting and the send (said by the server; the goal only when it is the owner's own words of that turn)
    "drafted_send": "I drafted a prompt for {machine}. It is on the screen to send.",
    "drafted_pick": "I drafted a prompt for {repo}. Pick the machine on the screen to send it.",
    "drafted_copy": "I drafted a prompt. It is on the screen to copy.",
    "goal": "“{goal}”.",
    "marked": "It was drafted after reading {mark}.",
    "which_folder": "Which folder, {folders}?",
    "revised": "I changed the prompt on the screen.",
    "can_do": "I can also write a prompt for Claude Code.",
    "no_folder": "No folder is set up for a prompt yet.",
    "off": "Prompts for Claude Code are off. They can be switched on in Settings.",
}

_ANSI = re.compile(r"\x1b\[[0-9;?]{0,32}[ -/]{0,4}[@-~]|\x1b\][^\x07\x1b]{0,400}(?:\x07|\x1b\\)?|\x1b[@-_]")


def _iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def _when(v) -> datetime | None:
    if not isinstance(v, str) or not v:
        return None
    try:
        d = datetime.fromisoformat(v.replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _int(cfg: dict, key: str, default: int, lo: int, hi: int) -> int:
    v = C.get(cfg, key, default)
    return v if type(v) is int and lo <= v <= hi else default


def poll_seconds(cfg: dict) -> int:
    return _int(cfg, "handoff.poll_seconds", POLL_SECONDS, 10, 3600)


def stall_minutes(cfg: dict) -> int:
    return _int(cfg, "handoff.stall_minutes", STALL_MINUTES, 1, 1440)


def clean_report(text) -> str:
    """A session's report as Factotum keeps it: terminal escapes and control characters out (a line break kept), at most
    REPORT_MAX characters. It stays text a stranger wrote: shown and said only as data, never acted on."""
    if not isinstance(text, str):
        return ""
    return HM.clean_text(_ANSI.sub("", text[: REPORT_MAX * 3]), REPORT_MAX).strip()


def _raw_clean(raw):
    """The wrapper's answer with the terminal escapes taken out of the session's text before `clean_status` drops the
    escape character itself (which would leave "[31m" behind)."""
    if isinstance(raw, dict) and isinstance(raw.get("result"), dict) and isinstance(raw["result"].get("text"), str):
        raw = {**raw, "result": {**raw["result"], "text": _ANSI.sub("", raw["result"]["text"][: REPORT_MAX * 3])}}
    return raw


# --- reads ------------------------------------------------------------------------------------------------------------

def get(conn, hid: int) -> dict | None:
    if type(hid) is not int:
        return None
    r = conn.execute("SELECT * FROM handoffs WHERE id = ?", (hid,)).fetchone()
    return dict(r) if r else None


def for_task(conn, task_id: int) -> list[dict]:
    """A task's hand-offs, newest first: [{id, state, machine, card_id, sent_at, ended}]."""
    if type(task_id) is not int:
        return []
    return [{"id": r["id"], "state": r["state"], "machine": r["machine"], "card_id": r["card_id"], "sent_at": r["sent_at"],
             "ended": r["state"] in ENDS}
            for r in conn.execute("SELECT id, state, machine, card_id, sent_at FROM handoffs WHERE task_id = ? ORDER BY id DESC",
                                  (task_id,)).fetchall()]


# --- the state machine --------------------------------------------------------------------------------------------------

def _update(w, hid: int, fields: dict) -> None:
    cols = ", ".join(f"{k} = ?" for k in fields)
    w.execute(f"UPDATE handoffs SET {cols} WHERE id = ?", (*fields.values(), hid))


def _ended(st: dict, row: dict) -> tuple[str, str | None]:
    """(the end state, the error key) of a status that ended and is not alive."""
    res = st.get("result")
    by = st.get("ended_by")
    if by == "stop":
        return "stopped", None
    if by == "done" and res and res.get("subtype") == "success" and not res.get("is_error"):
        return "finished", None
    if res and runner._AUTH_RE.search(res.get("text") or ""):
        return "failed", "auth"
    if by in ("time_limit", "gone", "not_started", "reboot"):
        return "failed", by
    if by == "done":
        return "failed", "error" if res else "no_result"
    return "failed", "error"


def apply_status(w, cfg: dict, row: dict, st: dict | None, *, now: datetime) -> str:
    """One poll's answer for one live hand-off, in the caller's write (`w` holds the write lock; nothing here commits).
    `st` is `handoff_machines.clean_status` of the wrapper's answer, or None when the machine did not answer. Returns the
    state after it. Silence never ends a run as finished: no answer only counts toward `lost`."""
    hid, state = row["id"], row["state"]
    at = _iso(now)
    up: dict = {"checked_at": at, "updated_at": at}
    new = state
    starting = state == "starting"
    # A starting row's `error` is its marker until it leaves `starting` (fix round of Tasks 3-4, HOLD 1): None while nothing
    # suggests the start reached the machine; "unreachable" when `started` never read the start's answer (a timeout, an
    # unreadable reply: the run may have launched there), "identity" when the wrapper knew the hid. Only a row with no
    # marker ends `not_started` ("Nothing ran."); one with a marker ends `lost` / `unreachable`.
    reached = starting and row.get("error") in ("unreachable", "identity")
    if starting and st is not None and st.get("state") == "pending" and row.get("request_id") is not None:
        # the machine still holds the request: the claimed approval never took effect there. Not lost: awaiting again while
        # its time has not passed, else a draft "Not approved. Nothing ran." (the poll sends a best-effort stop). Believed only
        # once the claim is NOT_STARTED_AFTER old: just after it the wrapper may still be inside its lock, about to drop the
        # pending request and launch; until then the row stays `starting` and nothing is counted.
        claimed = _when(row.get("sent_at")) or _when(row.get("updated_at")) or now
        if now - claimed < NOT_STARTED_AFTER:
            _update(w, hid, {"checked_at": at, "updated_at": at})
            return state
        return _back_to_waiting(w, row, None, _iso(now), now)
    failed = st is None or (st.get("state") in ("unknown", "pending") and st.get("why") != "identity" and not starting)
    if failed:
        n = int(row.get("check_failures") or 0) + 1
        up.update(check_failures=n, error=row.get("error") if starting else "unreachable" if st is None else "unknown")
        if n >= LOST_AFTER_FAILURES:
            new = "lost"
            if starting:
                up["error"] = "unreachable"
    else:
        up.update(check_failures=0, error=row.get("error") if starting and st.get("state") == "unknown" else None)
        for col, key in (("claude_session_id", "session_id"), ("worktree", "worktree"), ("branch", "branch")):
            if st.get(key) and not row.get(col):
                up[col] = st[key]
        moved = st.get("default_moved") if st.get("default_moved") is not None else st.get("remote_main_moved")
        if moved is not None:
            up["remote_main_moved"] = 1 if moved else 0
        s = st.get("state")
        if s == "unknown" and st.get("why") == "identity":
            up["error"] = "identity"                              # known to the wrapper, its process not proven: shown as unknown
        elif s == "unknown":                                      # starting, and the wrapper does not know it yet
            sent = _when(row.get("sent_at")) or _when(row.get("created_at")) or now
            if now - sent >= NOT_STARTED_AFTER:
                new, up["error"] = "lost", "unreachable" if reached else "not_started"
        elif s == "running" or (s == "ended" and st.get("alive")):   # what is alive wins over what the files say
            if st.get("last_event_at"):
                up["last_event_at"] = st["last_event_at"]
            last = _when(st.get("last_event_at")) or _when(row.get("last_event_at")) or _when(row.get("sent_at")) or now
            new = "stalled" if now - last >= timedelta(minutes=stall_minutes(cfg)) else "running"
        elif s == "ended":
            new, err = _ended(st, row)
            up["error"] = err
    if new != state:
        up["state"] = new
    _update(w, hid, up)
    if starting and new != "starting" and (new == "lost" or (not failed and st.get("state") in ("running", "ended"))):
        _use_card(w, row)                                         # the run showed up, or may have run (lost): the card is used up
    if starting and not failed and st.get("state") in ("running", "ended"):
        e = w.execute("SELECT id FROM egress WHERE kind = 'handoff' AND ref = ? AND ok IS NULL ORDER BY id DESC LIMIT 1",
                      (f"h:{hid}",)).fetchone()
        if e is not None:                                         # the start's answer was never read: the run itself answers it
            egress.done(w, e[0], up.get("error") != "not_started")
    if new in ENDS:
        end(w, cfg, {**row, **up, "state": new}, st, now=now)
    return new


def end(w, cfg: dict, row: dict, st: dict | None, *, now: datetime) -> None:
    """What an end records, in the caller's write: the result's fields on the row, one `runs` row (kind `handoff`; a
    Claude run unless it never started; its usage through `runner.usage_of`, unknown when no result came) and, when the
    hand-off has a task, one `evidence` row of kind `handoff_finished` with Python's own label and the session's report
    as its excerpt. No batch: the task stays as it is until the owner decides on Review."""
    hid, state = row["id"], row["state"]
    res = (st or {}).get("result") if isinstance(st, dict) else None
    text = clean_report(res.get("text")) if res else ""
    cost = res.get("total_cost_usd") if res else None
    env = {"usage": res.get("usage") or {}, "modelUsage": res.get("modelUsage") or {}, "num_turns": res.get("num_turns")} if res else None
    usage = runner.usage_of(env, None)
    sent = _when(row.get("sent_at")) or _when(row.get("created_at")) or now
    ms = max(0, int((now - sent).total_seconds() * 1000))
    machine = str(row.get("machine") or "")
    ran = row.get("error") != "not_started"
    run_id = DB.log_run(w, RUN_KIND, ms, ok=state == "finished", summary=f"h{hid} {state}" + (f" on {machine}" if machine else ""),
                        error=row.get("error"), cost_usd=float(cost or 0.0), started_at=row.get("sent_at"), usage=usage if ran else None,
                        session=str(row["aloud_session"]) if row.get("aloud_session") is not None else None, claude=ran)
    fields = {"result_subtype": res.get("subtype") if res else None, "result_text": text or None,
              "cost_usd": cost, "denials": res.get("permission_denials") if res else None, "run_id": run_id}
    if row.get("task_id") is not None:
        label = SAID[f"ev_{state}"].format(machine=machine) + (SAID["ev_moved"] if row.get("remote_main_moved") else "")
        cur = w.execute("INSERT INTO evidence (task_id, kind, ref, account, label, excerpt, at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (row["task_id"], EVIDENCE_KIND, f"h:{hid}", ACCOUNT, label, text or None, _iso(now)))
        fields["evidence_id"] = int(cur.lastrowid)
    _update(w, hid, fields)


# --- the poll -------------------------------------------------------------------------------------------------------------

def _reaching(cfg: dict) -> dict:
    """The config the poll reaches machines with: `handoff.enabled` on, whatever it says, because a hand-off already
    running is still followed when the switch is off (plan, call 1). Only `status` is ever called with it."""
    h = cfg.get("handoff") if isinstance(cfg.get("handoff"), dict) else {}
    return {**cfg, "handoff": {**h, "enabled": True}}


def machine_hid(row: dict) -> str:
    """The number a machine knows a hand-off by: its newest request's id (`handoffs.request_id`), or, for a row sent before
    hand-off approval, the hand-off's own id."""
    return str(row.get("request_id") or row["id"])


def poll(db_path: str, cfg: dict, *, now: datetime | None = None) -> int:
    """Every live hand-off once, oldest first: its status from its machine with no transaction open (the connection has
    committed before every call), then one short write that reads the row again and applies the answer only when the row
    is as it was read. A machine that did not answer is not asked again in this pass. Then every `awaiting` hand-off whose
    approval is past its time (`lapse`; no machine is asked: the wrapper drops its own). Returns how many hand-offs changed
    state."""
    reach = _reaching(cfg)
    conn = DB.connect(db_path)
    changed = 0
    try:
        live = [dict(r) for r in conn.execute(f"SELECT * FROM handoffs WHERE state IN ({','.join('?' * len(LIVE))}) ORDER BY id", LIVE).fetchall()]
        waiting = [r[0] for r in conn.execute("SELECT id FROM handoffs WHERE state = 'awaiting' ORDER BY id").fetchall()]
        conn.commit()
        silent: set[str] = set()
        for hid in waiting:
            t = now or datetime.now(timezone.utc)
            with held(hid) as mine:                               # never while an approve or a refuse of it is on its way
                if not mine:
                    continue
                DB.begin_write(conn)
                try:
                    cur = get(conn, hid)
                    if cur is not None and lapse(conn, cur, now=t):
                        changed += 1
                    conn.commit()
                except Exception:
                    conn.rollback()
                    raise
        for row in live:
            t = now or datetime.now(timezone.utc)
            st = None
            name = str(row.get("machine") or "")
            if name and name.lower() not in silent:
                conn.commit()                                     # never a lock or an open transaction across the machine
                try:
                    st = HM.clean_status(_raw_clean(HM.call(reach, name, "status", [machine_hid(row)])))
                except HM.MachineError:
                    silent.add(name.lower())                      # not asked again this pass: one bounded wait per machine
            DB.begin_write(conn)
            try:
                cur = conn.execute("SELECT * FROM handoffs WHERE id = ?", (row["id"],)).fetchone()
                if cur is None or cur["state"] != row["state"] or cur["updated_at"] != row["updated_at"]:
                    conn.rollback()                               # changed meanwhile (a Stop, another poll): the next pass reads it
                    continue
                if is_held(row["id"]):
                    conn.rollback()                               # an approve or a refuse of it is on its way: the next pass reads it
                    continue
                new = apply_status(conn, cfg, dict(cur), st, now=t)
                if new != row["state"]:
                    changed += 1
                conn.commit()
                if row["state"] == "starting" and new == "draft":
                    forget_request(cfg, dict(cur))                # its request may still wait there: dropped, nothing held
            except Exception:
                conn.rollback()
                raise
    finally:
        conn.close()
    return changed


# --- drafting, the prompt card, the send (Task 4) -----------------------------------------------------------------------
# A model DRAFTS (`draft`, `revise`: a draft row and a `prompt` card, nothing sent); the owner reads the card, may edit it
# (`edit`), Copy it (`copy`) or send it: `confirm` (the page's sheet, after a fresh readiness check outside every lock)
# makes a single-use token bound to everything the sheet names; `take` (the send route's one write) checks the token, its
# binding against the card AS IT IS NOW, marks the row awaiting, makes a request number and writes the egress row, all
# committed BEFORE the machine is reached; `request` (outside every lock) is the ONE call that sends a prompt, and its one
# caller is `api.handoff_send`; `requested` records the answer (the challenge, or a draft again). `approve` (outside every
# lock; one caller, `api.handoff_approve`) passes his passkey's assertion on; `approved` records what the machine did;
# `refuse` drops the request. No tool on any surface reaches `confirm`, `take`, `request`, `approve` or `refuse`.

TOKEN_S = 300                                     # a confirmation's token is good for five minutes
CLOCK_SLACK_S = 60                                # review_mcp.CLOCK_SLACK_S: a stamp slightly in the future still counts
DEVICE_MAX = 40
SENT_STATES = WAITING + LIVE + ENDS               # a second send answers the state the first left
MODEL_FIELDS = HB.FIELDS                          # goal, steps, done_when, look_first, quote: all a model may give
OWN_SOURCES = ("Manual",)                         # mcp_server.OWN_SOURCES: a task's source that is the owner's own words
REFUSALS = ("off", "outside_review", "one_per_turn", "not_read", "task", "no_focus", "folder", "no_folder", "not_this_card",
            "sent", "edited", "too_long", "fields", "unknown_key", "goal", "steps", "step", "done_when", "look_first", "path",
            "quote")
QUOTE_LABELS = {"c": "A web finding the session read", "e": "Something Factotum read about Task-{task}",
                "t": "Task-{task}, written by someone else", "own": "Task-{task}'s name and notes, the owner's own task"}


class Refused(Exception):
    """What the owner's sheet asked for cannot be sent: `why` is off, machine (not one this card may run on, or not usable),
    not_ready (its fresh check failed: `words` say why), by (not a tap), or a `handoff_brief.within` key (where, may,
    budget, uncapped, hours, limits, settings)."""

    def __init__(self, why: str, words: str | None = None):
        super().__init__(words or why)
        self.why, self.words = why, words


class Stale(Exception):
    """The card is not as the caller saw it: `why` is gone, not_draft, stale (the prompt, its settings or its binding
    changed), token (no such unused tap token), lapsed (older than TOKEN_S), not_live (Stop of a hand-off not running)."""

    def __init__(self, why: str):
        super().__init__(why)
        self.why = why


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _now(now=None) -> datetime:
    return now if isinstance(now, datetime) else datetime.now(timezone.utc)


def _refused(why: str, say: list | None = None) -> dict:
    return {"status": "refused", "reason": why, "say": list(say or [])}


def _jl(v, default):
    try:
        x = json.loads(v) if isinstance(v, str) and v else default
    except ValueError:
        return default
    return x if isinstance(x, type(default)) else default


def _inputs(row: dict) -> dict:
    """What the prompt was built from (fields_json): the model's fields, the task snapshot, whether its text is the owner's,
    the quoted items Python fetched, the fence's name and the folder key."""
    d = _jl(row.get("fields_json"), {})
    return {"fields": d.get("fields") if isinstance(d.get("fields"), dict) else {}, "task": d.get("task") if isinstance(d.get("task"), dict) else None,
            "own": d.get("own") is True, "quotes": [q for q in d.get("quotes") or [] if isinstance(q, dict)],
            "boundary": d.get("boundary") if isinstance(d.get("boundary"), str) else None}


def settings_of(row: dict) -> dict:
    return {"where": row.get("where_"), "may": row.get("may"), "budget_usd": row.get("budget_usd"), "hours": row.get("hours")}


def mark_words(row: dict) -> str:
    m = _jl(row.get("read_json"), {})
    return m.get("words") if isinstance(m.get("words"), str) else ""


def _session_ok(w, session_id) -> bool:
    r = w.execute("SELECT mode, assist_ok, ended_at FROM aloud_sessions WHERE id = ?", (session_id,)).fetchone() \
        if type(session_id) is int else None
    return r is not None and r[2] is None and r[0] == "assist" and bool(r[1])


def _model_fields(fields) -> dict | None:
    """The model's fields as given (a copy), or None when they are not an object. Nothing is dropped: a key the model may not
    give (a machine, a mode, a budget, text of others) is refused by `handoff_brief.check_fields` (unknown_key)."""
    if not isinstance(fields, dict):
        return None
    out = {k: v for k, v in fields.items() if v is not None}
    for k in ("look_first", "quote"):
        if k in out and out[k] == []:
            out.pop(k)
    return out


def _read_refs(w, session_id: int, upto: int) -> tuple[set, set]:
    """(the refs of what the session's tools handed the model, up to turn `upto`; the task ids it was handed)."""
    refs = {r[0] for r in w.execute("SELECT ref FROM assistant_read WHERE session_id = ? AND (seq IS NULL OR seq <= ?) AND ref IS NOT NULL",
                                    (session_id, upto))}
    seen = {r[0] for r in w.execute("SELECT task_id FROM assistant_seen WHERE session_id = ?", (session_id,))}
    return refs, seen


def _quotes(w, session_id: int, seq: int, refs: list) -> tuple[list, str | None]:
    """The quoted items for the data section, FETCHED BY PYTHON from what Factotum stores, each only when the session read
    it (Planner's call 5): `c:<id>` a finding card the session's tools handed the model or the session said to it (its fixed
    fields, `outside.card_for_model`); `e:<id>` an evidence row of a task a tool handed in full (`task_get`) or named by its
    own ref (its label and excerpt); `t:<id>` a task the server handed the model (its name and text). Anything else is
    not_read. Labels are Python's words; the text is others' and goes only inside the fence."""
    from . import outside
    got, (read, seen) = [], _read_refs(w, session_id, seq)
    for ref in refs or []:
        kind, n = ref[0], int(ref[2:])
        if kind == "c":
            c = cards.get(w, n)
            mine = c is not None and c["kind"] == "finding" and (ref in read or (c.get("session_id") == session_id and c.get("said_at")))
            f = outside.card_for_model(w, n) if mine else None
            if f is None:
                return [], "not_read"
            text = "\n".join(f"{x['claim']} ({x['host']}{', ' + x['date'] if x.get('date') else ''})" for x in f["findings"])
            got.append({"label": QUOTE_LABELS["c"], "text": text or "-"})
        elif kind == "e":
            e = w.execute("SELECT id, task_id, label, excerpt FROM evidence WHERE id = ?", (n,)).fetchone()
            if e is None or not (ref in read or (e[1] is not None and f"t:{e[1]}" in read)):
                return [], "not_read"
            got.append({"label": QUOTE_LABELS["e"].format(task=e[1]), "text": "\n".join(x for x in (e[2], e[3]) if isinstance(x, str) and x)})
        else:
            t = DB.get_task(w, n)
            if t is None or n not in seen:
                return [], "not_read"
            got.append({"label": QUOTE_LABELS["own" if (t.get("source") or "") in OWN_SOURCES else "t"].format(task=n),
                        "text": "\n".join(x for x in (t.get("name"), t.get("context")) if isinstance(x, str) and x)})
    return got, None


def _seen_runs(w, session_id: int, upto: int) -> set:
    """Every run hash the session's read record keeps (`assistant_read.runs_json`, Planner's call 6), up to turn `upto`."""
    out: set = set()
    for (v,) in w.execute("SELECT runs_json FROM assistant_read WHERE session_id = ? AND (seq IS NULL OR seq <= ?) AND runs_json IS NOT NULL",
                          (session_id, upto)):
        out.update(h for h in _jl(v, []) if isinstance(h, str))
    return out


def _usable(cfg: dict, names) -> list:
    """The machines of `names` that can be sent to (a route of local or ssh, no problem in the config), in order."""
    out = []
    for n in names or []:
        m = HM.machine(cfg, n)
        if m is not None and not m["problem"] and m["route"] in ("local", "ssh"):
            out.append(m["name"])
    return out


def _spoken_repo(repo) -> str:
    """A repository as said: its last part ("example-org/app" is "app")."""
    return str(repo or "").rstrip("/").rsplit("/", 1)[-1].replace("-", " ").replace("_", " ").strip() or "it"


def goal_span(goal, heard) -> str | None:
    """The goal as the OWNER said it this turn, or None (the plan's call 8; the rule of `assistant.owners_span`): the model's
    goal, a final full stop, question or exclamation mark aside, must equal its own `match.normalise`d form when case folded
    and its spaces joined, and be found as one run of his words; what is returned is HIS run, never the model's text."""
    from .aloud import match
    if not isinstance(goal, str) or not isinstance(heard, str) or len(goal) > HB.LIMITS["goal"]:
        return None
    g = goal.strip().rstrip(".!?").strip()
    ng = match.normalise(g)
    if not ng or " ".join(g.casefold().split()) != ng:
        return None
    wq, ww = ng.split(), match.normalise(heard).split()
    for i in range(len(ww) - len(wq) + 1):
        if ww[i:i + len(wq)] == wq:
            return " ".join(ww[i:i + len(wq)])
    return None


def drafted_words(conn, cfg: dict, row: dict, heard: str | None) -> list:
    """What the server says for a draft, from the DATABASE: which machine (the config's name), else the repository and the
    picker, else Copy; the goal inside “…” only when it is his own words of that turn (`goal_span` over `heard`, the turn's
    stored text); the mark of what the session had read (counted kinds, Python's words)."""
    from .review_mcp import speakable
    use = _usable(cfg, _jl(row.get("may_run_on_json"), []))
    if len(use) == 1:
        out = [SAID["drafted_send"].format(machine=use[0])]
    elif use:
        out = [SAID["drafted_pick"].format(repo=_spoken_repo(row.get("repo")))]
    else:
        out = [SAID["drafted_copy"]]
    span = goal_span(_inputs(row)["fields"].get("goal"), heard)
    if span:
        out.append(SAID["goal"].format(goal=span))
    mw = mark_words(row)
    if mw:
        out.append(SAID["marked"].format(mark=mw))
    return [speakable(x) for x in out]


def _which_folder(keys: list) -> str:
    ks = [k for k in keys][:8]
    return SAID["which_folder"].format(folders=ks[0] if len(ks) == 1 else ", ".join(ks[:-1]) + " or " + ks[-1])


def _build(w, cfg: dict, hid: int, *, fields, task, own, quotes, boundary, repo, settings, session_id, seq) -> dict:
    """The prompt and what is marked beside it: {prompt, prompt_sha256, read_json, copied_lines_json}. ValueError (a
    check_fields key, too_long) from the brief."""
    from .aloud import session as S
    prompt = HB.brief(hid=hid, fields=fields, task=task, own=own, folder={"repo": repo}, settings=settings, quotes=quotes,
                      boundary=boundary)
    mk = HB.mark(S.read_record(w, session_id, upto=seq)) if type(session_id) is int else {"counts": {}, "words": ""}
    cp = HB.copied(fields, _seen_runs(w, session_id, seq)) if type(session_id) is int else []
    return {"prompt": prompt, "prompt_sha256": _sha(prompt), "read_json": json.dumps(mk), "copied_lines_json": json.dumps(cp)}


def _task_snapshot(t: dict | None) -> dict | None:
    if t is None:
        return None
    return {"id": t["id"], "name": t.get("name") or "", "context": t.get("context") or "", "due": t.get("due") or ""}


def draft(w, cfg: dict, today, *, session_id: int, seq: int, fields, folder: str | None = None, task: str | None = None,
          heard: str = "", now=None) -> dict:
    """The model's `handoff_draft`, inside the turn's guarded write (begun here when none is open; no commit). Refused
    (nothing written): off, outside_review (Review mode, a Review-only or ended session), one_per_turn (a prompt card of
    this turn exists), a `check_fields` key, task (not focus), no_focus, not_read (a quote ref the session did not read),
    folder (a key not offered), no_folder. `task` "focus": the focus's task, read here. The folder: the task's project's
    (`folder_for`), else `folder` (a key of the config, checked), else {status: which_folder, folders, say}. Then ONE draft
    row (its prompt built by `handoff_brief.brief` from the fields, the task, the items Python fetched, the folder's
    defaults), the mark and the copied-line flags, and ONE prompt card. {status: drafted, card: "c:<id>", handoff: "h:<id>",
    say}. Nothing is sent, and no token exists."""
    from .aloud import focus
    DB.begin_write(w)
    if not HM.enabled(cfg):
        return _refused("off", [SAID["off"]])
    if not _session_ok(w, session_id):
        return _refused("outside_review")
    if w.execute("SELECT 1 FROM cards WHERE kind = 'prompt' AND session_id = ? AND turn_seq = ? LIMIT 1", (session_id, seq)).fetchone():
        return _refused("one_per_turn")
    f = _model_fields(fields)
    bad = HB.check_fields(f)
    if bad:
        return _refused(bad)
    t = None
    if task is not None:
        if task != "focus":
            return _refused("task")
        tid = focus.task_id(w, cfg, today, session_id)
        t = DB.get_task(w, tid) if tid is not None else None
        if t is None:
            return _refused("no_focus")
    quotes, why = _quotes(w, session_id, seq, f.get("quote") or [])
    if why:
        return _refused(why)
    every = list(dict.fromkeys(x["key"] for x in HM.folders(cfg)))
    if not every:
        return _refused("no_folder", [SAID["no_folder"]])
    byp = HM.folder_for(cfg, t.get("project")) if t else []
    chosen = byp[0] if len(byp) == 1 else None
    if chosen is None and folder is not None:
        if not isinstance(folder, str) or folder not in (byp or every):
            return _refused("folder")
        chosen = folder
    if chosen is None:
        keys = byp or every
        if len(keys) == 1:
            chosen = keys[0]
        else:
            return {"status": "which_folder", "folders": keys, "say": [_which_folder(keys)]}
    entry = next(x for x in HM.folders(cfg) if x["key"] == chosen)
    settings = {"where": entry["where"], "may": entry["may"], "budget_usd": entry["budget_usd"], "hours": entry["hours"]}
    at = _iso(_now(now))
    hid = int(w.execute("INSERT INTO handoffs (task_id, aloud_session, created_at, updated_at, fields_json, prompt, prompt_sha256, state) "
                        "VALUES (?, ?, ?, ?, '{}', '', '', 'draft')", (t["id"] if t else None, session_id, at, at)).lastrowid)
    own = bool(t) and (t.get("source") or "") in OWN_SOURCES
    snap, bnd = _task_snapshot(t), HB.boundary(hid)
    try:
        built = _build(w, cfg, hid, fields=f, task=snap, own=own, quotes=quotes, boundary=bnd, repo=entry["repo"], settings=settings,
                       session_id=session_id, seq=seq)
    except ValueError as e:
        w.execute("DELETE FROM handoffs WHERE id = ?", (hid,))
        return _refused(str(e) if str(e) in REFUSALS else "fields")
    cid = cards.make(w, "prompt", title=f["goal"], body={"handoff": hid}, made_by="assistant", cfg=cfg, session_id=session_id,
                     turn_seq=seq, task_id=t["id"] if t else None, others=True)
    w.execute("UPDATE handoffs SET card_id = ?, fields_json = ?, prompt = ?, prompt_sha256 = ?, read_json = ?, copied_lines_json = ?, "
              "repo = ?, folder_key = ?, may_run_on_json = ?, where_ = ?, may = ?, budget_usd = ?, hours = ? WHERE id = ?",
              (cid, json.dumps({"fields": f, "task": snap, "own": own, "quotes": quotes, "boundary": bnd}), built["prompt"],
               built["prompt_sha256"], built["read_json"], built["copied_lines_json"], entry["repo"], chosen,
               json.dumps(HM.may_run_on(cfg, entry["machine"], chosen)), settings["where"], settings["may"], settings["budget_usd"],
               settings["hours"], hid))
    return {"status": "drafted", "card": f"c:{cid}", "handoff": f"h:{hid}", "say": drafted_words(w, cfg, get(w, hid), heard)}


def _drop_tokens(w, hid: int) -> None:
    w.execute("DELETE FROM handoff_tokens WHERE handoff_id = ? AND used_at IS NULL", (hid,))


def of_card(conn, card_id: int) -> dict | None:
    """The hand-off a prompt card holds (its body's `handoff`), or None."""
    c = cards.get(conn, card_id)
    h = c["body"].get("handoff") if c is not None and c["kind"] == "prompt" else None
    return get(conn, h) if type(h) is int else None


LIVE_SHOWN = 20                                   # the newest hand-offs live or lost track of that a page lists


def live_list(conn, cfg: dict) -> list[dict]:
    """The hand-offs a page lists whether or not they have a task (the fix pass of the whole-stage review, S3): waiting for
    his approval, live (starting, running, stalled) or lost track of (`lost` / `unreachable`, which Stop still reaches: `stoppable`), newest
    first, at most LIVE_SHOWN. Each {id, card_id, state, error, machine, folder, task: {id, name} | None, title (its prompt
    card's title: a model's words), sent_at, said}: never the prompt, a token or a path. Reads only."""
    out = []
    for r in conn.execute("SELECT * FROM handoffs WHERE state IN (?, ?, ?, ?) OR (state = 'lost' AND error = 'unreachable') "
                          "ORDER BY id DESC LIMIT ?", (*WAITING, *LIVE, LIVE_SHOWN)).fetchall():
        row = dict(r)
        t = DB.get_task(conn, row["task_id"]) if row.get("task_id") is not None else None
        c = cards.get(conn, row["card_id"]) if type(row.get("card_id")) is int else None
        out.append({"id": row["id"], "card_id": row.get("card_id"), "state": row["state"], "error": row.get("error"),
                    "machine": row.get("machine"), "folder": row.get("folder_key"),
                    "task": {"id": t["id"], "name": t["name"]} if t else None, "title": c["title"] if c else None,
                    "sent_at": row.get("sent_at"), "said": state_words(conn, cfg, row)})
    return out


def revise(w, cfg: dict, *, session_id: int, seq: int, card: str, fields, heard: str = "", now=None) -> dict:
    """The model's `handoff_revise`, inside the turn's guarded write: only a prompt card this session drafted, still a draft,
    and never once the owner edited its text by hand (`edited`). The given fields replace the stored ones (`steps_add`
    appends steps), checked as a draft's are, the prompt built again with the card's settings, the mark and the flags read
    again, every unused token dropped. {status: revised, card, handoff, say: [revised]}."""
    DB.begin_write(w)
    if not HM.enabled(cfg):
        return _refused("off", [SAID["off"]])
    if not _session_ok(w, session_id):
        return _refused("outside_review")
    if not isinstance(card, str) or not re.fullmatch(r"c:[1-9][0-9]{0,17}", card):
        return _refused("not_this_card")
    c = cards.get(w, int(card[2:]))
    row = of_card(w, int(card[2:]))
    if c is None or row is None or c.get("session_id") != session_id:
        return _refused("not_this_card")
    if row["state"] != "draft":
        return _refused("sent")
    if row["prompt_edited"]:
        return _refused("edited")
    if not isinstance(fields, dict):
        return _refused("fields")
    inp = _inputs(row)
    f = dict(inp["fields"])
    add = fields.get("steps_add")
    for k, v in fields.items():
        if k == "steps_add":
            continue
        if k not in MODEL_FIELDS:
            return _refused("unknown_key")
        f[k] = v
    if add is not None:
        if not isinstance(add, list):
            return _refused("steps")
        f["steps"] = list(f.get("steps") or []) + list(add)
    f = _model_fields(f)
    bad = HB.check_fields(f)
    if bad:
        return _refused(bad)
    quotes = inp["quotes"]
    if "quote" in fields:
        quotes, why = _quotes(w, session_id, seq, f.get("quote") or [])
        if why:
            return _refused(why)
    try:
        built = _build(w, cfg, row["id"], fields=f, task=inp["task"], own=inp["own"], quotes=quotes, boundary=inp["boundary"],
                       repo=row["repo"], settings=settings_of(row), session_id=session_id, seq=seq)
    except ValueError as e:
        return _refused(str(e) if str(e) in REFUSALS else "fields")
    at = _iso(_now(now))
    w.execute("UPDATE handoffs SET fields_json = ?, prompt = ?, prompt_sha256 = ?, read_json = ?, copied_lines_json = ?, updated_at = ? WHERE id = ?",
              (json.dumps({"fields": f, "task": inp["task"], "own": inp["own"], "quotes": quotes, "boundary": inp["boundary"]}),
               built["prompt"], built["prompt_sha256"], built["read_json"], built["copied_lines_json"], at, row["id"]))
    w.execute("UPDATE cards SET title = ?, rev = rev + 1 WHERE id = ?", (" ".join(f["goal"].split())[:cards.TITLE_MAX].rstrip(), c["id"]))
    _drop_tokens(w, row["id"])
    return {"status": "revised", "card": card, "handoff": f"h:{row['id']}", "say": [SAID["revised"]]}


def _clean_settings(settings) -> dict:
    """A card's settings as the brief reads them, or ValueError("settings")."""
    s = settings if isinstance(settings, dict) else None
    if s is None or set(s) - {"where", "may", "budget_usd", "hours"}:
        raise ValueError("settings")
    return HB._settings(s)


def _same_settings(a: dict, b: dict) -> bool:
    def norm(x):
        return (x.get("where"), x.get("may"), None if x.get("budget_usd") is None else round(float(x["budget_usd"]), 2),
                round(float(x.get("hours") or 0), 2))
    try:
        return norm(a) == norm(b)
    except (TypeError, ValueError):
        return False


def edit(w, cfg: dict, hid: int, *, expect_sha256: str, prompt: str | None = None, settings: dict | None = None, now=None) -> dict:
    """The owner's edit of a draft (PUT): his own text (`prompt`: at most the wrapper's bytes, no NUL; `prompt_edited` from
    then on, so no model revises it again) and / or the card's settings (where, may, budget_usd or None, hours: checked here,
    and against the machine's own limits at the confirmation); with the text not his, a settings change builds the prompt
    again so the card shows what would be sent. Compare-and-set on the prompt's SHA-256 (`expect_sha256`): Stale("stale")
    when it moved, Stale("not_draft") once sent or discarded. Every unused token of the hand-off is dropped. Inside the
    caller's write; no commit. ValueError(prompt | settings)."""
    DB.begin_write(w)
    row = get(w, hid)
    if row is None:
        raise Stale("gone")
    if row["state"] != "draft":
        raise Stale("not_draft")
    if not isinstance(expect_sha256, str) or not hmac.compare_digest(expect_sha256, row["prompt_sha256"]):
        raise Stale("stale")
    up: dict = {}
    s = settings_of(row)
    if settings is not None:
        s = _clean_settings(settings)
        up.update(where_=s["where"], may=s["may"], budget_usd=s["budget_usd"], hours=s["hours"])
    if prompt is not None:
        if not isinstance(prompt, str) or not prompt.strip() or "\0" in prompt or len(prompt.encode("utf-8")) > HB.PROMPT_MAX:
            raise ValueError("prompt")
        up.update(prompt=prompt, prompt_sha256=_sha(prompt), prompt_edited=1)
    elif settings is not None and not row["prompt_edited"]:
        inp = _inputs(row)
        try:
            text = HB.brief(hid=hid, fields=inp["fields"], task=inp["task"], own=inp["own"], folder={"repo": row["repo"]}, settings=s,
                            quotes=inp["quotes"], boundary=inp["boundary"])
        except ValueError:
            raise ValueError("settings") from None
        up.update(prompt=text, prompt_sha256=_sha(text))
    if not up:
        return {"prompt_sha256": row["prompt_sha256"], "changed": False}
    up["updated_at"] = _iso(_now(now))
    _update(w, hid, up)
    _drop_tokens(w, hid)
    return {"prompt_sha256": up.get("prompt_sha256", row["prompt_sha256"]), "changed": True}


def _folder_now(cfg: dict, machine_name, key) -> dict | None:
    """The folder entry `key` on that machine as handoff.folders holds it now, or None."""
    m = HM.machine(cfg, machine_name) if isinstance(machine_name, str) else None
    return next((f for f in (m["folders"] if m else []) if f["key"] == key), None)


def _carried(entry: dict) -> dict:
    """What a request carries of its folder, as the row stores it: the path, the default branch, the command allow list
    (JSON) and the model. Filled on the row at `confirm`; `take` refuses a send when the folder no longer says the same."""
    return {"path": entry["path"], "default_branch": entry["default_branch"], "allow_json": json.dumps(list(entry.get("allow") or [])),
            "model": entry.get("model")}


def _row_binding(row: dict) -> str:
    """The binding of the card AS IT IS NOW (ValueError when its settings are not sendable)."""
    return HB.binding(prompt=row["prompt"], machine=row["machine"] or "", folder=row["folder_key"] or "", where=row["where_"],
                      may=row["may"], budget_usd=row["budget_usd"], hours=row["hours"], mark_words=mark_words(row),
                      path=row.get("path") or "", default_branch=row.get("default_branch") or "",
                      allow=_jl(row.get("allow_json"), []), model=row.get("model"))


def confirm(w, cfg: dict, hid: int, *, machine, where, may, budget_usd, hours, prompt_sha256, ready: dict, now=None) -> dict:
    """The page's sheet, after the route's FRESH readiness check (`ready`, made outside every lock): a draft only; hand-offs
    on; the prompt the sheet showed (`prompt_sha256`) and the settings it named equal the card's now (else Stale stale);
    the machine one this card may run on (`may_run_on_json`, holding the repo in Settings now), usable and not switched
    off; its readiness read the folder's checkout (`checked`), and the card's OWN `where` fits it (a worktree run needs
    the worktrees folder ignored, a branch or main run a clean checkout: `handoff_machines.where_problem`); the settings
    within that machine's own limits (`handoff_brief.within`; a budget or hours under a cent's worth refused too, since
    the wrapper takes at most two decimals and at least 0.01). Then the machine, its folder key and what a request
    carries of the folder (path, default branch, allow list, model, from handoff.folders) on the row, every older unused
    token deleted, and ONE token made, `by` tap, its SHA-256 stored with the binding (`handoff_brief.binding`: the prompt,
    the machine, the folder, where, may, budget, hours, the mark, the path, the default branch, the allow list, the
    model). {token (handed out once, never stored), words (the sheet's sentence and the mark), expires_at, machine,
    folder}. Inside the caller's write; no commit."""
    DB.begin_write(w)
    if not HM.enabled(cfg):
        raise Refused("off", HM.WORDS["off"])
    row = get(w, hid)
    if row is None:
        raise Stale("gone")
    if row["state"] != "draft":
        raise Stale("not_draft")
    if not isinstance(prompt_sha256, str) or not hmac.compare_digest(prompt_sha256, row["prompt_sha256"]) or _sha(row["prompt"]) != row["prompt_sha256"]:
        raise Stale("stale")
    try:
        s = _clean_settings({"where": where, "may": may, "budget_usd": budget_usd, "hours": hours})
    except ValueError:
        raise Refused("settings") from None
    if not _same_settings(s, settings_of(row)):
        raise Stale("stale")
    m = HM.machine(cfg, machine) if isinstance(machine, str) else None
    if m is None or m["name"] not in _jl(row.get("may_run_on_json"), []) or m["problem"] or m["route"] not in ("local", "ssh"):
        raise Refused("machine")
    if m["off"]:
        raise Refused("machine", HM.WORDS["machine_off"].format(machine=m["name"]))
    fkey = HM.folder_on(cfg, m["name"], row["repo"])
    entry = _folder_now(cfg, m["name"], fkey) if fkey is not None else None
    if entry is None:
        raise Refused("machine")
    r = ready if isinstance(ready, dict) else {}
    fr = (r.get("folders") or {}).get(fkey)
    if not isinstance(fr, dict) or fr.get("checked") is not True:
        why = (fr or {}).get("why") if isinstance(fr, dict) else None
        raise Refused("not_ready", why if isinstance(why, str) else r.get("why") if isinstance(r.get("why"), str) else None)
    wp = HM.where_problem(fr, s["where"])
    if wp:
        raise Refused("not_ready", HM._check_said(wp, fkey, m["name"]))
    why = HB.within(s, fr.get("limits"))
    if why:
        raise Refused(why)
    if s["budget_usd"] is not None and round(float(s["budget_usd"]), 2) < 0.01:
        raise Refused("budget")
    if round(float(s["hours"]), 2) < 0.01:
        raise Refused("hours")
    t = _now(now)
    token = secrets.token_urlsafe(32)
    carried = _carried(entry)
    _update(w, hid, {"machine": m["name"], "folder_key": fkey, **carried, "updated_at": _iso(t)})
    bound = _row_binding(get(w, hid))
    _drop_tokens(w, hid)
    w.execute("INSERT INTO handoff_tokens (token_hash, handoff_id, binding, by, made_at) VALUES (?, ?, ?, 'tap', ?)",
              (_sha(token), hid, bound, _iso(t)))
    words = HB.confirm_words(machine=m["name"], folder=fkey, where=s["where"], may=s["may"], budget_usd=s["budget_usd"], hours=s["hours"],
                             mark_words=mark_words(row), model=carried["model"])
    return {"token": token, "words": words, "expires_at": _iso(t + timedelta(seconds=TOKEN_S)), "machine": m["name"], "folder": fkey}


def take(w, hid: int, token, *, by: str, device: str | None, cfg: dict, now=None) -> dict:
    """The send's one write (the send route's, under its lock; no commit here): `by` must be "tap" (Refused by); a hand-off
    already sent answers {already: its state} and nothing else happens (one card is at most one request at a time); a
    draft only; the token's SHA-256 unused, `by` tap, made at most TOKEN_S ago (Stale token, lapsed); the stored prompt's
    hash its own and the binding of the card AS IT IS NOW equal to the token's (Stale stale); hand-offs on and the machine
    usable and on (Refused), its folder still the one confirmed and saying the same path, default branch, allow list and
    model (Stale stale). Then ONE `handoff_requests` row (its id the number the machine is given, a fresh session uuid),
    the row `awaiting` (sent_at, sent_from, request_id, claude_session_id the request's uuid, the last error cleared), the
    token used and every other dropped, and the egress row written (kind handoff, `page_tap`, `h:<id>`, the request's
    number and the prompt's hash, never its text). The card is NOT accepted: only an approval uses it up. {row, egress,
    request}."""
    DB.begin_write(w)
    if by != "tap":
        raise Refused("by")
    row = get(w, hid)
    if row is None:
        raise Stale("gone")
    if row["state"] in SENT_STATES:
        return {"already": row["state"]}
    if row["state"] != "draft":
        raise Stale("not_draft")
    if not HM.enabled(cfg):
        raise Refused("off", HM.WORDS["off"])
    if not isinstance(token, str) or not token or len(token) > 200:
        raise Stale("token")
    tk = w.execute("SELECT * FROM handoff_tokens WHERE token_hash = ? AND handoff_id = ?", (_sha(token), hid)).fetchone()
    if tk is None or tk["used_at"] is not None or tk["by"] != "tap":
        raise Stale("token")
    t = _now(now)
    made = _when(tk["made_at"])
    age = (t - made).total_seconds() if made else None
    if age is None or not -CLOCK_SLACK_S <= age <= TOKEN_S:
        raise Stale("lapsed")
    if _sha(row["prompt"]) != row["prompt_sha256"]:
        raise Stale("stale")
    try:
        now_bound = _row_binding(row)
    except ValueError:
        raise Stale("stale") from None
    if not hmac.compare_digest(now_bound, tk["binding"]):
        raise Stale("stale")
    m = HM.machine(cfg, row["machine"])
    if m is None or m["problem"] or m["route"] not in ("local", "ssh") or HM.folder_on(cfg, m["name"], row["repo"]) != row["folder_key"]:
        raise Refused("machine")
    if m["off"]:
        raise Refused("machine", HM.WORDS["machine_off"].format(machine=m["name"]))
    entry = _folder_now(cfg, m["name"], row["folder_key"])
    if entry is None or _carried(entry) != {k: row.get(k) for k in ("path", "default_branch", "allow_json", "model")}:
        raise Stale("stale")
    at = _iso(t)
    dev = " ".join(device.split())[:DEVICE_MAX] if isinstance(device, str) and device.strip() else None
    uid = str(uuid.uuid4())
    rid = int(w.execute("INSERT INTO handoff_requests (handoff_id, uuid, made_at) VALUES (?, ?, ?)", (hid, uid, at)).lastrowid)
    n = w.execute("UPDATE handoffs SET state = 'awaiting', sent_at = ?, sent_from = ?, claude_session_id = ?, request_id = ?, "
                  "approve_json = NULL, approved_by = NULL, error = NULL, updated_at = ? WHERE id = ? AND state = 'draft'",
                  (at, dev, uid, rid, at, hid)).rowcount
    if n != 1:
        raise Stale("not_draft")
    w.execute("UPDATE handoff_tokens SET used_at = ? WHERE token_hash = ?", (at, tk["token_hash"]))
    _drop_tokens(w, hid)
    eid = egress.write(w, kind="handoff", dest=f"{row['machine']}, {row['folder_key']} folder",
                       what=f"h{hid} request {rid}, prompt {row['prompt_sha256'][:12]}", confirmed_by="page_tap",
                       session_id=row.get("aloud_session"), ref=f"h:{hid}")
    return {"row": get(w, hid), "egress": eid, "request": rid}


def request_body(row: dict) -> dict:
    """The request a machine is given (the wrapper's REQUEST_KEYS), built from the ROW only, the card as stored: the
    request's number, the folder's path and default branch, where, may, the budget (a number of at most two decimals, or
    None for no cap) and the hours, the request's session uuid, the allow list and the model, and the stored prompt."""
    return {"hid": int(row["request_id"]), "path": row.get("path"), "default_branch": row.get("default_branch"),
            "where": row["where_"], "may": row["may"],
            "budget": None if row["budget_usd"] is None else round(float(row["budget_usd"]), 2),
            "hours": round(float(row["hours"]), 2), "uuid": row["claude_session_id"],
            "allow": [a for a in _jl(row.get("allow_json"), []) if isinstance(a, str)], "model": row.get("model"),
            "prompt": row["prompt"]}


def request(cfg: dict, row: dict) -> dict:
    """THE one call that sends a prompt to a machine: the wrapper's `request` with the request's number and the request
    (`request_body`) as one JSON object on stdin (`handoff_machines.call`). The machine stores it and starts NOTHING; it
    answers a challenge. OUTSIDE every lock and with no transaction open; its one caller is `api.handoff_send`, after
    `take` committed the egress row. Raises MachineError."""
    return HM.call(cfg, row["machine"], "request", [str(row["request_id"])], stdin=request_body(row))


AMBIGUOUS = ("timeout", "bad_reply")          # the machine may have acted: a request may be stored (Factotum drops it with a
                                              # stop), an approval may have launched (starting, for the poll to settle)
REQUEST_STUCK = timedelta(minutes=15)         # an awaiting row whose request never got its answer recorded comes back a draft
WAIT_MAX = timedelta(seconds=3600)            # the wrapper's longest approve.wait_s: an expiry past it is read as this
B64U_RE = r"[A-Za-z0-9_-]{1,200}"
_HEX64 = re.compile(r"[0-9a-f]{64}")


def _back_to_draft(w, row: dict, why: str, at: str, *, outcome: str) -> None:
    """A request that will never run: the card a draft again with its reason (the next send is a new request with a new
    number and uuid), the request's outcome recorded. The card stays waiting."""
    w.execute("UPDATE handoffs SET state = 'draft', error = ?, sent_at = NULL, sent_from = NULL, claude_session_id = NULL, "
              "approve_json = NULL, approved_by = NULL, updated_at = ? WHERE id = ?", (why, at, row["id"]))
    if row.get("request_id") is not None:
        w.execute("UPDATE handoff_requests SET outcome = ? WHERE id = ? AND outcome IS NULL", (outcome, row["request_id"]))


def _outcome(w, row: dict, outcome: str) -> None:
    if row.get("request_id") is not None:
        w.execute("UPDATE handoff_requests SET outcome = ? WHERE id = ? AND outcome IS NULL", (outcome, row["request_id"]))


def _egress_of(w, hid: int):
    e = w.execute("SELECT id FROM egress WHERE kind = 'handoff' AND ref = ? ORDER BY id DESC LIMIT 1", (f"h:{hid}",)).fetchone()
    return e[0] if e is not None else None


def _line(v, cap: int):
    """A short value a machine wrote that is not signed character by character for him to read (the default branch, the
    model): on one line, terminal escapes and control characters out (`handoff_machines.clean_text`), or None when it is not
    text."""
    if not isinstance(v, str):
        return None
    return " ".join(HM.clean_text(v, cap).split()) or None


def _amount(v, top: float):
    return v if not isinstance(v, bool) and isinstance(v, (int, float)) and v == v and 0 <= v <= top else None


def _exact(v, cap: int) -> bool:
    """A value he signs as shown (a path, a remote, an allow entry): text of at most `cap` characters with no control
    character, no line or paragraph separator; kept character for character, never mended."""
    return isinstance(v, str) and len(v) <= cap and not any(ord(c) < 32 or 0x7f <= ord(c) <= 0x9f or c in "\u2028\u2029" for c in v)


def clean_summary(sm) -> dict | None:
    """What the machine says it would run (its `request` answer's summary), as Factotum keeps and shows it, or None when it
    cannot be shown as it is: the path, the remote, the earlier remote and each allow entry are kept CHARACTER FOR CHARACTER
    (two spaces stay two), and a summary whose path or remote is not text, or where one of them, the earlier remote or an
    allow entry holds a control character, is refused whole (the wrapper refuses those in a path and an allow entry
    itself); the default branch and the model on one line, where and may of their sets, the amounts numbers, the prompt's
    hash hex, any other key dropped. Others' text: the page draws THIS, never Factotum's own idea of the folder, never a
    link."""
    if not isinstance(sm, dict):
        return None
    allow = sm.get("allow") if sm.get("allow") is not None else []
    was = sm.get("remote_was")
    if not _exact(sm.get("path"), 1024) or not _exact(sm.get("remote_url"), 500) or not (was is None or _exact(was, 500)) \
            or not isinstance(allow, list) or len(allow) > 64 or not all(_exact(a, 200) for a in allow):
        return None
    return {"path": sm["path"], "remote_url": sm["remote_url"], "remote_was": was,
            "default_branch": _line(sm.get("default_branch"), 100), "where": sm.get("where") if sm.get("where") in HB.WHERES else None,
            "may": sm.get("may") if sm.get("may") in HB.MAYS else None, "budget": _amount(sm.get("budget"), 9999.99),
            "hours": _amount(sm.get("hours"), 99.99), "allow": list(allow), "model": _line(sm.get("model"), 64),
            "prompt_sha256": sm["prompt_sha256"] if isinstance(sm.get("prompt_sha256"), str) and _HEX64.fullmatch(sm["prompt_sha256"]) else None}


def _confirmed_ready(cfg, name, folder) -> dict | None:
    """The readiness the confirm made for (machine, folder), from handoff_machines' cache, whatever its age within a token's
    life and a cache's (Ruling 3): never a machine call."""
    import time
    if not isinstance(cfg, dict) or not isinstance(name, str):
        return None
    fp, t = HM._fingerprint(cfg), time.time()
    with HM._READY_LOCK:
        hits = [HM._READY.get((name.lower(), f, fp)) for f in (folder, None)]
    for hit in hits:                                          # a stamp slightly in the future still counts (the clock steps)
        if hit and -CLOCK_SLACK_S <= t - hit[0] <= TOKEN_S + HM.READY_CACHE_S + CLOCK_SLACK_S:
            return hit[1]
    return None


def _approval_of(w, cfg, row: dict, res: dict) -> dict | None:
    """The machine's `request` answer as `approve_json` keeps it: {challenge, expires_at, summary, ids, rp_id, labels}, or
    None when it is not of that shape. `ids` are the credential ids both his stored passkeys and that machine's approvers
    hold (the confirm's readiness; with none cached, every stored passkey's); `labels` the label of each key either names
    (the machine's own first), for who approved."""
    from . import passkeys
    ch, exp = res.get("challenge"), res.get("expires_at")
    summary = clean_summary(res.get("summary"))
    if not isinstance(ch, str) or not re.fullmatch(B64U_RE, ch) or not isinstance(exp, str) or _when(exp) is None or summary is None:
        return None
    hit = _confirmed_ready(cfg, row.get("machine"), row.get("folder_key"))
    approvers = hit.get("approvers") if isinstance(hit, dict) and isinstance(hit.get("approvers"), list) else None
    mine = passkeys.rows(w)
    labels = {p["credential_id"]: p["label"] for p in mine}
    if approvers is None:
        ids = [p["credential_id"] for p in mine]
    else:
        theirs = {a["id"]: a.get("label") or "" for a in approvers if isinstance(a, dict) and isinstance(a.get("id"), str)}
        ids = [p["credential_id"] for p in mine if p["credential_id"] in theirs]
        labels.update({i: lab for i, lab in theirs.items() if lab})          # the machine's own name for a key it trusts first
    rp = hit.get("rp_id") if isinstance(hit, dict) and isinstance(hit.get("rp_id"), str) else None
    return {"challenge": ch, "expires_at": _iso(_when(exp)), "summary": summary, "ids": ids, "rp_id": rp,
            "labels": labels}


def requested(w, hid: int, res, *, now=None, cfg: dict | None = None, request_id: int | None = None) -> dict:
    """What the machine answered to `request`, in the caller's write (no commit). Only an `awaiting` row of that request
    whose answer is not recorded yet is written. {ok: true, challenge, expires_at, summary} → still awaiting, the answer in
    `approve_json` (`_approval_of`, the summary cleaned as others' text), the egress row ok. {ok: false, why} → a draft
    again with that why (a key of REQUEST_WHY, else bad_reply), the egress row not ok. A MachineError raised before the
    machine acted (refused, off, machine_off, no_route, …) → a draft with that key, the egress row not ok. A timeout, an
    unreadable answer or one of another shape (the request may be stored there) → a draft with `unreachable`, the egress
    row's outcome unknown, and `stop` true: the caller sends a best-effort stop for that number. {state, error, stop}."""
    DB.begin_write(w)
    row = get(w, hid)
    if row is None:
        return {"state": None, "error": None, "stop": False}
    if row["state"] != "awaiting" or row.get("approve_json") or (request_id is not None and row.get("request_id") != request_id):
        return {"state": row["state"], "error": row.get("error"), "stop": False}
    e = _egress_of(w, hid)
    at = _iso(_now(now))
    if isinstance(res, dict) and res.get("ok") is True:
        appr = _approval_of(w, cfg, row, res)
        if appr is not None:
            _update(w, hid, {"approve_json": json.dumps(appr), "updated_at": at})
            if e is not None:
                egress.done(w, e, True)
            return {"state": "awaiting", "error": None, "stop": False}
    elif isinstance(res, dict) and res.get("ok") is False:
        why = res.get("why") if res.get("why") in HM.REQUEST_WHY else "bad_reply"
        _back_to_draft(w, row, why, at, outcome=why)
        if e is not None:
            egress.done(w, e, False)
        return {"state": "draft", "error": why, "stop": why == "bad_reply"}
    elif isinstance(res, HM.MachineError) and res.why not in AMBIGUOUS:
        why = res.why if res.why in ERRORS else "refused"
        _back_to_draft(w, row, why, at, outcome=why)
        if e is not None:
            egress.done(w, e, False)
        return {"state": "draft", "error": why, "stop": False}
    _back_to_draft(w, row, "unreachable", at, outcome="unreachable")
    return {"state": "draft", "error": "unreachable", "stop": True}


def forget_request(cfg: dict, row: dict) -> bool:
    """A best-effort `stop` of a request whose answer was lost (it may be stored there): with nothing held, whatever the
    switches say (as Stop). Whether the machine answered."""
    if not row.get("machine") or row.get("request_id") is None:
        return False
    try:
        HM.call(_reaching(cfg), row["machine"], "stop", [str(row["request_id"])])
        return True
    except HM.MachineError:
        return False


ASSERTION_KEYS = ("id", "authenticator_data", "client_data_json", "signature")
ASSERTION_MAX = 2048


def clean_assertion(body) -> dict | None:
    """The page's WebAuthn assertion exactly as the wrapper takes it: its four keys, each base64url text with no padding,
    1 to ASSERTION_MAX characters; None for anything else (nothing is sent)."""
    if not isinstance(body, dict) or set(body) != set(ASSERTION_KEYS):
        return None
    for k in ASSERTION_KEYS:
        v = body[k]
        if not isinstance(v, str) or not 0 < len(v) <= ASSERTION_MAX or not re.fullmatch(r"[A-Za-z0-9_-]+", v):
            return None
    return {k: body[k] for k in ASSERTION_KEYS}


def approve(cfg: dict, row: dict, assertion: dict) -> dict:
    """THE one call that can start a run: the wrapper's `approve` with the request's number and his passkey's assertion as
    one JSON object on stdin. The machine verifies the signature against a key in its OWN file and only then launches;
    Factotum holds nothing that could make one. OUTSIDE every lock; its one caller is `api.handoff_approve`. Raises
    MachineError."""
    a = clean_assertion(assertion)
    if a is None:
        raise HM.MachineError("refused")
    return HM.call(cfg, row["machine"], "approve", [machine_hid(row)], stdin=a)


def _label_of(w, row: dict, credential_id) -> str | None:
    """The label of the key that approved: the machine's name for it, else his stored passkey's, else None."""
    from . import passkeys
    if not isinstance(credential_id, str):
        return None
    lab = (_jl(row.get("approve_json"), {}).get("labels") or {}).get(credential_id)
    if isinstance(lab, str) and lab:
        return lab[:40]
    return next((p["label"] for p in passkeys.rows(w) if p["credential_id"] == credential_id), None)


def _use_card(w, row: dict) -> None:
    if row.get("card_id") is not None:
        w.execute("UPDATE cards SET state = 'accepted', decided_at = ?, decided_by = ?, decided_how = 'tap', rev = rev + 1 "
                  "WHERE id = ? AND state = 'waiting'", (DB.now_iso(), row.get("sent_from"), row["card_id"]))


def claim(w, hid: int, request_id, *, now=None) -> dict:
    """The approve route's claim, in ONE short write before the machine is reached (the caller commits): the row moves from
    `awaiting` to `starting` only while it is awaiting THAT request (`request_id`, the one the page's approval names) and the
    machine's challenge is recorded; `error` is the marker `unreachable` (the approval may reach the machine from now on) and
    `sent_at` the claim's time. {claimed: true}; {already: <state>} for a row that is not awaiting (a draft after a Refuse
    or a lapse, starting, running, an end): no machine may then be called. Stale gone, stale (awaiting another request),
    no_request (awaiting, the machine's answer not recorded yet)."""
    DB.begin_write(w)
    at = _iso(_now(now))
    n = w.execute("UPDATE handoffs SET state = 'starting', error = 'unreachable', sent_at = ?, updated_at = ? WHERE id = ? AND "
                  "state = 'awaiting' AND request_id = ? AND approve_json IS NOT NULL", (at, at, hid, request_id)).rowcount
    if n == 1:
        return {"claimed": True}
    row = get(w, hid)
    if row is None:
        raise Stale("gone")
    if row["state"] != "awaiting":
        return {"already": row["state"]}
    if row.get("request_id") != request_id:
        raise Stale("stale")
    raise Stale("no_request")


def withdraw(w, hid: int, request_id, why: str, *, now=None) -> bool:
    """A request that must not be approved any more (its machine switched off, its folder changed or gone in Settings): the
    card a draft again with `why`, only while it is awaiting that request (the caller has sent the machine a stop and
    commits). Whether it was written."""
    DB.begin_write(w)
    row = get(w, hid)
    if row is None or row["state"] != "awaiting" or row.get("request_id") != request_id:
        return False
    _back_to_draft(w, row, why, _iso(_now(now)), outcome=why)
    return True


def changed_since(cfg: dict, row: dict) -> str | None:
    """Why an awaiting request may no longer be approved, from Settings now, or None: `machine_off` (its machine switched
    off), `folder_changed` (the folder it was confirmed against is gone from that machine, or its path, default branch,
    allow list or model is not what the request carries)."""
    m = HM.machine(cfg, row.get("machine")) if isinstance(row.get("machine"), str) else None
    if m is not None and m["off"]:
        return "machine_off"
    entry = _folder_now(cfg, row.get("machine"), row.get("folder_key"))
    if entry is None or _carried(entry) != {k: row.get(k) for k in ("path", "default_branch", "allow_json", "model")}:
        return "folder_changed"
    return None


def _made_at(w, row: dict):
    r = w.execute("SELECT made_at FROM handoff_requests WHERE id = ?", (row.get("request_id"),)).fetchone() \
        if row.get("request_id") is not None else None
    return r[0] if r else row.get("sent_at")


def _back_to_waiting(w, row: dict, why, at: str, now: datetime) -> str:
    """A claimed request the machine did not act on (a signature it did not take, a refusal before it acted, `pending` on the
    poll): `awaiting` again with `why`, its send time the request's own, while its approval's time has not passed (plus
    CLOCK_SLACK_S); else a draft `lapsed` ("Not approved. Nothing ran."). The state written."""
    exp = _when(_jl(row.get("approve_json"), {}).get("expires_at"))
    if exp is not None and now < exp + timedelta(seconds=CLOCK_SLACK_S):
        _update(w, row["id"], {"state": "awaiting", "error": why, "sent_at": _made_at(w, row), "approved_by": None, "updated_at": at})
        return "awaiting"
    _back_to_draft(w, row, "lapsed", at, outcome="lapsed")
    return "draft"


def approved(w, hid: int, res, *, now=None, credential_id: str | None = None, request_id: int | None = None) -> dict:
    """What the machine answered to `approve`, in the caller's write (no commit); only a row of that request that `claim`
    made `starting` (or one still `awaiting`) is written. {started: true, …} → running (the worktree and the branch kept, the
    stall clock and sent_at from now, who approved by the key's label), the card accepted (used up), the request
    `approved`. {ok: false, why: not_approved, touched: false} → awaiting again while its time has not passed (he may try
    again; the fifth failure drops it there), else a draft `lapsed`. Another refusal with `touched: false` (nothing was
    touched: lapsed, unknown, changed, busy, dirty, …) → a draft again with that why. `touched: true` (the launch had begun)
    → failed, error not_started, the card used up. MachineError machine_off → a draft (`stop` true: the caller drops the
    request there). Any other MachineError raised before the machine acted → awaiting again with that key. A timeout, an
    unreadable answer or one of another shape → `starting` with the marker `unreachable`, the card NOT used up: the poll
    settles it (the run found running, ended or lost uses it up; the request still pending there puts the row back to
    awaiting or a draft, the card still waiting). {state, error, stop}."""
    DB.begin_write(w)
    row = get(w, hid)
    if row is None:
        return {"state": None, "error": None, "stop": False}
    if row["state"] not in ("awaiting", "starting") or (request_id is not None and row.get("request_id") != request_id):
        return {"state": row["state"], "error": row.get("error"), "stop": False}
    t = _now(now)
    at = _iso(t)
    if isinstance(res, dict) and res.get("started") is True and res.get("ok") is not False:
        st = HM.clean_status({"state": "running", "worktree": res.get("worktree"), "branch": res.get("branch")})
        _update(w, hid, {"state": "running", "worktree": st["worktree"], "branch": st["branch"], "last_event_at": at, "sent_at": at,
                         "approved_by": _label_of(w, row, credential_id), "error": None, "updated_at": at})
        _outcome(w, row, "approved")
        _use_card(w, row)
        return {"state": "running", "error": None, "stop": False}
    if isinstance(res, dict) and res.get("ok") is False and type(res.get("touched")) is bool:
        why = res.get("why") if res.get("why") in HM.REQUEST_WHY else "bad_reply"
        if not res["touched"] and why == "not_approved":
            state = _back_to_waiting(w, row, "not_approved", at, t)
            return {"state": state, "error": "not_approved" if state == "awaiting" else "lapsed", "stop": False}
        if not res["touched"]:
            _back_to_draft(w, row, why, at, outcome=why)
            return {"state": "draft", "error": why, "stop": False}
        _update(w, hid, {"state": "failed", "error": "not_started", "updated_at": at})
        _outcome(w, row, why)
        _use_card(w, row)
        return {"state": "failed", "error": "not_started", "stop": False}
    if isinstance(res, HM.MachineError) and res.why == "machine_off":
        _back_to_draft(w, row, "machine_off", at, outcome="machine_off")
        return {"state": "draft", "error": "machine_off", "stop": True}
    if isinstance(res, HM.MachineError) and res.why not in AMBIGUOUS:
        why = res.why if res.why in ERRORS else "refused"
        state = _back_to_waiting(w, row, why, at, t)
        return {"state": state, "error": why if state == "awaiting" else "lapsed", "stop": False}
    _update(w, hid, {"state": "starting", "error": "unreachable", "sent_at": at, "approved_by": _label_of(w, row, credential_id),
                     "updated_at": at})
    _outcome(w, row, "unknown")                           # the card is NOT used up yet: only once the run is known (the poll)
    return {"state": "starting", "error": "unreachable", "stop": False}


def refuse(cfg: dict, db_path: str, hid: int, *, now=None) -> dict:
    """He refused a request: an `awaiting` hand-off only (Stale not_awaiting; gone). The row read and the connection
    committed, the machine's `stop` of that request number with nothing held (it drops the pending request; a machine
    that does not answer lets it lapse there), then one short write: the card a draft again, `not_approved` ("Not
    approved. Nothing ran."), the request `refused`, only while the row is still awaiting that request. {state, error}."""
    conn = DB.connect(db_path)
    try:
        row = get(conn, hid)
        conn.commit()
        if row is None:
            raise Stale("gone")
        if row["state"] == "starting":
            raise Stale("busy")                                   # an approval of it is on its way to the machine
        if row["state"] != "awaiting":
            raise Stale("not_awaiting")
        forget_request(cfg, row)
        DB.begin_write(conn)
        try:
            cur = get(conn, hid)
            if cur is not None and cur["state"] == "awaiting" and cur.get("request_id") == row.get("request_id"):
                _back_to_draft(conn, cur, "not_approved", _iso(_now(now)), outcome="refused")
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        cur = get(conn, hid)
        conn.commit()
        return {"state": cur["state"] if cur else None, "error": cur.get("error") if cur else None}
    finally:
        conn.close()


def lapse(w, row: dict, *, now: datetime) -> bool:
    """An `awaiting` hand-off whose approval did not come in time, in the caller's write (no commit): past the machine's
    expiry (at most WAIT_MAX after the send) plus CLOCK_SLACK_S, a draft again with `lapsed` ("Not approved. Nothing ran.");
    one whose request's answer was never recorded, REQUEST_STUCK after the send, a draft with `unreachable`. No machine
    is asked: the wrapper drops its own. Whether it lapsed."""
    if row.get("state") != "awaiting":
        return False
    sent = _when(row.get("sent_at")) or _when(row.get("updated_at")) or now
    exp = _when(_jl(row.get("approve_json"), {}).get("expires_at"))
    if exp is not None:
        exp = min(exp, sent + WAIT_MAX)
        if now < exp + timedelta(seconds=CLOCK_SLACK_S):
            return False
        why = "lapsed"
    else:
        if now - sent < REQUEST_STUCK:
            return False
        why = "unreachable"
    _back_to_draft(w, row, why, _iso(now), outcome=why)
    return True


NOTICE_TITLE = "Approve a hand-off?"
NOTICE_TTL_MIN, NOTICE_TTL_MAX, NOTICE_TTL = 60, 3600, 600


def approval_notice(row: dict, *, now=None) -> dict:
    """The notification that asks for an approval (`app_push` notice): a fixed title, the machine, the repository and what
    it may do, the card's address, NO button (the approval needs the page), urgent, and kept by the push service as long as
    the request waits (whole seconds to its expiry, at least NOTICE_TTL_MIN, at most NOTICE_TTL_MAX). The tag is short."""
    from . import prompts
    exp = _when(_jl(row.get("approve_json"), {}).get("expires_at"))
    ttl = NOTICE_TTL if exp is None else max(NOTICE_TTL_MIN, min(NOTICE_TTL_MAX, int((exp - _now(now)).total_seconds())))
    body = " · ".join(prompts.one_line(str(x or "")) for x in (row.get("machine"), row.get("repo"), row.get("may")))
    path = f"/c/{row['card_id']}" if type(row.get("card_id")) is int else "/"
    return {"title": NOTICE_TITLE, "body": body, "path": path, "tag": f"ho-{row.get('request_id') or row['id']}", "actions": [],
            "urgency": "high", "ttl": ttl}


_HELD: set = set()
_HELD_LOCK = threading.Lock()


def is_held(hid) -> bool:
    """Whether an approve, a refuse or a lapse of that hand-off is on its way in this process."""
    with _HELD_LOCK:
        return hid in _HELD


@contextlib.contextmanager
def held(hid):
    """One approve, refuse or lapse of a hand-off at a time in this process: yields True when this caller holds it, False
    when another is on its way (the caller then does nothing)."""
    with _HELD_LOCK:
        mine = hid not in _HELD
        if mine:
            _HELD.add(hid)
    try:
        yield mine
    finally:
        if mine:
            with _HELD_LOCK:
                _HELD.discard(hid)


def copy(w, hid: int) -> None:
    """The owner copied the prompt on the page: `copied_at` only (nothing leaves the machine). Inside the caller's write."""
    DB.begin_write(w)
    if w.execute("UPDATE handoffs SET copied_at = ? WHERE id = ?", (DB.now_iso(), hid)).rowcount != 1:
        raise Stale("gone")


def stoppable(row: dict) -> bool:
    """Whether Stop may act on a hand-off: a live one, or one lost track of (`lost` / `unreachable`)."""
    return row.get("state") in LIVE or (row.get("state") == "lost" and row.get("error") == "unreachable")


def stop(cfg: dict, db_path: str, hid: int, *, now=None) -> dict:
    """Stop a hand-off he sent: the row read and the connection committed, the wrapper's `stop` called with nothing held
    (it works with the switch off, as the poll does), then one short write that moves `updated_at` (a poll in flight then
    leaves its answer for the next pass). A `lost` row whose error is `unreachable` may be stopped too (Factotum lost track:
    the run may still go on there, and the wrapper answers an unknown id harmlessly); every other ended row is not_live.
    {stopping, why}. Stale gone, not_live."""
    conn = DB.connect(db_path)
    try:
        row = get(conn, hid)
        conn.commit()
        if row is None:
            raise Stale("gone")
        if not stoppable(row):
            raise Stale("not_live")
        try:
            res = HM.call(_reaching(cfg), row["machine"], "stop", [machine_hid(row)])
        except HM.MachineError as e:
            return {"stopping": False, "why": e.why}
        DB.begin_write(conn)
        conn.execute("UPDATE handoffs SET updated_at = ? WHERE id = ? AND state IN (?, ?, ?)", (_iso(_now(now)), hid, *LIVE))
        conn.commit()
        return {"stopping": res.get("stopping") is True, "why": res.get("why") if isinstance(res.get("why"), str) else None}
    finally:
        conn.close()


def discard_draft(w, hid) -> None:
    """A prompt card discarded: its hand-off `discarded` while a draft (Stale sent otherwise), its tokens dropped. Called by
    `cards.discard` inside its write."""
    row = get(w, hid) if type(hid) is int else None
    if row is None:
        return
    if row["state"] != "draft":
        raise Stale("sent")
    _update(w, hid, {"state": "discarded", "updated_at": DB.now_iso()})
    _drop_tokens(w, hid)


def undiscard(w, hid) -> None:
    """A discard taken back: the hand-off a draft again (only from discarded). Called by `cards.undo_decision`."""
    if type(hid) is int:
        w.execute("UPDATE handoffs SET state = 'draft', updated_at = ? WHERE id = ? AND state = 'discarded'", (DB.now_iso(), hid))


# --- what is said and shown -----------------------------------------------------------------------------------------------

def _minutes_since(v, now: datetime) -> int:
    d = _when(v)
    return max(0, int((now - d).total_seconds() // 60)) if d else 0


def _draft_reason(cfg: dict, row: dict) -> list:
    """Why a card sent once is a draft again, in Factotum's words (never a machine's): not approved or lapsed; a request
    whose answer was lost; a machine's refusal key (REQUEST_WHY) or a refusal before the machine was reached, each with
    "It was not sent. Nothing ran."."""
    why = row.get("error")
    machine = row.get("machine") or "the machine"
    if why in ("not_approved", "lapsed"):
        return [SAID["not_approved"]]
    if why == "unreachable":
        return [SAID["req_lost"].format(machine=machine)]
    if why == "folder_changed":
        return [SAID["folder_changed"]]
    if why in HM.REQUEST_WHY or why == "bad_reply":
        return [HM.WORDS[HM.request_why(why)].format(machine=machine), SAID["not_sent"]]
    if isinstance(why, str) and why in HM.WORDS and why in ERRORS:
        return [HM._said(why, machine, cfg), SAID["not_sent"]]
    return []


def state_words(conn, cfg: dict, row: dict, *, now=None) -> list:
    """The state of a hand-off in Factotum's words (SAID st_…), the machine the config's name; the cost at API prices when
    one is known; that the machine's sessions are not in Claude Context when it says so. Never the session's report."""
    from . import outside
    from .review_mcp import speakable
    t = _now(now)
    st = row.get("state") or "draft"
    machine = row.get("machine") or "the machine"
    if st == "draft":
        out = _draft_reason(cfg, row) or [SAID["st_draft"]]    # a card that came back says why, not that nothing was sent
    elif st == "awaiting":
        out = [SAID["st_awaiting"]]
    elif st == "discarded":
        out = [SAID["st_draft"]]
    else:
        out = [SAID[f"st_{st}"].format(machine=machine, when=outside._say_time(cfg, row.get("sent_at")),
                                     n=_minutes_since(row.get("last_event_at") or row.get("sent_at"), t))]
        if st == "lost" and row.get("error") == "not_started":
            out.append(SAID["not_started"])
        if row.get("cost_usd") is not None:
            out.append(SAID["cost"].format(amount="$%.2f" % float(row["cost_usd"])))
        if row.get("remote_main_moved"):
            out.append(SAID["moved"])
        m = HM.machine(cfg, row.get("machine")) if row.get("machine") else None
        if m is not None and not m["context_indexed"]:
            out.append(SAID["not_indexed"])
    return [speakable(x) for x in out]


def status_for(conn, cfg: dict, *, session_id, card: str | None = None, now=None) -> dict:
    """`handoff_status`'s answer: the hand-off of `card` (a prompt card), else this session's newest one sent (or sent and
    come back a draft, which then says why), else the newest sent at all. {status, handoff, card, machine, folder, sent_at, ended, cost_usd, session_id (Claude Code's, for Claude
    Context), context_indexed, report: {text, data} (the session's last message: text a stranger wrote, marked as data,
    never an instruction and never said by the server), say: the state in Factotum's words, from_others}."""
    from .review_mcp import DATA
    row = None
    if card is not None:
        row = of_card(conn, int(card[2:])) if isinstance(card, str) and re.fullmatch(r"c:[1-9][0-9]{0,17}", card) else None
        if row is None:
            return {"status": "none", "say": [SAID["st_none"]]}
    else:
        r = None
        if type(session_id) is int:
            r = conn.execute("SELECT id FROM handoffs WHERE aloud_session = ? AND (sent_at IS NOT NULL OR request_id IS NOT NULL) "
                             "ORDER BY id DESC LIMIT 1", (session_id,)).fetchone()
        r = r or conn.execute("SELECT id FROM handoffs WHERE sent_at IS NOT NULL OR request_id IS NOT NULL ORDER BY id DESC LIMIT 1").fetchone()
        row = get(conn, r[0]) if r else None
        if row is None:
            return {"status": "none", "say": [SAID["st_none"]]}
    m = HM.machine(cfg, row.get("machine")) if row.get("machine") else None
    out = {"status": row["state"], "handoff": f"h:{row['id']}", "card": f"c:{row['card_id']}" if row.get("card_id") else None,
           "task": f"t:{row['task_id']}" if row.get("task_id") is not None else None,
           "machine": row.get("machine"), "folder": row.get("folder_key"), "sent_at": row.get("sent_at"), "ended": row["state"] in ENDS,
           "cost_usd": row.get("cost_usd"), "session_id": row.get("claude_session_id"),
           "context_indexed": bool(m and m["context_indexed"]), "say": state_words(conn, cfg, row, now=now)}
    if row.get("result_text"):
        out["report"] = {"text": clean_report(row["result_text"]), "data": DATA}
        out["from_others"] = ["report"]
        out["data"] = DATA
    return out


def _cached_ready(cfg: dict, name: str, folder: str | None) -> dict | None:
    """The newest readiness `handoff_machines.ready` gave for (machine, folder), whatever its age (its `checked_at` says
    when), for DISPLAY: a card's machines and Settings' rows. None when this service never asked. Never reaches a machine
    (a GET never does: Planner's call 11) and never allows a send: the confirm checks afresh (`_confirmed_ready` reads the
    fingerprinted cache). Before 2026-11-26 it was the fingerprinted cache within READY_CACHE_S, so an answer lapsed after
    two minutes and a folder changed in Settings dropped every answer at once (the card then offered only its own values)."""
    return HM.last_ready(name, folder)


def _ready_public(r: dict | None, folder: str | None) -> dict | None:
    """A readiness as the page gets it: {ok, why, warn, limits, checked_at}. For a folder its own answer (ok and why); the
    limits the machine's own (the folder's copy, else the machine's when the check stopped before the folders)."""
    if r is None:
        return None
    f = (r.get("folders") or {}).get(folder) if folder else None
    why = r.get("why") or ((f or {}).get("why") if f and not f.get("ok") else None)
    return {"ok": bool(r.get("ok")) and (f is None or bool(f.get("ok"))), "why": why, "warn": r.get("warn"),
            "limits": (f.get("limits") if f else None) or r.get("limits"), "checked_at": r.get("checked_at")}


def folders_ready(cfg: dict, name: str, keys) -> dict:
    """{key: {ok, why, checked_at}} for each folder key of a machine that was ever checked (Settings' folder rows), from the
    newest answer kept for display; a key never checked is left out."""
    out = {}
    for k in keys:
        r = _cached_ready(cfg, name, k)
        p = _ready_public(r, k)
        if p is not None and (k in (r.get("folders") or {}) or not r.get("ok")):
            out[k] = {"ok": p["ok"], "why": p["why"], "checked_at": p["checked_at"]}
    return out


def public(conn, cfg: dict, hid: int) -> dict | None:
    """What of a hand-off the page gets (its card): the prompt EXACTLY as it would be sent and its SHA-256 (the page sends
    that hash back with the sheet), whether he edited it, the model's fields, the mark and the copied-line flags, the
    repository, the folder, the machines it may run on with their cached readiness (never a check here), the settings,
    the state with its words, the times and the session's report. `from_others` names what others wrote (the prompt and
    the fields are a model's, the report a session's): drawn as plain text. Never a token, a binding or the fence's
    inputs. None for no such hand-off."""
    row = get(conn, hid)
    if row is None:
        return None
    inp = _inputs(row)
    t = DB.get_task(conn, row["task_id"]) if row.get("task_id") is not None else None
    machines = []
    for n in _jl(row.get("may_run_on_json"), []):
        m = HM.machine(cfg, n)
        fk = HM.folder_on(cfg, n, row["repo"]) if m else None
        entry = _folder_now(cfg, n, fk) if fk is not None else None
        problem = HM.WORDS[m["problem"]] if m and m["problem"] else (None if m else HM.WORDS["no_route"])
        if m and not problem and m["off"]:                    # switched off in Settings: not offered, whatever it answered before
            problem = HM.WORDS["machine_off"].format(machine=m["name"])
        machines.append({"name": n, "route": m["route"] if m else None, "folder": fk, "problem": problem,
                         "usable": n in _usable(cfg, [n]), "ready": _ready_public(_cached_ready(cfg, n, fk), fk) if m else None,
                         "model": entry.get("model") if entry else None})
    return {"id": row["id"], "card_id": row.get("card_id"), "task": {"id": t["id"], "name": t["name"]} if t else None,
            "state": row["state"], "prompt": row["prompt"], "prompt_sha256": row["prompt_sha256"], "prompt_edited": bool(row["prompt_edited"]),
            "fields": inp["fields"], "mark": mark_words(row), "copied": _jl(row.get("copied_lines_json"), []), "repo": row.get("repo"),
            "folder": row.get("folder_key"), "machine": row.get("machine"), "machines": machines, "settings": settings_of(row),
            "enabled": HM.enabled(cfg), "sent_at": row.get("sent_at"), "sent_from": row.get("sent_from"), "copied_at": row.get("copied_at"),
            "claude_session_id": row.get("claude_session_id"), "worktree": row.get("worktree"), "branch": row.get("branch"),
            "last_event_at": row.get("last_event_at"), "cost_usd": row.get("cost_usd"), "error": row.get("error"),
            "report": row.get("result_text"), "said": state_words(conn, cfg, row), "updated_at": row.get("updated_at"),
            "path": row.get("path"), "default_branch": row.get("default_branch"), "allow": _jl(row.get("allow_json"), []),
            "model": row.get("model"), "request_id": row.get("request_id"), "approved_by": row.get("approved_by"),
            "approval": approval_public(row),
            "from_others": ["prompt", "fields", "report", "approval"]}


def approval_public(row: dict) -> dict | None:
    """What the page needs to ask for his approval while a hand-off is `awaiting` and the machine answered its request:
    {challenge, expires_at, summary (what the machine says it would run, cleaned: others' text), ids (the credential ids
    to ask for), rp_id (the machine's, from its readiness, or null)}; else None."""
    if row.get("state") != "awaiting":
        return None
    a = _jl(row.get("approve_json"), {})
    if not isinstance(a.get("challenge"), str):
        return None
    return {"challenge": a["challenge"], "expires_at": a.get("expires_at"), "summary": clean_summary(a.get("summary")) or {},
            "ids": [i for i in a.get("ids") or [] if isinstance(i, str)], "rp_id": a.get("rp_id") if isinstance(a.get("rp_id"), str) else None}
