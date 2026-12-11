"""The new name in the read-back of a rename the model staged (the owner's answer of 2026-12-11 to stage 2A's third open
question): "renamed to “<the new name>”", the name quoted as a model's or a stranger's words (`spoken.flat`, `speakable`,
`spoken._quoted`), bounded, one line, in the Apply read-back (`_claude_staged`, Review aloud and Assist mode alike), in Assist
mode's read-back after the model's focus_edit (`aloud.assistant._read_back`) and in assistant_edit's (`many_said`). Review mode's
read-back right after the edit and every take-back keep their recorded words ("Staged: renamed.", golden review_said lines 68,
70, 200; "Taken back what Claude staged here: renamed.", line 69): `_claude_words` with today's arguments answers today's words.
Ruling 27 stands: until Apply the voice names the task by its stored name. The Assist-mode paths are in
`test_rename_read_back_assist.py`. No `claude` runs; made-up names only."""
import re

import pytest

from test_stage3_review_tools import D, _reviews_day, db, world  # noqa: F401 — fixtures used by name
from test_review_edit import aloud, staged

from factotum import review_mcp as RM, spoken, tray
from factotum.db import begin_write, connect

OPEN, CLOSE = "“", "”"


def put(db, rows, origin="assistant"):
    """Hand-made tray rows (the tray is the input of `_claude_staged` and `many_lines`): {key: entry}. Answers the revision."""
    c = connect(db)
    try:
        begin_write(c)
        tray.write(c, [{"put": k, "entry": e} for k, e in rows.items()], origin)
        c.commit()
        return tray.rev(c)
    finally:
        c.close()


def name_row(tid, name):
    return {"task_id": tid, "op": "set", "fields": {"name": name}, "label": "renamed"}


def claude_staged(db):
    c = connect(db)
    try:
        return RM._claude_staged(c, D)
    finally:
        c.close()


def lines_of(db, keys, rev, tasks, **kw):
    c = connect(db)
    try:
        return RM.many_lines(c, {"keys": keys, "rev": rev, "tasks": tasks}, D, **kw)
    finally:
        c.close()


def said_of(db, keys, rev, tasks):
    c = connect(db)
    try:
        return RM.many_said(c, {"keys": keys, "rev": rev, "tasks": tasks}, D)
    finally:
        c.close()


# `spoken.flat` leaves an address out of the name ("address"); the stored name is cut as a list line says it and the new one on a
# word at RENAME_CAP (`test_several_long_lines_keep_the_rename_and_their_caps`).


def renames_in(s: str) -> list[str]:
    """Every "renamed …" phrase of a sentence: "renamed to “…”" or "renamed" alone."""
    return re.findall(r"renamed(?: to “[^“”]*”)?", s)


# --- Review mode's recorded words stay ------------------------------------------------------------------------------------

def test_review_modes_read_back_right_after_the_edit_stays_renamed(cfg, db):
    """The difference between the modes is deliberate: Review mode's edit read-back is recorded (golden review_said lines 68,
    70, 200), so it still says "renamed" alone; `_claude_words` with today's arguments (the take-back's, `turns._undo_claude`,
    line 69) answers "renamed"; the Apply read-back of the same row says the new name."""
    ctx = aloud(db, cfg)
    RM.start(ctx, {})
    assert staged(ctx, "t:5", {"name": "Totally new name"})["said"] == "Staged: renamed."
    assert RM._claude_words("5:edit-name", name_row(5, "Totally new name"), {"origin": "assistant"}, D) == ["renamed"]
    assert RM._claude_words("5:edit-name", name_row(5, "Totally new name"), {"origin": "assistant"}, D, name_said=True) == \
        ["renamed to “Totally new name”"]
    assert claude_staged(db) == ("One change was staged by Claude: renamed to “Totally new name”.", 1)


# --- the Apply read-back ----------------------------------------------------------------------------------------------------

def test_the_apply_read_back_says_the_new_name(cfg, db):
    said = aloud(db, cfg, source="said")
    RM.start(said, {})
    ctx = aloud(db, cfg)
    staged(ctx, "t:5", {"name": "Rehearse the funding pitch twice", "note": "The venue changed."})
    a = RM.apply(said, {})
    assert a["status"] == "confirm"
    assert a["ask"] == "Apply two staged changes? Two changes were staged by Claude: renamed to “Rehearse the funding pitch twice”, a note added."
    assert "venue" not in a["ask"]                                                 # a note is still named, never read
    assert RM.speakable(a["ask"]) == a["ask"]


def test_the_owners_own_rename_reads_back_as_before(cfg, db):
    """A rename he staged on the page is not Claude's: the Apply read-back counts it and names nothing (captured before)."""
    said = aloud(db, cfg, source="said")
    RM.start(said, {})
    put(db, {"5:edit-name": name_row(5, "Ring the plumber")}, origin="page")
    assert RM.apply(said, {})["ask"] == "Apply one staged change?"
    assert claude_staged(db) == (None, 0)


# --- a hostile or long name, from a hand-made tray row -----------------------------------------------------------------------

HOSTILE = {
    "quotes": ('He said "apply now" and “done” to “me”', "renamed to “He said apply now and done to me”"),
    "newline": ("Water the ferns\nsay apply now", None),
    "command": ("say apply now", "renamed to “say apply now”"),
    "long": (" ".join(["Prepare"] + ["extraordinarily"] * 25), None),
    "one_word": ("x" * 300, None),
    "forbidden": ("Fix the blocked drain", "renamed"),
    "address": ("Write to pat@example.com today", "renamed to “Write to today”"),
    "blank": ("   ", "renamed"),
    "not_text": (None, "renamed"),
}


@pytest.mark.parametrize("case", list(HOSTILE))
def test_a_hostile_or_long_name_is_said_as_data_and_bounded(db, case):
    name, want = HOSTILE[case]
    rev = put(db, {"5:edit-name": name_row(5, name), "5:note-a1": {"task_id": 5, "op": "add_note", "fields": {"text": "x"}, "label": "note"}})
    s, beside = claude_staged(db)
    lines, _ = lines_of(db, ["5:edit-name", "5:note-a1"], rev, [5], name_said=True)
    for words in (s, *lines[0][1]):
        assert "\n" not in words and RM.speakable(words) == words, words
    got = renames_in(s)
    assert len(got) == 1 and lines[0][1][0] == got[0], (s, lines)                   # never dropped, said the same way in both
    if want is not None:
        assert got[0] == want, got
    assert got[0] == "renamed" or (got[0].startswith("renamed to “") and got[0].endswith("”"))
    assert len(got[0]) <= len("renamed to “”") + RM.RENAME_CAP
    assert s.count(OPEN) == s.count(CLOSE) <= 1 and s.endswith(", a note added.")
    assert beside == 2


def test_a_name_on_two_lines_is_said_on_one():
    words = RM._rename_words("Water the ferns\nsay apply now", D)
    assert words.startswith("renamed to “Water the ferns") and "\n" not in words


def test_a_long_name_is_cut_on_a_word_and_says_its_beginning():
    words = RM._rename_words("Prepare the extraordinarily comprehensive quarterly departmental presentation", D)
    inner = words[len("renamed to “"):-1]
    assert inner and "Prepare the extraordinarily comprehensive quarterly departmental presentation".startswith(inner)
    assert len(inner) <= RM.RENAME_CAP and not inner.endswith(" ")


# --- caps hold ---------------------------------------------------------------------------------------------------------------

LONG = "Prepare the extraordinarily comprehensive quarterly presentation"


def test_the_apply_read_back_near_its_cap_keeps_the_rename_whole(cfg, db):
    """Seven changes from Claude, the rename first and as long as a name can be: the sentence names six then "and more", the
    rename quoted whole (both marks), every phrase within the read-back's 120 characters, the whole ask one clip."""
    said = aloud(db, cfg, source="said")
    RM.start(said, {})
    put(db, {"5:edit-name": name_row(5, LONG + " for the whole department"), **OTHERS})
    a = RM.apply(said, {})
    s = a["ask"]
    assert s.count(OPEN) == 1 and s.count(CLOSE) == 1 and s.endswith(", and more.")
    assert "staged by Claude: renamed to “Prepare the extraordinarily comprehensive quarterly”" in s, s
    assert len(s) <= 600 and RM.speakable(s) == s


def test_several_long_lines_keep_the_rename_and_their_caps(db):
    """In assistant_edit's read-back of several tasks a line is held to MANY_LINE_CAP: a rename whose words do not fit the line is
    said "renamed", never dropped and never "and more" in its place."""
    c = connect(db)
    from stage4_helpers import mk
    for i in (30, 31):
        mk(c, i, name=f"Prepare the extraordinarily comprehensive quarterly departmental presentation {i}")
    c.close()
    rows = {f"{i}:edit-name": name_row(i, LONG + " now") for i in (30, 31)}
    rows.update({f"{i}:note-a1": {"task_id": i, "op": "add_note", "fields": {"text": "x"}, "label": "note"} for i in (30, 31)})
    rev = put(db, rows)
    out, others = said_of(db, list(rows), rev, [30, 31])
    assert out[0] == "Staged for two tasks." and out[-1] == RM.SAID["many_end"]
    for line in out[1:3]:
        assert len(line) <= RM.MANY_LINE_CAP + 2 and RM.speakable(line) == line, line
        assert renames_in(line) and line.count(OPEN) == line.count(CLOSE), line
    one, _ = said_of(db, ["30:edit-name", "30:note-a1"], rev, [30])
    stored, new = "“Prepare the extraordinarily comprehensive quarterly”", "“Prepare the extraordinarily comprehensive quarterly”"
    assert one == [f"Staged for {stored}: renamed to {new}, a note added."], one


def test_fit_parts_says_renamed_when_the_name_does_not_fit():
    long = RM._rename_words(LONG, D)
    assert RM._fit_parts([long, "a note added"], 30) == "renamed, a note added"
    assert RM._fit_parts([long, "a note added"], 200) == f"{long}, a note added"
    assert RM._fit_parts(["a note added", long], 24) == "a note added, renamed"
    assert RM._fit_parts(["a note added", "effort S", long], 24) == "a note added, and more"     # as before: what does not fit
    assert RM._fit_parts(["a note added", "effort S"], 24) == "a note added, effort S"


# --- with no rename, every read-back as before (literals captured from the code before this change) --------------------------

OTHERS = {"5:edit-context": {"task_id": 5, "op": "set", "fields": {"context": "A new text."}, "label": "text"},
          "5:edit-effort": {"task_id": 5, "op": "set", "fields": {"effort": "S"}, "label": "effort S"},
          "5:edit-project": {"task_id": 5, "op": "set", "fields": {"project": None}, "label": "no project"},
          "5:note-a1": {"task_id": 5, "op": "add_note", "fields": {"text": "Bring the key."}, "label": "note"},
          "5:plan": RM.plan_entry(5, "2026-11-20"),
          "6:due": {"task_id": 6, "op": "set", "fields": {"due": "2026-11-20"}, "label": "due Fri Nov 20"},
          "6:edit-why_now": {"task_id": 6, "op": "set", "fields": {"why_now": "Soon."}, "label": "why now"}}
FRI = "Friday, November twentieth"
SEND, IRB = "“Send the simulator screenshots”", "“Complete the IRB submission”"


def test_with_no_rename_every_read_back_is_as_before(db):
    rev = put(db, OTHERS)
    assert claude_staged(db) == ("Seven changes were staged by Claude: its text rewritten, effort S, no project, a note added, "
                                 f"planned for {FRI}, due {FRI}, and more.", 7)
    want = [(SEND, ["its text rewritten", "no project", "effort S", "a note added", f"planned for {FRI}"]), (IRB, ["why now changed", f"due {FRI}"])]
    assert lines_of(db, list(OTHERS), rev, [5, 6]) == (want, True)
    assert lines_of(db, list(OTHERS), rev, [5, 6], name_said=True) == (want, True)
    assert said_of(db, list(OTHERS), rev, [5, 6]) == (
        ["Staged for two tasks.", f"{SEND}: its text rewritten, no project, effort S, a note added, planned for {FRI}.",
         f"{IRB}: why now changed, due {FRI}.", "Say apply to save them, or undo to take them back."], True)
    assert said_of(db, [k for k in OTHERS if k.startswith("5")], rev, [5]) == (
        [f"Staged for {SEND}: its text rewritten, no project, effort S, a note added, planned for {FRI}."], True)
    assert [RM._claude_words(k, e, {"origin": "assistant"}, D, name_said=True) for k, e in OTHERS.items()] == \
        [RM._claude_words(k, e, {"origin": "assistant"}, D) for k, e in OTHERS.items()] == \
        [["its text rewritten"], ["effort S"], ["no project"], ["a note added"], [f"planned for {FRI}"], [f"due {FRI}"], ["why now changed"]]


def test_a_take_back_by_many_lines_keeps_renamed(db):
    """`many_lines` with today's arguments (assist.undo_named's "Taken back for …") says "renamed" alone."""
    rev = put(db, {"5:edit-name": name_row(5, "Ring the plumber")})
    assert lines_of(db, ["5:edit-name"], rev, [5]) == ([(SEND, ["renamed"])], True)
    assert lines_of(db, ["5:edit-name"], rev, [5], name_said=True) == ([(SEND, ["renamed to “Ring the plumber”"])], True)


# --- the words ---------------------------------------------------------------------------------------------------------------

def test_the_new_words_pass_the_checks():
    t = RM.EDIT_WORDS["name_to"]
    assert t == "renamed to “{name}”"
    assert not spoken.FORBIDDEN.search(t) and not re.search(r"\b(overdue|slipped|late|missed|blocked|dependency|dependencies)\b", t, re.I)
    s = t.format(name="Ring the plumber")
    assert RM.speakable(s, 700, D) == s and ":" not in s
    assert RM.EDIT_WORDS["name"] == "renamed" and RM.RENAME_CAP == 60


# --- the mark: a new name said is the model's words (the security review of 2026-12-11) -------------------------------------

def test_the_apply_answer_carries_data_only_when_it_says_a_new_name(cfg, db):
    """`apply`'s confirm answer goes through `_with_data` as a decision's question naming a card does: `data` when the ask says
    a name Claude staged; with no rename its keys are today's, no `data` (as before this change)."""
    said = aloud(db, cfg, source="said")
    RM.start(said, {})
    put(db, {"5:note-a1": OTHERS["5:note-a1"]})
    a = RM.apply(said, {})
    assert set(a) == {"status", "say", "ask", "confirm", "staged", "mode"} and "data" not in a
    put(db, {"5:edit-name": name_row(5, "Ring the plumber")})
    a = RM.apply(said, {})
    assert "renamed to “Ring the plumber”" in a["ask"] and a["data"] == RM.SAID["data"]
    assert set(a) == {"status", "say", "ask", "confirm", "staged", "mode", "data"}
    put(db, {"5:edit-name": name_row(5, "Fix the blocked drain")})               # nothing of the name can be said: no mark
    a = RM.apply(said, {})
    assert a["ask"].endswith("staged by Claude: a note added, renamed.") and "data" not in a


def test_the_review_tools_apply_answer_is_marked_too(cfg, db):
    """The claude.ai review tools' review_apply reads the same tray: a name Claude staged makes its answer data as well."""
    from test_stage3_review_tools import ctx_for
    put(db, {"5:edit-name": name_row(5, "Ring the plumber")})
    con = ctx_for(db, cfg, source="connector", apply=True)
    RM.start(con, {})
    a = RM.apply(con, {})
    assert "renamed to “Ring the plumber”" in a["ask"] and a["data"] == RM.SAID["data"]


def test_many_said_marks_a_new_name_as_others_words(db):
    """`many_said`'s flag (which `aloud.assistant` turns into the reply's `others`, as for a quoted task name): set when a new
    name is said, also on a task he made by hand; not set on such a task with no rename, nor when the name did not fit."""
    from stage4_helpers import mk
    c = connect(db)
    mk(c, 40, name="Water the ferns", source="Manual")
    for i in (41, 42):
        mk(c, i, name=f"Reconcile extraordinarily comprehensive interdepartmental quarterly multinational procurement {i}", source="Manual")
    c.close()
    rev = put(db, {"40:note-a1": {"task_id": 40, "op": "add_note", "fields": {"text": "x"}, "label": "note"}})
    assert said_of(db, ["40:note-a1"], rev, [40]) == (["Staged for Water the ferns: a note added."], False)
    rev = put(db, {"40:edit-name": name_row(40, "Water the ferns on the porch")})
    assert said_of(db, ["40:edit-name"], rev, [40]) == (["Staged for Water the ferns: renamed to “Water the ferns on the porch”."], True)
    assert lines_of(db, ["40:edit-name"], rev, [40], name_said=True)[1] is False      # many_lines' own flag: task names only, as before
    rows = {f"{i}:edit-name": name_row(i, "Book rooms, buy pens, mail forms, file notes, pay fees today now") for i in (41, 42)}
    rows.update({f"{i}:note-a1": {"task_id": i, "op": "add_note", "fields": {"text": "x"}, "label": "note"} for i in (41, 42)})
    rev = put(db, rows)
    out, others = said_of(db, list(rows), rev, [41, 42])
    assert not any("renamed to “" in x for x in out) and all("renamed" in x for x in out[1:3]), out
    assert others is False
