"""A hand-off to Claude Code after it was sent (the assistant, stage 5): its row, its states, and the scheduler's poll.

A hand-off is one row of `handoffs`. Drafting and the send are Task 4's; this module only follows a sent one. The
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

The states (Python's): draft, starting, running, stalled (alive, no new event for `handoff.stall_minutes`; reported,
never killed), finished (ended by itself with a result of subtype success), failed (any other end), stopped (ended by
Stop), lost (the wrapper never knew it two minutes after the send: it did not start; or LOST_AFTER_FAILURES polls in a
row got no answer), discarded (a draft thrown away). The time limit is the wrapper's: Factotum only reports."""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from . import config as C, db as DB, handoff_machines as HM
from .claude import runner

STATES = ("draft", "starting", "running", "stalled", "finished", "failed", "stopped", "lost", "discarded")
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
# Why a hand-off failed, was lost or was not reached: a fixed key in `handoffs.error`, never a machine's own words.
ERRORS = ("auth", "time_limit", "gone", "not_started", "reboot", "no_result", "error", "unreachable", "unknown", "identity")

SAID = {
    "st_draft": "That prompt has not been sent.", "st_starting": "The session on {machine} is starting.",
    "st_running": "The session on {machine} is running. It started {when}.",
    "st_stalled": "The session on {machine} has sent nothing for {n} minutes.",
    "st_finished": "The session on {machine} finished. Its report is on the card.",
    "st_failed": "The session on {machine} stopped with an error.",
    "st_stopped": "The session on {machine} was stopped.", "st_lost": "Factotum lost track of the session on {machine}.",
    "st_none": "No prompt has been sent yet.", "not_started": "It did not start. Nothing ran.", "cost": "It cost {amount} at API prices.",
    "not_indexed": "That machine's sessions are not in Claude Context.",
    "ev_finished": "The Claude Code session on {machine} finished",
    "ev_failed": "The Claude Code session on {machine} stopped with an error",
    "ev_stopped": "The Claude Code session on {machine} was stopped",
    "ev_lost": "Factotum lost track of the Claude Code session on {machine}",
    "ev_moved": ", and the default branch moved during this run",
    "moved": "The default branch moved during this run.",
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
    failed = st is None or (st.get("state") == "unknown" and st.get("why") != "identity" and state != "starting")
    if failed:
        n = int(row.get("check_failures") or 0) + 1
        up.update(check_failures=n, error="unreachable" if st is None else "unknown")
        if n >= LOST_AFTER_FAILURES:
            new = "lost"
    else:
        up.update(check_failures=0, error=None)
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
                new, up["error"] = "lost", "not_started"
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


def poll(db_path: str, cfg: dict, *, now: datetime | None = None) -> int:
    """Every live hand-off once, oldest first: its status from its machine with no transaction open (the connection has
    committed before every call), then one short write that reads the row again and applies the answer only when the row
    is as it was read. A machine that did not answer is not asked again in this pass. Returns how many hand-offs changed
    state."""
    reach = _reaching(cfg)
    conn = DB.connect(db_path)
    changed = 0
    try:
        live = [dict(r) for r in conn.execute(f"SELECT * FROM handoffs WHERE state IN ({','.join('?' * len(LIVE))}) ORDER BY id", LIVE).fetchall()]
        conn.commit()
        silent: set[str] = set()
        for row in live:
            t = now or datetime.now(timezone.utc)
            st = None
            name = str(row.get("machine") or "")
            if name and name.lower() not in silent:
                conn.commit()                                     # never a lock or an open transaction across the machine
                try:
                    st = HM.clean_status(_raw_clean(HM.call(reach, name, "status", [str(row["id"])])))
                except HM.MachineError:
                    silent.add(name.lower())                      # not asked again this pass: one bounded wait per machine
            DB.begin_write(conn)
            try:
                cur = conn.execute("SELECT * FROM handoffs WHERE id = ?", (row["id"],)).fetchone()
                if cur is None or cur["state"] != row["state"] or cur["updated_at"] != row["updated_at"]:
                    conn.rollback()                               # changed meanwhile (a Stop, another poll): the next pass reads it
                    continue
                if apply_status(conn, cfg, dict(cur), st, now=t) != row["state"]:
                    changed += 1
                conn.commit()
            except Exception:
                conn.rollback()
                raise
    finally:
        conn.close()
    return changed
