"""One voice turn, whatever the mode (the assistant, stage 2, design §5.7 "The core without the page", the owner's D7): the
one function the say route (Task 10), the terminal command and the tests call. It reads the session's mode once and hands
the turn on:

- REVIEW MODE (the session's `mode` is `review`, and every session started for Review only): `turns.take`, called exactly
  as the say route calls it (the same arguments, its answer passed through untouched), and then, only for a session that
  may leave Review (`assist_ok` 1) and only when Review answered "not understood" (a sentence or not, never a faint clip
  or Claude's own yes / no), the stage-2 rows `assist.review_row` tries after Review's own table: a session ask, a mode ask
  or a view (Rulings 13, 15). Everything `turns.take` matches or answers stays exactly its own. A sentence that is still
  a sentence goes to the model as the route sends it today (`_review_sentence`: the why once per session, the hand-off,
  a busy turn the owner pressed past dropped and the hand-off tried once more, `Assistant.begin`).
- ASSIST MODE: `assist.take` with the focus token the line was said under (`front`), and a sentence the fast path does
  not take goes to the model through `assist.hand_off`, which opens the Claude turn with that token as its focus (Ruling 8);
  the model's Assist-mode tools are Task 8's.

Every turn that heard something is recorded in the session's thread (`convo.record`): `assist.take` does it in its own
record write; a Review-mode turn in a short write of its own right after `turns.take`'s (turns.py is Review's and is not
changed). A turn handed to Claude is recorded by the assistant when its reply ends (Task 9: in Review mode the card's own
thread as today AND the session's, Planner's call 15). Nothing here touches the API's shared connection."""
from __future__ import annotations

import contextlib
import threading
from dataclasses import dataclass
from datetime import date

from ..db import begin_write, connect
from ..speech import Heard
from . import assist, convo, session, turns


@dataclass
class TurnOut:
    """What one turn answers: `turn` {seq, how, what, heard}; `reply` the sentences to say (the server's words); `question`
    {seq, ask, kind} or None; `focus` (`focus.current`, Assist mode) and `list` (the page said this turn: {walk_id,
    keys_said, next_start, token}); `strip` (`convo.strip`); `claude` {seq} when the words went to the model; the page's
    flags; `applied` {batch_id} after a spoken Apply; the tray and the Review pass as `turns.take` answers them."""
    turn: dict
    reply: list[str]
    question: dict | None
    focus: dict | None
    list: dict | None
    strip: list | None
    claude: dict | None
    reread: bool
    pause: bool
    stop: bool
    applied: dict | None
    tray: dict | None
    pass_: dict | None


_TOLD: set[int] = set()            # the sessions told why the model cannot run (the route keeps its own, app.state.aloud_told)
_TOLD_LOCK = threading.Lock()


def _told_here(session_id: int) -> bool:
    """The default `told`: True when this session was told why already; marks it told. Only the newest session is kept (B5:
    an ended session is never told again), as the route's own record."""
    with _TOLD_LOCK:
        was = session_id in _TOLD
        _TOLD.clear()
        _TOLD.add(session_id)
        return was


def _mode(db: str, session_id: int) -> tuple[str, bool]:
    c = connect(db)
    try:
        r = c.execute("SELECT mode, assist_ok FROM aloud_sessions WHERE id = ?", (session_id,)).fetchone()
    finally:
        c.close()
    return (r[0], bool(r[1])) if r is not None else ("review", False)


def _left_over(out: dict) -> bool:
    """Review answered "not understood" with no word of its own on it: plain, or a sentence; never a faint clip ("unsure")
    or Claude's own yes / no ("yes", "no"), which stay Review's."""
    return out.get("how") == "not_understood" and out.get("what") is None


def turn(db: str, cfg: dict, today: date, *, session_id: int, seq: int, presses: int, front, by: str, heard: Heard | None = None,
         text: str | None = None, answer: str | None = None, question_seq: int | None = None, showing: int | None = None,
         after_ms: int | None = None, tail: str | None = None, t0: float | None = None, wake=None, sentences: bool = False,
         assistant=None, told=None, review_only: bool = False, with_strip: bool = True, screen: dict | None = None) -> TurnOut:
    """One turn (the module's docstring). `front` is what the page drew when the line was said: Review's item key in Review
    mode, the focus token in Assist mode. `sentences` is the switch (review.aloud.sentences); the model is asked only with
    an `assistant` (an `aloud.assistant.Assistant`). `told(session_id) -> bool` answers whether the session was told why the
    model cannot run, marking it told (the route passes its own record; the default is this module's). The turn must have
    been opened (`session.open_turn`). Raises what `turns.take` / `assist.take` raise (they record the turn failed first).
    `review_only` (Task 10, fix round 1): the caller read the session row when it opened the turn and found `assist_ok` 0,
    so the mode is Review's for the session's life and is not read again (a Review-only turn pays nothing for Assist
    mode); `with_strip` False: the caller sends no strip, so none is read (`TurnOut.strip` is None). `screen` (calendar edit
    and Talk, 2026-11-28): the calendar's {from, to, day} the line was said from (`api.say_body`), or None; kept only for a
    turn taken in Assist mode (`assist.take`, and `assist.hand_off` for a sentence to Claude); Review mode never sees it."""
    mode, assist_ok = ("review", False) if review_only else _mode(db, session_id)
    if _other_modes_front(mode, front):
        return _moved(db, cfg, today, session_id, seq, presses, mode, by=by, heard=heard, text=text, answer=answer)
    claude = None
    if mode != "assist":
        out = turns.take(db, cfg, today, session_id=session_id, seq=seq, front=front, presses=presses, by=by, heard=heard,
                         text=text, answer=answer, question_seq=question_seq, showing=showing, after_ms=after_ms, tail=tail,
                         t0=t0, wake=wake, sentences=sentences)
        if assist_ok and answer is None and _left_over(out):
            words = answer if answer is not None else text if text is not None else (heard.text if heard is not None else "")
            got = assist.review_row(db, cfg, today, session_id=session_id, seq=seq, presses=presses, front=front, by=by,
                                    words=words if isinstance(words, str) else "", taken=out, heard=heard, t0=t0)
            if got is not None:
                out = got
        if sentences and out.get("sentence") and assistant is not None:
            out, claude = _review_sentence(db, cfg, today, out, assistant, told or _told_here, session_id=session_id, seq=seq,
                                           presses=presses, front=front, by=by, t0=t0)
        if claude is None and out.get("how") not in ("noise", "claude") and out.get("heard"):
            _record_review(db, session_id, seq, out, by=by, front=front)
    else:
        why = None
        if sentences and assistant is not None:
            def why():
                c = connect(db)
                try:
                    return assistant.why_not(c, cfg, session_id, today)
                finally:
                    c.close()
        out = assist.take(db, cfg, today, session_id=session_id, seq=seq, presses=presses, token=front, by=by, heard=heard,
                          text=text, answer=answer, question_seq=question_seq, showing=showing, after_ms=after_ms, tail=tail,
                          t0=t0, sentences=bool(sentences and assistant is not None), why_not=why, wake=wake, screen=screen)
        if out.get("sentence"):
            out, claude = _assist_sentence(db, cfg, today, out, assistant, session_id=session_id, seq=seq, presses=presses,
                                           token=front, by=by, t0=t0, screen=screen)
    strip = None
    if with_strip:
        c = connect(db)
        try:
            strip = convo.strip(c, session_id)
        finally:
            c.close()
    q = out.get("question")
    return TurnOut(turn={"seq": seq, "how": out.get("how"), "what": out.get("what"), "heard": out.get("heard")},
                   reply=list(out.get("reply") or []), question=q if isinstance(q, dict) else None, focus=out.get("focus"),
                   list=out.get("list"), strip=strip, claude=claude, reread=bool(out.get("reread")), pause=bool(out.get("pause")),
                   stop=bool(out.get("stop")), applied=out.get("applied"), tray=out.get("tray"), pass_=out.get("pass"))


def _other_modes_front(mode: str, front) -> bool:
    """The line was said under the other mode's front (Task 10, item 5b): a focus token arriving in Review mode (the
    session switched to Review after the page drew an Assist focus), or a Review item's key (anything but a token, "" or
    "none") arriving in Assist mode. Such a line is about something the session no longer holds in front."""
    if mode == "assist":
        return isinstance(front, str) and front not in ("", "none") and not assist.is_token(front)
    return assist.is_token(front)


def _moved(db: str, cfg: dict, today: date, session_id: int, seq: int, presses: int, mode: str, *, by: str, heard, text,
           answer) -> TurnOut:
    """A line said under the other mode's front: dropped before anything matches it, as the guard would name it in its
    order (`ended`, `newer`, `pressed`: a tap that switched the mode counted a press; else `moved`), `moved` in the fixed
    words of the mode it was said in (Assist's for a token, Review's for an item key; nothing after a tap), its question
    kept, nothing staged or moved; the turn recorded on a writer of its own. Review mode's answer carries the tray and the
    pass as `turns.take`'s do; Assist mode's the tray alone (item 5d)."""
    from .. import review_pass, tray                    # call-time: review_pass is Review's facade, read only here
    words = answer if answer is not None else text if text is not None else (heard.text if heard is not None else None)
    words = words if isinstance(words, str) else None
    w = connect(db)
    try:
        begin_write(w)
        r = w.execute("SELECT ended_at, turn_seq, presses FROM aloud_sessions WHERE id = ?", (session_id,)).fetchone()
        why = "ended" if r is None or r[0] else "newer" if r[1] != seq else "pressed" if r[2] != presses else "moved"
        session.close_turn(w, session_id, seq, how="dropped", what=why, heard=words)
        w.commit()
    except BaseException:
        with contextlib.suppress(Exception):
            w.rollback()
        raise
    finally:
        with contextlib.suppress(Exception):
            w.close()
    said = [] if by == "tap" or why != "moved" else [assist.SAID["moved"] if mode != "assist" else turns.SAID["moved"]]
    r = connect(db)
    try:
        r.execute("PRAGMA query_only = 1")
        tr = tray.read(r)
        pv = review_pass.view(r, cfg, today) if mode != "assist" else None
        strip = convo.strip(r, session_id)
    finally:
        r.close()
    return TurnOut(turn={"seq": seq, "how": "dropped", "what": why, "heard": words}, reply=said, question=None, focus=None,
                   list=None, strip=strip, claude=None, reread=False, pause=False, stop=False, applied=None, tray=tr, pass_=pv)


def _record_review(db: str, session_id: int, seq: int, out: dict, *, by: str, front) -> None:
    """A Review-mode turn's exchange in the session's thread, in a short write of its own after `turns.take`'s record
    (its `about` the item in front). Best effort: a failure here never fails the turn, which is answered and recorded."""
    w = None
    try:
        w = connect(db)
        about = turns._item_key(front)
        convo.record(w, session_id, seq, heard=out.get("heard"), said=turns._said_text(out.get("reply")), by=by, about=about, via=by)
        w.commit()
    except Exception:      # noqa: BLE001 - the thread is a record; the turn stands
        if w is not None:
            with contextlib.suppress(Exception):
                w.rollback()
    finally:
        if w is not None:
            with contextlib.suppress(Exception):
                w.close()


def _review_sentence(db, cfg, today, out: dict, a, told, *, session_id, seq, presses, front, by, t0) -> tuple[dict, dict | None]:
    """The say route's `_sentence`, in its order (stage 4): what keeps the words from Claude (`why_not`: the reply as
    `turns.take` gave it, then the why once per session), the hand-off (`turns.hand_off`; a dropped one answered as any
    dropped turn; an open Claude turn the owner pressed past, or one no thread here runs any more, dropped and the
    hand-off tried once more: Ruling 16, B7), then `Assistant.begin`, which only starts a thread. (out, {seq} | None)."""
    c = connect(db)
    try:
        why = a.why_not(c, cfg, session_id, today)
    finally:
        c.close()
    if why is not None:
        was = told(session_id)
        return dict(out, reply=list(out.get("reply") or []) + ([] if was else [why])), None
    hand = lambda: turns.hand_off(db, cfg, today, session_id=session_id, seq=seq, presses=presses, front=front, t0=t0)   # noqa: E731
    h = hand()
    if not h and h.why == "busy":
        h = _busy_again(db, a, session_id, hand) or h
    if not h:
        return dict(out, how="dropped", what=h.why, reply=list(h.reply), question=None), None
    try:
        a.begin(session_id=session_id, seq=seq, front=front, presses=presses, words=out.get("heard") or "", by=by, today=today)
    except Exception:
        _claude_failed(db, session_id, seq)
        raise
    return dict(out, how="claude", what=None, reply=[], question=None), {"seq": seq}


def _assist_sentence(db, cfg, today, out: dict, a, *, session_id, seq, presses, token, by, t0, screen=None) -> tuple[dict, dict | None]:
    """A sentence in Assist mode: `assist.hand_off` (the turn's focus token on the Claude turn, and the screen it was said
    from on the turn's row), the busy rule of Review's, then `Assistant.begin` with the focus key as its front (none: "none").
    The model's tools in Assist mode are Task 8's; this is the seam."""
    hand = lambda: assist.hand_off(db, cfg, today, session_id=session_id, seq=seq, presses=presses, token=token, t0=t0,   # noqa: E731
                                   screen=screen)
    h = hand()
    if not h and h.why == "busy":
        h = _busy_again(db, a, session_id, hand) or h
    if not h:
        return dict(out, how="dropped", what=h.why, reply=list(h.reply), question=None), None
    c = connect(db)
    try:
        r = c.execute("SELECT claude_front FROM aloud_sessions WHERE id = ?", (session_id,)).fetchone()
    finally:
        c.close()
    try:
        # Task 10, item 5h: the token the line was said under (the page's `front`), never the row's re-read: a turn whose
        # token is not the one the hand-off put on the row for this seq starts nothing (Assistant.begin).
        a.begin(session_id=session_id, seq=seq, front=r[0] if r else "none", presses=presses, words=out.get("heard") or "",
                by=by, today=today, token=token if assist.is_token(token) else None)
    except Exception:
        _claude_failed(db, session_id, seq)
        raise
    return dict(out, how="claude", what=None, reply=[], question=None), {"seq": seq}


def _busy_again(db, a, session_id, hand):
    """An open Claude turn that the owner has pressed past, or that no thread here runs any more, is dropped (the process
    first, then the turn closed on the row) and the hand-off tried once more; None when it stays (Ruling 16, B7)."""
    c = connect(db)
    try:
        ct = session.claude_turn(c, session_id)
        r = c.execute("SELECT presses FROM aloud_sessions WHERE id = ?", (session_id,)).fetchone()
    finally:
        c.close()
    if ct is None:
        return None
    passed = r is not None and ct["presses"] != r[0]
    if passed or not a.running(session_id, ct["seq"]):
        a.drop(session_id, ct["seq"])
        return hand()
    return None


def _claude_failed(db: str, session_id: int, seq: int) -> None:
    """A Claude turn opened that could not begin: closed on a fresh writer and the turn recorded failed. Best effort."""
    w = None
    try:
        w = connect(db)
        session.close_claude(w, session_id, seq)
        session.close_turn(w, session_id, seq, how="failed", what="assistant")
        w.commit()
    except Exception:      # noqa: BLE001
        if w is not None:
            with contextlib.suppress(Exception):
                w.rollback()
    finally:
        if w is not None:
            with contextlib.suppress(Exception):
                w.close()
