"""The suggested link's question on Review, task 2: the spoken card, hearing, and the review tools (design 2026-11-29 §6.3,
§6.4, §6.5, §6.6). A task item on Review for a suggested link whose kind is not known (`any`) is asked "Link it, or not
related?"; its answers are heard in natural words (`match.LINK_SYNONYMS`, read only for a link answer of an item with one
suggestion) and "yes" there means Link; "link it" is answered "Which way? …" and stages nothing, and a way said is staged
and said back with its direction. Keep on such a card says the link still waits. Every other card asks, offers and hears
what it did. Names are made up."""
import json
import re
from datetime import date, datetime
from pathlib import Path

import pytest

from test_link_question_rule import _tasks, _world
from test_spoken import FORBID, task, task_entry

from factotum import mcp_server as MS, review_mcp as RM, review_pass as P, review_queue, spoken, tray
from factotum.aloud import guide as G, match as M, session as S, turns as T
from factotum.db import connect, init_db

D = date(2026, 11, 19)
NOW = datetime(2026, 11, 19, 8, 30)
BY = "page · Desk"
ROOT = Path(__file__).resolve().parent.parent
NAMES = {12: "Draft the talk", 34: "Hand in the report", 56: "Book the room"}

NEW_TEMPLATES = {
    "q_link_any": "Link it, or not related?", "q_link_any_n": "Link the {nth}, or is the {nth} not related?",
    "o_step_1": "this one is a step of the other", "o_has_step_1": "the other is a step of this one",
    "o_waits_1": "this one waits on the other", "o_frees_1": "the other waits on this one",
    "o_step_n": "for the {nth}, this one is a step of the other", "o_has_step_n": "for the {nth}, the other is a step of this one",
    "o_waits_n": "for the {nth}, this one waits on the other", "o_frees_n": "for the {nth}, the other waits on this one",
    "c_has_step": "making {other} a step of it", "c_frees": "making {other} wait on it",
}
UNCHANGED_TEMPLATES = {"o_link_1": "link it", "o_link_n": "link the {nth}", "o_not_related_1": "not related",
                       "o_not_related_n": "the {nth} is not related", "o_same_1": "the same task", "o_same_n": "the {nth} is the same task",
                       "c_step_of": "making it a step of {other}", "c_waits_on": "making it wait on {other}"}
# "kept_unlinked" replaced "kept_link" ("Kept. The suggested link still waits, so it comes back.") on purpose: since 2026-12-11
# Keep leaves a kind-`any` suggested link unlinked (the owner's decision).
NEW_SAID = {"which_way": "Which way? You can say: {ways}.", "kept_unlinked": "Kept, and not linked to the other task."}
LINK_SYNONYMS = {
    "link": {"link", "link it", "link them", "link these", "theyre linked", "they are linked", "accept the link"},
    "not_related": {"theyre not related", "they are not related", "not linked", "dont link them", "no link"},
    "same": {"same task", "the same", "theyre the same task", "they are the same task", "its the same task"},
    "step": {"a step of it", "its a step of it"}, "waits": {"waits on it", "it waits on it"},
}
WHICH_WAY = ("Which way? You can say: this one is a step of the other, the other is a step of this one, this one waits on the other, "
             "the other waits on this one, or the same task.")
ANY_WORDS = [("done", "done"), ("keep", "keep"), ("later", "later, with a day"), ("drop", "drop"), ("link:5", "link it"),
             ("not_related:5", "not related"), ("step:5", "this one is a step of the other"), ("has_step:5", "the other is a step of this one"),
             ("waits:5", "this one waits on the other"), ("frees:5", "the other waits on this one"), ("same:5", "the same task"),
             ("pin", "pin it to Top"), ("longterm", "long-term")]


@pytest.fixture(autouse=True)
def _reviews_day(monkeypatch):
    monkeypatch.setattr(review_queue, "today", lambda cfg: D)
    monkeypatch.setattr(RM, "_local_now", lambda cfg: NOW)


def m(text, options, state="item", question=False):
    return M.match(text, options=options, state=state, question=question, today=D, now=NOW)


def sugg(E, kind, other=34, dir="out"):
    return {"evidence_id": E, "kind": kind, "other": other, "dir": dir, "other_name": NAMES[other], "why": "one thread"}


def ve(reasons, suggestions=(), rec=None, **kw):
    """A View entry of Task-12 built as `review_pass` builds one: its options from `review_pass.options` itself."""
    e = task_entry(task(12, NAMES[12], **kw), reasons, rec=rec, link_suggestions=list(suggestions))
    e["options"] = P.options(e["item"], rec, [], D)
    return e


def said(e):
    return spoken.entry(e, D, NAMES)


def words(e):
    return [(o["id"], o["words"]) for o in said(e)["options"]]


def opts(e):
    return said(e)["options"]


ANY = ve(["link_suggested"], [sugg(5, "any")])
PART = ve(["link_suggested"], [sugg(5, "part_of")])
SAME = ve(["link_suggested"], [sugg(5, "same_as")])
TWO = ve(["link_suggested"], [sugg(5, "any"), sugg(6, "part_of", other=56)])
PLAIN = ve(["slipped"], due="2026-11-17")
PROPOSAL = task_entry(task(12, NAMES[12]), ["planner"], evidence=[{"id": 7, "kind": "proposal", "label": "Task-12 → due Fri", "reason": "x",
                                                                    "change": {"task_id": 12, "op": "set", "fields": {"due": "2026-11-20"}}}])


# --- the spoken card ----------------------------------------------------------------------------------------------------

def test_a_kind_any_link_card_asks_the_links_question(conn, cfg):
    s = said(ANY)
    assert s["question"] == "Link it, or not related?"
    assert s["say"] == "Suggested link: Draft the talk. One link suggested: it is related to Hand in the report."
    assert words(ANY) == ANY_WORDS
    E = _world(conn, "any")                                                  # the same through the real pass
    P.begin_or_resume(conn, cfg, D, by=BY)
    conn.commit()
    e = P.entry(conn, cfg, D, "t:12")
    assert e["spoken"]["question"] == "Link it, or not related?"
    assert [o["words"] for o in e["spoken"]["options"]][4:11] == [w for _, w in ANY_WORDS[4:11]]
    assert [o["id"] for o in e["spoken"]["options"]][4:11] == [f"{n}:{E}" for n in ("link", "not_related", "step", "has_step", "waits", "frees", "same")]


def test_every_other_card_asks_what_it_asked(conn, cfg, tmp_path):
    base = [("done", "done"), ("keep", "keep"), ("later", "later, with a day"), ("drop", "drop")]
    beside = [("pin", "pin it to Top"), ("longterm", "long-term")]
    new_any = ve(["new", "link_suggested"], [sugg(5, "any")])
    fading_any = ve(["fading", "link_suggested"], [sugg(5, "any")], fade_at="2026-11-22", last_reviewed_at="2026-11-01")
    assert said(new_any)["question"] == "Keep, or drop?"
    assert said(fading_any)["question"] == "Keep, drop, or long-term?"
    assert words(new_any) == words(fading_any) == ANY_WORDS                  # the link answers say their words wherever they are offered
    assert (said(PLAIN)["question"], words(PLAIN)) == ("Keep, later, or drop?", base + beside)
    assert (said(SAME)["question"], words(SAME)) == ("Merge them, or not the same?", base + [("merge:5", "merge them"), ("not_related:5", "not related")] + beside)
    # the known kinds through the real pass: the recommendation's own question, today's words
    for kind, q, ws in (("part_of", "Link it?", [("rec", "yes")] + base + [("link:1", "link it"), ("not_related:1", "not related")] + beside),
                        ("same_as", "Merge them, or not the same?", base + [("merge:1", "merge them"), ("not_related:1", "not related")] + beside)):
        c = connect(tmp_path / f"{kind}.db")
        init_db(c)
        _world(c, kind)
        P.begin_or_resume(c, cfg, D, by=BY)
        c.commit()
        e = P.entry(c, cfg, D, "t:12")
        assert (e["spoken"]["question"], [(o["id"], o["words"]) for o in e["spoken"]["options"]]) == (q, ws), kind
        c.close()


def test_change_in_words_without_own_is_as_before_and_with_own_says_the_direction():
    row = lambda tid, kind, other: {"task_id": tid, "op": "link", "fields": {"kind": kind, "other": other}}
    assert spoken.change({"op": "link", "fields": {"kind": "part_of", "other": 34}}, D, NAMES) == "making it a step of Hand in the report"
    assert spoken.change(row(12, "part_of", 34), D, NAMES) == "making it a step of Hand in the report"
    assert spoken.change(row(12, "waits_on", 34), D, NAMES) == "making it wait on Hand in the report"
    assert spoken.change(row(34, "part_of", 12), D, NAMES) == "making it a step of Draft the talk"     # today's, with no own
    assert spoken.change(row(34, "waits_on", 12), D, NAMES) == "making it wait on Draft the talk"
    assert spoken.change({"task_id": 12, "op": "unlink", "fields": {"kind": "part_of", "other": 34}}, D, NAMES) == "unlinking it from Hand in the report"
    assert spoken.change(row(12, "part_of", 34), D, NAMES, own=12) == "making it a step of Hand in the report"
    assert spoken.change(row(12, "waits_on", 34), D, NAMES, own=12) == "making it wait on Hand in the report"
    assert spoken.change(row(34, "part_of", 12), D, NAMES, own=12) == "making Hand in the report a step of it"
    assert spoken.change(row(34, "waits_on", 12), D, NAMES, own=12) == "making Hand in the report wait on it"


# --- hearing -----------------------------------------------------------------------------------------------------------------

PHRASES = sorted({p for ps in LINK_SYNONYMS.values() for p in ps} | {M._clean(v.lower()) for k, v in NEW_TEMPLATES.items()
                                                                      if k.startswith("o_") and "{nth}" not in v})
WANT_ANY = {**{p: f"{n}:5" for n, ps in LINK_SYNONYMS.items() for p in ps},
            "this one is a step of the other": "step:5", "the other is a step of this one": "has_step:5",
            "this one waits on the other": "waits:5", "the other waits on this one": "frees:5"}


@pytest.mark.parametrize("phrase", PHRASES)
def test_each_phrase_names_its_one_option(phrase):
    got = m(phrase, opts(ANY))
    assert (got.kind, got.option) == ("decide", WANT_ANY[phrase]), phrase
    for p, want in (("not related", "not_related:5"), ("link it", "link:5"), ("the same task", "same:5"), ("keep", "keep"), ("done", "done"),
                    ("drop", "drop"), ("later", "later"), ("pin it", "pin"), ("long term", "longterm")):
        got = m(p, opts(ANY))
        assert (got.option) == want, p


@pytest.mark.parametrize("phrase", PHRASES)
def test_no_new_phrase_is_taken_on_a_card_without_the_option(phrase):
    assert m(phrase, opts(PLAIN)) is None, phrase
    assert m(phrase, opts(PROPOSAL)) is None, phrase
    got = m(phrase, opts(PART))                                                 # a known kind: only Link and Not related are offered
    name = WANT_ANY[phrase].split(":")[0]
    if name in ("link", "not_related"):
        assert (got.kind, got.option) == ("decide", f"{name}:5"), phrase
    else:
        assert got is None, phrase
    got = m(phrase, opts(SAME))
    if name == "not_related":
        assert (got.kind, got.option) == ("decide", "not_related:5"), phrase
    else:
        assert got is None, phrase


def test_a_proposals_dismiss_takes_no_card_phrase():
    o = [{"id": "dismiss:7", "words": "no to the change"}, {"id": "accept:7", "words": "accept the change"}, {"id": "keep", "words": "keep"}]
    for p in ("dismiss it", "ignore it", "not a task", "dismiss"):
        assert m(p, o) is None, p


def test_yes_is_link_only_on_a_kind_any_suggestion():
    assert (m("yes", opts(ANY)).kind, m("yes", opts(ANY)).option) == ("decide", "link:5")
    assert m("yeah", opts(ANY)).option == "link:5"
    assert m("yes", opts(ANY), question=True).kind == "yes"                    # a standing question is answered first
    assert m("and yes", opts(ANY)) is None                                     # an ear's extra word is never taken off a yes
    rec = {"answer": "link", "steps": ["link:5"], "label": "Link it", "basis": "", "said": "Link it?", "basis_said": "", "source": "rule:test"}
    part_rec = ve(["link_suggested"], [sugg(5, "part_of")], rec=rec)
    assert (m("yes", opts(part_rec)).kind, m("yes", opts(part_rec)).option) == ("decide", "rec")
    assert m("yes", opts(PART)).kind == "yes" and m("yes", opts(PART)).option is None       # recommendations off: as before
    assert m("no", opts(ANY)).kind == "no" and m("no", opts(ANY)).option is None            # never Not related
    assert m("yes", opts(PLAIN)).kind == "yes"


def test_two_suggestions_take_only_the_ordinal_words():
    o = opts(TWO)
    assert [x["id"] for x in o][4:13] == ["link:5", "not_related:5", "step:5", "has_step:5", "waits:5", "frees:5", "same:5", "link:6", "not_related:6"]
    for p in ("link it", "same task", "the same task", "a step of it", "not related", "theyre not related", "this one is a step of the other"):
        assert m(p, o) is None, p
    assert m("yes", o).kind == "yes" and m("yes", o).option is None
    got = m("for the first, this one is a step of the other", o)
    assert (got.kind, got.option) == ("decide", "step:5")
    assert m("for the first, the other waits on this one", o).option == "frees:5"
    assert m("link the second", o).option == "link:6"
    assert m("the first is not related", o).option == "not_related:5"
    assert said(TWO)["question"] == "Link the first, or is the first not related?"
    later = ve(["link_suggested"], [sugg(6, "part_of", other=56), sugg(5, "any")])
    assert said(later)["question"] == "Link the second, or is the second not related?"


# --- Review aloud and the review tools ---------------------------------------------------------------------------------------

class Aloud:
    def __init__(self, db, cfg):
        self.db, self.cfg, self.seq = str(db), cfg, 0
        c = connect(db)
        P.begin_or_resume(c, cfg, D, by=BY)
        self.sid = S.start(c, "Desk")[0]["id"]
        c.commit()
        c.close()

    def front(self):
        c = connect(self.db)
        try:
            return T.front_seen(c, self.cfg, D)
        finally:
            c.close()

    def turn(self, text):
        self.seq += 1
        front = self.front()
        c = connect(self.db)
        t = S.open_turn(c, self.sid, self.seq, front, "typed")
        c.commit()
        c.close()
        return T.take(self.db, self.cfg, D, session_id=self.sid, seq=self.seq, front=front, presses=t["presses"], by="typed", text=text)

    def rows(self):
        c = connect(self.db)
        try:
            return {k: (e, m_) for k, e, m_ in tray.read(c)["entries"]}
        finally:
            c.close()

    def question(self):
        c = connect(self.db)
        try:
            return c.execute("SELECT question_json FROM aloud_sessions WHERE id = ?", (self.sid,)).fetchone()[0]
        finally:
            c.close()


def _db(tmp_path, name, kind="any"):
    p = tmp_path / f"{name}.db"
    c = connect(p)
    init_db(c)
    if kind is None:
        _tasks(c, 12)
        c.execute("UPDATE tasks SET last_reviewed_at = NULL WHERE id = 12")
        c.commit()
        E = None
    else:
        E = _world(c, kind)
    c.close()
    return p, E


def ctx_for(db, cfg):
    return MS.Context(connect(db), cfg, writer=lambda: connect(db), apply_writes=False, source="connector")


def call(ctx, name, args=None):
    r = MS.dispatch(ctx, {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args or {}}})["result"]
    text = "".join(c["text"] for c in r["content"] if c["type"] == "text")
    return (True, text) if r["isError"] else (False, json.loads(text))


def test_link_it_on_kind_any_asks_which_way_and_the_next_words_decide(tmp_path, cfg):
    p, E = _db(tmp_path, "tools")
    ctx = ctx_for(p, cfg)
    assert not call(ctx, "review_start")[0]
    c = connect(p)
    before = tray.read(c)["entries"]
    c.close()
    assert call(ctx, "review_decide", {"ref": "t:12", "decision": f"link:{E}"}) == (True, WHICH_WAY)
    c = connect(p)
    assert tray.read(c)["entries"] == before == []
    c.close()
    err, out = call(ctx, "review_decide", {"ref": "t:12", "decision": f"has_step:{E}"})
    assert not err and out["status"] == "staged" and out["said"] == "Staged: making Hand in the report a step of it."
    assert out["data"] == RM.SAID["data"]                                     # the other task's name is said: the answer is data
    # by voice, typed: "link it", then a way
    p, E = _db(tmp_path, "aloud")
    a = Aloud(p, cfg)
    assert a.front() == "t:12"
    out = a.turn("link it")
    assert out["how"] == "matched" and out["reply"] == [WHICH_WAY], out
    assert a.rows() == {} and a.question() is None                            # nothing staged, nothing stored as a question
    out = a.turn("the other is a step of this one")
    assert out["how"] == "matched" and out["reply"][0] == "Staged: making Hand in the report a step of it.", out
    e, meta = a.rows()[f"rel:34:part_of:12"]
    assert {k: e[k] for k in ("task_id", "op", "fields", "ev")} == {"task_id": 34, "op": "link", "fields": {"kind": "part_of", "other": 12}, "ev": E}
    c = connect(p)
    assert {r["key"]: r["state"] for r in P.view(c, cfg, D)["list"]}["t:12"] == "answered"
    c.close()


@pytest.mark.parametrize("phrase,said_back", [
    ("this one is a step of the other", "Staged: making it a step of Hand in the report."),
    ("this one waits on the other", "Staged: making it wait on Hand in the report."),
    ("the other waits on this one", "Staged: making Hand in the report wait on it."),
    ("yes", None)])
def test_each_way_is_said_back_with_its_direction(tmp_path, cfg, phrase, said_back):
    p, E = _db(tmp_path, "w")
    a = Aloud(p, cfg)
    out = a.turn(phrase)
    if said_back is None:                                                     # "yes" on kind any is Link: which way?
        assert out["reply"] == [WHICH_WAY] and a.rows() == {}
        return
    assert out["how"] == "matched" and out["reply"][0] == said_back, out


@pytest.mark.parametrize("kind,phrase,reply", [
    ("part_of", "link it", ["Linked.", "That's everything. Nothing is staged."]),
    ("part_of", "link them", ["Linked.", "That's everything. Nothing is staged."]),
    ("any", "same task", None)])
def test_a_known_kinds_link_and_the_same_task_say_todays_words(tmp_path, cfg, kind, phrase, reply):
    p, E = _db(tmp_path, "k", kind)
    a = Aloud(p, cfg)
    out = a.turn(phrase)
    if reply is not None:
        assert out["reply"] == reply, out
        return
    p2, _ = _db(tmp_path, "k2", kind)
    b = Aloud(p2, cfg)
    want = b.turn("the same task")                                            # today's words for the same option
    assert (out["how"], out["what"], out["reply"]) == (want["how"], want["what"], want["reply"]) == (
        "matched", f"same:{E}", ["Merge Hand in the report into Draft the talk? Draft the talk is the one that stays."]), out
    assert a.rows() == {}


def test_keep_on_a_link_card_says_it_is_left_unlinked(tmp_path, cfg):
    """Changed on purpose (2026-12-11, the owner's decisions): Task-34 is no longer a second card for a kind-`any` suggestion,
    so the walk ends after the Keep, and Keep leaves the link unlinked (the dismissal staged beside it, deciding the item)
    and says so instead of "the suggested link still waits"."""
    p, E = _db(tmp_path, "keep")
    a = Aloud(p, cfg)
    out = a.turn("keep")
    assert out["how"] == "matched" and out["reply"][0] == "Kept, and not linked to the other task.", out
    assert out["reply"][1:] == ["That's everything. One decision: one kept. Apply them now, or leave them for the screen?"], out
    e, meta = a.rows()["12"]
    assert e == {"task_id": 12, "op": "keep", "fields": {}, "label": "kept"} and meta["decides"] == "t:12"
    e, meta = a.rows()[f"e:{E}"]
    assert e == {"task_id": 12, "op": "judge_evidence", "fields": {"evidence_id": E, "verdict": "dismissed"},
                 "label": "not linked to Task-34"} and meta["decides"] == "t:12"
    p, _ = _db(tmp_path, "known", "part_of")                               # a known kind's link: Keep is said as before (the walk's recording)
    a = Aloud(p, cfg)
    out = a.turn("keep")
    assert out["reply"] == ["Kept."], out
    p, _ = _db(tmp_path, "plain", None)
    a = Aloud(p, cfg)
    out = a.turn("keep")
    assert out["reply"] == ["Kept.", "That's everything. One decision: one kept. Apply them now, or leave them for the screen?"], out
    p, E = _db(tmp_path, "tool")                                              # the review tools say it too
    ctx = ctx_for(p, cfg)
    call(ctx, "review_start")
    err, out = call(ctx, "review_decide", {"ref": "t:12", "decision": "keep"})
    assert not err and out["said"] == "Kept, and not linked to the other task."


def test_what_are_the_options_names_link_first_then_the_ways(tmp_path, cfg):
    p, E = _db(tmp_path, "opts")
    a = Aloud(p, cfg)
    out = a.turn("what are the options")
    assert out["reply"] == ["I heard “what are the options”, which isn't an answer here. You can say done, keep, later, with a day, drop, "
                            "link it, not related, this one is a step of the other, the other is a step of this one, this one waits on "
                            "the other, the other waits on this one, or the same task, or tap."], out
    ctx = ctx_for(p, cfg)
    err, text = call(ctx, "review_decide", {"ref": "t:12"})
    assert err and text == ("Say what to do with it: done, keep, later, with a day, drop, link it, not related, this one is a step of the "
                            "other, the other is a step of this one, this one waits on the other, the other waits on this one, or the same task.")


# --- the words ------------------------------------------------------------------------------------------------------------------

def test_the_new_words_pass_the_spoken_checks():
    for table, new, path in ((spoken.TEMPLATES, NEW_TEMPLATES, "factotum/spoken.py"), (RM.SAID, NEW_SAID, "factotum/review_mcp.py")):
        src = (ROOT / path).read_text(encoding="utf-8")
        for k, v in new.items():
            assert table[k] == v, k
            assert len(re.findall(rf'"{re.escape(k)}":', src)) == 1, k
    for k, v in UNCHANGED_TEMPLATES.items():
        assert spoken.TEMPLATES[k] == v, k
    assert RM.SAID["edited"] == "Staged: {parts}."
    assert {k: set(v) for k, v in M.LINK_SYNONYMS.items()} == LINK_SYNONYMS
    texts = [v.format(nth="first", other="Hand in the report", ways="this one is a step of the other, or the same task")
             for v in list(NEW_TEMPLATES.values()) + list(NEW_SAID.values())] + [WHICH_WAY] + sorted(PHRASES)
    for s in texts:
        assert not FORBID.search(s) and not spoken.FORBIDDEN.search(s), s
        assert not re.search(r"\b(blocked|dependency)\b", s, re.I), s
        assert RM.speakable(s) == s, s
    for ws in M.LINK_SYNONYMS.values():
        for w in ws:
            assert w == M.normalise(w), w
            assert w not in M.COMMANDS and not any(w in v for v in M.COMMANDS.values()) and w not in M.YES and w not in M.NO, w


def test_the_guide_lists_the_link_cards_answers(cfg):
    by = {(e.say, e.state): e for e in G.ENTRIES}
    for say, opt in (("link it", "link:1"), ("not related", "not_related:1"), ("the other is a step of this one", "has_step:1")):
        e = by[(say, "review link")]
        assert e.group == "review" and e.expect == ("decide", opt)
        got = M.match_in(say, G.state_for("review link", cfg, D), today=D, now=NOW)
        assert (got.kind, got.option) == ("decide", opt)
        assert G.WORDS[e.does_key]
