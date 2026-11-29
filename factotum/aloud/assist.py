"""Assist mode's turn (the assistant, stage 2, design §5.3 to §5.9, §6.3; W1, W2, W3, W5, W8): one spoken, typed or tapped
turn of a voice session that is not in Review, on the fast path only (`match.match_in`, no Claude run here: a sentence the
fast path does not take is handed to the model by `core.turn`, or answered by the recovery ladder).

What a turn may do, by what was understood (`match.Ask`):
- a VIEW ("what's overdue", "read me the top overdue item"): `views.resolve` and `views.run` (the tray laid over), said by
  `views.say_page` over the list walk `focus.begin_list` makes (a pick is a list whose cursor is on the pick); a view that
  finds nothing makes no walk and says its "Nothing …" sentence and its left-out clauses only;
- a REFERENCE ("the second one", "more", "read them again", "what about next week"): resolved by Python against the list he
  HEARD (`focus.goto`; while a new list is pending, the list before: W8), a closed or merged place named as such
  (`SAID["closed_since"]`, `["merged_into"]`) and the focus never moved onto a merged one;
- a CHANGE on the focus ("done", "move it to Friday", "note …"): asked first when `confirm.needs_ask` says so (a focus not
  yet heard: its line is read and the change asked; a close heard loosely or on a focus that came by a name; any compound
  "drop the second one", which moves the focus there, reads its line and asks), else staged at once (`walk.decide` on the
  session walk for a decision, `review_decide` or the editor's tray keys for a date, a reminder, a firm date, a project or
  a note) and read back with the task's name read from the database; "keep it" takes back a staged close, else "Left as it
  is."; "undo" takes back only the rows this session's newest write put, while they still carry that write's revision;
- a SESSION or MODE ask: what's staged, apply (two calls bound to the tray's revision, `review_mcp.apply` through this
  module's `context`, whose `apply_as` makes the batch the owner's and reviews nothing), pause, stop, say that again,
  where were we, what can I say, back to review (`focus.to_review`; the item in front is read again);
- an ANSWER to the session's one question (yes, no): a spoken yes counts only when plain and clear (`turns._sure_yes`).
- a CAPTURE ("add a task to …", "remind me to …", stage 3): made at once from his dictation (`_capture`); a CARD row
  ("accept", "discard") on the card just said, once heard (`_card`); "what's waiting" (`_waiting`); and the model's
  `add_task` (`model_add`): made at once only from his own heard words, else a card.

THE TOKEN. `take` gets the focus token the page (or the route) saw when the line was said, never reads the current one for
its writes: every write runs `session.guard` with THAT token right after its BEGIN IMMEDIATE, `need_heard` for a change, the
focus key as `front` and `walk.front_seen` as the cursor as drawn. A focus that moved between the line and the write drops
the turn (`moved`) and nothing is staged. A turn whose line was said with nothing in focus (no token) may write only what
needs no focus (a view, a place, a mode or session ask) and only while nothing is in focus still. A typed turn counts the
focus on the screen as heard (`focus.heard`) inside the very write of its change, before the guard; a voice turn never
does (the page's heard report is its record).

Every write is one transaction on a connection of the turn's own (`db.connect`, `db.begin_write`, a rollback and a close
on any error), never the API's shared connection and never under `commit_lock`; the turn's record (`session.close_turn`, the
session's `misses`, the turn's focus key, the session thread through `convo.record`) is one more write at the end, as
`turns.take`'s. Every word said is the server's: this module's SAID and EXAMPLES, `spoken`'s view words, `review_mcp`'s
sentences; each passes `review_mcp.speakable`."""
from __future__ import annotations

import contextlib
import dataclasses
import json
import re
import sqlite3
import sys
import time
from datetime import date

from .. import batches, by_hand, cards, config as C, dates, definitions, mcp_server, outside, plans, review_decide, review_mcp, review_pass, spoken, stats_voice, tray, views, walk
from .. import kinds  # noqa: F401  (registers every walk kind: review, list, one)
from ..db import begin_write, connect, get_task, now_iso
from ..speech import Heard
from . import capture, clips, confirm, convo, focus, match as matcher, session, state as mstate, tune, turns

# Every fixed sentence of Assist mode's turn (the forbidden-words test reads them; each comes back unchanged from
# review_mcp.speakable). The first five are design §5.9's, word for word; the rest are the builders' (design §10).
SAID = {
    # design §5.9, "The session's own sentences"
    "which_one": "Which one, {a} or {b}?",
    "left_as_is": "Left as it is.",
    "send_tap": "Sending needs a tap on the screen.",
    "closed_since": "The {nth} one, {name}, was closed since.",
    "merged_into": "The {nth} one was merged into {name}.",
    # builder-worded (design §10): a change with no focus, not understood (two, alternating), cannot do, what can be said
    "no_focus": "Nothing is in focus yet. Ask for a list, or tap a task.",
    "no_list": "There is no list to count in yet. Ask for one first.",
    "missed_a": "I didn't catch that.",
    "missed_b": "Sorry, I didn't get that one.",
    "can_say": "You can say {examples}.",
    "cannot_yet": "I can't do that yet.",
    # adding by voice, the holding place, "what's waiting" (stage 3, design §5.5's Capture, Card and Session rows, §5.7, §5.12;
    # Planner's call 14: the design's two capture sentences with their colons made full stops). `added`'s {line} is the task's
    # name and its fact as the view words build a line (`spoken.T["v_line"]`, "{name}{fact}.": "Added. {name}{fact}. Say undo
    # to take it back."); a card's {name} is the model's words, said inside “…” with its own quotation marks taken out.
    "added": "Added. {line} Say undo to take it back.",
    "carded": "I've put that on a card. “{name}”. Say accept to add it.",
    "waiting_one": "A card is waiting. “{name}”. Say accept to add it, or discard.",
    "waiting_more": "{N} more are waiting.",
    "waiting_more_1": "One more is waiting.",
    "nothing_waiting": "Nothing is waiting.",
    "no_card": "No card was just read. Say what's waiting.",
    "discarded": "Discarded. Say undo to bring it back.",
    "card_back": "The card is back.",
    "add_undone": "Taken back. {name} is not added.",
    "undo_changed": "That task changed since, so it was not taken back. Undo it on the screen.",
    "add_empty": "What's the task? Say add a task, then its name.",
    "add_long": "That name is too long. Say it shorter.",
    "add_failed": "That task could not be added.",
    "no_reminder": "No time was said, so there is no reminder.",
    "time_passed": "That time has passed, so there is no reminder.",
    "time_unread": "That time could not be read, so there is no reminder.",
    "card_gone": "That card is not waiting any more.",
    "f_remind": ", with a reminder {when}",
    # stage 4 (the plan's can_do_more, appended to "what can I say" in Assist mode; each only when it is on)
    "can_do_web": "I can also look things up on the web.",
    "can_do_read": "I can also read {name}.",
    # stage 5, Task 7: the last sentence of Assist mode's answer to "what can I say" (Review mode's answer is unchanged)
    "guide_on_screen": "The whole list is under What can I say, on the screen.",
    # stepping through a list (stage 3, design §5.5's Walk rows; Planner's calls 4 to 7)
    "step_start": "{N} to go through.",
    "step_start_1": "One to go through.",
    "checkpoint": "That makes {N}. Say keep going to go on.",
    "step_end": "That's the end of the list.",
    "apply_hint": "Say apply to apply them.",
    "came_round": "Back to the ones you skipped.",
    "not_stepping": "We're not going through a list. Say step through them.",
    "no_list_step": "There is no list to go through yet. Ask for one first.",
    "at_first": "That's the first one.",
    "view_overtaken": "Something changed before I could make that list, so nothing was listed. Ask again.",
    "apply_overtaken": "Something changed before I could apply, so nothing was applied. Say apply again.",
    "which": "Which one?",
    "gone_place": "The {nth} one is not there any more.",
    "where_were_we": "We were on {line}",
    "where_last": "The last thing staged was {what}, for {name}.",
    "where_none": "Nothing is in focus yet.",
    "review_back": "Back to Review.",
    "in_review": "We're in Review already.",
    "view_problem": "I couldn't make a list of that. Say it another way.",
    "staged": "Staged for {name}: {what}.",
    "ask_change": "{q}? Yes or no.",
    "undone": "Taken back for {name}: {what}.",
    "nothing_to_undo": "Nothing to undo here. An Apply is undone with Undo on the screen.",
    "kept_back": "The close is taken back, for {name}.",
    "moved": "That task moved before I took your answer. Nothing was staged.",
    "lapsed": "That question has lapsed.",
    "paused": "Paused. Tap Resume to go on.",
    "stopped": "Stopped. {staged}",
    "no_more_text": "Nothing more on it.",
    "nothing_to_repeat": "There is nothing to say again yet.",
    "staged_others_1": "One other change is staged.",
    "staged_others_n": "{N} other changes are staged.",
    "staged_changes_1": "One change is staged.",
    "staged_changes_n": "{N} changes are staged.",
    "note_long": "That note is too long. Say it shorter.",
    "note_again": "I didn't get the note's words. Say note, then the words.",
    "hard_needs_due": "A firm date needs a due date first.",
    "same_already": "That's how it is already. Nothing was staged.",
    "not_open": "That task is closed. Reopen it on the screen first.",
    # the change as asked ("{q}? Yes or no.") and as read back ("Staged for {name}: {what}.")
    "q_done": "mark it done", "q_drop": "drop it", "q_keep": "take back its close", "q_later": "put it off until {day}",
    "q_move": "make it due {day}", "q_firm": "make its date firm", "q_not_firm": "make its date soft",
    "q_pin": "pin it to Top", "q_unpin": "take it off Top", "q_remind": "add a reminder {when}",
    "q_project": "file it under {project}", "q_note": "add that note",
    "q_done_n": "mark {name} done", "q_drop_n": "drop {name}",
    "s_done": "done", "s_drop": "dropped", "s_later": "later, until {day}", "s_move": "due {day}", "s_firm": "a firm date",
    "s_not_firm": "no firm date", "s_pin": "pinned to Top", "s_unpin": "taken off Top", "s_remind": "a reminder {when}",
    "s_project": "filed under {project}", "s_note": "a note added",
    # the plan by voice (stage 3, 2026-11-28): the day he means to work on it, said as Task 2's read-back says it
    # (`review_mcp.day_said`; s_plan and s_clear_plan are review_mcp.EDIT_WORDS' "plan" and "no_plan", word for word)
    "q_plan": "plan it for {day}", "q_clear_plan": "clear its plan", "s_plan": "planned for {day}", "s_clear_plan": "its plan cleared",
    # calendar edit and Talk (2026-11-28, design §5.2, L8): a screen word ("this day", "on screen") the screen cannot answer
    "no_screen_day": "No day is selected on the calendar.", "no_screen": "The calendar is not on the screen.",
    "day_passed": "That day has passed.",
}

# What can be said, by the state he is in, for the ladder's second step: each is taken NOW in that state (a test runs each
# through `match.match_in` in a state built for it).
EXAMPLES: dict[str, tuple[str, ...]] = {
    "start": ("what's overdue", "what's due this week", "what's most important"),
    "focus": ("mark it done", "move it to Friday", "pin it"),
    "list": ("the second one", "more", "mark it done"),
    "review": ("next", "keep", "what's overdue"),
}

TOKEN_RE = re.compile(r"[1-9][0-9]{0,17}\.[0-9]{1,18}")
LADDER = ("missed_a", "missed_b", "can_say", "silent", "why")     # aloud_turns.what of a missed turn (the ladder's steps)
CHANGE_WORDS = {"meant": "move"}                                  # "I meant Friday" says and asks as a move
APPLY_AS = {"finish": False}                                      # an Apply from Assist mode never reviews (design §5.7)


def is_token(v) -> bool:
    """A focus token as `focus.token` writes it: "<walk id>.<cursor revision>"."""
    return isinstance(v, str) and bool(TOKEN_RE.fullmatch(v))


def context(db: str, cfg: dict, *, session_id: int, guard, today: date | None = None, wake=None) -> mcp_server.Context:
    """The review tools' context for one Assist-mode turn: as `turns.context` (a reader and a writer per write of the
    turn's own, the owner's word: source `said`, driver `aloud`; the session's question row; the caller reading aloud
    itself), plus `apply_as`, which makes `review_mcp.apply` write the Apply as Assist mode's (design §5.7): `finish`
    False (only Review reviews) and the cause {kind: assistant, session}. `apply_as` is set HERE and nowhere else: it is
    no field of `mcp_server.Context`, so the connector, the stdio server and a network caller can never pass it."""
    ctx = mcp_server.Context(connect(db), cfg, writer=lambda: connect(db), source="said", driver="aloud", apply_writes=True,
                             confirm_key=session.CONFIRM_KEY, reads_out=False, guard=guard, wake=wake, today=today)
    ctx.apply_as = dict(APPLY_AS, cause={"kind": "assistant", "session": int(session_id)})
    return ctx


def _say(s) -> str:
    return review_mcp.speakable(s)


def _name(t: dict | None) -> str:
    """A task's name as the view words say it (`spoken`'s short name, said marks taken out), or "a task with no name"."""
    return spoken._task_name(t or {}, {})


class _T:
    """One turn: what it was given, its reader and its context, the focus as it was when the turn opened, and its answer."""

    def __init__(self, db, cfg, today, sid, seq, presses, token, by, heard, t0, sentences, why_not, wake, words, screen=None):
        self.db, self.cfg, self.today, self.sid, self.seq, self.presses = db, cfg, today, sid, seq, presses
        self.screen = screen if isinstance(screen, dict) else None   # the calendar's screen the line was said from ({from, to, day})
        self.token = token if is_token(token) else None
        self.by, self.heard, self.t0, self.sentences, self.why_not = by, heard, t0, sentences, why_not
        self.out = turns._Out(words)
        self.out.list = None                       # {walk_id, keys_said, next_start, token}: a page of a list said this turn
        self.out.miss = None                       # None: no miss; else the ladder step taken (LADDER)
        self.out.last_act = None                   # what a staging write recorded (`last_act_json`), for the turn's answer
        self.out.keep_misses = False                # the ladder's count left as it is (a later stage's ask)
        self.out.wrote = False                     # a change of this turn wrote tray rows (staged or took back): strip's `staged`
        self.out.card = False                      # this turn said or decided a card: the card just said is kept (stage 3)
        self.ctx = context(db, cfg, session_id=sid, guard=lambda w: self.guard(w), today=today, wake=wake)
        self.reader = self.ctx.conn
        self.act = None                            # what a write of this turn was doing: "view", "apply" (its dropped sentence)
        self.cur = None                            # focus.current at the turn's open
        self.front_key = None                      # the focus key the turn's token names (None without a token)

    # -- the guard and the writes ----------------------------------------------------------------------------------
    def late(self):
        if self.t0 is not None and turns.clock() - self.t0 > turns.SAY_LATE_S:
            raise session.Dropped("late")

    def guard(self, w, *, change: bool = False, token=..., front=..., idle_ok: bool = False, any_focus: bool = False):
        """`session.guard` inside a write, with the turn's token (or `token`), `need_heard` for a change. With no token (the
        line was said with nothing in focus) only a write that needs no focus passes, and only while nothing is in focus:
        Review's checks (ended, newer, pressed) run, and the fail-closed `moved` of an Assist session is accepted only when
        its current walk is still none, or (`idle_ok`: a Walk row or "step through them", stage 3) when its current walk
        still has nothing in front (a stepping list at its checkpoint or its end: `focus.current` None). `any_focus` (stage 3: an
        add, a card's accept or discard, "what's waiting", the undo of an add or a card: none is about the focus) runs only
        Review's checks (ended, newer, pressed), whatever is in focus: a tap that moved the focus is a press anyway."""
        self.late()
        if any_focus:
            try:
                session.guard(w, self.sid, self.seq, self.presses, None)
            except session.Dropped as d:
                if d.why != "moved":                       # Assist mode with no token: the fail-closed `moved`, not about this write
                    raise
            return
        tok = self.token if token is ... else token
        fk = self.front_key if front is ... else front
        if tok is None:
            if change:
                raise session.Dropped("moved")             # a change needs the focus it names
            try:
                session.guard(w, self.sid, self.seq, self.presses, None)
            except session.Dropped as d:
                r = w.execute("SELECT walk_id FROM aloud_sessions WHERE id = ?", (self.sid,)).fetchone()
                if d.why != "moved" or r is None:
                    raise
                if r[0] is not None and not (idle_ok and focus.current(w, self.cfg, self.today, self.sid) is None):
                    raise
            return
        wid = int(tok.split(".", 1)[0])
        session.guard(w, self.sid, self.seq, self.presses, fk, seen_front=lambda: walk.front_seen(w, self.cfg, self.today, wid),
                      token=tok, need_heard=change)

    @contextlib.contextmanager
    def write(self, *, change: bool = False, mark_heard: bool = False, token=..., front=..., idle_ok: bool = False, any_focus: bool = False):
        """One guarded transaction on a writer of the turn's own: BEGIN IMMEDIATE, a typed change's focus counted heard
        (`focus.heard` with the turn's token: before the guard, so `need_heard` sees it), the guard, the body, the commit;
        a rollback on any error, the connection closed whatever happens."""
        w = connect(self.db)
        try:
            begin_write(w)
            if mark_heard and self.token is not None:
                focus.heard(w, self.sid, self.token)
            self.guard(w, change=change, token=token, front=front, idle_ok=idle_ok, any_focus=any_focus)
            yield w
            w.commit()
        except BaseException:
            with contextlib.suppress(Exception):
                w.rollback()
            raise
        finally:
            with contextlib.suppress(Exception):
                w.close()


def take(db: str, cfg: dict, today: date, *, session_id: int, seq: int, presses: int, token, by: str,
         heard: Heard | None = None, text: str | None = None, answer: str | None = None, question_seq: int | None = None,
         showing: int | None = None, after_ms: int | None = None, tail: str | None = None, t0: float | None = None,
         sentences: bool = False, why_not=None, wake=None, screen: dict | None = None) -> dict:
    """One Assist-mode turn (the module's docstring): {how, what, heard, reply, question, reread, pause, stop, applied,
    sentence, others, replay, tray, pass} as `turns.take` answers, plus `walk` (the current walk's snapshot summary: {id,
    kind, cursor_rev, cursor_key, state, total, read}, or None), `focus` (`focus.current` after the turn) and `list` (the
    page said this turn: {walk_id, keys_said, next_start, token}, or None). `token` is the focus token the line was said
    under (None or anything that is not one: nothing was in focus). `sentences` says the model may take what the fast
    path does not (the caller decided it can run), `why_not` a callable answering why it cannot (None: it can) asked only
    for a sentence; with `sentences` False a sentence is answered `turns.SAID["not_understood_plain"]` once in the session,
    then the ladder. `screen` (calendar edit and Talk, 2026-11-28): the calendar's {from, to, day} the line was said from
    (`api.say_body`), None for none; the matcher's screen words ("this day", "on screen") are read from it."""
    if by not in session.BY:
        raise ValueError(f"unknown by {str(by)[:20]!r}")
    if answer is not None and answer not in ("yes", "no"):
        raise ValueError("an answer is yes or no")
    start = time.monotonic()
    words = answer if answer is not None else text if text is not None else (heard.text if heard is not None else "")
    words = words if isinstance(words, str) else ""
    T = _T(db, cfg, today, session_id, seq, presses, token, by, heard, t0, sentences is True, why_not, wake, words, screen=screen)
    out = T.out
    try:
        try:
            try:
                _turn(T, words=words, answer=answer, question_seq=question_seq, showing=showing, after_ms=after_ms, tail=tail)
                if isinstance(out.question, dict):
                    try:
                        T.late()                              # an ask stages nothing: a late one is dropped, its token too
                    except session.Dropped:
                        out.late_q = out.question
                        raise
            except session.Dropped as d:
                said = {"view": "view_overtaken", "apply": "apply_overtaken"}.get(T.act, "moved")
                out.reply, out.question = ([SAID[said]] if d.why == "moved" else []), session.KEEP
                out.set("dropped", d.why)
                _quiet(out)
            except session.NotLive:
                out.reply, out.question = [], session.KEEP
                out.set("dropped", "ended")
                _quiet(out)
            out.reply = [x for x in (turns._last_guard(s) for s in out.reply if isinstance(s, str)) if x]
            if isinstance(out.question, dict):
                out.question["ask"] = turns._last_guard(out.question.get("ask"))
            _record(T, int((time.monotonic() - start) * 1000))
        except Exception as x:
            turns._record_failed(db, session_id, seq, type(x).__name__, out.heard)        # best effort; the caller sees x
            raise
        q = out.question if isinstance(out.question, dict) else None
        shown = {"seq": seq, "ask": q.get("ask"), "kind": q.get("kind")} if q else out.again
        cur = focus.current(T.reader, cfg, today, session_id)
        # Task 10, item 5d: Review's pass View (about 29 statements) only when the session is in Review mode after the turn
        # (back to review: the page reads the item in front again from it); an Assist-mode answer reads none and carries none.
        m = T.reader.execute("SELECT mode FROM aloud_sessions WHERE id = ?", (session_id,)).fetchone()
        return {"how": out.how, "what": out.what, "heard": out.heard, "reply": out.reply, "question": shown,
                "reread": out.reread, "pause": out.pause, "stop": out.stop, "applied": out.applied,
                "sentence": out.sentence, "others": out.others, "replay": out.replay,
                "tray": tray.read(T.reader), "pass": review_pass.view(T.reader, cfg, today) if m is None or m[0] != "assist" else None,
                "walk": _walk_summary(T, cur), "focus": cur, "list": out.list}
    finally:
        with contextlib.suppress(Exception):
            T.reader.close()


def _quiet(out) -> None:
    """A dropped turn says and records nothing more than its drop: no sentence, list, miss, flag or Apply."""
    out.sentence = out.replay = out.others = False
    out.list = out.miss = out.last_act = None
    out.reread = out.pause = out.stop = False
    out.applied = None


def _walk_summary(T: _T, cur: dict | None) -> dict | None:
    if cur is None:
        return None
    try:
        snap = walk.snapshot(T.reader, T.cfg, T.today, cur["walk_id"])
    except (walk.NoWalk, ValueError, walk.UnknownKind):
        return None
    return {"id": snap["id"], "kind": snap["kind"], "cursor_rev": snap["cursor_rev"], "cursor_key": snap["cursor_key"],
            "state": snap["state"], "total": snap["counts"]["total"], "read": snap["counts"]["read"]}


# --- the question this module asks ------------------------------------------------------------------------------------

def _ours(raw) -> dict | None:
    """The stored question when it is one an Assist turn answers: a change asked (kind `decide` holding `args.assist`, bound
    to its focus token), an Apply asked in Assist mode (kind `apply` marked `assist`), a choice (`ask_choice`), a web lookup
    asked of him (`outside.request`, stage 4); a valid one by `turns`' own rules. Else None: a question Review mode stored is
    Review's, and an Assist turn clears it."""
    if _choice_of(raw) is not None or _lookup_of(raw) is not None or _note_of(raw) is not None:
        return raw
    q = turns._valid_question(raw)
    if q is None:
        return None
    if q["kind"] == "apply" and q.get("assist") is True:
        return q
    if q["kind"] == "decide" and isinstance(q["args"].get("assist"), dict) and is_token(q.get("focus")):
        return q
    return None


def _lookup_of(raw) -> dict | None:
    """A stored lookup question as `outside.request` stores it: kind `lookup`, a whole-number seq and lookup id, a token;
    else None."""
    if not isinstance(raw, dict) or raw.get("kind") != "lookup" or type(raw.get("seq")) is not int or type(raw.get("lookup")) is not int:
        return None
    return raw if isinstance(raw.get("token"), str) and raw["token"] else None


def _note_of(raw) -> dict | None:
    """A stored note question as `outside.stage_note` asks it (stage 4): kind `note`, a whole-number seq, card and task, a
    token; else None."""
    if not isinstance(raw, dict) or raw.get("kind") != "note":
        return None
    ok = all(type(raw.get(k)) is int for k in ("seq", "card", "task")) and isinstance(raw.get("token"), str) and raw["token"]
    return raw if ok else None


def _bound(T: _T, payload: dict, tok: str) -> dict:
    """What a change's single-use token is bound to: the session, the focus token, the change exactly."""
    return {"session": T.sid, "focus": tok, "change": payload}


def _ask_change(T: _T, w, key: str, tok: str, payload: dict, ask: str) -> None:
    """Store a change's question (inside the guarded write that asked it): a single-use token (`review_mcp._confirm_ask`
    under the aloud session's row) bound to the session, the focus token and the change, and the question on the turn's
    answer (`close_turn` stores it on the session row)."""
    ctok = review_mcp._confirm_ask(w, "assist", store=session.CONFIRM_KEY, rev=tray.rev(w), **_bound(T, payload, tok))
    T.out.question = {"kind": "decide", "args": {"ref": key, "assist": payload}, "token": ctok, "focus": tok, "front": key,
                      "ask": _say(ask)}


# --- "Which one, A or B?" ---------------------------------------------------------------------------------------------

TASK_OPTION = frozenset({"task"})
VIEW_OPTION = frozenset({"view", "words", "shape"})


def _option_ok(o) -> bool:
    """A choice's option as it is stored: {"task": id} or {"view": a view name, "words": {"project": …, …}, "shape": …},
    and nothing else (never a name: what is said is read by `choice`)."""
    if not isinstance(o, dict):
        return False
    if set(o) == TASK_OPTION:
        return type(o["task"]) is int
    return (set(o) <= VIEW_OPTION and {"view", "words"} <= set(o) and o["view"] in views.VIEWS and isinstance(o["words"], dict)
            and isinstance(o["words"].get("project"), str) and o.get("shape") in (None, "list", "pick"))


def _choice_of(raw) -> dict | None:
    """A stored choice question as `ask_choice` stores it: kind `choice`, a whole-number seq, two options each a task ref
    or a project view (`_option_ok`); else None."""
    if not isinstance(raw, dict) or raw.get("kind") != "choice" or type(raw.get("seq")) is not int:
        return None
    opts = raw.get("options")
    if not isinstance(opts, list) or len(opts) != 2 or not all(_option_ok(o) for o in opts):
        return None
    return raw


def choice(conn, cfg, options: list, *, front=None) -> dict:
    """The question "Which one, A or B?" (design §5.9) over two REFS, never names: each option is {"task": id} (an existing
    task, not merged away; a closed one may be chosen, as `focus.open_one` focuses it: Task 8's `assistant_focus` with two
    refs) or {"view": a view name, "words": {..., "project": a configured project}, "shape": "list" | "pick"} (the two
    projects a view's words could mean: `views.resolve`'s `which_project`). What is said is read here and nowhere else: a
    task's name from the database through `spoken`'s cleaning (its short name, as the view words say it), a project's
    configured name. Any other key (a `name` among them), a missing or merged-away task, a project that is not configured:
    ValueError, nothing built. {kind: "choice", options, ask, front, from_others} (`from_others` ["names"] when a task's
    name is said: it may have come from others' text). `state.state_of` reads it as `MatchState.question == "choice"` once
    stored with a seq. Reads only."""
    if not isinstance(options, list) or len(options) != 2 or not all(_option_ok(o) for o in options):
        raise ValueError("a choice is between two refs: {task: id} or {view, words, shape}")
    if options[0] == options[1]:                                  # "Which one, X or X?" is no question
        raise ValueError("a choice is between two different refs")
    names, others = [], False
    for o in options:
        if "task" in o:
            t = get_task(conn, o["task"])
            if t is None:
                raise ValueError("no such task")
            if t.get("status") != "open" and conn.execute("SELECT 1 FROM relations WHERE kind = 'same_as' AND removed_at IS NULL AND src = ? LIMIT 1",
                                                          (o["task"],)).fetchone():
                raise ValueError("that task was merged away")
            names.append(_name(t))
            others = True
        else:
            p = o["words"]["project"]
            if p not in C.project_names(cfg):
                raise ValueError("not a configured project")
            names.append(spoken._project_words(p))
    q = {"kind": "choice", "options": [dict(o) for o in options], "front": front,
         "ask": _say(SAID["which_one"].format(a=names[0], b=names[1])), "from_others": ["names"] if others else []}
    return q


def ask_choice(w, cfg, session_id: int, seq: int, options: list, *, front=None) -> dict:
    """Store a choice question on the session row, INSIDE the caller's guarded write (ValueError, nothing written, outside
    one; Task 8's `assistant_focus` with two refs calls this with the two task refs the model named, {"task": id} each, and
    nothing else): `choice(...)` (which validates the refs and reads the names) with `seq` (the asking turn's) and `at`
    filled in, as `session.close_turn` stores a question. Answered by the next turn that names it (`showing`): "the first",
    "the second" (that option brought into focus, how `choice`, its line said; or that view run), "no" (Left as it is.);
    anything else clears it; a press clears it; it lapses after `session.QUESTION_S`. Answers {seq, ask, kind,
    from_others} as the say route shows a question. No commit."""
    if not w.in_transaction:
        raise ValueError("a choice is stored inside a write the caller began")
    q = dict(choice(w, cfg, options, front=front), seq=int(seq), at=now_iso())
    w.execute("UPDATE aloud_sessions SET question_json = ? WHERE id = ? AND ended_at IS NULL", (json.dumps(q), session_id))
    return {"seq": q["seq"], "ask": q["ask"], "kind": "choice", "from_others": q["from_others"]}


def _choose(T: _T, q: dict, m) -> None:
    """The answer to a choice: the option named ("the first", "the second"; "the other one" is the option that is not the
    focus now), brought into focus (`focus.open_one(..., how="choice")`: a close on it always asks) and its line said, or
    its view run; the question cleared."""
    out = T.out
    opts = q["options"]
    if m.what == "other":
        cur = T.cur["task_id"] if T.cur is not None else None
        ids = [o.get("task") for o in opts]
        n = 2 if cur == ids[0] else 1 if cur == ids[1] else None
    else:
        n = m.nth if m.nth in (1, 2) else None
    if n is None:
        out.set("asked", "again")
        out.question = session.KEEP
        out.again = {"seq": q["seq"], "ask": q.get("ask"), "kind": "choice"}
        out.reply = [q.get("ask")]
        return
    o = opts[n - 1]
    out.set("answered", "choice")
    out.question = None
    if "view" in o:
        T.act = "view"
        _view(T, o["view"], dict(o["words"]), o.get("shape"))
        return
    with T.write(front=None) as w:
        got = focus.open_one(w, T.cfg, T.today, T.sid, o["task"], how="choice", by="aloud")
        if got["status"] == "ok" and T.by == "typed":
            focus.heard(w, T.sid, got["token"], keys=[got["key"]])
    if got["status"] == "ok":
        _say_line(T, o["task"])
    elif got["status"] == "merged":
        into = views._rows_now(T.reader, T.cfg, [got["into"]]).get(got["into"])
        out.reply, out.others = [SAID["merged_into"].format(nth=dates.ordinal_words(n), name=_name(into))], True
    else:
        out.reply = [SAID["gone_place"].format(nth=dates.ordinal_words(n))]


# --- one turn ---------------------------------------------------------------------------------------------------------

def _turn(T: _T, *, words, answer, question_seq, showing, after_ms, tail) -> None:
    out, cfg = T.out, T.cfg
    norm = matcher.normalise(words)
    low = tune.server(cfg, "low_logprob")
    if not norm:
        out.set("noise")
        return
    if T.by == "voice" and turns._echoed(norm, after_ms, tail, tune.server(cfg, "echo_guard_ms")):
        out.set("noise", "echo")
        return
    T.late()
    T.cur = focus.current(T.reader, cfg, T.today, T.sid)
    if T.cur is not None and T.token == T.cur["token"]:
        T.front_key = T.cur["key"]
    raw = session.question(T.reader, T.sid)
    mine = _ours(raw)
    if answer is not None:
        if mine is None or question_seq != mine["seq"]:
            out.set("dropped", "lapsed")
            out.reply = [SAID["lapsed"]]
            return
        q = mine
    else:
        q = mine if mine is not None and showing == mine["seq"] else None
    out.pending = raw if isinstance(raw, dict) else None
    if raw is not None and q is None:
        out.question = None                                 # stored but not named: cleared before the words are matched
    if answer is None and showing is not None and q is None and norm in turns._YES_NO:
        out.set("dropped", "lapsed")
        out.reply = [SAID["lapsed"]]
        return
    st = mstate.state_of(T.reader, cfg, T.today, T.sid)
    st = dataclasses.replace(st, question=q["kind"] if q is not None else None, screen=T.screen)
    now = review_mcp._local_now(cfg)
    m = matcher.match_in(words, st, today=T.today, now=now)
    if not isinstance(m, matcher.Ask) and q is None and T.sentences and answer is None and norm in (matcher.YES | matcher.NO):
        here = T.front_key or "none"                          # Claude's own question (no MatchState kind for it: Task 8's seam)
        if session.asked_on(T.reader, T.sid) == here:
            if norm in matcher.YES and not turns._sure_yes(T.by, norm, T.heard, low):
                out.set("noise", "faint")
                out.question = session.KEEP
                return
            out.set("not_understood", "claude")
            out.sentence = True
            return
    if not isinstance(m, matcher.Ask):
        _missed(T, words, norm, st, low, answer)
        return
    if q is not None and m.kind == "session" and m.what == "repeat":
        out.set("asked", "repeat")                            # "say that again" while a question stands: the question again
        out.question = session.KEEP
        out.again = {"seq": q["seq"], "ask": q.get("ask"), "kind": q.get("kind")}
        out.reply = [q.get("ask")]
        return
    if m.kind == "answer":
        _answer(T, q, m, norm, low)
        return
    if m.kind == "stats":                                     # task stats 1v: decided in full before anything is written
        plan = safe_stats_plan(T.reader, T.db, cfg, T.today, T.sid, m)
        if plan is None:                                      # a problem no fixed row can meet: not understood, as any miss
            _missed(T, words, norm, st, low, answer)
            return
        out.question = None
        _stats(T, *plan)
        return
    out.question = None                                       # any other match clears a standing question and goes on
    quiet = T.heard is not None and T.heard.logprob is not None and T.heard.logprob < low
    loose = T.by == "voice" and (m.loose or quiet)
    {"session": _session, "mode": _mode, "ref": _ref, "change": _change, "walk": _walk, "view": _view_ask, "card": _card,
     "capture": _capture}[m.kind](T, m, loose)


# --- not understood: the model, the why, the ladder ---------------------------------------------------------------------

def _examples_state(st) -> str:
    if st.list and st.focus:
        return "list"
    if st.focus:
        return "focus"
    return "start"


def can_say(state: str) -> str:
    """The ladder's second step: what can be said in `state` (EXAMPLES), "You can say A, B, or C."."""
    ex = list(EXAMPLES[state])
    return SAID["can_say"].format(examples=", ".join(ex[:-1]) + ", or " + ex[-1] if len(ex) > 1 else ex[0])


def _probe(st, words: str, today: date, now) -> str | None:
    """Whether the words would be a change or a place with a focus or a list in hand (for the right sentence when there is
    none): "focus" when a change, "list" when a place; None for anything else. Matches only; nothing is staged."""
    fake = dataclasses.replace(st, focus=st.focus or {"kind": "task", "open": True, "heard": True},
                               list=st.list or {"n": 10, "read": 10, "page_left": False, "view": None, "takes_window": False})
    m = matcher.match_in(words, fake, today=today, now=now)
    if isinstance(m, matcher.Ask) and m.kind == "change":
        return "focus" if m.nth is None and not st.focus else "list" if m.nth is not None and not st.list else None
    if isinstance(m, matcher.Ask) and m.kind == "ref":
        return "list" if not st.list else "focus" if not st.focus else None
    return None


LATER_ASKS: dict = {}                                                       # stage 5 built §5.5's last row (sending): none left
NO_CARD = tuple(matcher.CARDS)                                               # a Card row with no card just said (stage 3)
# "Send it" by voice or typed NEVER sends (design §6.1 B11, §6.4 L5): Assist mode's fixed reply says where to tap. A whole
# utterance only: "send", then it / that / this / the prompt / the prompt for claude code, then at most "to" and up to four
# words (a machine's name as said: never read, never acted on).
SEND_RE = re.compile(r"(?:(?:ok|okay|now|please|go ahead and|just) )?send (?:it|that|this|the prompt|the prompt for claude code|"
                     r"that prompt|this prompt|it off|it over)(?: (?:to|on) [a-z0-9]+(?: [a-z0-9]+){0,3})?(?: now| please)?")


def _later_ask(norm: str) -> str | None:
    """Assist mode's own fixed replies that are neither a miss nor a match for the ladder: "send it" (and its forms, SEND_RE:
    `send_tap`, "Sending needs a tap on the screen.", whatever is on the screen, and nothing is sent), and a Card row
    ("accept", "discard") with no card just said; the key of its sentence in SAID, or None."""
    if SEND_RE.fullmatch(norm):
        return "send_tap"
    for key, ws in LATER_ASKS.items():
        if norm in ws:
            return key
    if norm in NO_CARD:
        return "no_card"
    return None


def _missed(T: _T, words: str, norm: str, st, low: float, answer) -> None:
    """Words the fast path did not take. Noise (a soft word, a sound) stays noise. A change with nothing in focus, or a
    place with no list, is said so. A sentence (typed, or by voice of at least min_words heard clearly) goes to the model
    when it can run; else the reason is said once in the session (`turns.SAID["not_understood_plain"]` with sentences off,
    the model's own why when it cannot run), then the ladder: a miss is +1 on the session's `misses` (any match clears it);
    one says `missed_a` and `missed_b` alternately, two `can_say`, three or more nothing."""
    out = T.out
    if norm in matcher.SOFT or (T.by == "voice" and matcher.backchannel(words)):
        out.set("noise")
        out.question = session.KEEP
        return
    out.question = None
    if answer is None and norm in (matcher.YES_PLAIN | matcher.NO):
        out.set("matched", "yes" if norm in matcher.YES_PLAIN else "no")
        out.reply = [turns.SAID["nothing_asked"]]            # a yes or a no with nothing asked: said so, as Review does
        return
    later = _later_ask(norm)
    if later is not None and answer is None:
        out.set("matched", later)                            # an ask of a later stage: its own sentence (design §5.9), not a miss
        out.reply = [SAID[later]]
        out.keep_misses = True                               # asked by its right name: neither a miss nor a match for the ladder
        return
    need = _probe(st, words, T.today, review_mcp._local_now(T.cfg))
    if need is not None and answer is None:
        out.set("matched", "no_focus" if need == "focus" else "no_list")
        out.reply = [SAID["no_focus" if need == "focus" else "no_list"]]
        return
    sentence = answer is None and (T.by != "voice" or (len(norm.split()) >= tune.server(T.cfg, "min_words")
                                                       and T.heard is not None and T.heard.logprob is not None
                                                       and T.heard.logprob >= low))
    if T.by == "voice" and answer is None and not sentence and len(norm.split()) >= tune.server(T.cfg, "min_words"):
        out.set("not_understood", "unsure")                  # a faint clip never reaches the model: "say it again"
        out.question = session.KEEP
        out.reply = [_say(turns.SAID["unsure"].format(heard=turns._echo(words)))]
        return
    why = None
    if sentence and T.sentences:
        why = T.why_not() if callable(T.why_not) else None
        if why is None:
            out.set("not_understood")
            out.sentence = True                              # the caller hands it to the model
            return
    elif sentence:
        why = turns.SAID["not_understood_plain"].format(heard=turns._echo(words))
    r = T.reader.execute("SELECT misses FROM aloud_sessions WHERE id = ?", (T.sid,)).fetchone()
    misses = (r[0] if r else 0) + 1
    # The why is said once per session (M3, Task 10's fix round): by the ladder (`what` why) or by a model turn that failed
    # for that very reason (`how` claude, `what` no_claude or spent: the assistant said its twin at the turn's end).
    told = T.reader.execute("SELECT 1 FROM aloud_turns WHERE session_id = ? AND ((how = 'not_understood' AND what = 'why') "
                            "OR (how = 'claude' AND what IN ('no_claude', 'spent'))) LIMIT 1", (T.sid,)).fetchone() is not None
    if why is not None and not told:
        out.set("not_understood", "why")
        out.reply = [_say(why)]
    elif misses == 1:
        last = T.reader.execute("SELECT what FROM aloud_turns WHERE session_id = ? AND seq < ? AND what IN ('missed_a', 'missed_b') "
                                "ORDER BY seq DESC LIMIT 1", (T.sid, T.seq)).fetchone()
        step = "missed_b" if last is not None and last[0] == "missed_a" else "missed_a"
        out.set("not_understood", step)
        out.reply = [SAID[step]]
    elif misses == 2:
        out.set("not_understood", "can_say")
        out.reply = [can_say(_examples_state(st))]
    else:
        out.set("not_understood", "silent")                  # three or more: nothing is said; the strip shows the examples
        out.reply = []
    out.miss = misses


# --- answers to the session's question -------------------------------------------------------------------------------

def _answer(T: _T, q: dict | None, m, norm: str, low: float) -> None:
    out = T.out
    if q is not None and q.get("kind") == "choice":
        if m.what == "no":
            out.set("answered", "no")
            out.question = None
            out.reply = [SAID["left_as_is"]]
        else:
            _choose(T, q, m)
        return
    if q is not None and q.get("kind") == "lookup":         # a web lookup asked of him (stage 4, design §5.11, §6.1 B4)
        if m.what == "yes" and not turns._sure_yes(T.by, norm, T.heard, low):
            out.set("asked", "again")                        # only a plain yes heard clearly sends it: the question again
            out.question = session.KEEP
            out.again = {"seq": q["seq"], "ask": q.get("ask"), "kind": "lookup"}
            out.reply = [q.get("ask")]
            return
        out.question = None
        out.set("answered", "lookup")
        try:
            with T.write(front=None, any_focus=True) as w:  # a press since the turn opened drops it: nothing is sent
                if m.what == "no":
                    outside.decline(w, lookup_id=q["lookup"])
                    out.reply = [outside.SAID["declined"]]
                else:
                    got = outside.confirm(w, T.cfg, lookup_id=q["lookup"], how="tap" if T.by == "tap" else "said", token=q["token"])
                    out.reply = got["say"]
                    if got["status"] == "refused":
                        out.set("answered", "off")             # switched off since the ask: nothing sent, the question gone
                    else:
                        out.others = True                      # the question may hold others' words, said quoted
        except outside.Stale:
            out.set("dropped", "lapsed")
            out.reply = [SAID["lapsed"]]
        return
    if q is not None and q.get("kind") == "note":           # a note from a finding asked of him (stage 4, Planner's call 13)
        _note_answer(T, q, m, norm, low)
        return
    if q is None or m.what not in ("yes", "no"):
        out.question = None                                  # a choice or a day: no such question in stage 2
        out.set("matched", m.what)
        out.reply = [SAID["cannot_yet"]]
        return
    if m.what == "yes" and not turns._sure_yes(T.by, norm, T.heard, low):
        out.set("asked", "again")                            # a soft or faint spoken yes: the question again, as it stands
        out.question = session.KEEP
        out.again = {"seq": q["seq"], "ask": q.get("ask"), "kind": q.get("kind")}
        out.reply = [q.get("ask")]
        return
    out.question = None
    if m.what == "no":
        out.set("answered", "no")
        out.reply = [SAID["left_as_is"] if q["kind"] == "decide" else turns.SAID["apply_no"]]
        return
    if q["kind"] == "apply":
        out.set("answered", "yes")
        _apply(T, {"confirm": q["token"]})
        if out.how != "dropped":
            out.how = "answered"
        return
    payload, tok = q["args"]["assist"], q["focus"]
    if T.token != tok:                                       # the focus moved since the question: it lapsed
        out.set("dropped", "lapsed")
        out.reply = [SAID["lapsed"]]
        return
    key = q["args"]["ref"]
    out.set("answered", payload.get("what"))
    try:
        with T.write(token=tok, front=key) as w:
            if not review_mcp._confirm_take(w, q["token"], "assist", store=session.CONFIRM_KEY, rev=tray.rev(w), **_bound(T, payload, tok)):
                raise _Lapsed()
            if T.by == "typed":
                focus.heard(w, T.sid, tok)
            _stage(T, w, key, payload, tok)
    except _Lapsed:
        out.set("dropped", "lapsed")
        out.reply = [SAID["lapsed"]]


class _Lapsed(Exception):
    pass


# --- session and mode asks ---------------------------------------------------------------------------------------------

def _staged_words(conn) -> str:
    """What is staged, in the server's words: Review's decisions sentence, then how many other changes."""
    summ = tray.summary(conn)
    dec = review_mcp._decisions(summ, staged=True)
    beside = int(summ.get("beside") or 0)
    one, many = ("staged_others_1", "staged_others_n") if dec else ("staged_changes_1", "staged_changes_n")   # "other" only after decisions said
    rest = SAID[one] if beside == 1 else SAID[many].format(N=spoken._ncap(beside)) if beside else ""
    return " ".join(x for x in (dec, rest) if x) or review_mcp.SAID["nothing_staged"]


def _session(T: _T, m, loose: bool) -> None:
    out = T.out
    out.set("matched", m.what)
    if m.what == "staged":
        out.reply = [_staged_words(T.reader)]
    elif m.what == "undo":
        _undo(T)
    elif m.what == "apply":
        _apply(T, {})
    elif m.what == "pause":
        out.reply, out.pause = [SAID["paused"]], True
    elif m.what == "stop":
        out.reply, out.stop = [SAID["stopped"].format(staged=_staged_words(T.reader))], True
    elif m.what == "repeat":
        if T.cur is not None:
            _say_line(T, T.cur["task_id"])
        else:
            r = T.reader.execute("SELECT said FROM aloud_turns WHERE session_id = ? AND seq < ? AND said IS NOT NULL AND said != '' "
                                 "ORDER BY seq DESC LIMIT 1", (T.sid, T.seq)).fetchone()
            out.reply = [r[0]] if r else [SAID["nothing_to_repeat"]]
    elif m.what == "where":
        if T.cur is None:
            out.reply = [SAID["where_none"]]
        else:
            line = views.say_task(T.reader, T.cfg, T.cur["task_id"], today=T.today)
            out.reply = [SAID["where_were_we"].format(line=line["say"])]
            out.others = out.others or bool(line["from_others"])
            la = _last_act(T.reader, T.sid)
            if la and la.get("what") and la.get("name"):
                out.reply.append(SAID["where_last"].format(what=la["what"], name=la["name"]))
    elif m.what == "help":
        st = mstate.state_of(T.reader, T.cfg, T.today, T.sid)
        out.reply = [can_say(_examples_state(st))] + can_do_more(T.reader, T.cfg) + [SAID["guide_on_screen"]]
    elif m.what == "waiting":
        _waiting(T)
    else:
        out.reply = [SAID["cannot_yet"]]


def _mode(T: _T, m, loose: bool) -> None:
    """"Back to review": `focus.to_review` in a guarded write (the working list kept), then the item in front read again
    (`reread`), as Review's speak does."""
    T.out.set("matched", "review")
    with T.write(front=None) as w:
        focus.to_review(w, T.sid)
    T.out.reply = [SAID["review_back"]]
    T.out.reread = True


# --- apply and undo ---------------------------------------------------------------------------------------------------

def _apply(T: _T, args: dict) -> None:
    """A spoken Apply through `review_mcp.apply` on this module's context (`apply_as`: Assist mode's cause, no review):
    the read-back and its question, then on a plain yes the tray as one `review` batch, `applied_by` `said`."""
    T.act = "apply"
    res = turns._tool(review_mcp.apply, T.ctx, args)
    turns._answer(T.out, res, None, args={}, kind="apply")
    if isinstance(T.out.question, dict):
        T.out.question["assist"] = True                     # Assist mode's own: a Review turn's apply question is never answered here


def _last_act(conn, sid: int) -> dict | None:
    r = conn.execute("SELECT last_act_json FROM aloud_sessions WHERE id = ?", (sid,)).fetchone()
    try:
        v = json.loads(r[0]) if r is not None and r[0] else None
    except ValueError:
        return None
    return v if isinstance(v, dict) else None


def _undo(T: _T) -> None:
    """"Undo": exactly ONE act, the session's newest (`aloud_sessions.last_act_json` and its `kind`, Planner's call 20):
    `tray` (absent means tray: stage 2's records) a staging write's rows, `batch` a task added by voice, `card` a card's
    accept or discard (`_undo_act`). A tray act: the rows this session's newest staging write put, deleted, only while the
    tray's revision is still that write's and each row still carries it: anything written to the tray since, by anyone (a
    tap, another device, an Apply), makes it "nothing to undo here", and a row another device staged is never touched. The
    record is cleared in the same write, so a second "undo" does nothing more."""
    out = T.out
    la0 = _last_act(T.reader, T.sid)
    if (la0 or {}).get("kind") in ("batch", "card"):
        _undo_act(T, la0["kind"])
        return
    if (la0 or {}).get("kind") == "named":                 # calendar edit and Talk: the model's changes on named tasks, one act
        _undo_named(T)
        return
    with T.write(front=None) as w:
        la = _last_act(w, T.sid)
        if (la or {}).get("kind") not in (None, "tray"):
            la = None                                      # another act was recorded since the read: this one is not the tray's
        keys = [k for k in (la or {}).get("keys") or [] if isinstance(k, str)]
        rev = (la or {}).get("rev")
        now = tray.read(w)
        mine = {k for k, _, m in now["entries"] if k in keys and m.get("rev") == rev and m.get("origin") == "said"}
        if not keys or rev != now["rev"] or not mine:
            out.reply = [SAID["nothing_to_undo"]]
            if la is not None:
                w.execute("UPDATE aloud_sessions SET last_act_json = NULL WHERE id = ?", (T.sid,))
            return
        tray.write(w, [{"del": k} for k in keys if k in mine], "said")
        if type(la.get("walk_id")) is int and isinstance(la.get("key"), str):
            walk.note_own(w, la["walk_id"], la["key"], (), removed=sorted(mine))
        w.execute("UPDATE aloud_sessions SET last_act_json = NULL WHERE id = ?", (T.sid,))
        out.wrote = True
    out.reply = [SAID["undone"].format(name=la.get("name") or spoken.T["this_task"], what=la.get("what") or review_mcp.SAID["s_other"])]


def _undo_named(T: _T) -> None:
    """"Undo" of a `named` act (`undo_named`), in one write that needs no focus (as an add's or a card's undo)."""
    out = T.out
    with T.write(front=None, any_focus=True) as w:
        said = undo_named(w, T.sid, T.today, origin="said")
    if said is not None:
        out.wrote = True
    out.reply = [said or SAID["nothing_to_undo"]]


def named_of(conn, sid, seq) -> dict | None:
    """The record of the Claude turn `seq`'s one call of assistant_edit (`aloud_turns.named_json`, written in that call's
    write), or None. Reads only."""
    if type(sid) is not int or type(seq) is not int:
        return None
    r = conn.execute("SELECT named_json FROM aloud_turns WHERE session_id = ? AND seq = ?", (sid, seq)).fetchone()
    try:
        v = json.loads(r[0]) if r is not None and r[0] else None
    except ValueError:
        return None
    return v if isinstance(v, dict) and isinstance(v.get("keys"), list) else None


def added_this_turn(conn, sid: int, seq: int) -> bool:
    """The model's add_task made a task or a card in the Claude turn `seq` (`model_add`'s own one-add test). Reads only."""
    return conn.execute("SELECT 1 FROM tasks WHERE source_key = ?", (f"add:{_key(sid, seq)}",)).fetchone() is not None or \
        conn.execute("SELECT 1 FROM cards WHERE session_id = ? AND turn_seq = ?", (sid, seq)).fetchone() is not None


def note_named(w, sid: int, act: dict) -> None:
    """The rows of a `named` act (`review_mcp.edit_many`: `keys` put, `dels` taken out) noted as the session's own doing
    (`walk.note_own`) on each walk of the session that holds the task (its current walk and its working list), as focus_edit
    notes the focus's. A task in neither walk keeps no record. Inside the caller's write."""
    r = w.execute("SELECT walk_id, list_walk_id FROM aloud_sessions WHERE id = ?", (sid,)).fetchone()
    wids = [x for x in dict.fromkeys(r or ()) if type(x) is int]
    for tid in act.get("tasks") or []:
        if type(tid) is not int:
            continue
        keys = [k for k in act.get("keys") or [] if isinstance(k, str) and k.split(":", 1)[0] == str(tid)]
        gone = [k for k in act.get("dels") or [] if isinstance(k, str) and k.split(":", 1)[0] == str(tid)]
        for wid in wids:
            if (keys or gone) and w.execute("SELECT 1 FROM walk_items WHERE walk_id = ? AND key = ?", (wid, f"t:{tid}")).fetchone():
                walk.note_own(w, wid, f"t:{tid}", keys=keys, removed=gone)


def undo_named(w, sid: int, today: date, *, origin: str) -> str | None:
    """The session's newest act when it is a `named` one (`mcp_server.assistant_edit`), taken back, inside the caller's guarded
    write: every row it put that still carries it (its revision, origin `assistant`: a row written again since, by the model's
    focus_edit say, is no longer the call's and stays) deleted in one tray write, only while no hand pressed since (a tap on
    the page, an Apply on the screen: the newest act is then his); the record cleared in that write whatever happens, so it is
    taken back once. Answers Factotum's one sentence for exactly what it took back ("Taken back for <name>: <changes>.", or
    "Taken back the changes to N tasks."), or None (nothing taken back). A row it took out is not put back. The fixed "undo"
    (`_undo_named`) and the model's focus_undo both call it. (V3's fix round: an act stands while its rows do, so the model's
    own focus_edit later in the turn no longer leaves it untakeable.)"""
    la = _last_act(w, sid)
    if not la or la.get("kind") != "named":
        return None
    w.execute("UPDATE aloud_sessions SET last_act_json = NULL WHERE id = ?", (sid,))
    r = w.execute("SELECT presses FROM aloud_sessions WHERE id = ?", (sid,)).fetchone()
    keys = [k for k in la.get("keys") or [] if isinstance(k, str)]
    now = tray.read(w)
    mine = [k for k, _, m in now["entries"] if k in keys and m.get("rev") == la.get("rev") and m.get("origin") == "assistant"]
    if r is None or r[0] != la.get("presses") or not mine:
        return None
    lines, _ = review_mcp.many_lines(w, dict(la, keys=mine, backs={}), today)    # what it takes back, read before the rows go
    tray.write(w, [{"del": k} for k in mine], origin)
    note_named(w, sid, {"tasks": la.get("tasks"), "keys": [], "dels": mine})
    if len(lines) == 1:
        return SAID["undone"].format(name=lines[0][0], what=review_mcp._fit_parts(lines[0][1], review_mcp.MANY_ONE_CAP))
    if len(lines) > 1:
        return review_mcp.SAID["many_undone"].format(n=spoken.count_words(len(lines)))
    return SAID["undone"].format(name=spoken.T["this_task"], what=review_mcp.SAID["s_other"])


def changed_since(conn, task_id, batch_id) -> bool:
    """A batch not undone, after `batch_id`, wrote a field of the task: the owner (or anything) changed it since it was made.
    The undo of a create drops the task whatever its fields hold (`batches.undo`), so "undo" asks this first and leaves a
    task changed since (Planner's call 20: it says so, and the screen's History undoes it). A record, a tag or a plan
    (`batches.NOT_CHANGES`, held equal to this list by a test) is no change to the task."""
    return conn.execute("SELECT 1 FROM changes c JOIN batches b ON b.id = c.batch_id WHERE c.task_id = ? AND c.batch_id > ? "
                        "AND b.undone_at IS NULL AND c.field NOT IN ('time', 'answer', 'tags', 'planned') LIMIT 1", (task_id, batch_id)).fetchone() is not None


def card_changed(conn, card: dict | None) -> bool:
    """An accepted card whose task (`source_key` card:<id>) was changed since the accept (`changed_since`): its undo would drop
    a task the owner edited, so neither the voice nor the card's undo route takes it back (History does, on the screen)."""
    if not card or card.get("state") != "accepted" or type(card.get("batch_id")) is not int:
        return False
    r = conn.execute("SELECT id FROM tasks WHERE source_key = ?", (f"card:{card['id']}",)).fetchone()
    return r is not None and changed_since(conn, r[0], card["batch_id"])


def _undo_act(T: _T, kind: str) -> None:
    """"Undo" of a `batch` act (a task added by voice: `batches.undo`, which drops it) or a `card` act (`cards.undo_decision`:
    a discarded card waits again, an accepted card's task is dropped and the card waits again), in one write that needs no
    focus. The record is cleared in that write whatever happens, so the act is taken back once. Nothing is taken back, and
    "nothing to undo" is said, when a hand pressed since the act (the newest act is then the tap's: Undo on the screen), when
    the act was undone already (History's undo), or when the card moved on; "changed since" when the task was changed since
    it was made (kept)."""
    out = T.out
    with T.write(front=None, any_focus=True) as w:
        la = _last_act(w, T.sid)
        if not la or la.get("kind") != kind:
            out.reply = [SAID["nothing_to_undo"]]
            return
        w.execute("UPDATE aloud_sessions SET last_act_json = NULL WHERE id = ?", (T.sid,))
        r = w.execute("SELECT presses FROM aloud_sessions WHERE id = ?", (T.sid,)).fetchone()
        if r is None or r[0] != la.get("presses"):
            out.reply = [SAID["nothing_to_undo"]]          # a hand acted since: the newest act is the tap's
            return
        name = la.get("name") or spoken.T["this_task"]
        if kind == "batch":
            b = w.execute("SELECT undone_at FROM batches WHERE id = ?", (la.get("batch_id"),)).fetchone() if type(la.get("batch_id")) is int else None
            if b is None or b[0]:
                out.reply = [SAID["nothing_to_undo"]]      # undone already, on the screen
                return
            if changed_since(w, la.get("task_id"), la["batch_id"]):
                out.reply = [SAID["undo_changed"]]
                return
            res = batches.undo(w, la["batch_id"])          # commits the record's clearing with it
            out.reply = [SAID["add_undone"].format(name=name) if res.get("undone") and not res.get("already") else SAID["undo_changed"]]
            out.wrote = bool(res.get("undone"))
            return
        out.card = True
        c = cards.get(w, la.get("card_id")) if type(la.get("card_id")) is int else None
        if c is None:
            out.reply = [SAID["nothing_to_undo"]]
            return
        if card_changed(w, c):
            out.reply = [SAID["undo_changed"]]
            return
        try:
            res = cards.undo_decision(w, c["id"], rev=la.get("rev"))     # commits the record's clearing with it
        except (cards.Stale, cards.NoCard):
            out.reply = [SAID["nothing_to_undo"]]
            return
        if res["status"] != "undone":
            out.reply = [SAID["undo_changed"]]
        elif la.get("decision") in ("discard", "keep"):     # a kept finding waits again (stage 4)
            out.reply = [SAID["card_back"]]
        else:
            out.reply = [SAID["add_undone"].format(name=name)]


# --- references ------------------------------------------------------------------------------------------------------

def _say_line(T: _T, task_id) -> None:
    line = views.say_task(T.reader, T.cfg, task_id, today=T.today)
    T.out.reply = [line["say"]] if line["say"] else []
    T.out.others = T.out.others or bool(line["from_others"])


def _working(T: _T) -> tuple[int | None, list[str]]:
    """The working list's id and its keys in their stored order (`walk.snapshot`'s order), or (None, [])."""
    r = T.reader.execute("SELECT list_walk_id FROM aloud_sessions WHERE id = ?", (T.sid,)).fetchone()
    if r is None or r[0] is None:
        return None, []
    ks = [x[0] for x in T.reader.execute("SELECT key FROM walk_items WHERE walk_id = ? ORDER BY pos, key", (r[0],))]
    return r[0], ks


def _place(T: _T, n: int) -> dict:
    """"The n-th one": `focus.goto` in a write guarded as needing no focus (a place is the list's, not the focus's), a
    typed turn counting the new focus heard; the answer said: its line, or the design's sentence for a place closed or
    merged since (the focus not moved onto it), or "Which one?" for no such place. Answers goto's own answer."""
    out = T.out
    with T.write(front=None) as w:
        g = focus.goto(w, T.cfg, T.today, T.sid, n, by="aloud")
        if g["status"] == "ok" and T.by == "typed":
            c = focus.current(w, T.cfg, T.today, T.sid)
            if c is not None:
                focus.heard(w, T.sid, c["token"], keys=[c["key"]])
    nth = dates.ordinal_words(n)
    if g["status"] == "ok":
        _say_line(T, walk._task_id(g["key"]))
    elif g["status"] == "merged":
        into = views._rows_now(T.reader, T.cfg, [g["into"]]).get(g["into"])
        out.reply = [SAID["merged_into"].format(nth=nth, name=_name(into))]
        out.others = True
    elif g["status"] == "closed":
        out.reply = [SAID["closed_since"].format(nth=nth, name=_name({"name": g["name"]})) if g["name"] else SAID["gone_place"].format(nth=nth)]
        out.others = out.others or bool(g["name"])
    else:
        out.reply = [SAID["which"]]
    return g


def _page(T: _T, start: int) -> None:
    """A page of the working list (`views.say_page`); a typed turn marks the keys said as read (`walk.mark_read`)."""
    wid, _ = _working(T)
    snap = walk.snapshot(T.reader, T.cfg, T.today, wid)
    page = views.say_page(T.reader, T.cfg, snap, start=start, today=T.today)
    if T.by == "typed" and page["keys_said"]:
        with T.write(front=None) as w:
            walk.mark_read(w, wid, page["keys_said"])
    T.out.reply = [page["say"]]
    T.out.others = T.out.others or bool(page["from_others"])
    # Task 10, item 5c: every page said carries its walk's token (focus.token of the walk as read for this page), so the
    # page's heard report for page two names what it heard; the heard route marks its keys read on that walk.
    T.out.list = {"walk_id": wid, "keys_said": page["keys_said"], "next_start": page["next_start"], "token": focus.token(snap)}


def _ref(T: _T, m, loose: bool) -> None:
    out = T.out
    out.set("matched", m.what)
    if m.what in ("nth", "next", "before"):
        wid, keys = _working(T)
        if m.what == "nth":
            n = len(keys) if m.nth == -1 else m.nth
        else:
            k = T.cur["key"] if T.cur is not None else None
            if k not in keys:
                out.reply = [SAID["which"]]
                return
            n = keys.index(k) + 1 + (1 if m.what == "next" else -1)
        if not 1 <= n <= max(len(keys), 1) or wid is None:
            out.reply = [SAID["which"]]
            return
        _place(T, n)
    elif m.what in ("that", "which"):
        if T.cur is None:
            out.reply = [SAID["where_none"]]
        else:
            _say_line(T, T.cur["task_id"])
    elif m.what == "number":
        tid = T.cur["task_id"] if T.cur is not None else None
        out.reply = [spoken.T["number_task"].format(n=spoken.number_words(tid))] if type(tid) is int else [SAID["where_none"]]
    elif m.what == "more":
        wid, keys = _working(T)
        snap = walk.snapshot(T.reader, T.cfg, T.today, wid) if wid is not None else None
        start = max([it["n"] for it in (snap or {}).get("items") or [] if it["read"]], default=0)
        if snap is not None and start < len(keys):
            _page(T, start)                                  # the next page, from the furthest row he heard
        elif snap is not None:
            out.reply = [spoken.T["v_no_more"]]              # design §5.9: past the end, "There are no more."
        elif T.cur is not None:
            t = get_task(T.reader, T.cur["task_id"]) or {}
            text = spoken.flat(t.get("context"), sentences=2, words=40) if t.get("context") else ""
            out.reply = [text or SAID["no_more_text"]]
            out.others = out.others or bool(text)
        else:
            out.reply = [spoken.T["v_no_more"]]
    elif m.what == "step":
        _step(T)
    elif m.what == "again":
        _page(T, 0)
    elif m.what == "what_about":
        wid, _ = _working(T)
        snap = walk.snapshot(T.reader, T.cfg, T.today, wid)
        v = snap.get("view") or {}
        p = v.get("params") or {}
        words = {k: p[k] for k in ("project", "person", "minutes", "q") if p.get(k) is not None}
        words["window"] = m.window
        _view(T, v.get("view"), words, v.get("shape"))
    else:
        out.reply = [SAID["cannot_yet"]]


# --- stepping through a list (stage 3: design §5.5's Walk rows and "step through them"; Planner's calls 4 to 7) ---------

def _line(T: _T, conn, task_id) -> list[str]:
    """A task's line as the server says it (`views.say_task`), as a reply's sentences; `others` set when it may hold others'
    words."""
    line = views.say_task(conn, T.cfg, task_id, today=T.today)
    T.out.others = T.out.others or bool(line["from_others"])
    return [line["say"]] if line["say"] else []


def _end_words(T: _T, conn) -> list[str]:
    """Past the last of a stepped list: "That's the end of the list.", then, with anything in the tray, what is staged and
    how to apply it."""
    if not tray.read(conn)["entries"]:
        return [SAID["step_end"]]
    return [SAID["step_end"], _staged_words(conn), SAID["apply_hint"]]


def _where_words(T: _T, conn, at: dict, *, came_round: bool = False) -> list[str]:
    """What is said once a stepped list has moved (a Walk row, a decision that moved on): the task now in front's line
    (after "Back to the ones you skipped." when the move came round), the checkpoint's sentence, or the end's words."""
    if at["state"] == "checkpoint":
        return [SAID["checkpoint"].format(N=spoken.view_count(at["looked"]))]
    if at["state"] != "item" or at["key"] is None:
        return _end_words(T, conn)
    return ([SAID["came_round"]] if came_round else []) + _line(T, conn, walk._task_id(at["key"]))


def _step(T: _T) -> None:
    """"Step through them" (Planner's call 4): the working list steps from its first undecided task and becomes current,
    in one guarded write that needs no focus (it is the list's, not the focus's); a typed turn counts the first line heard.
    Said: "{n} to go through." and the first task's line; the end's words when nothing is undecided; with no live
    working list, how to get one."""
    out = T.out
    with T.write(front=None, idle_ok=True) as w:
        try:
            got = focus.step_list(w, T.cfg, T.today, T.sid, by="aloud")
        except (walk.NoWalk, walk.Ended, walk.Stale):
            raise session.Dropped("moved") from None
        if got["status"] == "ok" and T.by == "typed":
            focus.heard(w, T.sid, got["token"], keys=[got["key"]])
        if got["status"] == "none":
            out.reply = [SAID["no_list_step"]]
            return
        if got["status"] == "end":
            out.reply = _end_words(T, w)
            return
        n = got["left"]
        head = SAID["step_start_1"] if n == 1 else SAID["step_start"].format(N=spoken._ncap(n))
        out.reply = [head] + _line(T, w, walk._task_id(got["key"]))


def _walk(T: _T, m, loose: bool) -> None:
    """A Walk row (design §5.5, stage 3): "next", "skip", "keep" (outside Review "keep" is "next": it stages nothing and
    stamps nothing, D15), "back", "keep going". While the working list steps (whatever the current walk: a task tapped
    between does not end it), the list moves from its own cursor (`focus.walk_move`, next marking the task in front passed,
    so it comes round) in one guarded write held to the token the line was said under (a stale place or a press drops the
    turn, nothing moved), and the list is current again; the server says the next line, the checkpoint or the end. Before
    stepping: "next", "skip", "keep" are "the next one" and "back" "the one before" (a place: no pass is marked); "keep
    going" says how to start; with no list at all, how to get one."""
    out = T.out
    out.set("matched", m.what)
    on = focus.stepping_list(T.reader, T.sid)
    if on is None:
        wid, _ = _working(T)
        if wid is None:
            out.reply = [SAID["no_list_step"]]
            return
        if m.what == "continue":
            out.reply = [SAID["not_stepping"]]
            return
        _ref(T, matcher.Ask("ref", "next" if m.what == "next" else "before", words=m.words), loose)
        return
    T.act = "walk"
    with T.write(idle_ok=True) as w:
        try:
            mv = focus.walk_move(w, T.cfg, T.today, T.sid, m.what, by="aloud")
        except (walk.NoWalk, walk.Ended):
            raise session.Dropped("moved") from None
        if mv["status"] == "not_stepping":
            out.reply = [SAID["not_stepping"]]
            return
        if mv["status"] == "moved":
            raise session.Dropped("moved")
        if mv["status"] == "first":
            out.reply = [SAID["at_first"]]
            return
        if mv["status"] == "ok" and T.by == "typed":
            focus.heard(w, T.sid, mv["token"], keys=[mv["key"]])
        out.reply = _where_words(T, w, mv, came_round=mv["came_round"])


# --- views ------------------------------------------------------------------------------------------------------------

_WHATS_ON = re.compile(r"whats on (?:for )?\S")       # the rows "whats on <window>" and "whats on for <window>", as matched


def _view_ask(T: _T, m, loose: bool) -> None:
    """A view asked by a fixed row. "what's on this day" (the row "whats on <window>" or "whats on for <window>" with a screen-day
    word: calendar edit and Talk, 2026-11-28) answers the view `day`, the day's events then its tasks; any other window on those
    rows answers `due`, as before."""
    view = m.view
    if view == "due" and isinstance(m.words, str) and _WHATS_ON.match(m.words) and dates.screen_word(m.window, window=True) == "day":
        view = "day"
    T.out.set("matched", view)
    words = {k: v for k, v in (("window", m.window), ("project", m.project), ("minutes", m.minutes)) if v is not None}
    _view(T, view, words, m.shape)


def _view(T: _T, name, words: dict, shape) -> None:
    """A named view said (design §5.8, §5.9): resolved, run with the tray laid over; with nothing found only its "Nothing …"
    sentence and its left-out clauses are said and nothing is written (the list and the focus stay); else a new list walk
    (`focus.begin_list`, its view stored with its shape) whose first page is said through `views.say_page`, in one
    guarded write; a typed turn counts that page as heard (the list becomes the working list at once)."""
    out, cfg = T.out, T.cfg
    if name not in views.VIEWS:
        out.reply = [SAID["view_problem"]]
        return
    r = views.resolve(T.reader, cfg, name, words, today=T.today, screen=T.screen)
    if r.problem in dates.SCREEN_PROBLEMS:                  # a screen word the screen cannot answer (calendar edit and Talk)
        out.reply = [SAID[r.problem]]
        return
    if r.problem:
        said = spoken.problem_words(name, r.problem)
        if r.candidates and len(r.candidates) >= 2 and r.problem == "which_project":
            q = choice(T.reader, cfg, [{"view": name, "words": dict(words, project=c), "shape": shape} for c in r.candidates[:2]],
                       front=T.front_key)
            out.set("asked", "choice")
            out.question = q
            out.reply = [q["ask"]]
            return
        out.reply = [said or SAID["view_problem"]]
        return
    res = views.run(T.reader, cfg, name, r.params, today=T.today, keep_rows=True)
    if "loose" in r.said:
        res["said"]["loose"] = r.said["loose"]
    if not res["keys"]:
        w = spoken.view_words(res, res["rows"], T.today, res["names"], shape=shape, tz=definitions.owner_zone(cfg))
        out.reply = [w["say"]]
        out.others = bool(w["from_others"])
        return
    stored = {k: v for k, v in res.items() if k not in ("rows", "names")}
    stored["shape"] = shape
    T.act = "view"
    with T.write(front=None) as w:
        b = focus.begin_list(w, cfg, T.today, T.sid, stored, by="aloud")
        if b is None:
            raise session.Dropped("moved")                  # every task of it vanished between the read and the write
        page = views.say_page(w, cfg, walk.snapshot(w, cfg, T.today, b["walk_id"]), start=0, today=T.today)
        if T.by == "typed":
            focus.heard(w, T.sid, b["token"], keys=page["keys_said"])
    out.reply = [page["say"]]
    out.others = bool(page["from_others"])
    out.list = {"walk_id": b["walk_id"], "keys_said": page["keys_said"], "next_start": page["next_start"], "token": b["token"]}


# --- stats by voice (task stats 1v, Task 3): the fixed questions and their follow-ups, free ---------------------------------

# A refusal a fixed row or a follow-up can meet: `compare` (effort compared), `same` (a span compared with itself, 1v fix
# pass); `split` reaches nothing today (every fixed figure takes the project split) and is kept for a figure a later row may add.
STATS_REFUSED = {"split": "st_v_no_split", "compare": "st_v_no_compare", "same": "st_v_same_span"}
# The split a fixed question asks with (1v fix round): "what did I work on" is answered by project, so he hears the
# projects ("Most went to …") before the hours.
FAST_SPLIT = {"effort": "project"}


def stats_plan(conn, db: str, cfg: dict, today: date, sid: int, m) -> tuple | None:
    """A stats row's answer, decided before anything is written: (the ask, `stats_words.answer`'s dict, None) to say and
    store; (None, None, a `spoken.TEMPLATES` key of STATS_REFUSED) for a refusal said and not stored; None when no fixed row
    can answer it (a follow-up with no last ask, any other problem code or refusal), which the caller treats as not matched.
    A fixed question resolves its figure with its span words (`Ask.span`, the slot's or the row's own) and its FAST_SPLIT
    (effort by project); a follow-up builds on
    the session's last ask (`stats_voice.last`). The answer reads on a connection of its own (`stats_voice.answer`)."""
    if m.what in matcher.STATS_FOLLOW.values():
        last = stats_voice.last(conn, sid)
        if last is None:
            return None
        a, problem = stats_voice.follow(cfg, today, last, m.what, m.span)
    else:
        a, problem = stats_voice.resolve(cfg, today, m.what, {"period": m.span} if m.span else None,
                                         split=FAST_SPLIT.get(m.what, "none"))
    if a is None:
        key = STATS_REFUSED.get((problem or {}).get("problem"))
        return (None, None, key) if key else None
    said = stats_voice.answer(cfg, today, a, db)
    if said.get("refused") is not None:
        key = STATS_REFUSED.get(said["refused"])
        return (None, None, key) if key else None
    return a, said, None


def safe_stats_plan(conn, db: str, cfg: dict, today: date, sid: int, m) -> tuple | None:
    """`stats_plan`, an exception from it (the engine, the words) taken as not matched (None) with one stderr line naming its
    type (1v fix pass): in Review mode Review's own "not understood" answer stands, as before this stage."""
    try:
        return stats_plan(conn, db, cfg, today, sid, m)
    except Exception as e:                                    # noqa: BLE001: a stats fault never fails the turn
        print(f"factotum: stats by voice: {type(e).__name__}", file=sys.stderr)
        return None


def _stats(T: _T, a, said: dict | None, refused: str | None) -> None:
    """A stats row's plan said (`stats_plan`): the answer's sentences (`others` when a person's name is among them) after
    ONE guarded write that stores the ask (`stats_voice.store`, by `fast`); or the refusal's sentence, nothing stored. No list,
    no focus moved, no tray row. The write runs only Review's checks (ended, newer, pressed): a stats answer is not about the
    focus, so it is never dropped `moved` (as an add or a card is not)."""
    out = T.out
    out.set("matched", "stats")
    if a is None:
        out.reply = [spoken.TEMPLATES[refused]]
        return
    with T.write(any_focus=True) as w:
        stats_voice.store(w, T.sid, T.seq, "fast", a)
    out.reply, out.others = list(said["say"]), bool(said.get("others"))


def _item_question(conn, cfg: dict, today: date, front) -> str | None:
    """The question of Review's item in front (`front` as `turns.take` reads it), said after a stats answer in Review mode:
    the item's own spoken question when it is undecided, else None (a checkpoint, the end, a decided item)."""
    if not isinstance(front, str) or not front or front in ("end", "empty", "none") or front.startswith("checkpoint:"):
        return None
    e = review_pass.entry(conn, cfg, today, front)
    if e is None or e.get("state") not in review_pass.UNDECIDED:
        return None
    q = (e.get("spoken") or {}).get("question")
    return review_mcp.speakable(q, clips.MAX_CHARS, today) if q else None


def _kinds_said(conn, cfg: dict, today: date, front) -> str | None:
    """"Which kind was it? You can say …" (`review_mcp._which_kind`) for the tag question in front whose item names kinds of
    work, asked for with FOLLOWUP_ASKS in Review mode (1t's fix pass); None when the item in front is no longer one."""
    if not isinstance(front, str) or not front or front in ("end", "empty", "none") or front.startswith("checkpoint:"):
        return None
    e = review_pass.entry(conn, cfg, today, front)
    if e is None or not matcher.kinds_followup((e.get("spoken") or {}).get("options")):
        return None
    return review_mcp._which_kind(e)


# --- changes ----------------------------------------------------------------------------------------------------------

def _payload(T: _T, m) -> tuple[dict | None, str | None]:
    """The change exactly, its values read and checked before anything is written ({what, day, at, project, note}), or
    (None, the sentence refusing it). A day is `dates.resolve_spoken`'s (a Later after today and within a year, a due not
    in the past), a reminder ahead of now and within a year (`review_mcp._remind_at`), a project a configured one, a note
    the words as said (`Ask.said`), refused over the editor's limit (never cut) and asked again when they could not be
    found (never the normalised `rest`). A day said in a screen word ("this day", calendar edit and Talk) is the day selected
    on the turn's screen (`SAID["no_screen_day"]` with none), then checked as a spoken day is (L8)."""
    what = m.what
    p = {"what": what, "day": None, "at": None, "project": None, "note": None}
    day_words = m.day
    if dates.screen_word(m.day) == "day":                    # "this day": the day selected on the calendar, then the row's own checks
        d = dates.screen_day(T.screen)
        if d is None:
            return None, SAID["no_screen_day"]
        day_words = d.isoformat()
    try:
        if what == "later":
            p["day"] = review_mcp.resolve_day(day_words, T.today).isoformat()
        elif what in ("move", "meant"):
            d = review_mcp._due_day(day_words, T.today)
            if d is None:
                return None, SAID["view_problem"]
            p["day"] = d.isoformat()
        elif what == "plan":                                 # the plan by voice: checked on the owner's day, refused in the op's words
            d = dates.resolve_spoken(day_words, T.today)
            if d is None:
                return None, SAID["view_problem"]
            why = plans.problem(d.isoformat(), T.today)
            if why is not None:
                return None, why
            p["day"] = d.isoformat()
        elif what == "remind":
            p["at"] = review_mcp._remind_at(m.at, T.cfg)
        elif what == "project":
            if m.project not in C.project_names(T.cfg):
                return None, review_mcp.SAID["bad_project"]
            p["project"] = m.project
        elif what == "note":
            if not isinstance(m.said, str) or not m.said.strip():
                return None, SAID["note_again"]
            if len(m.said.strip()) > mcp_server.NOTE_MAX:
                return None, SAID["note_long"]
            p["note"] = m.said.strip()
    except mcp_server.ToolError as x:
        return None, str(x)
    return p, None


def _q_words(p: dict, name: str, today: date, close_named: bool) -> str:
    what = CHANGE_WORDS.get(p["what"], p["what"])
    if close_named and what in ("done", "drop"):
        return SAID[f"q_{what}_n"].format(name=name)
    return SAID[f"q_{what}"].format(day=review_mcp.day_said(p["day"], today) if p.get("day") else "",
                                     when=review_mcp._remind_words(p["at"], today) if p.get("at") else "",
                                     project=spoken._project_words(p.get("project")))


CLOSE_OPS = ("done", "drop", "merge")                   # the closes a task's tray row can stage (confirm.CLOSES; a dismissal is a card's)


def _close_rows(conn, tid: int) -> list[str]:
    """The tray keys of a close staged on the task (design §5.5's "a staged close"): a done, a drop, or a merge of it into
    another, whoever staged it."""
    return [k for k, e, m in tray.read(conn)["entries"]
            if e.get("op") in CLOSE_OPS and (e.get("task_id") == tid or m.get("decides") == f"t:{tid}")]


def _staged_close(conn, tid: int) -> bool:
    return bool(_close_rows(conn, tid))


def _plan_barred(conn, tid: int) -> bool:
    """Whether the tray bars a plan on the task, by Task 2's rule (`review_mcp.edit`'s plan block): a done or a drop staged
    under its bare id, or any staged merge of it into another (merged away when applied, its plan would stay on a closed
    record). Read under the guard before a plan is asked, and again in `_stage`'s write, which stays the last word."""
    T_ = {k: e for k, e, _ in tray.read(conn)["entries"]}
    return (T_.get(str(tid)) or {}).get("op") in ("done", "drop") or any(
        e.get("op") == "merge" and e.get("task_id") == tid for e in T_.values())


def _plan_act(conn, la: dict | None, tid: int) -> bool:
    """Whether "I meant <day>" corrects a plan: the session's newest act is a plan's (or a clear's) on this task AND it is still
    the newest thing that touched the tray (its recorded revision is the tray's now, `_undo`'s rule), so a tray write of any
    other origin since (a tap, the model's edit tool, another device) leaves "I meant" a due move, as before, unless that write
    is this session's own plan on the task (`_plan_newest`: the model's edit tool planning it)."""
    return la is not None and la.get("plan") is True and la.get("task_id") == tid and la.get("rev") == tray.rev(conn)


def _plan_newest(conn, tid: int, sid: int) -> bool:
    """Whether "I meant <day>" corrects a plan this session staged by voice outside its own act (the model's edit tool, which
    leaves `last_act_json` as it was): the task's own `<id>:plan` row is the tray's newest write (its revision is the tray's,
    `_undo`'s rule) AND a walk of this session noted that row as its own doing at that very revision (`walk.note_own`, which
    the fast path and the model's `focus_edit` both call), so a plan the page or another session staged is never taken for the
    day he just gave, and anything written to the tray since leaves "I meant" a due move, as before."""
    k = f"{tid}{plans.SUFFIX}"
    now = tray.read(conn)
    rev = next((m.get("rev") for k_, _, m in now["entries"] if k_ == k), None)
    if rev is None or rev != now["rev"]:
        return False
    for (own,) in conn.execute("SELECT own_json FROM walks WHERE session_id = ?", (sid,)):
        for rec in walk._own_of({"own_json": own}).values():
            row = (rec.get("rows") or {}).get(k) if isinstance(rec, dict) and isinstance(rec.get("rows"), dict) else None
            if isinstance(row, list) and len(row) > 0 and row[0] == rev:
                return True
    return False


def _change(T: _T, m, loose: bool) -> None:
    out = T.out
    out.set("matched", m.what)
    if m.nth is not None:
        _compound(T, m)
        return
    if T.cur is None:
        out.reply = [SAID["no_focus"]]
        return
    if T.token is None:
        raise session.Dropped("moved")                       # the line was said with nothing in focus: a focus came since
    tid = T.cur["task_id"]
    if m.what == "meant":                                    # "I meant <day>" right after a plan on this task corrects the plan
        if _plan_act(T.reader, _last_act(T.reader, T.sid), tid) or _plan_newest(T.reader, tid, T.sid):
            m = dataclasses.replace(m, what="plan")
            out.set("matched", "plan")
    if m.what in ("plan", "clear_plan"):
        with T.write() as w:                                 # read under the guard, as keep's: refused in place of the question
            barred = _plan_barred(w, tid)
        if barred:
            out.reply = [review_mcp.SAID["cant_field"].format(field=review_mcp.FIELD_SAID["plan"])]
            return
    if m.what == "keep":
        with T.write() as w:                                 # read under the guard: a focus that moved is `moved`, never another task's
            closing = _staged_close(w, tid)
        if not closing:
            out.set("matched", "keep:nothing")
            out.reply = [SAID["left_as_is"]]
            return
    p, refused = _payload(T, m)
    if p is None:
        out.reply = [refused]
        return
    heard = True if T.by == "typed" else bool(T.cur["heard"])
    verdict = confirm.needs_ask(m.what, T.cur["how"], heard, loose, compound=False)
    if verdict is None:
        try:
            with T.write(change=True, mark_heard=T.by == "typed") as w:
                _stage(T, w, T.cur["key"], p, T.token)
            return
        except session.Dropped as d:
            if d.why != "unheard":
                raise
            verdict = "unheard"                              # heard was taken back meanwhile: read the line and ask
    t = get_task(T.reader, tid) or {}
    with T.write() as w:
        q = _q_words(p, _name(t), T.today, close_named=verdict == "close" and not loose)
        if verdict == "close" and loose:
            ask = turns.SAID["did_you_say"].format(heard=turns._echo(m.words))
        else:
            ask = SAID["ask_change"].format(q=spoken._cap(q))
        _ask_change(T, w, T.cur["key"], T.token, p, ask)
    line = views.say_task(T.reader, T.cfg, tid, today=T.today) if verdict == "unheard" else {"say": "", "from_others": []}
    out.set("asked", m.what)
    out.reply = [x for x in (line["say"], out.question["ask"]) if x]
    out.others = out.others or bool(line["from_others"])


def _compound(T: _T, m) -> None:
    """"Drop the second one" (design §5.5, decision 6, Ruling 12): ALWAYS asked, whatever the change. The focus moves to
    that place (`focus.goto`, in a write that needs no focus), its line is read and the change asked, bound to the NEW focus
    token; a place closed or merged since is said so and nothing is asked."""
    out = T.out
    _, keys = _working(T)
    n = len(keys) if m.nth == -1 else m.nth
    p, refused = _payload(T, m)
    if p is None:
        out.reply = [refused]
        return
    if not 1 <= n <= max(len(keys), 1):
        out.reply = [SAID["which"]]
        return
    with T.write(front=None) as w:
        g = focus.goto(w, T.cfg, T.today, T.sid, n, by="aloud")
        if g["status"] == "ok":
            c = focus.current(w, T.cfg, T.today, T.sid)       # the NEW focus, made by this very write: the question's binding
            t = get_task(w, c["task_id"]) or {}
            if m.what == "keep" and not _staged_close(w, c["task_id"]):
                out.reply = [SAID["left_as_is"]]
                g = dict(g, status="kept")
            elif m.what in ("plan", "clear_plan") and _plan_barred(w, c["task_id"]):
                out.reply = [review_mcp.SAID["cant_field"].format(field=review_mcp.FIELD_SAID["plan"])]
                g = dict(g, status="barred")                  # in place of the question; the focus has moved there, as keep's
            else:
                q = _q_words(p, _name(t), T.today, close_named=False)
                _ask_change(T, w, c["key"], c["token"], p, SAID["ask_change"].format(q=spoken._cap(q)))
    nth = dates.ordinal_words(n)
    if g["status"] == "ok":
        line = views.say_task(T.reader, T.cfg, walk._task_id(g["key"]), today=T.today)
        out.set("asked", m.what)
        out.reply = [x for x in (line["say"], out.question["ask"]) if x]
        out.others = True
    elif g["status"] == "merged":
        into = views._rows_now(T.reader, T.cfg, [g["into"]]).get(g["into"])
        out.reply, out.others = [SAID["merged_into"].format(nth=nth, name=_name(into))], True
    elif g["status"] == "closed":
        out.reply = [SAID["closed_since"].format(nth=nth, name=_name({"name": g["name"]})) if g["name"] else SAID["gone_place"].format(nth=nth)]
    elif g["status"] == "none":
        out.reply = [SAID["which"]]


DECIDE = {"done": "done", "drop": "drop", "later": "later", "pin": "pin", "unpin": "unpin"}


def _stage(T: _T, w, key: str, p: dict, tok: str) -> None:
    """The change `p` on `key` staged inside the caller's guarded write, origin `said`, and read back with the task's name
    read from the database; `last_act_json` (the keys put and the tray's revision after the write) in the same write, for
    "undo". A decision goes through `walk.decide` on the session walk holding the focus (Planner's call 16); a new due date
    and a reminder through `review_decide` (reviews=False); a firm date, a project and a note under the page editor's keys,
    each noted as the walk's own doing in the same write (`walk.note_own`, rows put and rows replaced), so the owner's own
    change never reads "changed since" (Ruling 6).

    A caller (this module, and Task 8's focus tools) passes: `T`, the turn (its `seq`, `sid`, `cfg`, `today`, and `out`,
    whose reply, `last_act` and `wrote` this sets); `w`, a writer inside a write already guarded with `tok` (BEGIN IMMEDIATE,
    the guard; this never begins, commits or rolls back); `key`, the focus key "t:<id>" that token names; `p`, the change
    exactly as `_payload` builds it ({what: one of confirm.CHANGES this table stages, day: ISO or None, at: "YYYY-MM-DDTHH:MM"
    or None, project: a configured name or None, note: the words or None}); `tok`, the focus token (its walk id is the walk
    decided on and noted). Raises session.Dropped("moved") when the walk moved under the write."""
    out, cfg, today = T.out, T.cfg, T.today
    tid = walk._task_id(key)
    t = get_task(w, tid)
    if t is None or t.get("status") != "open":
        out.reply = [SAID["not_open"]]
        return
    what = p["what"]
    wid = int(tok.split(".", 1)[0])                          # the walk the guard just held to this very token
    T_ = {k: e for k, e, _ in tray.read(w)["entries"]}
    keys: list[str] = []
    gone: list[str] = []                                     # rows a staging replaced (review_decide's `removed`)
    words = ""
    advanced = False
    try:
        if what == "keep":
            rows_ = _close_rows(w, tid)
            res = {}
            if any(m.get("decides") == key for _, _, m in tray.read(w)["entries"]):
                res = walk.decide(w, cfg, today, wid, key, "undecide", origin="said", by="aloud")
            rest = [k for k in rows_ if k not in set(res.get("removed") or [])]   # a merge stands beside: taken back too
            if rest:
                tray.write(w, [{"del": k} for k in rest], "said")
                walk.note_own(w, wid, key, (), removed=rest)
            w.execute("UPDATE aloud_sessions SET last_act_json = NULL WHERE id = ?", (T.sid,))
            out.wrote = True
            out.reply = [SAID["kept_back"].format(name=_name(t))]
            return
        if what in DECIDE:
            args = {"until": p["day"]} if what == "later" else None
            res = walk.decide(w, cfg, today, wid, key, DECIDE[what], args=args, origin="said", by="aloud")
            keys = list(res.get("keys") or [])
            advanced = bool(res.get("advanced"))           # a stepping list moved on (Planner's call 7): its next line after the read-back
            words = SAID[f"s_{what}"].format(day=review_mcp.day_said(p["day"], today) if p.get("day") else "")
        elif what in ("move", "meant"):
            res = review_decide.stage(w, cfg, key, "due", {"due": p["day"]}, today, origin="said", reviews=False)
            keys, gone = list(res.get("keys") or []), list(res.get("removed") or [])
            words = SAID["s_move"].format(day=review_mcp.day_said(p["day"], today))
        elif what == "remind":
            res = review_decide.stage(w, cfg, key, "remind", {"fire_at": p["at"]}, today, origin="said", reviews=False)
            keys, gone = list(res.get("keys") or []), list(res.get("removed") or [])
            words = SAID["s_remind"].format(when=review_mcp._remind_words(p["at"], today))
        elif what in ("firm", "not_firm"):
            v = 1 if what == "firm" else 0
            if v and not ((T_.get(f"{tid}:due") or {}).get("fields", {}).get("due") or t.get("due")):
                out.reply = [SAID["hard_needs_due"]]
                return
            k = f"{tid}:edit-hard"
            if review_mcp._ed_norm(t.get("hard")) == review_mcp._ed_norm(v):
                if k in T_:
                    tray.write(w, [{"del": k}], "said")
                    walk.note_own(w, wid, key, (), removed=[k])
                    out.wrote = True
                out.reply = [SAID["same_already"]]
                return
            c = {"task_id": tid, "op": "set", "fields": {"hard": v}}
            tray.write(w, [{"put": k, "entry": dict(c, label=review_decide.set_words(c["fields"]))}], "said")
            keys, words = [k], SAID[f"s_{what}"]
        elif what == "project":
            k = f"{tid}:edit-project"
            if t.get("project") == p["project"]:
                if k in T_:
                    tray.write(w, [{"del": k}], "said")
                    walk.note_own(w, wid, key, (), removed=[k])
                    out.wrote = True
                out.reply = [SAID["same_already"]]
                return
            c = {"task_id": tid, "op": "set", "fields": {"project": p["project"]}}
            tray.write(w, [{"put": k, "entry": dict(c, label=review_decide.set_words(c["fields"]))}], "said")
            keys, words = [k], SAID["s_project"].format(project=spoken._project_words(p["project"]))
        elif what == "note":
            c = {"task_id": tid, "op": "add_note", "fields": {"text": p["note"]}}
            k = review_decide.stage_key(c, f"note-a{tray.rev(w) + 1}")
            tray.write(w, [{"put": k, "entry": dict(c, label=review_decide.change_words(c))}], "said")
            keys, words = [k], SAID["s_note"]
        elif what in ("plan", "clear_plan"):
            # the plan by voice (stage 3): the `plan` op under <id>:plan, BESIDE any decision (it decides nothing), refused for
            # the tasks Task 2's tool refuses (staged done or dropped under the bare id, or merged away by a staged merge)
            if _plan_barred(w, tid):                           # the last word, inside the write (`_change` asked it first)
                out.reply = [review_mcp.SAID["cant_field"].format(field=review_mcp.FIELD_SAID["plan"])]
                return
            k = f"{tid}{plans.SUFFIX}"
            day = p["day"] if what == "plan" else None
            if plans.live_day(w, tid) == day:                 # as the task is: a staged plan is taken out (the editor's rule)
                if k not in T_:
                    out.reply = [SAID["same_already"]]
                    return
                tray.write(w, [{"del": k}], "said")
                walk.note_own(w, wid, key, (), removed=[k])
                out.wrote = True
                name = _name(t)
                # the act records what the tray now holds: no row of its own ("undo" has nothing to take back), still a plan's
                # act at the tray's new revision (so "I meant <day>" right after it plans that day, never a due date)
                out.last_act = {"seq": T.seq, "rev": tray.rev(w), "keys": [], "task_id": tid, "name": name, "what": "",
                                "walk_id": wid, "key": key, "plan": True}
                w.execute("UPDATE aloud_sessions SET last_act_json = ? WHERE id = ?", (json.dumps(out.last_act), T.sid))
                out.reply = [SAID["undone"].format(name=name, what=review_mcp.EDIT_WORDS["back"].format(field=review_mcp.FIELD_SAID["plan"]))]
                out.others = True
                return
            tray.write(w, [{"put": k, "entry": review_mcp.plan_entry(tid, day)}], "said")
            keys = [k]
            words = SAID["s_plan"].format(day=review_mcp.day_said(day, today)) if day else SAID["s_clear_plan"]
        else:
            out.reply = [SAID["cannot_yet"]]
            return
    except (walk.NoWalk, walk.Ended, walk.Stale):
        raise session.Dropped("moved") from None            # the walk moved under the write: rolled back, nothing staged
    except (walk.Refused, walk.Gone) as x:
        out.reply = [_say(str(x)) if str(x) in _walk_words() else SAID["cannot_yet"]]
        return
    if what not in DECIDE:                                   # staged outside walk.decide: the walk's own doing all the same (Ruling 6)
        walk.note_own(w, wid, key, keys, removed=gone)
    out.wrote = bool(keys or gone)
    name = _name(t)
    after = []
    if what in DECIDE and advanced:
        at = focus._where(w, cfg, today, wid)
        if at["state"] == "item" and T.by == "typed":
            focus.heard(w, T.sid, at["token"], keys=[at["key"]])
        after = _where_words(T, w, at)
    out.last_act = {"seq": T.seq, "rev": tray.rev(w), "keys": keys, "task_id": tid, "name": name, "what": words,
                    "walk_id": wid, "key": key}
    if what in ("plan", "clear_plan"):
        out.last_act["plan"] = True                          # only a plan's act: "I meant <day>" after it corrects the plan
    w.execute("UPDATE aloud_sessions SET last_act_json = ? WHERE id = ?", (json.dumps(out.last_act), T.sid))
    out.reply = [SAID["staged"].format(name=name, what=words)] + after
    out.others = True


def _walk_words() -> set[str]:
    """The session walks' fixed refusals (`session_walks.WORDS`): said as they are; any other refusal (it may repeat a
    value) is said as `cannot_yet`."""
    from .. import session_walks
    return set(session_walks.WORDS.values())


# --- adding by voice, the holding place, "what's waiting" (stage 3: design §5.5's Capture, Card and Session rows, §5.7,
# §5.12; Planner's calls 10 to 21) -----------------------------------------------------------------------------------------
# THE RULE: a task is made AT ONCE only from the owner's own heard words (the fast path's dictation after a lead; or, on the
# model path, `add_task` words that are each a run of what he said in that turn, the name written being HIS run,
# `capture.dictated`'s return). Anything a model composed is a CARD (`cards.make`, whose body is an allowlist), which he
# accepts or discards by voice (the card JUST said, and only once heard) or by a tap. A voice add is two short transactions
# (Planner's call 18): the guarded write `by_hand.add` commits (under `by_hand._ADD_LOCK`, taken before SQLite's write lock,
# the API's own order: call 17), then the record of the act and, only if no press was counted since, the focus on the new
# task. "Undo" takes back the newest act (`last_act_json` with its kind).

ADD_ARGS = ("name_words", "day_words", "time_words", "project_words")    # all `add_task` takes: the owner's words, nothing else
ADD_WORD_MAX = 80                                                        # day, time and project words
# an address, a web address or a long digit run in any word argument: no add (a phone number, an account, a link the model read)
_NOT_WORDS = re.compile(r"@|https?:|www\.|\b[a-z0-9-]+\.(?:com|org|net|edu|gov|io|co|uk|ai|dev|app|me)\b|[0-9]{5,}", re.I)


def _key(sid: int, seq: int) -> str:
    """A voice add's key (`by_hand.add`, `source_key` `add:<key>`): a retried turn makes one task (Planner's call 17)."""
    return f"voice-{int(sid)}-{int(seq)}"


def _whole_name(t: dict | None) -> str:
    """A task just added, its WHOLE name as stored (his dictation), for "Added. …" and "Taken back. … is not added.": never
    `spoken.short`'s cut at a comma, a clause word or eight words, which said "for sorting out that first one" for a task named
    "for sorting out that first one, you word it"; no address (`spoken._scrub`), a colon, semicolon or dash said as a comma
    and its commas kept as commas (`spoken._pauses`: a pause, never a cut), no closing full stop; a name that is only a
    number "the task 2"; "a task with no name" when nothing is left."""
    n = spoken._pauses(spoken._scrub((t or {}).get("name"), refs="drop")).rstrip(". ")
    if not n:
        return spoken.T["v_unnamed"]
    return spoken.T["v_task_named"].format(name=n) if spoken._NUMBER_ONLY.fullmatch(n) else n


def _card_name(title) -> str:
    """A card's title (the model's words) as it is said inside “…”: on one line, its own quotation marks taken out, no
    forbidden word (`spoken._quoted`); "a task with no name" when nothing is left."""
    return spoken._quoted(spoken.flat(title or "", words=25)) or spoken.T["v_unnamed"]


def added_words(conn, cfg: dict, today: date, task_id: int, *, quoted: bool = False) -> str:
    """"Added. {name}{fact}. Say undo to take it back." for a task just made, read from the database: its name (the owner's
    dictation, whole as stored: `_whole_name`; `quoted`, an accepted card's title, the model's words: inside “…”), its day
    (", due Friday") and its reminder (", with a reminder tomorrow at 7 PM"), so a day or a time he said is said back."""
    t = get_task(conn, task_id) or {}
    name = f"“{_card_name(t.get('name'))}”" if quoted else _whole_name(t)
    fact = ""
    d = definitions.due_day(t.get("due"), cfg)
    if d is not None:
        fact += spoken.T["v_f_due"].format(day=dates.say_day(d, today))
    r = conn.execute("SELECT fire_at FROM reminders WHERE task_id = ? AND status = 'pending' ORDER BY id DESC LIMIT 1", (task_id,)).fetchone()
    if r is not None and r[0]:
        fact += SAID["f_remind"].format(when=dates.say_day(r[0], today))
    return _say(SAID["added"].format(line=spoken.T["v_line"].format(name=name, fact=fact)))


def card_words(card: dict, say: str | None = None) -> str:
    """The sentence a card is said in: "I've put that on a card. “{name}”." when the model made it this turn (`carded`), "A
    card is waiting. “{name}”." when "what's waiting" reads it (`waiting`). Its name is others' words: the caller marks
    the reply so."""
    return _say(SAID["waiting_one" if say == "waiting" else "carded"].format(name=_card_name(card.get("title"))))


def _card_said(conn, sid: int) -> dict | None:
    r = conn.execute("SELECT card_said_json FROM aloud_sessions WHERE id = ?", (sid,)).fetchone()
    try:
        v = json.loads(r[0]) if r is not None and r[0] else None
    except ValueError:
        return None
    return v if isinstance(v, dict) and type(v.get("id")) is int else None


def said_card(w, sid: int, seq: int, card_id: int, say: str, *, typed: bool = False) -> None:
    """The card just said (`card_said_json` {id, seq, say}), stamped said; a typed turn's card counts as heard at once (the
    page shows it in front of him). Inside the caller's write."""
    w.execute("UPDATE aloud_sessions SET card_said_json = ? WHERE id = ?",
              (json.dumps({"id": int(card_id), "seq": int(seq), "say": say}), sid))
    cards.mark_said(w, card_id)
    if typed:
        cards.mark_heard(w, card_id)


def _act(w, sid: int, act: dict) -> None:
    """The session's newest act (`last_act_json`), with the presses counted now: a hand after it makes "undo" the tap's."""
    r = w.execute("SELECT presses FROM aloud_sessions WHERE id = ?", (sid,)).fetchone()
    w.execute("UPDATE aloud_sessions SET last_act_json = ? WHERE id = ?", (json.dumps(dict(act, presses=r[0] if r else None)), sid))


def after_add(writer, cfg: dict, today: date, sid: int, seq: int, presses: int, res: dict, *, by: str, claude: bool = False) -> bool:
    """The second short write of a voice add (Planner's call 18), on a writer of its own: the act recorded (kind `batch`, for
    "undo"; a retry that found the task made already records nothing new) and, only while the session is live, the turn is
    still its newest (`turn_seq`, or `claude_seq` for the model's add) and no press was counted since the add (`presses`),
    the new task brought into focus (`focus.open_one`, how "added"); a typed turn's focus counts as heard. True when the
    focus moved. A press in between leaves the task made, the act recorded and the focus where the tap put it. `writer`
    opens a connection of the caller's own (never the API's shared one)."""
    tid = res["task_id"]
    w = writer()
    try:
        begin_write(w)
        col = "claude_seq" if claude else "turn_seq"
        r = w.execute(f"SELECT presses, {col}, ended_at FROM aloud_sessions WHERE id = ?", (sid,)).fetchone()
        moved = False
        if r is not None:
            if not res.get("already") and type(res.get("batch_id")) is int:
                _act(w, sid, {"kind": "batch", "batch_id": res["batch_id"], "task_id": tid, "name": _whole_name(get_task(w, tid)), "seq": seq})
            if r[2] is None and r[0] == presses and r[1] == seq:
                o = focus.open_one(w, cfg, today, sid, tid, how="added", by="aloud")
                moved = o["status"] == "ok"
                if moved and by == "typed":
                    focus.heard(w, sid, o["token"], keys=[o["key"]])
        w.commit()
        return moved
    except BaseException:
        with contextlib.suppress(Exception):
            w.rollback()
        raise
    finally:
        with contextlib.suppress(Exception):
            w.close()


def _capture(T: _T, m, loose: bool) -> None:
    """A Capture row ("add a task to call the dentist by Thursday", "remind me to take the bins out at seven"): what he said
    after the lead, as given (`Ask.said`, never the normalised `rest`), read by `capture.parse` (a trailing day is the due,
    a trailing time the reminder, the rest his name for it), made at once by `by_hand.add` (one `ui` batch, Source Manual,
    its reminder in the create, cause {by: said, session}) in a write that needs no focus, then `after_add`. Said: "Added."
    with his name and the day and time taken; "remind me to" with no time says there is no reminder, and a time that has
    passed says so."""
    out = T.out
    said = m.said.strip() if isinstance(m.said, str) else ""
    if not said:
        out.set("matched", "add_empty")
        out.reply = [SAID["add_empty"]]
        return
    c = capture.parse(said, lead=m.what, today=T.today, now=review_mcp._local_now(T.cfg))
    if c in ("empty", "long"):
        out.set("matched", f"add_{c}")
        out.reply = [SAID[f"add_{c}"]]
        return
    fields, rems = capture.fields_of(c)
    out.set("matched", "added")
    T.act = "add"
    try:
        with by_hand._ADD_LOCK:                            # before SQLite's write lock, as the API's /api/add takes it
            with T.write(front=None, any_focus=True) as w:
                res = by_hand.add(w, T.cfg, fields=fields, key=_key(T.sid, T.seq), today=T.today, reminders=rems or None,
                                  cause={"by": "said", "session": T.sid})
    except ValueError:
        out.set("matched", "add_failed")
        out.reply = [SAID["add_failed"]]
        return
    after_add(lambda: connect(T.db), T.cfg, T.today, T.sid, T.seq, T.presses, res, by=T.by)
    out.wrote = True
    tail = [SAID["time_passed"]] if c.time_said and not c.fire_at else [SAID["no_reminder"]] if m.what == "remind me to" and not c.time_said else []
    out.reply = [added_words(T.reader, T.cfg, T.today, res["task_id"])] + tail


def _waiting(T: _T) -> None:
    """"What's waiting": the cards that wait, one at a time (design §5.5): the oldest not yet heard (else the oldest) said in
    "A card is waiting. “{name}”. Say accept to add it, or discard." (a finding, stage 4: as at a gap, `outside.say_card`,
    the hint the first time the session says a finding), how many more after it, and that card becomes the one just said (a
    typed turn's heard at once). "Nothing is waiting." with none."""
    out = T.out
    ws = cards.waiting(T.reader, kinds=("task", "finding"), limit=200)
    if not ws:
        out.reply = [SAID["nothing_waiting"]]
        return
    first = next((c for c in ws if c.get("heard_at") is None), ws[0])
    with T.write(front=None, any_focus=True) as w:
        c = cards.get(w, first["id"])
        if c is None or c["state"] != "waiting":
            out.reply = [SAID["nothing_waiting"]]
            return
        hint = c["kind"] == "finding" and not cards.said_finding(w, T.sid)
        said_card(w, T.sid, T.seq, c["id"], "waiting", typed=T.by == "typed")
    n = len(ws) - 1
    more = [SAID["waiting_more_1"]] if n == 1 else [SAID["waiting_more"].format(N=spoken._ncap(n))] if n > 1 else []
    said = outside.say_card(T.reader, T.cfg, c, hint=hint) if c["kind"] == "finding" else [card_words(c, "waiting")]
    out.reply = said + more
    out.others = out.card = True


def _card(T: _T, m, loose: bool) -> None:
    """"Accept" or "discard" (design §5.12; Planner's call 15), on the card JUST said and no other, and only once it was HEARD
    (`heard_at`: the holding page's report, or this typed turn, which marks it in the same write); before that its sentence is
    said again and nothing changes. In one write that needs no focus (a press since the turn opened drops it): `cards.accept`
    (one batch, `applied_by` said; it commits) or `cards.discard`, then the act recorded (kind `card`) for "undo"."""
    out = T.out
    if m.what == "note":
        _note(T, m)
        return
    out.set("matched", m.what)
    out.card = out.others = True
    got = None
    try:
        with T.write(front=None, any_focus=True) as w:
            said = _card_said(w, T.sid)
            c = cards.get(w, said["id"]) if said else None
            if c is None or c["state"] != "waiting":
                out.card = False
                out.reply = [SAID["card_gone"]]
                return
            if T.by == "typed":
                cards.mark_heard(w, c["id"])
                c = cards.get(w, c["id"])
            if c["heard_at"] is None:
                out.set("matched", "card_again")
                said_card(w, T.sid, T.seq, c["id"], said.get("say") or "carded")     # said again this turn: its clips are tagged
                out.reply = outside.say_card(w, T.cfg, c, hint=False) if c["kind"] == "finding" else [card_words(c, said.get("say"))]
                return
            name = f"“{_card_name(c['title'])}”"
            if m.what == "discard":
                d = cards.discard(w, c["id"], how="said", rev=c["rev"])
                _act(w, T.sid, {"kind": "card", "card_id": c["id"], "rev": d["rev"], "decision": "discard", "name": name, "seq": T.seq})
                out.reply = [SAID["discarded"]]
                return
            got = cards.accept(w, T.cfg, c["id"], how="said", rev=c["rev"], today=T.today, session_id=T.sid,
                               now=review_mcp._local_now(T.cfg))      # one batch; it commits (a finding: kept, no batch)
            if got["status"] == "kept":
                begin_write(w)
                _act(w, T.sid, {"kind": "card", "card_id": c["id"], "rev": got["card"]["rev"], "decision": "keep", "name": name, "seq": T.seq})
                out.reply = [outside.SAID["kept"]]
                return
            begin_write(w)
            _act(w, T.sid, {"kind": "card", "card_id": c["id"], "rev": got["card"]["rev"], "decision": "accept",
                            "batch_id": got["batch_id"], "task_id": got["task_id"], "name": name, "seq": T.seq})
    except (cards.Stale, cards.NoCard):
        out.reply = [SAID["card_gone"]]
        return
    except ValueError:
        out.reply = [SAID["add_failed"]]
        return
    out.wrote = True
    out.reply = [added_words(T.reader, T.cfg, T.today, got["task_id"], quoted=True)] + \
        ([cards.WORDS["reminder_not_set"]] if got.get("reminder_not_set") else [])


# --- a finding added to a task as a note (stage 4, design §5.11, §6.1 B7, §6.2 W9; Planner's calls 13, 14, 17) -------------

def _finding_just(conn, sid: int) -> bool:
    """The session's card just said is a waiting finding."""
    cid = cards.last_named(conn, sid)
    c = cards.get(conn, cid) if cid is not None else None
    return c is not None and c["kind"] == "finding"


def _note_act(T: _T, w, res: dict) -> None:
    """A note staged by his word: the turn's act for "undo" (`last_act_json`, a tray act: the key put and the tray's revision
    after the write), noted as the walk's own doing when the task is the focus (Ruling 6), inside the note's write."""
    cur = focus.current(w, T.cfg, T.today, T.sid)
    t = get_task(w, res["task_id"])
    act = {"seq": T.seq, "rev": tray.rev(w), "keys": [res["key"]], "task_id": res["task_id"], "name": _name(t), "what": SAID["s_note"]}
    if cur is not None and cur["task_id"] == res["task_id"]:
        walk.note_own(w, cur["walk_id"], cur["key"], [res["key"]])
        act.update(walk_id=cur["walk_id"], key=cur["key"])
    T.out.last_act = act
    w.execute("UPDATE aloud_sessions SET last_act_json = ? WHERE id = ?", (json.dumps(act), T.sid))


def _note(T: _T, m) -> None:
    """"Add that to the task" (target asked: the LOOKUP's task) or "add it to this one" (target focus), on the finding the
    session said (`cards.last_finding`), in one write that needs no focus (a press since the turn opened drops it):
    `outside.stage_note`, origin `said`. Staged at once only when the task counts as read out (Planner's call 13: the
    finding's announcement heard to the end and nothing named since, or the focus heard; a typed turn counts the card or
    the focus on the screen as heard); otherwise the task's line is said and the note asked (Yes or no). Never any op but
    `add_note`; "undo" takes the staged note back."""
    out = T.out
    out.set("matched", "note")
    out.card = out.others = True
    with T.write(front=None, any_focus=True, mark_heard=T.by == "typed") as w:
        cid = cards.last_finding(w, T.sid)
        if cid is None:
            out.reply = [SAID["card_gone"]]
            return
        if T.by == "typed" and cards.last_named(w, T.sid) == cid:
            cards.mark_heard(w, cid)                       # the card on the screen in front of him: heard, as a typed accept
        res = outside.stage_note(w, T.cfg, T.today, session_id=T.sid, card_id=cid, target=m.target, origin="said", seq=T.seq)
        if res["status"] == "staged":
            _note_act(T, w, res)
            out.wrote = True
    out.reply = list(res["say"])
    if res["status"] == "asking":
        out.question = res["question"]
    elif res["status"] == "refused":
        out.set("matched", "note:nothing")


def _note_answer(T: _T, q: dict, m, norm: str, low: float) -> None:
    """The answer to "Add the finding to {name} as a note? Yes or no.": a plain yes heard clearly (`turns._sure_yes`; typed
    and tapped yes words count) stages the note the question names (`outside.note_yes`, its token taken once, origin
    `said`); a faint yes asks again; a no leaves it as it is."""
    out = T.out
    if m.what == "yes" and not turns._sure_yes(T.by, norm, T.heard, low):
        out.set("asked", "again")
        out.question = session.KEEP
        out.again = {"seq": q["seq"], "ask": q.get("ask"), "kind": "note"}
        out.reply = [q.get("ask")]
        return
    out.question = None
    if m.what == "no":
        out.set("answered", "no")
        out.reply = [SAID["left_as_is"]]
        return
    out.set("answered", "note")
    out.card = out.others = True
    try:
        with T.write(front=None, any_focus=True) as w:
            res = outside.note_yes(w, T.cfg, T.today, session_id=T.sid, q=q, origin="said")
            if res["status"] == "staged":
                _note_act(T, w, res)
                out.wrote = True
    except outside.Stale:
        out.set("dropped", "lapsed")
        out.reply = [SAID["lapsed"]]
        return
    out.reply = list(res["say"])


def can_do_more(conn, cfg: dict) -> list[str]:
    """What "what can I say" adds in Assist mode (stage 4): "I can also look things up on the web." while web lookups are on,
    "I can also write a prompt for Claude Code." while hand-offs are on (stage 5), and "I can also read {labels}." naming each
    of his sources whose tools are offered now (`sources`), each only when on."""
    from .. import sources
    from .. import handoff
    out = []
    if C.value(cfg, "assistant.web.enabled") is True:
        out.append(SAID["can_do_web"])
    if C.value(cfg, "handoff.enabled") is True:          # stage 5: a prompt for Claude Code (only his tap sends it)
        out.append(handoff.SAID["can_do"])
    try:
        labels = sorted({e["label"] for e in sources._offered(conn, cfg).values()})
    except Exception:                                    # noqa: BLE001: no sources named, never no answer
        labels = []
    if labels:
        out.append(SAID["can_do_read"].format(name=", ".join(labels[:-1]) + " and " + labels[-1] if len(labels) > 1 else labels[0]))
    return [_say(x) for x in out]


@contextlib.contextmanager
def _model_write(ctx):
    """The model's add in one transaction on the context's writer: BEGIN IMMEDIATE, then the aloud guard (`ctx.guard`: the
    process's nonce, the open Claude turn, the session live, no newer turn, no press since the turn opened); an add is about
    no task in focus, so the guard's `moved` alone (the focus or the mode is not what the turn opened on) does not refuse
    it, as the fast path's `any_focus`, unless this turn asked the owner something (Ruling 17: then nothing more is
    written). A rollback on any error, the connection closed whatever happens."""
    w = ctx.writer()
    try:
        begin_write(w)
        try:
            ctx.guard(w)
        except session.Dropped as d:
            if d.why != "moved":
                raise
            t = session.claude_turn(w, ctx.session_id)
            if t is None:
                raise session.Dropped("closed") from None
            if session._asked_this_turn(w, ctx.session_id, t["seq"]):
                raise session.Dropped("asking") from None
        yield w
        w.commit()
    except BaseException:
        with contextlib.suppress(Exception):
            w.rollback()
        raise
    finally:
        with contextlib.suppress(Exception):
            w.close()


def model_add(ctx, args: dict) -> dict:
    """The model's `add_task` (design §5.6, §5.7; Planner's calls 10, 12, 13; Review Focus 2): four WORD arguments and nothing
    else. Refused (a ToolError, nothing written) for any other key, a name of no words or over capture.NAME_MAX, a word
    argument over ADD_WORD_MAX, an address, a web address or a run of five digits in any of them, a day that cannot be read,
    a session for Review only or in Review mode, a second add in one Claude turn. Inside one write behind the aloud guard,
    under `by_hand._ADD_LOCK`: when EVERY word it passed is a run of what the owner said in that turn (`capture.dictated`
    on `aloud_turns.heard` of the open turn, read inside the write), the task is made at once as the fast path makes it,
    named by HIS run (never the model's string), then `after_add`; otherwise (a word he did not say, or his negation right before
    the name's run: `capture.negated_before`) it is a card (`cards.make`, kind task, made by
    the assistant, its body only these four words' reading) and the card just said. Never an evidence row. Answers
    {status: made | card, ref: "t:<id>" | None, card: "c:<id>" (a card), reminder: set | none | passed | unread, say}; the
    guard is `_model_write`'s. The server says "Added." or "I've put that on a card." the moment the answer is read, and nothing of the model's after it."""
    MS = mcp_server.ASSISTANT_SAID
    Err = mcp_server.ToolError
    if not isinstance(args, dict) or set(args) - set(ADD_ARGS):
        raise Err(MS["add_words"])
    name_w = args.get("name_words")
    if not isinstance(name_w, str) or not name_w.strip() or len(name_w) > capture.NAME_MAX:
        raise Err(MS["add_words"])
    given = {}
    for k in ADD_ARGS[1:]:
        v = args.get(k)
        if v is None:
            continue
        if not isinstance(v, str) or not v.strip() or len(v) > ADD_WORD_MAX:
            raise Err(MS["add_words"])
        given[k] = v.strip()
    if any(_NOT_WORDS.search(v) for v in (name_w, *given.values())):
        raise Err(MS["add_words"])
    s = mcp_server._assist_row(ctx)
    if s is None or not s["assist_ok"]:
        raise Err(MS["review_only"])
    if s["mode"] != "assist":
        raise Err(MS["add_review"])
    cfg, today = ctx.cfg, review_mcp._today(ctx)
    now = review_mcp._local_now(cfg)
    due = None
    if "day_words" in given:
        due = capture._day([x for _, _, x in capture._words(given["day_words"])], today)
        if due is None:
            raise Err(MS["add_day"])
    fire, rem = None, "none"
    if "time_words" in given:
        text = " ".join(x for _, _, x in capture._words(given["time_words"]))
        text = text[3:] if text.startswith("at ") else text
        fire = capture._fire(text, due, today, now) if matcher.clock(text) is not None else None
        rem = "set" if fire else "passed" if matcher.clock(text) is not None else "unread"
    project = None
    if "project_words" in given:
        pk, projects = matcher.project_key(given["project_words"]), mstate.projects_of(cfg)
        project = projects.get(pk) or (projects.get(pk[4:]) if pk.startswith("the ") else None)
    sid = ctx.session_id
    with by_hand._ADD_LOCK:
        with _model_write(ctx) as w:                      # the aloud guard first: a press, a newer turn, an old process: nothing
            t = session.claude_turn(w, sid)
            if t is None:
                raise session.Dropped("closed")
            seq = t["seq"]
            if w.execute("SELECT 1 FROM tasks WHERE source_key = ?", (f"add:{_key(sid, seq)}",)).fetchone() or \
                    w.execute("SELECT 1 FROM cards WHERE session_id = ? AND turn_seq = ?", (sid, seq)).fetchone():
                raise Err(MS["one_add"])
            if named_of(w, sid, seq) is not None:          # calendar edit and Talk (V3's fix round): a turn that staged changes on
                raise Err(MS["add_after_edit"])            # named tasks adds nothing, so the call keeps its read-back and "undo"
            h = w.execute("SELECT heard FROM aloud_turns WHERE session_id = ? AND seq = ?", (sid, seq)).fetchone()
            heard = h[0] if h is not None else None
            name = capture.dictated(name_w, heard)
            if name is not None and not capture.negated_before(name_w, heard) and \
                    all(capture.dictated(v, heard) is not None for v in given.values()):
                fields = {"name": name, **({"due": due.isoformat()} if due else {}), **({"project": project} if project else {})}
                res = by_hand.add(w, cfg, fields=fields, key=_key(sid, seq), today=today,
                                  reminders=[{"fire_at": fire}] if fire else None, cause={"by": "said", "session": sid})
                made = True
            else:
                body = {"name": name_w, **({"due": due.isoformat()} if due else {}), **({"project": project} if project else {}),
                        **({"reminders": [{"fire_at": fire}]} if fire else {})}
                cid = cards.make(w, "task", title=name_w, body=body, made_by="assistant", cfg=cfg, session_id=sid, turn_seq=seq, now=now)
                said_card(w, sid, seq, cid, "carded")
                made = False
    if made:
        after_add(ctx.writer, cfg, today, sid, seq, t["presses"], res, by="aloud", claude=True)
        return {"status": "made", "ref": f"t:{res['task_id']}", "reminder": rem, "say": MS["made"]}
    return {"status": "card", "ref": None, "card": f"c:{cid}", "reminder": rem, "say": MS["carded"]}


# --- the record -------------------------------------------------------------------------------------------------------

def _record(T: _T, act_ms: int) -> None:
    """The turn's row (`session.close_turn`: how, what, heard, the question set, cleared or left), its focus key on the row
    (`aloud_turns.front`: Planner's call 7), what it said, the session's `misses` (+1 for a miss, 0 for anything understood,
    left for noise and a dropped turn), and the exchange in the session's thread (`convo.record`), on a writer of its own.
    A question that cannot be stored (a press came, or a newer turn) turns the outcome into dropped / pressed: nothing
    said, nothing asked."""
    out = T.out
    if out.how in ("matched", "answered") and out.what in confirm.CHANGES and not out.wrote:
        out.what = f"{out.what}:nothing"                     # understood, but no row written (asked, refused, as it was)
    w = connect(T.db)
    try:
        kw = dict(heard=out.heard or None, act_ms=act_ms)
        if T.heard is not None:
            kw.update(logprob=T.heard.logprob, speech_ms=T.heard.speech_ms, hear_ms=T.heard.ms)
        stored = session.close_turn(w, T.sid, T.seq, how=out.how, what=out.what, question=out.question, presses=T.presses, **kw)
        if out.late_q is not None:
            session._drop_token(w, out.late_q.get("token"))
        if not stored:
            session.close_turn(w, T.sid, T.seq, how="dropped", what="pressed")
            out.set("dropped", "pressed")
            out.reply, out.question = [], session.KEEP
            out.sentence = out.replay = out.others = False
            out.list = None
        elif out.question is None and out.pending is not None:
            r = w.execute("SELECT turn_seq, question_json FROM aloud_sessions WHERE id = ?", (T.sid,)).fetchone()
            if r is not None and r[0] == T.seq and r[1] is None:
                session._drop_token(w, out.pending.get("token"))
        cur = focus.current(w, T.cfg, T.today, T.sid)
        about = cur["key"] if cur is not None else (T.front_key or None)
        said = turns._said_text(out.reply) if not out.sentence else ""
        w.execute("UPDATE aloud_turns SET front = ?, said = ?, said_others = ? WHERE session_id = ? AND seq = ?",
                  (about, said or None, 1 if out.others else 0, T.sid, T.seq))
        r = w.execute("SELECT turn_seq FROM aloud_sessions WHERE id = ?", (T.sid,)).fetchone()
        newest = r is not None and r[0] == T.seq
        if newest and out.how not in ("noise", "dropped") and not out.sentence and out.what != "unsure" and not out.keep_misses:
            w.execute("UPDATE aloud_sessions SET misses = ? WHERE id = ?", (out.miss or 0, T.sid))
        if newest and out.how not in ("noise", "dropped") and not out.card and not (out.sentence and _finding_just(w, T.sid)):
            # anything said after a card (stage 3) clears it; a sentence handed to the model keeps a finding just said
            # (stage 4): the model's message carries it as data, for `finding_note`
            w.execute("UPDATE aloud_sessions SET card_said_json = NULL WHERE id = ? AND card_said_json IS NOT NULL", (T.sid,))
        if out.how not in ("noise",) and out.heard and not out.sentence:
            convo.record(w, T.sid, T.seq, heard=out.heard, said=said, by=T.by, about=about, via=T.by)
        w.commit()
    except BaseException:
        with contextlib.suppress(Exception):
            w.rollback()
        raise
    finally:
        with contextlib.suppress(Exception):
            w.close()


# --- in Review mode: the stage-2 rows a Review turn left over (Planner's call 13, Rulings 13 and 15) -----------------------

LEFT_OVER = ("session", "mode", "view", "capture", "stats")   # capture since stage 3 (Planner's call 11): an add leaves
                                                              # Review; stats since task stats 1v (Review stays, the item's
                                                              # question follows the numbers)


def review_row(db: str, cfg: dict, today: date, *, session_id: int, seq: int, presses: int, front, by: str, words: str,
               taken: dict, heard: Heard | None = None, t0: float | None = None) -> dict | None:
    """A Review-mode turn of a session that may leave Review (`assist_ok` 1) that `turns.take` answered as not understood
    (`taken`, its answer: how `not_understood`, what None; a sentence or not): the words matched in the session's state
    (`match.match_in`, which tries only session asks, mode asks, views and, since stage 3, the Capture rows after Review's own
    table: Ruling 13, Planner's call 11; never a bare "for <project>": Ruling 15). An Ask of those kinds is acted on here and the turn's row rewritten (how `matched`); its
    answer is `taken` with the reply, the flags and the record changed, `sentence` False. None when nothing new takes the
    words: `taken` stands exactly as `turns.take` gave it. A view leaves Review for Assist mode (`focus.begin_list`), and so
    does an add ("add a task to …": made at once, its task the focus, `focus.open_one` how "added"); "back
    to review" said here is a no-op said in one sentence; "where were we" reads the item in front again; "what can I say"
    names Review's examples. A stats question or follow-up (task stats 1v) says its numbers and then the item's own question
    (`_item_question`), the session staying in Review mode with its item and cursor as they were; one no fixed row can answer
    (`stats_plan` None) leaves `taken` standing. Every write runs Review's guard (`session.guard`: ended, newer, pressed) with
    NO front, on purpose: a view or a session ask is not about the item in front, so the screen moving to another item does
    not drop it (a press does). On connections of the turn's own."""
    rd = connect(db)
    plan = None
    try:
        rd.execute("PRAGMA query_only = 1")
        st = mstate.state_of(rd, cfg, today, session_id, front=front)
        if st.mode != "review" or not st.assist_ok:
            return None
        st = dataclasses.replace(st, question=None)
        m = matcher.match_in(words, st, today=today, now=review_mcp._local_now(cfg))
        if isinstance(m, matcher.Ask) and m.kind == "stats":
            plan = safe_stats_plan(rd, db, cfg, today, session_id, m)
            if plan is None:
                return None
    finally:
        rd.close()
    if not isinstance(m, matcher.Ask) or m.kind not in LEFT_OVER:
        return None
    if m.kind == "session" and m.what not in ("where", "help", "staged", "pause", "options"):
        return None
    T = _T(db, cfg, today, session_id, seq, presses, None, by, heard, t0, False, None, None, words)
    out = T.out
    out.heard = taken.get("heard") or out.heard

    def guard(w, **_):
        T.late()
        session.guard(w, session_id, seq, presses, None)
    T.guard = guard
    try:
        try:
            out.set("matched", m.view if m.kind == "view" else "stats" if m.kind == "stats" else m.what)
            if m.kind == "mode":
                out.reply = [SAID["in_review"]]
            elif m.kind == "stats":
                _stats(T, *plan)
                q = _item_question(T.reader, cfg, today, front)
                if q:
                    out.reply = list(out.reply) + [q]
            elif m.kind == "view":
                words_ = {k: v for k, v in (("window", m.window), ("project", m.project), ("minutes", m.minutes)) if v is not None}
                _view(T, m.view, words_, m.shape)
            elif m.kind == "capture":
                _capture(T, m, False)                    # made at once; its task comes into focus in Assist mode
            elif m.what == "where":
                out.reply, out.reread = [], True
            elif m.what == "help":
                out.reply = [can_say("review")]
            elif m.what == "options" and matcher.took_followup((st.review or {}).get("options")):
                out.reply = [spoken.TEMPLATES["q_took_options"]]       # a time follow-up's six answers, asked for (2026-11-27)
            elif m.what == "options":                      # a tag question's kinds, asked for (1t's fix pass); nothing staged
                kinds = _kinds_said(T.reader, cfg, today, front)
                out.reply, out.reread = ([kinds], False) if kinds else ([], True)
            elif m.what == "staged":
                out.reply = [_staged_words(T.reader)]
            elif m.what == "pause":
                out.reply, out.pause = [session.SAID["paused"]], True
        except session.Dropped as d:
            out.reply = [turns.SAID["moved"]] if d.why == "moved" and by == "voice" else []
            out.set("dropped", d.why)
            out.list = None
            out.reread = out.pause = False
        except session.NotLive:
            out.reply = []
            out.set("dropped", "ended")
            out.list = None
        out.reply = [x for x in (turns._last_guard(s) for s in out.reply if isinstance(s, str)) if x]
        w = connect(db)
        try:
            session.close_turn(w, session_id, seq, how=out.how, what=out.what)
            said = turns._said_text(out.reply)
            w.execute("UPDATE aloud_turns SET said = ?, said_others = ? WHERE session_id = ? AND seq = ?",
                      (said or None, 1 if out.others else 0, session_id, seq))
            w.commit()
        except BaseException:
            with contextlib.suppress(Exception):
                w.rollback()
            raise
        finally:
            with contextlib.suppress(Exception):
                w.close()
        cur = focus.current(T.reader, cfg, today, session_id)
        return dict(taken, how=out.how, what=out.what, reply=out.reply, question=None, reread=out.reread, pause=out.pause,
                    stop=False, applied=None, sentence=False, others=out.others, replay=False, tray=tray.read(T.reader),
                    **{"pass": review_pass.view(T.reader, cfg, today)}, walk=_walk_summary(T, cur), focus=cur, list=out.list)
    finally:
        with contextlib.suppress(Exception):
            T.reader.close()


# --- the hand-off to the model in Assist mode ---------------------------------------------------------------------------

def hand_off(db: str, cfg: dict, today: date, *, session_id: int, seq: int, presses: int, token, t0: float | None = None,
             screen: dict | None = None) -> turns.HandOff:
    """A sentence (`take` answered `sentence`) handed to the model in Assist mode: in ONE guarded write, the guard with the
    turn's focus token (none: nothing in focus, and still none), then `session.open_claude` with that token as `focus`
    (ALWAYS: Ruling 8; the assistant's guard then holds every write of the turn to it, and with no token fails closed) and
    the turn's row `how = 'claude'`. A Claude turn still open is never replaced (`busy`). `turns.HandOff` as Review's
    `turns.hand_off` answers; on a drop the turn is recorded dropped with its why. A typed sentence counts the focus on the
    screen as heard. Never the API's shared connection. `screen` (calendar edit and Talk, 2026-11-28): the calendar's
    {from, to, day} the sentence was said from is written, as JSON, on the turn's own row (`aloud_turns.screen_json`) in the
    same write, so the turn's tools read the very value (`screen_of`); a turn without one leaves its row's NULL (no statement
    more than before)."""
    T = _T(db, cfg, today, session_id, seq, presses, token, "typed", None, t0, False, None, None, "")
    why, by = None, None
    try:
        w = connect(db)
        try:
            r = w.execute("SELECT by FROM aloud_turns WHERE session_id = ? AND seq = ?", (session_id, seq)).fetchone()
            by = r[0] if r is not None else None
            cur = focus.current(w, cfg, today, session_id)
            T.front_key = cur["key"] if cur is not None and cur["token"] == T.token else None
            try:
                begin_write(w)
                if by == "typed" and T.token is not None:
                    focus.heard(w, session_id, T.token)
                T.guard(w)
                if session.claude_turn(w, session_id) is not None:
                    raise session.Dropped("busy")
                session.open_claude(w, session_id, seq, presses, T.front_key or "none", focus=T.token)
                w.execute("UPDATE aloud_turns SET how = 'claude', what = NULL, presses = ?, front = ?, "
                          "claude_mode = (SELECT mode FROM aloud_sessions WHERE id = ?) WHERE session_id = ? AND seq = ?",
                          (presses, T.front_key, session_id, session_id, seq))     # claude_mode: the mode it opened in (V3's fix round)
                if isinstance(screen, dict):
                    w.execute("UPDATE aloud_turns SET screen_json = ? WHERE session_id = ? AND seq = ?",
                              (json.dumps(screen, sort_keys=True, separators=(",", ":")), session_id, seq))
                w.commit()
                return turns.HandOff(True)
            except session.Dropped as d:
                w.rollback()
                why = d.why
            except BaseException:
                with contextlib.suppress(Exception):
                    w.rollback()
                raise
        finally:
            with contextlib.suppress(Exception):
                w.close()
    finally:
        with contextlib.suppress(Exception):
            T.reader.close()
    turns._record_dropped(db, session_id, seq, why)
    say = [turns.SAID["busy_claude"]] if why == "busy" else [SAID["moved"]] if why == "moved" and by == "voice" else []
    return turns.HandOff(False, why, say)


def screen_of(conn, session_id: int, seq) -> dict | None:
    """The calendar's screen ({from, to, day}) the Claude turn `seq` of the session was handed off with (`hand_off` wrote it on
    that turn's row), or None: no such turn, a turn without a screen, or a value that is not one (`dates.screen_span`). Reads
    only; for the turn's tools (Task V2), which name the open Claude turn's seq (`aloud_sessions.claude_seq`)."""
    if type(seq) is not int:
        return None
    try:
        r = conn.execute("SELECT screen_json FROM aloud_turns WHERE session_id = ? AND seq = ?", (session_id, seq)).fetchone()
    except sqlite3.Error:                                    # a file without the column: no screen
        return None
    if r is None or not isinstance(r[0], str):
        return None
    try:
        v = json.loads(r[0])
    except ValueError:
        return None
    got = dates.screen_span(v)
    if got is None:
        return None
    frm, to, day = got
    return {"from": frm.isoformat(), "to": to.isoformat(), "day": day.isoformat() if day is not None else None}
