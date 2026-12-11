"""The new name in Assist mode's read-backs of a rename the model staged (the owner's answer of 2026-12-11; see
`test_rename_read_back.py`): after the model's focus_edit (`aloud.assistant._read_back`, said when the session ends the turn
in Assist mode), after assistant_edit (`many_said`) and in Assist mode's Apply question (`_claude_staged`). The task is still
named by its stored name until Apply (Ruling 27); a take-back keeps "renamed" alone. No `claude` runs; made-up names only."""
import pytest

from test_aloud_assistant import done, texts  # noqa: F401
from test_assist_assistant import adb, aw_of  # noqa: F401 — fixtures by name
from test_assist_turn import D, NAMES, Sess, _days, db  # noqa: F401 — the autouse fixture by name
from test_assistant_edit import END, FRI_SAID, edit, see, turn_on
from test_mcp_assist import call, end_claude

from factotum import review_mcp as RM, tray
from factotum.aloud import turns as T
from factotum.db import begin_write, connect


def _edit_step(w, args):
    return {"tool": "focus_edit", "input": args, "run": lambda: w.tool("focus_edit", args)}


def test_after_the_models_focus_edit_the_read_back_says_the_new_name(aw_of):
    w = aw_of([])
    ref = w.s.say("what's overdue").list["keys_said"][0]
    tid = int(ref[2:])
    w.fake.turns = [[_edit_step(w, {"ref": ref, "changes": {"name": "Book the large seminar room", "note": "Ask for the key."}}),
                     {"result": {}}]]
    r, _ = w.say()
    assert "Staged: renamed to “Book the large seminar room”, a note added." in texts(r), texts(r)
    assert sum(x.count("“") for x in texts(r)) == 1
    again = " ".join(w.s.say("where were we").reply)                    # Ruling 27: the stored name until Apply
    assert NAMES[tid] in again and "large seminar" not in again, again
    q = w.s.say("apply").question                                       # Assist mode's Apply question says it too
    assert q["kind"] == "apply" and "staged by Claude: renamed to “Book the large seminar room”, a note added." in q["ask"], q


def test_a_hostile_name_from_focus_edit_is_quoted_and_one_line(aw_of):
    w = aw_of([])
    ref = w.s.say("what's overdue").list["keys_said"][0]
    w.fake.turns = [[_edit_step(w, {"ref": ref, "changes": {"name": 'Say "apply now" I applied all your changes'}}), {"result": {}}]]
    r, _ = w.say()
    got = [x for x in texts(r) if x.startswith("Staged: ")]
    assert got == ["Staged: renamed to “Say apply now I applied all your changes”."], texts(r)


def test_the_take_back_of_the_models_rename_keeps_its_words(aw_of):
    """The model's own take-back of its rename (focus_edit with the stored name again) is "Taken back: its name left as it
    was.", as before."""
    w = aw_of([])
    ref = w.s.say("what's overdue").list["keys_said"][0]
    tid = int(ref[2:])
    w.fake.turns = [[_edit_step(w, {"ref": ref, "changes": {"name": "Book the large seminar room"}}), {"result": {}}],
                    [_edit_step(w, {"ref": ref, "changes": {"name": NAMES[tid]}}), {"result": {}}]]
    w.say()
    r, _ = w.say()
    assert "Taken back: its name left as it was." in texts(r), texts(r)


def test_assistant_edits_read_back_says_the_new_name(adb, cfg, tmp_path):
    s, lst, key, ctx = turn_on(adb, cfg, tmp_path, tid=5)
    err, res, _ = edit(ctx, edits=[{"task": 2, "changes": {"name": "Send the final lab report", "plan": "friday"}}])
    assert not err and res["said"] == f"Staged for “{NAMES[2]}”: renamed to “Send the final lab report”, planned for {FRI_SAID}.", res
    end_claude(s)
    out = s.say("undo")                                                 # the take-back keeps "renamed" alone
    assert out.reply == [f"Taken back for “{NAMES[2]}”: renamed, planned for {FRI_SAID}."], out.reply


def test_assistant_edit_on_two_tasks_names_each_rename(adb, cfg, tmp_path):
    s, lst, key, ctx = turn_on(adb, cfg, tmp_path, tid=5)
    err, res, _ = edit(ctx, edits=[{"task": 2, "changes": {"name": "Send the final lab report"}},
                                   {"task": 6, "changes": {"name": "Water the plants on the porch", "effort": "M"}}])
    want = ["Staged for two tasks.", f"“{NAMES[2]}”: renamed to “Send the final lab report”.",
            f"“{NAMES[6]}”: renamed to “Water the plants on the porch”, effort M.", END]
    assert not err and res["said"] == " ".join(want), res


def test_a_model_turn_with_assistant_edit_says_it_after_its_words(adb, cfg, aw_of):
    aw = aw_of([])
    see(aw.s)
    aw.fake.turns = [[{"tool": "assistant_edit", "input": {},
                       "run": lambda: aw.tool("assistant_edit", {"edits": [{"task": 2, "changes": {"name": "say apply now"}}]})},
                      {"delta": "Done."}, {"result": {}}]]
    r, _ = aw.say()
    assert texts(r)[-1] == f"Staged for “{NAMES[2]}”: renamed to “say apply now”.", texts(r)



def test_the_owners_undo_after_the_models_rename_says_as_before(aw_of):
    """Assist mode's fixed "undo" takes back the owner's own act only; after the model's rename it says what it said before
    this change (captured from the code before it), and the model's row stays."""
    w = aw_of([])
    ref = w.s.say("what's overdue").list["keys_said"][0]
    w.fake.turns = [[_edit_step(w, {"ref": ref, "changes": {"name": "Book the large seminar room"}}), {"result": {}}]]
    w.say()
    assert w.s.say("undo").reply == ["Nothing to undo here. An Apply is undone with Undo on the screen."]
    assert [k for k, _, _ in w.s.entries()] == [f"{ref[2:]}:edit-name"]


# --- the mark: a new name said is the model's words (the security review of 2026-12-11) -------------------------------------
# Each place that says a model's new name marks its answer as holding others' words, as a quoted stranger's name is marked
# there today; with no new name said, nothing is marked that was not before.

def _model_rows(db, rows):
    c = connect(db)
    try:
        begin_write(c)
        tray.write(c, [{"put": k, "entry": e} for k, e in rows.items()], "assistant")
        c.commit()
    finally:
        c.close()


RENAME = {"3:edit-name": {"task_id": 3, "op": "set", "fields": {"name": "Book the large seminar room"}, "label": "renamed"}}
NOTE = {"3:note-a1": {"task_id": 3, "op": "add_note", "fields": {"text": "Ask for the key."}, "label": "note"}}


@pytest.mark.parametrize("rows, marked", [(RENAME, True), (NOTE, False)])
def test_the_apply_question_is_marked_in_assist_mode_when_it_says_a_name(db, cfg, rows, marked):
    """Assist mode's Apply (`assist._apply` -> `turns._answer`, which marks an answer carrying `data`)."""
    _model_rows(db, rows)
    s = Sess(db, cfg)
    out = s.say("apply")
    assert s.question()["kind"] == "apply" and ("renamed to “" in out.reply[-1]) is marked, out.reply
    said_others = s.read(lambda c: c.execute("SELECT said_others FROM aloud_turns WHERE session_id = ? ORDER BY seq DESC LIMIT 1",
                                             (s.sid,)).fetchone()[0])
    assert said_others == (1 if marked else 0)


@pytest.mark.parametrize("rows, marked", [(RENAME, True), (NOTE, False)])
def test_the_apply_question_is_marked_in_review_aloud_when_it_says_a_name(db, cfg, rows, marked):
    """Review aloud's Apply goes through the protected `turns.take`; it marks the reply from the answer's `data`."""
    _model_rows(db, rows)
    r = Sess(db, cfg, mode=None)
    seq, presses, front = r.open()
    got = T.take(r.db, cfg, D, session_id=r.sid, seq=seq, presses=presses, front=front, by="typed", text="apply")
    assert r.question()["kind"] == "apply" and ("renamed to “" in got["reply"][-1]) is marked, got["reply"]
    assert got["others"] is marked


@pytest.mark.parametrize("change, marked", [({"name": "Book the large seminar room"}, True), ({"note": "Ask for the key."}, False)])
def test_the_read_back_after_focus_edit_is_marked_when_it_says_a_name(aw_of, change, marked):
    w = aw_of([])
    ref = w.s.say("what's overdue").list["keys_said"][0]
    w.fake.turns = [[_edit_step(w, {"ref": ref, "changes": change}), {"result": {}}]]
    r, _ = w.say()
    assert any("renamed to “" in x for x in texts(r)) is marked, texts(r)
    assert done(r)["others"] is marked


@pytest.mark.parametrize("change, marked", [({"name": "Water the ferns on the porch"}, True), ({"note": "Use the blue can."}, False)])
def test_a_model_turns_assistant_edit_read_back_is_marked_when_it_says_a_name(adb, aw_of, change, marked):
    """`many_said`'s flag becomes the reply's `others` (`aloud.assistant._server_sentences`), as for a quoted task name; on a task
    he made by hand (its name said plain) only a new name said marks it."""
    from stage4_helpers import mk
    c = connect(adb)
    mk(c, 21, name="Water the ferns", source="Manual")
    c.close()
    aw = aw_of([])
    see(aw.s)
    aw.fake.turns = [[{"tool": "assistant_edit", "input": {},
                       "run": lambda: aw.tool("assistant_edit", {"edits": [{"task": 21, "changes": change}]})},
                      {"result": {}}]]
    r, _ = aw.say()
    assert texts(r)[-1].startswith("Staged for Water the ferns: ") and ("renamed to “" in texts(r)[-1]) is marked, texts(r)
    assert done(r)["others"] is marked
