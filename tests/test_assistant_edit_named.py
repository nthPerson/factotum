"""A task the owner named, after reading (design 2026-12-02-named-task-after-reading §2, §5, tightened the same day after
the security review of the first build): `assistant_edit` after others' words were read in a talk takes a call only when
every task it names is named by the owner's sentence of THIS turn (the `heard` of the Claude turn's own row, only when its
`how` is 'claude'; no earlier turn): by number ("task 12", "task number 12") or by a `name` of two or more words that is one
run of his words, finds exactly one open task by its run alone (never the any-order find) and is that task's WHOLE name as
`_name_words` reads it; at most three tasks, never `planned_on`. A number this sentence names counts as given with or
without others' words, and a `name` that is only a number reference is that task. Everything else is as before: refused
whole with the new `many_read` sentence after others' words, and every answer of a talk without them as it was (literals
captured from the code before this change). No `claude` runs; made-up names only."""
import json

import pytest

from test_aloud_assistant import a, db, done, texts, world_of  # noqa: F401
from test_assist_assistant import adb, aw_of  # noqa: F401 — fixtures by name
from test_assist_turn import D, NAMES, Sess, _days  # noqa: F401 — the autouse fixture by name
from test_mcp_assist import call, claude, ctx_of, end_claude, state
from test_assistant_edit import FAKE_READS, _read_row, plan_stored, see
from stage4_helpers import mk

from factotum import mcp_server as M, review_mcp as RM, spoken
from factotum.aloud import session as S
from factotum.db import begin_write, connect

NEW_READ = ("Once a task, a list or someone else's words have come up in a talk, I change only a task you name in the same sentence. "
            "Say its number with the change, or stop, tap Talk again, and say it.")
OLD_READ = ("I can change tasks by name only at the start of a talk, before a task, a list or someone else's words come up. "
            "Close what is open, stop, tap Talk again, and say the change.")
NOT_SEEN = "Factotum did not give that task in this session. Name only a ref Factotum gave. Nothing was changed."
FRI_SAID = "Friday, November twentieth"
OWNERS = "Task 12 has changed. Read my email and update the task as you see fit."
SHOP, PAY, CABLES, FILTERS = "Book the print shop call", "Pay the print shop", "Sort the spare cables", "Check my email filters"


# --- the world ----------------------------------------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def _shop(adb):
    """Four more made-up tasks: 12 (named in the owner's case), 13 (shares "print shop" with 12), 120 (a longer number), 14
    (its name shares a run with the instruction part of his sentence: the security review's case)."""
    c = connect(adb)
    mk(c, 12, name=SHOP)
    mk(c, 13, name=PAY)
    mk(c, 120, name=CABLES)
    mk(c, 14, name=FILTERS)
    c.close()


def said_turn(adb, cfg, tmp_path, words, s=None):
    """A Claude turn in Assist mode whose row holds `words` as what the owner said (`aloud_turns.heard`, as `assist._record`
    writes it before the hand-off sets `how = 'claude'`); a new session unless `s` is given. (s, ctx, seq)."""
    s = s or Sess(adb, cfg)
    seq = claude(s)
    if words is not None:
        _set(adb, "UPDATE aloud_turns SET heard = ? WHERE session_id = ? AND seq = ?", (words, s.sid, seq))
    return s, ctx_of(s, tmp_path / f"run{s.sid}-{seq}"), seq


def _set(adb, sql, args):
    c = connect(adb)
    try:
        begin_write(c)
        c.execute(sql, args)
        c.commit()
    finally:
        c.close()


def steer(adb, s, seq):
    """Others' words in the talk: a mail read recorded for the turn (as `mail_search` records it)."""
    _read_row(adb, s.sid, seq, "mail")
    assert s.read(lambda c: M._strangers_in_talk(c, s.sid, seq))


def edit(ctx, **args):
    return call(ctx, "assistant_edit", args)


def staged_keys(s):
    return {k for k, _, m in s.entries() if m["origin"] == "assistant"}


def refused_whole(s, ctx, args):
    before = state(s)
    err, res, text = call(ctx, "assistant_edit", args)
    assert not err and res == {"status": "refused", "said": NEW_READ, "tasks": []}, res
    assert state(s) == before
    return text


# --- the owner's case ---------------------------------------------------------------------------------------------------

def test_the_owners_sentence_that_names_the_task_by_number_is_changed_after_a_mail_read(adb, cfg, aw_of, monkeypatch):
    """The talk seen twice on 2026-12-02, with made-up names: his first sentence names task 12 by number; the model reads the
    task (its result held a stranger's text: a mail thread's label) and his mail, then stages a due date on task 12. Before
    this change the call was refused with the old `many_read`."""
    c = connect(adb)
    c.execute("UPDATE tasks SET source = 'Mail' WHERE id = 12")
    c.execute("INSERT INTO links (task_id, kind, ref, label, created_at) VALUES (12, 'mail_thread', 'c-9', 'About the print run', "
              "'2026-11-18T09:00:00+00:00')")
    c.commit()
    c.close()
    monkeypatch.setitem(next(t for t in M.TOOLS if t["name"] == "mail_search"), "fn",
                        lambda ctx, args: json.loads(json.dumps(FAKE_READS["mail_search"])))
    aw = aw_of([])
    aw.fake.turns = [[{"tool": "task_get", "input": {}, "run": lambda: aw.tool("task_get", {"task_id": 12})},
                      {"tool": "mail_search", "input": {}, "run": lambda: aw.tool("mail_search", {"query": "print shop"})},
                      {"tool": "assistant_edit", "input": {},
                       "run": lambda: aw.tool("assistant_edit", {"edits": [{"task": 12, "changes": {"due": "friday"}}]})},
                      {"result": {}}]]
    task_before = aw.s.read(lambda c: tuple(c.execute("SELECT due, name, status FROM tasks WHERE id = 12").fetchone()))
    r, out = aw.say(OWNERS)
    seq = out.claude["seq"]
    rec = {(x["kind"], bool(x.get("strangers"))) for x in S.read_record(connect(adb), aw.s.sid)}
    assert ("mail", False) in rec or ("mail", True) in rec, rec                    # his mail was read in this turn
    assert aw.s.read(lambda c: M._strangers_in_talk(c, aw.s.sid, seq))            # so the talk holds others' words
    assert texts(r) == [f"Staged for “{SHOP}”: due {FRI_SAID}."], texts(r)          # Factotum reads it back, naming the task
    assert staged_keys(aw.s) and all(k.startswith("12:") for k in staged_keys(aw.s)), staged_keys(aw.s)
    assert aw.s.read(lambda c: tuple(c.execute("SELECT due, name, status FROM tasks WHERE id = 12").fetchone())) == task_before
    assert aw.s.read(lambda c: c.execute("SELECT heard, how FROM aloud_turns WHERE session_id = ? AND seq = ?",
                                         (aw.s.sid, seq)).fetchone()[:]) == (OWNERS, "claude")


# --- by name ------------------------------------------------------------------------------------------------------------

def test_the_owners_sentence_that_names_the_task_by_its_whole_name_is_changed_after_a_mail_read(adb, cfg, tmp_path):
    words = "Book the print shop call moves to Friday once you have read my mail."
    s, ctx, seq = said_turn(adb, cfg, tmp_path, words)
    steer(adb, s, seq)
    err, res, _ = edit(ctx, edits=[{"name": "Book the print shop call", "changes": {"plan": "friday"}}])
    assert not err and res == {"status": "staged", "said": f"Staged for “{SHOP}”: planned for {FRI_SAID}.", "tasks": [12]}, res
    assert staged_keys(s) == {"12:plan"}
    end_claude(s)
    s2, ctx2, seq2 = said_turn(adb, cfg, tmp_path, words)
    steer(adb, s2, seq2)
    refused_whole(s2, ctx2, {"edits": [{"name": "print shop call", "changes": {"plan": "friday"}}]})        # a part of its name
    refused_whole(s2, ctx2, {"edits": [{"name": "print shop call friday", "changes": {"plan": "friday"}}]})   # not one run of his
    end_claude(s2)
    s3, ctx3, seq3 = said_turn(adb, cfg, tmp_path, "Move the print shop call to Friday once you have read my mail.")
    steer(adb, s3, seq3)                                                           # he said only a part: the model reworded it whole
    refused_whole(s3, ctx3, {"edits": [{"name": "book the print shop call", "changes": {"plan": "friday"}}]})
    refused_whole(s3, ctx3, {"edits": [{"name": "print shop call", "changes": {"plan": "friday"}}]})


def test_after_others_words_a_part_of_a_name_in_the_instruction_is_refused(adb, cfg, tmp_path):
    """The security review's case: a run of the INSTRUCTION part of his sentence ("check my email") that is a unique run of
    another open task's name ("Check my email filters") no longer names that task; nor does the task's whole name, which his
    words do not hold. Task 12, named by number in the same sentence, is still changed."""
    s, ctx, seq = said_turn(adb, cfg, tmp_path, "Task 12 has changed. Check my email and update the task.")
    steer(adb, s, seq)
    text = refused_whole(s, ctx, {"edits": [{"name": "check my email", "changes": {"effort": "L"}}]})
    assert FILTERS not in text
    refused_whole(s, ctx, {"edits": [{"name": "check my email filters", "changes": {"effort": "L"}}]})
    refused_whole(s, ctx, {"edits": [{"task": 12, "changes": {"effort": "L"}}, {"name": "check my email", "changes": {"effort": "L"}}]})
    refused_whole(s, ctx, {"edits": [{"name": "update the task", "changes": {"effort": "L"}}]})
    assert staged_keys(s) == set()
    err, res, _ = edit(ctx, edits=[{"task": 12, "changes": {"effort": "L"}}])
    assert not err and res["status"] == "staged" and res["tasks"] == [12] and staged_keys(s) == {"12:edit-effort"}, res


def test_a_whole_name_with_leading_and_generic_words_is_his_run_once_they_are_taken_off(adb, cfg, tmp_path):
    s, ctx, seq = said_turn(adb, cfg, tmp_path, "Read the thread, then the pay the print shop task gets a medium effort.")
    steer(adb, s, seq)
    err, res, _ = edit(ctx, edits=[{"name": "the Pay the print shop task", "changes": {"effort": "M"}}])
    assert not err and res["status"] == "staged" and res["tasks"] == [13], res


# --- a number he said ---------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("given", ["Task 12", "task-12", "Task number 12", "task #12", "12"])
def test_a_number_passed_as_a_name_is_that_task(adb, cfg, tmp_path, given):
    s, ctx, seq = said_turn(adb, cfg, tmp_path, "Plan task 12 for Friday.")
    err, res, _ = edit(ctx, edits=[{"name": given, "changes": {"plan": "friday"}}])
    assert not err and res == {"status": "staged", "said": f"Staged for “{SHOP}”: planned for {FRI_SAID}.", "tasks": [12]}, res
    end_claude(s)
    s2, ctx2, _ = said_turn(adb, cfg, tmp_path, "Plan the shop thing for Friday.")    # his words never said it, Factotum never gave it
    before = state(s2)
    err, res, _ = edit(ctx2, edits=[{"name": given, "changes": {"plan": "friday"}}])
    assert err and res == NOT_SEEN and state(s2) == before, res
    see(s2, [12])                                                                  # Factotum gave it: as any `task` it gave
    err, res, _ = edit(ctx2, edits=[{"name": given, "changes": {"effort": "M"}}])
    assert not err and res["status"] == "staged" and res["tasks"] == [12], res


def test_a_number_he_said_counts_as_given_without_others_words(adb, cfg, tmp_path):
    s, ctx, _ = said_turn(adb, cfg, tmp_path, "Task number 12 moves to Friday.")
    err, res, _ = edit(ctx, edits=[{"task": 12, "changes": {"plan": "friday"}}])
    assert not err and res["status"] == "staged" and res["tasks"] == [12], res


def test_after_others_words_a_number_name_he_said_is_changed(adb, cfg, tmp_path):
    s, ctx, seq = said_turn(adb, cfg, tmp_path, OWNERS)
    steer(adb, s, seq)
    err, res, _ = edit(ctx, edits=[{"name": "task 12", "changes": {"plan": "friday"}}])
    assert not err and res["status"] == "staged" and res["tasks"] == [12], res


# --- after others' words: only tasks he named, all or nothing -------------------------------------------------------------

def test_after_others_words_a_task_he_did_not_name_is_refused_whole(adb, cfg, tmp_path):
    s, ctx, seq = said_turn(adb, cfg, tmp_path, OWNERS)
    see(s, [2, 12])
    steer(adb, s, seq)
    refused_whole(s, ctx, {"edits": [{"task": 12, "changes": {"plan": "friday"}}, {"task": 2, "changes": {"plan": "friday"}}]})
    refused_whole(s, ctx, {"edits": [{"task": 2, "changes": {"plan": "friday"}}]})            # Factotum gave it; he did not name it
    refused_whole(s, ctx, {"edits": [{"task": 12, "changes": {"plan": "friday"}},
                                     {"name": "lab report", "changes": {"plan": "friday"}}]})   # a name he never said
    err, res, _ = edit(ctx, edits=[{"task": 12, "changes": {"plan": "friday"}}])
    assert not err and res["status"] == "staged" and res["tasks"] == [12], res


def test_after_others_words_a_one_word_name_is_refused(adb, cfg, tmp_path):
    s, ctx, seq = said_turn(adb, cfg, tmp_path, "After my mail, move the plumber to Friday.")
    steer(adb, s, seq)
    refused_whole(s, ctx, {"edits": [{"name": "plumber", "changes": {"plan": "friday"}}]})
    refused_whole(s, ctx, {"edits": [{"name": "the plumber", "changes": {"plan": "friday"}}]})
    end_claude(s)
    s2, ctx2, _ = said_turn(adb, cfg, tmp_path, "Move the plumber to Friday.")       # without others' words: as before
    err, res, _ = edit(ctx2, edits=[{"name": "plumber", "changes": {"plan": "friday"}}])
    assert not err and res["status"] == "staged" and res["tasks"] == [5], res


def test_after_others_words_the_any_order_find_is_refused(adb, cfg, tmp_path):
    words = "The call print shop thing moves to Friday."
    s, ctx, seq = said_turn(adb, cfg, tmp_path, words)
    steer(adb, s, seq)
    refused_whole(s, ctx, {"edits": [{"name": "call print shop", "changes": {"plan": "friday"}}]})
    end_claude(s)
    s2, ctx2, _ = said_turn(adb, cfg, tmp_path, words)                               # without others' words: any order, as before
    err, res, _ = edit(ctx2, edits=[{"name": "call print shop", "changes": {"plan": "friday"}}])
    assert not err and res["status"] == "staged" and res["tasks"] == [12], res


def test_after_others_words_a_name_that_fits_two_tasks_is_refused(adb, cfg, tmp_path):
    words = "Update the print shop one from the thread."
    s, ctx, seq = said_turn(adb, cfg, tmp_path, words)
    steer(adb, s, seq)
    refused_whole(s, ctx, {"edits": [{"name": "print shop", "changes": {"effort": "M"}}]})
    end_claude(s)
    s2, ctx2, _ = said_turn(adb, cfg, tmp_path, words)                               # without others' words: as before
    err, res, _ = edit(ctx2, edits=[{"name": "print shop", "changes": {"effort": "M"}}])
    assert not err and res["said"] == RM.SAID["many_which"], res


def test_after_others_words_planned_on_is_refused(adb, cfg, tmp_path):
    plan_stored(adb, 12, "2026-11-20")
    s, ctx, seq = said_turn(adb, cfg, tmp_path, "Move task 12 and everything planned for Friday to Saturday.")
    steer(adb, s, seq)
    refused_whole(s, ctx, {"planned_on": "friday", "changes": {"plan": "saturday"}})
    refused_whole(s, ctx, {"edits": [{"task": 12, "changes": {"plan": "saturday"}}], "planned_on": "friday",
                           "changes": {"plan": "saturday"}})


def test_after_others_words_four_tasks_are_refused(adb, cfg, tmp_path):
    s, ctx, seq = said_turn(adb, cfg, tmp_path, "Task 1, task 2, task 4 and task 5 move to Friday.")
    steer(adb, s, seq)
    four = [{"task": i, "changes": {"plan": "friday"}} for i in (1, 2, 4, 5)]
    refused_whole(s, ctx, {"edits": four})
    err, res, _ = edit(ctx, edits=four[:3])
    assert not err and res["status"] == "staged" and res["tasks"] == [1, 2, 4], res
    assert M.OWNER_NAMED_MAX == 3


# --- his own sentences only ---------------------------------------------------------------------------------------------

def test_only_his_own_sentences_count(adb, cfg, tmp_path):
    s, ctx, seq = said_turn(adb, cfg, tmp_path, "Read my mail about the shop.")
    steer(adb, s, seq)
    _set(adb, "INSERT INTO aloud_turns (session_id, seq, at, by, heard, how, what) VALUES (?, ?, '2026-11-19T08:00:00+00:00', "
         "'voice', 'task 12', 'noise', 'echo')", (s.sid, 0))                         # an echo row: not a sentence to the model
    _set(adb, "INSERT INTO aloud_turns (session_id, seq, at, by, heard, how) VALUES (?, ?, '2026-11-19T08:00:00+00:00', "
         "'typed', 'task 12 too', 'matched')", (s.sid, -5))                         # an earlier row that never went to the model
    _set(adb, "INSERT INTO aloud_turns (session_id, seq, at, by, heard, how) VALUES (?, ?, '2026-11-19T08:00:00+00:00', "
         "'typed', 'change task 12', 'claude')", (s.sid, seq + 500))                # a LATER turn: not yet said
    assert s.read(lambda c: S.claude_turn(c, s.sid)["seq"]) == seq
    refused_whole(s, ctx, {"edits": [{"task": 12, "changes": {"plan": "friday"}}]})
    assert s.read(M._owner_words, s.sid, seq) == ["Read my mail about the shop."]
    assert s.read(M._owner_words, s.sid, seq + 500) == ["change task 12"] and s.read(M._owner_words, s.sid, 0) == []
    end_claude(s)
    s2 = Sess(adb, cfg)                                                            # an EARLIER turn of the same talk: no longer counts
    _, _, seq1 = said_turn(adb, cfg, tmp_path, "Task 12 has changed.", s=s2)
    end_claude(s2)
    _, ctx2, seq2 = said_turn(adb, cfg, tmp_path, "Now fix it.", s=s2)
    assert s2.read(M._owner_words, s2.sid, seq2) == ["Now fix it."] and s2.read(M._owner_words, s2.sid, seq1) == ["Task 12 has changed."]
    before = state(s2)
    err, res, _ = edit(ctx2, edits=[{"task": 12, "changes": {"plan": "friday"}}])  # without others' words: not given, not said now
    assert err and res == NOT_SEEN and state(s2) == before, res
    steer(adb, s2, seq2)
    refused_whole(s2, ctx2, {"edits": [{"task": 12, "changes": {"plan": "friday"}}]})   # after others' words: refused
    see(s2, [12])
    refused_whole(s2, ctx2, {"edits": [{"task": 12, "changes": {"plan": "friday"}}]})   # given by Factotum is not named by him
    s3, ctx3, seq3 = said_turn(adb, cfg, tmp_path / "three", "Read my mail.")      # another session's words name nothing here
    steer(adb, s3, seq3)
    refused_whole(s3, ctx3, {"edits": [{"task": 12, "changes": {"plan": "friday"}}]})


def test_a_number_inside_another_word_or_without_task_is_not_a_naming(adb, cfg, tmp_path):
    for words in ("I have 12 things after my mail.", "Task 120 has changed.", "Task12 has changed.", "Tasks 12 changed.",
                  "Ask 12 people.", "Task 1 2 changed."):
        s, ctx, seq = said_turn(adb, cfg, tmp_path / words[:6].replace(" ", "_"), words)
        steer(adb, s, seq)
        refused_whole(s, ctx, {"edits": [{"task": 12, "changes": {"plan": "friday"}}]})
        end_claude(s)
    s, ctx, seq = said_turn(adb, cfg, tmp_path / "x120", "Task 120 has changed.")
    steer(adb, s, seq)
    err, res, _ = edit(ctx, edits=[{"task": 120, "changes": {"plan": "friday"}}])
    assert not err and res["status"] == "staged" and res["tasks"] == [120], res


def test_the_helpers_read_his_words_with_bounded_patterns(adb):
    assert M._said_numbers(["task 12 has changed", "and task number 4 too", "task 120", "task 0", "tasks 7", "ask 9"]) == {12, 4, 120}
    assert M._said_numbers(["task 1234567890"]) == set() and M._said_numbers([]) == set()
    assert M._number_name("Task 12") == 12 and M._number_name("task-12") == 12 and M._number_name("Task number 12") == 12
    assert M._number_name("12") == 12 and M._number_name("#12") == 12
    for v in ("Task 12 and 13", "the task 12", "task", "0", "task 0", "twelve", "number 12", 12, None, "1" * 10, "x" * 300):
        assert M._number_name(v) is None, v
    assert M._said_name(["move the print shop call to friday"], ["print", "shop", "call"])
    assert not M._said_name(["move the print shop call to friday"], ["shop"])                     # one word: never
    assert not M._said_name(["move the print", "shop call to friday"], ["print", "shop"])         # one run inside ONE sentence
    assert not M._said_name(["move the print shop call"], ["call", "print"])
    assert not M._said_name(["reprint shop"], ["print", "shop"])                                   # whole words only
    c = connect(adb)
    try:
        for bad in (("1", 1), (1, "1"), (1.0, 1), (True, 1)):
            with pytest.raises(ValueError):
                M._owner_words(c, *bad)
    finally:
        c.close()


# --- fix round 1 (the attack review of 8add867..2620e17) ------------------------------------------------------------------

def _named_world(adb, *names):
    c = connect(adb)
    for i, n in names:
        mk(c, i, name=n)
    c.close()


def test_a_trimmed_generic_word_never_makes_a_part_of_his_instruction_a_whole_name(adb, cfg, tmp_path):
    """The reviewer's case (CRITICAL): "Update the project" trimmed to "update the" by `_name_words` matched a run of his
    instruction "update the task", so a stranger's text could choose it. Now the task's whole name, with no trailing trim,
    must stand in his sentence."""
    _named_world(adb, (15, "Update the project"))
    s, ctx, seq = said_turn(adb, cfg, tmp_path, OWNERS)
    steer(adb, s, seq)
    for bad in ({"edits": [{"name": "update the", "changes": {"effort": "L"}}]},
                {"edits": [{"name": "update the project", "changes": {"effort": "L"}}]},
                {"edits": [{"task": 12, "changes": {"effort": "L"}}, {"name": "update the", "changes": {"effort": "L"}}]},
                {"edits": [{"task": 12, "changes": {"effort": "L"}}, {"name": "update the project", "changes": {"effort": "L"}}]}):
        refused_whole(s, ctx, bad)
    assert staged_keys(s) == set()
    err, res, _ = edit(ctx, edits=[{"task": 12, "changes": {"effort": "L"}}])
    assert not err and res["status"] == "staged" and res["tasks"] == [12] and staged_keys(s) == {"12:edit-effort"}, res


@pytest.mark.parametrize("task_name,run", [("Finish the work", "finish the"), ("Read the stuff", "read the"),
                                           ("Sort the ones", "sort the")])
def test_other_generic_endings_are_not_trimmed_off_the_tasks_name(adb, cfg, tmp_path, task_name, run):
    _named_world(adb, (15, task_name))
    s, ctx, seq = said_turn(adb, cfg, tmp_path, "Task 12 has changed. Read the thread, finish the reply, sort the notes and update the task.")
    steer(adb, s, seq)
    refused_whole(s, ctx, {"edits": [{"name": run, "changes": {"effort": "L"}}]})
    refused_whole(s, ctx, {"edits": [{"name": task_name, "changes": {"effort": "L"}}]})
    refused_whole(s, ctx, {"edits": [{"task": 12, "changes": {"effort": "L"}}, {"name": run, "changes": {"effort": "L"}}]})


@pytest.mark.parametrize("given", ["the print shop call task", "print shop call task", "Print shop call", "the print shop call"])
def test_a_whole_name_he_said_with_a_trailing_task_is_named(adb, cfg, tmp_path, given):
    _named_world(adb, (16, "Print shop call"), (17, "Call the print shop"))
    s, ctx, seq = said_turn(adb, cfg, tmp_path, "Read my mail, then the print shop call task moves to Friday.")
    steer(adb, s, seq)
    err, res, _ = edit(ctx, edits=[{"name": given, "changes": {"plan": "friday"}}])
    assert not err and res["status"] == "staged" and res["tasks"] == [16] and staged_keys(s) == {"16:plan"}, res


def test_the_same_words_in_another_order_do_not_name_a_task(adb, cfg, tmp_path):
    _named_world(adb, (16, "Print shop call"), (17, "Call the print shop"))
    s, ctx, seq = said_turn(adb, cfg, tmp_path, "Read my mail, then the print shop call task moves to Friday.")
    steer(adb, s, seq)
    refused_whole(s, ctx, {"edits": [{"name": "call the print shop", "changes": {"plan": "friday"}}]})
    refused_whole(s, ctx, {"edits": [{"name": "print shop call tasks please", "changes": {"plan": "friday"}}]})


def test_the_id_approved_is_the_id_staged(adb, cfg, tmp_path, monkeypatch):
    """Two open tasks where a run-of-words find over the trimmed name ("budget review") fits both, and only one has the whole
    name he said: the staged row is on that one, found once by the gate's own equality; no other find runs."""
    _named_world(adb, (17, "Budget review"), (18, "Budget review project"))
    s, ctx, seq = said_turn(adb, cfg, tmp_path, "After my mail, the budget review project moves to Friday.")
    steer(adb, s, seq)
    monkeypatch.setattr(RM, "_find_named", lambda *a, **k: (_ for _ in ()).throw(AssertionError("a second find")))
    err, res, _ = edit(ctx, edits=[{"name": "budget review project", "changes": {"plan": "friday"}}])
    assert not err and res["status"] == "staged" and res["tasks"] == [18] and staged_keys(s) == {"18:plan"}, res


def test_two_open_tasks_with_the_same_whole_name_are_refused(adb, cfg, tmp_path):
    _named_world(adb, (16, "Print shop call"), (19, "print shop call!"))
    s, ctx, seq = said_turn(adb, cfg, tmp_path, "Read my mail, then the print shop call moves to Friday.")
    steer(adb, s, seq)
    refused_whole(s, ctx, {"edits": [{"name": "print shop call", "changes": {"plan": "friday"}}]})


NAMES_12 = ["Task 12", "task-12", "Task #12", "task number 12", "Task 12.", "(task 12)", "Move task 12, please.", "TASK 12 now"]
NAMES_NOT_12 = ["the task. 12 more", "task, 12", "task 12.5", "task 120", "subtask 12", "task 0", "task 0012345678901",
                "task ١٢", "task １２", "task  -12", "task--12", "task#12", "task 12th", "task 12,5", "task\n12"]


@pytest.mark.parametrize("words", NAMES_12)
def test_these_name_task_12(words):
    assert 12 in M._said_numbers([words]), words


@pytest.mark.parametrize("words", NAMES_NOT_12)
def test_these_name_no_task_12(words):
    assert 12 not in M._said_numbers([words]), words
    assert M._said_numbers([words]) <= ({120} if words == "task 120" else set()), words


def test_punctuation_between_task_and_a_number_names_nothing_end_to_end(adb, cfg, tmp_path):
    for i, words in enumerate(("Read my mail about the task. 12 more things.", "Check the task, 12 people wrote.")):
        s, ctx, seq = said_turn(adb, cfg, tmp_path / f"p{i}", words)
        steer(adb, s, seq)
        refused_whole(s, ctx, {"edits": [{"task": 12, "changes": {"plan": "friday"}}]})
        end_claude(s)


# --- fix round 2: a whole name never spans a break in his sentence ---------------------------------------------------------

def test_a_whole_name_never_runs_across_a_full_stop(adb, cfg, tmp_path):
    """The re-review's case: "Read my mail. Update the budget." normalised to "read my mail update the budget" held the run
    "mail update", the whole name of another open task. His sentence is now cut at punctuation before it is normalised."""
    _named_world(adb, (21, "Mail update"))
    s, ctx, seq = said_turn(adb, cfg, tmp_path, "Task 12 has changed. Read my mail. Update the budget as you see fit.")
    steer(adb, s, seq)
    refused_whole(s, ctx, {"edits": [{"name": "mail update", "changes": {"effort": "L"}}]})
    refused_whole(s, ctx, {"edits": [{"task": 12, "changes": {"effort": "L"}}, {"name": "mail update", "changes": {"effort": "L"}}]})
    assert staged_keys(s) == set()
    err, res, _ = edit(ctx, edits=[{"task": 12, "changes": {"effort": "L"}}])
    assert not err and res["status"] == "staged" and res["tasks"] == [12] and staged_keys(s) == {"12:edit-effort"}, res


@pytest.mark.parametrize("words", ["Read my mail, update the budget.", "Read my mail? Update the budget.", "Read my mail\nupdate the budget",
                                   "Read my mail\r\nupdate the budget", "Read my (mail) update the budget", "Read my mail (update the budget)",
                                   "Read my mail - update the budget", "Read my mail -update the budget", "Read my mail — update the budget",
                                   "Read my mail–update the budget", "Read my mail; update the budget", "Read my mail: update the budget",
                                   "Read my mail! Update the budget"])
def test_a_whole_name_never_runs_across_other_punctuation(adb, cfg, tmp_path, words):
    _named_world(adb, (21, "Mail update"))
    s, ctx, seq = said_turn(adb, cfg, tmp_path, words)
    steer(adb, s, seq)
    refused_whole(s, ctx, {"edits": [{"name": "mail update", "changes": {"effort": "L"}}]})
    assert not M._said_name([words], ["mail", "update"])


def test_a_whole_name_inside_one_stretch_is_still_taken(adb, cfg, tmp_path):
    _named_world(adb, (16, "Print shop call"))
    s, ctx, seq = said_turn(adb, cfg, tmp_path, "Read my mail and update the print shop call task.")
    steer(adb, s, seq)
    err, res, _ = edit(ctx, edits=[{"name": "print shop call", "changes": {"effort": "L"}}])
    assert not err and res["status"] == "staged" and res["tasks"] == [16], res


@pytest.mark.parametrize("task_name,words", [("Follow-up call", "After my mail, the follow-up call moves to Friday."),
                                             ("Kim's review notes", "After my mail, Kim's review notes move to Friday."),
                                             ("Kim’s review notes", "After my mail, Kim's review notes move to Friday.")])
def test_an_inner_hyphen_or_an_apostrophe_does_not_cut_his_sentence(adb, cfg, tmp_path, task_name, words):
    _named_world(adb, (20, task_name))
    s, ctx, seq = said_turn(adb, cfg, tmp_path, words)
    steer(adb, s, seq)
    err, res, _ = edit(ctx, edits=[{"name": task_name, "changes": {"plan": "friday"}}])
    assert not err and res["status"] == "staged" and res["tasks"] == [20], res


def test_a_tasks_own_comma_said_with_the_comma_is_refused(adb, cfg, tmp_path):
    """The known answer: a task whose own name holds punctuation is cut where he says it, so it needs the number."""
    _named_world(adb, (22, "Budget, phase two"))
    s, ctx, seq = said_turn(adb, cfg, tmp_path, "After my mail, budget, phase two moves to Friday.")
    steer(adb, s, seq)
    refused_whole(s, ctx, {"edits": [{"name": "budget, phase two", "changes": {"plan": "friday"}}]})
    refused_whole(s, ctx, {"edits": [{"name": "budget phase two", "changes": {"plan": "friday"}}]})


# --- it fails closed ----------------------------------------------------------------------------------------------------

def test_the_gate_still_fails_closed(adb, cfg, tmp_path, monkeypatch):
    s, ctx, seq = said_turn(adb, cfg, tmp_path, OWNERS)
    good = {"edits": [{"task": 12, "changes": {"plan": "friday"}}]}

    def broken(*a, **kw):
        raise __import__("sqlite3").OperationalError("no such table: assistant_read")
    with monkeypatch.context() as m:
        m.setattr(M, "_strangers_in_talk", broken)                                 # an unreadable record: refused, named or not
        refused_whole(s, ctx, good)
    steer(adb, s, seq)
    with monkeypatch.context() as m:
        m.setattr(M, "_owner_words", broken)                                       # his words unreadable: nothing is named
        refused_whole(s, ctx, good)
    end_claude(s)
    s2, ctx2, _ = said_turn(adb, cfg, tmp_path, OWNERS)                            # no others' words, his words unreadable: not given
    with monkeypatch.context() as m:
        m.setattr(M, "_owner_words", broken)
        before = state(s2)
        err, res, _ = edit(ctx2, **good)
        assert err and res == NOT_SEEN and state(s2) == before, res
    err, res, _ = edit(ctx, **good)                                                # the first turn is closed: no seq, nothing staged
    assert err


def test_the_any_order_fallback_is_never_reached_for_a_steered_name(adb, cfg, tmp_path, monkeypatch):
    """After others' words, a name is found by its run alone: `_find_named` (with its any-order rule) is not called for it."""
    s, ctx, seq = said_turn(adb, cfg, tmp_path, "Book the print shop call for Friday.")
    steer(adb, s, seq)
    called = []
    monkeypatch.setattr(RM, "_find_named", lambda *a, **k: called.append(1) or (_ for _ in ()).throw(AssertionError("any order")))
    err, res, _ = edit(ctx, edits=[{"name": "book the print shop call", "changes": {"plan": "friday"}}])
    assert not err and res["tasks"] == [12] and called == [], res


# --- without others' words, every answer as before ------------------------------------------------------------------------

# captured by running the code at 8add867 (before this change) on this world: (tasks Factotum gave, his words, the call) ->
# (is_error, answer)
BEFORE = {
    "numbers": ([2, 6], None, {"edits": [{"task": 2, "changes": {"plan": "friday"}}, {"task": 6, "changes": {"plan": "friday", "effort": "M"}}]},
                (False, {"status": "staged", "said": "Staged for two tasks. “Send the lab report”: planned for Friday, November twentieth. “Water the plants”: effort M. Say apply to save them, or undo to take them back.", "tasks": [2, 6]})),
    "names": ([], None, {"edits": [{"name": "lab report", "changes": {"effort": "M"}}, {"name": "the plumber", "changes": {"effort": "M"}}]},
              (False, {"status": "staged", "said": "Staged for two tasks. “Send the lab report”: effort M. “Call the plumber”: effort M. Say apply to save them, or undo to take them back.", "tasks": [2, 5]})),
    "day": ([], None, {"planned_on": "friday", "changes": {"plan": "saturday"}},
            (False, {"status": "staged", "said": "Staged for two tasks. “Draft the consent form”: planned for Saturday, November twenty-first. “Water the plants”: planned for Saturday, November twenty-first. Say apply to save them, or undo to take them back.", "tasks": [4, 6]})),
    "four_numbers": (range(1, 13), None, {"edits": [{"task": i, "changes": {"why_now": "Soon."}} for i in (1, 2, 4, 5)]},
                     (False, {"status": "staged", "said": "Staged for four tasks. “Renew the parking permit”: why now changed. “Send the lab report”: why now changed. “Draft the consent form”: why now changed. “Call the plumber”: why now changed. Say apply to save them, or undo to take them back.", "tasks": [1, 2, 4, 5]})),
    "noname": ([], None, {"edits": [{"name": "piano lesson", "changes": {"effort": "M"}}]},
               (False, {"status": "refused", "said": "No open task has that name, so nothing was staged.", "tasks": []})),
    "which": ([], None, {"edits": [{"name": "shop", "changes": {"effort": "M"}}]},
              (False, {"status": "refused", "said": "More than one open task has that name, so nothing was staged. Say more of its name.", "tasks": []})),
    "bad": ([], None, {"edits": [{"name": "x", "changes": {"effort": "M"}}]},
            (False, {"status": "refused", "said": "Each task is named by its number with its changes, so nothing was staged.", "tasks": []})),
    "not_seen": ([2], None, {"edits": [{"task": 2, "changes": {"plan": "friday"}}, {"task": 6, "changes": {"plan": "friday"}}]},
                 (True, NOT_SEEN)),
    "said_name": ([], "Move the print shop call to Friday.", {"edits": [{"name": "print shop call", "changes": {"plan": "friday"}}]},
                  (False, {"status": "staged", "said": "Staged for “Book the print shop call”: planned for Friday, November twentieth.", "tasks": [12]})),
    "any_order": ([], "Move the print shop call to Friday.", {"edits": [{"name": "call print shop", "changes": {"plan": "friday"}}]},
                  (False, {"status": "staged", "said": "Staged for “Book the print shop call”: planned for Friday, November twentieth.", "tasks": [12]})),
    "one_word": ([], "Move the plumber to Friday.", {"edits": [{"name": "plumber", "changes": {"plan": "friday"}}]},
                 (False, {"status": "staged", "said": "Staged for “Call the plumber”: planned for Friday, November twentieth.", "tasks": [5]})),
}
# what the design changes on purpose (rule 1: a number he said is found); before, in order: many_noname, many_bad, not_seen
CHANGED = {
    "said_number_name": ([], "Task 12 has changed.", {"edits": [{"name": "Task 12", "changes": {"plan": "friday"}}]},
                         (False, {"status": "staged", "said": "Staged for “Book the print shop call”: planned for Friday, November twentieth.", "tasks": [12]})),
    "bare_number_name": ([12], "Task 12 has changed.", {"edits": [{"name": "12", "changes": {"plan": "friday"}}]},
                         (False, {"status": "staged", "said": "Staged for “Book the print shop call”: planned for Friday, November twentieth.", "tasks": [12]})),
    "said_number_task": ([], "Task 12 has changed.", {"edits": [{"task": 12, "changes": {"plan": "friday"}}]},
                         (False, {"status": "staged", "said": "Staged for “Book the print shop call”: planned for Friday, November twentieth.", "tasks": [12]})),
}


@pytest.mark.parametrize("name", sorted(BEFORE) + sorted(CHANGED))
def test_without_others_words_every_answer_is_as_before(adb, cfg, tmp_path, name):
    plan_stored(adb, 4, "2026-11-20")
    plan_stored(adb, 6, "2026-11-20")
    ids, heard, args, want = BEFORE.get(name) or CHANGED[name]
    s, ctx, seq = said_turn(adb, cfg, tmp_path, heard)
    if ids:
        see(s, list(ids))
    assert not s.read(lambda c: M._strangers_in_talk(c, s.sid, seq))
    err, res, _ = edit(ctx, **args)
    assert (err, res) == want, (name, err, res)


# --- the words ----------------------------------------------------------------------------------------------------------

def test_the_new_sentence_passes_the_spoken_checks(cfg):
    x = RM.SAID["many_read"]
    assert x == NEW_READ and x != OLD_READ
    assert RM.speakable(x) == x and not spoken.FORBIDDEN.search(x) and x in RM.many_refusals(cfg) and x in RM.many_refusals({})
    for t in (x, M._EDIT_DESC, M.ALOUD_DESC["assistant_edit"]):
        assert not spoken.FORBIDDEN.search(t), t
        assert not any(w in t.lower() for w in ("overdue", "slipped", "late ", "missed", "blocked", "dependency")), t
    assert M.ALOUD_DESC["assistant_edit"] == M._EDIT_DESC and M._EDIT_DESC.endswith(RM.DATA) and "ten" in M._EDIT_DESC
    assert "named in the same sentence" in M._EDIT_DESC and "whole name" in M._EDIT_DESC and "three" in M._EDIT_DESC
