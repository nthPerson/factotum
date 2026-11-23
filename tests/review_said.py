"""Review aloud's sayings, recorded on bb3ab54 (the assistant, stage 2A, Task 1).

Stage 2 extends Review aloud's voice to every tab: it renames the model's tools, replaces its prompt and adds keys to its
message, while Review mode must say EXACTLY what it says today. This is the proof. `said_script` drives one fixed script
through the real routes (`/api/aloud/start`, `speak`, `said`, `say`, `reply`, `stop`, `sample`, `GET /api/aloud`, a press
on Review, the tray's Apply), with typed, tapped and "spoken" turns (the speech worker's silent engine hears a scripted
clip, `b"SCRIPT:"` + JSON) and a stand-in Claude (`tests/aloud_fakes.py`'s FakeClaude under a real `aloud.assistant
.Assistant`; each scripted tool step calls the real tool through the aloud MCP server's `dispatch` with the nonce and the
session its process was really handed), and records, step by step, every sentence said or shown, every question asked,
the flags of each turn, the message the stand-in was sent, what the stand-in's turn said, and what was staged and what is
in front after the step. `tests/golden/review_said.json` holds what bb3ab54 recorded (`record_said`, only on bb3ab54, two
runs agreeing); `tests/test_review_said.py` replays the script and compares (`same_said`).

The one table a later task edits is TOOL (the tools' names: every scripted tool step names its tool through it, never by a
literal name anywhere else in this file). Nothing else here, in the golden file or in the test, is edited after bb3ab54.

Determinism. Every module of the factotum package is imported before `review_parity.freeze` replaces the clocks, so no
module first imported during the run keeps the real clock (the run checks that at its end); `freeze` fixes the wall clock
(moved two seconds a step), Review's day, the owner's clock and the tokens and nonces `secrets` hands out; the turns'
monotonic clock (`turns.clock`, a say's late bound) is the script's own, moved only by the late step; a Claude turn is one
step: its reply is polled until done (or, for a turn that hangs, until the sentences it says before it hangs) and the
fake's model text always follows its tool calls, so each sentence is judged against a settled tray. Nothing here waits on
the wall clock but bounded waits for a condition."""
from __future__ import annotations

import base64
import contextlib
import importlib
import json
import os
import pkgutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

import factotum

from aloud_fakes import FakeClaude, FakeClips
from stage4_helpers import mk
from test_review_groups import new
from review_parity import CLOCK, D, _RDATE, _RDT, _factotum_modules, freeze, norm, parity_cfg, parity_world

SAID_BASE = "bb3ab54"
TOOL = {"decide": "review_decide", "edit": "review_edit", "undo": "review_undo", "next": "review_next",
        "more": "review_more", "status": "review_status"}        # the one table Task 4 edits; every fake tool step names TOOL[...]
MESSAGE_NEW = frozenset({"mode", "focus", "list", "walk", "card"})   # keys a Review-mode message may gain (design §14.2)
HERE = Path(__file__).parent
GOLDEN_SAID = HERE / "golden" / "review_said.json"
SAME = "<same as the step before>"           # in the file only: a `tray` unchanged since the step before (load_said puts it back)
DEADLINE = {"claude.timeouts_s.aloud_turn": 120}                  # a stand-in turn's deadline: no load makes a scripted turn miss it
WAIT_S = 120                                # the most any condition is waited for (a reply's end, a job, a judged sentence): never a sleep


# --- what the script must exercise ---------------------------------------------------------------------------------

REQUIRED = frozenset({
    "speak_item", "speak_end", "said",
    "typed_keep", "typed_next", "typed_back", "typed_later_day", "typed_later_which_day", "day_answer",
    "typed_risky_asked", "tapped_yes", "tapped_no", "lapsed_tap",
    "apply_readback", "apply_yes", "undo", "stop",
    "voice_keep", "voice_loose_close_asked", "voice_faint_yes_again", "voice_backchannel", "voice_echo", "not_understood",
    "claude_edit_then_keep", "claude_false_claim", "claude_asks", "claude_status", "claude_not_front", "claude_replay",
    "claude_released", "claude_spent", "claude_no_claude",
})


class ScriptError(AssertionError):
    """The script did not do what a step says it does (the world or the code moved under it)."""


# --- the clocks: every module imported before they are replaced, the turns' monotonic clock the script's own -------

SKIP_IMPORT = ("factotum.__main__", "factotum.speech.worker")       # the command line, and the worker's own process


def import_all() -> list[str]:
    """Every module of the factotum package imported now, so `freeze` replaces the clock in each (one first imported during
    the run would keep the real one: stage 1's hole). Answers their names."""
    out = []
    for m in pkgutil.walk_packages(factotum.__path__, "factotum."):
        if m.name not in SKIP_IMPORT:
            importlib.import_module(m.name)
            out.append(m.name)
    return out


def real_clocks() -> list[str]:
    """The loaded factotum modules that still bind the real `datetime` or `date`: [] after `freeze` (the run checks it at its
    end, so a module first imported during the run is a failure, never a recording on the real clock)."""
    return [m.__name__ for m in _factotum_modules() if m.__name__ not in SKIP_IMPORT
            and (m.__dict__.get("datetime") is _RDT or m.__dict__.get("date") is _RDATE)]


class Mono:
    """`turns.clock`: the monotonic clock a say's late bound is measured on, fixed; `late_by(s)` makes the next say's turn
    read `s` seconds later than its arrival at every read after the first (the route's arrival stamp)."""

    def __init__(self):
        self.t, self.jump, self.reads = 1000.0, 0.0, 0

    def __call__(self) -> float:
        self.reads += 1
        return self.t + (self.jump if self.reads > 1 else 0.0)

    def late_by(self, s: float) -> None:
        self.jump, self.reads = float(s), 0

    def settle(self) -> None:
        self.t += self.jump
        self.jump, self.reads = 0.0, 0


# --- the world: parity_world, and what this script adds to it ----------------------------------------------------------

LONG_TEXT = "Keep the " + " ".join(["departmental", "reimbursement", "documentation", "requirements"] * 18) + " in one folder."
NOTES_TEXT = " ".join(f"Sentence {w} lists " + " ".join(["departmental", "reimbursement", "documentation", "requirements", "administrative",
                                                            "authorisations"] * 3) + "." for w in ("one", "two", "three"))
AT = "2026-11-18T17:00:00+00:00"


def said_world(conn) -> None:
    """parity_world's tasks, and: a long text of one sentence on the fading task (Task-3), so a "more" on it is longer
    than a spoken answer and its one sentence longer than a clip (cut on a word); Task-1 on Top (a close of it is asked
    first) with a text of three long sentences (its "more" is said in part, "And more on the screen."); a second card, a
    planner's new task. Commits."""
    conn.execute("UPDATE tasks SET context = ? WHERE id = 3", (LONG_TEXT,))
    conn.execute("UPDATE tasks SET top_rank = 1, context = ? WHERE id = 1", (NOTES_TEXT,))
    conn.execute("INSERT INTO evidence (task_id, kind, ref, account, label, excerpt, at) VALUES (NULL, 'proposal', ?, NULL, "
                 "'create: Renew the gym membership', 'renewal mail', ?)",
                 (json.dumps({"op": "create", "fields": {"name": "Renew the gym membership", "project": "Personal", "effort": "XS"}}), AT))
    conn.commit()


def arrive_urgent(conn) -> None:
    """Two tasks with a firm date today arrive (ids after the cards' new tasks)."""
    mk(conn, 40, name="Pay the parking fine", hard=1, due="2026-11-19", created_at="2026-11-18T21:30:00+00:00", last_mention_at="2026-11-18")
    mk(conn, 41, name="Renew the bus pass", hard=1, due="2026-11-19", created_at="2026-11-18T21:40:00+00:00", last_mention_at="2026-11-18")


QUIET = dict(last_reviewed_at="2026-11-10", last_mention_at="2026-11-18")      # decided before, still mentioned: no reason of its own
LONG_WORDS = ("Electroencephalographically", "counterrevolutionaries", "antidisestablishmentarian", "phosphatidylethanolamine",
              "electrocardiographically", "uncharacteristically", "incomprehensibilities", "internationalisation")


def arrive_kinds(conn) -> None:
    """Session C's world, every kind of item Review reads that the first two sessions do not: a Last call (a firm date
    passed over last_call_days), Thread updated, Mentioned in Slack, Ripple suggests, Free now, A task it waited on closed,
    All steps done, Back from Later, Soft date slipped, Back (reopened from faded by a recording), a recording's six new tasks
    with long names (an item whose `say` is longer than a clip), and three cards: from mail, from Slack, from a ripple. Ids
    50 to 75; the evidence's stamps fixed; the batches applied on the script's clock. Commits."""
    from factotum import batches
    mk(conn, 50, name="Return the borrowed tripod", due="2026-11-15", **QUIET)
    mk(conn, 51, name="File the conference visa letter", hard=1, due="2026-11-11", **QUIET)
    mk(conn, 52, name="Call the bike shop", snoozed_until="2026-11-18", **QUIET)
    mk(conn, 53, name="Send the poster draft", **QUIET)
    conn.execute("INSERT INTO evidence (task_id, kind, ref, account, label, excerpt, at) VALUES (53, 'slack_mention', 'slack:C1:p2', 'Lab', "
                 "'#lab · Max M: can you send the poster draft?', 'Max M in #lab', ?)", (AT,))
    mk(conn, 54, name="Answer the venue about catering", **QUIET)
    conn.execute("INSERT INTO evidence (task_id, kind, ref, label, excerpt, at) VALUES (54, 'thread_updated', 'conv-12', 'Re: catering numbers', "
                 "'Dana Doe', ?)", (AT,))
    mk(conn, 55, name="Restring the cello", status="faded", **QUIET)
    batches.apply(conn, [{"op": "reopen", "task_id": 55, "fields": {}}], "plaud", D)
    mk(conn, 56, name="Book the rehearsal room", **QUIET)
    conn.execute("INSERT INTO evidence (task_id, kind, ref, account, label, excerpt, at) VALUES (56, 'proposal', ?, 'ripple', 'due Monday', "
                 "'The room moved to Monday.', ?)", (json.dumps({"op": "set", "task_id": 56, "fields": {"due": "2026-11-23"}}), AT))
    mk(conn, 57, name="Print the handouts", **QUIET)
    mk(conn, 58, name="Get the printer fixed", **QUIET)
    batches.apply(conn, [{"op": "link", "task_id": 57, "fields": {"kind": "waits_on", "other": 58}}], "ui", D)
    batches.apply(conn, [{"op": "done", "task_id": 58, "fields": {}}], "ui", D)
    mk(conn, 59, name="Mail the signed lease", **QUIET)
    mk(conn, 60, name="Find a notary", **QUIET)
    batches.apply(conn, [{"op": "link", "task_id": 59, "fields": {"kind": "waits_on", "other": 60}}], "ui", D)
    batches.apply(conn, [{"op": "drop", "task_id": 60, "fields": {}}], "ui", D)
    mk(conn, 61, name="Finish the grant report", **QUIET)
    mk(conn, 62, name="Write the budget section", **QUIET)
    batches.apply(conn, [{"op": "link", "task_id": 62, "fields": {"kind": "part_of", "other": 61}}], "ui", D)
    batches.apply(conn, [{"op": "done", "task_id": 62, "fields": {}}], "ui", D)
    for i in range(6):
        new(conn, 70 + i, rec="of_ccc", name=" ".join(LONG_WORDS[(i + k) % 8] for k in range(8)), due="2026-11-27")
    conn.execute("INSERT INTO evidence (task_id, kind, ref, account, label, excerpt, at) VALUES (NULL, 'proposal', ?, 'me@example.edu', "
                 "'create: Fill in the lab safety form', 'the safety officer asks for it', ?)",
                 (json.dumps({"op": "create", "fields": {"name": "Fill in the lab safety form", "due": "2026-11-25"},
                              "mail": {"ref": "conv-20", "account": "me@example.edu", "subject": "Lab safety form",
                                       "sender": "Dana Doe <dana@example.org>", "at": "2026-11-18T09:00:00Z"}}), AT))
    conn.execute("INSERT INTO evidence (task_id, kind, ref, account, label, excerpt, at) VALUES (NULL, 'slack_mention', 'slack:C1:p3', 'Lab', "
                 "'#lab · Max M: could someone book the projector?', 'Max M in #lab', ?)", (AT,))
    conn.execute("INSERT INTO evidence (task_id, kind, ref, account, label, excerpt, at) VALUES (NULL, 'proposal', ?, 'ripple', "
                 "'create: Return the projector', 'the rehearsal moved', ?)", (json.dumps({"op": "create", "fields": {"name": "Return the projector"}}), AT))


def suggest_change(conn) -> None:
    """The planner suggests a date for Task-57 after it was read out: its suggested answer is another now."""
    conn.execute("INSERT INTO evidence (task_id, kind, ref, label, excerpt, at) VALUES (57, 'proposal', ?, 'due Tuesday', "
                 "'The print shop opens Tuesday.', ?)", (json.dumps({"op": "set", "task_id": 57, "fields": {"due": "2026-11-24"}}), AT))


# --- one run -----------------------------------------------------------------------------------------------------------

def scripted_pcm(text: str, logprob) -> str:
    """A clip the silent engine's ear hears as `text` with `logprob` (base64, as the page sends it; whole PCM16 samples)."""
    raw = b"SCRIPT:" + json.dumps({"text": text, "logprob": logprob}).encode("utf-8")
    raw += b"\0" * (len(raw) % 2)
    return base64.b64encode(raw).decode("ascii")


def _q(q) -> dict | None:
    """A question as the bar draws it: its words and its kind (the seq is the page's handle, not what is asked)."""
    return {"ask": q.get("ask"), "kind": q.get("kind")} if isinstance(q, dict) else None


_TOOL_KEY = {v: k for k, v in TOOL.items()}


class _StandIn(FakeClaude):
    """FakeClaude that knows which of its processes is answering the turn now (the one whose thread took the line), so a
    tool step calls the tool as that process's own child would."""

    def __init__(self, turns=None):
        super().__init__(turns)
        self.turn_proc = None

    def next_turn(self) -> list:
        me = threading.current_thread()
        self.turn_proc = next((p for p in self.procs if p.thread is me), None)
        return super().next_turn()


class _Run:
    """One run of the script on one database: the routes through a TestClient, the reading voice and the ear the speech
    worker's silent engine, the assistant an Assistant over a FakeClaude. Every call is one step: the clock moves, the call
    is made, and what it said, asked and left is recorded (`want` checks the answer first, so a label is never claimed for
    a step that did something else)."""

    def __init__(self, path: Path, cfg: dict, day: dict, mono: Mono, mp):
        from fastapi.testclient import TestClient
        from factotum import api, speech
        from factotum.aloud import assistant as A
        self.path, self.cfg, self.day, self.mono, self.mp = path, cfg, day, mono, mp
        self.client = TestClient(api.create_app(cfg, db_path=str(path)))
        self.client.__enter__()                    # one event loop for the run's requests (the app has no startup hook)
        st = self.client.app.state
        silent = [sys.executable, "-I", str(speech.WORKER), "--engine", "silent"]
        st.voice = speech.Voice(silent, start_timeout_s=WAIT_S, call_timeout_s=WAIT_S)
        st.ear = speech.Ear(silent, start_timeout_s=WAIT_S, call_timeout_s=WAIT_S)
        self.fake = _StandIn([])
        self.aclips = FakeClips()
        self.over: dict = dict(DEADLINE)           # config laid over Settings for the assistant: a turn's deadline (generous; 1 s in one step)
        self.popen_missing = False                 # the next start finds no `claude` program (as conftest's refusing Popen does)
        self.asst = A.Assistant(str(path), self.cfg_now, lambda: self.aclips, lambda: "af_heart", popen_=self._popen, killpg_=self.fake.killpg,
                                start_timeout_s=WAIT_S)
        st.assistant = self.asst
        self.steps: list[dict] = []
        self.labels: set[str] = set()
        self.sid: int | None = None
        self.seq = 0
        self.last_card = 0
        self.ids: dict = {}
        self.during: list = []

    # -- plumbing -------------------------------------------------------------------------------------------------
    def _popen(self, cmd, **kw):
        if self.popen_missing:
            raise FileNotFoundError("no claude program here")
        return self.fake(cmd, **kw)

    def conn(self):
        from factotum.db import connect
        return connect(self.path)

    def cfg_now(self) -> dict:
        """The effective config now (Settings over the file), with `over` laid on: what the assistant's process reads."""
        from factotum import config as C
        from factotum.db import get_settings
        c = self.conn()
        try:
            out = C.effective(self.cfg, get_settings(c))
        finally:
            c.close()
        for k, v in self.over.items():
            node = out
            *head, last = k.split(".")
            for h in head:
                node = node.setdefault(h, {})
            node[last] = v
        return out

    def view(self) -> dict | None:
        r = self.client.get("/api/review/pass")
        if r.status_code != 200:
            raise ScriptError(f"GET /api/review/pass answered {r.status_code}")
        return r.json().get("pass")

    def drawn(self) -> str:
        """What the page draws in front (`rp.drawing`): checkpoint:<key>, the item's key, or the pass's state, "none"."""
        v = self.view()
        if v is None:
            return "none"
        if v["state"] == "checkpoint" and v.get("cursor_key"):
            return f"checkpoint:{v['cursor_key']}"
        if v["state"] == "item" and v.get("cursor_key"):
            return v["cursor_key"]
        return v["state"] or "none"

    def _tray(self) -> list:
        c = self.conn()
        try:
            return [[k, json.loads(e), o, d] for k, e, o, d in c.execute("SELECT key, entry_json, origin, decides FROM tray ORDER BY pos, key")]
        finally:
            c.close()

    def _cards(self) -> list:
        """What Review aloud wrote on the CARDS' own conversations since the step before (a Review item's thread, origin
        `review` and its task id, or a suggestion card's, origin `suggestion` and its card id: `chat.place_thread`'s), never
        any other thread: one entry a Claude turn, [card key, his words, the card's reply, whether it carries an error],
        sorted (two turns let go and replaced may be written in either order; each turn's two rows are one write)."""
        c = self.conn()
        try:
            rows = c.execute("SELECT m.id, t.origin, t.task_id, t.card_id, m.role, m.text, m.error FROM chat_messages m "
                             "JOIN chat_threads t ON t.id = m.thread_id WHERE m.via = 'aloud' AND m.id > ? "
                             "AND t.origin IN ('review', 'suggestion') ORDER BY t.id, m.id", (self.last_card,)).fetchall()
            top = c.execute("SELECT MAX(id) FROM chat_messages").fetchone()[0]
        finally:
            c.close()
        self.last_card = top or self.last_card
        out, open_ = [], {}
        for _, origin, tid, cid, role, text, err in rows:
            card = f"t:{tid}" if origin == "review" else f"s:{cid}"
            if role == "user":
                open_[card] = text
            else:
                out.append([card, open_.pop(card, None), text, err is not None])
        out += [[card, words, None, False] for card, words in open_.items()]
        return sorted(out, key=lambda x: json.dumps(x, ensure_ascii=False))

    def record(self, call: str, status, *, turn=None, said=None, parts=None, question=None, flags=None, message=None, claude=None) -> dict:
        s = {"n": len(self.steps) + 1, "call": call, "status": status, "turn": turn, "said": list(said or []), "parts": list(parts or []),
             "question": question, "flags": flags, "message": message, "claude": claude, "front": self.drawn(), "tray": self._tray()}
        s = norm(s)
        self.steps.append(s)
        return s

    def want(self, ok: bool, *labels: str, why: str = "") -> None:
        if not ok:
            last = self.steps[-1] if self.steps else {}
            raise ScriptError(f"step {last.get('n')} {last.get('call')}: not {labels} {why}: {json.dumps(last)[:2500]}")
        self.labels.update(labels)

    def tick(self) -> None:
        CLOCK.step(len(self.steps) + 1)

    def post(self, url: str, body):
        self.tick()
        r = self.client.post(url, json=body)
        try:
            return r.status_code, r.json()
        except ValueError:
            return r.status_code, None

    # -- Review on the screen ---------------------------------------------------------------------------------------
    def begin(self, device="Desk"):
        s, a = self.post("/api/review/pass", {"device": device})
        return self.record(f"begin {device}", s)

    def press(self, key: str, option: str, device="Desk", args=None):
        body = {"key": key, "option": option, "device": device}
        if args is not None:
            body["args"] = args
        s, a = self.post("/api/review/decide", body)
        return self.record(f"press {option} on {key}", s)

    def move(self, to: str, device="Desk"):
        """A move on the screen (counted as a press): next or back from the item in front."""
        v = self.view()
        s, a = self.post(f"/api/review/pass/{v['id']}/move", {"to": to, "device": device, "from": v["cursor_key"]})
        return self.record(f"move {to} on the screen", s)

    def press_now(self, to: str = "next"):
        """A step of the stand-in's turn: the owner moves on on the screen while the turn runs (a counted press)."""
        def go():
            v = self.view()
            r = self.client.post(f"/api/review/pass/{v['id']}/move", json={"to": to, "device": "Desk", "from": v["cursor_key"]})
            if r.status_code != 200:
                raise ScriptError(f"the press inside a turn answered {r.status_code}")
        return {"call": go}

    def press_on(self, key: str, option: str):
        """A step of the stand-in's turn: the owner taps a Review control that does not move (Pin) while the turn runs."""
        def go():
            r = self.client.post("/api/review/decide", json={"key": key, "option": option, "device": "Desk"})
            if r.status_code != 200:
                raise ScriptError(f"the press inside a turn answered {r.status_code}")
        return {"call": go}

    def say_now(self, text: str):
        """A step of the stand-in's turn: the owner types a short answer while the turn runs (a newer turn opens). Its answer
        is recorded as a step of its own right after the turn's (`said_during`)."""
        def go():
            self.seq += 1
            body = {"session_id": self.sid, "seq": self.seq, "front": self.drawn(), "text": text}
            r = self.client.post("/api/aloud/say", json=body)
            self.during.append((f"say typed {text!r} while the stand-in answers", r.status_code, r.json()))
        return {"call": go}

    def said_during(self) -> list:
        out = []
        for call, status, a in self.during:
            t = a.get("turn") or {}
            reply = a.get("reply") or []
            out.append(self.record(call, status, turn={"how": t.get("how"), "what": t.get("what")} if t else None,
                                   said=[c.get("text") for c in reply], parts=[c.get("part") + ("" if c.get("id") else "~") for c in reply],
                                   question=_q(a.get("question")), flags={k: bool(a.get(k)) for k in ("reread", "pause", "stop", "applied")}))
        self.during = []
        return out

    def world(self, what: str, fn):
        """A change to the world from outside Review (a recording's tasks arriving), on a connection of its own, committed."""
        self.tick()
        c = self.conn()
        try:
            fn(c)
            c.commit()
        finally:
            c.close()
        return self.record(f"world: {what}", "ok")

    def stage_on_page(self, ops: list, what: str):
        s, a = self.post("/api/tray/ops", {"ops": ops, "device": "Desk"})
        return self.record(f"stage on the page: {what}", s)

    # -- Review aloud -------------------------------------------------------------------------------------------------
    def start(self, body: dict):
        s, a = self.post("/api/aloud/start", body)
        if s == 200:
            self.sid = a["session"]["id"]
        self.jobs()
        return self.record(f"start {json.dumps(body, sort_keys=True)}", s, flags={"took_over": bool((a or {}).get("took_over"))})

    def jobs(self) -> None:
        """The start's and the stop's jobs (the warm starts, the ends) joined: `app.state.aloud_jobs` is the API's own list of
        them and there is no public way to wait for them. Nothing recorded depends on their order (a late end names the
        session it ends, a turn waits for a warm start in flight); joining keeps each step's threads its own."""
        for t in list(getattr(self.client.app.state, "aloud_jobs", None) or []):
            t.join(WAIT_S)
            if t.is_alive():
                raise ScriptError("a Review aloud job did not end")

    def speak(self, key=None, say=None):
        body = {"session_id": self.sid}
        body.update({"key": key} if say is None else {"say": say})
        s, a = self.post("/api/aloud/speak", body)
        clips = (a or {}).get("clips") or []
        return self.record(f"speak {say if say is not None else key}", s, said=[c["text"] for c in clips], parts=[c["part"] for c in clips])

    def said_out(self, key: str):
        s, a = self.post("/api/aloud/said", {"session_id": self.sid, "key": key})
        return self.record(f"said {key}", s, flags={"said": (a or {}).get("said")})

    def stop(self, why="stopped"):
        s, a = self.post("/api/aloud/stop", {"session_id": self.sid, "why": why})
        self.jobs()
        return self.record(f"stop {why}", s, flags={"ended": (a or {}).get("ended")})

    def sample(self):
        s, a = self.post("/api/aloud/sample", {})
        clips = (a or {}).get("clips") or []
        return self.record("sample", s, said=[c["text"] for c in clips], parts=[c["part"] for c in clips])

    def state(self):
        self.tick()
        r = self.client.get("/api/aloud")
        a = r.json()
        shown = [a.get(k) for k in ("why", "listen_why", "sentences_why") if a.get(k)]
        return self.record("GET /api/aloud", r.status_code, said=shown, parts=[k for k in ("why", "listen_why", "sentences_why") if a.get(k)],
                           flags={k: a.get(k) for k in ("enabled", "ready", "listen", "sentences")})

    def say(self, *, text=None, voice=None, logprob=-0.3, answer=None, question=None, showing=None, after_ms=None, tail=None,
            released=None, front=None, claude=None, until=None, seq=None, call=None, session=None, written=True):
        """One say: typed (`text`), spoken (`voice`, heard by the ear with `logprob`) or tapped (`answer` to `question`).
        `claude`: the stand-in's turn (a list of steps) when the words are to reach it; its reply is polled until done, or
        `until` sentences when the turn hangs; `written` False when no process can take its line (nothing is written).
        Answers the recorded step (the route's whole answer is `self.out`)."""
        self.seq = seq if seq is not None else self.seq + 1
        front = front if front is not None else self.drawn()
        body = {"session_id": self.sid if session is None else session, "seq": self.seq, "front": front}
        if text is not None:
            body["text"], how = text, f"typed {text!r}"
        elif voice is not None:
            body["pcm"], how = scripted_pcm(voice, logprob), f"spoken {voice!r} at {logprob}"
        else:
            body.update(answer=answer, question=question)
            how = f"tapped {answer} to {question}"
        for k, v in (("showing", showing), ("after_ms", after_ms), ("tail", tail), ("released", released)):
            if v is not None:
                body[k] = v
        lines0, tools0 = len(self.fake.lines), len(self.fake.tool_results)
        if claude is not None:
            self.fake.turns = [claude]
        s, a = self.post("/api/aloud/say", body)
        out = a or {}
        reply = out.get("reply") or []
        cl = None
        if out.get("claude"):
            cl = self.poll(out["claude"]["seq"], until=until)
            if until is None and bool(self.fake.turns) == written:
                raise ScriptError(f"step {len(self.steps) + 1} say {how}: " + ("the stand-in's turn was never written to it" if written
                                                                                else "a line was written where none could be"))
            self.fake.turns = []
        if claude is None and out.get("claude"):
            raise ScriptError(f"step {len(self.steps) + 1} say {how}: words reached the stand-in that the script did not mean for it")
        if claude is not None and out.get("claude") is None:
            self.fake.turns = []                   # not handed to the stand-in: its turn is not kept for a later say
        msg = None
        new = self.fake.lines[lines0:]
        if new:
            if len(new) != 1:
                raise ScriptError(f"{len(new)} lines written to the stand-in in one say")
            msg = self.message_of(new[0])
        if cl is not None:
            cl["tools"] = [[_TOOL_KEY.get(t, "other"), bool(err), self._status(text_)] for t, text_, err in self.fake.tool_results[tools0:]]
            cl["card"] = self._cards()
        t = out.get("turn") or {}
        flags = {k: bool(out.get(k)) for k in ("reread", "pause", "stop")} | {"applied": bool(out.get("applied"))} if s == 200 else None
        step = self.record(call or f"say {how}" + (f" showing {showing}" if showing else "") + (f" after {after_ms} ms" if after_ms is not None else "")
                           + (f" released {released}" if released else ""), s,
                           turn={"how": t.get("how"), "what": t.get("what")} if t else None, said=[c.get("text") for c in reply],
                           parts=[c.get("part") + ("" if c.get("id") else "~") for c in reply], question=_q(out.get("question")),
                           flags=flags, message=msg, claude=cl)
        self.out = out
        return step

    def _status(self, text: str):
        try:
            d = json.loads(text)
        except (TypeError, ValueError):
            return None
        return d.get("status") if isinstance(d, dict) else None

    def message_of(self, line) -> dict:
        """The JSON value written to the stand-in for a turn (the last line of the user message's text: the prompt rides on a
        process's first), its `today` removed (the day and the time of the run's clock are the day's, not what was said)."""
        text = line["message"]["content"][0]["text"] if isinstance(line, dict) else str(line)
        m = json.loads(text.rstrip("\n").split("\n")[-1])
        m.pop("today", None)
        return m

    def poll(self, seq: int, until: int | None = None) -> dict:
        """The reply of the Claude turn `seq`, read as the page reads it (GET /api/aloud/reply, `after` = the sentences had),
        until done, or until `until` sentences have come (a turn that hangs)."""
        got, parts, last = [], [], None
        end = time.monotonic() + WAIT_S
        while time.monotonic() < end:
            r = self.client.get("/api/aloud/reply", params={"session_id": self.sid, "seq": seq, "after": len(got)})
            if r.status_code != 200:
                raise ScriptError(f"GET /api/aloud/reply answered {r.status_code}")
            last = r.json()
            got += [x["text"] for x in last["sentences"]]
            parts += [(x.get("part") or "") + ("" if x.get("id") else "~") for x in last["sentences"]]
            if last["done"] or (until is not None and len(got) >= until):
                if last["done"]:
                    self.recorded(seq)
                return {"sentences": got, "parts": parts, "question": _q(last.get("question")), "done": bool(last["done"]), "passed": bool(last["passed"])}
        raise ScriptError(f"the reply of turn {seq} did not end")

    def reply_of(self, seq: int):
        """The reply of an earlier Claude turn read again, as the page's poll reads one it let go."""
        self.tick()
        got = self.poll(seq)
        return self.record(f"reply of turn {seq}", 200, claude=dict(got, card=self._cards()))

    def recorded(self, seq: int) -> None:
        """Wait (a condition, bounded) until the assistant has recorded the Claude turn `seq` (its turn row's `what` set by
        `_record`, after the card's rows): a turn let go is marked done before its thread records it."""
        end = time.monotonic() + WAIT_S
        while time.monotonic() < end:
            c = self.conn()
            try:
                r = c.execute("SELECT how, what FROM aloud_turns WHERE session_id = ? AND seq = ?", (self.sid, seq)).fetchone()
            finally:
                c.close()
            if r is None or r[0] != "claude" or r[1] is not None:
                return
            time.sleep(0.02)
        raise ScriptError(f"turn {seq} was never recorded")

    # -- the stand-in's tools -------------------------------------------------------------------------------------------
    def tool(self, key: str, args: dict, say_into: dict | None = None, after_text: bool = False, stale: bool = False) -> dict:
        """A tool step of the stand-in's turn: the tool TOOL[key] called through the aloud MCP server's dispatch, in the
        context the running process's child would build: the session and the nonce its process was handed
        (FACTOTUM_ALOUD_SESSION, FACTOTUM_ALOUD_NONCE in its --mcp-config), Settings read again before the call.
        `after_text`: the model said something before this call (the turn's first tool): the call waits until Review aloud
        has judged those words (`judged`), as a real tool's run is slower than the judging. `stale`: the call comes from the
        child of the session's process before this one (one a kill missed: its nonce is no longer the session's)."""
        seq = []

        def run():
            if after_text:
                self.judged(seq[0])
            text, err = self.call_tool(key, args, stale=stale)
            if say_into is not None:                   # the model goes on to say the tool's own `say`, word for word
                try:
                    d = json.loads(text)
                except ValueError:
                    d = None
                say_into["delta"] = (d.get("say") if isinstance(d, dict) else None) or ("" if not err else "That did not work.")
            return text, err
        seq.append(self.seq + 1)                   # the say this turn is built for takes the next seq
        return {"tool": TOOL[key], "input": args, "run": run}

    def judged(self, seq: int) -> None:
        """Until the reply of turn `seq` shows a tool's status: Review aloud takes a turn's events in order and sets that status
        only after it has judged every sentence before the call, so the words the model said before its first tool are judged
        against the tray as it was before the tool ran. Read through `app.state.assistant.reply(...)`, the Reply GET
        /api/aloud/reply reads (its status and its wait, which returns at the Reply's next change; the route itself would
        hold every read whose answer is already there for its whole ten seconds); bounded by WAIT_S."""
        end = time.monotonic() + WAIT_S
        while time.monotonic() < end:
            rep = self.client.app.state.assistant.reply(self.sid, seq)
            if rep is None:
                raise ScriptError(f"turn {seq} has no reply")
            got = rep.wait(10 ** 6, 0.5)              # at the next change, or half a second: a bound, never a pause it relies on
            if got.get("status") is not None or got.get("done") or got.get("passed"):
                return
        raise ScriptError(f"turn {seq}: the words before its tool were never judged")

    def call_tool(self, key: str, args: dict, stale: bool = False):
        from factotum import mcp_server as M
        from factotum.db import connect
        proc = self.fake.turn_proc
        if stale and proc is not None:
            mine = lambda p: json.loads(p.cmd[p.cmd.index("--mcp-config") + 1])["mcpServers"]["factotum"]["env"]["FACTOTUM_ALOUD_SESSION"]   # noqa: E731
            proc = [p for p in self.fake.procs if p is not proc and mine(p) == mine(proc)][-1]
        if proc is None:
            raise ScriptError("a tool call with no stand-in turn running")
        cmd = proc.cmd
        env = json.loads(cmd[cmd.index("--mcp-config") + 1])["mcpServers"]["factotum"]["env"]
        ctx = M.aloud_context(connect(self.path), self.cfg_now(), int(env["FACTOTUM_ALOUD_SESSION"]), db=str(self.path),
                              run_dir=Path(self.path).parent / "mcp-run", nonce=env["FACTOTUM_ALOUD_NONCE"])
        try:
            r = M.dispatch(ctx, {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": TOOL[key], "arguments": args}})["result"]
            return "".join(c["text"] for c in r["content"] if c["type"] == "text"), r["isError"]
        finally:
            ctx.conn.close()

    def end(self) -> None:
        st = self.client.app.state
        with contextlib.suppress(Exception):
            self.asst.end("test", final=True)
        with contextlib.suppress(Exception):
            self.jobs()
        k = getattr(st, "clips", None)
        if k is not None:
            with contextlib.suppress(Exception):
                k.drain(30)
        for w in (getattr(st, "voice", None), getattr(st, "ear", None)):
            if w is not None:
                with contextlib.suppress(Exception):
                    w.stop()
        with contextlib.suppress(Exception):
            self.client.__exit__(None, None, None)


def said_script(tmp_path, cfg, monkeypatch, *, start: dict | None = None) -> tuple[list[dict], set[str]]:
    """The script on a fresh database under tmp_path: (steps, labels exercised). `start` is the body of
    POST /api/aloud/start (default {"device": "Desk"})."""
    from factotum import speech
    from factotum.aloud import turns as T
    from factotum.db import connect, init_db
    import_all()
    day = {"d": D}
    pcfg = parity_cfg(cfg)
    freeze(monkeypatch, day)
    mono = Mono()
    monkeypatch.setattr(T, "clock", mono)
    monkeypatch.setattr(speech, "ready", lambda cfg: None)
    monkeypatch.setattr(speech, "ear_ready", lambda cfg: None)
    path = Path(tmp_path) / "said.db"
    c = connect(path)
    init_db(c)
    CLOCK.step(0)
    ids = parity_world(c, pcfg)
    said_world(c)
    c.close()
    r = _Run(path, pcfg, day, mono, monkeypatch)
    r.ids = ids
    try:
        _run_script(r, dict(start) if start is not None else {"device": "Desk"})
    except Exception as e:
        e.said_steps = r.steps                     # what was recorded before it, for whoever reads the failure
        raise
    finally:
        r.end()
    late = real_clocks()
    if late:
        raise ScriptError(f"modules on the real clock after the run: {late}")
    return r.steps, r.labels


def _text(*sentences: str, result: dict | None = None) -> list[dict]:
    """The stand-in's words as one message's text deltas, then its result."""
    return [{"delta": x} for x in sentences] + [{"result": dict(result or {})}]


def _how(st) -> tuple:
    t = st.get("turn") or {}
    return t.get("how"), t.get("what")


def _rows(st) -> list:
    """A step's tray rows as [key, op, origin, decides] (the digest holds each row's whole entry)."""
    return [[k, (e or {}).get("op"), o, d] for k, e, o, d in st.get("tray") or []]


def _sentences(st) -> list[str]:
    return list((st.get("claude") or {}).get("sentences") or [])


def _run_script(r: _Run, start: dict) -> None:
    """The script itself. Each `want` names what its step exercised; see REQUIRED. Read top to bottom it is one morning's
    Review aloud: session A on the world's nine items (typed, tapped and spoken answers, the stand-in's turns, the Apply),
    a second sitting after a stop, then session B on tasks that arrived (the stand-in failing every way it can, the pass
    ended by an Apply) and a takeover by another device."""
    from factotum.aloud import assistant as A
    w = r.want
    r.tick()
    put = r.client.put("/api/settings", json={"values": {"review.aloud.enabled": True, "review.aloud.listen": True}})
    r.record("Settings: Review aloud on, listening on", put.status_code)
    st = r.state()
    w(st["status"] == 200 and st["flags"] == {"enabled": True, "ready": True, "listen": True, "sentences": True} and st["said"] == [], "aloud_state")
    st = r.sample()
    w(st["status"] == 200 and st["parts"] == ["sample"], "sample")
    w(r.begin()["front"] == "t:2", "begin")
    st = r.start(start)
    w(st["status"] == 200 and st["flags"] == {"took_over": False}, "start")

    # t:2: the ending with nothing staged; the item read; typed keep; moves; a risky close asked, answered by tap
    st = r.speak(say="end")
    w(st["said"] == ["That's everything. Nothing is staged."], "speak_end", "end_nothing")
    st = r.speak(key="t:2")
    w(st["parts"] == ["say", "basis", "question"] and st["said"][-1] == "Keep it?", "speak_item")
    w(r.said_out("t:2")["flags"] == {"said": True}, "said")
    st = r.say(text="keep")
    w(_how(st) == ("matched", "keep") and st["said"] == ["Kept."] and st["parts"] == ["reply"] and st["front"] == "t:7", "typed_keep")
    r.speak(key="t:7")
    r.said_out("t:7")
    st = r.say(text="next")
    w(_how(st) == ("matched", "next") and st["front"] == "t:8", "typed_next")
    st = r.say(text="back")
    w(_how(st) == ("matched", "back") and st["front"] == "t:7", "typed_back")
    st = r.say(text="back")
    w(st["front"] == "t:2", "typed_back")
    st = r.say(text="back")
    w(st["said"] == ["That's the first one."] and st["front"] == "t:2", "back_at_first")
    st = r.say(text="drop")
    w(st["question"] and st["question"]["kind"] == "decide" and "firm date" in st["question"]["ask"] and ["2", "keep", "said", "t:2"] in _rows(st),
      "typed_risky_asked")
    st = r.say(answer="no", question=r.seq)
    w(_how(st) == ("answered", "no") and st["parts"] == ["reply~"] and ["2", "keep", "said", "t:2"] in _rows(st), "tapped_no", "decide_no")
    st = r.say(text="done")
    w(st["question"] and st["question"]["kind"] == "decide", "typed_risky_asked")
    asked = r.seq
    st = r.say(answer="yes", question=asked)
    w(_how(st) == ("answered", "yes") and "Changed from kept to done." in st["said"] and set(st["parts"]) == {"reply~"}
      and st["front"].startswith("checkpoint:"), "tapped_yes", "replaced", "checkpoint")
    st = r.say(answer="yes", question=asked)
    w(_how(st) == ("dropped", "lapsed") and st["said"] == ["That question has lapsed."], "lapsed_tap")

    # the checkpoint: how many left; a word that is no answer there; yes goes on
    st = r.say(text="how many left")
    w(_how(st) == ("matched", "status") and st["said"][0].endswith("left, about two minutes."), "status")
    st = r.say(voice="banana")
    w(_how(st) == ("not_understood", None) and st["said"] == ["I heard “banana”, which isn't an answer here."], "not_understood_plain")
    st = r.say(text="yes")
    w(_how(st) == ("matched", "continue") and st["front"] == "t:7", "continue")

    # t:7: Later asked "Which day?", answered no, then asked again and answered with a day
    r.speak(key="t:7")
    r.said_out("t:7")
    st = r.say(text="later")
    w(st["question"] == {"ask": "Which day: tomorrow, Friday, or next week?", "kind": "day"}, "typed_later_which_day")
    st = r.say(text="no", showing=r.seq)
    w(st["said"] == ["Left as it is."] and st["front"] == "t:7", "day_no")
    r.say(text="later")
    st = r.say(text="friday", showing=r.seq)
    w(_how(st) == ("answered", "later") and st["said"] == ["Later, until Friday, November twentieth."] and st["front"] == "t:8", "day_answer")

    # t:8 by voice, never read out: asked first; a faint yes and a soft one ask again; a clear yes keeps it
    r.speak(key="t:8")
    st = r.say(voice="keep")
    w(st["question"] and "not looked at yet" in st["question"]["ask"], "voice_unread_asked")
    q = r.seq
    st = r.say(voice="yes", logprob=-2.0, showing=q)
    w(_how(st) == ("asked", "again") and st["said"][-1] == "Keep it?" and st["question"], "voice_faint_yes_again")
    st = r.say(voice="okay", logprob=-0.2, showing=q)
    w(_how(st) == ("asked", "again"), "voice_soft_yes_again")
    st = r.say(voice="yes", logprob=-0.2, showing=q)
    w(_how(st) == ("answered", "yes") and st["said"] == ["Kept."] and st["front"] == "t:9", "voice_yes_answered")

    # t:9: undo takes back the keep (t:8 in front again); Later with a day
    r.speak(key="t:9")
    r.said_out("t:9")
    st = r.say(text="undo")
    w(_how(st) == ("matched", "undo") and st["said"] == ["Taken back the keep you made, for Answer the lab about pilot dates."]
      and st["front"] == "t:8", "undo")
    st = r.say(text="later friday")
    w(_how(st) == ("matched", "later") and st["said"][0] == "Later, until Friday, November twentieth." and st["front"].startswith("checkpoint:"),
      "typed_later_day")

    # the checkpoint by voice; t:9's suggested answer (link it and keep it), which answers t:10's link too
    st = r.say(voice="keep going")
    w(_how(st) == ("matched", "continue") and st["front"] == "t:9", "voice_continue")
    r.speak(key="t:9")
    r.said_out("t:9")
    st = r.say(text="yes")
    w(_how(st) == ("matched", "rec") and st["said"] == ["Linked, and kept."], "typed_yes_rec")

    # the group: what is not an answer by voice; the app's own echo and its bound; Keep all; a turn come back late
    g = r.drawn()
    tail = "New ones are usually kept. Keep them all?"
    st = r.speak(key="t:10")
    w("Answered on another card." in st["said"], "speak_answered")
    st = r.speak(key=g)
    w(g.startswith("g:") and st["said"][-1] == "Keep them all?", "speak_group")
    r.said_out(g)
    st = r.say(voice="mm hmm")
    w(_how(st) == ("noise", None) and st["said"] == [] and st["message"] is None, "voice_backchannel")
    st = r.say(voice="keep them all", after_ms=300, tail=tail)
    w(_how(st) == ("noise", "echo") and st["said"] == [] and st["front"] == g, "voice_echo")
    st = r.say(voice="banana", after_ms=300, tail=tail)
    w(_how(st) == ("not_understood", None) and st["said"] == ["I heard “banana”, which isn't an answer here.", "You can say keep them all, or tap."],
      "not_understood", "voice_not_echo")
    st = r.say(voice="the weather is nice today", logprob=-1.5)
    w(_how(st) == ("not_understood", "unsure") and st["message"] is None, "voice_unsure")
    st = r.say(voice="keep them all", after_ms=1500, tail=tail)
    w(_how(st) == ("matched", "keep_all") and st["said"] == ["All three kept."] and st["front"] == "t:1", "voice_echo_bound", "voice_keep_all")
    st = r.say(text="undo")
    w(st["said"] == ["Taken back: the three new tasks are undecided again."] and st["front"] == g, "undo_group")
    st = r.say(text="keep them all")
    w(_how(st) == ("matched", "keep_all") and st["said"][-1] == "Keep going?" and st["front"] == "checkpoint:t:1", "typed_keep_all", "checkpoint")
    st = r.say(text="keep going")
    w(st["front"] == "t:1", "continue")
    r.mono.late_by(21)
    st = r.say(text="keep")
    r.mono.settle()
    w(_how(st) == ("dropped", "late") and st["said"] == [] and st["front"] == "t:1", "late")

    # t:1, on Top, with a long text: more, said in part; a close said with an extra word, and a quiet one, asked first by
    # voice; the risky close's own question
    r.speak(key="t:1")
    r.said_out("t:1")
    st = r.say(text="tell me more")
    w(st["said"][-1].endswith("And more on the screen."), "more_on_screen")
    st = r.say(voice="and done")
    w(st["question"] == {"ask": "Did you say “done”? Yes or no?", "kind": "heard"}, "voice_loose_close_asked")
    st = r.say(voice="no", showing=r.seq)
    w(st["said"] == ["Then nothing is staged.", "Say it again, or tap."], "heard_no")
    st = r.say(voice="done", logprob=-1.5)
    w(st["question"] and st["question"]["kind"] == "heard", "voice_quiet_close_asked")
    st = r.say(voice="yes", logprob=-0.2, showing=r.seq)
    w(st["question"] == {"ask": "Mark Sort the field notes done? It is on Top.", "kind": "decide"}, "heard_yes_then_risky")
    st = r.say(answer="no", question=r.seq)
    w(st["said"] == ["Nothing is staged for it."] and st["front"] == "t:1", "tapped_no")
    st = r.say(text="next")
    w(st["front"] == "t:3", "typed_next")
    st = r.say(voice="keep", front="t:1")
    w(_how(st) == ("dropped", "moved") and st["said"] == ["That item moved before I took your answer; nothing was staged."], "voice_moved")
    st = r.say(text="back")
    w(st["front"] == "t:1", "typed_back")

    # t:1 with the stand-in: an edit that replaces the owner's; "undo" takes back what Claude staged; an edit taken back by
    # Claude itself; a false claim; repeat; its status; a decision on another item refused; a close it must ask about
    st = r.stage_on_page([{"put": "1:edit-name", "entry": {"task_id": 1, "op": "set", "fields": {"name": "Sort the field notes now"},
                                                           "label": "Rename"}}], "a new name for Task-1")
    w(st["status"] == 200 and ["1:edit-name", "set", "page", None] in _rows(st), "page_stage")
    rename = [r.tool("edit", {"ref": "t:1", "changes": {"name": "Sort the field notes by Friday"}})]
    st = r.say(text="call it sort the field notes by friday", claude=rename + _text("Renamed as you asked."))
    w(_sentences(st) == ["Renamed as you asked.", "Staged: renamed.", "That replaces what you had staged: its name.", "Keep it?"]
      and st["message"]["said"] == "call it sort the field notes by friday" and st["claude"]["done"], "claude_edit", "claude_replaces_yours")
    st = r.say(text="undo")
    w(st["said"] == ["Taken back what Claude staged here: renamed."], "undo_claude")
    r.say(text="call it sort the field notes by friday", claude=rename + _text("Renamed as you asked."))
    st = r.say(text="no keep the old name", claude=[r.tool("edit", {"ref": "t:1", "changes": {"name": "Sort the field notes"}})]
               + _text("I put the old name back."))
    w(_sentences(st) == ["Taken back: its name left as it was.", "Keep it?"], "claude_took_back")
    st = r.say(text="what happens with this one", claude=_text("I've marked it done. ", "It's been moved to Friday. ", "It is applied now."))
    w(_sentences(st) == ["It's been moved to Friday.", "Nothing new was staged.", "Nothing is applied until you say apply or tap Apply.", "Keep it?"],
      "claude_false_claim", "claude_applied_claim")
    st = r.say(text="repeat")
    w(_how(st) == ("matched", "replay") and st["said"] == _sentences(r.steps[-2]), "claude_replay")
    st = r.say(text="and the date", claude=_text("It's been moved to Friday."))
    w(_sentences(st) == ["It's been moved to Friday.", "Nothing new was staged.", "Keep it?"], "claude_tier2_claim")
    said = {"delta": ""}
    st = r.say(text="what have I staged so far", claude=[r.tool("status", {}, say_into=said), said, {"result": {}}])
    w(any("staged" in x for x in _sentences(st)) and st["claude"]["tools"] == [["status", False, None]] and _sentences(st)[-1] == "Keep it?",
      "claude_status")
    st = r.say(text="drop the dentist one", claude=[r.tool("decide", {"ref": "s:4", "decision": "drop"})] + _text("I can only decide the one in front."))
    w(st["claude"]["tools"] == [["decide", True, None]] and st["front"] == "t:1" and _sentences(st)[-1] == "Keep it?", "claude_not_front")
    st = r.say(text="I finished sorting them so mark it done", claude=[r.tool("decide", {"ref": "t:1", "decision": "done"})] + _text("I'll ask you first."))
    w(st["claude"]["question"] == {"ask": "Mark Sort the field notes done? It is on Top.", "kind": "decide"}
      and _sentences(st) == ["Mark Sort the field notes done? It is on Top."] and st["claude"]["tools"] == [["decide", False, "asking"]], "claude_asks")
    st = r.say(text="yes", showing=r.seq)
    w(_how(st) == ("answered", "yes") and st["said"][0] == "Done.", "claude_asked_yes")

    # t:3, fading, with a long text: more; no suggested answer; nothing asked; a day too soon; reminders; Pin; long-term;
    # pause; repeat; then the stand-in edits and keeps it
    w(st["front"] == "t:3", "claude_asked_yes")
    r.speak(key="t:3")
    r.said_out("t:3")
    st = r.say(text="tell me more")
    w(_how(st) == ("matched", "more") and len(st["said"]) == 2 and len(st["said"][1]) <= 600 and st["said"][1].startswith("Keep the departmental"),
      "more_long")
    st = r.say(text="yes")
    w(st["said"][0] == "There's no suggested answer on this one.", "yes_no_rec")
    st = r.say(text="no")
    w(st["said"] == ["Nothing is being asked right now."], "no_nothing_asked")
    st = r.say(text="later today")
    w(st["said"] == ["Later needs a day after today."], "later_too_soon")
    st = r.say(text="remind me tomorrow")
    w(_how(st) == ("matched", "remind_unclear"), "remind_unclear")
    st = r.say(text="remind me tomorrow at 9am")
    w(_how(st) == ("matched", "remind") and st["said"][-1] == "Keep it, or something else?", "remind")
    st = r.say(text="pin it")
    w(st["said"] == ["Pinned to Top.", "Keep it, or something else?"], "pin")
    st = r.say(text="long term")
    w(st["said"] == ["Marked long-term.", "Keep it, or something else?"], "longterm")
    st = r.say(text="pause")
    w(st["flags"]["pause"] and st["said"] == ["Review aloud paused.", "Tap Resume to go on."], "pause")
    st = r.speak(say="paused")
    w(st["said"] == ["Review aloud paused. Tap Resume to go on."], "speak_fixed")
    st = r.say(text="what was that")
    w(st["flags"]["reread"] and st["said"] == [], "repeat")
    st = r.say(text="is the reminder there", claude=_text("Your reminder is staged already."))
    w(_sentences(st) == ["Your reminder is staged already.", "Nothing new was staged.", "Keep, drop, or long-term?"], "claude_staged_held")
    st = r.say(text="add a note that the mechanic called, make it due friday and keep it",
               claude=[r.tool("edit", {"ref": "t:3", "changes": {"note": "The mechanic called.", "due": "friday", "remind_at": "2026-11-20T10:00"}}),
                       r.tool("decide", {"ref": "t:3", "decision": "keep"})] + _text("I added the note, set it for Friday and kept it."))
    w(_sentences(st)[0] == "I added the note, set it for Friday and kept it." and _sentences(st)[1].startswith("Staged: a reminder Friday")
      and "That replaces what you had staged: its reminder." in _sentences(st) and st["front"] == "checkpoint:s:4", "claude_edit_then_keep",
      "claude_replaces_reminder")
    st = r.say(text="undo")
    w(st["said"] == ["Taken back: Car sounds notes is undecided again."] and st["front"] == "t:3", "undo_claude_decision")
    st = r.say(text="keep")
    w(st["said"][0] == "Kept." and st["front"] == "checkpoint:s:4", "typed_keep")
    st = r.say(text="keep going")
    w(st["front"] == "s:4", "continue")

    # s:4, a card: a long reply; a sentence with an abbreviation and one too long to say; its own question and a yes to it;
    # a reply let go (busy first, then released); a reply passed by a press; the budget spent
    r.speak(key="s:4")
    r.said_out("s:4")
    st = r.say(text="who sent this one", claude=_text(
        "The planner made it from your mail. ", "The clinic's number is 555 123 4567. ", "The appointment was 11/12/2026. ",
        "It says to bring the referral. ", "It also asks you to arrive early."))
    w(_sentences(st)[:4] == ["The planner made it from your mail.", "The clinic's number is a number.", "The appointment was November twelfth.",
                             "There's more on the card."] and st["message"].get("data"), "claude_long")
    st = r.say(text="what did the clinic say", claude=_text(
        "Dr. Lee wrote, e.g. about the form, that it is fine. ", "Bring the card. ", "Also: " + " ".join(["the clinic"] * 70) + "."))
    w(_sentences(st)[0] == "Dr. Lee wrote, e.g. about the form, that it is fine." and "There's more on the card." in _sentences(st), "claude_split")
    st = r.say(voice="who wrote", claude=_text("The clinic did."))
    w(_how(st) == ("claude", None) and st["message"]["by"] == "voice" and st["message"]["said"] == "who wrote"
      and _sentences(st) == ["The clinic did.", "Create it, or dismiss?"], "voice_sentence")
    st = r.say(text="should I make it a task", claude=_text("It looks like one. ", "Shall I create it?"))
    w(_sentences(st) == ["It looks like one.", "Shall I create it?"], "claude_own_question")
    st = r.say(voice="yes", logprob=-2.0)
    w(_how(st) == ("noise", "faint"), "claude_question_faint_yes")
    st = r.say(text="yes", claude=_text("Then say create it, or tap Create."))
    w(st["message"]["said"] == "yes" and _sentences(st)[0] == "Then say create it, or tap Create.", "claude_question_yes")
    s1 = r.seq + 1
    st = r.say(text="what else does the mail say", claude=[{"delta": "Still looking at it. "}, {"hang": True}], until=1)
    w(st["claude"] == {"sentences": ["Still looking at it."], "parts": ["reply"], "question": None, "done": False, "passed": False, "tools": [], "card": []}, "claude_hangs")
    st = r.say(text="and who wrote it")
    w(_how(st) == ("dropped", "busy") and st["said"] == ["One moment: I'm still answering the last one."], "claude_busy")
    st = r.say(text="never mind that, when is it", released=s1, claude=_text("It is on the twelfth."))
    w(_sentences(st) == ["It is on the twelfth.", "Create it, or dismiss?"]
      and any(c[2] == "Still looking at it. Let go before it was answered." and not c[3] for c in st["claude"]["card"]), "claude_released", "let_go")
    s2 = r.seq + 1
    r.say(text="is there anything else in it", claude=[{"delta": "One more thing. "}, {"hang": True}], until=1)
    st = r.press("s:4", "create")
    w(st["status"] == 200 and st["front"] == "s:5", "press")
    st = r.say(text="what comes after this one", claude=_text("Not much is left.", result={"total": 5.0}))
    w(_sentences(st)[0] == "Not much is left." and st["message"]["taps"] == 1, "claude_after_press")
    st = r.reply_of(s2)
    w(st["claude"]["passed"] and st["claude"]["done"], "claude_passed")
    st = r.say(text="and how long will it take")
    w(st["said"][-2:] == ["Review aloud has used what it may spend on sentences this session.", "Say keep, done, later, or tap."], "claude_spent")
    st = r.say(text="and after that what")
    w(len(st["said"]) == 2 and st["said"][0] == "I heard “and after that what”, which isn't an answer here.", "claude_spent")

    # s:5, a second card: dismissed, taken back, created
    r.speak(key="s:5")
    r.said_out("s:5")
    st = r.say(text="dismiss it")
    w(st["said"][0] == "Dismissed." and st["said"][1] == "That's everything." and st["front"] == "end", "card_dismiss", "everything")
    st = r.say(text="undo")
    w(st["said"][0].startswith("Taken back the dismiss you made, for") and st["front"] == "s:5", "undo_card")
    st = r.say(text="create it")
    w(st["said"][0] == "It will be created when you apply." and st["front"] == "end", "card_create")

    # the end: the ending with things staged; stop with things staged; a second sitting; Apply asked, answered no, asked
    # again by a plain yes at the end, applied by a clear spoken yes
    st = r.speak(say="end")
    w(st["said"][0].startswith("That's everything. Eleven decisions:"), "end_staged")
    st = r.say(text="that's all")
    w(st["flags"]["stop"] and st["said"][0] == "Review aloud stopped." and "decisions" in st["said"][1], "stop", "stop_staged")
    w(r.stop()["flags"] == {"ended": True}, "stop_route")
    st = r.start(start)
    w(st["flags"] == {"took_over": False} and st["front"] == "end", "start_again")
    st = r.say(text="apply")
    w(st["question"] and st["question"]["kind"] == "apply" and any("made on the screen" in x for x in st["said"])
      and any("staged by Claude" in x for x in st["said"]), "apply_readback")
    st = r.say(text="no", showing=r.seq)
    w(st["said"] == ["Nothing was applied; everything staged stays in the tray."], "apply_no")
    st = r.say(voice="yes")
    w(st["question"] and st["question"]["kind"] == "apply", "apply_readback", "yes_at_end")
    st = r.say(voice="yes", logprob=-0.2, showing=r.seq)
    w(st["flags"]["applied"] and st["said"] == ["Applied.", "You can undo it in Factotum's History."] and st["tray"] == [], "apply_yes")
    st = r.say(text="how many left")
    w(_how(st) == ("matched", "status"), "status")
    st = r.say(text="thanks, that's all")
    w(st["said"] == ["Review aloud stopped.", "Nothing is staged."], "stop", "stop_courtesy")
    r.stop()

    # session B: two urgent tasks arrive; a spoken keep; the stand-in crashes, starts without its tools, takes too long,
    # is signed out (then said once); the rest kept and applied, which ends the pass
    r.world("two urgent tasks arrive", arrive_urgent)
    r.begin()
    r.start(start)
    f = r.drawn()
    r.speak(key=f)
    r.said_out(f)
    st = r.say(text="undo")
    w(st["said"] == ["Nothing to take back."], "undo_nothing")
    st = r.say(voice="okay", logprob=-0.2)
    w(_how(st) == ("noise", None) and st["said"] == [] and st["tray"] == [], "voice_soft_nothing_asked")
    st = r.say(text="ok")
    w(_how(st) == ("noise", None) and st["said"] == [] and st["tray"] == [], "typed_soft_nothing_asked")
    st = r.say(voice="keep")
    w(_how(st) == ("matched", "keep") and st["said"][0] == "Kept.", "voice_keep")
    r.say(text="keep going")
    f = r.drawn()
    r.speak(key=f)
    r.said_out(f)
    st = r.say(text="what is this one for", claude=[{"crash": True}])
    w(_sentences(st) == ["Claude could not answer that.", "Keep it?"] and st["claude"]["card"][-1][3] is True, "claude_failed")
    st = r.say(text="and what is it for", claude=[{"init": {"mcp_servers": [{"name": "factotum", "status": "failed"}], "tools": []}}])
    w(_sentences(st) == ["Claude started without Factotum's tools, so nothing was answered.", "Keep it?"], "claude_no_tools")
    r.over["claude.timeouts_s.aloud_turn"] = 1                      # a turn that says nothing and never ends: its deadline, whenever it comes
    st = r.say(text="and why is it here", claude=[{"hang": True}])
    r.over.update(DEADLINE)
    w(_sentences(st) == ["That took too long, so I stopped.", "Keep it?"], "claude_too_long")
    r.popen_missing = True
    st = r.say(text="and what does it mean", claude=[], written=False)
    r.popen_missing = False
    w(_sentences(st) == ["I can't reach Claude right now. Say keep, done, later, or tap.", "Keep it?"], "claude_missing")
    st = r.state()
    w(st["said"] == ["The claude program is not installed on this machine, so Review aloud takes only short answers."], "why_missing")
    r.mp.setattr(A, "MISSING_S", 0)                                    # the missing program is not remembered any longer
    st = r.say(text="and who asked for it", claude=[{"auth": True}])
    w(_sentences(st) == ["I can't reach Claude right now. Say keep, done, later, or tap.", "Keep it?"], "claude_no_claude")
    st = r.state()
    w(st["said"] == ["Claude is not signed in on this machine, so Review aloud takes only short answers."], "why_signed_out")
    st = r.say(text="and when is it due")
    w(st["said"][-2:] == ["I can't reach Claude right now.", "Say keep, done, later, or tap."] and st["message"] is None, "claude_no_claude")
    st = r.say(text="and where is it")
    w(len(st["said"]) == 2 and st["said"][0].startswith("I heard"), "claude_no_claude")
    st = r.say(text="next")
    f = r.drawn()
    r.speak(key=f)
    r.said_out(f)
    r.say(text="next")
    st = r.say(text="next")
    w(st["said"][:2] == ["That's the end of the list.", "Back to the three you passed over."] and st["front"].startswith("checkpoint:"), "came_round")
    r.say(text="keep going")
    for _ in range(3):
        st = r.say(text="keep this one")
        w(_how(st) == ("matched", "keep"), "typed_synonym")
    st = r.speak(say="end")
    w(st["said"][0].startswith("That's everything. Four decisions"), "end_staged")
    r.say(text="apply")
    st = r.say(text="yes", showing=r.seq)
    w(st["flags"]["applied"] and st["front"] == "none", "apply_yes", "apply_ends")
    st = r.speak(say="finished")
    w(st["said"] == ["Everything is applied. Review aloud has stopped."], "speak_fixed")
    st = r.say(text="next")
    w(st["said"] == ["Nothing is in review right now."], "no_review")
    st = r.say(text="undo")
    w(st["said"] == ["Nothing is staged to take back.", "An Apply is undone with Undo on the screen."], "no_undo")
    st = r.say(text="how many left")
    w(_how(st) == ("matched", "status") and st["said"][0] == "No review is running.", "status_no_review")

    # another device takes the session over: the first one's say is refused
    old = r.sid
    st = r.start(dict(start, device="Phone"))
    w(st["flags"] == {"took_over": True}, "takeover")
    st = r.say(text="next", session=old)
    w(st["status"] == 409 and st["turn"] is None, "taken_over_409")
    w(r.stop("left")["flags"] == {"ended": True}, "stop_route")

    _session_c(r, start)


def _session_c(r: _Run, start: dict) -> None:
    """Session C: every other kind of item read out and answered; the stand-in's other three tools; words before a tool;
    the guard with a group in front; a sentence after a question."""
    from factotum.aloud import assistant as A
    w = r.want
    r.mp.setattr(A, "SIGNED_OUT_S", 0)                                 # the dead login of session B is not remembered any longer
    r.world("every other kind of item arrives", arrive_kinds)
    r.begin()
    r.start(start)
    def read(key, head):
        st = r.speak(key=key)
        w(st["status"] == 200 and st["said"][0].startswith(head), "read_" + key.split(":")[0])
        r.said_out(key)
        return st

    # t:51, Last call
    read("t:51", "Last call: File the conference visa letter")
    w(r.steps[-2]["said"][-1] == "Done, keep, or drop?", "kind_last_call")
    st = r.say(text="keep")
    w(st["said"] == ["Kept."] and st["front"] == "t:54", "typed_keep")
    # t:54, Thread updated: the stand-in reads more about it (its own tool) and says it
    read("t:54", "New mail on Answer the venue about catering.")
    w(r.steps[-2]["said"][1] == "Dana Doe wrote about “catering numbers”.", "kind_thread_updated")
    more = {"delta": ""}
    st = r.say(text="what did the venue write", claude=[r.tool("more", {"ref": "t:54", "what": "all"}, say_into=more), more, {"result": {}}])
    w(st["claude"]["tools"] == [["more", False, None]] and _sentences(st)[0] == "It is here because new mail came on its thread."
      and _sentences(st)[-1] == "Done, keep, or later?" and st["claude"]["parts"] == ["reply"] * len(_sentences(st)), "claude_more")
    r.say(text="keep")
    # t:53, Mentioned in Slack: a claim said BEFORE the tool that makes it true: dropped (nothing was staged when it was
    # judged), the sentence after it said, the read-back after that, and no "Nothing new was staged."
    read("t:53", "Mentioned in Slack: Send the poster draft.")
    w(r.steps[-2]["said"][1] == "Max M wrote in lab: “can you send the poster draft?”.", "kind_mentioned")
    st = r.say(text="keep this one for me", claude=[{"delta": "I've kept it. "}, r.tool("decide", {"ref": "t:53", "decision": "keep"}, after_text=True),
                                                    {"delta": "It stays on your list."}, {"result": {}}])
    w(_sentences(st) == ["It stays on your list.", "Staged: kept."] and st["claude"]["tools"] == [["decide", False, "staged"]]
      and st["front"].startswith("checkpoint:"), "claude_claim_before_tool", "claude_sentence_after_staging")
    r.say(text="keep going")
    # the mail card: created
    f = r.drawn()
    read(f, "From your mail: Dana Doe, about “Lab safety form”.")
    st = r.say(text="create it")
    w(st["said"] == ["It will be created when you apply."] and st["front"] == "t:56", "kind_mail_card", "card_create")
    # t:56, Ripple suggests: its suggested answer
    read("t:56", "Ripple suggests a change to Book the rehearsal room.")
    st = r.say(text="yes")
    w(st["said"] == ["Due Monday, and kept."] and st["front"] == "t:57", "kind_ripple")
    # t:57, Free now: its suggested answer changes after it was read out; the stand-in's yes, said by voice (so the item is
    # not read out again), is answered "changed" and Factotum reads the item again; then a typed yes takes the new answer
    read("t:57", "Free now: Print the handouts.")
    r.world("the planner suggests a date for Task-57", suggest_change)
    st = r.say(voice="yes do what it suggests", claude=[r.tool("decide", {"ref": "t:57", "decision": "rec"})] + _text("It changed, so here it is again."))
    w(st["claude"]["tools"] == [["decide", False, "changed"]] and _sentences(st)[1] == "Planner suggests a change to Print the handouts."
      and _sentences(st)[-1] == "Make that change and keep it?" and st["front"] == "t:57", "claude_changed", "kind_freed")
    st = r.say(text="yes")
    w(st["said"][0] == "Due Tuesday, and kept." and st["front"].startswith("checkpoint:"), "typed_yes_rec")
    r.say(text="keep going")
    # t:59, A task it waited on closed: dropped, back to it; the stand-in renames it, then (words before its tools) takes the
    # name and the drop back: Factotum says the undo tool's sentence, then what else went, and corrects no claim
    read("t:59", "A task it waited on closed: Mail the signed lease.")
    st = r.say(text="drop")
    w(st["said"] == ["Dropped."] and st["front"] == "t:61", "kind_blocker_gone")
    st = r.say(text="back")
    w(st["front"] == "t:59", "typed_back")
    st = r.say(text="call it mail the signed lease today",
               claude=[r.tool("edit", {"ref": "t:59", "changes": {"name": "Mail the signed lease today"}})] + _text("The new name is in."))
    w(_sentences(st) == ["The new name is in.", "Staged: renamed."], "claude_edit")
    st = r.say(text="no undo all of that", claude=[{"delta": "Taking both back. "},
                                                    r.tool("edit", {"ref": "t:59", "changes": {"name": "Mail the signed lease"}}, after_text=True),
                                                    r.tool("undo", {"ref": "t:59"}), {"delta": "I took it back."}, {"result": {}}])
    w(_sentences(st) == ["Taking both back.", "Taken back the drop you made, for Mail the signed lease.", "Taken back: its name left as it was.",
                         "Still needed? Keep, or drop?"] and st["claude"]["tools"] == [["edit", False, "staged"], ["undo", False, "undone"]]
      and st["front"] == "t:59", "claude_undo", "claude_undo_then_claim")
    st = r.say(text="drop")
    w(st["said"] == ["Dropped."] and st["front"] == "t:61", "typed_drop")
    # t:61, All steps done: the stand-in moves on (its own move, the cursor the screen follows)
    read("t:61", "All steps done: Finish the grant report.")
    st = r.say(text="skip this one for now", claude=[r.tool("next", {"move": "next", "from": "t:61"})] + _text("Here is the next one."))
    w(st["claude"]["tools"] == [["next", False, None]] and _sentences(st) == ["Here is the next one."] and st["front"] == "checkpoint:t:52",
      "claude_next", "kind_steps_done")
    r.say(text="keep going")
    # t:52, Back from Later: a sentence while "Which day?" stands and is shown: the message the stand-in gets
    read("t:52", "Back from Later: Call the bike shop.")
    st = r.say(text="later")
    w(st["question"] == {"ask": "Which day: tomorrow, Friday, or next week?", "kind": "day"}, "kind_snooze_over")
    st = r.say(text="what day would be good for it", showing=r.seq, claude=_text("Friday is free."))
    w(st["message"]["said"] == "what day would be good for it" and "question" in st["message"] and _sentences(st)[-1] == "Keep, later again, or drop?",
      "claude_after_a_question")
    st = r.say(text="later friday")
    w(st["said"] == ["Later, until Friday, November twentieth."] and st["front"].startswith("g:"), "typed_later_day")
    # the group (a say longer than one clip): a member decided by the stand-in; a turn on the group overtaken by a press
    # that moves on (nothing staged, nothing said); a spoken answer naming the group once it is no longer in front; Keep all
    g = r.drawn()
    st = read(g, "Six new from yesterday's project meeting")
    w(len(" ".join(st["said"][:3])) > 600 and st["said"][-2:] == ["New ones are usually kept.", "Keep them all?"] and "And three more." in st["said"],
      "speak_long_say")
    st = r.say(text="keep the first one of these", claude=[r.tool("decide", {"ref": "t:70", "decision": "keep"})] + _text("The first one stays."))
    w(_sentences(st) == ["The first one stays.", "Staged: kept.", "Keep the other five?"] and ["70", "keep", "assistant", "t:70"] in _rows(st)
      and st["front"] == g, "claude_member_in_front")
    st = r.say(text="and keep the tripod one too", claude=[r.tool("decide", {"ref": "t:50", "decision": "keep"})] + _text("That one is not in front."))
    w(st["claude"]["tools"] == [["decide", True, None]] and not any(k == "50" for k, *_ in _rows(st)) and st["front"] == g, "claude_not_a_member")
    st = r.say(text="and keep the rest of them", claude=[r.press_now("next"), r.tool("decide", {"ref": g, "decision": "keep_all"})] + _text("All kept."))
    w(st["claude"]["passed"] and _sentences(st) == [] and st["claude"]["tools"] == [["decide", True, None]] and st["front"] == "t:50"
      and not any(k.startswith("71") for k, *_ in _rows(st)), "claude_group_overtaken")
    st = r.say(voice="keep them all", front=g)
    w(_how(st) == ("dropped", "moved") and st["said"] == ["That item moved before I took your answer; nothing was staged."]
      and not any(k.startswith("71") for k, *_ in _rows(st)), "voice_group_moved")
    st = r.say(text="back")
    w(st["front"] == g, "typed_back")
    st = r.say(text="keep them all")
    w(st["said"][0] == "All five kept." and st["front"].startswith("checkpoint:"), "typed_keep_all")
    r.say(text="keep going")
    # t:50, Soft date slipped; t:55, Back
    read("t:50", "Soft date slipped: Return the borrowed tripod")
    st = r.say(text="should I keep this", claude=[r.say_now("how many left"), r.tool("decide", {"ref": "t:50", "decision": "keep"})]
               + _text("That did not go through."))
    w(st["claude"]["tools"] == [["decide", True, None]] and not any(k == "50" for k, *_ in _rows(st)), "claude_overtaken_by_a_newer_turn")
    st = r.said_during()[0]
    w(_how(st) == ("matched", "status"), "say_while_claude_answers")
    st = r.say(text="later monday")
    w(st["said"] == ["Later, until Monday, November twenty-third."], "kind_slipped")
    read("t:55", "Back, mentioned again: Restring the cello.")
    st = r.say(text="should this stay", claude=[r.press_on("t:55", "pin"), r.tool("decide", {"ref": "t:55", "decision": "keep"})] + _text("Kept it for you."))
    w(st["claude"]["passed"] and _sentences(st) == [] and st["claude"]["tools"] == [["decide", True, None]]
      and ["55:top", "pin_top", "page", None] in _rows(st) and not any(k == "55" for k, *_ in _rows(st)), "claude_overtaken_by_a_press")
    st = r.say(text="keep")
    w(st["said"] == ["Kept."], "kind_back")
    # the Slack card, the ripple's card; Task-61 comes round
    f = r.drawn()
    read(f, "Mentioned in Slack: Max M wrote in lab.")
    st = r.say(text="create it")
    w(st["said"][0] == "It will be created when you apply.", "kind_slack_card")
    r.say(text="keep going")
    f = r.drawn()
    read(f, "Ripple suggests a task: Return the projector.")
    st = r.say(text="dismiss it")
    w(st["said"] == ["Dismissed."] and st["front"] == "t:61", "kind_ripple_card")
    read("t:61", "All steps done: Finish the grant report.")
    s3 = r.seq + 1
    r.say(text="is it finished", claude=[{"delta": "Let me look. "}, {"hang": True}], until=1)
    st = r.say(text="never mind is it done", released=s3, claude=[r.tool("decide", {"ref": "t:61", "decision": "rec"}, stale=True)]
               + _text("That did not go through."))
    w(st["claude"]["tools"] == [["decide", True, None]] and not any(k == "61" for k, *_ in _rows(st))
      and _sentences(st)[0] == "That did not go through.", "claude_stale_child")
    st = r.say(text="yes")
    w(st["said"][0] == "Done." and st["front"] == "end", "typed_yes_rec")
    r.speak(say="end")
    r.say(text="that's all")
    r.stop()


# --- the golden file ---------------------------------------------------------------------------------------------------

ROOT = HERE.parent                          # the checkout whose factotum/ a recording is made from (a test points it at a clone)


def dump_step(step: dict) -> str:
    return json.dumps(step, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def packed(steps: list[dict]) -> list[dict]:
    """The steps as the file holds them: a `tray` that is what it was after the step before is written as SAME."""
    out, prev = [], None
    for s in steps:
        s = json.loads(dump_step(s))
        t = s["tray"]
        if prev is not None and t == prev:
            s["tray"] = SAME
        prev = t
        out.append(s)
    return out


def said_at_base(root: Path | None = None) -> bool:
    """`factotum/` of the working tree at `root` (ROOT) is SAID_BASE's `factotum/` tree file for file: the same paths (none
    missing, none extra, tracked or untracked; files git ignores, such as bytecode, are not files of the tree) and each one's
    content the base's blob, whatever HEAD and the index hold. Read with `git ls-tree` (the base), `git ls-files --cached
    --others --exclude-standard` (what the tree may hold, each kept only when it is on disk) and `git hash-object` (the
    content). False when git cannot answer."""
    root = Path(root or ROOT)

    def git(*args, stdin=None) -> str | None:
        r = subprocess.run(["git", *args], cwd=root, capture_output=True, input=stdin)
        return r.stdout.decode("utf-8", "surrogateescape") if r.returncode == 0 else None
    tree = git("ls-tree", "-r", "-z", "--full-tree", SAID_BASE, "--", "factotum")
    listed = git("ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", "factotum")
    if tree is None or listed is None:
        return False
    base = {}
    for rec in filter(None, tree.split("\0")):
        meta, path = rec.split("\t", 1)
        base[path] = meta.split()[2]
    have = sorted({p for p in filter(None, listed.split("\0")) if (root / p).is_file()})
    if set(have) != set(base):
        return False
    if not have:
        return True
    blobs = git("hash-object", "--stdin-paths", stdin="\n".join(have).encode("utf-8"))
    return blobs is not None and blobs.split() == [base[p] for p in have]


def record_said(tmp_path, cfg, monkeypatch) -> int:
    """Run the script twice (each on a database of its own, under a MonkeyPatch of its own); refuse unless `factotum/` is
    SAID_BASE's and FACTOTUM_RECORD_SAID=1, and unless the two runs agree byte for byte; write GOLDEN_SAID. Answers the
    number of steps."""
    if not said_at_base():
        raise RuntimeError(f"Review aloud's sayings are recorded only on {SAID_BASE}: `git diff --quiet {SAID_BASE} -- factotum` must hold, "
                           "with nothing untracked there")
    if os.environ.get("FACTOTUM_RECORD_SAID") != "1":
        raise RuntimeError("a recording is made only with FACTOTUM_RECORD_SAID=1")
    runs = []
    for i in range(2):
        d = Path(tmp_path) / f"said-record-{i}"
        d.mkdir()
        with pytest.MonkeyPatch.context() as mp:
            runs.append(said_script(d, cfg, mp)[0])
    if [dump_step(s) for s in runs[0]] != [dump_step(s) for s in runs[1]]:
        raise RuntimeError("two runs of the script differ: something in it is not fixed")
    GOLDEN_SAID.parent.mkdir(exist_ok=True)
    with open(GOLDEN_SAID, "w", encoding="utf-8") as f:
        f.write(dump_step({"recorded_at": SAID_BASE, "steps": len(runs[0])}) + "\n")
        for s in packed(runs[0]):
            f.write(dump_step(s) + "\n")
    return len(runs[0])


def load_said() -> dict:
    """{"recorded_at", "steps", "lines": [step, ...]} from GOLDEN_SAID (a header line, then one step per line, a `tray`
    unchanged since the step before put back; `golden_diff.lines_of`)."""
    from golden_diff import lines_of
    text = GOLDEN_SAID.read_text(encoding="utf-8")
    return dict(json.loads(text.split("\n", 1)[0]), lines=lines_of(text))


def same_said(got: list[dict], want: list[dict]) -> list[str]:
    """The differences between a run (`got`) and the recording (`want`), by step, [] when none. Everything is compared
    exactly (as the file holds it: JSON), but a Claude turn's `message`: it must hold every key the recording holds, with
    the recorded value, and may hold more only from MESSAGE_NEW (the keys a Review-mode message may gain in stage 2)."""
    out = []
    for i in range(max(len(got), len(want))):
        if i >= len(got) or i >= len(want):
            s = (want if i < len(want) else got)[i]
            out.append(f"step {s.get('n')} {s.get('call')}: only in the {'recording' if i < len(want) else 'run'}")
            continue
        g, w = json.loads(dump_step(got[i])), want[i]
        where = f"step {w.get('n')} {w.get('call')}"
        for k in sorted(set(g) | set(w)):
            if k == "message":
                continue
            if k not in g or k not in w:
                out.append(f"{where}: {k} only in the {'recording' if k in w else 'run'}")
            elif g[k] != w[k]:
                out.append(f"{where}: {k}: recorded {json.dumps(w[k], ensure_ascii=False)[:600]}, now {json.dumps(g[k], ensure_ascii=False)[:600]}")
        gm, wm = g.get("message"), w.get("message")
        if wm is None or gm is None:
            if gm != wm:
                out.append(f"{where}: message: recorded {json.dumps(wm)[:300]}, now {json.dumps(gm)[:300]}")
            continue
        if not isinstance(gm, dict) or not isinstance(wm, dict):
            out.append(f"{where}: message is not an object")
            continue
        for k in sorted(wm):
            if k not in gm:
                out.append(f"{where}: message.{k} is gone")
            elif gm[k] != wm[k]:
                out.append(f"{where}: message.{k}: recorded {json.dumps(wm[k], ensure_ascii=False)[:400]}, now {json.dumps(gm[k], ensure_ascii=False)[:400]}")
        extra = sorted(set(gm) - set(wm) - MESSAGE_NEW)
        if extra:
            out.append(f"{where}: message gained {extra}, which a Review-mode message may not")
    return out
