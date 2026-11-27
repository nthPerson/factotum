"""Task stats 1v, Task 3: the free fast path of stats by voice. The fixed questions ("how was my week", "how is my follow
through", "how many did I finish in October") and their follow-ups ("and last month", "compared with October", "split that
by project") answered at once by the matcher, in Talk (Assist mode) and in Review aloud after Review's own table answered
nothing (the numbers, then the item's own question; Review mode, its item and its cursor as they were). A Review-only
session takes nothing new, and Review's own words are taken first, key for key. The world is `tests/stats_world.py`'s,
made up."""
import re
import shutil
from datetime import datetime
from pathlib import Path

import pytest

import stats_world as W
from test_assist_turn import _said_script_words

from factotum import definitions, followups, review_mcp as RM, review_pass as P, review_queue, spoken, stats_voice as V, tray
from factotum.aloud import assist as A, clips, core, focus as F, match as M, session as S, state as ST, turns as T
from factotum.db import connect, init_db
from factotum.speech import Heard

TODAY = W.TODAY                          # 2026-11-26, a Thursday
NOW = datetime(2026, 11, 26, 10, 0)
BY = "page · Desk"
SPAN = "last month"


@pytest.fixture(autouse=True)
def _days(monkeypatch):
    monkeypatch.setattr(review_queue, "today", lambda cfg: TODAY)
    monkeypatch.setattr(definitions, "today", lambda cfg: TODAY)
    monkeypatch.setattr(RM, "_local_now", lambda cfg: NOW)


@pytest.fixture
def db(tmp_path, cfg):
    p = tmp_path / "stats.db"
    c = connect(p)
    init_db(c)
    W.build(c, cfg)
    c.close()
    return p


class Sess:
    """A live voice session on the world, driven as the say route drives it: a turn opened, then core.turn."""

    def __init__(self, db, cfg, mode="assist", review=False):
        self.db, self.cfg, self.seq = str(db), cfg, 0
        c = connect(db)
        if review:
            P.begin_or_resume(c, cfg, TODAY, by=BY)
        self.sid = S.start(c, "Desk", mode=mode)[0]["id"]
        c.commit()
        c.close()

    def read(self, fn, *a, **kw):
        c = connect(self.db)
        try:
            return fn(c, *a, **kw)
        finally:
            c.close()

    def row(self):
        return self.read(lambda c: dict(c.execute("SELECT * FROM aloud_sessions WHERE id = ?", (self.sid,)).fetchone()))

    def front(self):
        if self.row()["mode"] == "assist":
            cur = self.read(F.current, self.cfg, TODAY, self.sid)
            return cur["token"] if cur else None
        return self.read(T.front_seen, self.cfg, TODAY)

    def open(self, by="typed"):
        self.seq += 1
        front = self.front()
        c = connect(self.db)
        t = S.open_turn(c, self.sid, self.seq, front, by)
        c.commit()
        c.close()
        return self.seq, t["presses"], front

    def say(self, words, by="typed", **kw):
        seq, presses, front = self.open(by)
        heard = Heard(words, -0.2, 900, 120) if by == "voice" else None
        return core.turn(self.db, self.cfg, TODAY, session_id=self.sid, seq=seq, presses=presses, front=front, by=by,
                         heard=heard, text=words if by == "typed" else None, **kw)

    def asks(self):
        return self.read(lambda c: [tuple(r) for r in c.execute("SELECT seq, by, ask_json FROM assistant_stats WHERE session_id = ? ORDER BY id",
                                                                (self.sid,))])

    def state(self):
        return self.read(ST.state_of, self.cfg, TODAY, self.sid)


def _fill(pattern):
    return pattern.replace("<span>", SPAN)


def _said(cfg, db, a):
    return V.answer(cfg, TODAY, a, str(db))


def _resolved(cfg, figure, span, split="none"):
    a, problem = V.resolve(cfg, TODAY, figure, {"period": span} if span else None, split=split)
    assert problem is None, problem
    return a


def _guarded(say):
    return [x for x in (T._last_guard(s) for s in say) if x]


# --- Talk ---------------------------------------------------------------------------------------------------------------

def test_each_fixed_question_is_answered_in_talk(db, cfg):
    s = Sess(db, cfg)
    for pattern, (figure, own) in M.STATS_ASKS.items():
        words = _fill(pattern)
        before = len(s.asks())
        out = s.say(words)
        assert (out.turn["how"], out.turn["what"]) == ("matched", "stats"), words
        span = SPAN if "<span>" in pattern else own
        a = _resolved(cfg, figure, span, "project" if figure == "effort" else "none")   # fix round: effort by project
        assert a.split == ("project" if figure == "effort" else "none"), words
        said = _said(cfg, db, a)
        assert said["refused"] is None and said["say"], words
        assert out.reply == _guarded(said["say"]), words
        assert out.list is None and out.focus is None and out.question is None, words
        rows = s.asks()
        assert len(rows) == before + 1 and rows[-1][:2] == (s.seq, "fast") and V.from_json(rows[-1][2]) == a, words
    assert s.read(lambda c: tray.read(c)["entries"]) == []
    assert s.row()["mode"] == "assist" and s.row()["walk_id"] is None
    # "what did I work on" names the projects first (fix round 1: the guide's "Where estimated effort went, by project.")
    out = s.say("what did I work on")
    assert out.reply[1].startswith("Most went to Project") and "Project" in out.reply[1].split("then")[1], out.reply


def test_in_review_aloud_the_numbers_then_the_items_question(db, cfg):
    s = Sess(db, cfg, mode="review", review=True)
    front = s.front()
    assert isinstance(front, str) and not front.startswith("checkpoint:") and front not in ("end", "empty", "none")
    asked = s.say("drop", by="voice")                              # never read out: "Drop it? Yes or no." stands
    assert asked.question is not None and asked.question["ask"], asked
    where = lambda c: (lambda v: (v["cursor_key"], v["rev"], v["state"]))(P.view(c, cfg, TODAY))
    cursor = s.read(where)
    out = s.say("how was my week", showing=asked.question["seq"])
    a = _resolved(cfg, "flow", "this week")
    entry = s.read(P.entry, cfg, TODAY, front)
    question = RM.speakable(entry["spoken"]["question"], clips.MAX_CHARS, TODAY)
    assert question
    assert (out.turn["how"], out.turn["what"]) == ("matched", "stats")
    assert out.reply == _guarded(_said(cfg, db, a)["say"]) + [question]
    assert out.question is None and s.read(S.question, s.sid) is None      # the standing question is gone after it, as today
    assert s.row()["mode"] == "review" and s.row()["walk_id"] is None and s.row()["list_walk_id"] is None
    assert s.front() == front and s.read(where) == cursor and cursor[0] == front
    assert [r[:2] for r in s.asks()] == [(s.seq, "fast")]
    assert s.read(lambda c: tray.read(c)["entries"]) == []          # the asked drop staged nothing, the numbers nothing
    # a follow-up there builds on it, and the item's question follows again
    out = s.say("and last month")
    b, _ = V.follow(cfg, TODAY, a, "span", "last month")
    assert out.reply == _guarded(_said(cfg, db, b)["say"]) + [question] and s.row()["mode"] == "review"


def test_a_review_only_session_takes_nothing_new_for_stats(db, cfg, tmp_path):
    phrases = [_fill(p) for p in M.STATS_ASKS] + [_fill(p) for p in M.STATS_FOLLOW]
    st =ST.MatchState(mode="review", assist_ok=False, question=None, review={"state": "item", "options": None}, focus=None,
                       list=None, stepping=False, card=None, projects={}, stats=True)
    for w in phrases:                                              # match_in IS match there, the stats flag set or not
        assert M.match_in(w, st, today=TODAY, now=NOW) == M.match(w, options=None, state="item", question=False, today=TODAY,
                                                                   now=NOW), w
    other =tmp_path / "twin.db"
    shutil.copy(db, other)
    a, b = Sess(db, cfg, mode=None, review=True), Sess(other, cfg, mode=None, review=True)
    for w in ["how was my week"] + phrases:
        sa, pa, fa = a.open()
        sb, pb, fb = b.open()
        assert fa == fb
        got = core.turn(a.db, cfg, TODAY, session_id=a.sid, seq=sa, presses=pa, front=fa, by="typed", text=w)
        want = T.take(b.db, cfg, TODAY, session_id=b.sid, seq=sb, presses=pb, front=fb, by="typed", text=w)
        assert got.turn == {"seq": sa, "how": want["how"], "what": want["what"], "heard": want["heard"]}, w
        assert (got.reply, got.question, got.reread, got.pause, got.stop, got.applied) == \
            (want["reply"], want["question"], want["reread"], want["pause"], want["stop"], want["applied"]), w
    assert a.asks() == [] and a.row()["mode"] == "review" and a.state().stats is False


# --- ADVERSARIAL: Review's own words are Review's, key for key ------------------------------------------------------------

def _golden_words():
    src = (Path(__file__).parent / "review_parity.py").read_text()
    return sorted(set(re.findall(r'\.turn\("([^"]+)"', src)))


def _option_sets():
    t = lambda *ids: [{"id": i, "words": spoken.TEMPLATES["o_card_dismiss" if i == "dismiss" else f"o_{i}"]} for i in ids]
    return [t("rec", "done", "keep", "later", "drop", "pin", "longterm"), t("create", "dismiss"), t("keep_all", "drop"),
            t(*followups.ANSWERS["took"]), t(*followups.ANSWERS["dropped"])]


def _states():
    out = []
    for opts in _option_sets():
        for stats in (False, True):
            out.append(ST.MatchState(mode="review", assist_ok=True, question=None, review={"state": "item", "options": opts},
                                     focus=None, list=None, stepping=False, card=None, projects={}, stats=stats))
    heard = {"kind": "task", "open": True, "heard": True}
    lst = {"n": 3, "read": 3, "page_left": True, "view": "due", "takes_window": True}
    out.append(ST.MatchState(mode="assist", assist_ok=True, question=None, review=None, focus=heard, list=lst, stepping=True,
                             card=None, projects={}, stats=True))
    return out


def test_review_takes_its_own_words_first():
    said = [w for _, w in _said_script_words()]
    golden = _golden_words()
    assert len(said) > 60 and {"keep", "next", "later friday", "apply"} <= set(golden)
    answers = set()
    for i in set(followups.ANSWERS["took"]) | set(followups.ANSWERS["dropped"]):
        answers |= set(M.SYNONYMS.get(i, ())) | {M._clean(spoken.TEMPLATES[f"o_{i}"].lower())}
    assert {"a few days", "two weeks", "a week", "no idea"} <= answers
    for st in _states():
        for w in said + golden + sorted(answers):
            got = M.match_in(w, st, today=TODAY, now=NOW)
            assert not (isinstance(got, M.Ask) and got.kind == "stats"), (w, st.mode, st.stats, got)
    # and Review's table answers a follow-up's answer word as it did (the first match, before any stats row)
    took = _states()[7]
    assert M.match_in("a few days", took, today=TODAY, now=NOW) == M.match("a few days", options=took.review["options"],
                                                                         state="item", question=False, today=TODAY, now=NOW)


# --- the follow-ups -----------------------------------------------------------------------------------------------------

def test_what_about_this_week_has_two_readings():
    lst = {"n": 3, "read": 3, "page_left": True, "view": "due", "takes_window": True}
    st = ST.MatchState(mode="assist", assist_ok=True, question=None, review=None, focus={"kind": "task", "open": True, "heard": True},
                       list=lst, stepping=False, card=None, projects={})
    import dataclasses
    after = M.match_in("what about this week", dataclasses.replace(st, stats=True), today=TODAY, now=NOW)
    assert after == M.Ask("stats", "span", span="this week", words="what about this week")
    plain = M.match_in("what about this week", st, today=TODAY, now=NOW)
    assert (plain.kind, plain.what, plain.window) == ("ref", "what_about", "this week")
    # "and after that" is no span: the reference, stats answer or not
    for flag in (True, False):
        r = M.match_in("and after that", dataclasses.replace(st, stats=flag), today=TODAY, now=NOW)
        assert (r.kind, r.what) == ("ref", "next"), flag
    # a span still to come is no stats span: the list's window
    r = M.match_in("what about next week", dataclasses.replace(st, stats=True), today=TODAY, now=NOW)
    assert (r.kind, r.what) == ("ref", "what_about")


def test_follow_ups_build_on_the_last_ask(db, cfg):
    s = Sess(db, cfg)
    s.say("how was my week")
    a = _resolved(cfg, "flow", "this week")
    assert s.state().stats is True and s.state().stats == s.read(V.just_answered, s.sid)
    # moved on purpose by 1v's fix pass (L5): last month IS October, so the comparison is with this month; "compared with
    # last month" after "and last month" is the same span, said so and stored never (checked first)
    s.say("and last month")
    n = len(s.asks())
    out = s.say("compared with last month")
    assert (out.turn["how"], out.turn["what"]) == ("matched", "stats") and out.reply == ["That is the same span."], out.reply
    assert len(s.asks()) == n
    s.say("how was my week")
    for words, what, span in (("and last month", "span", "last month"), ("compared with this month", "compare", "this month"),
                              ("split that by project", "split_project", None)):
        out = s.say(words)
        b, problem = V.follow(cfg, TODAY, a, what, span)
        assert problem is None, (words, problem)
        assert (out.turn["how"], out.turn["what"]) == ("matched", "stats"), words
        assert out.reply == _guarded(_said(cfg, db, b)["say"]), words
        assert s.read(V.last, s.sid) == b, words
        a = b
    assert (a.period, a.split, a.against) == ("last_month", "project", None)
    # after "what did I work on" (effort, by project since fix round 1) "split that by project" is the by-project answer
    # again, which is true; a comparison of effort is refused: said so, nothing stored, and the follow-ups end
    first = s.say("what did I work on")
    out = s.say("split that by project")
    assert (out.turn["how"], out.turn["what"]) == ("matched", "stats") and out.reply == first.reply
    assert s.read(V.last, s.sid).split == "project"
    n = len(s.asks())
    out = s.say("compared with October")
    assert (out.turn["how"], out.turn["what"]) == ("matched", "stats")
    assert out.reply == [spoken.TEMPLATES["st_v_no_compare"]] and len(s.asks()) == n
    assert s.state().stats is False == s.read(V.just_answered, s.sid)
    # a view in between ends them too; a turn not understood does not
    s.say("how was my month")
    s.say("blursday wobble")
    assert s.state().stats is True == s.read(V.just_answered, s.sid)
    s.say("what's overdue")
    assert s.state().stats is False == s.read(V.just_answered, s.sid)
    out = s.say("and last month")
    assert out.turn["what"] != "stats"


def test_an_engine_fault_is_a_miss_never_a_failed_turn(db, cfg, tmp_path, monkeypatch, capsys):
    """1v fix pass (M2): an exception from the stats plan is not understood, with one stderr line naming its type. In Review
    mode Review's own answer stands exactly as `turns.take` gives it."""
    def boom(*a, **kw):
        raise RuntimeError("the engine fell over")
    monkeypatch.setattr(A, "stats_plan", boom)
    out = Sess(db, cfg).say("how was my week")
    assert out.turn["what"] != "stats" and out.turn["how"] != "matched", out.turn
    other = tmp_path / "twin.db"
    shutil.copy(db, other)
    a, b = Sess(db, cfg, mode="review", review=True), Sess(other, cfg, mode=None, review=True)
    sa, pa, fa = a.open()
    sb, pb, fb = b.open()
    got = core.turn(a.db, cfg, TODAY, session_id=a.sid, seq=sa, presses=pa, front=fa, by="typed", text="how was my week")
    want = T.take(b.db, cfg, TODAY, session_id=b.sid, seq=sb, presses=pb, front=fb, by="typed", text="how was my week")
    assert (got.turn["how"], got.turn["what"], got.reply) == (want["how"], want["what"], want["reply"])
    assert capsys.readouterr().err.count("factotum: stats by voice: RuntimeError") == 2


def test_the_stats_flag_costs_a_review_only_say_nothing(db, cfg):
    """The flag is folded into state_of's one read of the session row and computed only for a session with assist_ok 1: no
    statement more in either mode (test_assist_match's bound holds); for assist_ok 0 the column is NULL even when the
    session's rows would make it true."""
    counts, made = [], []
    for mode in (None, "review"):                                  # one live session at a time: a start ends the one before
        s = Sess(db, cfg, mode=mode, review=mode is None)
        made.append(s)
        c = connect(s.db)
        c.execute("PRAGMA query_only = ON")
        seen = []
        c.set_trace_callback(seen.append)
        ST.state_of(c, cfg, TODAY, s.sid, front=s.front())
        c.set_trace_callback(None)
        c.close()
        counts.append([x for x in seen if not x.startswith(("PRAGMA", "BEGIN", "COMMIT"))])
    only, may = made
    assert len(counts[0]) > 5 and len(counts[0]) == len(counts[1]) and counts[0][1:] == [x.replace(f"= {may.sid}", f"= {only.sid}") for x in counts[1][1:]]
    assert sum("assistant_stats" in x for x in counts[1]) == 1 and "assistant_stats" in counts[1][0]
    c = connect(db)
    for s in (only, may):                                          # the rows that make the flag true, for both sessions
        c.execute("INSERT INTO aloud_turns (session_id, seq, by, how, at) VALUES (?, 1, 'typed', 'matched', '2026-11-26T10:00:00+00:00')", (s.sid,))
        V.store(c, s.sid, 1, "fast", _resolved(cfg, "flow", None))
    c.commit()
    flags = {s.sid: c.execute(ST._ROW, (s.sid,)).fetchone()[6] for s in (only, may)}
    c.close()
    assert flags == {only.sid: None, may.sid: 1}
    assert may.state().stats is True
