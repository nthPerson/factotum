"""Review aloud, part 3, task 7 (listening): one turn. What the owner said (heard by the ear), typed, or tapped as a yes /
no is matched in Python, acted on through the review tools' own functions as the owner's word (origin `said`, driver
`aloud`), and answered with the server's own sentences, the pending question and the record of the turn. Every write a
tool makes runs the session's guard inside it, so a turn the owner has tapped past, or one about an item no longer on the
screen, is dropped there; noise is nothing; a close heard faintly is asked first; a typed line is about the item on the
screen. `take` opens connections of its own and closes every one."""
import copy
import json
import sqlite3
from datetime import date, datetime

import pytest

from stage4_helpers import mk
from test_review_groups import new

from factotum import config as C, review_mcp as RM, review_pass as P, review_queue, tray
from factotum.aloud import session as S, turns as T
from factotum.db import begin_write, connect, init_db
from factotum.speech import Heard

D = date(2026, 11, 19)                   # Review's day: a Thursday
BY = "page · Desk"
NAMES = {1: "Plain task one", 2: "Plain task two", 3: "Plain task three", 4: "Plain task four"}
CHOICES = "done, keep, later, with a day, or drop"


@pytest.fixture(autouse=True)
def _reviews_day(monkeypatch):
    monkeypatch.setattr(review_queue, "today", lambda cfg: D)
    monkeypatch.setattr(RM, "_local_now", lambda cfg: datetime(2026, 11, 19, 8, 30))


def world(c, hard=False):
    """Four new tasks (each suggests Keep) and one fading task (no suggested answer); with `hard`, a new task with a firm
    date tomorrow, first in Review's order."""
    for i, n in NAMES.items():
        mk(c, i, name=n, created_at="2026-11-18T20:00:00+00:00", last_mention_at="2026-11-18")
    mk(c, 5, name="Old fading thing", last_reviewed_at="2026-09-01", last_mention_at="2026-09-01")
    if hard:
        mk(c, 6, name="Book the lab", hard=1, due="2026-11-20", created_at="2026-11-18T20:00:00+00:00", last_mention_at="2026-11-18")


class Aloud:
    """A pass begun on the world (by the page) and a live aloud session; turns opened as the say route opens them."""

    def __init__(self, db, cfg):
        self.db, self.cfg, self.seq = str(db), cfg, 0
        c = connect(db)
        P.begin_or_resume(c, cfg, D, by=BY)
        self.sid = S.start(c, "Desk")[0]["id"]
        c.commit()
        c.close()

    def conn(self):
        return connect(self.db)

    def front(self):
        c = self.conn()
        try:
            return T.front_seen(c, self.cfg, D)
        finally:
            c.close()

    def open(self, by="typed", front=None):
        self.seq += 1
        front = self.front() if front is None else front
        c = self.conn()
        t = S.open_turn(c, self.sid, self.seq, front, by)
        c.commit()
        c.close()
        return self.seq, t["presses"], front

    def take(self, seq, presses, front, by="typed", **kw):
        return T.take(self.db, self.cfg, D, session_id=self.sid, seq=seq, front=front, presses=presses, by=by, **kw)

    def turn(self, by="typed", front=None, **kw):
        seq, presses, front = self.open(by, front)
        return self.take(seq, presses, front, by=by, **kw)

    def read_out(self, key):
        """The page heard `key` to its end (POST /api/aloud/said)."""
        c = self.conn()
        try:
            assert S.said(c, self.cfg, D, self.sid, key) is True
            c.commit()
        finally:
            c.close()

    def entries(self):
        c = self.conn()
        try:
            return tray.read(c)["entries"]
        finally:
            c.close()

    def question(self):
        c = self.conn()
        try:
            return S.question(c, self.sid)
        finally:
            c.close()

    def turn_row(self, seq):
        c = self.conn()
        try:
            return dict(c.execute("SELECT * FROM aloud_turns WHERE session_id = ? AND seq = ?", (self.sid, seq)).fetchone())
        finally:
            c.close()

    def said_by(self):
        c = self.conn()
        try:
            return P.said_by(P.live(c), "aloud")
        finally:
            c.close()

    def setting(self, key):
        c = self.conn()
        try:
            r = c.execute("SELECT value_json FROM settings WHERE key = ?", (key,)).fetchone()
            return json.loads(r[0]) if r else None
        finally:
            c.close()


@pytest.fixture
def db(tmp_path):
    p = tmp_path / "aloud.db"
    c = connect(p)
    init_db(c)
    world(c)
    c.close()
    return p


@pytest.fixture
def a(db, cfg):
    return Aloud(db, cfg)


def decisions(a):
    """{task id: op} of the deciding rows in the tray."""
    return {int(m["decides"][2:]): e.get("op") for k, e, m in a.entries() if m.get("decides") and k == m["decides"][2:]}


# --- the owner's word --------------------------------------------------------------------------------------------

def test_keep_said_is_the_owners_word(a, cfg):
    assert a.front() == "t:1"
    out = a.turn(text="Keep.")
    assert out["how"] == "matched" and out["what"] == "keep" and out["reply"] == ["Kept."]
    assert out["question"] is None and not out["reread"] and not out["pause"] and not out["stop"] and out["applied"] is None
    rows = a.entries()
    assert [(k, e["op"], m["origin"]) for k, e, m in rows] == [("1", "keep", "said")]
    assert out["pass"]["moved_by"] == "aloud" and out["pass"]["cursor_key"] == "t:2"
    assert out["tray"]["entries"] and out["heard"] == "Keep."
    assert "t:2" not in a.said_by()                          # the page reads the next one; the tool records no `said`
    row = a.turn_row(1)
    assert row["how"] == "matched" and row["what"] == "keep" and row["heard"] == "Keep." and row["by"] == "typed"


def test_later_friday(a):
    a.read_out("t:1")
    out = a.turn(by="voice", heard=Heard("Later, Friday.", -0.4, 600, 190))
    assert out["how"] == "matched" and out["what"] == "later"
    e = {k: e for k, e, _ in a.entries()}["1"]
    assert e["op"] == "set" and e["fields"]["snoozed_until"] == "2026-11-20"
    row = a.turn_row(1)
    assert row["logprob"] == -0.4 and row["speech_ms"] == 600 and row["hear_ms"] == 190 and row["heard"] == "Later, Friday."


@pytest.mark.parametrize("yes", [True, False])
def test_a_quiet_close_is_asked_first(a, yes):
    a.read_out("t:1")
    out = a.turn(by="voice", heard=Heard("Done.", -1.4, 300, 200))
    assert out["how"] == "asked" and out["what"] == "done"
    assert out["reply"] == ["Did you say “done”? Yes or no?"] and out["question"] == {"seq": 1, "ask": "Did you say “done”? Yes or no?", "kind": "heard"}
    assert a.entries() == [] and a.question()["kind"] == "heard"
    ans = a.turn(by="tap", answer="yes" if yes else "no", question_seq=1)
    assert ans["how"] == "answered" and a.question() is None
    if yes:
        assert decisions(a) == {1: "done"} and ans["reply"] == ["Done."]
    else:
        assert ans["reply"] == ["Then nothing is staged. Say it again, or tap."] and a.entries() == []


def test_a_quiet_step_that_closes_nothing_is_staged_at_once(a):
    a.read_out("t:1")
    out = a.turn(by="voice", heard=Heard("Keep.", -1.6, 300, 200))
    assert out["how"] == "matched" and out["reply"] == ["Kept."] and decisions(a) == {1: "keep"}


def test_a_tapped_answer_to_an_old_question_has_lapsed(a):
    a.read_out("t:1")
    a.turn(by="voice", heard=Heard("Done.", -1.4, 300, 200))
    out = a.turn(by="tap", answer="yes", question_seq=7)
    assert out["how"] == "dropped" and out["what"] == "lapsed" and out["reply"] == ["That question has lapsed."]
    assert a.entries() == [] and a.question()["seq"] == 1


def test_a_risky_done_asks_through_the_aloud_row(tmp_path, cfg):
    p = tmp_path / "hard.db"
    c = connect(p)
    init_db(c)
    world(c, hard=True)
    c.close()
    a = Aloud(p, cfg)
    assert a.front() == "t:6"
    out = a.turn(text="done")
    q = a.question()
    assert out["how"] == "matched" and q["kind"] == "decide" and q["args"] == {"ref": "t:6", "decision": "done"}
    assert review_queue.RISKY["hard"] in out["question"]["ask"].lower() and out["reply"][-1] == out["question"]["ask"]
    assert a.entries() == [] and a.setting("state.review.confirm") is None and a.setting(S.CONFIRM_KEY)["token"] == q["token"]
    yes = a.turn(text="yes", showing=q["seq"])
    assert yes["how"] == "answered" and yes["what"] == "yes" and decisions(a) == {6: "done"} and yes["reply"][0] == "Done."
    assert a.question() is None and a.setting(S.CONFIRM_KEY) is None


def test_apply_by_word(a, cfg):
    a.turn(text="keep")
    out = a.turn(text="apply")
    q = a.question()
    assert out["how"] == "matched" and out["what"] == "apply" and q["kind"] == "apply"
    assert out["reply"][0].startswith("Apply one decision") and out["question"]["ask"] == out["reply"][0]
    yes = a.turn(text="yes", showing=q["seq"])
    assert yes["how"] == "answered" and yes["applied"]["batch_id"] and yes["reply"] == ["Applied. You can undo it in Factotum's History."]
    assert a.entries() == []
    c = a.conn()
    try:
        cause = json.loads(c.execute("SELECT cause_json FROM batches WHERE id = ?", (yes["applied"]["batch_id"],)).fetchone()[0])
        assert cause["applied_by"] == "said"
        assert c.execute("SELECT COUNT(*) FROM settings WHERE key = 'server.mcp_writes'").fetchone()[0] == 0
    finally:
        c.close()
    assert C.get(cfg, "server.mcp_writes", "stage") == "stage"


def test_no_to_an_apply_applies_nothing(a):
    a.turn(text="keep")
    a.turn(text="apply")
    out = a.turn(text="no", showing=a.question()["seq"])
    assert out["how"] == "answered" and out["reply"] == ["Nothing was applied; everything staged stays in the tray."]
    assert decisions(a) == {1: "keep"} and a.question() is None


# --- a turn the owner has gone past ---------------------------------------------------------------------------

def test_a_clip_about_one_item_never_decides_another(a, cfg):
    seq, presses, front = a.open(by="voice")
    assert front == "t:1"
    c = a.conn()
    P.move(c, cfg, D, P.live(c)["id"], "next", from_key="t:1", by=BY)       # the page moved on after the clip began
    c.commit()
    c.close()
    out = a.take(seq, presses, front, by="voice", heard=Heard("Done.", -0.3, 300, 100))
    assert out["how"] == "dropped" and out["what"] == "moved" and out["reply"] == [T.SAID["moved"]] and out["question"] is None
    assert a.entries() == [] and a.turn_row(seq)["how"] == "dropped"


def test_a_press_after_the_turn_opened_drops_it(a):
    seq, presses, front = a.open()
    assert presses == 0
    c = a.conn()
    begin_write(c)
    S.pressed(c)
    c.commit()
    c.close()
    out = a.take(seq, presses, front, text="keep")
    assert out["how"] == "dropped" and out["what"] == "pressed" and out["reply"] == []
    assert a.entries() == [] and a.turn_row(seq)["what"] == "pressed"


def test_a_press_while_the_tool_asks_drops_the_question(a, monkeypatch):
    """R8: a tap that lands between the tool's question and the turn's record wins: no question is stored, nothing is said,
    and the token the tool wrote does not outlive it."""
    real = RM.decide

    def decide_then_tap(ctx, args):
        out = real(ctx, args)
        c = a.conn()
        begin_write(c)
        S.pressed(c)
        c.commit()
        c.close()
        return out

    monkeypatch.setattr(RM, "decide", decide_then_tap)
    out = a.turn(by="voice", heard=Heard("Keep.", -0.3, 300, 100))          # t:1 never read out: the tool asks first
    assert out["how"] == "dropped" and out["what"] == "pressed" and out["reply"] == [] and out["question"] is None
    assert a.question() is None and a.setting(S.CONFIRM_KEY) is None and a.entries() == []


def test_a_newer_turn_drops_an_older_one(a):
    seq, presses, front = a.open()
    a.open()
    out = a.take(seq, presses, front, text="keep")
    assert out["how"] == "dropped" and out["what"] == "newer" and a.entries() == []


# --- the front as the screen draws it (R9) -----------------------------------------------------------------------

def test_front_seen_is_front_of_when_the_stored_cursor_is_current(db, cfg, tmp_path):
    a = Aloud(db, cfg)
    c = a.conn()
    try:
        assert T.front_seen(c, cfg, D) == S.front_of(c) == "t:1"
    finally:
        c.close()
    one = copy.deepcopy(cfg)
    one.setdefault("lifecycle", {})["review_cap"] = 1
    c = a.conn()
    P.move(c, one, D, P.live(c)["id"], "next", from_key="t:1", by=BY)      # one looked at: the checkpoint
    c.commit()
    try:
        assert T.front_seen(c, one, D) == S.front_of(c) == "checkpoint:t:2"
    finally:
        c.close()
    c = a.conn()
    pid = P.live(c)["id"]
    P.move(c, cfg, D, pid, "continue", by=BY)
    c.commit()
    for i in range(1, 6):
        P.decide(c, cfg, D, pid, f"t:{i}", "keep", origin="page", by=BY)
        c.commit()
    try:
        assert T.front_seen(c, cfg, D) == S.front_of(c) == "end"
    finally:
        c.close()
    e = tmp_path / "empty.db"
    c = connect(e)
    init_db(c)
    try:
        assert T.front_seen(c, cfg, D) == S.front_of(c) == "none"
        P.begin_or_resume(c, cfg, D, by=BY)
        c.commit()
        assert T.front_seen(c, cfg, D) == S.front_of(c) == "empty"
    finally:
        c.close()


@pytest.mark.parametrize("by", ["typed", "voice"])
def test_a_cursor_the_stored_row_lags_does_not_drop_the_turn(tmp_path, cfg, by):
    """R9: the group in front lost two of its three tasks outside the pass (closed by a recording): left with one, it is
    that task in its place and the View has it in front, while the stored cursor names the group until the next pass write
    (a plain task closed in front stays the cursor as gone, and so does a group that lost every task). The
    page drew what the View has and sends it as the front: "keep" is not dropped as moved, is not taken for an item never
    in front, and stages on that item."""
    p = tmp_path / "group.db"
    c = connect(p)
    init_db(c)
    world(c)
    for i, n in ((7, "Send the pilot date ranges"), (8, "Revise the billboard colours"), (9, "Deliver the slides")):
        new(c, i, rec="of_aaa", name=n)
    c.close()
    a = Aloud(p, cfg)
    c = a.conn()
    g = next(r["key"] for r in P.view(c, cfg, D)["list"] if r["key"].startswith("g:"))
    P.move(c, cfg, D, P.live(c)["id"], "goto", key=g, by=BY)
    c.commit()
    c.executemany("UPDATE tasks SET status = 'done' WHERE id = ?", [(8,), (9,)])
    c.commit()
    want = "t:7"
    try:
        assert S.front_of(c) == g and T.front_seen(c, cfg, D) == want == P.view(c, cfg, D)["cursor_key"]
    finally:
        c.close()
    if by == "voice":
        a.read_out(want)
        out = a.turn(by="voice", front=want, heard=Heard("Keep.", -0.3, 300, 100))
    else:
        out = a.turn(text="keep", front=want)
    assert out["how"] == "matched" and out["what"] == "keep" and out["reply"] == ["Kept."] and out["question"] is None
    assert decisions(a) == {int(want[2:]): "keep"}


# --- what is not an answer ------------------------------------------------------------------------------------

def test_not_understood_says_what_was_heard(a):
    a.read_out("t:1")
    a.turn(by="voice", heard=Heard("Done.", -1.4, 300, 200))
    assert a.question() is not None
    out = a.turn(text="keep it but remind me friday")
    assert out["how"] == "not_understood" and out["what"] is None
    assert out["reply"] == [f"I heard “keep it but remind me friday”, which isn't an answer here. You can say {CHOICES}, or tap."]
    c = a.conn()
    try:
        assert RM._choices(P.entry(c, a.cfg, D, "t:1")) == CHOICES
    finally:
        c.close()
    assert a.entries() == [] and a.question() is None and a.setting(S.CONFIRM_KEY) is None


def test_what_is_said_back_is_cut_and_its_quote_marks_taken_out(a):
    out = a.turn(by="voice", heard=Heard('He said "drop the whole thing" and then a great many more words after it all.', -0.3, 900, 200))
    assert out["how"] == "not_understood"
    assert out["reply"] == [f"I heard “He said drop the whole thing and then a great many more”, which isn't an answer here. "
                            f"You can say {CHOICES}, or tap."]
    assert a.entries() == []


def test_noise_is_nothing(a):
    a.read_out("t:1")
    a.turn(by="voice", heard=Heard("Done.", -1.4, 300, 200))
    q = a.question()
    out = a.turn(by="voice", heard=Heard("Thank you.", -0.2, 0, 4))
    assert out["how"] == "noise" and out["reply"] == [] and out["question"] is None
    assert a.question() == q and a.entries() == []


@pytest.mark.parametrize("soft", ["Okay.", "ok", "right", "Sure.", "correct", "that's right"])
def test_a_soft_word_with_nothing_asked_is_noise(a, soft):
    """R1: "ok" and the like are a yes only to a question; with none they are noise, never "not understood"."""
    a.read_out("t:1")
    out = a.turn(by="voice", heard=Heard(soft, -0.2, 300, 50))
    assert out["how"] == "noise" and out["reply"] == [] and a.entries() == []


def test_yes_takes_the_suggested_answer_that_was_read_out(a):
    a.read_out("t:1")
    rec = a.said_by()["t:1"]
    assert rec == {"steps": ["keep"]}
    out = a.turn(by="voice", heard=Heard("Yes.", -0.2, 300, 50))
    assert out["how"] == "matched" and out["what"] == "rec" and decisions(a) == {1: "keep"}
    assert [k for k, _, _ in a.entries()] == ["1"]
    assert a.front() == "t:2" and "t:2" not in a.said_by()
    out = a.turn(by="voice", heard=Heard("Yes.", -0.2, 300, 50))          # t:2 never read out: read back, asked first
    assert out["how"] == "matched" and out["what"] == "rec" and decisions(a) == {1: "keep"}
    assert out["reply"] == [out["question"]["ask"]] and out["reply"][0].startswith("That's Plain task two, not looked at yet.")
    assert a.question()["kind"] == "decide"


def test_a_typed_answer_counts_the_item_as_read(a):
    assert "t:1" not in a.said_by()
    out = a.turn(text="keep")
    assert out["reply"] == ["Kept."] and decisions(a) == {1: "keep"} and out["question"] is None
    assert "t:1" in a.said_by()
    out = a.turn(by="voice", heard=Heard("Keep.", -0.3, 300, 100))         # t:2 by voice, never read out: asked first
    assert out["question"] and out["reply"][-1].startswith("That's Plain task two, not looked at yet.")
    assert decisions(a) == {1: "keep"}


def test_yes_with_nothing_asked_and_no_suggestion_says_the_choices(a, cfg):
    c = a.conn()
    P.move(c, cfg, D, P.live(c)["id"], "goto", key="t:5", by=BY)
    c.commit()
    c.close()
    out = a.turn(text="yes")
    assert out["reply"] == [f"There's no suggested answer on this one. The choices: {CHOICES}."] and a.entries() == []
    out = a.turn(text="no")
    assert out["reply"] == ["Nothing is being asked right now."]


# --- the commands ------------------------------------------------------------------------------------------------

def test_next_repeat_more_undo_status_pause_and_stop(a):
    out = a.turn(text="next")
    assert out["how"] == "matched" and out["what"] == "next" and out["pass"]["cursor_key"] == "t:2"
    assert a.turn(text="repeat")["reread"] is True
    more = a.turn(text="tell me more")
    assert more["what"] == "more" and more["reply"]
    a.turn(text="keep")
    assert decisions(a) == {2: "keep"}
    undo = a.turn(text="undo")
    assert undo["what"] == "undo" and decisions(a) == {}
    assert undo["reply"] == ["Taken back the keep you made, for Plain task two."]      # a said row is not "made on the screen" (B2)
    st = a.turn(text="how many left")
    assert st["what"] == "status" and st["reply"][0].startswith("Five left")
    a.turn(text="keep")
    p = a.turn(text="pause")
    assert p["pause"] is True and p["reply"] == ["Review aloud paused. Tap Resume to go on."]
    s = a.turn(text="that's all")
    assert s["stop"] is True and s["reply"] == ["Review aloud stopped. One decision staged: one kept."]


def test_stop_with_nothing_staged(a):
    assert a.turn(text="stop")["reply"] == ["Review aloud stopped. Nothing is staged."]


# --- the sentences and the connections ---------------------------------------------------------------------------

def test_the_fixed_sentences_are_speakable(a):
    for k, s in T.SAID.items():
        x = s.format(heard="keep it but remind me friday", choices=CHOICES, staged="One decision staged: one kept.", parts="due Friday, a note added")
        assert RM.speakable(x) == x, k
    out = a.turn(text="keep it but remind me friday")
    for s in out["reply"]:
        assert RM.speakable(s) == s


def test_a_turn_closes_its_connections(a, monkeypatch):
    opened = []
    real = T.connect

    def counting(*args, **kw):
        c = real(*args, **kw)
        opened.append(c)
        return c

    monkeypatch.setattr(T, "connect", counting)
    a.turn(text="keep")
    a.turn(text="apply")
    a.turn(text="yes", showing=a.question()["seq"])
    n = len(opened)
    assert n >= 6

    def boom(ctx, args):
        raise RuntimeError("the tool broke")

    monkeypatch.setattr(RM, "decide", boom)
    with pytest.raises(RuntimeError):
        a.turn(text="keep")
    assert a.turn_row(a.seq)["how"] == "failed"
    assert len(opened) > n
    for c in opened:
        with pytest.raises(sqlite3.ProgrammingError):
            c.execute("SELECT 1")


# --- fix round 1 ---------------------------------------------------------------------------------------------------

def _apply_question(a):
    a.turn(text="keep")
    out = a.turn(text="apply")
    q = a.question()
    assert q["kind"] == "apply"
    return out, q


def test_a_faint_spoken_yes_never_applies(a):
    """Ruling 10: a spoken yes heard faintly asks the question again, exactly as it stands; a sure one applies."""
    out, q = _apply_question(a)
    token = a.setting(S.CONFIRM_KEY)
    again = a.turn(by="voice", heard=Heard("Yes.", -1.6, 300, 100), showing=q["seq"])
    assert again["how"] == "asked" and again["what"] == "again" and again["reply"] == [q["ask"]]
    assert again["question"] == {"seq": q["seq"], "ask": q["ask"], "kind": "apply"} and again["applied"] is None
    assert a.question() == q and a.setting(S.CONFIRM_KEY) == token and decisions(a) == {1: "keep"}
    row = a.turn_row(a.seq)
    assert row["how"] == "asked" and row["what"] == "again"
    yes = a.turn(by="voice", heard=Heard("Yes.", -0.3, 300, 100), showing=q["seq"])
    assert yes["how"] == "answered" and yes["applied"]["batch_id"] and a.entries() == []


@pytest.mark.parametrize("heard", [Heard("Yes.", None, 300, 100), Heard("Right.", -0.1, 300, 100), Heard("Sure.", -0.1, 300, 100)])
def test_a_spoken_yes_with_no_logprob_or_a_soft_word_asks_again(a, heard):
    _, q = _apply_question(a)
    out = a.turn(by="voice", heard=heard, showing=q["seq"])
    assert out["how"] == "asked" and out["what"] == "again" and a.question() == q and decisions(a) == {1: "keep"}


def _risky_world(tmp_path, cfg):
    p = tmp_path / "hard.db"
    c = connect(p)
    init_db(c)
    world(c, hard=True)
    c.close()
    return Aloud(p, cfg)


def test_a_soft_spoken_okay_to_a_risky_question_asks_again_and_a_typed_one_stages(tmp_path, cfg):
    a = _risky_world(tmp_path, cfg)
    a.turn(text="done")
    q = a.question()
    assert q["kind"] == "decide"
    out = a.turn(by="voice", heard=Heard("Okay.", -0.2, 300, 100), showing=q["seq"])
    assert out["how"] == "asked" and out["what"] == "again" and out["reply"] == [q["ask"]]
    assert a.entries() == [] and a.question() == q and a.setting(S.CONFIRM_KEY)["token"] == q["token"]
    typed = a.turn(text="okay", showing=q["seq"])
    assert typed["how"] == "answered" and decisions(a) == {6: "done"}


def test_a_faint_yes_to_a_heard_question_asks_again(a):
    a.read_out("t:1")
    a.turn(by="voice", heard=Heard("Done.", -1.4, 300, 200))
    q = a.question()
    out = a.turn(by="voice", heard=Heard("Yes.", -1.5, 300, 100), showing=q["seq"])
    assert out["how"] == "asked" and out["what"] == "again" and out["reply"] == ["Did you say “done”? Yes or no?"]
    assert a.question() == q and a.entries() == []


def test_a_faint_spoken_no_counts(a):
    a.read_out("t:1")
    a.turn(by="voice", heard=Heard("Done.", -1.4, 300, 200))
    out = a.turn(by="voice", heard=Heard("No.", -1.8, 300, 100), showing=a.question()["seq"])
    assert out["how"] == "answered" and out["what"] == "no" and out["reply"] == ["Then nothing is staged. Say it again, or tap."]
    assert a.question() is None and a.entries() == []


def test_a_cleared_question_takes_only_its_own_token(a):
    """`_record` drops the aloud confirm row when it clears a question only when the row holds that question's token."""
    _apply_question(a)
    c = a.conn()
    c.execute("UPDATE settings SET value_json = json_set(value_json, '$.token', 'someone-else') WHERE key = ?", (S.CONFIRM_KEY,))
    c.commit()
    c.close()
    out = a.turn(text="keep it but remind me friday")
    assert out["how"] == "not_understood" and a.question() is None
    assert a.setting(S.CONFIRM_KEY)["token"] == "someone-else"


def test_a_failure_inside_the_act_is_recorded_and_raised(a, monkeypatch):
    """Finding 2: any other exception records the turn as failed, with the exception's class, and reaches the route."""
    def boom(ctx, args):
        raise RuntimeError("the tool broke")

    monkeypatch.setattr(RM, "decide", boom)
    seq, presses, front = a.open()
    with pytest.raises(RuntimeError, match="the tool broke"):
        a.take(seq, presses, front, text="keep")
    row = a.turn_row(seq)
    assert row["how"] == "failed" and row["what"] == "RuntimeError" and row["heard"] == "keep"
    assert a.entries() == []


def test_a_busy_database_on_the_typed_lines_write_is_said(a, monkeypatch):
    def busy(*args, **kw):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(S, "said", busy)
    seq, presses, front = a.open()
    out = a.take(seq, presses, front, text="keep")
    assert out["reply"] == ["Factotum is busy; try again."] and out["how"] == "matched" and a.entries() == []
    assert a.turn_row(seq)["how"] == "matched"


def test_a_typed_line_that_is_not_an_answer_does_not_count_the_item_as_read(a):
    """Ruling 11: only a typed decision on the item in front marks it as read."""
    out = a.turn(text="what is this about")
    assert out["how"] == "not_understood" and "t:1" not in a.said_by()
    for t in ("repeat", "how many left", "tell me more"):
        a.turn(text=t)
    assert "t:1" not in a.said_by()


def test_a_typed_stop_after_the_screen_moved_still_stops(a, cfg):
    seq, presses, front = a.open()
    c = a.conn()
    P.move(c, cfg, D, P.live(c)["id"], "next", from_key="t:1", by=BY)
    c.commit()
    c.close()
    out = a.take(seq, presses, front, text="stop")
    assert out["stop"] is True and out["how"] == "matched" and out["reply"] == ["Review aloud stopped. Nothing is staged."]
    assert "t:1" not in a.said_by()


# --- the fix pass after the whole-stage review (2026-11-21) -------------------------------------------------------

def _batches(a):
    c = a.conn()
    try:
        return c.execute("SELECT COUNT(*) FROM batches").fetchone()[0]
    finally:
        c.close()


def test_a_yes_never_answers_a_question_the_page_is_not_showing(a):
    """A1, the review's own sequence: "apply" asks; Read again drops the question on the page and the item is read; a
    spoken "yes" that names no question is a yes outside one, never the hidden Apply."""
    a.turn(text="keep")
    asked = a.turn(text="apply")
    q = a.question()
    assert q["kind"] == "apply" and asked["question"]["seq"] == q["seq"] and a.setting(S.CONFIRM_KEY)
    a.read_out("t:2")                                                       # Read again: the item in front is read
    n = _batches(a)
    yes = a.turn(by="voice", heard=Heard("Yes.", -0.2, 300, 50))
    assert yes["applied"] is None and _batches(a) == n
    assert a.question() is None and a.setting(S.CONFIRM_KEY) is None        # the hidden question and its token are gone
    assert yes["how"] == "matched" and yes["what"] == "rec" and decisions(a) == {1: "keep", 2: "keep"}     # a yes outside a question
    asked = a.turn(text="apply")
    applied = a.turn(text="yes", showing=asked["question"]["seq"])
    assert applied["how"] == "answered" and applied["applied"]["batch_id"] and a.entries() == []


def test_a_yes_for_the_suggested_answer_never_answers_a_hidden_risky_question(tmp_path, cfg):
    a = _risky_world(tmp_path, cfg)
    asked = a.turn(text="done")
    assert a.question()["kind"] == "decide" and asked["question"]
    a.read_out("t:6")                                                       # read again: its suggested answer is Keep
    assert a.said_by()["t:6"] == {"steps": ["keep"]}
    out = a.turn(by="voice", heard=Heard("Yes.", -0.2, 300, 50))
    assert out["what"] == "rec" and decisions(a) == {6: "keep"} and a.question() is None and a.setting(S.CONFIRM_KEY) is None


def test_a_question_named_by_another_seq_is_cleared(a):
    _, q = _apply_question(a)
    out = a.turn(text="no", showing=q["seq"] + 5)                          # ruling 28, item 2: a no to a question gone is lapsed
    assert out["how"] == "dropped" and out["what"] == "lapsed" and out["reply"] == [T.SAID["lapsed"]]
    assert a.question() is None and a.setting(S.CONFIRM_KEY) is None and decisions(a) == {1: "keep"}


def test_noise_leaves_a_question_the_turn_does_not_name(a):
    _, q = _apply_question(a)
    a.turn(by="voice", heard=Heard("Thank you.", -0.2, 0, 4))
    a.turn(by="voice", heard=Heard("Okay.", -0.2, 300, 50))
    assert a.question() == q


TAIL = "Done, keep, later, or drop?"


@pytest.mark.parametrize("after_ms, staged", [(300, False), (2000, True), (None, True)])
def test_the_apps_own_last_word_is_its_echo(a, after_ms, staged):
    """B1: a spoken turn that began within ECHO_GUARD_MS of the last clip's end and is that clip's last words is noise."""
    a.read_out("t:1")
    kw = {"tail": TAIL} if after_ms is not None else {}
    out = a.turn(by="voice", heard=Heard("Drop.", -0.2, 300, 50), after_ms=after_ms, **kw)
    if staged:
        assert out["how"] == "matched" and out["what"] == "drop" and decisions(a) == {1: "drop"}
    else:
        assert out["how"] == "noise" and out["what"] == "echo" and out["reply"] == [] and a.entries() == []
        assert a.turn_row(a.seq)["what"] == "echo"


def test_an_echo_is_only_a_suffix_of_the_tail(a):
    a.read_out("t:1")
    out = a.turn(by="voice", heard=Heard("Keep.", -0.2, 300, 50), after_ms=300, tail=TAIL)
    assert out["how"] == "matched" and decisions(a) == {1: "keep"}
    out = a.turn(by="voice", heard=Heard("Later or drop.", -0.2, 300, 50), after_ms=300, tail=TAIL)
    assert out["how"] == "noise" and out["what"] == "echo"
    typed = a.turn(text="drop", after_ms=300, tail="Keep it, or drop")        # a typed line is never an echo
    assert typed["how"] == "matched"


def test_a_pending_question_survives_an_echo(a):
    _, q = _apply_question(a)
    out = a.turn(by="voice", heard=Heard("Leave them for the screen.", -0.2, 300, 50), after_ms=200,
                 tail="Apply one decision: one kept? Apply them now, or leave them for the screen?", showing=q["seq"])
    assert out["how"] == "noise" and out["what"] == "echo" and a.question() == q and a.setting(S.CONFIRM_KEY)
    no = a.turn(text="leave them", showing=q["seq"])                        # C1: inside a question, "leave them" is a no
    assert no["how"] == "answered" and no["what"] == "no" and decisions(a) == {1: "keep"} and a.question() is None


def test_not_now_outside_a_question_is_still_a_later(a):
    a.read_out("t:1")
    out = a.turn(text="not now")
    assert out["question"]["kind"] == "day"


# --- B2: what is said about rows the owner said, and after an Apply ends the review ---------------------------------

def _page_keep(a, cfg, key):
    c = a.conn()
    P.decide(c, cfg, D, P.live(c)["id"], key, "keep", origin="page", by=BY)
    c.commit()
    c.close()


def test_a_change_of_mind_on_a_said_row_is_not_made_on_the_screen(a):
    a.turn(text="keep")
    a.turn(text="back")
    out = a.turn(text="done")
    assert "Changed from kept to done." in out["reply"]


def test_a_change_of_mind_on_a_page_row_is_made_on_the_screen(a, cfg):
    _page_keep(a, cfg, "t:1")
    a.turn(text="back")
    out = a.turn(text="done")
    assert "Changed from kept on the screen to done." in out["reply"]


def test_undo_of_a_page_row_says_on_the_screen(a, cfg):
    _page_keep(a, cfg, "t:1")
    out = a.turn(text="undo")
    assert out["reply"] == ["Taken back the keep you made on the screen, for Plain task one."]


def test_the_read_back_remarks_only_on_rows_made_on_the_screen(a, cfg):
    a.turn(text="keep")
    said = a.turn(text="apply")
    assert said["reply"] == ["Apply one decision: one kept?"]
    a.turn(text="no", showing=said["question"]["seq"])
    _page_keep(a, cfg, "t:2")
    both = a.turn(text="apply")
    assert both["reply"] == ["Apply two decisions: two kept? One of them was made on the screen."]


def test_after_an_apply_that_ends_the_review(a):
    for _ in range(5):
        a.turn(text="keep")
    asked = a.turn(text="apply")
    done = a.turn(text="yes", showing=asked["question"]["seq"])
    assert done["applied"]["batch_id"] and done["pass"] is None
    assert a.turn(text="undo")["reply"] == ["Nothing is staged to take back. An Apply is undone with Undo on the screen."]
    assert a.turn(text="next")["reply"] == ["Nothing is in review right now."]
    assert a.turn(text="back")["reply"] == ["Nothing is in review right now."]


# --- B3: "later", then the day ---------------------------------------------------------------------------------------

def test_later_then_friday(a):
    a.read_out("t:1")
    asked = a.turn(by="voice", heard=Heard("Later.", -0.2, 300, 50))
    q = a.question()
    assert asked["how"] == "asked" and q["kind"] == "day" and q["front"] == "t:1" and "token" not in q
    assert asked["question"] == {"seq": q["seq"], "ask": RM.SAID["which_day"], "kind": "day"} and asked["reply"] == [RM.SAID["which_day"]]
    out = a.turn(by="voice", heard=Heard("Friday.", -0.3, 300, 50), showing=q["seq"])
    assert out["how"] == "answered" and out["what"] == "later" and a.question() is None
    e = {k: e for k, e, _ in a.entries()}["1"]
    assert e["op"] == "set" and e["fields"]["snoozed_until"] == "2026-11-20"


def test_later_then_until_monday_typed(a):
    q = a.turn(text="later")["question"]
    out = a.turn(text="until Monday", showing=q["seq"])
    assert out["what"] == "later" and {k: e for k, e, _ in a.entries()}["1"]["fields"]["snoozed_until"] == "2026-11-23"


def test_later_then_never_mind(a):
    q = a.turn(text="later")["question"]
    out = a.turn(text="never mind", showing=q["seq"])
    assert out["reply"] == ["Left as it is."] and a.question() is None and a.entries() == []


def test_later_then_keep(a):
    q = a.turn(text="later")["question"]
    out = a.turn(text="keep", showing=q["seq"])
    assert out["how"] == "matched" and decisions(a) == {1: "keep"} and a.question() is None


def test_a_bare_day_with_no_question_named_is_not_understood(a):
    a.turn(text="later")
    out = a.turn(text="Friday")
    assert out["how"] == "not_understood" and a.question() is None and a.entries() == []


def test_a_day_after_the_item_moved_has_lapsed(a, cfg):
    q = a.turn(text="later")["question"]
    c = a.conn()
    P.move(c, cfg, D, P.live(c)["id"], "next", from_key="t:1", by=BY)
    c.commit()
    c.close()
    out = a.turn(text="friday", showing=q["seq"])
    assert out["how"] == "dropped" and out["what"] == "lapsed" and a.entries() == [] and a.question() is None


def test_a_tapped_answer_to_which_day(a):
    q = a.turn(text="later")["question"]
    again = a.turn(by="tap", answer="yes", question_seq=q["seq"])
    assert again["how"] == "asked" and again["question"]["kind"] == "day" and a.question()["seq"] == q["seq"]
    no = a.turn(by="tap", answer="no", question_seq=q["seq"])
    assert no["reply"] == ["Left as it is."] and a.question() is None and a.entries() == []


def test_match_day():
    from factotum.aloud import match as Mt
    assert Mt.day("Friday.", D) == "friday" and Mt.day("until next week", D) == "next week" and Mt.day("on the 3rd", D) == "the third"
    assert Mt.day("keep", D) is None and Mt.day("later friday", D) is None and Mt.day("", D) is None


# --- C11, B8 -------------------------------------------------------------------------------------------------------

def test_a_faint_yes_to_a_question_about_another_item_lapses_and_is_not_asked_again(a, cfg):
    a.read_out("t:1")
    a.turn(by="voice", heard=Heard("Done.", -1.4, 300, 200))                 # "Did you say done?" about t:1
    q = a.question()
    c = a.conn()
    P.move(c, cfg, D, P.live(c)["id"], "next", from_key="t:1", by=BY)       # t:2 comes in front (another device; no aloud press)
    c.commit()
    c.close()
    out = a.turn(by="voice", heard=Heard("Yes.", -1.5, 300, 100), showing=q["seq"])
    assert out["how"] == "dropped" and out["what"] == "lapsed" and out["reply"] == ["That question has lapsed."]
    assert a.question() is None and a.entries() == []


def test_a_turn_that_comes_back_late_writes_nothing(a, monkeypatch):
    now = [100.0]
    monkeypatch.setattr(T, "clock", lambda: now[0])
    a.read_out("t:1")
    seq, presses, front = a.open(by="voice")
    now[0] += T.SAY_LATE_S + 1                                               # the ear took a model load
    out = a.take(seq, presses, front, by="voice", heard=Heard("Drop.", -0.2, 300, 50), t0=100.0)
    assert out["how"] == "dropped" and out["what"] == "late" and out["reply"] == [] and a.entries() == []
    assert a.turn_row(seq)["how"] == "dropped" and a.turn_row(seq)["what"] == "late"
    in_time = a.turn(by="voice", heard=Heard("Drop.", -0.2, 300, 50), t0=now[0] - 1)
    assert in_time["how"] == "matched" and decisions(a) == {1: "drop"}


def test_a_late_ask_leaves_no_question_or_token(a, monkeypatch):
    now = [100.0]
    monkeypatch.setattr(T, "clock", lambda: now[0])
    real = RM.apply

    def slow(ctx, args):
        out = real(ctx, args)
        now[0] += T.SAY_LATE_S + 1
        return out
    a.turn(text="keep")
    monkeypatch.setattr(RM, "apply", slow)
    out = a.turn(text="apply", t0=100.0)
    assert out["how"] == "dropped" and out["what"] == "late" and out["question"] is None
    assert a.question() is None and a.setting(S.CONFIRM_KEY) is None


def test_a_start_and_a_stop_drop_the_aloud_token(a):
    _apply_question(a)
    assert a.setting(S.CONFIRM_KEY)
    c = a.conn()
    S.stop(c, a.sid, "stopped")
    c.commit()
    assert c.execute("SELECT COUNT(*) FROM settings WHERE key = ?", (S.CONFIRM_KEY,)).fetchone()[0] == 0
    c.execute("INSERT INTO settings (key, value_json) VALUES (?, '{}')", (S.CONFIRM_KEY,))
    c.commit()
    S.start(c, "Desk")
    c.commit()
    assert c.execute("SELECT COUNT(*) FROM settings WHERE key = ?", (S.CONFIRM_KEY,)).fetchone()[0] == 0
    c.execute("INSERT INTO settings (key, value_json) VALUES (?, '{}')", (S.CONFIRM_KEY,))
    c.commit()
    S.end_live(c, "restart")
    c.commit()
    assert c.execute("SELECT COUNT(*) FROM settings WHERE key = ?", (S.CONFIRM_KEY,)).fetchone()[0] == 0
    c.close()


def test_no_write_start_in_review_mcp_but_begin():
    """C10: every write start in review_mcp goes through `_begin`, so the aloud guard runs inside it."""
    import ast
    import inspect
    src = inspect.getsource(RM)
    tree = ast.parse(src)
    bad = []
    for fn in ast.walk(tree):
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) and fn.name != "_begin":
            for n in ast.walk(fn):
                if isinstance(n, ast.Call) and getattr(n.func, "id", getattr(n.func, "attr", None)) == "begin_write":
                    bad.append(fn.name)
    assert bad == [] and src.count("begin_write(") == 1


# --- stage 4, task 1: stage 3's leftovers ----------------------------------------------------------------------------

@pytest.mark.parametrize("by, words", [("typed", {"text": "yeah"}), ("voice", {"heard": Heard("Yeah.", -0.2, 300, 50)})])
def test_yes_to_which_day_asks_again(a, by, words):
    """Ruling 28, item 1: a spoken or typed yes to "Which day?" asks it again, as the tap does, and never takes the
    suggested answer (the item's is Keep)."""
    a.read_out("t:1")
    asked = a.turn(text="later")
    q = a.question()
    assert q["kind"] == "day" and asked["question"]["seq"] == q["seq"]
    out = a.turn(by=by, showing=q["seq"], **words)
    assert out["how"] == "asked" and out["what"] == "again" and out["reply"] == [RM.SAID["which_day"]]
    assert out["question"] == {"seq": q["seq"], "ask": RM.SAID["which_day"], "kind": "day"}
    assert a.question() == q and a.entries() == []
    friday = a.turn(text="friday", showing=q["seq"])                        # the day still answers it
    assert friday["what"] == "later" and {k: e for k, e, _ in a.entries()}["1"]["fields"]["snoozed_until"] == "2026-11-20"


def test_a_yes_to_which_day_about_another_item_has_lapsed(a, cfg):
    q = a.turn(text="later")["question"]
    c = a.conn()
    P.move(c, cfg, D, P.live(c)["id"], "next", from_key="t:1", by=BY)
    c.commit()
    c.close()
    out = a.turn(text="yes", showing=q["seq"])
    assert out["how"] == "dropped" and out["what"] == "lapsed" and out["reply"] == [T.SAID["lapsed"]]
    assert a.question() is None and a.entries() == []


@pytest.mark.parametrize("words", ["yes", "yeah", "no", "never mind", "not now", "leave them"])
def test_a_yes_naming_a_gone_question_has_lapsed(a, words):
    """Ruling 28, item 2: `showing` names a question the server no longer holds (a tap's lost answer, a counted press):
    a yes or a no is lapsed, as a tap, never the item's suggested answer (Keep here)."""
    a.read_out("t:1")
    assert a.question() is None
    out = a.turn(text=words, showing=99)
    assert out["how"] == "dropped" and out["what"] == "lapsed" and out["reply"] == [T.SAID["lapsed"]]
    assert out["question"] is None and a.entries() == []


def test_other_words_naming_a_gone_question_are_matched_as_before(a):
    a.read_out("t:1")
    out = a.turn(text="keep", showing=99)
    assert out["how"] == "matched" and decisions(a) == {1: "keep"}
    plain = a.turn(text="yes")                                              # no `showing`: stage 3's rule stands
    assert plain["how"] == "matched" and plain["what"] == "rec" and decisions(a) == {1: "keep", 2: "keep"}


def test_the_echo_compares_the_tails_end():
    """Ruling 28, item 6: a tail longer than TAIL_CAP is compared on its last characters."""
    tail = "x" * 240 + " Keep, later, or drop?"
    assert len(tail) > T.TAIL_CAP
    assert T._echoed("drop", 300, tail) is True


def test_a_risky_question_stored_with_session_ask_is_answered_by_a_yes(tmp_path, cfg):
    """The question as the review tools ask it (token row really written), kept by `session.ask`, then taken by `turns.take`."""
    a = _risky_world(tmp_path, cfg)
    seq, presses, front = a.open()
    assert front == "t:6"
    ctx = T.context(a.db, cfg, guard=lambda w: None, today=D)
    try:
        res = RM.guarded(RM.decide)(ctx, {"ref": "t:6", "decision": "done"})
    finally:
        ctx.conn.close()
    assert res["status"] == "confirm" and res["confirm"] and a.setting(S.CONFIRM_KEY)["token"] == res["confirm"]
    w = a.conn()
    try:
        begin_write(w)
        S.ask(w, a.sid, seq, {"kind": "decide", "args": {"ref": "t:6", "decision": "done"}, "token": res["confirm"], "ask": res["ask"], "front": front})
        w.commit()
    finally:
        w.close()
    assert a.question()["seq"] == seq and a.entries() == []
    yes = a.turn(text="yes", showing=seq)
    assert yes["how"] == "answered" and decisions(a) == {6: "done"} and a.question() is None


# --- stage 4: what Python answers before Claude, and the hand-off --------------------------------------------------

SAHAR = "What did Sahar's mail say?"


def _mark(a, front):
    w = a.conn()
    try:
        S.mark_asked(w, a.sid, front)
        w.commit()
    finally:
        w.close()


def _asked(a):
    c = a.conn()
    try:
        return S.asked_on(c, a.sid)
    finally:
        c.close()


def _claude(a):
    c = a.conn()
    try:
        return S.claude_turn(c, a.sid)
    finally:
        c.close()


def _hand(a, seq, presses, front, **kw):
    return T.hand_off(a.db, a.cfg, D, session_id=a.sid, seq=seq, presses=presses, front=front, **kw).ok


def test_a_sentence_is_marked(a):
    a.read_out("t:1")
    out = a.turn(text="what did Sahar's mail say", sentences=True)
    assert out["sentence"] is True and out["how"] == "not_understood" and out["replay"] is False and out["others"] is False
    assert out["heard"] == "what did Sahar's mail say" and a.entries() == []
    assert a.turn_row(1)["said"] is None                                    # the route replaces the reply: nothing said yet
    out = a.turn(by="voice", heard=Heard(SAHAR, -0.4, 900, 200), sentences=True)
    assert out["sentence"] is True and out["heard"] == SAHAR                # the words as heard, never the normalised form
    out = a.turn(by="voice", heard=Heard(SAHAR, -1.3, 900, 200), sentences=True)
    assert out["sentence"] is False and out["how"] == "not_understood" and out["what"] == "unsure"
    assert out["reply"] == ["I heard “What did Sahar's mail say”, but not clearly enough. Say it again, or tap."]
    assert a.turn_row(3)["said"] == out["reply"][0]
    out = a.turn(by="voice", heard=Heard(SAHAR, None, 900, 200), sentences=True)           # no score: not sure either
    assert out["sentence"] is False and out["what"] == "unsure"
    out = a.turn(by="voice", heard=Heard("Mallory.", -0.3, 300, 100), sentences=True)       # one word: stage 3's answer
    assert out["sentence"] is False and out["how"] == "not_understood" and out["what"] is None
    assert out["reply"] == [f"I heard “Mallory”, which isn't an answer here. You can say {CHOICES}, or tap."]
    out = a.turn(by="voice", heard=Heard("Um, Mallory.", -0.3, 300, 100), sentences=True)   # a filler is not a word
    assert out["sentence"] is False
    assert a.turn(text="Mallory", sentences=True)["sentence"] is True                       # typed on purpose
    for soft in ("okay", "Okay."):
        out = a.turn(by="voice", heard=Heard(soft, -0.1, 300, 50), sentences=True)
        assert out["how"] == "noise" and out["sentence"] is False
    assert a.turn(text="ok", sentences=True)["how"] == "noise"
    assert a.turn(by="voice", heard=Heard("Thank you.", -0.1, 300, 50), sentences=True)["sentence"] is False
    out = a.turn(by="voice", heard=Heard("Leave them for the screen.", -0.2, 300, 50), after_ms=200,
                 tail="Apply them now, or leave them for the screen?", sentences=True)
    assert out["how"] == "noise" and out["what"] == "echo" and out["sentence"] is False
    assert a.entries() == [] and "t:1" in a.said_by()


def test_without_sentences_a_sentence_is_stage_threes(a):
    a.read_out("t:1")
    out = a.turn(by="voice", heard=Heard(SAHAR, -0.4, 900, 200))
    assert out["sentence"] is False and out["how"] == "not_understood" and out["what"] is None
    assert out["reply"] == [f"I heard “What did Sahar's mail say”, which isn't an answer here. You can say {CHOICES}, or tap."]
    faint = a.turn(by="voice", heard=Heard(SAHAR, -1.3, 900, 200))
    assert faint["what"] is None and faint["reply"] == out["reply"]
    _mark(a, "t:1")
    yes = a.turn(by="voice", heard=Heard("Yes.", -0.2, 300, 50))                         # no sentences: the suggested answer
    assert yes["what"] == "rec" and decisions(a) == {1: "keep"} and yes["sentence"] is False


def test_a_sentence_clears_a_pending_question(a):
    a.read_out("t:1")
    a.turn(by="voice", heard=Heard("Done.", -1.4, 300, 200))
    q = a.question()
    out = a.turn(text="what did Sahar's mail say", showing=q["seq"], sentences=True)
    assert out["sentence"] is True and out["question"] is None and a.question() is None and a.entries() == []


def test_a_yes_after_claudes_question_is_claudes(a):
    a.read_out("t:1")
    assert a.said_by()["t:1"] == {"steps": ["keep"]}
    _mark(a, "t:1")
    out = a.turn(by="voice", heard=Heard("Yes.", -0.2, 300, 50), sentences=True)
    assert out["sentence"] is True and out["how"] == "not_understood" and out["what"] == "yes"
    assert out["reply"] == [] and out["question"] is None and a.entries() == [] and _asked(a) is None
    rec = a.turn(by="voice", heard=Heard("Yes.", -0.2, 300, 50), sentences=True)          # the mark lasts one turn
    assert rec["what"] == "rec" and rec["sentence"] is False and decisions(a) == {1: "keep"}


def test_claudes_mark_survives_noise_and_a_faint_yes(a):
    a.read_out("t:1")
    _mark(a, "t:1")
    assert a.turn(by="voice", heard=Heard("Thank you.", -0.1, 300, 50), sentences=True)["how"] == "noise"
    faint = a.turn(by="voice", heard=Heard("Yes.", -1.4, 300, 50), sentences=True)       # not clear: nothing, to anyone
    assert faint["how"] == "noise" and faint["sentence"] is False and a.entries() == []
    okay = a.turn(by="voice", heard=Heard("Okay.", -0.1, 300, 50), sentences=True)       # a soft word spoken: nothing
    assert okay["how"] == "noise" and okay["sentence"] is False
    assert _asked(a) == "t:1"
    typed = a.turn(text="okay", sentences=True)                                          # typed: any yes word
    assert typed["sentence"] is True and typed["what"] == "yes" and _asked(a) is None and a.entries() == []
    _mark(a, "t:1")
    no = a.turn(by="voice", heard=Heard("Not now.", -1.5, 300, 50), sentences=True)       # a no always counts
    assert no["sentence"] is True and no["what"] == "no" and a.entries() == [] and _asked(a) is None


def test_claudes_mark_is_for_its_front_and_python_wins(a):
    a.read_out("t:1")
    _mark(a, "t:2")                                                                      # asked about another item
    out = a.turn(by="voice", heard=Heard("Yes.", -0.2, 300, 50), sentences=True)
    assert out["sentence"] is False and out["what"] == "rec" and decisions(a) == {1: "keep"} and _asked(a) is None
    a.read_out("t:2")
    a.turn(by="voice", heard=Heard("Done.", -1.4, 300, 200))                             # Python's question about t:2
    q = a.question()
    _mark(a, "t:2")
    yes = a.turn(text="yes", showing=q["seq"], sentences=True)
    assert yes["how"] == "answered" and yes["sentence"] is False and decisions(a) == {1: "keep", 2: "done"}
    assert _asked(a) is None
    _mark(a, "t:3")
    kept = a.turn(text="keep", sentences=True)                                           # any match: the mark goes
    assert kept["how"] == "matched" and _asked(a) is None


def test_a_tap_with_only_claudes_question_has_lapsed(a):
    """The bar draws Yes / No only for a question of Python's; a tap that still arrives names none the server holds."""
    a.read_out("t:1")
    _mark(a, "t:1")
    out = a.turn(by="tap", answer="yes", question_seq=1, sentences=True)
    assert out["how"] == "dropped" and out["what"] == "lapsed" and out["sentence"] is False and a.entries() == []


def test_repeat_replays_the_last_reply(a):
    a.read_out("t:1")
    seq, presses, front = a.open()
    assert a.take(seq, presses, front, text="what did Sahar's mail say", sentences=True)["sentence"] is True
    assert _hand(a, seq, presses, front) is True
    c = a.conn()
    c.execute("UPDATE aloud_turns SET said = ?, said_others = 1 WHERE session_id = ? AND seq = ?", ("Her mail asks for Friday.", a.sid, seq))
    c.commit()
    c.close()
    assert a.turn(by="voice", heard=Heard("Thank you.", -0.1, 300, 50), sentences=True)["how"] == "noise"
    out = a.turn(by="voice", heard=Heard("Say it again.", -0.3, 300, 50), sentences=True)
    assert out["replay"] is True and out["reply"] == ["Her mail asks for Friday."] and out["reread"] is False
    assert out["others"] is True and out["how"] == "matched" and out["what"] == "replay" and out["sentence"] is False
    row = a.turn_row(a.seq)
    assert row["said"] == "Her mail asks for Friday." and row["said_others"] == 1 and row["how"] == "matched"
    again = a.turn(text="repeat", sentences=True)                                        # a replay carries what it said again
    assert again["replay"] is True and again["reply"] == ["Her mail asks for Friday."] and again["others"] is True
    a.turn(text="keep", sentences=True)
    after = a.turn(text="repeat", sentences=True)                                        # anything else between: the item again
    assert after["replay"] is False and after["reread"] is True and after["reply"] == []
    plain = a.turn(text="repeat")                                                        # no sentences: stage 3's re-read
    assert plain["replay"] is False and plain["reread"] is True


def test_repeat_after_a_claude_reply_on_another_front_reads_the_item(a, cfg):
    a.read_out("t:1")
    seq, presses, front = a.open()
    a.take(seq, presses, front, text="what did Sahar's mail say", sentences=True)
    assert _hand(a, seq, presses, front) is True
    c = a.conn()
    c.execute("UPDATE aloud_turns SET said = 'Her mail asks for Friday.' WHERE session_id = ? AND seq = ?", (a.sid, seq))
    P.move(c, cfg, D, P.live(c)["id"], "next", from_key="t:1", by=BY)
    c.commit()
    c.close()
    out = a.turn(text="repeat", sentences=True)
    assert out["replay"] is False and out["reread"] is True


def test_hand_off_opens_the_turn(a):
    seq, presses, front = a.open()
    assert a.take(seq, presses, front, text="what did Sahar's mail say", sentences=True)["sentence"] is True
    assert _hand(a, seq, presses, front) is True
    assert _claude(a) == {"seq": seq, "presses": presses, "front": front}
    row = a.turn_row(seq)
    assert row["how"] == "claude" and row["presses"] == presses
    seq2, presses2, front2 = a.open()
    a.take(seq2, presses2, front2, text="and the venue", sentences=True)
    c = a.conn()
    begin_write(c)
    S.pressed(c)
    c.commit()
    c.close()
    assert _hand(a, seq2, presses2, front2) is False
    row = a.turn_row(seq2)
    assert row["how"] == "dropped" and row["what"] == "pressed"
    assert _claude(a) == {"seq": seq, "presses": presses, "front": front}                 # nothing opened


def test_hand_off_drops_a_late_a_moved_and_a_newer_turn(a, cfg):
    seq, presses, front = a.open()
    a.take(seq, presses, front, text="what did Sahar's mail say", sentences=True)
    assert _hand(a, seq, presses, front, t0=T.clock() - T.SAY_LATE_S - 5) is False
    assert a.turn_row(seq)["what"] == "late" and _claude(a) is None
    seq, presses, front = a.open()
    a.take(seq, presses, front, text="what did Sahar's mail say", sentences=True)
    c = a.conn()
    P.move(c, cfg, D, P.live(c)["id"], "next", from_key="t:1", by=BY)
    c.commit()
    c.close()
    assert _hand(a, seq, presses, front, t0=T.clock()) is False
    assert a.turn_row(seq)["what"] == "moved" and _claude(a) is None
    seq, presses, front = a.open()
    a.take(seq, presses, front, text="what did Sahar's mail say", sentences=True)
    a.open()
    assert _hand(a, seq, presses, front) is False and a.turn_row(seq)["what"] == "newer" and _claude(a) is None


@pytest.mark.parametrize("by", ["typed", "voice"])
def test_a_typed_sentence_counts_the_item_as_read(a, by):
    assert "t:1" not in a.said_by()
    seq, presses, front = a.open(by=by)
    words = {"text": "what did Sahar's mail say"} if by == "typed" else {"heard": Heard(SAHAR, -0.3, 900, 200)}
    assert a.take(seq, presses, front, by=by, sentences=True, **words)["sentence"] is True
    assert "t:1" not in a.said_by()                                                      # nothing yet: the hand-off records it
    assert _hand(a, seq, presses, front) is True
    assert ("t:1" in a.said_by()) is (by == "typed")


def test_every_turn_that_says_something_keeps_it(a):
    out = a.turn(text="keep")
    row = a.turn_row(1)
    assert out["reply"] == ["Kept."] and row["said"] == "Kept." and row["said_others"] == 0 and out["others"] is False
    a.turn(by="voice", heard=Heard("Thank you.", -0.1, 300, 50))
    assert a.turn_row(2)["said"] is None and a.turn_row(2)["said_others"] is None


def test_what_is_kept_is_cut_at_a_sentence_end():
    long = ["One sentence here. " * 20, "Another one that runs on and on " * 20 + "."]
    s, cap = T._said_text(long), S.SAID_CAP
    assert len(s) <= cap and s.endswith(".") and s.startswith("One sentence here.")
    words = T._said_text(["word " * 400])
    assert len(words) <= cap and not words.endswith(" ")


def test_the_tools_data_mark_is_kept(tmp_path, cfg):
    from test_stage3_review_tools import world as tools_world
    p = tmp_path / "tools.db"
    c = connect(p)
    init_db(c)
    tools_world(c)
    c.close()
    a = Aloud(p, cfg)
    c = a.conn()
    P.move(c, cfg, D, P.live(c)["id"], "goto", key="s:4", by=BY)
    c.commit()
    c.close()
    assert a.front() == "s:4"
    out = a.turn(text="tell me more about it", sentences=True)
    assert out["how"] == "matched" and out["what"] == "more" and out["others"] is True
    row = a.turn_row(a.seq)
    assert row["said_others"] == 1 and row["said"] == " ".join(out["reply"])[: S.SAID_CAP]
    plain = a.turn(text="how many left")
    assert plain["others"] is False and a.turn_row(a.seq)["said_others"] == 0


def test_ending(a):
    assert T.ending(a.db, a.cfg, D) == "That's everything. Nothing is staged."
    a.turn(text="keep")
    a.turn(text="keep")
    assert T.ending(a.db, a.cfg, D) == "That's everything. Two decisions: two kept. Say apply to apply them, or stop to leave them for the screen."
    for k in ("end_staged", "end_nothing", "busy_claude"):
        x = T.SAID[k].format(staged="Two decisions: two kept.")
        assert RM.speakable(x) == x and "blocked" not in x and "dependency" not in x


def test_the_unsure_sentence_is_speakable():
    x = T.SAID["unsure"].format(heard="what did Sahar's mail say")
    assert RM.speakable(x) == x and "blocked" not in x and "dependency" not in x


# --- fix round 1 ---------------------------------------------------------------------------------------------------

def _stamp(a, front, seconds_ago):
    from datetime import timedelta, timezone
    at = (datetime.now(timezone.utc) - timedelta(seconds=seconds_ago)).replace(microsecond=0).isoformat()
    c = a.conn()
    c.execute("UPDATE aloud_sessions SET claude_asked = ? WHERE id = ?", (json.dumps({"front": front, "at": at}), a.sid))
    c.commit()
    c.close()


def _press_move(a, cfg, move, **kw):
    c = a.conn()
    begin_write(c)
    P.move(c, cfg, D, P.live(c)["id"], move, by=BY, **kw)
    S.pressed(c)
    c.commit()
    c.close()


def _questions(a, tmp_path, cfg, kind):
    """A pending question of `kind`, asked as the page draws it: (the Aloud, the question)."""
    if kind == "decide":
        a = _risky_world(tmp_path, cfg)
        a.turn(text="done")
    elif kind == "apply":
        _apply_question(a)
    elif kind == "heard":
        a.read_out("t:1")
        a.turn(by="voice", heard=Heard("Done.", -1.4, 300, 200))
    else:
        a.read_out("t:1")
        a.turn(by="voice", heard=Heard("Later.", -0.2, 300, 50))
    q = a.question()
    assert q["kind"] == kind
    return a, q


@pytest.mark.parametrize("kind", ["decide", "apply", "heard", "day"])
@pytest.mark.parametrize("words", ["what was the question", "Repeat the question.", "say it again", "What was the question again?"])
def test_asking_for_the_question_says_it_again(a, tmp_path, cfg, kind, words):
    a, q = _questions(a, tmp_path, cfg, kind)
    token = a.setting(S.CONFIRM_KEY)
    before = a.entries()
    for sentences in (False, True):
        out = a.turn(text=words, showing=q["seq"], sentences=sentences)
        assert out["how"] == "asked" and out["what"] == "repeat" and out["reply"] == [q["ask"]], out
        assert out["question"] == {"seq": q["seq"], "ask": q["ask"], "kind": kind} and out["sentence"] is False
        assert a.question() == q and a.setting(S.CONFIRM_KEY) == token and a.entries() == before


def test_a_repeat_for_a_question_not_named_clears_it_as_before(a):
    a.read_out("t:1")
    a.turn(by="voice", heard=Heard("Done.", -1.4, 300, 200))
    out = a.turn(text="what was the question")
    assert out["how"] == "matched" and out["reread"] is True and a.question() is None


def test_a_press_clears_claudes_mark(a, cfg):
    """The reviewer's sequence: the mark on t:1, Next to t:2, Back to t:1, then a clear "yes" takes the suggested answer."""
    a.read_out("t:1")
    _mark(a, "t:1")
    _press_move(a, cfg, "next", from_key="t:1")
    assert _asked(a) is None
    _press_move(a, cfg, "back", from_key="t:2")
    assert a.front() == "t:1"
    out = a.turn(by="voice", heard=Heard("Yes.", -0.2, 300, 50), sentences=True)
    assert out["sentence"] is False and out["what"] == "rec" and decisions(a) == {1: "keep"}


def test_claudes_mark_has_an_age(a):
    a.read_out("t:1")
    _stamp(a, "t:1", 151)
    assert _asked(a) is None
    out = a.turn(by="voice", heard=Heard("Yes.", -0.2, 300, 50), sentences=True)
    assert out["sentence"] is False and out["what"] == "rec" and decisions(a) == {1: "keep"}


def test_claudes_mark_stamped_a_little_ahead_counts(a):
    a.read_out("t:1")
    _stamp(a, "t:1", -13)                                                    # the wall clock stepped
    assert _asked(a) == "t:1"
    out = a.turn(by="voice", heard=Heard("Yes.", -0.2, 300, 50), sentences=True)
    assert out["sentence"] is True and a.entries() == []


def test_a_noise_turn_keeps_the_mark_only_while_fresh(a):
    a.read_out("t:1")
    _stamp(a, "t:1", 100)
    assert a.turn(by="voice", heard=Heard("Thank you.", -0.1, 300, 50), sentences=True)["how"] == "noise"
    assert _asked(a) == "t:1"
    _stamp(a, "t:1", 151)
    assert a.turn(by="voice", heard=Heard("Thank you.", -0.1, 300, 50), sentences=True)["how"] == "noise"
    assert _asked(a) is None
    out = a.turn(by="voice", heard=Heard("Yes.", -0.2, 300, 50), sentences=True)
    assert out["what"] == "rec" and decisions(a) == {1: "keep"}


def test_an_old_plain_mark_reads_as_none(a):
    c = a.conn()
    c.execute("UPDATE aloud_sessions SET claude_asked = 't:1' WHERE id = ?", (a.sid,))
    c.commit()
    c.close()
    assert _asked(a) is None


def test_a_plain_yes_at_the_end_reads_the_apply_back(a):
    for _ in range(5):
        a.turn(text="keep")
    assert a.front() == "end"
    out = a.turn(by="voice", heard=Heard("Yes.", -0.2, 300, 50), sentences=True)
    q = a.question()
    assert out["how"] == "matched" and out["what"] == "apply" and q["kind"] == "apply"
    assert out["reply"][0].startswith("Apply five decisions") and out["question"]["ask"] == q["ask"] and len(decisions(a)) == 5
    stop = a.turn(text="leave them")
    assert stop["stop"] is True and len(decisions(a)) == 5


def test_a_sentence_while_claude_is_still_answering_is_not_handed_off(a):
    seq, presses, front = a.open()
    a.take(seq, presses, front, text="what did Sahar's mail say", sentences=True)
    assert _hand(a, seq, presses, front) is True
    seq2, presses2, front2 = a.open(by="voice")
    assert a.take(seq2, presses2, front2, by="voice", heard=Heard("And the venue?", -0.2, 600, 100), sentences=True)["sentence"] is True
    res = T.hand_off(a.db, a.cfg, D, session_id=a.sid, seq=seq2, presses=presses2, front=front2)
    assert res.ok is False and not res and res.why == "busy" and res.reply == [T.SAID["busy_claude"]]
    assert _claude(a) == {"seq": seq, "presses": presses, "front": front}
    row = a.turn_row(seq2)
    assert row["how"] == "dropped" and row["what"] == "busy"
    ok = T.hand_off(a.db, a.cfg, D, session_id=a.sid, seq=seq, presses=presses, front=front)      # what an open turn answers
    assert ok.why in ("newer", "busy") and not ok


def test_what_hand_off_answers(a, cfg):
    seq, presses, front = a.open()
    a.take(seq, presses, front, text="what did Sahar's mail say", sentences=True)
    res = T.hand_off(a.db, a.cfg, D, session_id=a.sid, seq=seq, presses=presses, front=front)
    assert res.ok is True and res and res.why is None and res.reply == []
    seq, presses, front = a.open(by="voice")
    a.take(seq, presses, front, by="voice", heard=Heard("And the venue?", -0.2, 600, 100), sentences=True)
    c = a.conn()
    c.execute("UPDATE aloud_sessions SET claude_seq = NULL WHERE id = ?", (a.sid,))
    P.move(c, cfg, D, P.live(c)["id"], "next", from_key="t:1", by=BY)
    c.commit()
    c.close()
    res = T.hand_off(a.db, a.cfg, D, session_id=a.sid, seq=seq, presses=presses, front=front)
    assert not res and res.why == "moved" and res.reply == [T.SAID["moved"]]                          # by voice, as take says it


def test_unsure_keeps_the_question_and_claudes_mark(a):
    a.read_out("t:1")
    a.turn(by="voice", heard=Heard("Done.", -1.4, 300, 200))
    q = a.question()
    _mark(a, "t:1")
    out = a.turn(by="voice", heard=Heard("What did Sahar's mail say?", -1.3, 900, 200), showing=q["seq"], sentences=True)
    assert out["what"] == "unsure" and a.question() == q and _asked(a) == "t:1"


def test_say_it_again_replays_more_than_once(a):
    a.read_out("t:1")
    seq, presses, front = a.open()
    a.take(seq, presses, front, text="what did Sahar's mail say", sentences=True)
    assert _hand(a, seq, presses, front) is True
    c = a.conn()
    c.execute("UPDATE aloud_turns SET said = 'Her mail asks for Friday.' WHERE session_id = ? AND seq = ?", (a.sid, seq))
    c.commit()
    c.close()
    for _ in range(3):
        out = a.turn(by="voice", heard=Heard("Say it again.", -0.3, 300, 50), sentences=True)
        assert out["replay"] is True and out["reply"] == ["Her mail asks for Friday."] and out["what"] == "replay"
    kept = a.turn(text="keep", sentences=True)
    assert kept["how"] == "matched"
    assert a.turn(text="repeat", sentences=True)["replay"] is False


@pytest.mark.parametrize("words", ["Mm-hmm.", "Uh huh.", "You know.", "I see.", "Thank you so much.", "Thanks for watching!",
                                   "All right.", "Alright.", "Okay then."])
def test_back_channel_sounds_by_voice_are_noise(a, words):
    a.read_out("t:1")
    a.turn(by="voice", heard=Heard("Done.", -1.4, 300, 200))
    q = a.question()
    _mark(a, "t:1")
    out = a.turn(by="voice", heard=Heard(words, -0.1, 300, 50), showing=q["seq"], sentences=True)
    if words == "Okay then.":                                  # normalised "okay": inside a question the soft-word rule runs first
        assert out["how"] == "asked" and out["what"] == "again" and out["reply"] == [q["ask"]]
    else:
        assert out["how"] == "noise" and out["reply"] == []
    assert out["sentence"] is False and a.question() == q and a.entries() == []
    assert _asked(a) == ("t:1" if words != "Okay then." else None)            # an asked-again turn is not noise: the mark goes
    plain = a.turn(by="voice", heard=Heard(words, -0.1, 300, 50), sentences=True)            # nothing named: noise too
    assert plain["how"] == "noise" and plain["sentence"] is False


def test_a_typed_back_channel_line_is_a_sentence(a):
    assert a.turn(text="you know", sentences=True)["sentence"] is True


@pytest.mark.parametrize("kind", ["decide", "heard"])
def test_asking_for_a_question_about_another_item_has_lapsed(a, tmp_path, cfg, kind):
    """Task 7, A3: "what was the question" names a pending decide or heard question asked about item A while B is in front:
    it lapses as a yes would (never A's question said while B is in front), the question and its token gone."""
    a, q = _questions(a, tmp_path, cfg, kind)
    other = "t:5" if q.get("front") != "t:5" else "t:4"
    out = a.turn(text="what was the question", showing=q["seq"], front=other)
    assert out["how"] == "dropped" and out["what"] == "lapsed" and out["reply"] == [T.SAID["lapsed"]], out
    assert a.question() is None and a.setting(S.CONFIRM_KEY) is None


# --- the ear's extra word (stage 5, task 5b) ----------------------------------------------------------------------

def test_a_loose_close_by_voice_is_asked_first_whatever_the_score(a):
    a.read_out("t:1")
    out = a.turn(by="voice", heard=Heard("And done.", -0.2, 300, 200))
    assert out["how"] == "asked" and out["what"] == "done"
    assert out["reply"] == ["Did you say “done”? Yes or no?"] and out["question"]["kind"] == "heard"
    assert a.entries() == []
    q = a.question()
    ans = a.turn(by="voice", heard=Heard("Yes.", -0.2, 300, 100), showing=q["seq"])
    assert ans["how"] == "answered" and decisions(a) == {1: "done"}


def test_a_loose_keep_by_voice_is_staged_at_once(a):
    a.read_out("t:1")
    out = a.turn(by="voice", heard=Heard("And keep.", -0.3, 300, 100), sentences=True)
    assert out["how"] == "matched" and out["what"] == "keep" and out["reply"] == ["Kept."]
    assert decisions(a) == {1: "keep"} and out["sentence"] is False and out["question"] is None


def test_a_typed_and_done_is_staged_as_done_is_today(a):
    a.read_out("t:1")
    out = a.turn(text="and done")
    assert out["how"] == "matched" and out["what"] == "done" and decisions(a) == {1: "done"}


def test_an_and_drop_inside_the_echo_window_is_asked_and_an_or_drop_is_the_echo(a):
    a.read_out("t:1")
    tail = "Keep, done, or drop?"
    out = a.turn(by="voice", heard=Heard("Or drop.", -0.3, 300, 100), after_ms=100, tail=tail)
    assert out["how"] == "noise" and out["what"] == "echo" and a.entries() == []
    out = a.turn(by="voice", heard=Heard("And drop.", -0.3, 300, 100), after_ms=100, tail=tail)
    assert out["how"] == "asked" and out["what"] == "drop" and a.entries() == []        # a guess never closes: asked first
    out = a.turn(by="voice", heard=Heard("Or drop.", -0.3, 300, 100), after_ms=5000, tail=tail)
    assert out["how"] == "not_understood" and a.entries() == []


# --- fix pass (S7): a loose match with a question open; the stored question's round trip with loose=True ---------

def test_the_stored_heard_question_keeps_loose_through_its_round_trip(a):
    """A loose close by voice is stored as a `heard` question whose match carries loose=True; it is read back as a valid
    question with the same match, and the yes acts on it once, without asking again."""
    a.read_out("t:1")
    out = a.turn(by="voice", heard=Heard("Uh, and done.", -0.2, 300, 200))
    assert out["how"] == "asked" and out["what"] == "done" and out["reply"] == ["Did you say “done”? Yes or no?"]
    q = a.question()
    assert q["kind"] == "heard" and q["match"]["loose"] is True and q["match"]["option"] == "done" and q["match"]["words"] == "done"
    from factotum.aloud import match as M
    assert T._valid_question(q) is q and T._match_of(q["match"]) == M.Match("decide", option="done", words="done", loose=True)
    ans = a.turn(by="voice", heard=Heard("Yes.", -0.2, 300, 100), showing=q["seq"])
    assert ans["how"] == "answered" and ans["what"] == "yes" and decisions(a) == {1: "done"} and a.question() is None


def test_a_loose_keep_while_a_question_is_open_clears_it_and_keeps(a):
    """A loose match is not a yes or a no: with the Apply question on the bar, "and keep" by voice clears that question
    (and its token) and keeps the item in front, as any other match does."""
    _, q = _apply_question(a)
    front = a.front()
    a.read_out(front)
    out = a.turn(by="voice", heard=Heard("And keep.", -0.3, 300, 100), showing=q["seq"])
    assert out["how"] == "matched" and out["what"] == "keep" and out["applied"] is None
    assert a.question() is None and a.setting(S.CONFIRM_KEY) is None
    assert decisions(a)[int(front[2:])] == "keep"


def test_a_loose_close_while_a_question_is_open_is_asked_first_in_its_place(a):
    _, q = _apply_question(a)
    front = a.front()
    a.read_out(front)
    out = a.turn(by="voice", heard=Heard("And drop.", -0.2, 300, 100), showing=q["seq"])
    assert out["how"] == "asked" and out["what"] == "drop" and out["applied"] is None
    nq = a.question()
    assert nq["kind"] == "heard" and nq["match"]["loose"] is True and nq["seq"] != q["seq"] and "token" not in nq
    assert int(front[2:]) not in decisions(a)
    no = a.turn(by="voice", heard=Heard("No.", -0.2, 300, 100), showing=nq["seq"])
    assert no["how"] == "answered" and no["what"] == "no" and int(front[2:]) not in decisions(a) and a.question() is None
