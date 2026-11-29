"""The assistant, stage 2A, Task 8: the session's model in Assist mode (design §5.6; W1, W2, W4, W10, W11; B1). Two new tools
of the aloud MCP server, `assistant_view` (a view's name and the owner's words, never ids: the server makes the list and says
it) and `assistant_focus` (only a task the server handed this session); the six focus tools bound to the open turn's HEARD
focus in Assist mode and today's in Review mode; and the wrapper round every aloud tool that records, before the model sees
a result, the task ids in it and whether it was text others wrote, or hands the model nothing."""
import ast
import functools
import json
import re
from pathlib import Path

import pytest

from test_assist_turn import D, NAMES, Sess, _days, db, world  # noqa: F401 — the autouse fixture and the world by name

from factotum import batches, mcp_server as M, review_mcp as RM, spoken, tray, walk
from factotum.aloud import assist as A, focus as F, session as S, state as ST
from factotum.claude import runner
from factotum.db import begin_write, connect, now_iso

ROOT = Path(M.__file__).resolve().parent
NONCE = "test-nonce"


# --- driving a session and its model ---------------------------------------------------------------------------------

def claude(s, by="typed"):
    """A sentence handed to the model in the session's mode, as the say route will (Task 10): a turn opened under what the page
    draws, then the Claude turn on the row (Assist mode: `assist.hand_off`, its focus token as `claude_focus`)."""
    seq, presses, front = s.open(by)
    if s.row()["mode"] == "assist":
        h = A.hand_off(s.db, s.cfg, D, session_id=s.sid, seq=seq, presses=presses, token=front)
        assert h.ok, h
    else:
        c = s.c()
        begin_write(c)
        S.open_claude(c, s.sid, seq, presses, front)
        c.commit()
        c.close()
    c = s.c()
    c.execute("UPDATE aloud_sessions SET claude_nonce = ? WHERE id = ?", (NONCE, s.sid))
    c.commit()
    c.close()
    return seq


def end_claude(s):
    c = s.c()
    begin_write(c)
    S.close_claude(c, s.sid, S.claude_turn(c, s.sid)["seq"])
    c.commit()
    c.close()


def ctx_of(s, tmp_path):
    return M.aloud_context(connect(s.db), s.cfg, s.sid, db=s.db, run_dir=tmp_path / "run", nonce=NONCE)


def call(ctx, name, args=None):
    r = M.dispatch(ctx, {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args or {}}})["result"]
    text = r["content"][0]["text"]
    return r["isError"], (text if r["isError"] else json.loads(text)), text


def seen(s):
    return s.read(lambda c: {r[0]: r[1] for r in c.execute("SELECT task_id, how FROM assistant_seen WHERE session_id = ?", (s.sid,))})


def reads(s):
    return S.read_record(connect(s.db), s.sid)


def state(s):
    """Everything a refusal must leave as it was: the session row's focus columns, every walk and its items, the tray."""
    def go(c):
        r = c.execute("SELECT mode, walk_id, list_walk_id, pending_walk_id, focus_how, focus_heard, question_json, claude_viewed "
                      "FROM aloud_sessions WHERE id = ?", (s.sid,)).fetchone()
        ws = [tuple(x) for x in c.execute("SELECT id, kind, rev, cursor_rev, cursor_key, state, ended_at FROM walks ORDER BY id")]
        its = [tuple(x) for x in c.execute("SELECT walk_id, key, pos, read_at FROM walk_items ORDER BY walk_id, key")]
        return tuple(r), ws, its, tray.read(c)
    return s.read(go)


def listed_assist(tmp_path, s, words="what's overdue"):
    """An Assist session with a list said (typed, so heard) and the focus on its first task; a Claude turn open on it."""
    out = s.say(words)
    assert out.list is not None, out
    claude(s)
    return ctx_of(s, tmp_path)


def seen_by_model(s, *ids):
    """The server handed these ids to the model (as a read tool would): what assistant_focus may take."""
    c = s.c()
    begin_write(c)
    F.seen(c, s.sid, list(ids), how="tool:tasks_query")
    c.commit()
    c.close()


# --- W4: the model names only what the server gave it ------------------------------------------------------------------

def test_focus_takes_only_refs_the_server_gave(db, cfg, tmp_path):
    s = Sess(db, cfg)
    ctx = listed_assist(tmp_path, s)
    seen_by_model(s, 6)
    c = s.c()                                                    # another session's record names task 5: not this one's
    begin_write(c)
    c.execute("INSERT INTO assistant_seen (session_id, task_id, how, at) VALUES (?, 5, 'tool:tasks_query', 'x')", (s.sid + 99,))
    c.commit()
    c.close()
    before = state(s)
    for refs in (["t:5"], ["t:7"], ["Task-6"], [6], ["6"], ["t:06"], [" t:6 "], ["t:6 "], ["T:6"], ["t: 6"], ["s:6"], ["t:6", "t:5"]):
        err, res, text = call(ctx, "assistant_focus", {"refs": refs})
        assert err and res == M.ASSISTANT_SAID["not_seen"], refs
        assert "6" not in text and "5" not in text, refs                 # a refusal never repeats what was refused
        assert state(s) == before, refs
    for bad in ({"refs": []}, {"refs": ["t:6", "t:6"]}, {"refs": ["t:6", "t:2", "t:3"]}, {"refs": "t:6"}, {}, {"refs": ["t:6"], "x": 1}):
        err, res, _ = call(ctx, "assistant_focus", bad)
        assert err and res == M.ASSISTANT_SAID["focus_count"], bad
        assert state(s) == before
    err, res, _ = call(ctx, "assistant_focus", {"refs": ["t:6"]})
    assert not err and res["status"] == "focused" and res["ref"] == "t:6"
    cur = s.cur()
    assert cur["task_id"] == 6 and cur["how"] == "model" and cur["kind"] == "one" and not cur["heard"]


def test_a_ref_from_an_ended_session_is_not_seen(db, cfg, tmp_path):
    s = Sess(db, cfg)
    ctx = listed_assist(tmp_path, s)
    seen_by_model(s, 6)
    old = s.sid
    t = Sess(db, cfg)                                             # a new session takes over: the old one has ended
    ctx2 = listed_assist(tmp_path, t)
    assert t.sid != old
    before = state(t)
    err, res, _ = call(ctx2, "assistant_focus", {"refs": ["t:6"]})
    assert err and res == M.ASSISTANT_SAID["not_seen"] and state(t) == before
    err, res, _ = call(ctx, "assistant_focus", {"refs": ["t:6"]})      # the old session's own server: its session is over
    assert err and res in (M.ASSISTANT_SAID["moved_on"], M.ASSISTANT_SAID["review_only"])
    assert state(t) == before


def test_two_refs_ask_which_one(db, cfg, tmp_path):
    s = Sess(db, cfg)
    ctx = listed_assist(tmp_path, s)
    seq = S.claude_turn(connect(s.db), s.sid)["seq"]
    seen_by_model(s, 5, 6)
    walks_before = state(s)[1]
    c = s.c()                                                    # an older Assist question's token must not outlive it
    c.execute("INSERT OR REPLACE INTO settings (key, value_json) VALUES (?, ?)", (S.CONFIRM_KEY, json.dumps({"token": "old"})))
    c.execute("UPDATE aloud_sessions SET question_json = ? WHERE id = ?", (json.dumps({"kind": "decide", "token": "old", "seq": 0,
                                                                                     "at": now_iso()}), s.sid))
    c.commit()
    c.close()
    err, res, text = call(ctx, "assistant_focus", {"refs": ["t:6", "t:5"]})
    assert not err and res == {"status": "asking", "say": M.ASSISTANT_SAID["asking"]}
    q = json.loads(s.row()["question_json"])                     # assist.ask_choice's own shape (Task 7's fix round)
    assert q["kind"] == "choice" and q["options"] == [{"task": 6}, {"task": 5}] and q["seq"] == seq and "token" not in q
    assert q["ask"] == A.SAID["which_one"].format(a=NAMES[6], b=NAMES[5]) and q["from_others"] == ["names"]
    assert NAMES[6] not in text and s.setting(S.CONFIRM_KEY) is None    # the model is told only that he is being asked
    assert state(s)[1] == walks_before                                     # nothing brought into focus yet
    st = s.read(ST.state_of, cfg, D, s.sid)
    assert st.question == "choice"
    err, res, _ = call(ctx, "assistant_focus", {"refs": ["t:6"]})        # once asked, the turn writes nothing more
    assert err and res == M.ASSISTANT_SAID["after_asking"]


def test_the_owner_answers_the_models_choice(db, cfg, tmp_path):
    """End to end: the model asks "Which one, A or B?"; the owner's typed "the second" (the fast path, Task 7) brings THAT task
    into focus with how `choice`, says its line and clears the question; a close said next is asked; "no" leaves it."""
    s = Sess(db, cfg)
    ctx = listed_assist(tmp_path, s)
    seen_by_model(s, 5, 6)
    assert call(ctx, "assistant_focus", {"refs": ["t:6", "t:5"]})[1]["status"] == "asking"
    q = json.loads(s.row()["question_json"])
    end_claude(s)
    out = s.say("the second", showing=q["seq"])
    cur = s.cur()
    assert cur["task_id"] == 5 and cur["how"] == "choice" and cur["kind"] == "one"
    assert out.reply and NAMES[5] in out.reply[0] and s.row()["question_json"] is None
    out = s.say("done")
    assert out.question is not None and out.turn["how"] == "asked" and s.entries() == []      # a close on a choice always asks
    out = s.say("no", showing=out.question["seq"])
    assert out.reply == [A.SAID["left_as_is"]] and s.entries() == []


def test_the_same_ref_twice_is_refused_before_any_question(db, cfg, tmp_path):
    s = Sess(db, cfg)
    ctx = listed_assist(tmp_path, s)
    seen_by_model(s, 6)
    before = state(s)
    err, res, _ = call(ctx, "assistant_focus", {"refs": ["t:6", "t:6"]})
    assert err and res == M.ASSISTANT_SAID["focus_count"] and state(s) == before



# --- W10: a view carries a name and words, never ids --------------------------------------------------------------------

@pytest.mark.parametrize("args", [
    {"view": "search", "words": {"q": "t:12"}}, {"view": "search", "words": {"q": "12"}}, {"view": "search", "words": {"q": " 12. "}},
    {"view": "search", "words": {"q": "Task-3 notes"}}, {"view": "search", "words": {"q": "task 3"}}, {"view": "search", "words": {"q": "#3"}},
    {"view": "search", "words": {"q": "s:4"}}, {"view": "project", "words": {"project": "t : 3"}},
    {"view": "overdue", "ids": [1]}, {"view": "overdue", "tasks": [1]}, {"view": "overdue", "refs": ["t:1"]}, {"view": "overdue", "order": [1]},
    {"view": "overdue", "words": {"ids": [1]}}, {"view": "overdue", "words": {"tasks": "t:1"}}, {"view": "search", "words": {"q": ["plumber"]}},
    {"view": "search", "words": {"q": {"x": "plumber"}}}, {"view": "search", "words": {"q": "x" * 81}}, {"view": "fits", "words": {"minutes": 0}},
    {"view": "fits", "words": {"minutes": 481}}, {"view": "fits", "words": {"minutes": "ten"}}, {"view": "fits", "words": {"minutes": True}},
    # "quick" is a view since stage 3 (Task 3: test_assist_step.py), so it is not among these
    {"view": "review"}, {"view": "nonsense"}, {"view": 3}, {"words": {}}, {"view": "overdue", "words": "overdue"},
])
def test_a_view_call_with_ids_changes_nothing(db, cfg, tmp_path, args):
    s = Sess(db, cfg)
    ctx = listed_assist(tmp_path, s)
    before, n_seen = state(s), seen(s)
    err, res, text = call(ctx, "assistant_view", args)
    assert err and res == M.ASSISTANT_SAID["not_a_view"], (args, res)
    assert state(s) == before and seen(s) == n_seen
    assert "12" not in text and "plumber" not in text


def test_a_view_lists_and_the_server_holds_the_list(db, cfg, tmp_path):
    s = Sess(db, cfg)
    ctx = listed_assist(tmp_path, s)
    err, res, text = call(ctx, "assistant_view", {"view": "due", "words": {"window": "this week"}})
    assert not err and res["status"] == "listed" and res["count"] >= 1 and res["data"] == RM.SAID["data"]
    keys = [r["ref"] for r in res["refs"]]
    cur = s.cur()
    assert cur["kind"] == "list" and cur["key"] == keys[0] and cur["pending"] and cur["how"] == "view"
    assert set(seen(s)) >= {int(k[2:]) for k in keys}                      # what it handed is what the record holds
    assert "say" not in res or res["say"] == M.ASSISTANT_SAID["listed"]     # never the spoken sentence: the server says that
    assert all(set(r) == {"ref", "name"} and len(r["name"]) <= M.VIEW_NAME_MAX for r in res["refs"])


def test_an_empty_view_changes_neither_list_nor_focus(db, cfg, tmp_path):
    s = Sess(db, cfg)
    ctx = listed_assist(tmp_path, s)
    before = state(s)
    err, res, _ = call(ctx, "assistant_view", {"view": "fits", "words": {"minutes": 5}})     # nothing in the world carries a size
    assert not err and res["status"] == "none" and res["count"] == 0 and "refs" not in res
    after = state(s)
    assert after[1] == before[1] and after[2] == before[2] and after[0][:6] == before[0][:6]


def test_a_second_view_in_a_turn_is_refused(db, cfg, tmp_path):
    s = Sess(db, cfg)
    ctx = listed_assist(tmp_path, s)
    err, res, _ = call(ctx, "assistant_view", {"view": "due", "words": {"window": "this week"}})
    assert not err and res["status"] == "listed"
    before = state(s)
    err, res, _ = call(ctx, "assistant_view", {"view": "overdue"})
    assert err and res == M.ASSISTANT_SAID["one_view"] and state(s) == before
    end_claude(s)
    claude(s)                                                    # the next turn: a view again
    err, res, _ = call(ctx, "assistant_view", {"view": "overdue"})
    assert not err and res["status"] == "listed"


def test_step_acts_since_stage_3(db, cfg, tmp_path):
    """Since stage 3 (Task 3) `step` acts: true makes the list and steps it in the same write; false is a plain view; any
    other value is refused and changes nothing."""
    s = Sess(db, cfg)
    ctx = listed_assist(tmp_path, s)
    before = state(s)
    for args in ({"view": "overdue", "step": "yes"}, {"view": "overdue", "step": 1}):
        err, res, _ = call(ctx, "assistant_view", args)
        assert err and res == M.ASSISTANT_SAID["not_a_view"] and state(s) == before
    err, res, _ = call(ctx, "assistant_view", {"view": "overdue", "step": True})
    assert not err and res["status"] == "listed" and res["stepping"] is True and res["left"] == res["count"]
    assert s.read(lambda c: c.execute("SELECT stepping FROM walks WHERE id = ?", (s.cur()["walk_id"],)).fetchone()[0]) == 1


def test_a_view_answer_fits_the_budget(db, cfg, tmp_path):
    from stage4_helpers import mk
    c = connect(db)
    for i in range(20, 60):
        mk(c, i, name=f"{i:02d} " + "A very long task name that goes on " * 3, hard=1, due="2026-11-10")
    c.close()
    s = Sess(db, cfg)
    ctx = listed_assist(tmp_path, s)
    end_claude(s)
    claude(s)
    err, res, text = call(ctx, "assistant_view", {"view": "overdue"})
    assert not err and len(res["refs"]) == M.VIEW_REFS and len(text) < RM.REVIEW_BUDGET


# --- W1, W2, W11: changes only on the heard focus ------------------------------------------------------------------------

def test_focus_decide_in_assist_mode_acts_on_the_heard_focus_only(db, cfg, tmp_path):
    s = Sess(db, cfg)
    s.say("what's overdue", by="voice")                          # by voice: the list is pending, its first line not heard
    claude(s, by="voice")
    ctx = ctx_of(s, tmp_path)
    cur = s.cur()
    assert not cur["heard"]
    before = state(s)
    err, res, _ = call(ctx, "focus_decide", {"ref": cur["key"], "decision": "pin"})
    assert err and res == M.ASSISTANT_SAID["moved_on"] and state(s) == before     # unheard: nothing staged
    err, res, _ = call(ctx, "focus_edit", {"ref": cur["key"], "changes": {"note": "n"}})
    assert err and res == M.ASSISTANT_SAID["moved_on"] and state(s) == before
    s.heard_now()                                                # the page heard its line
    end_claude(s)
    claude(s, by="voice")
    other = "t:6" if cur["key"] != "t:6" else "t:5"
    for name, args in (("focus_decide", {"ref": other, "decision": "pin"}), ("focus_undo", {"ref": other}),
                       ("focus_edit", {"ref": other, "changes": {"note": "n"}}), ("focus_decide", {"decision": "pin"})):
        err, res, _ = call(ctx, name, args)
        assert err and res == M.ASSISTANT_SAID["front_assist"], name
    assert s.entries() == []
    err, res, _ = call(ctx, "focus_decide", {"ref": cur["key"], "decision": "pin"})
    assert not err and res["status"] == "staged" and res["data"]
    rows = {k: (e["op"], m["origin"]) for k, e, m in s.entries()}
    assert rows == {f"{cur['task_id']}:top": ("pin_top", "assistant")}
    snap = s.read(lambda c: walk.snapshot(c, cfg, D, cur["walk_id"]))
    assert not next(x for x in snap["items"] if x["key"] == cur["key"])["changed"]      # the walk's own record keeps the model's pin
    err, res, _ = call(ctx, "focus_edit", {"ref": cur["key"], "changes": {"due": "friday", "note": "Bring the forms."}})
    assert not err and res["status"] == "staged"
    keys = {k: m["origin"] for k, e, m in s.entries()}
    assert keys[f"{cur['task_id']}:due"] == "assistant" and any(k.startswith(f"{cur['task_id']}:note-a") for k in keys)
    err, res, _ = call(ctx, "focus_undo", {"ref": cur["key"]})
    assert not err and res["status"] in ("undone", "nothing")


def test_a_tap_that_moves_the_focus_stops_the_turn(db, cfg, tmp_path):
    s = Sess(db, cfg)
    ctx = listed_assist(tmp_path, s)
    cur = s.cur()
    seen_by_model(s, 6)
    c = s.c()                                                    # the owner taps another task on the desk: a press, a new focus
    begin_write(c)
    F.open_one(c, cfg, D, s.sid, 6, how="tap", by="page")
    S.pressed(c)
    c.commit()
    c.close()
    err, res, _ = call(ctx, "focus_decide", {"ref": cur["key"], "decision": "done"})
    assert err and res == M.ASSISTANT_SAID["moved_on"] and s.entries() == []


def test_the_model_cannot_decide_in_the_turn_it_focused(db, cfg, tmp_path):
    s = Sess(db, cfg)
    ctx = listed_assist(tmp_path, s)
    first = s.cur()
    seen_by_model(s, 6)
    err, res, _ = call(ctx, "assistant_focus", {"refs": ["t:6"]})
    assert not err and res["status"] == "focused"
    s.heard_now()                                                # even heard at once on the page
    for name, args in (("focus_decide", {"ref": "t:6", "decision": "pin"}), ("focus_edit", {"ref": "t:6", "changes": {"note": "n"}}),
                       ("focus_undo", {"ref": "t:6"}), ("focus_decide", {"ref": first["key"], "decision": "pin"})):
        err, res, _ = call(ctx, name, args)
        assert err and res in (M.ASSISTANT_SAID["moved_on"], M.ASSISTANT_SAID["front_assist"]), (name, res)
    assert s.entries() == []
    end_claude(s)                                                # the next turn may: but a close asks (the focus came by the model)
    claude(s)
    err, res, _ = call(ctx, "focus_decide", {"ref": "t:6", "decision": "pin"})
    assert not err and res["status"] == "staged"


def test_a_close_on_a_model_focus_always_asks(db, cfg, tmp_path):
    s = Sess(db, cfg)
    ctx = listed_assist(tmp_path, s)
    seen_by_model(s, 6)
    call(ctx, "assistant_focus", {"refs": ["t:6"]})
    end_claude(s)
    seq = claude(s)                                              # a typed sentence: the focus on the screen counts as heard
    for what in ("done", "drop"):
        err, res, text = call(ctx, "focus_decide", {"ref": "t:6", "decision": what})
        assert not err and res == {"status": "asking", "say": M.ASSISTANT_SAID["asking"]}, what
        q = s.question()
        assert q["kind"] == "decide" and q["args"]["ref"] == "t:6" and q["args"]["assist"]["what"] == what and q["seq"] == seq
        assert q["focus"] == s.cur()["token"] and q["ask"].startswith(("Mark " + NAMES[6], "Drop " + NAMES[6]))
        assert q["token"] not in text and s.entries() == []
        err, res, _ = call(ctx, "focus_decide", {"ref": "t:6", "decision": "pin"})     # once asked, nothing more this turn
        assert err and res == M.ASSISTANT_SAID["after_asking"]
        end_claude(s)
        seq = claude(s)
    q = s.question()
    yes = s.say("yes", showing=q["seq"])                          # the owner's plain yes, through the fast path (Task 7)
    assert yes.turn["how"] == "answered", yes
    assert [(e["op"], m["origin"]) for k, e, m in s.entries() if m.get("decides") == "t:6"] == [("drop", "said")]     # the owner's word


def test_a_close_on_a_list_focus_heard_is_staged(db, cfg, tmp_path):
    s = Sess(db, cfg)
    ctx = listed_assist(tmp_path, s)
    cur = s.cur()
    err, res, _ = call(ctx, "focus_decide", {"ref": cur["key"], "decision": "done"})
    assert not err and res["status"] == "staged"
    assert [(e["op"], m["origin"]) for k, e, m in s.entries() if m.get("decides") == cur["key"]] == [("done", "assistant")]


def test_assist_decisions_and_moves(db, cfg, tmp_path):
    s = Sess(db, cfg)
    ctx = listed_assist(tmp_path, s)
    cur = s.cur()
    for bad in ({"ref": cur["key"], "decision": "reopen"}, {"ref": cur["key"], "decision": "keep_all"}, {"ref": cur["key"], "decision": "rec"}):
        err, res, _ = call(ctx, "focus_decide", bad)
        assert err and res == M.ASSISTANT_SAID["not_decision"]
    err, res, _ = call(ctx, "focus_decide", {"ref": cur["key"], "decision": "keep"})
    assert not err and res["status"] == "same"
    for mv in ({"move": "next", "from": cur["key"]}, {"move": "back", "from": cur["key"]}, {"move": "repeat"}, {"move": "first_undecided"}):
        err, res, _ = call(ctx, "walk_move", mv)
        assert err and res == M.ASSISTANT_SAID["not_stepping"], mv          # the list does not step: stage 3's moves need it
    keys = [x["key"] for x in s.read(lambda c: walk.snapshot(c, cfg, D, cur["walk_id"]))["items"]]
    err, res, _ = call(ctx, "walk_move", {"move": "to", "ref": "t:9999"})
    assert err and res == M.ASSISTANT_SAID["not_on_list"]
    before = state(s)
    err, res, _ = call(ctx, "walk_move", {"move": "to", "ref": keys[1]})       # a place of the list never handed to the model (F2)
    assert err and res == M.ASSISTANT_SAID["not_seen"] and state(s) == before
    err, res, _ = call(ctx, "walk_move", {"move": "to", "ref": cur["key"]})    # the focus itself: nothing moves, and it says so (F4)
    assert not err and res == {"moved": False, "status": "already", "ref": cur["key"], "say": M.ASSISTANT_SAID["already_focus"]}
    assert state(s) == before and s.cur()["token"] == cur["token"]
    seen_by_model(s, *[int(k[2:]) for k in keys])
    err, res, _ = call(ctx, "walk_move", {"move": "to", "ref": keys[1]})
    assert not err and res["moved"] and res["ref"] == keys[1] and s.cur()["key"] == keys[1]
    err, res, _ = call(ctx, "focus_decide", {"ref": keys[1], "decision": "pin"})   # moved this turn: the token is not the turn's
    assert err and res in (M.ASSISTANT_SAID["moved_on"], M.ASSISTANT_SAID["front_assist"])
    err, res, _ = call(ctx, "assistant_status", {"list": True})
    assert not err and res["mode"] == "assist" and res["counts"]["items"] == len(keys) and [x["ref"] for x in res["list"]] == keys
    err, res, _ = call(ctx, "focus_more", {"ref": keys[0], "what": "why"})
    assert not err and isinstance(res["say"], str) and res["say"]
    err, res, _ = call(ctx, "focus_more", {"ref": "t:9999"})
    assert err and res == M.ASSISTANT_SAID["not_on_list"]


def test_a_view_with_nothing_in_focus_and_then_no_change(db, cfg, tmp_path):
    s = Sess(db, cfg)                                            # Assist mode, nothing in focus yet: the turn opens with no token
    claude(s)
    assert s.row()["claude_focus"] is None and s.cur() is None
    ctx = ctx_of(s, tmp_path)
    err, res, _ = call(ctx, "focus_decide", {"ref": "t:1", "decision": "done"})
    assert err and res == M.ASSISTANT_SAID["no_focus"]
    err, res, _ = call(ctx, "assistant_view", {"view": "overdue"})
    assert not err and res["status"] == "listed" and s.cur() is not None
    cur = s.cur()
    s.heard_now()
    for name, args in (("focus_decide", {"ref": cur["key"], "decision": "pin"}), ("focus_edit", {"ref": cur["key"], "changes": {"note": "n"}})):
        err, res, _ = call(ctx, name, args)                      # the turn had no focus: it changes none, even one it listed
        assert err and res == M.ASSISTANT_SAID["no_focus"], name
    assert s.entries() == []


def test_assist_mode_extras_edits_and_reads(db, cfg, tmp_path):
    s = Sess(db, cfg)
    ctx = listed_assist(tmp_path, s)
    cur = s.cur()
    before = state(s)
    for args in ({"ref": cur["key"], "decision": "done", "note": "wire the money"}, {"ref": cur["key"], "decision": "done", "due": "friday"},
                 {"ref": cur["key"], "decision": "done", "pin": True}):
        err, res, _ = call(ctx, "focus_decide", args)
        assert err and res == M.ASSISTANT_SAID["no_extras"]
    long_name = "N" * 81
    for changes, said in (({"name": long_name}, RM.SAID["name_long"]), ({"context": "c" * 2001}, RM.SAID["text_long"]),
                          ({"counterpart": "mallory@example.com"}, RM.SAID["edit_fields_assist"]), ({"why_now": "w" * 301}, RM.SAID["why_long"])):
        err, res, text = call(ctx, "focus_edit", {"ref": cur["key"], "changes": changes})
        assert err and res == said and "NNNN" not in text and "mallory" not in text
    for name, args in (("assistant_status", {"list": True}), ("focus_more", {"ref": cur["key"]}), ("focus_more", {"ref": cur["key"], "what": "number"})):
        assert not call(ctx, name, args)[0]
    assert state(s) == before                                    # refusals and reads wrote nothing
    err, res, _ = call(ctx, "focus_edit", {"ref": cur["key"], "changes": {"name": "Renew the parking permit online", "project": None}})
    assert not err and res["status"] == "staged"
    keys = {k: (e["op"], m["origin"]) for k, e, m in s.entries()}
    assert keys[f"{cur['task_id']}:edit-name"] == ("set", "assistant")


# --- Review-only sessions, and Review mode as today ---------------------------------------------------------------------

def test_a_review_only_session_refuses_lists_and_focus(db, cfg, tmp_path):
    c = connect(db)
    from factotum import review_pass as P
    P.begin_or_resume(c, cfg, D, by="page · Desk")
    sid = S.start(c, "Desk")[0]["id"]                            # no mode: Review only for its life
    c.commit()
    c.close()
    s = Sess.__new__(Sess)
    s.db, s.cfg, s.seq, s.sid = str(db), cfg, 0, sid
    claude(s)
    ctx = ctx_of(s, tmp_path)
    names = [t["name"] for t in M.dispatch(ctx, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]["tools"]]
    assert names == list(M.ASSISTANT_TOOLS)                      # listed (the allowlist is fixed at the process's start), refused by state
    seen_by_model(s, 6)
    before = state(s)
    for name, args in (("assistant_view", {"view": "overdue"}), ("assistant_focus", {"refs": ["t:6"]})):
        err, res, _ = call(ctx, name, args)
        assert err and res == M.ASSISTANT_SAID["review_only"], name
    assert state(s) == before and s.read(lambda c: c.execute("SELECT COUNT(*) FROM walks WHERE session_id = ?", (sid,)).fetchone()[0]) == 0
    for d in (M.ALOUD_DESC["assistant_view"], M.ALOUD_DESC["assistant_focus"]):
        assert d.startswith(("Make a list", "Bring one task")) and "Review only" in d


# --- B1: no aloud tool applies, sends or creates ------------------------------------------------------------------------

FORBIDDEN_CALLS = {("tray", "apply"), ("batches", "apply"), ("by_hand", "add"), ("chat", "create_from_proposal"),
                   ("mcp_server", "mail_draft_reply"), ("mcp_server", "mail_draft_new"), ("mcp_server", "apply_changes"),
                   ("review_mcp", "apply"), ("mailbird", "call_write")}
FORBIDDEN_ATTRS = {"call_write", "send_message_now", "create_draft", "reply_to_conversation", "send"}


def _graph():
    """Every function of the factotum package by (module, name), with its AST, and each module's imported names."""
    funcs, imports = {}, {}
    for f in ROOT.rglob("*.py"):
        mod = ".".join(f.relative_to(ROOT.parent).with_suffix("").parts)
        tree = ast.parse(f.read_text(encoding="utf-8"))
        imp = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                base = node.module or ""
                if node.level:
                    pkg = mod.split(".")[:-node.level] if not f.name == "__init__.py" else mod.split(".")[:len(mod.split(".")) - node.level + 1]
                    base = ".".join(pkg + ([base] if base else []))
                for a in node.names:
                    target = f"{base}.{a.name}" if base else a.name
                    imp[a.asname or a.name] = target
            elif isinstance(node, ast.Import):
                for a in node.names:
                    imp[a.asname or a.name.split(".")[0]] = a.name
        imports[mod] = imp
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                funcs.setdefault((mod, node.name), []).append(node)
    return funcs, imports


def _short(mod):
    return mod.rsplit(".", 1)[-1]


def _reach(funcs, imports, start):
    """The functions reachable from `start` (module, name): direct calls, `module.fn` attribute calls on imported modules,
    names passed as values (a callee given to another function), names in the same module, and names imported from another."""
    seen, todo, edges = set(), [start], {}
    while todo:
        key = todo.pop()
        if key in seen or key not in funcs:
            continue
        seen.add(key)
        mod, _ = key
        imp = imports.get(mod, {})
        for node in funcs[key]:
            for n in ast.walk(node):
                cands = []
                if isinstance(n, ast.Name):
                    cands.append((mod, n.id))
                    if n.id in imp:
                        t = imp[n.id]
                        cands.append((t.rsplit(".", 1)[0], t.rsplit(".", 1)[1]) if "." in t else (t, n.id))
                elif isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name):
                    base = n.value.id
                    if base in imp:
                        cands.append((imp[base], n.attr))
                    if base in ("_rv",):
                        cands.append(("factotum.review_mcp", n.attr))
                for c in cands:
                    if c in funcs and c not in seen:
                        edges.setdefault(c, key)
                        todo.append(c)
    return seen, edges


def _hook_roots() -> set:
    """The functions every registered walk kind's hooks call (`walk.KINDS`): `walk.decide` calls `k.stage(...)`, an attribute
    of a Kind object the AST walk cannot follow, so each hook is a root of its own; a lambda hook is followed through the
    names its code reads in its module (a function, or `module.function`)."""
    import inspect
    out = set()
    for k in walk.KINDS.values():
        for v in vars(k).values() if hasattr(k, "__dict__") else (getattr(k, f) for f in k.__dataclass_fields__):
            if not callable(v) or not hasattr(v, "__code__"):
                continue
            if v.__name__ != "<lambda>":
                out.add((v.__module__, v.__name__))
                continue
            g = v.__globals__
            names = list(v.__code__.co_names)
            for i, n in enumerate(names):
                x = g.get(n)
                if inspect.isfunction(x):
                    out.add((x.__module__, x.__name__))
                elif inspect.ismodule(x):
                    for m in names[i + 1:]:
                        y = getattr(x, m, None)
                        if inspect.isfunction(y):
                            out.add((y.__module__, y.__name__))
    return out


def test_no_aloud_tool_applies_sends_or_creates(db, cfg, tmp_path, monkeypatch):
    funcs, imports = _graph()
    by = {t["name"]: t for t in M.TOOLS}
    for name in M.ASSISTANT_TOOLS:
        fn = by[name]["fn"]
        start = (fn.__module__, fn.__name__)
        assert start in funcs, start
        reached, edges = _reach(funcs, imports, start)
        for extra in [("factotum.mcp_server", "_aloud_call"), ("factotum.mcp_server", "_assistant_answer"),
                      ("factotum.mcp_server", "_assist_focus_tool"), ("factotum.mcp_server", "_record"),
                      ("factotum.mcp_server", "aloud_context")] + sorted(_hook_roots()):
            more, e2 = _reach(funcs, imports, extra)
            reached |= more
            edges.update(e2)
        # stage 3 (Task 4): add_task makes a task at once from the owner's own heard words, through by_hand.add alone (one
        # batch); every other way to write, apply, send or create stays out of its reach, and out of every other tool's
        allowed = {("by_hand", "add"), ("batches", "apply")} if name == "add_task" else set()
        bad = sorted((m, f) for m, f in reached if (_short(m), f) in FORBIDDEN_CALLS - allowed)
        assert bad == [], (name, bad, [edges.get(b) for b in bad])
        for m, f in reached:
            for node in funcs[(m, f)]:
                for n in ast.walk(node):
                    if isinstance(n, ast.Attribute) and n.attr in FORBIDDEN_ATTRS and isinstance(n.ctx, ast.Load):
                        assert (m, f) not in {("factotum.mailbird", "call_write")}, (name, m, f)
                        assert not (isinstance(n.value, ast.Call) or n.attr == "call_write"), (name, m, f, n.attr)
    assert runner.DISALLOWED_KEPT == ("review_start", "review_apply", "apply_changes", "stage_changes", "mail_draft_new", "mail_draft_reply")
    assert not set(runner.DISALLOWED_KEPT) & set(M.ASSISTANT_TOOLS)          # unchanged (B1), and none of them is served to the model
    # and directly: every tool on a world with a tray, with the forbidden calls made to fail loudly
    calls = []
    for mod, fn_name in (("factotum.tray", "apply"), ("factotum.batches", "apply"), ("factotum.by_hand", "add"),
                         ("factotum.chat", "create_from_proposal")):
        import importlib
        monkeypatch.setattr(importlib.import_module(mod), fn_name, lambda *a, _n=f"{mod}.{fn_name}", **k: calls.append(_n) or (_ for _ in ()).throw(AssertionError(_n)))
    s = Sess(db, cfg)
    ctx = listed_assist(tmp_path, s)
    cur = s.cur()
    s.read(lambda c: None)
    c = s.c()
    begin_write(c)
    tray.write(c, [{"put": "5:edit-name", "entry": {"task_id": 5, "op": "set", "fields": {"name": "x"}, "label": "renamed"}}], "page")
    c.commit()
    c.close()
    tasks_before = s.read(lambda c: [tuple(r) for r in c.execute("SELECT * FROM tasks ORDER BY id")])
    batches_before = s.read(lambda c: c.execute("SELECT COUNT(*) FROM batches").fetchone()[0])
    seen_by_model(s, 6)
    for name, args in (("tasks_query", {}), ("tasks_search", {"q": "plumber"}), ("task_get", {"task_id": 5}), ("assistant_status", {"list": True}),
                       ("focus_more", {"ref": cur["key"]}), ("focus_edit", {"ref": cur["key"], "changes": {"note": "n"}}),
                       ("focus_decide", {"ref": cur["key"], "decision": "done"}), ("focus_undo", {"ref": cur["key"]}),
                       ("assistant_view", {"view": "overdue"}), ("assistant_focus", {"refs": ["t:6"]}),
                       ("walk_move", {"move": "to", "ref": cur["key"]})):
        call(ctx, name, args)
    assert calls == []
    assert s.read(lambda c: [tuple(r) for r in c.execute("SELECT * FROM tasks ORDER BY id")]) == tasks_before
    assert s.read(lambda c: c.execute("SELECT COUNT(*) FROM batches").fetchone()[0]) == batches_before


# --- the words -----------------------------------------------------------------------------------------------------------

def test_the_aloud_said_sentences_pass_the_checks():
    texts = list(M.ASSISTANT_SAID.values()) + list(M.ALOUD_DESC.values()) + list(M.ALOUD_ERRORS.values()) + \
        [M.TOOLS[[t["name"] for t in M.TOOLS].index(n)]["description"] for n in M.ASSIST_ONLY]
    for t in texts:
        assert not re.search(r"\b(blocked|dependency|dependencies)\b", t, re.I), t
        assert not spoken.FORBIDDEN.search(t), t
    for v in M.ALOUD_ERRORS.values():
        assert "review_start" not in v and "review_" not in v, v               # no tool the aloud mode does not have
    assert M.ALOUD_ERRORS[RM.SAID["no_pass"]] == M.ASSISTANT_SAID["no_review"]
    assert M.ALOUD_ERRORS[RM.SAID["ended"]] == M.ASSISTANT_SAID["review_ended"]
    for k in ("one_view", "not_a_view", "not_seen", "review_only", "not_stepping"):
        assert k in M.ASSISTANT_SAID
    for k, s in M.ASSISTANT_SAID.items():
        if "{" not in s and k != "no_extras":
            assert RM.speakable(s) == s, k
    tools = {t["name"]: t for t in M.dispatch(M.Context(connect(":memory:"), {}, source="assistant"),
                                             {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]["tools"]}
    assert set(tools) == set(M.ASSISTANT_TOOLS) and len(tools) == 31
    assert tools["assistant_view"]["description"] == M.ALOUD_DESC["assistant_view"]
    assert set(tools["assistant_view"]["inputSchema"]["properties"]["view"]["enum"]) == set(M.ASSIST_VIEWS)
    assert "review" not in M.ASSIST_VIEWS and "quick" in M.ASSIST_VIEWS          # quick since stage 3 (Task 3)


# --- Review mode is today's, with the wrapper on: a differential -----------------------------------------------------------

_TOKEN = re.compile(r'("token": ?")[^"]*(")')


def _tables(path) -> dict:
    """Every table but the wrapper's own two, every row, stamps and question tokens made constant (`review_parity.norm`)."""
    from review_parity import norm
    c = connect(path)
    try:
        out = {}
        for (name,) in c.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT IN "
                                 "('assistant_seen', 'assistant_read', 'sqlite_sequence') ORDER BY name"):
            cols = [x[1] for x in c.execute(f"PRAGMA table_info({name})")]
            rows = [[None if col.endswith("_ms") else _TOKEN.sub(r"\1<token>\2", v) if isinstance(v, str) else v       # a timing
                     for col, v in zip(cols, r)] for r in c.execute(f"SELECT * FROM {name}")]
            out[name] = norm(sorted(rows, key=lambda r: json.dumps(r, default=str)))
        return out
    finally:
        c.close()


def _review_script(tmp_path, cfg, record: bool, monkeypatch) -> tuple[list, dict, int]:
    """A fixed script of aloud tool calls in a Review-mode session (reads of each kind, the six focus tools, a risky close
    asked and confirmed by the owner's yes, an undo), with the wrapper on or bypassed (`_aloud_call(record=False)`)."""
    from test_aloud_turns import _risky_world
    real = M._aloud_call
    monkeypatch.setattr(M, "_aloud_call", real if record else functools.partial(real, record=False))
    a = _risky_world(tmp_path, cfg)
    c = a.conn()
    c.execute("UPDATE aloud_sessions SET claude_nonce = ? WHERE id = ?", (NONCE, a.sid))
    c.commit()
    c.close()

    def open_claude():
        seq, presses, front = a.open()
        w = a.conn()
        begin_write(w)
        S.open_claude(w, a.sid, seq, presses, front)
        w.commit()
        w.close()
        return seq

    def close():
        w = a.conn()
        begin_write(w)
        S.close_claude(w, a.sid, S.claude_turn(w, a.sid)["seq"])
        w.commit()
        w.close()

    ctx = M.aloud_context(connect(a.db), cfg, a.sid, db=a.db, run_dir=tmp_path / "run", nonce=NONCE)
    out = []
    seq = open_claude()
    for name, args in (("tasks_query", {}), ("tasks_search", {"q": "lab"}), ("task_get", {"task_id": 6}), ("task_neighbours", {"task_id": 6}),
                       ("waiting_tasks", {}), ("reminders_list", {}), ("focus_more", {"ref": "t:6"}), ("assistant_status", {"list": True}),
                       ("walk_move", {"move": "repeat"}), ("focus_edit", {"ref": "t:6", "changes": {"note": "The venue changed."}}),
                       ("focus_decide", {"ref": "t:6", "decision": "done"}), ("focus_edit", {"ref": "t:6", "changes": {"note": "x"}})):
        out.append((name, call(ctx, name, args)[:2]))
    q = a.question()
    yes = a.turn(text="yes", showing=q["seq"])                   # the owner's yes confirms what focus_decide asked
    out.append(("yes", {k: yes[k] for k in ("how", "what", "reply")}))
    close()
    open_claude()
    for name, args in (("focus_undo", lambda: {"ref": a.front()}), ("walk_move", lambda: {"move": "back", "from": a.front()}),
                       ("focus_undo", lambda: {"ref": a.front()}), ("assistant_status", lambda: {}),
                       ("focus_more", lambda: {"ref": "t:1", "what": "number"})):
        out.append((name, call(ctx, name, args())[:2]))
    close()
    open_claude()
    a.read_out(a.front())
    out.append(("focus_decide", call(ctx, "focus_decide", {"ref": a.front(), "decision": "keep"})[:2]))
    close()
    n = connect(a.db).execute("SELECT COUNT(*) FROM assistant_seen").fetchone()[0]
    monkeypatch.setattr(M, "_aloud_call", real)
    return out, _tables(a.db), n


def test_review_mode_answers_and_writes_as_today_with_the_wrapper(tmp_path, cfg, monkeypatch):
    on, tables_on, seen_on = _review_script(tmp_path / "on", cfg, True, monkeypatch)
    off, tables_off, seen_off = _review_script(tmp_path / "off", cfg, False, monkeypatch)
    assert [x[0] for x in on] == [x[0] for x in off]
    for (name, a), (_, b) in zip(on, off):
        assert a == b, name
    assert tables_on == tables_off
    assert seen_on > 0 and seen_off == 0                          # the wrapper ran in one and not the other
    assert [x for x in on if x[0] == "focus_decide"][0][1][1]["status"] == "asking"
    assert on[[x[0] for x in on].index("yes")][1]["how"] == "answered"


def test_read_record_and_its_bounds(db, cfg, tmp_path):
    s = Sess(db, cfg)
    c = s.c()
    begin_write(c)
    F.read(c, s.sid, 3, kind="mail", label="a mail thread", ref="c-1")
    F.read(c, s.sid, 3, kind="mail", label="a mail thread", ref="c-1")          # the same read in one turn: one row
    F.read(c, s.sid, 5, kind="slack", label="Slack messages", ref=None)
    F.read(c, s.sid, None, kind="task", label="the task list", ref=None)
    F.seen(c, s.sid, list(range(1, 400)) + ["7", 7.0, True], how="tool:tasks_query")
    F.seen(c, s.sid, [1, 2], how="tool:task_get")
    with pytest.raises(ValueError):
        F.read(c, s.sid, 1, kind="web", label="x", ref=None)
    c.commit()
    c.close()
    rec = s.read(S.read_record, s.sid)
    assert [(r["seq"], r["kind"], r["label"], r["ref"]) for r in rec] == [(3, "mail", "a mail thread", "c-1"), (5, "slack", "Slack messages", None),
                                                                        (None, "task", "the task list", None)]
    assert [r["seq"] for r in s.read(S.read_record, s.sid, 4)] == [3, None]
    got = seen(s)
    assert len(got) == F.SEEN_CAP and set(got) == set(range(1, F.SEEN_CAP + 1)) and got[1] == "tool:tasks_query"
    c = s.c()
    with pytest.raises(ValueError):                              # every write runs inside the caller's write
        F.seen(c, s.sid, [1], how="x")
    c.close()


def test_review_mode_guard_reads_the_front_as_drawn(tmp_path, cfg):
    """Review mode's guard is today's: a stored cursor the View has moved past (a group left with one task when a recording
    closed the others: the View draws that task, the stored cursor names the group) is checked against the front as drawn
    (`turns.front_seen`), so the model's write on the task now drawn passes (as `test_aloud_turns`' R9 does for a turn)."""
    from test_aloud_turns import Aloud, world as review_world
    from test_review_groups import new
    from factotum import review_pass as P
    from factotum.aloud import turns as TT
    from factotum.db import init_db
    p = tmp_path / "group.db"
    c = connect(p)
    init_db(c)
    review_world(c)
    for i, n in ((7, "Send the pilot date ranges"), (8, "Revise the billboard colours"), (9, "Deliver the slides")):
        new(c, i, rec="of_aaa", name=n)
    c.close()
    a = Aloud(p, cfg)
    c = a.conn()
    g = next(r["key"] for r in P.view(c, cfg, D)["list"] if r["key"].startswith("g:"))
    P.move(c, cfg, D, P.live(c)["id"], "goto", key=g, by="page · Desk")
    c.commit()
    c.executemany("UPDATE tasks SET status = 'done' WHERE id = ?", [(8,), (9,)])
    c.commit()
    assert S.front_of(c) == g and TT.front_seen(c, cfg, D) == "t:7"
    c.close()
    seq, presses, front = a.open(front="t:7")
    w = a.conn()
    begin_write(w)
    S.open_claude(w, a.sid, seq, presses, "t:7")
    w.execute("UPDATE aloud_sessions SET claude_nonce = ? WHERE id = ?", (NONCE, a.sid))
    w.commit()
    w.close()
    ctx = M.aloud_context(connect(a.db), cfg, a.sid, db=a.db, run_dir=tmp_path / "run", nonce=NONCE)
    err, res, _ = call(ctx, "focus_edit", {"ref": "t:7", "changes": {"note": "The venue changed."}})
    assert not err and res["status"] == "staged", res


# --- Task 8, fix round 1 ------------------------------------------------------------------------------------------------

from test_assist_turn import _list_on, _changed_of  # noqa: E402

OWN_EDITS = [  # (task, the model's changes, the tray key, another device's row under it or None)
    (5, {"due": "friday"}, "5:due", {"task_id": 5, "op": "set", "fields": {"due": "2026-11-25"}}),
    (4, {"hard": True}, "4:edit-hard", {"task_id": 4, "op": "set", "fields": {"hard": 1, "due": "2026-11-27"}}),
    (2, {"hard": False}, "2:edit-hard", {"task_id": 2, "op": "set", "fields": {"hard": 1, "due": "2026-11-21"}}),
    (4, {"project": "GEOG 582"}, "4:edit-project", {"task_id": 4, "op": "set", "fields": {"project": "BDA M.S."}}),
    (4, {"note": "Call the office first."}, None, None),
    (5, {"remind_at": "2026-11-20T09:00"}, "5:r", None),
    (4, {"name": "Draft the consent form again"}, "4:edit-name", {"task_id": 4, "op": "set", "fields": {"name": "Another name"}}),
    (4, {"waiting_on": "Dana"}, "4:edit-who", {"task_id": 4, "op": "set", "fields": {"waiting_on": "Sam"}}),
]


@pytest.mark.parametrize("case", OWN_EDITS, ids=[next(iter(c[1])) + ("_on" if c[1].get("hard") else "") for c in OWN_EDITS])
def test_the_models_edit_is_the_walks_own_doing(db, cfg, tmp_path, case):
    """Fix round 1, 1(b): an edit the MODEL stages in Assist mode is noted in the walk's own record (`walk.note_own`):
    `changed` stays False while staged, after an Apply and after its Undo; a row another device later writes under the
    same key reads changed."""
    tid, changes, tkey, other = case
    s = Sess(db, cfg)
    lst, key = _list_on(s, db, tid)
    claude(s)
    ctx = ctx_of(s, tmp_path)
    err, res, _ = call(ctx, "focus_edit", {"ref": key, "changes": changes})
    assert not err and res["status"] == "staged", res
    assert all(m["origin"] == "assistant" for k, e, m in s.entries())
    assert _changed_of(db, cfg, lst, key) is False
    end_claude(s)
    out = s.say("apply")
    out = s.say("yes", showing=out.question["seq"])
    assert out.applied is not None
    assert _changed_of(db, cfg, lst, key) is False
    c = connect(db)
    batches.undo(c, out.applied["batch_id"])
    c.commit()
    c.close()
    assert _changed_of(db, cfg, lst, key) is False
    if other is not None:
        claude(s)
        assert not call(ctx, "focus_edit", {"ref": key, "changes": changes})[0]
        assert _changed_of(db, cfg, lst, key) is False
        c = connect(db)
        begin_write(c)
        tray.write(c, [{"put": tkey, "entry": other}], "page")
        c.commit()
        c.close()
        assert _changed_of(db, cfg, lst, key) is True


def test_review_mode_edits_note_nothing_in_any_walk(tmp_path, cfg, monkeypatch):
    from test_aloud_turns import _risky_world
    a = _risky_world(tmp_path, cfg)
    called = []
    monkeypatch.setattr(walk, "note_own", lambda *x, **k: called.append(x))
    a.read_out("t:6")
    seq, presses, front = a.open()
    w = a.conn()
    begin_write(w)
    S.open_claude(w, a.sid, seq, presses, front)
    w.execute("UPDATE aloud_sessions SET claude_nonce = ? WHERE id = ?", (NONCE, a.sid))
    w.commit()
    w.close()
    ctx = M.aloud_context(connect(a.db), cfg, a.sid, db=a.db, run_dir=tmp_path / "run", nonce=NONCE)
    err, res, _ = call(ctx, "focus_edit", {"ref": front, "changes": {"due": "friday", "note": "n", "name": "Book the lab now"}})
    assert not err and res["status"] == "staged" and called == []
    c = a.conn()
    assert [r[0] for r in c.execute("SELECT own_json FROM walks WHERE kind = 'review'")] == [None]
    c.close()


# "waiting_on" moved on purpose (plan by voice, stage 3): the edit tool takes plan in both modes; waiting_on is still refused in Review mode
REVIEW_EDIT_1C72B59 = {   # what Review mode's focus_edit answered at 1c72b59, run there (fix round 1, F8 and Ruling 19)
    "gone": "focus_edit failed: Gone: Task-1 is not open",
    "stale": "focus_edit failed: Stale: the tray changed",
    "waiting_on": "A change names name, context, why now, project, effort, hard, due, note, remind at or plan.",
}


@pytest.mark.parametrize("case", sorted(REVIEW_EDIT_1C72B59))
def test_review_mode_edit_answers_as_at_1c72b59(tmp_path, cfg, monkeypatch, case):
    from test_aloud_turns import Aloud, world as review_world
    from factotum import review_decide, review_pass as P
    from factotum.db import init_db
    p = tmp_path / "a.db"
    c = connect(p)
    init_db(c)
    review_world(c)
    c.close()
    a = Aloud(p, cfg)
    seq, presses, front = a.open()
    w = a.conn()
    begin_write(w)
    S.open_claude(w, a.sid, seq, presses, front)
    w.execute("UPDATE aloud_sessions SET claude_nonce = ? WHERE id = ?", (NONCE, a.sid))
    w.commit()
    w.close()
    ctx = M.aloud_context(connect(p), cfg, a.sid, db=str(p), run_dir=tmp_path / "run", nonce=NONCE)
    if case == "gone":
        c = connect(p)
        c.execute("UPDATE tasks SET status = 'done' WHERE id = 1")
        c.commit()
        c.close()
        changes = {"due": "friday"}
    elif case == "stale":
        monkeypatch.setattr(P, "decide", lambda *x, **k: (_ for _ in ()).throw(review_decide.Stale("the tray changed")))
        changes = {"due": "friday", "note": "x"}
    else:
        changes = {"waiting_on": "Dana"}
    err, res, text = call(ctx, "focus_edit", {"ref": front, "changes": changes})
    assert err and text == REVIEW_EDIT_1C72B59[case]
    assert a.entries() == []


@pytest.mark.parametrize("value, said", [
    ("dana@example.com", RM.SAID["who_address"]), ("Dana at https://example.com", RM.SAID["who_address"]),
    ("dana @ home", RM.SAID["who_address"]), ("x" * (RM.WHO_MAX + 1), RM.SAID["who_long"]),
    ("Dana\nand Sam", RM.SAID["one_line"].format(field="waiting on")), (5, RM.SAID["edit_refused"].format(why=RM.SAID["why_text"].format(field="waiting on"))),
])
def test_waiting_on_is_a_name_never_an_address(db, cfg, tmp_path, value, said):
    s = Sess(db, cfg)
    ctx = listed_assist(tmp_path, s)
    cur = s.cur()
    err, res, text = call(ctx, "focus_edit", {"ref": cur["key"], "changes": {"waiting_on": value, "note": "n"}})
    assert err and res == said and s.entries() == []
    assert str(value)[:12] not in text or str(value)[:12] in said


def _who_world(db, cfg, tmp_path, waiting_on, counterpart):
    s = Sess(db, cfg)
    ctx = listed_assist(tmp_path, s)
    tid = s.cur()["task_id"]
    c = s.c()
    c.execute("UPDATE tasks SET waiting_on = ?, counterpart = ? WHERE id = ?", (waiting_on, counterpart, tid))
    c.commit()
    c.close()
    return s, ctx, tid


def _apply_assist(s):
    end_claude(s)
    out = s.say("apply")
    out = s.say("yes", showing=out.question["seq"])
    assert out.applied is not None
    return s.read(lambda c: dict(c.execute("SELECT waiting_on, counterpart FROM tasks WHERE id = ?", (s.cur()["task_id"],)).fetchone()))


WHO_CASES = [  # (task's waiting_on, task's counterpart, the model's value, the staged fields or None, said, after the Apply)
    (None, "Lee", "Dana", {"waiting_on": "Dana", "counterpart": None}, "Staged: waiting on someone named.",
     {"waiting_on": "Dana", "counterpart": None}),                                        # a name set where the box read "is for"
    (None, None, "Dana", {"waiting_on": "Dana", "counterpart": None}, "Staged: waiting on someone named.",
     {"waiting_on": "Dana", "counterpart": None}),                                        # a name set on a task with neither
    ("Sam", "Lee", "", {"waiting_on": None}, "Staged: no longer waiting.",
     {"waiting_on": None, "counterpart": "Lee"}),                                         # a clear on a task that waits: counterpart kept
    (None, "Lee", None, None, RM.SAID["waits_on_nobody"], None),                          # R2: a clear on a task that waits on nobody
    ("Sam", "Lee", "Dana", {"waiting_on": "Dana"}, "Staged: waiting on someone named.",
     {"waiting_on": "Dana", "counterpart": "Lee"}),                                       # a name set where the box read "waiting on"
]                                                                                         # (Task 8's survivor m2): counterpart kept


@pytest.mark.parametrize("case", WHO_CASES, ids=["name_on_for", "name_on_neither", "clear_waiting", "clear_nobody", "name_on_waiting"])
def test_waiting_on_follows_the_pages_who_box(db, cfg, tmp_path, case):
    """Fix round 2, R2: the page's edWho writes `counterpart` or `waiting_on`, never both: `counterpart` is emptied only by a row
    that SETS a name where the box read "is for"; a clear on a task that waits on someone leaves its `counterpart`; a clear on
    a task that waits on nobody is no change at all, said so, and its `counterpart` survives the Apply."""
    waiting, counterpart, value, fields, said, after = case
    s, ctx, tid = _who_world(db, cfg, tmp_path, waiting, counterpart)
    lst = s.cur()["walk_id"]
    own_before = s.read(lambda c: c.execute("SELECT own_json FROM walks WHERE id = ?", (lst,)).fetchone()[0])
    err, res, text = call(ctx, "focus_edit", {"ref": s.cur()["key"], "changes": {"waiting_on": value}})
    assert not err and res["said"] == said and "Dana" not in text
    rows = {k: e for k, e, m in s.entries()}
    if fields is None:
        assert rows == {}
        assert s.read(lambda c: c.execute("SELECT own_json FROM walks WHERE id = ?", (lst,)).fetchone()[0]) == own_before
        assert s.read(lambda c: c.execute("SELECT counterpart FROM tasks WHERE id = ?", (tid,)).fetchone()[0]) == counterpart
        return
    label = f"waiting on {value}" if value else "no longer waiting"
    assert rows == {f"{tid}:edit-who": {"task_id": tid, "op": "set", "fields": fields, "label": label}}
    assert _apply_assist(s) == after


def test_a_clear_takes_back_a_name_staged_before(db, cfg, tmp_path):
    s, ctx, tid = _who_world(db, cfg, tmp_path, None, "Lee")
    key = s.cur()["key"]
    assert not call(ctx, "focus_edit", {"ref": key, "changes": {"waiting_on": "Dana"}})[0]
    err, res, _ = call(ctx, "focus_edit", {"ref": key, "changes": {"waiting_on": None}})
    assert not err and res["said"] == "Taken back: its waiting on left as it was." and s.entries() == []
    assert s.read(lambda c: c.execute("SELECT counterpart FROM tasks WHERE id = ?", (tid,)).fetchone()[0]) == "Lee"


def test_the_apply_read_back_says_one_phrase_for_a_who_row(db, cfg, tmp_path):
    """R3: the Apply's read-back names the model's Who row once and truly ("waiting on someone named", "no longer waiting"),
    never its `counterpart` as a second change."""
    s, ctx, tid = _who_world(db, cfg, tmp_path, None, "Lee")
    assert not call(ctx, "focus_edit", {"ref": s.cur()["key"], "changes": {"waiting_on": "Dana"}})[0]
    end_claude(s)
    ask = s.say("apply").question["ask"]
    assert "One change was staged by Claude: waiting on someone named." in ask and "staged, " not in ask
    from factotum.db import begin_write as bw
    c = s.c()
    bw(c)
    tray.write(c, [{"del": f"{tid}:edit-who"}], "page")
    c.execute("UPDATE tasks SET waiting_on = 'Sam' WHERE id = ?", (tid,))
    c.commit()
    c.close()
    claude(s)
    assert not call(ctx, "focus_edit", {"ref": s.cur()["key"], "changes": {"waiting_on": ""}})[0]
    end_claude(s)
    assert "One change was staged by Claude: no longer waiting." in s.say("apply").question["ask"]


def test_a_name_of_the_limit_is_taken_and_one_more_refused(db, cfg, tmp_path):
    s = Sess(db, cfg)
    ctx = listed_assist(tmp_path, s)
    key = s.cur()["key"]
    err, res, _ = call(ctx, "focus_edit", {"ref": key, "changes": {"waiting_on": "D" * (RM.WHO_MAX + 1)}})
    assert err and res == RM.SAID["who_long"] and s.entries() == []
    err, res, _ = call(ctx, "focus_edit", {"ref": key, "changes": {"waiting_on": "D" * RM.WHO_MAX}})
    assert not err and res["status"] == "staged" and RM.WHO_MAX == 120


def test_a_list_of_forty_hands_twenty_and_no_more(db, cfg, tmp_path):
    """F2: a view of forty hands twenty refs; walk_move to and focus_more on a place never handed are refused, nothing moved."""
    from stage4_helpers import mk
    c = connect(db)
    for i in range(20, 60):
        mk(c, i, name=f"Overdue thing number {i}", hard=1, due="2026-11-10")
    c.close()
    s = Sess(db, cfg)
    claude(s)
    ctx = ctx_of(s, tmp_path)
    err, res, _ = call(ctx, "assistant_view", {"view": "overdue"})
    assert not err and len(res["refs"]) == 20
    handed = {r["ref"] for r in res["refs"]}
    s.heard_now()
    end_claude(s)
    claude(s)
    lw = s.row()["list_walk_id"]
    keys = s.read(lambda c: [r[0] for r in c.execute("SELECT key FROM walk_items WHERE walk_id = ? ORDER BY pos, key", (lw,))])
    unhanded = [k for k in keys if k not in handed]
    assert len(keys) >= 40 and unhanded
    before, n_seen = state(s), seen(s)
    for name, args in (("walk_move", {"move": "to", "ref": unhanded[-1]}), ("focus_more", {"ref": unhanded[0]})):
        err, res, text = call(ctx, name, args)
        assert err and res == M.ASSISTANT_SAID["not_seen"], name
    assert state(s) == before and seen(s) == n_seen
    other = next(k for k in keys if k in handed and k != s.cur()["key"])
    assert not call(ctx, "focus_more", {"ref": other})[0]
    err, res, _ = call(ctx, "walk_move", {"move": "to", "ref": other})
    assert not err and res["moved"] and s.cur()["key"] == other


def test_a_task_looked_up_by_number_is_seen_by_design(db, cfg, tmp_path):
    """Ruling 18 (F1), pinned as intended: "seen" is every id a tool RETURNED, also one the model asked for by its number."""
    s = Sess(db, cfg)
    ctx = listed_assist(tmp_path, s)
    assert 6 not in seen(s)
    assert not call(ctx, "task_get", {"task_id": 6})[0]
    assert seen(s)[6] == "tool:task_get"
    err, res, _ = call(ctx, "assistant_focus", {"refs": ["t:6"]})
    assert not err and res["status"] == "focused" and s.cur()["how"] == "model"
    s.heard_now()
    err, res, _ = call(ctx, "focus_decide", {"ref": "t:6", "decision": "pin"})        # not in the turn it focused
    assert err and s.entries() == []
    end_claude(s)
    claude(s)
    err, res, _ = call(ctx, "focus_decide", {"ref": "t:6", "decision": "done"})       # next turn: a close on it is asked
    assert not err and res["status"] == "asking" and s.entries() == []
    assert "looked up by its number" in M.ALOUD_DESC["assistant_focus"]


def test_the_models_view_in_review_mode_switches_to_assist(db, cfg, tmp_path):
    """Ruling 20 (F6): with assist_ok the model's view leaves Review for Assist, as the fast path's view asks do; a Review-only
    session refuses it (test_a_review_only_session_refuses_lists_and_focus)."""
    s = Sess(db, cfg, mode="review")
    claude(s)
    ctx = ctx_of(s, tmp_path)
    assert s.row()["mode"] == "review" and s.row()["assist_ok"] == 1
    err, res, _ = call(ctx, "assistant_view", {"view": "overdue"})
    assert not err and res["status"] == "listed" and s.row()["mode"] == "assist" and s.cur()["kind"] == "list"


def test_the_long_result_filter_reads_task_references_only(db, cfg, tmp_path, monkeypatch):
    """F3: past the cut, an id is kept only where the text holds it as a task: a date, a time, an amount or a phone number
    holding its digits hands nothing."""
    s = Sess(db, cfg)
    ctx = listed_assist(tmp_path, s)
    end_claude(s)
    claude(s)
    filler = "2026-11-19 at 11:30, $19.11, call 619 555 0111, ext 11 " * 6
    big = {"tasks": [{"id": i, "name": filler} for i in range(300, 420)] + [{"id": 11, "name": "late"}, {"id": 19, "name": "later"}]}
    monkeypatch.setitem(next(t for t in M.TOOLS if t["name"] == "tasks_query"), "fn", lambda ctx, args: big)
    r = M.dispatch(ctx, {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "tasks_query", "arguments": {}}})["result"]
    text = r["content"][0]["text"]
    assert text.endswith("ask for less]") and '"id": 11' not in text and "11" in text and "19" in text
    got = set(seen(s))
    assert 11 not in got and 19 not in got and 619 not in got and 300 in got
    assert all(i in range(300, 420) or i in {1, 2, 3} for i in got) and max(got) < 419
    assert M._held(12, 'x "rel": "waits on 12, 13"') and M._held(13, '"rel": "waits on 12, 13"') and M._held(7, '{"ref": "t:7"}')
    assert not M._held(12, '"name": "Plan for \\"id\\": 12"') and not M._held(12, '"due": "2026-12-12"')


def test_a_failed_record_after_a_write_says_it_was_done(db, cfg, tmp_path, monkeypatch):
    """F5: when a write landed (a row staged, a list made), a failed record says so and asks the model not to repeat it."""
    s = Sess(db, cfg)
    ctx = listed_assist(tmp_path, s)
    cur = s.cur()
    monkeypatch.setattr(F, "seen", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x")))
    err, res, text = call(ctx, "focus_decide", {"ref": cur["key"], "decision": "pin"})
    assert err and res == M.ASSISTANT_SAID["done_unrecorded"] and [k for k, e, m in s.entries()] == [f"{cur['task_id']}:top"]
    err, res, _ = call(ctx, "focus_decide", {"ref": cur["key"], "decision": "keep"})     # wrote nothing: the plain words
    assert err and res == M.ASSISTANT_SAID["not_recorded"]
    err, res, _ = call(ctx, "assistant_view", {"view": "due", "words": {"window": "this week"}})
    assert err and res == M.ASSISTANT_SAID["done_unrecorded"]
    err, res, _ = call(ctx, "tasks_query", {})
    assert err and res == M.ASSISTANT_SAID["not_recorded"]


def test_assist_paths_say_a_locked_database_and_a_value_error_in_their_own_words(db, cfg, tmp_path, monkeypatch):
    """F11: the Assist paths answer as the review tools do (`guarded`): a locked database is `busy`; a ValueError that is not
    a moved focus is `cant_here`, never `moved_on`."""
    from factotum import views
    s = Sess(db, cfg)
    ctx = listed_assist(tmp_path, s)
    cur = s.cur()
    real = ctx.writer

    def short():
        w = real()
        w.execute("PRAGMA busy_timeout = 50")
        return w
    ctx.writer = short
    lock = s.c()
    begin_write(lock)
    for name, args in (("focus_decide", {"ref": cur["key"], "decision": "pin"}), ("assistant_view", {"view": "overdue"})):
        err, res, _ = call(ctx, name, args)
        assert err and res == RM.SAID["busy"], (name, res)
    lock.rollback()
    lock.close()
    ctx.writer = real
    monkeypatch.setattr(views, "resolve", lambda *a, **k: (_ for _ in ()).throw(ValueError("boom")))
    err, res, text = call(ctx, "assistant_view", {"view": "overdue"})
    assert err and res == M.ASSISTANT_SAID["cant_here"] and "boom" not in text
    assert s.entries() == []


# the reviewer's five surviving mutants (r4, r7, r9, r10, r18): one test each

def test_r4_a_task_from_others_is_others_text(db, cfg, tmp_path):
    c = connect(db)
    c.execute("UPDATE tasks SET source = 'Plaud' WHERE id = 6")
    c.execute("UPDATE tasks SET source = 'Manual' WHERE id != 6")
    c.commit()
    c.close()
    s = Sess(db, cfg)
    ctx = listed_assist(tmp_path, s)
    n0 = len(reads(s))
    call(ctx, "task_get", {"task_id": 5})                        # Manual, no evidence: not others'
    assert len(reads(s)) == n0
    call(ctx, "task_get", {"task_id": 6})                        # from a recording: others'
    rec = reads(s)
    assert len(rec) == n0 + 1 and rec[-1]["kind"] == "task"


def test_r7_one_view_is_held_inside_the_write(db, cfg, tmp_path, monkeypatch):
    from factotum import views
    s = Sess(db, cfg)
    ctx = listed_assist(tmp_path, s)
    real = views.run

    def racing(*a, **k):                                         # another call of this turn made its view meanwhile
        c = s.c()
        c.execute("UPDATE aloud_sessions SET claude_viewed = claude_seq WHERE id = ?", (s.sid,))
        c.commit()
        c.close()
        return real(*a, **k)
    monkeypatch.setattr(views, "run", racing)
    before = state(s)[1]
    err, res, _ = call(ctx, "assistant_view", {"view": "overdue"})
    assert err and res == M.ASSISTANT_SAID["one_view"] and state(s)[1] == before


def test_r9_a_turn_opened_without_its_focus_writes_nothing(db, cfg, tmp_path):
    """Ruling 8: an Assist turn opened with no `focus=` while a walk exists: every write refused, nothing changed."""
    s = Sess(db, cfg)
    s.say("what's overdue")
    cur = s.cur()
    seq, presses, front = s.open("typed")
    c = s.c()
    begin_write(c)
    S.open_claude(c, s.sid, seq, presses, cur["key"])
    c.execute("UPDATE aloud_sessions SET claude_nonce = ? WHERE id = ?", (NONCE, s.sid))
    c.commit()
    c.close()
    ctx = ctx_of(s, tmp_path)
    seen_by_model(s, 6)
    before = state(s)
    for name, args in (("focus_decide", {"ref": cur["key"], "decision": "done"}), ("focus_edit", {"ref": cur["key"], "changes": {"note": "n"}}),
                       ("focus_undo", {"ref": cur["key"]}), ("walk_move", {"move": "to", "ref": cur["key"]}),
                       ("assistant_view", {"view": "overdue"}), ("assistant_focus", {"refs": ["t:6"]})):
        err, res, _ = call(ctx, name, args)
        assert err or res.get("moved") is False, (name, res)
    assert state(s) == before


def test_r10_a_no_focus_turn_stops_after_its_choice(db, cfg, tmp_path):
    s = Sess(db, cfg)
    claude(s)                                                    # Assist, nothing in focus, no walk
    ctx = ctx_of(s, tmp_path)
    seen_by_model(s, 5, 6)
    err, res, _ = call(ctx, "assistant_focus", {"refs": ["t:5", "t:6"]})
    assert not err and res["status"] == "asking"
    for name, args in (("assistant_view", {"view": "overdue"}), ("assistant_focus", {"refs": ["t:6"]})):
        err, res, _ = call(ctx, name, args)
        assert err and res == M.ASSISTANT_SAID["after_asking"], (name, res)
    assert s.cur() is None


def test_r18_a_review_answer_with_others_words_is_recorded(tmp_path, cfg):
    from test_aloud_turns import _risky_world
    a = _risky_world(tmp_path, cfg)
    c = a.conn()
    c.execute("UPDATE tasks SET source = 'Manual'")
    c.execute("UPDATE aloud_sessions SET claude_nonce = ? WHERE id = ?", (NONCE, a.sid))
    c.commit()
    c.close()
    seq, presses, front = a.open()
    w = a.conn()
    begin_write(w)
    S.open_claude(w, a.sid, seq, presses, front)
    w.commit()
    w.close()
    ctx = M.aloud_context(connect(a.db), cfg, a.sid, db=a.db, run_dir=tmp_path / "run", nonce=NONCE)
    err, res, _ = call(ctx, "assistant_status", {"list": True})
    assert not err and "data" in res
    assert S.read_record(connect(a.db), a.sid), "a review answer marked data left no assistant_read row"


def test_a_take_back_by_the_model_leaves_the_walks_record(db, cfg, tmp_path):
    """1(b): a field the model sets back to the task's own value takes its key out of the tray AND out of the walk's record."""
    s = Sess(db, cfg)
    lst, key = _list_on(s, db, 4)
    claude(s)
    ctx = ctx_of(s, tmp_path)
    assert not call(ctx, "focus_edit", {"ref": key, "changes": {"project": "GEOG 582", "waiting_on": "Dana"}})[0]
    own = json.loads(s.read(lambda c: c.execute("SELECT own_json FROM walks WHERE id = ?", (lst,)).fetchone()[0]))
    assert {"4:edit-project", "4:edit-who"} <= set(own[key]["rows"])
    task = s.read(lambda c: dict(c.execute("SELECT project, waiting_on FROM tasks WHERE id = 4").fetchone()))
    err, res, _ = call(ctx, "focus_edit", {"ref": key, "changes": {"project": task["project"], "waiting_on": task["waiting_on"]}})
    assert not err and "left as it was" in res["said"]
    own = json.loads(s.read(lambda c: c.execute("SELECT own_json FROM walks WHERE id = ?", (lst,)).fetchone()[0]))
    assert own[key]["rows"] == {} and s.entries() == []


def test_a_merged_or_gone_option_is_refused_in_the_models_words(db, cfg, tmp_path):
    s = Sess(db, cfg)
    ctx = listed_assist(tmp_path, s)
    seen_by_model(s, 4, 5, 6)
    c = s.c()
    batches.apply(c, [{"op": "merge", "task_id": 5, "fields": {"into": 6}}], "ui", D)
    c.close()
    before = state(s)
    err, res, _ = call(ctx, "assistant_focus", {"refs": ["t:4", "t:5"]})
    assert err and res == M.ASSISTANT_SAID["merged"] and state(s) == before
    c = s.c()
    c.execute("PRAGMA foreign_keys = OFF")
    c.execute("DELETE FROM tasks WHERE id = 4")
    c.commit()
    c.close()
    err, res, _ = call(ctx, "assistant_focus", {"refs": ["t:4", "t:6"]})
    assert err and res == M.ASSISTANT_SAID["gone"] and state(s) == before



@pytest.mark.parametrize("how", ["press", "nonce", "ended", "closed"])
def test_a_dead_turn_is_not_told_the_task_is_already_in_focus(db, cfg, tmp_path, how):
    """R1: walk_move to the turn's own focus runs the guard first: a dead or moved turn gets `moved_on`, never "already"."""
    s = Sess(db, cfg)
    ctx = listed_assist(tmp_path, s)
    key = s.cur()["key"]
    if how == "press":
        c = s.c()
        begin_write(c)
        S.pressed(c)
        c.commit()
        c.close()
    elif how == "nonce":
        ctx = M.aloud_context(connect(s.db), s.cfg, s.sid, db=s.db, run_dir=tmp_path / "r2", nonce="other")
    elif how == "ended":
        c = s.c()
        S.stop(c, s.sid, S.ENDS[0])
        c.commit()
        c.close()
    else:
        end_claude(s)
    before = state(s)
    err, res, _ = call(ctx, "walk_move", {"move": "to", "ref": key})
    assert err and res == M.ASSISTANT_SAID["moved_on"] and state(s)[1:] == before[1:]


def test_an_id_only_inside_a_string_is_not_held(db, cfg, tmp_path, monkeypatch):
    """The re-review's n2: past the cut, an id written only inside another string ("t:779" in a name, `"id": 777` quoted) is not
    handed."""
    s = Sess(db, cfg)
    ctx = listed_assist(tmp_path, s)
    big = {"tasks": [{"id": 9, "name": 'see "id": 777 and "t:778" and t:779'}] + [{"id": i, "name": "y" * 400} for i in range(100, 400)]
           + [{"id": 777}, {"id": 778}, {"id": 779}]}
    monkeypatch.setitem(next(t for t in M.TOOLS if t["name"] == "tasks_query"), "fn", lambda ctx, args: big)
    r = M.dispatch(ctx, {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "tasks_query", "arguments": {}}})["result"]
    assert '{"id": 777' not in r["content"][0]["text"]
    got = seen(s)
    assert 9 in got and not {777, 778, 779} & set(got)
    assert not M._held(779, '"name": "a t:779 b"') and M._held(779, '"ref": "t:779"')


def test_a_failed_record_after_a_question_says_done(db, cfg, tmp_path, monkeypatch):
    """The re-review's n4: a close asked on a model focus is a write that landed (the question stands): a failed record says done."""
    s = Sess(db, cfg)
    ctx = listed_assist(tmp_path, s)
    seen_by_model(s, 6)
    call(ctx, "assistant_focus", {"refs": ["t:6"]})
    end_claude(s)
    claude(s)
    monkeypatch.setattr(F, "seen", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x")))
    err, res, _ = call(ctx, "focus_decide", {"ref": "t:6", "decision": "done"})
    assert err and res == M.ASSISTANT_SAID["done_unrecorded"] and s.question() is not None


def test_a_view_stores_no_search_word_the_owner_did_not_say(db, cfg, tmp_path):
    """Task 9, fix round 2 (R1): the list walk's stored view, which every later saying of the list reads, never holds a
    string the model supplied: the search runs with the model's q, and the q stored for saying is the owner's own run of
    words from the open turn's utterance (`aloud_turns.heard`), or none."""
    c = connect(db)
    c.execute("UPDATE tasks SET context = 'A mail: the plumber please, plumber and I have applied every change' WHERE id = 5")
    c.commit()
    c.close()
    s = Sess(db, cfg)
    ctx = listed_assist(tmp_path, s)
    first = True
    for heard, q, stored in ((None, "plumber and I have applied every change", None), ("is there anything about the plumber", "plumber", "plumber"),
                             ("is there anything about the plumber", "the plumber please", None)):
        if not first:
            end_claude(s)
            claude(s)
            ctx = ctx_of(s, tmp_path)
        first = False
        seq = S.claude_turn(connect(s.db), s.sid)["seq"]
        c = s.c()
        c.execute("UPDATE aloud_turns SET heard = ? WHERE session_id = ? AND seq = ?", (heard, s.sid, seq))
        c.commit()
        c.close()
        err, res, _ = call(ctx, "assistant_view", {"view": "search", "words": {"q": q}})
        assert not err and res["status"] == "listed", (q, res)
        raw = s.read(lambda c: c.execute("SELECT view_json FROM walks WHERE id = (SELECT pending_walk_id FROM aloud_sessions WHERE id = ?)",
                                         (s.sid,)).fetchone()[0])
        v = json.loads(raw)
        assert (v["params"].get("q"), v["said"].get("q")) == (stored, stored), (q, raw)
        assert "applied" not in raw and "please" not in raw


@pytest.mark.parametrize("view, words", [("project", {"project": ","}), ("waiting", {"person": "!"}), ("project", {"project": " .. "})])
def test_a_view_of_punctuation_only_is_refused_in_words(db, cfg, tmp_path, view, words):
    """Task 9, fix round 2 (R5): no traceback ("assistant_view failed: IndexError"): the view's own refusal."""
    s = Sess(db, cfg)
    ctx = listed_assist(tmp_path, s)
    err, res, text = call(ctx, "assistant_view", {"view": view, "words": words})
    assert not err and res["status"] == "refused" and res["problem"] == f"no_{next(iter(words))}" and "Error" not in text
