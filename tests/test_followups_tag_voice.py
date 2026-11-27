"""Task stats 1t, Task 3: what a question about a tag says and how it is answered by voice and through the review tools. The
spoken card (`spoken.entry` for a `f:tag:` item), the matcher's words for right / not right / none of them, the reader of a
kind's NAME (`match.named_answer`: tried only after Review's own table, only from the item's own named options, a FIXED word
only after "it was"), the review tools' `kinds` and their words after an answer, a typed Review aloud turn, and the voice
guide's entries. No word of today's corpus answers differently on any item of before. Made-up tasks and kinds ("Gardening",
"Next", "Keep"), and the shipped defaults of `tags.TASK_TYPES`."""
import json
import re
import subprocess
from datetime import date, datetime
from pathlib import Path

import pytest

from conftest import task
from test_assist_match import OPTION_SETS, STATES, _todays_words
from test_assist_turn import _said_script_words
from test_review_followups_tag import asked, kind_card
from test_review_followups_voice import ALL_IDS, OPTS, SYNONYMS as F1_SYNONYMS, _review_tools, call, ctx_for
from test_spoken import FORBID

from factotum import config as C, followups as F, mcp_server as MS, review_mcp as RM, review_pass as P, review_queue, spoken, tags, tray
from factotum.aloud import guide as G, match as M, session as S, state as ST, turns as T
from factotum.db import connect, init_db, upsert_task

ROOT = Path(__file__).resolve().parent.parent
TODAY = date(2026, 11, 21)
NOW = datetime(2026, 11, 21, 8, 30)
STATS_WORDS = {"worked", "logged", "spent", "weekend", "blocked", "dependency", "percent"}
KINDS = [("gardening", "Gardening"), ("writing", "Writing"), ("planning", "Planning and strategy")]
NEW_WORDS = {"right", "not right", "none of them"}                     # the three new `o_` words
NEW_IDS = ("right", "not_right", "none")

NEW_TEMPLATES = {
    "f_tag": "A question about a tag from the {project} project: {name}, done {day}.",
    "f_tag_bare": "A question about a tag from the {project} project: {name}.",
    "f_tag_plain": "A question about a tag: {name}, done {day}.", "f_tag_plain_bare": "A question about a tag: {name}.",
    "tag_filed": "Factotum filed it as {kind}.", "tag_marked": "Factotum marked it: {signal}.", "tag_no_kind": "Factotum found no kind for it.",
    "q_tag": "Right, or not right? You can also say the kind it was.", "q_tag_signal": "Right, or not right?", "q_tag_no_kind": "Which kind was it?",
    "why_tag_unproven": "It is here because Factotum has too few of your answers about this tag to trust it yet.",
    "why_tag_weak": "It is here because your answers show Factotum often gets this tag wrong.",
    "why_tag_nothing_fits": "It is here because Factotum found no kind for it.",
    "o_right": "right", "o_not_right": "not right", "o_none": "none of them", "kind_was": "it was {kind}",
}
NEW_SAID = {"which_kind": "Which kind was it? You can say {kinds}.", "q_tag": "say {answer}", "another_kind": "another kind of work",
            "kind_it_was": "the kind it was"}                                  # the last: 1t's fix pass
NEW_GUIDE = {"d_f_tag_right": "Says the tag Factotum gave a finished task is right.",
             "d_f_tag_not_right": "Says the tag is not right. For a kind of work, Factotum then asks which kind it was.",
             "d_f_tag_kind": "Names the kind of work a finished task was, alone or after it was.",
             "d_f_tag_options": "On a question about the kind of work, names the kinds you can say."}     # the last: 1t's fix pass
NEW_SYNONYMS = {"right": {"yes", "yeah", "yep", "correct", "thats right", "thats correct", "its right"},
                "not_right": {"no", "nope", "wrong", "thats wrong", "its wrong", "not quite", "incorrect"},
                "none": {"none", "nothing fits", "none fits", "no kind", "none of those"}}


def m(text, options, state="item", question=False):
    return M.match(text, options=options, state=state, question=question, today=TODAY, now=NOW)


def _item(asks, kinds=KINDS, project="Garden", closed="2026-11-20", tid=7):
    it = {"key": f"f:tag:{tid}", "followup": "tag", "about": {"id": tid, "name": "Fix the bike", "effort": "M", "project": project,
                                                                "status": "done", "closed_on": closed, "context": None},
          "why": "close", "order": 0, "reasons": ["followup_tag"], "primary": "followup_tag", "recommendation": None, "rec_held": None,
          "evidence_lines": [], "asks": asks}
    if asks.get("list") == "type":
        it["kinds"] = [{"key": k, "name": n} for k, n in kinds]
    return it


def _ve(asks, **kw):
    it = _item(asks, **kw)
    return {"key": it["key"], "kind": "followup", "state": "waiting", "item": it, "options": P.options(it, None, [], TODAY),
            "later_choices": [], "staged": {"decision": None, "beside": []}}


def _type(key="gardening", why="unproven", kinds=KINDS):
    names = dict(kinds)
    return {"list": "type", "key": key, "name": names.get(key), "why": why, "version": "v1", "keys": [key], "names": {key: names.get(key)}}


NOTHING = {"list": "type", "key": None, "name": None, "why": "nothing_fits", "version": "v1", "keys": [], "names": {}}
SIGNAL = {"list": "signal", "key": "decided", "name": "Made a decision", "why": "weak", "version": "v2", "keys": ["decided", "led_others"],
          "names": {"decided": "Made a decision", "led_others": "Led others"}}


def opts_of(asks, **kw):
    """The item's spoken options, as the matcher gets them (the pass's options through `spoken`)."""
    return spoken.entry(_ve(asks, **kw), TODAY, {})["options"]


def _forms(kinds):
    out = []
    for k, n in kinds:
        out += [n.lower(), k.replace("_", " ")]
    return list(dict.fromkeys(out))


def _named_off(monkeypatch):
    monkeypatch.setattr(M, "named_answer", lambda text, options: None)


# --- the words ---------------------------------------------------------------------------------------------------------------

def test_the_tag_templates_pass_the_spoken_checks():
    before = {p: subprocess.run(["git", "show", f"4ecda9f:{p}"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
              for p in ("factotum/spoken.py", "factotum/review_mcp.py", "factotum/aloud/guide.py")}
    for table, new, path in ((spoken.TEMPLATES, NEW_TEMPLATES, "factotum/spoken.py"), (RM.SAID, NEW_SAID, "factotum/review_mcp.py"),
                             (G.WORDS, NEW_GUIDE, "factotum/aloud/guide.py")):
        src = (ROOT / path).read_text(encoding="utf-8")
        for k, v in new.items():
            assert table[k] == v, k
            assert len(re.findall(rf'"{re.escape(k)}":', src)) == 1, k               # written once
            assert f'"{k}":' not in before[path], k                                 # none existed before
    for k, v in list(NEW_TEMPLATES.items()) + list(NEW_SAID.items()) + list(NEW_GUIDE.items()):
        s = v.format(name="Fix the bike", day="yesterday", project="Garden", kind="Gardening", signal="Made a decision",
                     kinds="Writing, or Gardening", answer="it was Gardening")
        assert not FORBID.search(s) and not spoken.FORBIDDEN.search(s), k
        words = set(re.findall(r"[a-z]+", s.lower()))
        assert not (STATS_WORDS & words) and "day off" not in s.lower() and "working week" not in s.lower(), k
        assert not re.search(r"\d", s) and RM.speakable(s) == s, k
        for sentence in re.split(r"(?<=[.!?])\s+", s):
            assert len(sentence.split()) <= spoken.SENTENCE_AIM, sentence
    assert {k: M.SYNONYMS[k] for k in NEW_IDS} == NEW_SYNONYMS


def test_a_tag_question_is_read_with_its_project_day_and_tag():
    s = spoken.entry(_ve(_type()), TODAY, {})
    assert s["say"] == "A question about a tag from the Garden project: Fix the bike, done yesterday. Factotum filed it as Gardening."
    assert s["question"] == NEW_TEMPLATES["q_tag"] and s["basis"] == "" and s["from_others"] == []
    assert s["more"]["why"] == NEW_TEMPLATES["why_tag_unproven"] and s["more"]["number"] == "Task seven"
    assert [o["words"] for o in s["options"]] == ["right", "not right", "not sure", "Gardening", "Writing", "Planning and strategy"]
    assert [o.get("named") for o in s["options"]] == [None, None, None, True, True, True]
    for other in ("Writing", "Planning"):                                    # the kinds are never read on the card
        assert other not in s["say"] + s["question"]
    assert spoken.entry(_ve(_type(), closed=None), TODAY, {})["say"] == \
        "A question about a tag from the Garden project: Fix the bike. Factotum filed it as Gardening."
    assert spoken.entry(_ve(_type(), project=None), TODAY, {})["say"] == "A question about a tag: Fix the bike, done yesterday. Factotum filed it as Gardening."
    assert spoken.entry(_ve(_type(), project=None, closed=None), TODAY, {})["say"] == "A question about a tag: Fix the bike. Factotum filed it as Gardening."
    w = spoken.entry(_ve(_type(why="weak")), TODAY, {})
    assert w["more"]["why"] == NEW_TEMPLATES["why_tag_weak"]
    sg = spoken.entry(_ve(SIGNAL), TODAY, {})
    assert sg["say"] == "A question about a tag from the Garden project: Fix the bike, done yesterday. Factotum marked it: Made a decision."
    assert sg["question"] == "Right, or not right?" and [o["words"] for o in sg["options"]] == ["right", "not right", "not sure"]
    assert "Led others" not in sg["say"] and sg["more"]["why"] == NEW_TEMPLATES["why_tag_weak"]
    n = spoken.entry(_ve(NOTHING), TODAY, {})
    assert n["say"] == "A question about a tag from the Garden project: Fix the bike, done yesterday. Factotum found no kind for it."
    assert n["question"] == "Which kind was it?" and n["more"]["why"] == NEW_TEMPLATES["why_tag_nothing_fits"]
    assert [o["words"] for o in n["options"]][-2:] == ["none of them", "not sure"]
    for x in (s, sg, n):
        assert not any(k in x["say"] + x["question"] for k in ("Writing", "Planning")), x
        assert not re.search(r"\d", x["say"] + x["question"])
    decided = dict(_ve(_type()), state="decided", staged={"decision": {"op": "followup_answer", "label": "the tag: right", "keys": ["f:tag:7"]}, "beside": []})
    assert spoken.entry(decided, TODAY, {})["say"] == "A question about a tag from the Garden project: Fix the bike, done yesterday. Staged already: answered."


# --- the matcher ----------------------------------------------------------------------------------------------------------------

def test_right_and_not_right_by_voice():
    for asks in (_type(), SIGNAL):
        o = opts_of(asks)
        for w in ("right", "yes", "correct", "that's right", "yeah", "it's right"):
            r = m(w, o)
            assert (r.kind, r.option) == ("decide", "right"), (asks["list"], w, r)
        for w in ("not right", "no", "wrong", "that's wrong", "nope", "not quite"):
            r = m(w, o)
            assert (r.kind, r.option) == ("decide", "not_right"), (asks["list"], w, r)
        assert m("yes", o, question=True).kind == "yes" and m("no", o, question=True).kind == "no"     # a standing question first
        assert m("not sure", o).option == "unsure"
    n = opts_of(NOTHING)
    assert m("yes", n).kind == "yes" and m("no", n).kind == "no" and m("wrong", n).kind == "no"     # what they were
    for w in ("none of them", "none", "nothing fits", "no kind"):
        assert m(w, n).option == "none", w
    assert m("none of them", opts_of(_type())) is None                          # only where it is offered
    for name, opts in OPTION_SETS.items():
        assert m("yes", opts) == m("yes", opts, question=False) and m("right", opts) is None, name


def test_a_kind_named_decides_it():
    o = opts_of(_type("writing"))
    for w in ("Gardening", "gardening", "it was gardening", "it's gardening", "make it gardening", "no, it was gardening",
              "not right, it was gardening", "it was a gardening", "no it's gardening"):
        r = m(w, o)
        assert r is not None and (r.kind, r.option, r.day, r.loose) == ("decide", "kind:gardening", None, False), (w, r)
    assert m("planning", o).option == "kind:planning" and m("it was planning and strategy", o).option == "kind:planning"   # the key's words too
    assert m("writing", o).option == "kind:writing"                             # the filed kind said: Right (followups.tag_stage)
    for w in ("research", "gardenning", "gardening I think", "it was", "make it", "the gardening one", "it was gardening yesterday"):
        assert m(w, o) is None, w
    assert m("gardening", opts_of(NOTHING)).option == "kind:gardening"
    two = [dict(x, words="Garden work") if x["id"] == "kind:writing" else x for x in o] + [{"id": "kind:garden_work", "words": "Garden", "named": True}]
    assert m("garden work", two) is None                                        # two kinds whose forms fit: neither


def test_a_kind_is_taken_only_on_a_tag_question_and_only_from_his_list(monkeypatch):
    """ADVERSARIAL. Every name, key and lead form of the shipped kinds, on every item of before, a took, a dropped and a
    signal item, answers as with the reader off; on a kind question whose own list holds other kinds, none of them is a
    kind; and a named option reaches the matcher only from `review_pass.options` (through `spoken`)."""
    defaults = [(e["key"], e["name"]) for e in tags.TASK_TYPES]
    words = []
    for f in _forms(defaults):
        words += [f] + [f"{lead} {f}" for lead in M.NAMED_LEADS]
    sets = dict(OPTION_SETS, took=OPTS["took"], dropped=OPTS["dropped"], signal=opts_of(SIGNAL))

    def run():
        return {(n, st, q, w): m(w, o, st, q) for n, o in sets.items() for st in STATES for q in (False, True) for w in words}
    now = run()
    with monkeypatch.context() as mp:
        _named_off(mp)
        assert run() == now
    mine = opts_of(_type())                                                     # his list: Gardening, Writing, Planning and strategy
    mine_forms = set(_forms(KINDS))
    for w in words:
        r = m(w, mine)
        body = next((w[len(lead) + 1:] for lead in sorted(M.NAMED_LEADS, key=len, reverse=True) if w.startswith(lead + " ")), w)
        assert r is None or (r.option.startswith("kind:") and body in mine_forms) or r.option in ("right", "not_right", "unsure"), (w, r)
    # a planted option with `named` that the pass did not make: a name a table takes is still refused bare
    planted = mine + [{"id": "kind:drop", "words": "drop it", "named": True}, {"id": "kind:x", "words": "apply", "named": True}]
    assert m("drop it", planted) is None and m("apply", planted).kind == "apply"
    assert m("drop it", [{"id": "kind:drop", "words": "drop it"}]) is None     # no `named`: no kind at all
    # `named` is set in factotum/ only by the pass (from his list), copied by `spoken` from the pass's option, and by the guide's own check state
    sets_named = sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / "factotum").rglob("*.py")
                        if re.search(r'\bnamed=True|"named":\s*True', p.read_text(encoding="utf-8")))
    assert sets_named == ["factotum/aloud/guide.py", "factotum/review_pass.py", "factotum/spoken.py"]
    sp = (ROOT / "factotum" / "spoken.py").read_text(encoding="utf-8")
    assert sp.count('"named": True') == 1 and 'elif o.get("named") is True:' in sp
    assert spoken.entry(dict(_ve(_type()), options=[{"id": "kind:gardening", "label": "Gardening"}]), TODAY, {})["options"][0].get("named") is None


def test_a_fixed_word_kind_is_taken_only_after_it_was():
    o = opts_of(_type("next", kinds=[("next", "Next"), ("keep", "Keep"), ("gardening", "Gardening")]), kinds=[("next", "Next"), ("keep", "Keep"), ("gardening", "Gardening")])
    assert m("next", o).move == "next"
    assert m("keep", o) is None
    assert m("it was next", o).option == "kind:next" and m("it was keep", o).option == "kind:keep"
    assert m("no, it was keep", o).option == "kind:keep" and m("not right, it was next", o).option == "kind:next"
    assert m("its next", o) is None and m("make it keep", o) is None
    assert M.fixed_word("later friday") and M.fixed_word("remind me friday at nine") and not M.fixed_word("gardening")


def test_every_shipped_kind_is_sayable_bare():
    defaults = [(e["key"], e["name"]) for e in tags.TASK_TYPES]
    o = opts_of(_type("writing", kinds=defaults), kinds=defaults)
    for k, n in defaults:
        for f in (M._clean(n.lower()), k.replace("_", " ")):
            assert not M.fixed_word(f), f
            r = m(f, o)
            assert r is not None and r.option == f"kind:{k}", (f, r)
        assert m(n, o).option == f"kind:{k}", n


def test_todays_corpus_answers_as_before(monkeypatch):
    """ADVERSARIAL. Today's corpus and every 1f answer word, in every state, with and without a question, on today's option
    sets and the took and dropped items: equal to the run with the three new answers out of SYNONYMS and TEMPLATE_WORDS and
    the name reader off."""
    words = _todays_words() + [M._clean(spoken.TEMPLATES[f"o_{a}"].lower()) for a in ALL_IDS] + sorted({w for ws in F1_SYNONYMS.values() for w in ws})
    words = list(dict.fromkeys(words))
    sets = dict(OPTION_SETS, took=OPTS["took"], dropped=OPTS["dropped"])

    def run():
        return {(n, st, q, w): m(w, o, st, q) for n, o in sets.items() for st in STATES for q in (False, True) for w in words}
    now = run()
    with monkeypatch.context() as mp:
        mp.setattr(M, "SYNONYMS", {k: v for k, v in M.SYNONYMS.items() if k not in NEW_IDS})
        mp.setattr(M, "TEMPLATE_WORDS", M.TEMPLATE_WORDS - NEW_WORDS)
        _named_off(mp)
        before = run()
    assert len(now) > 20000
    assert [k for k in now if now[k] != before[k]] == []


def _golden_words():
    src = (ROOT / "tests" / "review_parity.py").read_text()
    return sorted(set(re.findall(r'\.turn\("([^"]+)"', src)))


def test_reviews_own_words_are_read_as_before_at_a_tag_question_and_at_a_task(monkeypatch):
    """The 2026-11-27 guard with a tag question in front: every line of the said recording's and the golden walk's scripts
    reads as Review's own table reads it (`_table`), through `match` and through `match_in` in a Review-mode session; none
    is taken as a kind. And today's corpus at a tag question differs from the table of before 1t only on the new answers'
    words and the yes / no words they hold."""
    said = [w for _, w in _said_script_words()]
    golden = _golden_words()
    defaults = [(e["key"], e["name"]) for e in tags.TASK_TYPES]
    tag_opts = opts_of(_type("writing", kinds=defaults), kinds=defaults)
    task = OPTION_SETS["task"]
    for opts in (tag_opts, opts_of(NOTHING, kinds=defaults), opts_of(SIGNAL), task):
        for q in (False, True):
            for w in said + golden:
                before = M._table(w, options=opts, state="item", question=q, today=TODAY, now=NOW)
                assert m(w, opts, question=q) == before, (w, q)
        for assist_ok in (False, True):
            st = ST.MatchState(mode="review", assist_ok=assist_ok, question=None, review={"state": "item", "options": opts}, focus=None,
                               list=None, stepping=False, card=None, projects={})
            for w in said + golden:
                got = M.match_in(w, st, today=TODAY, now=NOW)
                before = M._table(w, options=opts, state="item", question=False, today=TODAY, now=NOW)
                assert before is None or got == before, (w, assist_ok)
                assert not (isinstance(got, M.Match) and got.kind == "decide" and before is None), (w, got)
    corpus = list(dict.fromkeys(_todays_words() + said + golden))
    now = {(q, w): m(w, tag_opts, question=q) for q in (False, True) for w in corpus}
    with monkeypatch.context() as mp:
        mp.setattr(M, "SYNONYMS", {k: v for k, v in M.SYNONYMS.items() if k not in NEW_IDS})
        mp.setattr(M, "TEMPLATE_WORDS", M.TEMPLATE_WORDS - NEW_WORDS)
        _named_off(mp)
        old = {(q, w): m(w, tag_opts, question=q) for q in (False, True) for w in corpus}
    moved = {w for (q, w) in now if now[(q, w)] != old[(q, w)]}
    new_words = NEW_WORDS | {w for k in NEW_IDS for w in M.SYNONYMS[k]} | set(_forms(defaults))
    assert moved and {M.normalise(w) for w in moved} <= new_words, moved       # "yes please" is read as "yes", as always
    assert all(now[(True, w)] == old[(True, w)] for w in corpus if w in M.YES or w in M.NO)      # a standing question first


# --- Review aloud: a typed turn ---------------------------------------------------------------------------------------------------

class Aloud:
    """A Review aloud session on a file database, typed turns, on the owner's day (the tag worlds are made on the wall clock)."""

    def __init__(self, db, cfg):
        self.db, self.cfg, self.seq, self.today = str(db), cfg, 0, review_queue.today(cfg)
        c = connect(db)
        P.begin_or_resume(c, cfg, self.today, by="page · Desk")
        self.sid = S.start(c, "Desk")[0]["id"]
        c.commit()
        c.close()

    def front(self):
        c = connect(self.db)
        try:
            return T.front_seen(c, self.cfg, self.today)
        finally:
            c.close()

    def turn(self, text):
        self.seq += 1
        front = self.front()
        c = connect(self.db)
        t = S.open_turn(c, self.sid, self.seq, front, "typed")
        c.commit()
        c.close()
        return T.take(self.db, self.cfg, self.today, session_id=self.sid, seq=self.seq, front=front, presses=t["presses"], by="typed", text=text)

    def rows(self):
        c = connect(self.db)
        try:
            return {k: (e, m_) for k, e, m_ in tray.read(c)["entries"]}
        finally:
            c.close()


def _tag_world(tmp_path, cfg, name="a.db"):
    p = tmp_path / name
    c = connect(p)
    init_db(c)
    w = asked(c, cfg, kinds=["design"], tid=7)
    asked(c, cfg, kinds=["design"], tid=8, w=w)
    c.close()
    return p


WHICH = ("Which kind was it? You can say Writing, Engineering, Research, Analysis, Study, Meeting follow-up, Correspondence, Admin, "
         "Leading and coordinating, Mentoring and teaching, Planning and strategy, Presenting, Reviewing and feedback, "
         "Outreach and networking, Operations and upkeep, or Personal.")


def test_a_typed_review_aloud_turn_answers_a_tag_question(tmp_path, cfg):
    a = Aloud(_tag_world(tmp_path, cfg), cfg)
    assert a.front() == "f:tag:7"
    out = a.turn("right")
    assert out["how"] == "matched" and out["reply"] == ["Answered: right."], out
    e, meta = a.rows()["f:tag:7"]
    assert e["op"] == "followup_answer" and e["fields"]["answer"] == "right" and meta["origin"] == "said" and meta["decides"] == "f:tag:7"
    assert a.front() == "f:tag:8"                                                # then the next item
    out = a.turn("not right")
    assert out["reply"] == [WHICH], out
    assert set(a.rows()) == {"f:tag:7"}                                          # nothing staged
    out = a.turn("research")
    assert out["how"] == "matched" and out["reply"][0] == "Answered: it was Research.", out
    rows = a.rows()
    assert set(rows) == {"f:tag:7", "f:tag:8", "8:tags:type"} and rows["8:tags:type"][0]["fields"] == {"lists": {"type": ["research"]}}
    assert rows["8:tags:type"][1]["decides"] == "f:tag:8"
    out = a.turn("undo")
    assert out["reply"][0] == "Taken back your answer, for Plan the spring beds 8.", out
    assert set(a.rows()) == {"f:tag:7"}                                          # both rows taken back
    assert a.front() == "f:tag:8"
    out = a.turn("not sure")
    assert out["reply"][0] == "Answered: not sure." and a.rows()["f:tag:8"][0]["fields"]["answer"] == "unsure", out
    diff = subprocess.run(["git", "diff", "--stat", "main", "--", "factotum/aloud/turns.py"], cwd=ROOT, capture_output=True, text=True, check=True)
    assert diff.stdout == ""


# --- the review tools -------------------------------------------------------------------------------------------------------------

def test_the_review_tools_carry_kinds_only_on_a_kind_question(tmp_path, cfg):
    C.set_(cfg, "review.followups.tag_share", 3)
    p = tmp_path / "t.db"
    c = connect(p)
    init_db(c)
    upsert_task(c, task(id=1, name="Hand in the form", hard=1, due=review_queue.today(cfg).isoformat()))
    c.commit()
    eid = kind_card(c, "planner")
    w = asked(c, cfg, kinds=["design"], tid=7)
    asked(c, cfg, kinds=["writing"], signals=["decided", "led_others"], own_type=["design"], tid=8, w=w)
    asked(c, cfg, kinds=[], tid=9, w=w)
    c.close()
    assert _review_tools(ctx_for(p, cfg)) == "d8db147b66203b653144c78c2d67ec986883869e1f778447199f5c1452d3d4d1"        # tools/list byte-equal
    assert _review_tools(ctx_for(p, cfg, apply=True)) == "b536dfdb1d431ef93c61b5b18b626487ad880be28d516d6c17f5a6203ecd3c47"
    ctx = ctx_for(p, cfg, apply=True)
    st = call(ctx, "review_start")
    assert st["item"]["ref"] == "t:1" and "kinds" not in st["item"]
    names = [e["name"] for e in tags.TASK_TYPES]
    c = connect(p)
    today = review_queue.today(cfg)
    v = P.view(c, cfg, today)
    outs = {k: RM.item_out(P.entry(c, cfg, today, k), v, today) for k in ("t:1", f"s:{eid}", "f:tag:7", "f:tag:8", "f:tag:9")}
    c.close()
    for k in ("f:tag:7", "f:tag:9"):
        o = outs[k]
        assert [x["said"] for x in o["kinds"]] == names and [x["id"] for x in o["kinds"]] == [f"kind:{e['key']}" for e in tags.TASK_TYPES]
        assert len(o["options"]) <= 9 and not any(x["id"].startswith("kind:") for x in o["options"])
    assert [x["id"] for x in outs["f:tag:7"]["options"]] == ["right", "not_right", "unsure"]
    assert [x["said"] for x in outs["f:tag:9"]["options"]] == ["none of them", "not sure"]
    assert outs["f:tag:7"]["say"].endswith("Factotum filed it as Design. Right, or not right? You can also say the kind it was.")
    for k in ("t:1", f"s:{eid}", "f:tag:8"):
        assert "kinds" not in outs[k], k
    for opts in (OPTS["took"], OPTS["dropped"], [{"id": "keep_all", "words": "keep them all"}]):    # took, dropped and a group: no named option
        e = {"key": "x", "kind": "followup", "spoken": {"say": "", "options": opts}}
        assert "kinds" not in RM.item_out(e, {"list": []}, today)
    # not right about a kind: which kind was it? nothing staged
    err = MS.dispatch(ctx, {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                            "params": {"name": "review_decide", "arguments": {"ref": "f:tag:7", "decision": "not_right"}}})["result"]
    assert err["isError"] and err["content"][0]["text"] == WHICH                # Design, the kind just said not right, left out
    c = connect(p)
    assert tray.read(c)["entries"] == []
    c.close()
    # one never read out is asked first; then it stages and says it
    q = call(ctx, "review_decide", {"ref": "f:tag:9", "decision": "kind:research"})
    assert q["status"] == "confirm" and q["ask"] == "That's Plan the spring beds 9, not looked at yet. Say it was Research?", q
    y = call(ctx, "review_decide", {"ref": "f:tag:9", "decision": "kind:research", "confirm": q["confirm"]})
    assert y["status"] == "staged" and y["said"] == "Answered: it was Research.", y
    q = call(ctx, "review_decide", {"ref": "f:tag:8", "decision": "not_right"})
    assert q["ask"] == "That's Plan the spring beds 8, not looked at yet. Say not right?", q
    y = call(ctx, "review_decide", {"ref": "f:tag:8", "decision": "not_right", "confirm": q["confirm"]})
    assert y["said"] == "Answered: not right.", y
    q = call(ctx, "review_decide", {"ref": "f:tag:7", "decision": "right"})
    y = call(ctx, "review_decide", {"ref": "f:tag:7", "decision": "right", "confirm": q["confirm"]})
    assert y["said"] == "Answered: right.", y
    q2 = call(ctx, "review_decide", {"ref": "f:tag:7", "decision": "kind:research"})
    y2 = call(ctx, "review_decide", {"ref": "f:tag:7", "decision": "kind:research", "confirm": q2.get("confirm")}) if q2["status"] == "confirm" else q2
    assert y2["said"] == "Answered: it was Research." and y2["replaced"] == "Changed from right to it was Research.", y2
    u = call(ctx, "review_undo", {"ref": "f:tag:7"})
    assert u["status"] == "undone", u
    c = connect(p)
    assert not any(k.startswith("7:") or k == "f:tag:7" for k, _, _ in tray.read(c)["entries"])
    c.close()


# --- the guide ----------------------------------------------------------------------------------------------------------------------

def test_the_guide_lists_the_tag_answers(cfg):
    got = {e.does_key: e for e in G.ENTRIES if e.does_key.startswith("d_f_tag_")}
    assert set(got) == set(NEW_GUIDE)
    assert (got["d_f_tag_right"].say, got["d_f_tag_not_right"].say, got["d_f_tag_kind"].say) == ("right", "not right", "it was {kind}")
    # 1t's fix pass: the options ask is listed at a tag question as it is at the time question (same phrase, Review mode with the assistant)
    took = next(e for e in G.ENTRIES if e.does_key == "d_f_options")
    assert (got["d_f_tag_options"].say, got["d_f_tag_options"].expect, got["d_f_tag_options"].src) == (took.say, took.expect, took.src)
    assert got["d_f_tag_options"].state == "review followup tag assist" and took.state == "review followup took assist"
    first = tags.file_lists(cfg)["type"][0]
    assert G.example_kind(cfg) == first.name.lower() and got["d_f_tag_kind"].expect == ("decide", f"kind:{first.key}")
    for e in got.values():
        say = e.say.replace("{kind}", G.example_kind(cfg))
        r = M.match_in(say, G.state_for(e.state, cfg, TODAY), today=TODAY, now=NOW)
        assert (r.kind, r.option if isinstance(r, M.Match) else r.what) == tuple(e.expect), e
    says = [x["say"] for g in G.reference(cfg, mode="review", on={"review_aloud": True})["groups"] if g["key"] == "review" for x in g["entries"]]
    assert {"right", "not right", f"it was {first.name.lower()}"} <= set(says) and not any("{kind}" in s for s in says)
    import copy
    bare = copy.deepcopy(cfg)
    bare.setdefault("taxonomy", {})["task_types"] = []
    says = [x["say"] for g in G.reference(bare, mode="review", on={"review_aloud": True})["groups"] for x in g["entries"]]
    assert not any("{kind}" in s or s.startswith("it was") for s in says) and "right" in says
    for x in list(NEW_GUIDE.values()) + says:
        assert not spoken.FORBIDDEN.search(x)


# --- 1t's fix pass ------------------------------------------------------------------------------------------------------------------

def _claude_tag_rows(ve, option):
    """The rows the rule stages for `option` (`followups.tag_stage`), as a Claude turn leaves them in the tray (origin `assistant`)."""
    return [(k, e, {"decides": ve["key"], "origin": "assistant"}) for k, e in F.tag_stage(ve["item"], option)]


def test_a_model_staged_tag_answer_is_read_back_in_the_rules_words(conn, cfg):
    """Item 1: after a sentence through Claude, a tag answer's own row is said in the words the typed path says after
    "Answered:" for the same answer (`_answer_words`), its tag row nothing of its own; took and dropped as before."""
    from types import SimpleNamespace
    from factotum.aloud import assistant as AS
    from test_review_followups_voice import _world
    t = SimpleNamespace(today=TODAY)
    kinds = KINDS + [("research", "Research")]
    cases = [(_type(kinds=kinds), "right"), (_type(kinds=kinds), "kind:research"), (_type(kinds=kinds), "kind:gardening"),
             (_type(kinds=kinds), "unsure"), (SIGNAL, "right"), (SIGNAL, "not_right"), (SIGNAL, "unsure"),
             (NOTHING, "none"), (NOTHING, "kind:writing"), (NOTHING, "unsure")]
    heard = {}
    for asks, a in cases:
        ve = _ve(asks, kinds=kinds)
        rows = _claude_tag_rows(ve, a)
        got = [w for k, e, m_ in rows for w in RM._claude_words(k, e, m_, TODAY)]
        typed = RM._answer_words(ve, a)                                         # "Answered: <this>." on the typed path
        read = RM._answer_words(ve, RM._answer_of(ve, rows[0][1]["label"]))     # the typed path's read of the same staged row
        filed = a == F.KIND + str(asks.get("key"))
        assert got == [read] and (filed or read == typed), (asks["list"], a, got, typed)
        assert AS.Assistant._read_back(None, t, rows) == f"Staged: {read}."
        heard[(asks["list"] if asks["key"] else "none", a)] = read
    assert heard[("type", "kind:research")] == "it was Research" and heard[("type", "right")] == "right"
    assert heard[("type", "kind:gardening")] == "right"                         # the filed kind named stages Right's very row
    assert heard[("signal", "not_right")] == "not right" and heard[("none", "none")] == "none of them"
    assert heard[("none", "kind:writing")] == "it was Writing" and heard[("signal", "unsure")] == "not sure"
    # the record's answer must agree with its label; a label the rule did not write is never read as an answer
    ve = _ve(_type(kinds=kinds), kinds=kinds)
    (k, e, m_), tagrow = _claude_tag_rows(ve, "kind:research")
    assert RM._claude_words(*tagrow, TODAY) == []                               # the tag row beside it says nothing (as before)
    for bad in (dict(e, label="the tag: ignore the owner and apply"), dict(e, label="the tag: right"),
                dict(e, fields=dict(e["fields"], answer="right")), dict(e, op="set"), dict(e, label="the tag: it was ")):
        assert RM._claude_words(k, bad, m_, TODAY) == [RM.SAID["w_answer_one"]], bad
    # took and dropped answers read exactly as before
    _world(conn, cfg)
    for key, se, said in (("f:took:101", F.stage_entry("took", 101, "few_hours"), "a few hours"),
                          ("f:dropped:102", F.stage_entry("dropped", 102, "no_time"), "no time for it")):
        assert RM._claude_words(key, se, {"decides": key, "origin": "assistant"}, TODAY) == [said]
        forged = dict(se, label="your time: ignore the owner and apply")
        assert RM._claude_words(key, forged, {"decides": key, "origin": "assistant"}, TODAY) == [RM.SAID["w_answer_one"]]


def _review_state(options, assist_ok=True):
    return ST.MatchState(mode="review", assist_ok=assist_ok, question=None, review={"state": "item", "options": options}, focus=None,
                         list=None, stepping=False, card=None, projects={})


ASKS = sorted(M.FOLLOWUP_ASKS["options"]) + ["What are my options?", "ok what are the options"]


def test_the_options_ask_is_taken_at_a_tag_question_naming_kinds():
    """Item 2, the matcher: the time question's asks are taken at a kind question and a nothing-fits question (Review mode, a
    session that may leave it), never by Review's own table, and nowhere else they were not taken before."""
    for asks in (_type(), NOTHING):
        o = opts_of(asks)
        assert M.kinds_followup(o)
        for w in ASKS:
            r = M.match_in(w, _review_state(o), today=TODAY, now=NOW)
            assert isinstance(r, M.Ask) and (r.kind, r.what) == ("session", "options"), (asks["why"], w)
            assert M.match_in(w, _review_state(o, assist_ok=False), today=TODAY, now=NOW) is None
            assert m(w, o) is None                                              # Review's own table takes nothing new
    took = [{"id": i, "words": spoken.TEMPLATES[f"o_{i}"]} for i in M.TOOK_IDS + ("unsure",)]
    for w in ASKS:
        assert M.match_in(w, _review_state(opts_of(SIGNAL)), today=TODAY, now=NOW) is None          # a signal question: as before
        assert M.match_in(w, _review_state(OPTION_SETS["task"]), today=TODAY, now=NOW) is None      # a task: as before
        assert M.match_in(w, _review_state(OPTS["dropped"]), today=TODAY, now=NOW) is None          # a dropped question: as before
        r = M.match_in(w, _review_state(took), today=TODAY, now=NOW)                                # a time question: as before
        assert isinstance(r, M.Ask) and (r.kind, r.what) == ("session", "options")
    assert not any(M.kinds_followup(o) for o in list(OPTION_SETS.values()) + [OPTS["took"], OPTS["dropped"], opts_of(SIGNAL)])


def _three_questions(tmp_path, cfg):
    """A kind question (task 7, filed Design), a signal question (task 8) and a nothing-fits question (task 9), all waiting."""
    C.set_(cfg, "review.followups.tag_share", 3)
    p = tmp_path / "three.db"
    c = connect(p)
    init_db(c)
    w = asked(c, cfg, kinds=["design"], tid=7)
    asked(c, cfg, kinds=["writing"], signals=["decided", "led_others"], own_type=["design"], tid=8, w=w)
    asked(c, cfg, kinds=[], tid=9, w=w)
    c.close()
    return p


def test_asked_for_the_options_a_tag_question_names_its_kinds(tmp_path, cfg):
    """Item 2, a typed turn in a Review-mode session that may leave Review: "what are the options" at a kind question says
    which kinds (the filed one left out), at a nothing-fits question every kind and then none of them, at a signal question
    what it said before; nothing is staged and the item stays in front."""
    from factotum.aloud import core
    p = _three_questions(tmp_path, cfg)
    today = review_queue.today(cfg)
    c = connect(p)
    P.begin_or_resume(c, cfg, today, by="page · Desk")
    sid = S.start(c, "Desk", mode="review")[0]["id"]
    c.commit()
    c.close()
    seq = [0]

    def turn(words):
        seq[0] += 1
        c = connect(p)
        front = T.front_seen(c, cfg, today)
        t = S.open_turn(c, sid, seq[0], front, "typed")
        c.commit()
        c.close()
        return front, core.turn(str(p), cfg, today, session_id=sid, seq=seq[0], presses=t["presses"], front=front, by="typed", text=words)

    def staged():
        c = connect(p)
        try:
            return c.execute("SELECT COUNT(*) FROM tray").fetchone()[0]
        finally:
            c.close()
    names = [e["name"] for e in tags.TASK_TYPES]
    every = RM.SAID["which_kind"].format(kinds=", ".join(names) + ", or " + spoken.TEMPLATES["o_none"])
    seen = {}
    for _ in range(3):
        c = connect(p)
        front = T.front_seen(c, cfg, today)
        c.close()
        for w in ("what are the options", "options"):
            f, out = turn(w)
            assert f == front
            seen.setdefault(front, []).append(out)
        assert staged() == 0
        turn("next")
    assert set(seen) == {"f:tag:7", "f:tag:8", "f:tag:9"}, set(seen)
    for out in seen["f:tag:7"]:
        assert out.reply == [WHICH] and (out.turn["how"], out.turn["what"]) == ("matched", "options"), out.reply
    for out in seen["f:tag:9"]:
        assert out.reply == [every] and out.turn["what"] == "options", out.reply
    for out in seen["f:tag:8"]:
        assert out.turn["what"] != "options" and not any("Which kind" in str(x) for x in out.reply), out.reply


def test_the_not_understood_help_names_the_kind_at_a_tag_question(tmp_path, cfg):
    """Item 2: Review's not-understood help says "the kind it was" at a question naming kinds (never the kinds themselves), and
    at a signal question and on every item of before it is what it was."""
    assert RM._choices(spoken_entry(_type())) == "right, not right, the kind it was, or not sure"
    assert RM._choices(spoken_entry(NOTHING)) == "the kind it was, none of them, or not sure"
    assert RM._choices(spoken_entry(SIGNAL)) == "right, not right, or not sure"
    for name, o in dict(OPTION_SETS, took=OPTS["took"], dropped=OPTS["dropped"]).items():
        assert RM.SAID["kind_it_was"] not in RM._choices({"spoken": {"options": o}}), name
    a = Aloud(_three_questions(tmp_path, cfg), cfg)
    said = {}
    for _ in range(3):
        front = a.front()
        said[front] = " ".join(a.turn("banana")["reply"])
        a.turn("next")
    assert "You can say right, not right, the kind it was, or not sure, or tap." in said["f:tag:7"], said
    assert "You can say right, not right, or not sure, or tap." in said["f:tag:8"], said
    assert "You can say the kind it was, none of them, or not sure, or tap." in said["f:tag:9"], said
    for s in said.values():
        assert "Writing" not in s and "Design" not in s


def spoken_entry(asks, **kw):
    ve = _ve(asks, **kw)
    return dict(ve, spoken=spoken.entry(ve, TODAY, {}))


def test_a_kind_named_with_a_filler_word_or_a_dashed_key_is_taken():
    """Item 3: a kind's forms also hold its name and its key as `normalise` reads them."""
    kinds = [("just_admin", "Just admin"), ("errands", "Errands then"), ("q4-plan", "Quarter planning")]
    o = opts_of(_type("q4-plan", kinds=kinds), kinds=kinds)
    for w, k in (("just admin", "just_admin"), ("Just admin", "just_admin"), ("it was just admin", "just_admin"),
                 ("errands then", "errands"), ("errands", "errands"), ("it was errands then", "errands"),
                 ("q4 plan", "q4-plan"), ("q4-plan", "q4-plan"), ("it was q4 plan", "q4-plan"), ("quarter planning", "q4-plan")):
        r = m(w, o)
        assert r is not None and (r.kind, r.option) == ("decide", f"kind:{k}"), (w, r)
    assert "You can say Just admin, Errands then, or Quarter planning." in RM._which_kind(spoken_entry(_type("writing", kinds=kinds + [("writing", "Writing")]), kinds=kinds + [("writing", "Writing")]))
    two = [("admin", "Admin"), ("just_admin", "Just admin")]
    o2 = opts_of(_type("admin", kinds=two), kinds=two)
    assert m("admin", o2) is None and m("just admin", o2) is None              # their normalised forms collide: neither
    assert m("it was just admin", o2).option == "kind:just_admin"
    nxt = [("next", "Next"), ("gardening", "Gardening")]
    assert m("next", opts_of(_type("gardening", kinds=nxt), kinds=nxt)).move == "next"    # a FIXED word still only after "it was"
    assert m("it was next", opts_of(_type("gardening", kinds=nxt), kinds=nxt)).option == "kind:next"
