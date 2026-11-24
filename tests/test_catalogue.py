"""The assistant, stage 2A, Task 6: the 62 catalogued utterances of the research
(docs/superpowers/research/2026-11-22-assistant/01-asks-and-conversation.md, appendix A, copied here as data with their
numbers and wording), each pinned to the path of the stage that carries it (design §5.5; N2 §2.5's last paragraph): the fast
path in stage 2 (FAST), the fast path only in a named state (IN_STATE), a row of a later stage (LATER_STAGE), and every
other number not understood by the fast path (the model path when it qualifies as a sentence, else the ladder)."""
import re
from datetime import date, datetime
from pathlib import Path

import pytest

from factotum import config as C
from factotum.aloud import match as M, state as ST, turns as T

TODAY = date(2026, 11, 23)                 # a Monday
NOW = datetime(2026, 11, 23, 8, 0)

# Appendix A, as written: (number, utterance, set, kind).
CATALOGUE = [
    (1, "What's the most important thing I could be working on right now?", "G C D", "A"),
    (2, "Read me the top overdue item.", "G C", "A/D"),
    (3, "What should I be working on for the DiCE Lab?", "G D", "A/C"),
    (4, "I've got ten minutes, find me the most important task I could finish now.", "G C", "A"),
    (5, "What do I need to have done in the next week?", "G C D", "B"),
    (6, "What's due today?", "G C", "B"),
    (7, "Anything overdue?", "G", "B"),
    (8, "What's on for tomorrow?", "C", "B"),
    (9, "What about next week?", "G C", "B (follow-up)"),
    (10, "And after that?", "G C", "E"),
    (11, "What's next?", "G C", "A/E"),
    (12, "Read them again.", "G", "I"),
    (13, "Tell me the second one.", "G C", "E"),
    (14, "That one: what's it about?", "C", "D/E"),
    (15, "The recorder task, what's left on it?", "G", "C/D"),
    (16, "No, the other one.", "G C", "E (correction)"),
    (17, "Which one was that?", "G", "E"),
    (18, "What's its number?", "D", "D"),
    (19, "What am I waiting on from Sam?", "G D", "C"),
    (20, "Who's waiting on me?", "G", "C"),
    (21, "What did her mail say?", "G C", "D"),
    (22, "Is there anything from the meeting yesterday?", "G", "C"),
    (23, "What's pinned?", "C D", "C"),
    (24, "How many open tasks do I have?", "D", "C"),
    (25, "Which of these is quickest?", "C", "A"),
    (26, "Mark it done.", "G C D", "F"),
    (27, "Done.", "G C", "F"),
    (28, "Move it to Friday.", "G C", "F"),
    (29, "I meant Friday week.", "G", "F (correction)"),
    (30, "Make it firm.", "C", "F"),
    (31, "Push it to after the conference.", "G", "F (unclear day)"),
    (32, "Note that the venue changed.", "G C", "F"),
    (33, "Actually, keep it.", "G", "F (change of mind)"),
    (34, "Drop the second one.", "C", "E/F"),
    (35, "Pin that to the top.", "D", "F"),
    (36, "It's waiting on Sam now.", "G", "F"),
    (37, "Remind me tomorrow at nine.", "G C", "F"),
    (38, "Let's step through my tasks and clean them up.", "C D", "G"),
    (39, "Go through the DiCE Lab ones.", "D", "G"),
    (40, "Skip. / Keep. / Later Friday.", "C", "G"),
    (41, "Add a task to call the dentist by Thursday.", "G C", "H"),
    (42, "Remind me to take the bins out at seven.", "C", "H"),
    (43, "New task under the grant: draft the budget table.", "D", "H"),
    (44, "Put that under the DiCE Lab.", "G", "H/F"),
    (45, "What have I staged?", "G C", "I"),
    (46, "Undo that.", "G C", "I"),
    (47, "Apply.", "C D", "I"),
    (48, "Pause. / Hang on.", "C", "I"),
    (49, "That's all, thanks.", "G C D", "I"),
    (50, "What can I say?", "G", "I"),
    (51, "Look up when the conference registration closes.", "G D", "J"),
    (52, "What did I work out in Claude about the simulator last week?", "D", "J"),
    (53, "Find the paper I mentioned on Tuesday.", "D", "J"),
    (54, "Write a prompt for Claude Code to fix the export bug.", "D", "K"),
    (55, "Add that it should run the tests first.", "D", "K (revise)"),
    (56, "Send it to the desk machine. / Run it anywhere.", "D C", "K"),
    (57, "Just let me copy it.", "D", "K"),
    (58, "Reply to her and say yes.", "G", "L (mail drafting is later)"),
    (59, "What's the weather tomorrow?", "C", "L or J"),
    (60, "Uh huh. / Mm. / Thanks.", "C", "M"),
    (61, "(to someone in the room) Can you pass the salt?", "C", "M"),
    (62, "(TV in the background) \"…and now the news…\"", "C", "M"),
]

FAST = {2, 6, 7, 8, 10, 12, 13, 17, 18, 20, 23, 24, 26, 27, 28, 30, 32, 33, 34, 35, 37, 39, 44, 45, 46, 47, 48, 49, 50}
IN_STATE = {9: "a list whose view takes a window", 11: "a working list", 16: "a choice question", 29: "a focus and a Later"}
LATER_STAGE = {"40 skip": 3, "40 keep": 3, 41: 3, 42: 3, 56: 5}     # "40 later friday" is FAST; "60" is noise, never a sentence

# The lead's rulings on the two numbers where the catalogue's wording and the brief's sets disagreed (Task 6):
# 29 goes to the model path in stage 2; its row ("I meant <day>") still takes a day the reader reads, in IN_STATE[29]'s state.
MODEL_IN_STAGE_2 = {29: "resolve_spoken does not read '<weekday> week'; teaching it changes Review mode's spoken Later, a deliberate later change"}
# 60: "uh huh" and "thanks" are noise; "mm" is answered as not understood today (it is in no existing table); a deliberate later change.

# The path each fast utterance takes: (kind, what) of its Ask.
EXPECT = {
    2: ("view", "view"), 6: ("view", "view"), 7: ("view", "view"), 8: ("view", "view"), 10: ("ref", "next"),
    12: ("ref", "again"), 13: ("ref", "nth"), 17: ("ref", "which"), 18: ("ref", "number"), 20: ("view", "view"),
    23: ("view", "view"), 24: ("view", "view"), 26: ("change", "done"), 27: ("change", "done"), 28: ("change", "move"),
    30: ("change", "firm"), 32: ("change", "note"), 33: ("change", "keep"), 34: ("change", "drop"), 35: ("change", "pin"),
    37: ("change", "remind"), 39: ("view", "view"), "40 later friday": ("change", "later"), 44: ("change", "project"),
    45: ("session", "staged"), 46: ("session", "undo"), 47: ("session", "apply"), "48 pause": ("session", "pause"),
    "48 hang on": ("session", "pause"), 49: ("session", "stop"), 50: ("session", "help"),
    9: ("ref", "what_about"), 11: ("ref", "next"), 16: ("answer", "other"),
}


def spoken_forms(n: int, text: str) -> dict:
    """{case id: what is said} for one row: a stage direction in brackets and the quote marks around words heard from a
    television are not said; " / " separates the forms of one row."""
    text = re.sub(r"^\([^)]*\)\s*", "", text).strip().strip('"')
    forms = [f.strip() for f in text.split(" / ")]
    if len(forms) == 1:
        return {n: forms[0]}
    return {f"{n} {re.sub(r'[^a-z ]', '', f.lower()).strip()}": f for f in forms}


CASES = {cid: said for n, text, _, _ in CATALOGUE for cid, said in spoken_forms(n, text).items()}


def _num(cid) -> int:
    return cid if isinstance(cid, int) else int(str(cid).split()[0])


@pytest.fixture(scope="module")
def projects():
    return ST.projects_of(C.load(Path(__file__).parent / "fixtures" / "factotum.fixture.yaml"))


def base(projects, **kw):
    """An Assist state with a working list of three (read, its view taking no window), a heard open focus."""
    st = dict(mode="assist", assist_ok=True, question=None, review=None, focus={"kind": "task", "open": True, "heard": True},
              list={"n": 3, "read": 3, "page_left": False, "view": "most_important", "takes_window": False}, stepping=False,
              card=None, projects=projects)
    st.update(kw)
    return ST.MatchState(**st)


def named_state(n, projects):
    """The state IN_STATE names for `n`, and one without it."""
    lst = {"n": 3, "read": 3, "page_left": False, "view": "due", "takes_window": True}
    return {9: (base(projects, list=lst), base(projects)),
            11: (base(projects), base(projects, list=None)),
            16: (base(projects, question="choice"), base(projects)),
            29: (base(projects), base(projects, focus=None))}[n]


def mi(text, st):
    return M.match_in(text, st, today=TODAY, now=NOW)


def test_the_catalogue_is_the_62():
    assert [n for n, *_ in CATALOGUE] == list(range(1, 63))
    assert set(FAST) | set(IN_STATE) <= set(range(1, 63)) and not set(FAST) & set(IN_STATE)
    assert {_num(k) for k in LATER_STAGE} & (set(FAST) | set(IN_STATE)) == set()
    assert set(CASES) >= {"40 skip", "40 keep", "40 later friday", "48 pause", "48 hang on", "60 uh huh", "60 mm", "60 thanks"}


@pytest.mark.parametrize("cid", list(CASES), ids=[str(c) for c in CASES])
def test_the_62_utterances_take_the_path_of_their_stage(cid, projects):
    said, n = CASES[cid], _num(cid)
    if n in MODEL_IN_STAGE_2:
        on, off = named_state(n, projects)
        assert mi(said, on) is None and mi(said, base(projects)) is None, MODEL_IN_STAGE_2[n]
        assert mi("I meant friday", on) == M.Ask("change", "meant", day="friday", words="i meant friday")
        assert mi("I meant friday", off) is None
        return
    if n in IN_STATE:
        on, off = named_state(n, projects)
        got = mi(said, on)
        assert got is not None and (got.kind, got.what) == EXPECT[n], (cid, got)
        assert mi(said, off) is None, cid
        return
    got = mi(said, base(projects))
    if n in FAST or cid == "40 later friday":
        assert got is not None and isinstance(got, M.Ask), (cid, said)
        assert (got.kind, got.what) == EXPECT[cid if cid in EXPECT else n], (cid, got)
        return
    assert got is None, (cid, said, got)                     # LATER_STAGE and every other number: not the fast path
    if n == 60:                                              # never a sentence for the model ("mm": not understood today)
        t = M.normalise(said)
        assert t == "" or M.backchannel(said) or t in M.SOFT or len(t.split()) < T.MIN_WORDS, said


def test_the_later_stages_are_the_rows_the_design_marks_later(projects):
    st = base(projects)
    for cid, stage in LATER_STAGE.items():
        forms = [s for c, s in CASES.items() if str(c) == str(cid) or (isinstance(cid, int) and _num(c) == cid)]
        assert forms and stage in (3, 5), cid
        for s in forms:
            assert mi(s, st) is None, (cid, s)


def test_the_fast_ones_in_their_parts_do_not_take_the_long_asks(projects):
    """The model-path asks whose short form is fast (1, 3, 4, 5) are not taken as said; their short forms are."""
    st = base(projects)
    for n in (1, 3, 4, 5):
        assert mi(CASES[n], st) is None, n
    assert mi("what's most important", st).view == "most_important"
    assert mi("for the DiCE Lab", st).project == "DiCE Lab"
    assert mi("I've got ten minutes", st).minutes == 10
    assert mi("due in the next week", st).view == "due"
