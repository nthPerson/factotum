"""The assistant, stage 2A, Task 6: the fast path. `match.match_in` over a state read from the session (`aloud/state.py`):
Review's table first and unchanged, and in a session that may leave Review the stage-2 rows, whole utterances with closed
slots only; and the confirmation table of what is asked first (`aloud/confirm.py`, design §6.3)."""
import ast
import dataclasses
import itertools
import random
import re
import sqlite3
from datetime import date, datetime
from pathlib import Path

import pytest

from stage4_helpers import mk

from factotum import config as C, review_pass as P, spoken, tray, views
from factotum.aloud import confirm as CF, focus as F, match as M, session as S, state as ST
from factotum.db import begin_write, connect, init_db

TODAY = date(2026, 11, 18)                 # a Wednesday, as tests/test_aloud_match.py
NOW = datetime(2026, 11, 18, 10, 0)
D = TODAY


def task_opts():
    return [{"id": "done", "words": "done"}, {"id": "keep", "words": "keep"}, {"id": "later", "words": "later, with a day"},
            {"id": "drop", "words": "drop"}, {"id": "pin", "words": "pin it to Top"},
            {"id": "longterm", "words": "long-term"}]


OPTION_SETS = {"task": task_opts(), "rec": task_opts() + [{"id": "rec", "words": "yes"}],
               "card": [{"id": "create", "words": "create it"}, {"id": "dismiss", "words": "dismiss it"}],
               "group": [{"id": "keep_all", "words": "keep them all"}, {"id": "drop", "words": "drop"}], "none": None}
STATES = ("item", "checkpoint", "end", "empty", "none")


@pytest.fixture(scope="module")
def projects():
    return ST.projects_of(C.load(Path(__file__).parent / "fixtures" / "factotum.fixture.yaml"))


def review(options=None, state="item", question=None, assist_ok=False, projects=None, asked=False):
    rv = {"state": state, "options": options}
    if asked:
        rv["asked"] = True
    return ST.MatchState(mode="review", assist_ok=assist_ok, question=question, review=rv, focus=None, list=None,
                         stepping=False, card=None, projects=projects or {})


HEARD = {"kind": "task", "open": True, "heard": True}
LIST3 = {"n": 3, "read": 3, "page_left": False, "view": "most_important", "takes_window": False}


def assist(projects=None, *, focus=HEARD, lst=LIST3, question=None):
    return ST.MatchState(mode="assist", assist_ok=True, question=question, review=None, focus=focus, list=lst,
                         stepping=False, card=None, projects=projects or {})


def mi(text, st):
    return M.match_in(text, st, today=TODAY, now=NOW)


def m(text, options=None, state="item", question=False):
    return M.match(text, options=options, state=state, question=question, today=TODAY, now=NOW)


# --- Review mode is today's -----------------------------------------------------------------------------------------

def _todays_words() -> list[str]:
    out = []
    for ws in M.COMMANDS.values():
        out += sorted(ws)
    for ws in M.SYNONYMS.values():
        out += sorted(ws)
    for d in M.PHRASES.values():
        for ws in d.values():
            out += sorted(ws)
    out += sorted(M.CONTINUE) + sorted(M.YES) + sorted(M.NO) + sorted(M.NO_ASKED) + sorted(M.TEMPLATE_WORDS)
    out += ["later", "later friday", "snooze it", "put it off until friday", "not now until next week", "snooze friday",
            "later with a day", "remind me tomorrow at 9", "remind me friday", "and keep", "oh and keep", "is stop",
            "thanks that's all", "ok keep it"]
    return list(dict.fromkeys(out))


@pytest.mark.parametrize("assist_ok", [False, True])
@pytest.mark.parametrize("state,question", [("item", None), ("checkpoint", None), ("item", "decide"), ("end", None),
                                            ("item", "apply"), ("item", "heard")])
def test_review_mode_takes_todays_table_first(state, question, assist_ok, projects):
    """Every word set of today's table, in Review mode, is answered exactly as `match` answers it, whatever the session may do
    besides (Planner's call 13): the stage-2 rows are tried only after `match` answered nothing."""
    for name, opts in OPTION_SETS.items():
        st = review(opts, state, question, assist_ok, projects)
        for w in _todays_words():
            want = m(w, opts, state, question in ("decide", "apply", "heard"))
            if want is not None or not assist_ok:
                assert mi(w, st) == want, (name, w)


def test_claudes_own_question_and_a_day_question_are_passed_as_turns_passes_them():
    """`question` for `match` is True for decide, apply and heard, and for Claude's own question (`review["asked"]`); a "day"
    question is turns' to answer before the match, so `match` gets False, as turns gives it."""
    o = OPTION_SETS["task"]
    assert mi("okay", review(o, question="decide")).kind == "yes"
    assert mi("okay", review(o, asked=True)).kind == "yes"
    assert mi("okay", review(o, question="day")) is None and m("okay", o) is None
    assert mi("okay", review(o)) is None


def test_a_review_only_session_takes_nothing_new(projects):
    """A session started with no mode (`assist_ok` 0) stays Review's for its life: no stage-2 row ever matches in it, even
    in a state that holds a list, a focus and a choice question (Planner's call 2)."""
    for st in (review(task_opts(), projects=projects), review(None, "none", projects=projects),
               ST.MatchState(mode="assist", assist_ok=False, question="choice", review=None, focus=HEARD, list=LIST3,
                             stepping=False, card=None, projects=projects)):
        for w in ("what's overdue", "where were we", "the second one", "what have I staged", "back to review", "for DiCE Lab",
                  "I've got ten minutes", "hang on", "pin that", "the other one", "actually, keep it", "what can I say"):
            assert not isinstance(mi(w, st), M.Ask), w
            assert mi(w, st) == m(w, st.review["options"] if st.review else None, st.review["state"] if st.review else "none"), w


def _corpus() -> list[str]:
    """Every string literal of tests/test_aloud_match.py (its cases), as text the matcher is given."""
    tree = ast.parse((Path(__file__).parent / "test_aloud_match.py").read_text(encoding="utf-8"))
    out = [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str) and len(n.value) < 200]
    return list(dict.fromkeys(out))


def _vocabulary() -> list[str]:
    words = set()
    for w in _todays_words():
        words |= set(w.split())
    for table in (M.SESSION_ASKS, M.MODE_ASKS):
        for ws in table.values():
            for w in ws:
                words |= set(w.split())
    for table in (M.REFERENCES, M.CHANGES, M.VIEW_ASKS, M.CHOICE_ANSWERS):
        for p in table:
            words |= {x for x in p.split() if not x.startswith("<")}
    words |= set(M.EAR_LEAD) | set(M.ASSIST_LEAD) | {"friday", "tomorrow", "next", "week", "second", "tenth", "eleventh",
                                                       "dice", "lab", "ten", "481", "nine", "at", "the", "one", "yes", "no"}
    return sorted(words)


def test_with_assist_ok_false_match_in_is_match_on_every_input(projects):
    """A property: with `assist_ok` False, `match_in` equals `match` (called as turns.take calls it) on every case of the
    matcher's own tests and on four thousand word sequences drawn from every table's words, in every state, option set and
    question kind. Any disagreement is a bug."""
    rnd = random.Random(20261123)
    vocab = _vocabulary()
    texts = _corpus() + [" ".join(rnd.choice(vocab) for _ in range(rnd.randint(1, 5))) for _ in range(4000)]
    for (oname, opts), state, q in itertools.product(OPTION_SETS.items(), STATES, (None, "decide", "day", "choice")):
        st = review(opts, state, q, False, projects)
        for t in texts:
            assert mi(t, st) == m(t, opts, state, q == "decide"), (oname, state, q, t)
        sa = ST.MatchState(mode="assist", assist_ok=False, question=q, review=None, focus=HEARD, list=LIST3,
                           stepping=False, card=None, projects=projects)
        for t in texts[:800]:
            assert mi(t, sa) == m(t, None, "none", q == "decide"), (q, t)


def test_with_assist_ok_true_review_mode_still_answers_todays_table_first(projects):
    """With `assist_ok` True, every text `match` takes is answered as `match` answers it, over the same corpus."""
    rnd = random.Random(7)
    vocab = _vocabulary()
    texts = _corpus() + [" ".join(rnd.choice(vocab) for _ in range(rnd.randint(1, 4))) for _ in range(3000)]
    for (oname, opts), state in itertools.product(OPTION_SETS.items(), STATES):
        st = review(opts, state, None, True, projects)
        for t in texts:
            want = m(t, opts, state, False)
            if want is not None:
                assert mi(t, st) == want, (oname, state, t)


def test_review_mode_with_assist_ok_takes_session_mode_view_and_stats_asks_only(projects):
    # renamed on purpose (task stats 1v, Task 3): the fixed stats questions are taken after Review's table and the views;
    # every negative below is as it was
    st = review(task_opts(), assist_ok=True, projects=projects)
    assert mi("what's overdue", st) == M.Ask("view", "view", view="overdue", shape="list", words="whats overdue")
    assert mi("where were we", st).what == "where" and mi("what have I staged", st).what == "staged"
    assert mi("how was my week", st) == M.Ask("stats", "flow", span="this week", words="how was my week")
    assert mi("how is my follow through", st) == M.Ask("stats", "follow_through", words="how is my follow through")
    assert mi("how many did I finish in October", st) == M.Ask("stats", "finished", span="in october",
                                                               words="how many did i finish in october")
    assert mi("go through the DiCE Lab ones", st).project == "DiCE Lab"
    assert mi("for DiCE Lab", st) is None                 # Ruling 15: left to the item in Review mode
    for w in ("the second one", "what's next", "that one", "pin that", "move it to friday", "note that the venue changed"):
        assert mi(w, st) is None, w                       # Review's item is answered by Review's table; no list in Review mode
    card = review(OPTION_SETS["card"], assist_ok=True, projects=projects)
    assert mi("done", card) is None                       # not offered on a card: never a stage-2 change behind Review's back
    held = dataclasses.replace(card, focus=HEARD, list=LIST3)          # even a state that holds a focus and a list
    for w in ("done", "pin that", "move it to friday", "drop the second one", "the second one", "that one"):
        assert mi(w, held) is None, w


# --- whole utterances, closed slots --------------------------------------------------------------------------------------

def test_every_entry_is_a_whole_utterance(projects):
    st = assist(projects)
    assert mi("tell me what's overdue for the lab", st) is None
    assert mi("what's overdue please", st).view == "overdue"
    for w in ("what's overdue and what's pinned", "I think it's done", "done with the slides", "pin that one there",
              "please drop it now", "for DiCE Lab and FAMAIL", "note", "the second one is done", "what's due",
              "move it to friday and pin it", "number eleven", "drop the second one please now"):
        assert mi(w, st) is None, w


def test_slots_are_closed(projects):
    st = assist(projects)
    for w in ("I've got 481 minutes", "the eleventh one", "for the moon lab", "I've got 0 minutes", "number eleven",
              "later blursday", "move it to the conference", "remind me tomorrow at banana", "remind me yesterday at nine",
              "remind me today at 8 am", "what about the conference", "what's due whenever", "put it under the moon lab",
              "I've got lots of minutes", "I've got 0480 minutes"):
        assert mi(w, st) is None, w
    assert mi("I've got 480 minutes", st).minutes == 480
    assert mi("I have 1 minute", st).minutes == 1
    assert mi("I've got half an hour", st).minutes == 30
    assert mi("the tenth one", st).nth == 10 and mi("the last one", st).nth == -1 and mi("number ten", st).nth == 10
    assert mi("later next tuesday", st).day == "next tuesday"
    assert mi("remind me tomorrow at 9", st).at == "2026-11-19T09:00"
    assert mi("remind me today at 3 pm", st).at == "2026-11-18T15:00"
    assert mi("what's due this week", st).window == "this week"
    assert mi("for SCIBER-CT", st).project == "SCIBER-CT" and mi("for sciber ct", st).project == "SCIBER-CT"


def test_a_project_is_only_a_configured_name_or_alias():
    cfg = C.load(Path(__file__).parent / "fixtures" / "factotum.fixture.yaml")
    cfg["taxonomy"]["projects"] = [{"name": "DiCE Lab", "heard_as": ["dice"]}, {"name": "Today"}, {"name": "Review"},
                                   {"name": "Later"}, {"name": "Alpha Lab"}, {"name": "Alpha-Lab"}, {"name": "Beta", "heard_as": ["shared"]},
                                   {"name": "Gamma", "heard_as": ["shared"]}, {"name": "Construction Diagram/Doc AI"}]
    pj = ST.projects_of(cfg)
    st = assist(pj)
    assert mi("for dice", st).project == "DiCE Lab" and mi("dice tasks", st).project == "DiCE Lab"
    assert "alpha lab" not in pj and mi("for alpha lab", st) is None       # two projects read as the same words: neither
    assert "shared" not in pj and mi("for shared", st) is None             # an alias two projects share: neither
    assert pj["beta"] == "Beta" and pj["gamma"] == "Gamma"
    assert mi("for construction diagram doc ai", st).project == "Construction Diagram/Doc AI"
    # a project named like a command word or a window: fixed rows win, the project is reached only by its own rows
    assert mi("review", st) == M.Ask("mode", "review", words="review")
    assert mi("for review", st).project == "Review" and mi("for today", st).project == "Today"
    assert mi("what's due today", st).window == "today" and mi("later tasks", st).project == "Later"
    assert mi("put it under today", st).project == "Today"
    # a task's name is never a slot: nothing a task is called matches
    assert mi("pin buy the milk", st) is None and mi("buy the milk tasks", st) is None


def test_a_note_needs_dictation(projects):
    """A note is a fixed lead and the whole rest as his dictation; a lead with nothing after it (a pause after "note
    that"), or only filler words, is no note."""
    st = assist(projects)
    for w in ("note that", "note", "note that that", "Note that, um.", "note that uh", "note it", "note this", "note that so"):
        assert mi(w, st) is None, w
    r = mi("note that's the wrong room", st)
    assert (r.what, r.rest, r.said) == ("note", "thats the wrong room", "that's the wrong room")


@pytest.mark.parametrize("said,want", [
    ("note that Dr. O'Neil said 3:30, not 4", "Dr. O'Neil said 3:30, not 4"),
    ("Note, that Dr. O'Neil said 3:30, not 4", "Dr. O'Neil said 3:30, not 4"),
    ("note that we meet then", "we meet then"),
    ("note that we meet then please", "we meet then please"),
    ("Note that the room moved, thanks.", "the room moved, thanks."),
    ("Actually, note that the room moved.", "the room moved."),
    ("Um, note that Room 4B is booked", "Room 4B is booked"),
    ("Uh, actually, note the venue changed", "the venue changed"),
    ("  note  that\tDr. O'Neil said 3:30  ", "Dr. O'Neil said 3:30"),
    ("note that\nthe 1st floor is shut", "the 1st floor is shut"),
    ("Note that José’s café moved to 9 a.m.", "José’s café moved to 9 a.m."),
    ("note\u2014that the room moved", "the room moved"),
    ("note the long-term plan changed", "the long-term plan changed"),
])
def test_a_note_keeps_the_words_as_said(projects, said, want):
    """Ruling 14: what is written into the task is the text after the note's lead as given (capitals, apostrophes, digits,
    punctuation, the trailing words `normalise` drops, a final full stop); the matching still reads the normalised words."""
    r = mi(said, assist(projects))
    assert r.what == "note" and r.said == want, (said, r)
    assert r.rest == M.normalise(want) or r.rest == M.normalise(want + " x")[:-2], r


@pytest.mark.parametrize("said,want", [
    ("note that the meeting moved to the 21st", "the meeting moved to the 21st"),
    ("note that the meeting moved to the 22nd", "the meeting moved to the 22nd"),
    ("note that it moved to the 23rd floor", "it moved to the 23rd floor"),
    ("note that the 29th is out", "the 29th is out"),
    ("note that the 31st", "the 31st"),
    ("note that it's the 21st, not the 22nd.", "it's the 21st, not the 22nd."),
    ("note 21st is the deadline", "21st is the deadline"),
    ("note that 1st-floor room is shut", "1st-floor room is shut"),
    ("note that 1,000 people came", "1,000 people came"),
    ("note that it costs 3.50", "it costs 3.50"),
    ("note that 10:00: start", "10:00: start"),
    ("note that 5 o'clock is late", "5 o'clock is late"),
    ("note that R & D is done", "R & D is done"),
    ("note that 50% is done", "50% is done"),
    ("note that % is odd", "% is odd"),
    ("note that \U0001F389 we won", "\U0001F389 we won"),
    ("note that ... the room moved", "... the room moved"),
    ("note that U.S. rules apply", "U.S. rules apply"),
    ("note that #3 is next", "#3 is next"),
    ("note that C++ code", "C++ code"),
])
def test_a_note_keeps_tokens_that_normalise_to_no_word_or_to_several(projects, said, want):
    """A raw token may normalise to no word ("&", "%", "...", an emoji), one, or several ("21st" is "twenty first"): the
    words are lined up word by word, and the text is taken from the first raw token after the lead, so none is lost."""
    r = mi(said, assist(projects))
    assert r.what == "note" and r.said == want, (said, r)


TRICKY = ["21st", "22nd", "3rd", "31st", "1,000", "3.50", "3:30", "9", "a.m.", "p.m.", "long-term", "o'clock", "&", "%", "50%",
          "\U0001F389", "...", "U.S.", "e.g.", "#3", "@sam", "C++", "Dr.", "O'Neil", "José’s", "café", "Room", "4B", "then",
          "please", "thanks", "the", "venue", "moved", "1st-floor", "x/y", "(maybe)", "“quoted”", "it's", "—"]


def test_a_notes_words_are_kept_whatever_its_tokens(projects):
    """Two thousand notes of tokens that normalise to no word, one or several, behind four leads: `said` is the text after
    the lead every time, never None."""
    rnd = random.Random(14)
    st = assist(projects)
    leads = ["note that", "Note,", "Actually, note that", "Um, note", "note:", "note  that\t"]
    firsts = [w for w in TRICKY if w not in ("&", "%", "...", "\U0001F389", "—", "the", "please", "then", "thanks")]
    for _ in range(2000):
        body = " ".join([rnd.choice(firsts)] + [rnd.choice(TRICKY) for _ in range(rnd.randint(0, 6))])
        r = mi(f"{rnd.choice(leads)} {body}", st)
        assert r is not None and r.what == "note" and r.said == body.strip(), (body, r)


@pytest.mark.parametrize("said,want", [("note: call the venue", "call the venue"), ("Note that: call the venue.", "call the venue."),
                                       ("note : call the venue", "call the venue"), ("note:  Room 4B, then", "Room 4B, then"),
                                       ("note that : the room moved", "the room moved"), ("Actually, note: x", "x"),
                                       ("Um, note that: the room moved", "the room moved"),
                                       ("note: Dr. O: he's in at 3:30", "Dr. O: he's in at 3:30"),
                                       ("note: 10:00: start", "10:00: start")])
def test_a_typed_colon_after_the_lead_is_a_note(projects, said, want):
    """Only the note's lead may end in a typed colon: "note:", "note that:", "note :", "note that :"; a colon later in the
    note is the owner's and stays, in `rest` as `normalise` writes it and in `said` as typed."""
    r = mi(said, assist(projects))
    assert (r.what, r.rest, r.said) == ("note", M.normalise(want), want), (said, r)


def test_a_colon_is_read_only_after_the_notes_lead(projects):
    """At 72663da every one of these answered None (checked in a `git archive 72663da` copy), and so they do now: a
    typed stray colon never turns a line into a close, an Apply, a Later or a reference; and a note with a colon is still
    a change on the focus, never in Review mode (Ruling 13)."""
    st = assist(projects)
    for w in ("done:", "drop: it", "drop it:", "apply:", "again:", "later: friday", "pin: that", "what's due: today",
              "keep: it", "undo:", "the second: one", "for: the DiCE Lab"):
        assert mi(w, st) is None, w
    rv = review(task_opts(), assist_ok=True, projects=projects)
    for w in ("actually drop: it", "actually cancel:", "actually keep: it", "actually done:", "drop: it", "keep: it",
              "note: call the venue", "note that: the room moved"):
        assert mi(w, rv) is None and m(w, task_opts()) is None, w
    for w in ("note:", "note: that", "Note:call the venue", "note:: x", "note that:", "note that :", "note :"):
        assert mi(w, st) is None, w
    assert mi("note call Dr. O: he's in at 3:30", st).said == "call Dr. O: he's in at 3:30"
    assert mi("note: call the venue", assist(projects, focus=None)) is None           # a note needs the focus, colon or not


def test_a_colon_notes_words_are_the_typed_line_and_review_with_a_focus_takes_no_note(projects):
    """Task 6's two pins, carried to the whole-stage fix pass. (1) A typed colon note's `.words` is the line as typed, as
    `normalise` writes it with the colon after the lead kept (its lead too: a note's words are the whole line), the same
    shape as a note without a colon. (2) A Review-mode state built by hand WITH a focus (`state_of` never gives Review mode
    one) still answers None for a note, colon or not: a note is Assist mode's alone (Ruling 13)."""
    st = assist(projects)
    for typed, words in (("note: call the venue", "note: call the venue"), ("Note that: call the venue.", "note that: call the venue"),
                         ("note call the venue", "note call the venue")):
        r = mi(typed, st)
        assert r is not None and r.what == "note" and r.words == words, (typed, r)
    rv = ST.MatchState(mode="review", assist_ok=True, question=None, review={"state": "item", "options": task_opts()}, focus=HEARD,
                       list=None, stepping=False, card=None, projects=projects)
    for w in ("note: x", "note x", "note: call the venue", "note that: the room moved"):
        assert mi(w, rv) is None, w


def _with_colons(words: str) -> list[str]:
    ws = words.split(" ")
    out = [" ".join([ws[0] + ":"] + ws[1:]), " ".join(ws[:-1] + [ws[-1] + ":"])]
    return list(dict.fromkeys(out))


def test_a_colon_on_any_table_word_takes_nothing_new(projects):
    """Every key of every stage-2 table and of Review's tables, with a colon on its first word and on its last: in Review
    mode with assist_ok the answer is Review's own (`match`) or None, never a stage-2 Ask; in Assist mode None, unless the
    text is a note (a note row, or a note with a colon after its lead). One exception, as at 72663da: a day or a window
    slot ending in a colon ("what's due next week:", "later friday:") is read by the date readers, which take a trailing
    colon off themselves (`dates.resolve_spoken`); `test_the_colon_answers_are_those_of_72663da` pins those."""
    keys = []
    for table in (M.SESSION_ASKS, M.MODE_ASKS):
        for ws in table.values():
            keys += sorted(ws)
    keys += [_fill(p) for p in list(M.REFERENCES) + list(M.CHANGES) + list(M.VIEW_ASKS)] + list(M.CHOICE_ANSWERS)
    keys += _todays_words()
    rv = review(task_opts(), assist_ok=True, projects=projects)
    states = [assist(projects, lst=dict(LIST3, view="due", takes_window=True))] + [assist(projects, question=q) for q in ("choice", "day", "decide")]
    for k in keys:
        for w in _with_colons(M.normalise(k) or k):
            got = mi(w, rv)
            if not (isinstance(got, M.Ask) and w.endswith(":") and got.window):
                assert got == m(w, task_opts()) and not isinstance(got, M.Ask), w
            for st in states:
                got = mi(w, st)
                if got is not None and w.endswith(":") and (got.day or got.window):
                    continue                              # the date readers take "friday:" themselves, as at 72663da (below)
                assert got is None or (got.kind == "change" and got.what == "note"), (w, got)


def test_the_colon_answers_are_those_of_72663da(projects):
    """What 72663da answered for a date slot ending in a colon (checked in a `git archive 72663da` copy): the date readers
    take the colon off, so these were and are taken."""
    st = assist(projects, lst=dict(LIST3, view="due", takes_window=True))
    assert mi("what about next week:", st).window == "next week:"
    assert mi("whats due next week:", st).window == "next week:"
    assert mi("later friday:", st).day == "friday:"
    assert mi("whats due next week:", review(task_opts(), assist_ok=True, projects=projects)).window == "next week:"


def test_the_said_guards():
    """Two guards no real text reaches: a lead of no word, and a lead that would end inside a raw token."""
    assert M._said_after("note x", "x", "x") is None
    assert M._said_after("21st x", "twenty first x", "first x") is None


def test_a_long_note_is_kept_whole(projects):
    body = ("The quarterly report needs the new figures. " * 8)[:300]
    r = mi("note that " + body, assist(projects))
    assert r.said == body.strip() and len(r.said) == 300 and len(r.rest) <= 300
    for st in (assist(projects), review(task_opts(), assist_ok=True, projects=projects)):
        for w in ("done", "what's overdue", "where were we", "pin that", "the second one", "later friday"):
            got = mi(w, st)
            assert not isinstance(got, M.Ask) or got.said is None, w


def test_for_a_project_is_a_pick_in_assist_mode_and_left_to_the_item_in_review():
    """Design §5.8: "for <project>" is a pick of the project view (the short form of ask 3, "for the DiCE Lab"), with or
    without a working list, in Assist mode. In Review mode (Ruling 15) a bare "for <project>" or "for <alias>" is NOT taken:
    at a Review item it most plausibly says where the item goes, so it goes on as today; "<project> tasks" and "go through
    the <project> ones" are still taken there. A Review-only session takes nothing new."""
    cfg = C.load(Path(__file__).parent / "fixtures" / "factotum.fixture.yaml")
    for p in cfg["taxonomy"]["projects"]:
        if p["name"] == "DiCE Lab":
            p["heard_as"] = ["dice"]
    pj = ST.projects_of(cfg)
    want = M.Ask("view", "view", view="project", shape="pick", project="DiCE Lab", words="for the dice lab")
    for st in (assist(pj), assist(pj, lst=None), assist(pj, focus=None, lst=None)):
        assert mi("for the DiCE Lab", st) == want
        assert mi("for dice", st) == M.Ask("view", "view", view="project", shape="pick", project="DiCE Lab", words="for dice")
    for opts, state in ((task_opts(), "item"), (OPTION_SETS["card"], "item"), (None, "none"), (None, "checkpoint")):
        rv = review(opts, state, assist_ok=True, projects=pj)
        for w in ("for the DiCE Lab", "for DiCE Lab", "for dice", "and for dice", "actually for dice"):
            assert mi(w, rv) is None, (state, w)
        assert mi("DiCE Lab tasks", rv) == M.Ask("view", "view", view="project", shape="list", project="DiCE Lab", words="dice lab tasks")
        assert mi("dice tasks", rv).project == "DiCE Lab"
        assert mi("go through the dice ones", rv).shape == "list"
        assert mi("what's overdue", rv).view == "overdue" and mi("what's due this week", rv).window == "this week"
        assert mi("where were we", rv).kind == "session" and mi("back to review", rv).kind == "mode"
        ro = review(opts, state, assist_ok=False, projects=pj)
        for w in ("for the DiCE Lab", "for dice", "DiCE Lab tasks"):
            assert mi(w, ro) is None, w


def test_small_edges(projects):
    st = assist(projects)
    assert mi("no", assist(projects, question="choice")) == M.Ask("answer", "no", words="no")
    assert mi("leave it", assist(projects, question="day")) == M.Ask("answer", "no", words="leave it")
    assert mi("number 0", st) is None and mi("the zeroth one", st) is None and mi("number zero", st) is None
    # a mode ask is a whole command, so the courtesy rule takes a courtesy word off it, as it does for today's commands
    assert mi("ok back to review", st) == M.Ask("mode", "review", words="ok back to review")
    assert mi("thanks, back to review", st).kind == "mode"
    at_now = datetime(2026, 11, 18, 10, 0)
    assert M.match_in("remind me today at 10 am", st, today=TODAY, now=at_now) is None          # exactly now: not ahead
    assert M.match_in("remind me today at 10:01 am", st, today=TODAY, now=at_now).at == "2026-11-18T10:01"
    assert mi("I've got 010 minutes", st) is None and mi("I've got 10 minutes", st).minutes == 10


def test_actually_is_taken_off_for_the_assistant_only(projects):
    assert M.LEAD == ("okay so", "ok so", "can you", "could you", "would you", "um", "uh", "er", "erm", "hmm", "oh", "so", "hey",
                      "please", "just")
    assert M.normalise("Actually, keep it.") == "actually keep it"
    assert m("Actually, keep it.", task_opts()) is None
    assert mi("Actually, keep it.", review(task_opts())) is None                               # a Review-only session: today's
    assert mi("Actually, keep it.", review(task_opts(), assist_ok=True)) == m("keep it", task_opts())
    assert mi("actually\tkeep it", review(task_opts(), assist_ok=True)) == m("keep it", task_opts())
    assert mi("actually\tkeep it", review(task_opts())) is None and m("actually\tkeep it", task_opts()) is None   # Review-only: as today
    assert mi("Actually, keep it.", assist(projects)) == M.Ask("change", "keep", words="keep it")
    assert mi("actually um what's pinned", assist(projects)).view == "top"
    assert mi("actually", assist(projects)) is None


def test_rows_of_later_stages_are_not_understood(projects):
    st = assist(projects)
    # "step through them", "go through them", "skip", "keep", "next", "back" and "keep going" are stage 3's Walk and
    # Reference rows since Task 3 (tests/test_assist_step.py); "add a task …", "new task …", "remind me to …" and "what's
    # waiting" its Capture and Session rows since Task 4 (tests/test_assist_add.py), and "accept" / "discard" its Card rows
    # (no row here: no card was just said); the other forms of Review's words stay Review's own
    for w in ("send it", "accept", "discard",
              "skip it", "next one", "go back", "one by one", "how many left", "continue"):
        assert mi(w, st) is None, w


def test_a_reference_needs_the_state_it_refers_to(projects):
    nolist, nofocus, bare = assist(projects, lst=None), assist(projects, focus=None), assist(projects, focus=None, lst=None)
    for w in ("the second one", "what's next", "and after that", "the one before", "read them again", "number two"):
        assert mi(w, assist(projects)).kind == "ref" and mi(w, nolist) is None, w
    for w in ("that one", "which one was that", "what's its number"):
        assert mi(w, assist(projects)).kind == "ref" and mi(w, nofocus) is None, w
    assert mi("more", nolist).what == "more" and mi("more", nofocus).what == "more" and mi("more", bare) is None
    win = dict(LIST3, view="due", takes_window=True)
    assert mi("what about next week", assist(projects, lst=win)) == M.Ask("ref", "what_about", window="next week",
                                                                          words="what about next week")
    assert mi("what about next week", assist(projects)) is None and mi("what about next week", nolist) is None


def test_a_change_needs_the_focus(projects):
    nofocus = assist(projects, focus=None)
    for w in ("done", "mark it done", "drop it", "keep it", "later friday", "move it to friday", "make it firm", "not firm",
              "pin it", "pin that", "pin that to the top", "unpin it", "remind me tomorrow at 9", "put that under DiCE Lab",
              "note the venue changed", "I meant friday"):
        assert mi(w, assist(projects)).kind == "change" and mi(w, nofocus) is None, w
    assert mi("drop the second one", nofocus) == M.Ask("change", "drop", nth=2, words="drop the second one")
    assert mi("drop the second one", assist(projects, lst=None)) is None
    assert mi("note that the venue changed", assist(projects)).rest == "the venue changed"
    assert mi("note the venue changed", assist(projects)).rest == "the venue changed"


def test_the_order_first_that_takes_the_whole_utterance_wins(projects):
    choice = assist(projects, question="choice")
    assert mi("the second", choice) == M.Ask("answer", "choice", nth=2, words="the second")
    assert mi("the second one", choice).kind == "answer"
    assert mi("the second", assist(projects)) == M.Ask("ref", "nth", nth=2, words="the second")
    assert mi("no, the other one", choice) == M.Ask("answer", "other", words="no the other one")
    assert mi("no, the other one", assist(projects)) is None
    assert mi("the third", choice) == M.Ask("ref", "nth", nth=3, words="the third")      # not a choice's answer: the list's
    for q in ("decide", "apply", "heard"):
        assert mi("yes", assist(projects, question=q)).what == "yes" and mi("okay", assist(projects, question=q)).what == "yes"
        assert mi("leave it", assist(projects, question=q)).what == "no"
    assert mi("yes", assist(projects)) is None and mi("okay", assist(projects)) is None
    day = assist(projects, question="day")
    assert mi("friday", day) == M.Ask("answer", "day", day="friday", words="friday")
    assert mi("friday", assist(projects)) is None and mi("no", day).what == "no"
    assert mi("undo", choice).kind == "session"           # the question takes only its answers; the rest go on in order
    assert mi("that's all", assist(projects)).what == "stop" and mi("thanks, that's all", assist(projects)).what == "stop"


def test_a_loose_match(projects):
    """One EAR_LEAD word off the front: a close so heard is reported loose (so needs_ask asks it); a view, a reference, a
    session or mode ask is taken (each only reads or moves the focus, design §6.3); an answer, or a change with a slot,
    never."""
    st = assist(projects)
    r = mi("and done", st)
    assert (r.kind, r.what, r.loose) == ("change", "done", True)
    assert CF.needs_ask(r.what, "view", True, r.loose) == "close"
    assert CF.needs_ask("done", "view", True, False) is None
    for w, kind in (("and what's overdue", "view"), ("is the second one", "ref"), ("the the second one", "ref"),
                    ("and undo", "session"), ("and back to review", "mode"), ("and pin it", "change")):
        got = mi(w, st)
        assert (got.kind, got.loose) == (kind, True), w
    assert mi("the second one", st).loose is False
    for w in ("and later friday", "and move it to friday", "and remind me tomorrow at 9", "and note the venue changed",
              "and put that under DiCE Lab", "and drop the second one", "and and done", "done and"):
        assert mi(w, st) is None, w
    for q in ("decide", "choice", "day"):
        for w in ("and yes", "and no", "and the second", "and the other one", "and friday", "is okay"):
            r = mi(w, assist(projects, question=q))
            assert r is None or r.kind != "answer", (q, w)


# --- the confirmation table -----------------------------------------------------------------------------------------

CLOSES_63 = ("done", "drop", "dismiss", "merge")                     # §6.3: "A close (done, drop, dismiss, merge)"
BY_NAME_MODEL_CHOICE = ("named", "model", "choice")                  # "always when the focus came by name, by the model or by a choice"
# the plan by voice, stage 3 (2026-11-28): two changes added on purpose; every other entry is as at 63, and the two asserts below still hold both ways
CHANGES_63 = CLOSES_63 + ("keep", "later", "move", "meant", "firm", "not_firm", "pin", "unpin", "remind", "project", "note",
                          "reopen", "longterm", "not_longterm", "undecide", "edit", "waiting_on", "plan", "clear_plan")


def _expected(change, how, heard, loose, compound):
    """Design §6.3, row by row, with §5.5's compound (the lead's ruling): "A compound ("drop the second one") moves the
    focus to the second, reads its line and asks the change", for every change (decision 6: "A compound "<change> the
    <nth> one" always asks"); "Any change on a focus not yet heard: not staged: the line is read and the change asked";
    "A close ... asked first when heard loosely or quietly, always when the focus came by name, by the model or by a
    choice"; "A staged change on a heard focus: at once"."""
    if compound:
        return "unheard"
    if not heard:
        return "unheard"
    if change in CLOSES_63 and (loose or how in BY_NAME_MODEL_CHOICE):
        return "close"
    return None


@pytest.mark.parametrize("change", CHANGES_63)
def test_needs_ask_is_the_table_of_6_3(change):
    for how, heard, loose, compound in itertools.product(F.HOWS + (None,), (True, False), (True, False), (True, False)):
        assert CF.needs_ask(change, how, heard, loose, compound=compound) == _expected(change, how, heard, loose, compound), \
            (change, how, heard, loose, compound)
    assert set(CF.CHANGES) == set(CHANGES_63)


@pytest.mark.parametrize("change", ["pin", "keep", "later", "note", "done", "drop"])
def test_a_compound_always_asks_whatever_the_change(change):
    """"pin the second one" on a heard focus that came by a view, said clearly: still the line read and the change asked."""
    assert CF.needs_ask(change, "view", True, False, compound=True) == "unheard"
    assert CF.needs_ask(change, None, True, False, compound=True) == "unheard"


def test_needs_ask_refuses_what_it_does_not_know():
    for bad in ("delete", "", None, 3, "Done", "send"):
        with pytest.raises(ValueError):
            CF.needs_ask(bad, "view", True, False)
    with pytest.raises(ValueError):
        CF.needs_ask("done", "guessed", True, False)
    for flags in ((1, False, False), (True, None, False), (True, False, "yes")):
        with pytest.raises(ValueError):
            CF.needs_ask("pin", "view", flags[0], flags[1], compound=flags[2])
    # every change the fast path reports is one the table knows
    assert set(M.CHANGES.values()) <= set(CF.CHANGES)


# --- the state, read from the session ------------------------------------------------------------------------------

def _ro(path) -> sqlite3.Connection:
    c = connect(path)
    c.execute("PRAGMA query_only = ON")
    return c


def _count(c, fn):
    seen = []
    c.set_trace_callback(seen.append)
    try:
        out = fn()
    finally:
        c.set_trace_callback(None)
    return out, [s for s in seen if not s.startswith(("PRAGMA", "BEGIN", "COMMIT", "ROLLBACK"))]


def _inw(c, fn, *a, **kw):
    begin_write(c)
    try:
        out = fn(c, *a, **kw)
    except BaseException:
        c.rollback()
        raise
    c.commit()
    return out


def _assist_session(path, cfg, n):
    c = connect(path)
    for i in range(1, n + 1):
        mk(c, i, name=f"Task number {i}")
    sid = S.start(c, "Desk", mode="assist")[0]["id"]
    c.commit()
    got = _inw(c, F.begin_list, cfg, D, sid, {"view": "due", "keys": [f"t:{i}" for i in range(1, n + 1)], "tray_rev": tray.rev(c)}, by="aloud")
    _inw(c, F.heard, sid, got["token"], keys=[f"t:{i}" for i in range(1, min(n, 3) + 1)])
    c.close()
    return sid


@pytest.mark.parametrize("n", [3, 30])
def test_state_of_reads_only(tmp_path, cfg, n):
    path = tmp_path / "s.db"
    init_db(connect(path))
    sid = _assist_session(path, cfg, n)
    c = _ro(path)
    st, stmts = _count(c, lambda: ST.state_of(c, cfg, D, sid))
    assert st.mode == "assist" and st.assist_ok and st.question is None and st.review is None
    assert st.focus == {"kind": "task", "open": True, "heard": True}             # the list's first page heard, its first line with it
    assert st.list == {"n": n, "read": 3, "page_left": n > 3, "view": "due", "takes_window": True}
    assert st.stepping is False and st.card is None and st.projects["dice lab"] == "DiCE Lab"
    assert not c.in_transaction
    assert len(stmts) <= 14, stmts                                               # a handful, whatever the list's length
    assert not [s for s in stmts if re.match(r"\s*(INSERT|UPDATE|DELETE|REPLACE|CREATE|DROP)", s, re.I)]


def test_state_of_statements_do_not_grow_with_the_list(tmp_path, cfg):
    counts = []
    for n in (3, 40):
        path = tmp_path / f"g{n}.db"
        init_db(connect(path))
        sid = _assist_session(path, cfg, n)
        c = _ro(path)
        _, stmts = _count(c, lambda: ST.state_of(c, cfg, D, sid))
        counts.append(len(stmts))
    assert counts[0] == counts[1], counts


def test_a_review_session_reads_no_walk_and_its_state_is_what_turns_hands_match(tmp_path, cfg, monkeypatch):
    from factotum import review_queue
    monkeypatch.setattr(review_queue, "today", lambda cfg: D)
    path = tmp_path / "r.db"
    c = connect(path)
    init_db(c)
    for i in range(1, 4):
        mk(c, i, name=f"Plain task {i}", created_at="2026-11-17T20:00:00+00:00", last_mention_at="2026-11-17")
    P.begin_or_resume(c, cfg, D, by="page")
    sid = S.start(c, "Desk")[0]["id"]
    c.commit()
    from factotum.aloud import turns as T
    front = T.front_seen(c, cfg, D)
    assert front.startswith("t:")
    ro = _ro(path)
    calls = []
    monkeypatch.setattr(F, "current", lambda *a, **k: calls.append("focus.current"))
    st, stmts = _count(ro, lambda: ST.state_of(ro, cfg, D, sid, front=front))
    assert calls == [] and st.mode == "review" and st.assist_ok is False and st.focus is None and st.list is None
    e = P.entry(ro, cfg, D, front)
    assert st.review == {"state": "item", "options": e["spoken"]["options"]}
    assert not [s for s in stmts if re.match(r"\s*(INSERT|UPDATE|DELETE|REPLACE)", s, re.I)]
    assert ST.state_of(ro, cfg, D, sid, front=f"checkpoint:{front}").review == {"state": "checkpoint", "options": None}
    assert ST.state_of(ro, cfg, D, sid, front="end").review == {"state": "end", "options": None}
    assert ST.state_of(ro, cfg, D, sid).review == {"state": "none", "options": None}
    for w in ("what's overdue", "the second one", "where were we"):
        assert mi(w, st) is None, w
    assert mi("keep", st) == m("keep", e["spoken"]["options"])


def test_the_list_is_the_working_one_never_a_pending_one(tmp_path, cfg):
    """W8: a new list is pending until its first page is heard; "the second one" still means the list he heard, so the
    state's list is the working list's, and with only a pending list there is none."""
    path = tmp_path / "w.db"
    init_db(connect(path))
    sid = _assist_session(path, cfg, 5)
    c = connect(path)
    for i in range(6, 9):
        mk(c, i, name=f"Task number {i}")
    _inw(c, F.begin_list, cfg, D, sid, {"view": "overdue", "keys": ["t:6", "t:7"], "tray_rev": tray.rev(c)}, by="aloud")
    st = ST.state_of(_ro(path), cfg, D, sid)
    assert st.list == {"n": 5, "read": 3, "page_left": True, "view": "due", "takes_window": True}
    sid2 = S.start(c, "Desk", mode="assist")[0]["id"]
    c.commit()
    _inw(c, F.begin_list, cfg, D, sid2, {"view": "due", "keys": ["t:1", "t:2"], "tray_rev": tray.rev(c)}, by="aloud")
    st = ST.state_of(_ro(path), cfg, D, sid2)
    assert st.list is None and mi("the second one", st) is None


def test_state_of_reports_whether_the_focus_was_heard(tmp_path, cfg):
    """Through the real focus: a task focused by name is not heard until its line is; a new list pending is the focus
    (its first item, not heard) while the list is still the working one; once its first page is heard it is the list."""
    path = tmp_path / "h.db"
    init_db(connect(path))
    sid = _assist_session(path, cfg, 5)
    c = connect(path)
    ro = _ro(path)
    got = _inw(c, F.open_one, cfg, D, sid, 4, how="named", by="aloud")
    st = ST.state_of(ro, cfg, D, sid)
    assert st.focus == {"kind": "task", "open": True, "heard": False} and st.list["n"] == 5
    assert CF.needs_ask("pin", F.current(ro, cfg, D, sid)["how"], st.focus["heard"], False) == "unheard"
    assert _inw(c, F.heard, sid, got["token"]) is True
    assert ST.state_of(ro, cfg, D, sid).focus == {"kind": "task", "open": True, "heard": True}
    for i in range(6, 9):
        mk(c, i, name=f"Task number {i}")
    new = _inw(c, F.begin_list, cfg, D, sid, {"view": "overdue", "keys": ["t:6", "t:7", "t:8"], "tray_rev": tray.rev(c)}, by="aloud")
    st = ST.state_of(ro, cfg, D, sid)
    assert F.current(ro, cfg, D, sid)["key"] == "t:6"
    assert st.focus == {"kind": "task", "open": True, "heard": False}
    assert st.list == {"n": 5, "read": 3, "page_left": True, "view": "due", "takes_window": True}      # still the working one
    assert _inw(c, F.heard, sid, new["token"], keys=["t:6", "t:7", "t:8"]) is True
    st = ST.state_of(ro, cfg, D, sid)
    assert st.focus["heard"] is True
    assert st.list == {"n": 3, "read": 3, "page_left": False, "view": "overdue", "takes_window": False}
    _inw(c, S._end, sid, "stopped")
    st = ST.state_of(ro, cfg, D, sid)
    assert (st.mode, st.assist_ok, st.focus, st.list) == ("review", False, None, None)
    for w in ("done", "the second one", "what's overdue", "where were we", "for the DiCE Lab"):
        assert not isinstance(mi(w, st), M.Ask), w


def test_state_of_never_raises(tmp_path, cfg):
    path = tmp_path / "e.db"
    init_db(connect(path))
    sid = _assist_session(path, cfg, 3)
    c = connect(path)
    ro = _ro(path)
    assert ST.state_of(ro, cfg, D, 999).assist_ok is False                       # no such row
    assert ST.state_of(ro, cfg, D, sid).focus is not None
    _inw(c, F.end_walks, sid)                                                    # the walks end; the session lives on
    st = ST.state_of(ro, cfg, D, sid)
    assert st.mode == "assist" and st.focus is None and mi("done", st) is None
    _inw(c, S._end, sid, "stopped")                                              # the session ends
    st = ST.state_of(ro, cfg, D, sid)
    assert st.assist_ok is False and st.focus is None and st.list is None
    for w in ("what's overdue", "done", "the second one", "where were we"):
        assert not isinstance(mi(w, st), M.Ask), w


def test_state_of_reads_the_stored_question(tmp_path, cfg):
    import json
    path = tmp_path / "q.db"
    init_db(connect(path))
    sid = _assist_session(path, cfg, 3)
    c = connect(path)
    ro = _ro(path)
    at = datetime.now().astimezone().isoformat(timespec="seconds")
    for q, want in (({"kind": "choice", "seq": 4, "at": at}, "choice"), ({"kind": "day", "seq": 4, "ask": "Which day?", "front": "t:1", "at": at}, "day"),
                    ({"kind": "decide", "seq": 4, "at": at}, None), ({"kind": "lookup", "seq": 4, "at": at}, None),
                    ({"kind": "choice", "seq": "4", "at": at}, None), ({"kind": "choice", "seq": 4, "at": "2020-01-01T00:00:00+00:00"}, None)):
        c.execute("UPDATE aloud_sessions SET question_json = ? WHERE id = ?", (json.dumps(q), sid))
        c.commit()
        assert ST.state_of(ro, cfg, D, sid).question == want, q


# --- the words ---------------------------------------------------------------------------------------------------------

_SAMPLE = {"<nth>": "second", "<num>": "two", "<day>": "friday", "<window>": "next week", "<minutes>": "ten minutes",
           "<remind>": "tomorrow at 9", "<project>": "dice lab", "<rest>": "the venue changed"}


def _fill(p: str) -> str:
    for k, v in _SAMPLE.items():
        p = p.replace(k, v)
    return p


def test_every_row_is_normalised_and_matches_itself(projects):
    """Each fixed word is written as `normalise` leaves it, and each row, its slot filled, matches itself in a state that
    holds what it needs, as the row's own kind and what."""
    lst = dict(LIST3, view="due", takes_window=True)
    for what, ws in M.SESSION_ASKS.items():
        for w in ws:
            assert M.normalise(w) == w and mi(w, assist(projects)) == M.Ask("session", what, words=w), w
    for what, ws in M.MODE_ASKS.items():
        for w in ws:
            assert M.normalise(w) == w and mi(w, assist(projects)) == M.Ask("mode", what, words=w), w
    for table, kind in ((M.REFERENCES, "ref"), (M.CHANGES, "change")):
        for p, what in table.items():
            t = _fill(p)
            assert M.normalise(t) == t, p
            got = mi(t, assist(projects, lst=lst))
            assert got is not None and (got.kind, got.what) == (kind, what), (p, got)
            assert (got.said is not None) == (what == "note"), (p, got)
    for p, (view, shape) in M.VIEW_ASKS.items():
        t = _fill(p)
        assert M.normalise(t) == t, p
        got = mi(t, assist(projects))
        assert got is not None and (got.kind, got.view, got.shape) == ("view", view, shape), (p, got)
        assert got.said is None, p
    for w, c in M.CHOICE_ANSWERS.items():
        assert M.normalise(w) == w and mi(w, assist(projects, question="choice")).kind == "answer", w


def test_the_views_are_the_views_and_their_shapes():
    """Each view a row names is a view of `views.NAMES`; its shape is the view's own unless design §5.8 makes it a list."""
    lists = {"anything overdue", "whats overdue", "<project> tasks", "go through the <project> ones"}
    for p, (view, shape) in M.VIEW_ASKS.items():
        assert view in views.NAMES, p
        assert shape == ("list" if p in lists else views.VIEWS[view]["shape"]), p


def test_the_words_pass_the_forbidden_words_check():
    words = list(M.ASSIST_LEAD) + list(M.CHOICE_ANSWERS) + list(M.REFERENCES) + list(M.CHANGES) + list(M.VIEW_ASKS)
    for table in (M.SESSION_ASKS, M.MODE_ASKS):
        for k, ws in table.items():
            words += [k] + list(ws)
    words += list(M.REFERENCES.values()) + list(M.CHANGES.values()) + [v for v, _ in M.VIEW_ASKS.values()]
    words += list(CF.CHANGES) + list(CF.ASKS) + [M.__doc__ or "", ST.__doc__ or "", CF.__doc__ or "", M.match_in.__doc__ or ""]
    for w in words:
        assert not spoken.FORBIDDEN.search(w), w


def test_long_input_is_cut_and_fast(projects):
    import time
    st = assist(projects)
    t = time.monotonic()                                   # never the wall clock: this machine's steps 12.8 s forward every 5 s
    assert mi("a " * 2500, st) is None
    assert mi("note " + "x " * 2500, st).rest is not None and len(mi("note " + "x " * 2500, st).rest) <= 300
    assert mi("later " + "y " * 2500, st) is None
    assert mi("for " + "z " * 2500, st) is None
    assert time.monotonic() - t < 2.0                      # a bound a loaded parallel run keeps; a backtracking pattern takes far longer
