"""One turn of Review aloud's listening (design 2026-11-20-review-aloud §6.1, §6.2, §7.1): what the owner said (heard by
the ear), typed, or tapped as a yes / no, matched in Python (`match.match`, no Claude run), acted on through the review
tools' own functions (`review_mcp`) as the owner's word (origin `said`, driver `aloud`), and answered with the server's
own sentences, the pending question and the record of the turn (`session.close_turn`).

The route opens the turn (`session.open_turn`, which gives `presses`) and hands it here. `take` never touches the API's
shared connection: it opens a reader and a writer per write of its own (`db.connect`) and closes every one. Every write a
review tool makes runs `session.guard` right after its BEGIN IMMEDIATE (`Context.guard`), so a turn the owner has tapped
past (a press, a newer turn, the screen on another item, the session over) is dropped inside that very write, never by a
check made before it. What the owner said is said back only inside “…”, cut to SAID_CAP words; every other word of a
reply is a fixed sentence here, in `session.SAID` or the tool's own answer."""
from __future__ import annotations

import contextlib
import dataclasses
import json
import re
import sqlite3
import time
from datetime import date

from .. import mcp_server, review_mcp, review_pass, tray
from ..db import begin_write, connect
from ..speech import Heard
from . import match as matcher, session, tune

LOW_LOGPROB = -1.0           # under it a close is asked first ("Did you say …?") and a spoken yes does not count (`_sure_yes`); clean one-word clips measured -0.45 to -0.99 (speech.md §4); the default of the file-only review.aloud.tune.low_logprob (`tune.server`, read at every turn)
HEARD_CAP = 300              # characters of what was heard, kept and shown
SAID_CAP = 12                # words of what was heard, said back
ECHO_GUARD_MS = 1500         # an utterance that began this soon after the app's last clip ended, and is that clip's last words, is its echo; the default of review.aloud.tune.echo_guard_ms
TAIL_CAP = 200               # characters of the last clip's text a say may carry (`tail`): compared, never matched, stored or said
_YES_NO = matcher.YES | matcher.NO | matcher.NO_ASKED      # words that answer a question: a yes, a no, "leave them"
SAY_LATE_S = 20              # a turn this long after its say arrived (monotonic) writes nothing: the page gave it up at 25 s
MIN_WORDS = 2                # a spoken sentence has at least this many words (fillers out); a single unmatched word is "not an answer"; the default of review.aloud.tune.min_words


def clock() -> float:
    """The monotonic clock a turn's late bound is measured on (never the wall clock: this machine's steps 12.8 s)."""
    return time.monotonic()

SAID = {
    "not_understood": "I heard “{heard}”, which isn't an answer here. You can say {choices}, or tap.",
    "not_understood_plain": "I heard “{heard}”, which isn't an answer here.",
    "did_you_say": "Did you say “{heard}”? Yes or no?",
    "heard_no": "Then nothing is staged. Say it again, or tap.",
    "decide_no": "Nothing is staged for it.",
    "apply_no": "Nothing was applied; everything staged stays in the tray.",
    "nothing_asked": "Nothing is being asked right now.",
    "lapsed": "That question has lapsed.",
    "stopped": "Review aloud stopped. {staged}",
    "no_review": "Nothing is in review right now.",
    "no_undo": "Nothing is staged to take back. An Apply is undone with Undo on the screen.",
    "day_no": "Left as it is.",
    "moved": "That item moved before I took your answer; nothing was staged.",
    "unsure": "I heard “{heard}”, but not clearly enough. Say it again, or tap.",
    "busy_claude": "One moment: I'm still answering the last one.",
    "took_back_claude": "Taken back what Claude staged here: {parts}.",
    "end_staged": "That's everything. {staged} Say apply to apply them, or stop to leave them for the screen.",
    "end_nothing": "That's everything. Nothing is staged.",
}

KINDS = ("decide", "apply", "heard", "day")                # a question's kinds (session.question does not check them)
MATCH_KINDS = ("decide", "beside", "remind", "remind_unclear", "move", "continue", "repeat", "more", "undo", "apply", "status",
               "pause", "stop", "yes", "no")
_QUOTES = re.compile(r"[\"“”„‟«»]")
_SPACES = re.compile(r"\s+")
_ENDS = ".,!?;:…"


def context(db: str, cfg: dict, *, guard, wake=None, today: date | None = None) -> mcp_server.Context:
    """The review tools' context for one turn: a reader and a writer per write of the turn's own, the owner's word (source
    `said`, driver `aloud`), the aloud session's own question row, and the caller reading the items aloud itself."""
    return mcp_server.Context(connect(db), cfg, writer=lambda: connect(db), source="said", driver="aloud", apply_writes=True,
                              confirm_key=session.CONFIRM_KEY, reads_out=False, guard=guard, wake=wake, today=today)


def front_seen(conn, cfg: dict, today: date) -> str:
    """What the View would draw in front now, in `session.front_of`'s format: "checkpoint:<key>", the item's key, the
    pass's state (end, empty), or "none" (no live pass of Review's day, as the View is None then). The View's own plan
    (`review_pass._read`), so a cursor the stored row has not caught up with (the item there gone, a group collapsed) is
    where the screen has it. Reads only."""
    row = review_pass.live(conn)
    if row is None or row["day"] != today.isoformat():
        return "none"
    _, P = review_pass._read(conn, cfg, today, row)
    cur = P.cursor if P.state in ("item", "checkpoint") else None
    if cur and P.state == "checkpoint":
        return f"checkpoint:{cur}"
    if cur and P.state == "item":
        return cur
    return P.state or "none"


def _item_key(front: str | None) -> str | None:
    """The item a turn's front names, or None at a checkpoint, the end, an empty pass or none."""
    if not isinstance(front, str) or not front or front in ("end", "empty", "none") or front.startswith("checkpoint:"):
        return None
    return front


def _echo(words: str) -> str:
    """The owner's words as said back: their own quote marks out, one line, at most SAID_CAP words, no end punctuation."""
    s = _SPACES.sub(" ", _QUOTES.sub("", str(words or ""))).strip()
    return " ".join(s.split(" ")[:SAID_CAP]).strip().rstrip(_ENDS).strip()


def _say(s: str) -> str:
    return review_mcp.speakable(s)


def _last_guard(s) -> str:
    """Every string a reply or a question carries, through `speakable` once more with a wide cap: the tools' and this
    module's sentences are clean already (it changes nothing then); it makes a bug there harmless."""
    return review_mcp.speakable(s, 10 * review_mcp.SPEAK_CAP)


def _valid_question(q) -> dict | None:
    """The stored question when it is one `take` can answer, else None."""
    if not isinstance(q, dict) or q.get("kind") not in KINDS or type(q.get("seq")) is not int:
        return None
    if q["kind"] in ("decide", "apply") and not (isinstance(q.get("token"), str) and q["token"]):
        return None
    if q["kind"] == "decide" and not (isinstance(q.get("args"), dict) and isinstance(q["args"].get("ref"), str)):
        return None
    if q["kind"] == "heard" and _match_of(q.get("match")) is None:
        return None
    if q["kind"] == "day" and not (isinstance(q.get("ask"), str) and isinstance(q.get("front"), str)):
        return None
    return q


def _echoed(norm: str, after_ms, tail, guard_ms: int = ECHO_GUARD_MS) -> bool:
    """A spoken turn that began under `guard_ms` (review.aloud.tune.echo_guard_ms, ECHO_GUARD_MS by default) after the app's last clip ended and whose words are the last words of
    that clip (`tail`, the server's own sentence come back: a whole-word suffix, both through `match.normalise`): the app
    heard itself. `tail` is compared here only; it is never matched, stored or said."""
    if type(after_ms) is not int or after_ms >= guard_ms or not isinstance(tail, str):
        return False
    h, t = norm.split(), matcher.normalise(tail[-TAIL_CAP:]).split()        # the clip's LAST words (ruling 28, item 6)
    return bool(h) and len(h) <= len(t) and t[-len(h):] == h


def _match_of(d) -> matcher.Match | None:
    if not isinstance(d, dict) or d.get("kind") not in MATCH_KINDS:
        return None
    names = {f.name for f in dataclasses.fields(matcher.Match)}
    if set(d) - names:
        return None
    try:
        return matcher.Match(**d)
    except TypeError:
        return None


def _what(m: matcher.Match) -> str:
    if m.kind in ("decide", "beside"):
        return m.option or m.kind
    if m.kind == "move":
        return m.move or m.kind
    return m.kind


def _risky(m: matcher.Match, e: dict | None) -> bool:
    """A step that a mishearing must not stage at once: a close (done, drop, an accepted done or drop), a dismissal, or a
    suggested answer that closes."""
    if m.kind != "decide" or not e or not m.option:
        return False
    if m.option == "rec":
        steps = list(((e.get("recommendation") or {}).get("steps")) or [])
        return any(review_mcp._closes(e, s) for s in steps)
    return review_mcp._closes(e, m.option) or m.option.partition(":")[0] == "dismiss"


class _Out:
    """What one turn answers and records."""

    def __init__(self, words: str):
        self.how, self.what = None, None
        self.heard = (words or "")[:HEARD_CAP]
        self.reply: list[str] = []
        self.question = session.KEEP              # KEEP: the session's question left; None: cleared; a dict: asked
        self.pending = None                       # the question read at the start: its token goes when this turn clears it
        self.again = None                         # a question asked again as it stands (a yes that does not count): {seq, ask, kind}
        self.late_q = None                        # a question a late turn would have asked: its token goes in the record
        self.reread = self.pause = self.stop = False
        self.applied = None
        self.sentence = False                     # stage 4: the words go to Claude (`hand_off`); the reply here is replaced
        self.others = False                       # the reply carries words others wrote (a tool's `data` / `from_others`)
        self.replay = False                       # "repeat" right after Claude's reply on this front: that reply said again
        self.keep_mark = False                    # Claude's question stands after this turn (a faint clip: say it again)

    def set(self, how, what=None):
        self.how, self.what = how, what


def take(db: str, cfg: dict, today: date, *, session_id: int, seq: int, front: str, presses: int, by: str,
         heard: Heard | None = None, text: str | None = None, answer: str | None = None, question_seq: int | None = None,
         showing: int | None = None, after_ms: int | None = None, tail: str | None = None, t0: float | None = None,
         wake=None, sentences: bool = False) -> dict:
    """One turn: the words (a tapped `answer`, else `text`, else what the ear heard), the session's pending question, the
    match, the act through the review tools (each write guarded by `session.guard`), the reply in the server's words and
    the record (`session.close_turn`, on a writer of its own). Answers {how, what, heard, reply, question, reread, pause,
    stop, applied, tray, pass}.

    The pending question (A1, 2026-11-21): a spoken or typed turn answers the stored question only when it names it
    (`showing`, the seq of the question the page's bar draws); a stored question the turn does not name is cleared before
    the words are matched, which are then matched as with nothing asked. A tapped answer names it by `question_seq`, else
    it has lapsed, and so has a yes or a no that names by `showing` a question the server no longer holds (ruling 28,
    item 2; other words are matched as with nothing asked). Words that are nothing (empty, a filler, the app's own echo,
    a soft word with nothing asked) leave the stored question as it is. `after_ms` (from the end of the app's last clip to the start of the speech) and `tail` (that
    clip's text) let a spoken turn be told from the app's own voice (`_echoed`). `t0` is `clock()` when the say arrived: a
    turn past SAY_LATE_S writes nothing (`Dropped("late")` inside the guard).

    `sentences` (stage 4, the switch review.aloud.sentences): words that match nothing, are not a soft word, noise or an
    echo, and (by voice) were heard at or above low_logprob with at least min_words words, or were typed, are a
    `sentence`: answered `not_understood` with stage 3's reply, which the route replaces after `hand_off`. A faint clip of
    min_words or more is answered `unsure`. (Both are the file-only review.aloud.tune values, `tune.server`, LOW_LOGPROB and
    MIN_WORDS by default.) With no Python question named and Claude's last reply asking about this front
    (`session.asked_on`), a yes or a no is a sentence too (a spoken yes only when plain and clear, else nothing). "repeat"
    right after Claude's reply on this front says that reply again (`replay`). Off, a turn is exactly stage 3's. The
    answer also carries `sentence`, `others` (the reply carries words others wrote: a tool's `data` / `from_others`) and
    `replay`. The words a sentence hands on are the answer's `heard`: as heard or typed, at most HEARD_CAP characters,
    never the normalised form."""
    if by not in session.BY:
        raise ValueError(f"unknown by {str(by)[:20]!r}")
    if answer is not None and answer not in ("yes", "no"):
        raise ValueError("an answer is yes or no")
    start = time.monotonic()
    words = answer if answer is not None else text if text is not None else (heard.text if heard is not None else "")
    words = words if isinstance(words, str) else ""
    out = _Out(words)
    key = _item_key(front)
    scope = {"front": front}                                 # the front the guard holds a write to: None for a turn not about the item

    def late():
        if t0 is not None and clock() - t0 > SAY_LATE_S:
            raise session.Dropped("late")

    def guard(w):
        late()
        f = scope["front"]
        session.guard(w, session_id, seq, presses, f, seen_front=lambda: front_seen(w, cfg, today))

    ctx = None
    try:
        ctx = context(db, cfg, guard=guard, wake=wake, today=today)
        reader = ctx.conn
        try:
            try:
                _turn(ctx, reader, cfg, today, out, words=words, key=key, front=front, by=by, heard=heard, answer=answer,
                      question_seq=question_seq, showing=showing, after_ms=after_ms, tail=tail, late=late,
                      session_id=session_id, scope=scope, seq=seq, sentences=sentences is True)
                if isinstance(out.question, dict):
                    try:
                        late()                                # an ask stages nothing: a late one is dropped, its token too
                    except session.Dropped:
                        out.late_q = out.question
                        raise
            except session.Dropped as d:
                out.reply, out.question = ([SAID["moved"]] if d.why == "moved" and by == "voice" else []), session.KEEP
                out.set("dropped", d.why)
                out.sentence = out.replay = out.others = False
            except session.NotLive:
                out.reply, out.question = [], session.KEEP
                out.set("dropped", "ended")
                out.sentence = out.replay = out.others = False
            out.reply = [x for x in (_last_guard(s) for s in out.reply if isinstance(s, str)) if x]       # the last guard on what is said
            if isinstance(out.question, dict):
                out.question["ask"] = _last_guard(out.question.get("ask"))
            act_ms = int((time.monotonic() - start) * 1000)
            _record(db, out, session_id, seq, presses, heard, act_ms)
        except Exception as x:
            _record_failed(db, session_id, seq, type(x).__name__, out.heard)        # best effort; the route sees the exception
            raise
        q = out.question if isinstance(out.question, dict) else None
        shown = {"seq": seq, "ask": q.get("ask"), "kind": q.get("kind")} if q else out.again
        return {"how": out.how, "what": out.what, "heard": out.heard, "reply": out.reply, "question": shown,
                "reread": out.reread, "pause": out.pause, "stop": out.stop, "applied": out.applied,
                "sentence": out.sentence, "others": out.others, "replay": out.replay,
                "tray": tray.read(reader), "pass": review_pass.view(reader, cfg, today)}
    finally:
        if ctx is not None:
            try:
                ctx.conn.close()
            except Exception:   # noqa: BLE001
                pass


def _record(db: str, out: _Out, session_id: int, seq: int, presses: int, heard: Heard | None, act_ms: int) -> None:
    """The turn's row, and the session's question set, cleared or left, on a writer of its own. A question that cannot be
    stored (a press came while it was being asked, or a newer turn) turns the outcome into dropped / pressed: nothing
    said, nothing asked (an ask stages nothing, so nothing needs taking back)."""
    w = connect(db)
    try:
        kw = dict(heard=out.heard or None, act_ms=act_ms)
        if heard is not None:
            kw.update(logprob=heard.logprob, speech_ms=heard.speech_ms, hear_ms=heard.ms)
        stored = session.close_turn(w, session_id, seq, how=out.how, what=out.what, question=out.question, presses=presses, **kw)
        if out.late_q is not None:                                 # a late turn's question is never stored: nor is its token kept
            session._drop_token(w, out.late_q.get("token"))
        if not stored:
            session.close_turn(w, session_id, seq, how="dropped", what="pressed")
            out.set("dropped", "pressed")
            out.reply, out.question = [], session.KEEP
            out.sentence = out.replay = out.others = False
        elif out.question is None and out.pending is not None:     # cleared: its own token goes with it, when this turn is still the newest
            r = w.execute("SELECT turn_seq, question_json FROM aloud_sessions WHERE id = ?", (session_id,)).fetchone()
            if r is not None and r[0] == seq and r[1] is None:
                session._drop_token(w, out.pending.get("token"))
        said = _said_text(out.reply) if not out.sentence else ""   # a sentence's reply is the route's to replace: nothing said yet
        if said:                                                   # what this turn said aloud, for the next Claude turn's message
            w.execute("UPDATE aloud_turns SET said = ?, said_others = ? WHERE session_id = ? AND seq = ?",
                      (said, 1 if out.others else 0, session_id, seq))
        if out.how not in ("noise", "dropped") and not out.keep_mark:     # Claude's question is answered by the very next turn or by none
            r = w.execute("SELECT turn_seq FROM aloud_sessions WHERE id = ?", (session_id,)).fetchone()
            if r is not None and r[0] == seq:
                session.mark_asked(w, session_id, None)
        w.commit()
    except BaseException:
        with contextlib.suppress(Exception):
            w.rollback()
        raise
    finally:
        with contextlib.suppress(Exception):
            w.close()


def _said_text(reply) -> str:
    """The reply's sentences joined, at most session.SAID_CAP characters: cut after the last sentence that fits whole, else
    at the last space."""
    s = " ".join(x.strip() for x in reply or [] if isinstance(x, str) and x.strip())
    cap = session.SAID_CAP
    if len(s) <= cap:
        return s
    ends = [i for i in range(cap) if s[i] in ".?!…" and (i + 1 == len(s) or s[i + 1] in " ”\"")]
    ends += [i for i in range(1, cap) if s[i] in "”\"" and s[i - 1] in ".?!…" and (i + 1 == len(s) or s[i + 1] == " ")]
    if ends:
        return s[: max(ends) + 1].strip()
    head = s[:cap]
    return (head.rsplit(" ", 1)[0] if " " in head else head).strip()


def _record_failed(db: str, session_id: int, seq: int, name: str, heard: str) -> None:
    """The turn's row as `failed`, what failed named by the exception's class, on a fresh writer of the turn's own. Best
    effort: a failure here is swallowed, so the exception the caller re-raises is the one that ended the turn."""
    w = None
    try:
        w = connect(db)
        session.close_turn(w, session_id, seq, how="failed", what=str(name)[:60], heard=heard or None)
        w.commit()
    except Exception:   # noqa: BLE001
        if w is not None:
            with contextlib.suppress(Exception):
                w.rollback()
    finally:
        if w is not None:
            with contextlib.suppress(Exception):
                w.close()


def _said_write(db_writer, guard):
    """The `write` given to `session.said` for a typed turn: a writer of the turn's own, the guard run inside each of its
    two writes before the commit, a rollback on any error."""
    @contextlib.contextmanager
    def write():
        try:
            yield
            guard(db_writer)
            db_writer.commit()
        except BaseException:
            with contextlib.suppress(Exception):
                db_writer.rollback()
            raise
    return write


def _turn(ctx, reader, cfg, today, out: _Out, *, words, key, front, by, heard, answer, question_seq, showing, after_ms, tail,
          late, session_id, scope, seq, sentences=False) -> None:
    norm = matcher.normalise(words)
    low = tune.server(cfg, "low_logprob")
    if not norm:
        out.set("noise")
        return
    if by == "voice" and _echoed(norm, after_ms, tail, tune.server(cfg, "echo_guard_ms")):
        out.set("noise", "echo")                             # the app's own last words come back: nothing, as noise
        return
    late()
    raw = session.question(reader, session_id)
    stored = _valid_question(raw)
    if answer is not None:
        if stored is None or question_seq != stored["seq"]:
            out.set("dropped", "lapsed")
            out.reply = [SAID["lapsed"]]
            return
        q = stored
    else:
        q = stored if stored is not None and showing == stored["seq"] else None
    out.pending = raw if isinstance(raw, dict) else None     # the question read now: its token goes when this turn clears it
    if raw is not None and q is None:
        out.question = None                                  # stored but not on the page's bar: cleared before the words are matched
    if answer is None and showing is not None and q is None and norm in _YES_NO:
        out.set("dropped", "lapsed")                         # the page's question is gone from the server (a counted press, a tap
        out.reply = [SAID["lapsed"]]                         # whose answer was lost): a yes / no to it lapses, as a tap's
        return
    if q is not None and answer is None and _asks_again(words, today, cfg):
        if q["kind"] in ("decide", "heard") and q.get("front") not in (None, front):
            out.set("dropped", "lapsed")                     # asked about another item than the one in front now: lapsed, as a
            out.question = None                              # yes or a no to it is below, never A's question said while B is in front
            out.reply = [SAID["lapsed"]]
            return
        out.set("asked", "repeat")                           # "what was the question?": the question again, as it stands
        out.question = session.KEEP
        out.again = {"seq": q["seq"], "ask": q.get("ask"), "kind": q.get("kind")}
        out.reply = [q.get("ask")]
        return
    e = review_pass.entry(reader, cfg, today, key) if key else None
    state = "checkpoint" if isinstance(front, str) and front.startswith("checkpoint:") else ("item" if key else (front or "none"))
    options = (e.get("spoken") or {}).get("options") if e else None
    if q is not None and q["kind"] == "day" and _day(ctx, reader, cfg, today, out, q, words=words, norm=norm, answer=answer,
                                                      key=key, front=front, e=e, scope=scope, by=by, session_id=session_id):
        return
    if q is not None and q["kind"] == "day":
        q = None                                             # any other match clears it and goes on as with nothing asked
    claude_q = (sentences and q is None and answer is None and isinstance(front, str) and front
                and session.asked_on(reader, session_id) == front)       # Claude's last reply asked about this front; Python's question wins
    m = matcher.match(words, options=options, state=state, question=q is not None or claude_q, today=today,
                      now=review_mcp._local_now(cfg))
    if claude_q and m is not None and m.kind in ("yes", "no"):
        if m.kind == "yes" and not _sure_yes(by, norm, heard, low):
            out.set("noise", "faint")                        # a soft or faint spoken yes: nothing, to Claude or to the item
            out.question = session.KEEP
            return
        out.set("not_understood", m.kind)                    # Claude asked it: Claude hears the answer
        out.question = None
        out.sentence = True
        return
    if m is None:
        if norm in matcher.SOFT or (by == "voice" and matcher.backchannel(words)):
            out.set("noise")                                 # "ok", "right" with nothing asked, "mm hmm" by voice: noise, never
            out.question = session.KEEP                      # "not understood"; nothing was said: the stored question stays
            return
        out.set("not_understood")
        out.question = None
        heard_back = _echo(words)
        if sentences and answer is None:
            if by != "voice":
                out.sentence = True                          # typed on purpose: any length
            elif len(norm.split()) >= tune.server(cfg, "min_words"):
                lp = heard.logprob if heard is not None else None
                if lp is not None and lp >= low:
                    out.sentence = True
                else:
                    out.set("not_understood", "unsure")      # a faint clip never reaches the model; its words say "say it again",
                    out.question = session.KEEP              # so a pending question and Claude's mark stand
                    out.keep_mark = True
                    out.reply = [_say(SAID["unsure"].format(heard=heard_back))]
                    return
        choices = review_mcp._choices(e) if e else ""
        out.reply = [_say(SAID["not_understood"].format(heard=heard_back, choices=choices) if choices
                          else SAID["not_understood_plain"].format(heard=heard_back))]
        return
    if q is not None and m.kind in ("yes", "no"):
        if q["kind"] in ("decide", "heard") and q.get("front") not in (None, front):
            out.set("dropped", "lapsed")                     # asked about another item than the one on the screen now: before
            out.question = None                              # any ask-again, so A's question is never said while B is in front
            out.reply = [SAID["lapsed"]]
            return
        if m.kind == "yes" and not _sure_yes(by, norm, heard, low):
            out.set("asked", "again")                        # a soft or faint spoken yes: the question again, as it stands
            out.question = session.KEEP
            out.again = {"seq": q["seq"], "ask": q.get("ask"), "kind": q.get("kind")}
            out.reply = [q.get("ask")]
            return
        out.set("answered", m.kind)
        out.question = None
        if m.kind == "no":
            out.reply = [SAID[{"decide": "decide_no", "apply": "apply_no", "heard": "heard_no"}[q["kind"]]]]
            return
        if q["kind"] == "decide":
            scope["front"] = front
            args = {k: v for k, v in q["args"].items() if k != "confirm"}
            _answer(out, _tool(review_mcp.decide, ctx, dict(args, confirm=q["token"])), front, args=args, kind="decide")
        elif q["kind"] == "apply":
            scope["front"] = None
            _answer(out, _tool(review_mcp.apply, ctx, {"confirm": q["token"]}), front, args={}, kind="apply")
        else:
            _act(ctx, reader, cfg, out, _match_of(q["match"]), key=key, front=front, e=e, scope=scope, by=by, session_id=session_id)
        if out.how != "dropped":
            out.how = "answered"
        return
    out.question = None                                      # any other match clears a question and goes on
    quiet = heard is not None and heard.logprob is not None and heard.logprob < low
    if by == "voice" and (m.loose or quiet) and _risky(m, e):      # a close the ear may have misheard, or that needed its extra word taken off
        out.set("asked", _what(m))
        out.question = {"kind": "heard", "match": dataclasses.asdict(m), "front": front, "ask": _say(SAID["did_you_say"].format(heard=_echo(m.words)))}
        out.reply = [out.question["ask"]]
        return
    out.set("matched", _what(m))
    if sentences and m.kind == "repeat":
        last = _claude_said(reader, session_id, seq, front)
        if last is not None:                                 # Claude's reply on this front, said again as it was: no model
            out.set("matched", "replay")
            out.reply, out.others, out.replay = [last[0]], last[1], True
            return
    _act(ctx, reader, cfg, out, m, key=key, front=front, e=e, scope=scope, by=by, session_id=session_id)


def _claude_said(reader, session_id: int, seq: int, front) -> tuple[str, bool] | None:
    """(what Claude's reply said, whether it carried others' words) when the newest earlier turn of the session that was
    not noise or dropped is a Claude turn, or a replay of one, on `front` that said something; else None. Reads only."""
    r = reader.execute("SELECT how, what, front, said, said_others FROM aloud_turns WHERE session_id = ? AND seq < ? "
                       "AND how NOT IN ('noise', 'dropped') ORDER BY seq DESC LIMIT 1", (session_id, seq)).fetchone()
    if r is None or not (r[0] == "claude" or (r[0] == "matched" and r[1] == "replay")):
        return None
    if r[2] != front or not isinstance(r[3], str) or not r[3].strip():
        return None
    return r[3], bool(r[4])


def _asks_again(words: str, today: date, cfg: dict) -> bool:
    """The words ask for the question again ("what was the question", "say it again": a `repeat` match)."""
    m = matcher.match(words, options=None, state="item", question=False, today=today, now=review_mcp._local_now(cfg))
    return m is not None and m.kind == "repeat"


def _day(ctx, reader, cfg, today, out: _Out, q: dict, *, words, norm, answer, key, front, e, scope, by, session_id) -> bool:
    """The answer to "Which day?" (a Later asked without one; ruling 24): a day `match.day` reads is a Later for that day on
    the item it was asked about (a front that changed lapses it); a no leaves the item as it is; a yes, tapped, typed or
    spoken, asks again (ruling 28, item 1: never the suggested answer). False for anything else: the caller clears the
    question and matches the words as with nothing asked."""
    if answer is not None:
        if answer == "no":
            out.set("answered", "no")
            out.question, out.reply = None, [SAID["day_no"]]
        else:
            out.set("asked", "again")
            out.question = session.KEEP
            out.again = {"seq": q["seq"], "ask": q.get("ask"), "kind": "day"}
            out.reply = [q.get("ask")]
        return True
    day = matcher.day(words, today)
    if day is None:
        m = matcher.match(words, options=None, state="item", question=True, today=today, now=review_mcp._local_now(cfg))
        if m is None or m.kind not in ("yes", "no"):
            return False
    out.question = None
    if q.get("front") != front:
        out.set("dropped", "lapsed")
        out.reply = [SAID["lapsed"]]
        return True
    if day is None and m.kind == "yes":
        out.set("asked", "again")                            # "yes" is not a day: the question again, as it stands
        out.question = session.KEEP
        out.again = {"seq": q["seq"], "ask": q.get("ask"), "kind": "day"}
        out.reply = [q.get("ask")]
        return True
    if day is None:
        out.set("answered", "no")
        out.reply = [SAID["day_no"]]
        return True
    out.set("answered", "later")
    _act(ctx, reader, cfg, out, matcher.Match("decide", option="later", day=day, words=norm), key=key, front=front, e=e,
         scope=scope, by=by, session_id=session_id)
    return True


def _sure_yes(by: str, norm: str, heard: Heard | None, low: float = LOW_LOGPROB) -> bool:
    """Whether a yes answers a pending question (ruling 10): a typed or tapped one always; a spoken one only when its words
    are a plain yes (`match.YES_PLAIN`, never a soft "okay" or "right") and the ear was sure of them (a logprob, not under
    `low`: review.aloud.tune.low_logprob, LOW_LOGPROB by default; none at all is not sure). A no always counts: it stages nothing."""
    if by != "voice":
        return True
    lp = heard.logprob if heard is not None else None
    return norm in matcher.YES_PLAIN and lp is not None and lp >= low


def _tool(fn, ctx, args):
    """A review tool as mcp_server runs it (`review_mcp.guarded`): its answer, or the ToolError's sentence as {"error"}.
    `session.Dropped` from the guard propagates."""
    try:
        return review_mcp.guarded(fn)(ctx, args)
    except mcp_server.ToolError as x:
        return {"error": str(x)}


def _answer(out: _Out, res: dict, front, *, args: dict, kind: str) -> None:
    """The reply from a tool's answer (`elsewhere` is never said: the screen is this page)."""
    if "error" in res:
        err = res["error"]
        if err in (review_mcp.SAID["no_pass"], review_mcp.SAID["ended"]):      # the tools' words for a client that starts one
            err = SAID["no_undo"] if kind == "undo" else SAID["no_review"]
        out.reply = [err]
        return
    if res.get("data") or res.get("from_others"):
        out.others = True                                    # the data mark travels with what is said
    st = res.get("status")
    if st == "confirm":
        ask = res.get("ask") or ""
        out.question = {"kind": "apply" if kind == "apply" else "decide", "args": args, "token": res.get("confirm"), "ask": ask, "front": front}
        out.reply = [res.get("say"), ask]
    elif st == "staged":
        out.reply = [res.get("said"), res.get("replaced"), res.get("say")]
    elif st in ("changed", "settled"):
        out.reply = [res.get("say")]
        out.reread = True
    else:
        out.reply = [res.get("say")]
        if kind == "apply" and st == "applied" and res.get("batch_id") is not None:
            out.applied = {"batch_id": res["batch_id"]}


def _act(ctx, reader, cfg, out: _Out, m: matcher.Match, *, key, front, e, scope, by, session_id) -> None:
    """Step 6: the match acted on, by kind."""
    k = m.kind
    scope["front"] = front
    typed = by == "typed"
    if k == "decide":
        args = {"ref": key, "decision": m.option}
        if m.day is not None:
            args["day"] = m.day
        _decide(ctx, out, args, key, front, typed=typed, session_id=session_id)
        if m.option == "later" and m.day is None and out.reply == [review_mcp.SAID["which_day"]]:
            out.set("asked", "later")                        # "Which day?" is a question the next words answer (ruling 24)
            out.question = {"kind": "day", "front": front, "ask": out.reply[0]}
    elif k == "beside":
        _decide(ctx, out, {"ref": key, m.option: m.on}, key, front, typed=typed, session_id=session_id)
    elif k == "remind":
        _decide(ctx, out, {"ref": key, "remind_at": m.at}, key, front, typed=typed, session_id=session_id)
    elif k == "remind_unclear":
        out.reply = [review_mcp.SAID["bad_remind"]]
    elif k == "move":
        frm = key or (front[len("checkpoint:"):] if isinstance(front, str) and front.startswith("checkpoint:") else front)
        _answer(out, _tool(review_mcp.next_, ctx, {"move": m.move, "from": frm}), front, args={}, kind="move")
    elif k == "continue":
        _answer(out, _tool(review_mcp.next_, ctx, {"move": "continue"}), front, args={}, kind="move")
    elif k == "repeat":
        out.reread = True
    elif k == "more":
        _answer(out, _tool(review_mcp.more, ctx, {"ref": key, "what": "all"}), front, args={}, kind="more")
    elif k == "undo":
        if key is not None and _undo_claude(ctx, out, key, front, scope=scope, session_id=session_id):
            return
        scope["front"] = None
        _answer(out, _tool(review_mcp.undo, ctx, {}), front, args={}, kind="undo")
    elif k == "apply":
        scope["front"] = None
        _answer(out, _tool(review_mcp.apply, ctx, {}), front, args={}, kind="apply")
    elif k == "status":
        scope["front"] = None
        _answer(out, _tool(review_mcp.status, ctx, {}), front, args={}, kind="status")
    elif k == "pause":
        out.reply = [session.SAID["paused"]]
        out.pause = True
    elif k == "stop":
        staged = review_mcp._decisions(tray.summary(reader), staged=True) or review_mcp.SAID["nothing_staged"]
        out.reply = [SAID["stopped"].format(staged=staged)]
        out.stop = True
    elif k == "yes":
        choices = review_mcp._choices(e) if e else ""
        out.reply = [review_mcp.SAID["no_rec"].format(choices=choices) if choices else SAID["nothing_asked"]]
    elif k == "no":
        out.reply = [SAID["nothing_asked"]]


def of_item(k: str, e: dict, m: dict, key) -> bool:
    """A tray row of the Review item `key`: what the assistant's tools can touch on it (its decision, its edits, its due date,
    a note, a reminder, a link to it, a card's own row)."""
    key = _item_key(key)
    if not key or not isinstance(e, dict):
        return False
    if m.get("decides") == key:
        return True
    n = key[2:]
    if not n.isdigit():
        return False
    if key.startswith("s:"):
        return k == f"e:{n}"
    f = e.get("fields") if isinstance(e.get("fields"), dict) else {}
    tid = int(n)
    return k == n or k.startswith(n + ":") or e.get("task_id") == tid or f.get("other") == tid or f.get("into") == tid


def group_ids(conn, front) -> list[int]:
    """The task ids of the group `front` names, as the live pass holds them (`review_pass_items.members_json`); [] for any other
    front, no live pass or unreadable members. The one reading of "a member of the group in front" (the aloud server's front
    check, the claim check's tray read). Reads only."""
    if not (isinstance(front, str) and front.startswith("g:")):
        return []
    p = review_pass.live(conn)
    r = conn.execute("SELECT members_json FROM review_pass_items WHERE pass_id = ? AND key = ?", (p["id"], front)).fetchone() if p else None
    try:
        ids = json.loads(r[0] or "[]") if r else []
    except ValueError:
        return []
    return [i for i in ids if type(i) is int] if isinstance(ids, list) else []


def front_keys(conn, front) -> list[str]:
    """The item keys "the item in front" stands for: the front itself and, for a group, each member's `t:<id>` (`group_ids`).
    A tray row is on the item in front when `of_item` takes it for one of them. Reads only."""
    return ([front] if _item_key(front) else []) + [f"t:{i}" for i in group_ids(conn, front)]


def _claude_here(w, key: str, session_id: int) -> list:
    """The rows Claude staged on `key` as the newest answer (A9, Ruling 27): origin `assistant`, of that item, above the
    newest row that decides anything, and only after a Claude turn of this session on that item; and only while the tray's
    newest write is Claude's (one of those rows carries the tray's current revision: M4, Ruling 27 in full). Once anything
    was written to the tray after them (a row put, changed or deleted by anyone), [] and "undo" is the old one. Reads only."""
    if w.execute("SELECT 1 FROM aloud_turns WHERE session_id = ? AND how = 'claude' AND front = ? LIMIT 1", (session_id, key)).fetchone() is None:
        return []
    snap = tray.read(w)
    rows = snap["entries"]
    newest = max([int(m.get("rev") or 0) for _, _, m in rows if m.get("decides")] or [0])
    mine = [(k, e, m) for k, e, m in rows if m.get("origin") == "assistant" and int(m.get("rev") or 0) > newest and of_item(k, e, m, key)]
    if not mine or max(int(m.get("rev") or 0) for _, _, m in mine) != int(snap["rev"]):
        return []
    return mine


def _undo_claude(ctx, out: _Out, key: str, front, *, scope, session_id: int) -> bool:
    """"undo" right after a Claude turn staged changes on the item in front (A9, Ruling 27): those rows are taken back in one
    guarded write, as the owner's own take-back (origin `said`), and nothing else; a second "undo" takes back the decision
    before, as before. False when Claude staged nothing there as the newest answer."""
    if not _claude_here(ctx.conn, key, session_id):
        return False
    scope["front"] = front
    with review_mcp._tx(ctx) as w:
        rows = _claude_here(w, key, session_id)
        if not rows:
            return False
        today = review_mcp._today(ctx)
        words = [x for x in (review_mcp.speakable(p, 120, today) for k, e, m in rows for p in review_mcp._claude_words(k, e, m, today)) if x]
        tray.write(w, [{"del": k} for k, _, _ in rows], "said")
    parts = words[:review_mcp.CLAUDE_PARTS] + ([review_mcp.SAID["and_more"]] if len(words) > review_mcp.CLAUDE_PARTS else [])
    out.reply = [SAID["took_back_claude"].format(parts=", ".join(parts) or review_mcp.SAID["s_other"])]
    return True


def _catch_up(ctx, cfg, today, key: str) -> None:
    """When the stored cursor lags what the screen draws (the group in front collapsed to its one task, so the View has
    that task in front while `session.front_of` still names the group), the pass is written where the View is (a `goto` the item on the
    screen, by `aloud`: no step forward, its arrival stamped), inside one guarded write. Without it the tool would take
    an item the owner has heard read out for one never in front, and ask "not looked at yet". Nothing is written when
    the stored cursor is already there."""
    if session.front_of(ctx.conn) == key:
        return
    try:
        with review_mcp._tx(ctx) as w:
            if session.front_of(w) == key or front_seen(w, cfg, today) != key:
                return
            row = review_pass.live(w)
            if row is None:
                return
            try:
                review_pass.move(w, cfg, today, row["id"], "goto", key=key, by=ctx.driver)
            except (review_pass.Refused, review_pass.NoPass, review_pass.Ended):
                w.rollback()
    except sqlite3.OperationalError as x:        # busy: the decision that follows says so in its own words
        if not _busy(x):
            raise


def _busy(x: Exception) -> bool:
    return "locked" in str(x) or "busy" in str(x)


def _typed_read(ctx, session_id: int, key: str) -> bool:
    """A typed answer is about the item on the screen (the lead's call, moved after the match by ruling 11): before a
    decision typed on the item in front, it is recorded as read for the driver `aloud` (`session.said`, as POST
    /api/aloud/said does) on a writer of the turn's own, the guard inside each of its two writes. False when the database
    was busy (the caller says so, as the tools do); a guard's Dropped propagates."""
    w = ctx.writer()
    try:
        session.said(w, ctx.cfg, review_mcp._today(ctx), session_id, key, write=_said_write(w, ctx.guard))
        return True
    except sqlite3.OperationalError as x:
        if not _busy(x):
            raise
        return False
    finally:
        with contextlib.suppress(Exception):
            w.close()


def _decide(ctx, out: _Out, args: dict, key, front, *, typed: bool, session_id: int) -> None:
    if key is None:
        out.reply = [review_mcp.SAID["not_in"]]
        return
    if typed and not _typed_read(ctx, session_id, key):
        out.reply = [review_mcp.SAID["busy"]]
        return
    _catch_up(ctx, ctx.cfg, review_mcp._today(ctx), key)
    _answer(out, _tool(review_mcp.decide, ctx, args), front, args=args, kind="decide")


@dataclasses.dataclass(frozen=True)
class HandOff:
    """What `hand_off` answers: `ok` (the Claude turn is open; also the object's truth value), `why` the turn was dropped
    (session.Dropped's why, or "busy": a Claude turn was still open), and `reply`, what the say then answers instead
    (SAID["busy_claude"] for busy, SAID["moved"] for a spoken turn whose item moved, else nothing)."""
    ok: bool
    why: str | None = None
    reply: list = dataclasses.field(default_factory=list)

    def __bool__(self) -> bool:
        return self.ok


def hand_off(db: str, cfg: dict, today: date, *, session_id: int, seq: int, presses: int, front, t0: float | None = None) -> HandOff:
    """A sentence (`take` answered `sentence`) goes to Claude: in ONE guarded write on a connection of its own, the stage-3
    guard (the session live, this turn the newest, no press since it opened, the front unchanged or as the View draws it,
    and not past SAY_LATE_S from `t0`), then `session.open_claude` and the turn row `how = 'claude'` with `presses`; a
    typed sentence on an item also counts that item as read out for the driver `aloud` (`session.read_out`, the entry
    built before the write: he is looking at it and typed about it; a spoken one never does). A Claude turn still open on
    the session row is never replaced: the sentence is dropped as `busy` (its tool calls would pass the guard as the new
    turn's). `HandOff(ok=True)` when written. On a drop nothing is opened, the turn is recorded dropped with its why on a
    fresh writer, and the answer carries the why and what to say. Never the API's shared connection, never the assistant."""
    why, by = None, None
    w = connect(db)
    try:
        r = w.execute("SELECT by FROM aloud_turns WHERE session_id = ? AND seq = ?", (session_id, seq)).fetchone()
        by = r[0] if r is not None else None
        key = _item_key(front)
        e = review_pass.entry(w, cfg, today, key) if by == "typed" and key else None     # reads only, before the write
        try:
            begin_write(w)
            if t0 is not None and clock() - t0 > SAY_LATE_S:
                raise session.Dropped("late")
            session.guard(w, session_id, seq, presses, front, seen_front=lambda: front_seen(w, cfg, today))
            if session.claude_turn(w, session_id) is not None:
                raise session.Dropped("busy")
            session.open_claude(w, session_id, seq, presses, front)
            w.execute("UPDATE aloud_turns SET how = 'claude', what = NULL, presses = ? WHERE session_id = ? AND seq = ?", (presses, session_id, seq))
            if e is not None:
                session.read_out(w, today, session_id, key, e)
            w.commit()
            return HandOff(True)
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
    _record_dropped(db, session_id, seq, why)
    say = [SAID["busy_claude"]] if why == "busy" else [SAID["moved"]] if why == "moved" and by == "voice" else []
    return HandOff(False, why, say)


def _record_dropped(db: str, session_id: int, seq: int, why: str) -> None:
    """The turn's row as dropped with its why, on a fresh writer; the question is left as it is."""
    w = connect(db)
    try:
        session.close_turn(w, session_id, seq, how="dropped", what=why)
        w.commit()
    except BaseException:
        with contextlib.suppress(Exception):
            w.rollback()
        raise
    finally:
        with contextlib.suppress(Exception):
            w.close()


def ending(db: str, cfg: dict, today: date) -> str:
    """What Review aloud says at the end (Ruling 10; the connector's `review_mcp._ending` asks its own question and stays):
    "That's everything. Two decisions: two kept. Say apply to apply them, or stop to leave them for the screen.", or
    "That's everything. Nothing is staged." A plain yes there is apply (`match`), which reads back and asks. Reads only,
    on a connection of its own."""
    c = connect(db)
    try:
        dec = review_mcp._decisions(tray.summary(c))
    finally:
        with contextlib.suppress(Exception):
            c.close()
    return SAID["end_staged"].format(staged=dec) if dec else SAID["end_nothing"]
