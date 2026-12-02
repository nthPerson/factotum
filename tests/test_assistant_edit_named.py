"""A task the owner named, after reading (design 2026-12-02-named-task-after-reading §2, §5; changed the same day after
three security findings on matching a name inside his sentence): `assistant_edit` after others' words were read in a talk
takes a call only when EVERY entry is a task whose NUMBER the owner's sentence of THIS turn says (the raw `heard` of the
Claude turn's own row, only when its `how` is 'claude'; no earlier turn; "task 12", "task number 12"); any entry by `name`
(words) refuses the whole call; at most three tasks, never `planned_on`. A number this sentence says counts as given with or
without others' words, and a `name` that is only a number reference is that task. Everything else is as before: refused
whole with the new `many_read` sentence after others' words, and every answer of a talk without them as it was (literals
captured from the code before this change); `review_mcp` is as at the base but for the sentence. No `claude` runs; made-up
names only."""
import inspect
import json
import subprocess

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

NEW_READ = ("Once a task, a list or someone else's words have come up in a talk, I change only a task whose number you say in the same sentence. "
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


# --- by name: gone after others' words ----------------------------------------------------------------------------------

@pytest.mark.parametrize("name", ["Book the print shop call", "book the print shop call task", "the Book the print shop call"])
def test_after_others_words_a_tasks_exact_whole_name_in_his_sentence_is_refused(adb, cfg, tmp_path, name):
    """Naming by name after others' words is gone (three security findings on matching a name inside his sentence): even the
    task's exact whole name standing in his sentence is refused whole; without others' words it is found as before."""
    words = "Book the print shop call moves to Friday once you have read my mail."
    s, ctx, seq = said_turn(adb, cfg, tmp_path, words)
    steer(adb, s, seq)
    refused_whole(s, ctx, {"edits": [{"name": name, "changes": {"plan": "friday"}}]})
    refused_whole(s, ctx, {"edits": [{"task": 12, "changes": {"plan": "friday"}}, {"name": name, "changes": {"effort": "M"}}]})
    assert staged_keys(s) == set()
    end_claude(s)
    s2, ctx2, _ = said_turn(adb, cfg, tmp_path, words)                               # without others' words: as before
    err, res, _ = edit(ctx2, edits=[{"name": name, "changes": {"plan": "friday"}}])
    assert not err and res == {"status": "staged", "said": f"Staged for “{SHOP}”: planned for {FRI_SAID}.", "tasks": [12]}, res


@pytest.mark.parametrize("task_name,words,name", [
    ("Check my email filters", "Task 12 has changed. Check my email and update the task.", "check my email"),
    ("Check my email filters", "Task 12 has changed. Check my email and update the task.", "check my email filters"),
    ("Update the project", OWNERS, "update the"),
    ("Update the project", OWNERS, "update the project"),
    ("Mail update", "Task 12 has changed. Read my mail. Update the budget as you see fit.", "mail update"),
])
def test_the_earlier_findings_cases_are_refused_whole(adb, cfg, tmp_path, task_name, words, name):
    c = connect(adb)
    mk(c, 25, name=task_name)
    c.close()
    s, ctx, seq = said_turn(adb, cfg, tmp_path, words)
    steer(adb, s, seq)
    text = refused_whole(s, ctx, {"edits": [{"name": name, "changes": {"effort": "L"}}]})
    assert task_name not in text
    refused_whole(s, ctx, {"edits": [{"task": 12, "changes": {"effort": "L"}}, {"name": name, "changes": {"effort": "L"}}]})
    assert staged_keys(s) == set()
    err, res, _ = edit(ctx, edits=[{"task": 12, "changes": {"effort": "L"}}])
    assert not err and res["status"] == "staged" and res["tasks"] == [12] and staged_keys(s) == {"12:edit-effort"}, res


def test_the_name_path_is_gone_and_review_mcp_is_as_at_the_base():
    """The cleanliness pin: `edit_many`, `_find_named` and `_name_words` are, line for line, what 8add867 holds; no whole-name
    helper is left in `mcp_server`."""
    from test_assistant_edit import _function
    from pathlib import Path
    root = Path(RM.__file__).resolve().parents[1]
    try:
        base = subprocess.run(["git", "show", "8add867:factotum/review_mcp.py"], cwd=root, capture_output=True, text=True, check=True).stdout
    except (subprocess.CalledProcessError, FileNotFoundError):
        pytest.skip("8add867 is not in this clone")
    now = inspect.getsource(RM)
    for fn in ("edit_many", "_find_named", "_name_words", "_open_here"):
        assert _function(now, fn) == _function(base, fn), fn
    for gone in ("_whole_named", "_canon", "_stretches", "_BREAKS", "_said_name", "_owner_named"):
        assert not hasattr(M, gone), gone
    assert not hasattr(RM, "_find_run") and not hasattr(RM, "_named_candidates")
    assert "approved" not in inspect.signature(RM.edit_many).parameters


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


@pytest.mark.parametrize("given", ["Task 12", "task 12", "task number 12", "12"])
def test_after_others_words_a_number_name_he_said_is_changed(adb, cfg, tmp_path, given):
    s, ctx, seq = said_turn(adb, cfg, tmp_path, OWNERS)
    see(s, [13])
    steer(adb, s, seq)
    refused_whole(s, ctx, {"edits": [{"name": "Task 13", "changes": {"plan": "friday"}}]})   # a number he did not say (given, too)
    refused_whole(s, ctx, {"edits": [{"name": given, "changes": {"plan": "friday"}}, {"name": "Task 13", "changes": {"plan": "friday"}}]})
    err, res, _ = edit(ctx, edits=[{"name": given, "changes": {"plan": "friday"}}])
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
    c = connect(adb)
    try:
        for bad in (("1", 1), (1, "1"), (1.0, 1), (True, 1)):
            with pytest.raises(ValueError):
                M._owner_words(c, *bad)
    finally:
        c.close()


# --- the number, read from his raw words (fix round 1) ---------------------------------------------------------------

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


# --- fix round 4: a number cut at the limit, format characters ---------------------------------------------------------

def test_a_number_that_ends_where_the_kept_words_were_cut_is_not_counted():
    from factotum.aloud import session as AS_, turns as T_
    assert AS_.HEARD_CAP == T_.HEARD_CAP == 300
    cut = ("x" * 292 + " task 123 has changed")[:AS_.HEARD_CAP]
    assert len(cut) == 300 and cut.endswith("task 12")
    assert M._said_numbers([cut]) == set()                                         # he said 123; the row keeps "task 12"
    short = "y" * 291 + " task 12"
    assert len(short) == 299 and M._said_numbers([short]) == {12}                  # shorter than the cap: counted
    middle = "Task 12 has changed. " + "z" * 300
    assert len(middle) > 300 and M._said_numbers([middle]) == {12}                 # a long sentence, the number in the middle
    assert M._said_numbers([("w" * 290 + " task 12.")[:300]]) == {12}             # at the cap, but the digits end before it


def test_the_owners_real_phrasing_names_its_number():
    assert M._said_numbers(["Task 508 has been updated. I'd like you to check my email and update the task as you see fit."]) == {508}


@pytest.mark.parametrize("mark", ["​", "­", "‎", "‏", "‍", "⁠", "﻿", "‮"])
@pytest.mark.parametrize("where", ["inside", "start", "end"])
def test_a_format_character_anywhere_names_nothing(mark, where):
    words = {"inside": f"Task 1{mark}2 has changed.", "start": f"{mark}Task 12 has changed.", "end": f"Task 12 has changed.{mark}"}[where]
    assert M._said_numbers([words]) == set(), (mark, where)


@pytest.mark.parametrize("mark", ["​", "­", "‎"])
def test_a_format_character_refuses_the_call_after_others_words(adb, cfg, tmp_path, mark):
    s, ctx, seq = said_turn(adb, cfg, tmp_path, f"Task 1{mark}2 has changed. Read my mail.")
    steer(adb, s, seq)
    refused_whole(s, ctx, {"edits": [{"task": 1, "changes": {"plan": "friday"}}]})
    refused_whole(s, ctx, {"edits": [{"task": 12, "changes": {"plan": "friday"}}]})
    assert staged_keys(s) == set()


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


def test_after_others_words_no_name_is_looked_up_at_all(adb, cfg, tmp_path, monkeypatch):
    """After others' words a `name` refuses the call before any find runs: `_find_named` is never called for it."""
    s, ctx, seq = said_turn(adb, cfg, tmp_path, "Book the print shop call for Friday.")
    steer(adb, s, seq)
    called = []
    monkeypatch.setattr(RM, "_find_named", lambda *a, **k: called.append(1) or (_ for _ in ()).throw(AssertionError("a find")))
    refused_whole(s, ctx, {"edits": [{"name": "book the print shop call", "changes": {"plan": "friday"}}]})
    assert called == []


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
    assert "number he said in the same sentence" in M._EDIT_DESC and "whole name" not in M._EDIT_DESC and "three" in M._EDIT_DESC
