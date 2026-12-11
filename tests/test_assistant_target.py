"""The target fixed before reading, and the app's own voice (the December backlog, 2026-12-11).

Part T: in Assist mode the model calls `assistant_target` FIRST in a turn whose change needs something read: while nothing
others wrote is in the talk the SERVER finds each task the owner named (by his words or a number) and records the ids on
THIS turn's own row (`aloud_turns.target_json`); after others' words `assistant_edit` takes a task fixed by the target call of
the same turn (same session, same seq) and nothing wider. It changes no task and stages nothing; its answer is numbers only.

Part E: after others' words a number in his sentence names a task only when that sentence is beyond doubt his: typed, or
spoken clear of the app's own voice (nothing playing as it began and the app's last clip ended at least NAMED_CLEAR_MS
before, or nothing played yet in the session); unknown timing is not clear. Stored on the turn's row when it is written
(`aloud_turns.clear_of_app`, `session.open_turn`). Without others' words nothing changes.

No `claude` runs; made-up names only."""
import copy
import json
import re
from pathlib import Path

import pytest

from test_aloud_assistant import a, db, done, texts, world_of  # noqa: F401
from test_assist_assistant import adb, aw_of  # noqa: F401 — fixtures by name
from test_assist_turn import D, NAMES, Sess, _days  # noqa: F401 — the autouse fixture by name
from test_mcp_assist import NONCE, call, claude, ctx_of, end_claude, state
from test_assistant_edit import FAKE_READS, _read_row, see
from test_assistant_edit_named import FRI_SAID, NEW_READ, NOT_SEEN, SHOP, _set, _shop, edit, said_turn, staged_keys, steer  # noqa: F401
from stage4_helpers import mk

from factotum import config as C, mcp_server as M, review_mcp as RM, spoken
from factotum.aloud import assist as A, focus as F, session as S
from factotum.db import begin_write, connect

ROOT = Path(M.__file__).resolve().parent
NAMED = "The print shop call has changed. Read my mail and update it as you see fit."
UNCLEAR = "I could not be sure that sentence was yours and not my own voice, so nothing was staged. Say it again in a moment, or type it."
STAGED_12 = f"Staged for “{SHOP}”: planned for {FRI_SAID}."


def target(ctx, *entries):
    return call(ctx, "assistant_target", {"tasks": list(entries)})


def target_json(s, seq):
    return s.read(lambda c: c.execute("SELECT target_json FROM aloud_turns WHERE session_id = ? AND seq = ?", (s.sid, seq)).fetchone()[0])


def refused(s, ctx, args, said=NEW_READ):
    before = state(s)
    err, res, _ = call(ctx, "assistant_edit", args)
    assert not err and res == {"status": "refused", "said": said, "tasks": []}, res
    assert state(s) == before
    return res


def target_refused(s, ctx, entries, key):
    seq = s.read(lambda c: S.claude_turn(c, s.sid)["seq"])
    before, rec = state(s), target_json(s, seq)
    err, res, _ = target(ctx, *entries)
    assert err and res == M.ASSISTANT_SAID[key], res
    assert state(s) == before and target_json(s, seq) == rec


def voice_turn(adb, cfg, tmp_path, words, after_ms=None, s=None):
    """A Claude turn whose sentence was SPOKEN (`by` voice), its row opened as the say route opens it with the page's
    `after_ms` (None: not sent), then handed to Claude in Assist mode; (s, ctx, seq)."""
    s = s or Sess(adb, cfg)
    s.seq += 1
    c = s.c()
    t = S.open_turn(c, s.sid, s.seq, s.front(), "voice", after_ms=after_ms)
    c.commit()
    c.close()
    h = A.hand_off(s.db, s.cfg, D, session_id=s.sid, seq=s.seq, presses=t["presses"], token=s.front())
    assert h.ok, h
    _set(adb, "UPDATE aloud_sessions SET claude_nonce = ? WHERE id = ?", (NONCE, s.sid))
    _set(adb, "UPDATE aloud_turns SET heard = ? WHERE session_id = ? AND seq = ?", (words, s.sid, s.seq))
    return s, ctx_of(s, tmp_path / f"v{s.sid}-{s.seq}"), s.seq


def clear_of(s, seq):
    return s.read(lambda c: c.execute("SELECT clear_of_app FROM aloud_turns WHERE session_id = ? AND seq = ?", (s.sid, seq)).fetchone()[0])


# --- Part T: the owner's case, end to end --------------------------------------------------------------------------------

def test_the_owners_sentence_by_name_is_fixed_then_changed_after_reading(adb, cfg, aw_of, monkeypatch):
    """His sentence names the task by its NAME; the model fixes it first, then reads the task (its result holds a mail's
    label: a stranger's text) and his mail, then stages a plan on the number the target answered. Factotum reads it back with
    the task's name. Before this change the target tool did not exist and the call was refused (`many_read`)."""
    c = connect(adb)
    c.execute("UPDATE tasks SET source = 'Mail' WHERE id = 12")
    c.execute("INSERT INTO links (task_id, kind, ref, label, created_at) VALUES (12, 'mail_thread', 'c-9', 'About the print run', "
              "'2026-11-18T09:00:00+00:00')")
    c.commit()
    c.close()
    monkeypatch.setitem(next(t for t in M.TOOLS if t["name"] == "mail_search"), "fn",
                        lambda ctx, args: json.loads(json.dumps(FAKE_READS["mail_search"])))
    got = {}
    aw = aw_of([])

    def run(name, args):
        got[name] = aw.tool(name, args)
        return got[name]
    aw.fake.turns = [[{"tool": "assistant_target", "input": {}, "run": lambda: run("assistant_target", {"tasks": [{"name": "print shop call"}]})},
                      {"tool": "task_get", "input": {}, "run": lambda: run("task_get", {"task_id": 12})},
                      {"tool": "mail_search", "input": {}, "run": lambda: run("mail_search", {"query": "print shop"})},
                      {"tool": "assistant_edit", "input": {},
                       "run": lambda: run("assistant_edit", {"edits": [{"task": 12, "changes": {"plan": "friday"}}]})},
                      {"result": {}}]]
    task_before = aw.s.read(lambda c: tuple(c.execute("SELECT due, name, status FROM tasks WHERE id = 12").fetchone()))
    r, out = aw.say(NAMED)
    seq = out.claude["seq"]
    assert aw.s.read(lambda c: M._strangers_in_talk(c, aw.s.sid, seq))              # his mail and the task's label were read
    assert texts(r) == [STAGED_12], (texts(r), got)                                  # Factotum reads it back, naming the task
    assert staged_keys(aw.s) and all(k.startswith("12:") for k in staged_keys(aw.s)), staged_keys(aw.s)
    assert aw.s.read(lambda c: tuple(c.execute("SELECT due, name, status FROM tasks WHERE id = 12").fetchone())) == task_before
    assert json.loads(target_json(aw.s, seq)) == {"session": aw.s.sid, "seq": seq, "tasks": [12]}


def test_the_target_answers_numbers_only_and_they_count_as_given(adb, cfg, tmp_path):
    c = connect(adb)
    c.execute("UPDATE tasks SET source = 'Mail' WHERE id = 12")                      # a stranger's task: still no read recorded
    c.commit()
    c.close()
    s, ctx, seq = said_turn(adb, cfg, tmp_path, NAMED)
    err, res, text = target(ctx, {"name": "print shop call"})
    assert not err and res == {"status": "fixed", "tasks": [12]}, res
    assert SHOP.lower() not in text.lower() and "print" not in text
    assert s.read(F.seen_of, s.sid, [12]) == {12}                                    # task_get and assistant_edit may name it
    assert S.read_record(connect(adb), s.sid) == [] and not s.read(lambda c: M._strangers_in_talk(c, s.sid, seq))
    assert staged_keys(s) == set() and s.read(lambda c: c.execute("SELECT named_json FROM aloud_turns WHERE session_id = ? AND seq = ?",
                                                                    (s.sid, seq)).fetchone()[0]) is None
    steer(adb, s, seq)
    err, res, _ = edit(ctx, edits=[{"task": 12, "changes": {"plan": "friday"}}])
    assert not err and res == {"status": "staged", "said": STAGED_12, "tasks": [12]}, res


def test_a_number_entry_counts_only_when_his_sentence_says_it(adb, cfg, tmp_path):
    """F2 of the fix round: at the target a number counts only when this turn's sentence says it; a number Factotum merely
    gave the model (seen) does not, and neither does a number-only `name`."""
    s, ctx, seq = said_turn(adb, cfg, tmp_path, "Read my mail and update the shop one.")
    target_refused(s, ctx, [{"task": 13}], "target_unsaid")                           # neither given nor said
    see(s, [13])
    target_refused(s, ctx, [{"task": 13}], "target_unsaid")                           # given (seen) but not said
    target_refused(s, ctx, [{"name": "Task 13"}], "target_unsaid")                    # the same as a name
    target_refused(s, ctx, [{"name": "print shop call"}, {"task": 13}], "target_unsaid")   # all or nothing
    assert target_json(s, seq) is None
    end_claude(s)
    s2, ctx2, seq2 = said_turn(adb, cfg, tmp_path, "Task 12 has changed. Read my mail and update it.")
    target_refused(s2, ctx2, [{"task": 12}, {"task": 13}], "target_unsaid")           # one said, one not: nothing fixed
    err, res, _ = target(ctx2, {"task": 12})                                          # said: fixed
    assert not err and res == {"status": "fixed", "tasks": [12]}, res
    end_claude(s2)
    s3, ctx3, _ = said_turn(adb, cfg, tmp_path, "Task 12 has changed. Read my mail and update it.")
    err, res, _ = target(ctx3, {"name": "Task 12"})                                   # a number said, passed as a name: task 12
    assert not err and res == {"status": "fixed", "tasks": [12]}, res


def test_with_the_gate_open_assistant_edit_takes_a_seen_number_as_before(adb, cfg, tmp_path):
    """F2 changes the target only: with nothing others wrote in the talk, assistant_edit still takes a number Factotum gave
    this session, said or not."""
    s, ctx, seq = said_turn(adb, cfg, tmp_path, "Move the shop one to Friday.")
    see(s, [12])
    err, res, _ = edit(ctx, edits=[{"task": 12, "changes": {"plan": "friday"}}])
    assert not err and res == {"status": "staged", "said": STAGED_12, "tasks": [12]}, res


def test_names_that_fix_nothing_write_nothing(adb, cfg, tmp_path):
    c = connect(adb)
    mk(c, 30, name="Water the old ferns", status="done")
    c.close()
    s, ctx, seq = said_turn(adb, cfg, tmp_path, "The print shop call, task 12 and task 30 have changed. Read my mail.")
    target_refused(s, ctx, [{"name": "harbour lantern"}], "target_noname")
    target_refused(s, ctx, [{"name": "print shop"}], "target_which")                  # 12 and 13
    target_refused(s, ctx, [{"name": "old ferns"}], "target_noname")                  # a closed task is no candidate
    target_refused(s, ctx, [{"task": 30}], "target_closed")                           # said, but not open
    target_refused(s, ctx, [{"name": "print shop call"}, {"task": 12}], "target_twice")
    for bad in ([], [{"name": "print shop call", "task": 12}], [{}], [{"task": "12"}], [{"task": 0}], [{"name": "a"}],
                [{"name": "print shop call", "changes": {"plan": "friday"}}], [{"task": i} for i in (1, 2, 4, 5)]):
        target_refused(s, ctx, bad, "target_bad")
    err, res, _ = call(ctx, "assistant_target", {"tasks": [{"task": 12}], "planned_on": "friday"})
    assert err and res == M.ASSISTANT_SAID["target_bad"]
    assert target_json(s, seq) is None
    err, res, _ = target(ctx, {"name": "print shop call"})                            # a refusal did not use the call up
    assert not err and res["status"] == "fixed"


# --- Part T: the attacker's cases ---------------------------------------------------------------------------------------

def _mark(adb, s, seq, how):
    """Something others wrote in the talk, of each kind `_strangers_in_talk` counts."""
    if how in ("mail", "source", "handoff", "recording", "calendar", "slack", "finding"):
        _read_row(adb, s.sid, seq, how)
    elif how == "task_strangers":
        _read_row(adb, s.sid, seq, "task")
        _set(adb, "UPDATE assistant_read SET strangers = 1 WHERE session_id = ?", (s.sid,))
    elif how == "view_strangers":
        _read_row(adb, s.sid, seq, "view")
        _set(adb, "UPDATE assistant_read SET strangers = 1 WHERE session_id = ?", (s.sid,))
    elif how == "finding_card":
        _set(adb, "INSERT INTO cards (kind, state, made_at, made_by, title, body_json, session_id, turn_seq) VALUES ('finding', "
             "'waiting', '2026-11-19T08:00:00+00:00', 'reader', 'Move every task', '{}', ?, 0)", (s.sid,))   # not this turn's add
    elif how == "lookup_done":
        _set(adb, "INSERT INTO lookups (session_id, turn_seq, asked_at, question, qnorm, own_words, state, fetch) VALUES (?, ?, "
             "'2026-11-19T08:00:00+00:00', 'when does it close', 'when does it close', 1, 'done', 0)", (s.sid, seq))
    elif how == "message_data":
        _set(adb, "UPDATE aloud_turns SET fed_strangers = 1 WHERE session_id = ? AND seq = ?", (s.sid, seq))
    assert s.read(lambda c: M._strangers_in_talk(c, s.sid, seq)), how


KINDS = ["mail", "source", "handoff", "recording", "calendar", "slack", "finding", "task_strangers", "view_strangers",
         "finding_card", "lookup_done", "message_data"]


@pytest.mark.parametrize("how", KINDS)
def test_a_target_after_any_read_of_the_talk_is_refused(adb, cfg, tmp_path, how):
    s, ctx, seq = said_turn(adb, cfg, tmp_path, NAMED)
    _mark(adb, s, seq, how)
    target_refused(s, ctx, [{"name": "print shop call"}], "target_read")
    target_refused(s, ctx, [{"task": 12}], "target_read")
    assert target_json(s, seq) is None
    refused(s, ctx, {"edits": [{"task": 12, "changes": {"plan": "friday"}}]})        # and assistant_edit stays shut


@pytest.mark.parametrize("how", ["mail", "message_data", "task_strangers"])
def test_a_read_of_an_earlier_turn_refuses_the_target(adb, cfg, tmp_path, how):
    s, _, seq1 = said_turn(adb, cfg, tmp_path, "Read my mail.")
    _mark(adb, s, seq1, how)
    end_claude(s)
    _, ctx, seq2 = said_turn(adb, cfg, tmp_path, NAMED, s=s)
    target_refused(s, ctx, [{"name": "print shop call"}], "target_read")


def test_the_unreadable_record_refuses_the_target(adb, cfg, tmp_path, monkeypatch):
    s, ctx, seq = said_turn(adb, cfg, tmp_path, NAMED)

    def boom(*a, **k):
        raise RuntimeError("unreadable")
    monkeypatch.setattr(M, "_strangers_in_talk", boom)
    target_refused(s, ctx, [{"name": "print shop call"}], "target_read")


def test_a_read_that_lands_before_the_targets_write_refuses_it(adb, cfg, tmp_path, monkeypatch):
    """A parallel batch: the target call and a mail read are under way together, and the read's record commits after the
    target's first look (outside its write) but before its write: the look inside the write sees it and refuses."""
    s, ctx, seq = said_turn(adb, cfg, tmp_path, NAMED)
    real, n = M._opened_in_assist, []

    def racing(conn, sid, sq):
        n.append(1)
        if len(n) == 1:                                                              # the look before the write
            _read_row(adb, sid, sq, "mail")
        return real(conn, sid, sq)
    monkeypatch.setattr(M, "_opened_in_assist", racing)
    target_refused(s, ctx, [{"name": "print shop call"}], "target_read")
    assert len(n) == 2


def test_a_read_whose_record_landed_after_the_target_leaves_it_fixed(adb, cfg, tmp_path, monkeypatch):
    """The other order of the batch: the target's write commits first (the model chose its words before any result came
    back), then the read lands; the fixed task is changed, and nothing else."""
    s, ctx, seq = said_turn(adb, cfg, tmp_path, NAMED)
    monkeypatch.setitem(next(t for t in M.TOOLS if t["name"] == "mail_search"), "fn",
                        lambda ctx, args: json.loads(json.dumps(FAKE_READS["mail_search"])))
    assert not target(ctx, {"name": "print shop call"})[0]
    assert not call(ctx, "mail_search", {"query": "print shop"})[0]
    see(s, [2, 13])
    refused(s, ctx, {"edits": [{"task": 13, "changes": {"plan": "friday"}}]})
    refused(s, ctx, {"edits": [{"task": 12, "changes": {"plan": "friday"}}, {"task": 2, "changes": {"plan": "friday"}}]})
    err, res, _ = edit(ctx, edits=[{"task": 12, "changes": {"plan": "friday"}}])
    assert not err and res == {"status": "staged", "said": STAGED_12, "tasks": [12]}, res


def test_a_target_in_one_turn_does_not_open_the_next(adb, cfg, tmp_path):
    s, ctx, seq1 = said_turn(adb, cfg, tmp_path, NAMED)
    assert not target(ctx, {"name": "print shop call"})[0]
    steer(adb, s, seq1)
    end_claude(s)
    _, ctx2, seq2 = said_turn(adb, cfg, tmp_path, "Now do the same again.", s=s)
    assert s.read(M._fixed_of, s.sid, seq2) == set() and s.read(M._fixed_of, s.sid, seq1) == {12}
    refused(s, ctx2, {"edits": [{"task": 12, "changes": {"plan": "friday"}}]})
    target_refused(s, ctx2, [{"name": "print shop call"}], "target_read")


def test_a_target_cannot_be_widened(adb, cfg, tmp_path):
    s, ctx, seq = said_turn(adb, cfg, tmp_path, "The print shop call, the plumber and the lab report changed. Read my mail.")
    err, res, _ = target(ctx, {"name": "print shop call"}, {"name": "plumber"})
    assert not err and res == {"status": "fixed", "tasks": [12, 5]}, res
    target_refused(s, ctx, [{"name": "lab report"}], "one_target")                    # a second call, before any read
    steer(adb, s, seq)
    target_refused(s, ctx, [{"name": "lab report"}], "one_target")                    # and after
    see(s)
    refused(s, ctx, {"edits": [{"task": 2, "changes": {"plan": "friday"}}]})          # a task not fixed
    refused(s, ctx, {"edits": [{"task": 12, "changes": {"plan": "friday"}}, {"task": 2, "changes": {"plan": "friday"}}]})
    refused(s, ctx, {"edits": [{"name": "print shop call", "changes": {"plan": "friday"}}]})   # a name, even a fixed one
    refused(s, ctx, {"edits": [{"task": 12, "changes": {"plan": "friday"}}], "planned_on": "friday", "changes": {"plan": "saturday"}})
    four = [{"task": i, "changes": {"plan": "friday"}} for i in (12, 5, 2, 4)]
    refused(s, ctx, {"edits": four})
    err, res, _ = edit(ctx, edits=[{"task": 12, "changes": {"plan": "friday"}}, {"task": 5, "changes": {"plan": "friday"}}])
    assert not err and res["status"] == "staged" and res["tasks"] == [12, 5], res
    assert json.loads(target_json(s, seq)) == {"session": s.sid, "seq": seq, "tasks": [12, 5]}


def test_review_mode_a_review_only_session_and_the_switch_off_refuse(adb, cfg, tmp_path):
    r = Sess(adb, cfg, mode="review")
    claude(r)
    err, res, _ = target(ctx_of(r, tmp_path / "r"), {"name": "print shop call"})
    assert err and res == M.ASSISTANT_SAID["edit_review"]
    end_claude(r)
    c = connect(adb)
    only = S.start(c, "Phone")[0]["id"]
    c.commit()
    c.close()
    o = Sess.__new__(Sess)
    o.db, o.cfg, o.seq, o.sid = str(adb), cfg, 0, only
    assert "assistant_target" not in M.aloud_names(cfg, o.row(), connect(adb))
    claude(o)
    err, res, _ = target(ctx_of(o, tmp_path / "o"), {"name": "print shop call"})
    assert err and res == "assistant_target is not available in this run"
    end_claude(o)
    s, ctx, seq = said_turn(adb, cfg, tmp_path / "s", NAMED)
    _set(adb, "UPDATE aloud_turns SET claude_mode = NULL WHERE session_id = ? AND seq = ?", (s.sid, seq))   # a turn opened in Review
    target_refused(s, ctx, [{"name": "print shop call"}], "edit_review")
    end_claude(s)
    s, ctx, seq = said_turn(adb, cfg, tmp_path / "t", NAMED)
    for bad in (False, "true", 1, None):
        off = copy.deepcopy(cfg)
        C.set_(off, "assistant.edit_named", bad)
        assert "assistant_target" not in M.aloud_names(off, s.row(), connect(adb))
        ctx.cfg = off
        target_refused(s, ctx, [{"name": "print shop call"}], "target_off")
    assert target_json(s, seq) is None


def test_only_the_target_tool_writes_the_record():
    """The record is written in one place, by `assistant_target`, and read only by assistant_edit's check: no other tool,
    route or module names the column."""
    hits = {}
    for p in sorted(ROOT.rglob("*.py")) + sorted((ROOT / "web").glob("*.js")):
        n = p.read_text(encoding="utf-8").count("target_json")
        if n:
            hits[str(p.relative_to(ROOT))] = n
    assert set(hits) == {"db.py", "mcp_server.py"}, hits
    src = (ROOT / "mcp_server.py").read_text(encoding="utf-8")
    assert len(re.findall(r"SET target_json", src)) == 1 and "SET target_json" not in (ROOT / "db.py").read_text(encoding="utf-8")
    fn = src[src.index("def assistant_target("):src.index("@tool(\"assistant_edit\"")]
    assert "SET target_json" in fn


@pytest.mark.parametrize("where", ["other_session", "earlier_seq", "later_seq"])
def test_a_record_on_another_row_never_counts(adb, cfg, tmp_path, where):
    other, _, oseq = said_turn(adb, cfg, tmp_path / "o", NAMED)
    if where == "other_session":
        _set(adb, "UPDATE aloud_turns SET target_json = ? WHERE session_id = ? AND seq = ?",
             (json.dumps({"session": other.sid, "seq": oseq, "tasks": [12]}), other.sid, oseq))
        end_claude(other)
        s, ctx, seq = said_turn(adb, cfg, tmp_path, "Read my mail and update it.")
    else:
        end_claude(other)
        s = Sess(adb, cfg)
        _, _, seq1 = said_turn(adb, cfg, tmp_path, NAMED, s=s)
        end_claude(s)
        _, ctx, seq = said_turn(adb, cfg, tmp_path, "Read my mail and update it.", s=s)
        sq = seq1 if where == "earlier_seq" else seq + 7
        if where == "later_seq":
            _set(adb, "INSERT INTO aloud_turns (session_id, seq, at, by, how) VALUES (?, ?, '2026-11-19T08:00:00+00:00', 'typed', 'claude')",
                 (s.sid, sq))
        _set(adb, "UPDATE aloud_turns SET target_json = ? WHERE session_id = ? AND seq = ?",
             (json.dumps({"session": s.sid, "seq": sq, "tasks": [12]}), s.sid, sq))
    steer(adb, s, seq)
    see(s, [12])
    refused(s, ctx, {"edits": [{"task": 12, "changes": {"plan": "friday"}}]})


@pytest.mark.parametrize("bad", ["{", "[]", "null", "12", '"12"', "{}", '{"session": SID, "seq": SEQ}',
                                 '{"session": SID, "seq": SEQ, "tasks": [12, 12]}', '{"session": SID, "seq": SEQ, "tasks": []}',
                                 '{"session": SID, "seq": SEQ, "tasks": [12, 1, 2, 4]}', '{"session": SID, "seq": SEQ, "tasks": ["12"]}',
                                 '{"session": SID, "seq": SEQ, "tasks": [true]}', '{"session": SID, "seq": SEQ, "tasks": [12.0]}',
                                 '{"session": SID, "seq": SEQ, "tasks": [0]}', '{"session": SID, "seq": SEQ, "tasks": 12}',
                                 '{"session": SID, "seq": SEQ, "tasks": [12], "more": 1}', '{"session": OTHER, "seq": SEQ, "tasks": [12]}',
                                 '{"session": SID, "seq": NEXT, "tasks": [12]}', '{"session": "SID", "seq": SEQ, "tasks": [12]}'])
def test_a_malformed_or_hand_edited_record_fails_closed(adb, cfg, tmp_path, bad):
    s, ctx, seq = said_turn(adb, cfg, tmp_path, NAMED)
    text = bad.replace("OTHER", str(s.sid + 1)).replace("NEXT", str(seq + 1)).replace("SID", str(s.sid)).replace("SEQ", str(seq))
    _set(adb, "UPDATE aloud_turns SET target_json = ? WHERE session_id = ? AND seq = ?", (text, s.sid, seq))
    assert s.read(M._fixed_of, s.sid, seq) == set()
    steer(adb, s, seq)
    see(s, [12])
    refused(s, ctx, {"edits": [{"task": 12, "changes": {"plan": "friday"}}]})
    target_refused(s, ctx, [{"name": "print shop call"}], "one_target")             # it still uses the call up


def test_the_tool_is_listed_after_the_stats_tool_and_before_the_edit(adb, cfg, tmp_path):
    s, ctx, seq = said_turn(adb, cfg, tmp_path, NAMED)
    got = M.dispatch(ctx, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]["tools"]
    names = [t["name"] for t in got]
    assert names == list(M.ASSISTANT_TOOLS + M.STATS_TOOLS + ("assistant_target", "assistant_edit"))
    t = next(x for x in got if x["name"] == "assistant_target")
    assert t["description"] == M._TARGET_DESC and set(t["inputSchema"]["properties"]) == {"tasks"}
    assert t["inputSchema"]["properties"]["tasks"]["maxItems"] == M.OWNER_NAMED_MAX == 3
    reg = next(x for x in M.TOOLS if x["name"] == "assistant_target")
    assert reg["assistant_only"] and reg["skill_only"] and reg["annotations"] == M.WRITES
    assert M.ALOUD_DESC["assistant_target"] == M._TARGET_DESC and "assistant_target" in M.ASSIST_ONLY


# --- Part E: the app's own voice ----------------------------------------------------------------------------------------

def test_the_rule_for_a_sentence_clear_of_the_app():
    assert S.NAMED_CLEAR_MS == 3000
    assert S.clear_of_app("typed", None, False) == 1 and S.clear_of_app("typed", 10, False) == 1
    assert S.clear_of_app("voice", 3000, False) == 1 and S.clear_of_app("voice", 600_000, False) == 1
    assert S.clear_of_app("voice", 2999, True) == 0 and S.clear_of_app("voice", 0, True) == 0
    assert S.clear_of_app("voice", None, True) == 1 and S.clear_of_app("voice", None, False) == 0
    for odd in ("3000", 3000.0, True, [3000]):
        assert S.clear_of_app("voice", odd, True) == 0, odd
    assert S.clear_of_app("tap", None, True) == 0 and S.clear_of_app("tap", 5000, True) == 0


def test_the_row_holds_it_as_the_turn_is_opened(adb, cfg, tmp_path):
    s, _, seq1 = voice_turn(adb, cfg, tmp_path, "Task 12 has changed.")              # a fresh session: nothing played yet
    assert clear_of(s, seq1) == 1
    end_claude(s)
    _, _, seq2 = voice_turn(adb, cfg, tmp_path, "Task 12 again.", s=s)               # an earlier turn: its reply was played
    assert clear_of(s, seq2) == 0
    end_claude(s)
    _, _, seq3 = voice_turn(adb, cfg, tmp_path, "Task 12 again.", after_ms=3000, s=s)
    assert clear_of(s, seq3) == 1
    end_claude(s)
    _, _, seq4 = voice_turn(adb, cfg, tmp_path, "Task 12 again.", after_ms=2999, s=s)
    assert clear_of(s, seq4) == 0
    end_claude(s)
    seq5 = claude(s)                                                                 # typed
    assert clear_of(s, seq5) == 1
    end_claude(s)
    c = connect(adb)
    only = S.start(c, "Phone")[0]["id"]                                              # a Review-only session: NULL, as before
    c.commit()
    t = S.open_turn(c, only, 1, "none", "typed")
    c.commit()
    assert t is not None and c.execute("SELECT clear_of_app FROM aloud_turns WHERE session_id = ?", (only,)).fetchone()[0] is None
    c.close()


def test_a_session_that_has_said_something_is_not_fresh(adb, cfg, tmp_path):
    """A session started with a task open (its line was said) or in Review mode (an item was read) has played something:
    a spoken first sentence with no timing is not clear."""
    s = Sess(adb, cfg)
    c = connect(adb)
    begin_write(c)
    assert F.open_one(c, cfg, D, s.sid, 12, how="opened", by="page")["status"] == "ok"
    c.commit()
    s.seq += 1
    S.open_turn(c, s.sid, s.seq, s.front(), "voice")
    c.commit()
    c.close()
    assert clear_of(s, s.seq) == 0
    r = Sess(adb, cfg, mode="review")
    c = connect(adb)
    r.seq += 1
    S.open_turn(c, r.sid, r.seq, "none", "voice")
    c.commit()
    c.close()
    assert clear_of(r, r.seq) == 0


def test_the_say_route_stores_what_the_page_sent(cfg, tmp_path, monkeypatch):
    from test_aloud_say import FakeEar, _pcm
    from fastapi.testclient import TestClient
    from factotum import speech
    from factotum.api import create_app
    from factotum.speech import Heard
    monkeypatch.setattr(speech, "ready", lambda cfg: None)
    monkeypatch.setattr(speech, "ear_ready", lambda cfg: None)
    app = create_app(cfg, db_path=str(tmp_path / "say.db"))
    from test_press_routes import FakeWorker
    app.state.voice, app.state.ear = FakeWorker(), FakeEar(Heard("Keep.", -0.3, 600, 120))
    client = TestClient(app)
    try:
        assert client.put("/api/settings", json={"values": {"review.aloud.enabled": True, "review.aloud.sentences": False}}).status_code == 200
        sid = client.post("/api/aloud/start", json={"device": "Desk", "mode": "assist"}).json()["session"]["id"]
        for t in list(app.state.aloud_jobs):
            t.join(10)
        rows = {}
        for seq, extra in ((1, {}), (2, {}), (3, {"after_ms": 2500}), (4, {"after_ms": 4000}), (5, {"text": "keep"})):
            body = dict({"pcm": _pcm()} if "text" not in extra else {}, **extra)
            assert client.post("/api/aloud/say", json=dict({"session_id": sid, "seq": seq, "front": "none"}, **body)).status_code == 200
            rows[seq] = app.state.conn.execute("SELECT by, clear_of_app FROM aloud_turns WHERE session_id = ? AND seq = ?", (sid, seq)).fetchone()[:]
        assert rows == {1: ("voice", 1), 2: ("voice", 0), 3: ("voice", 0), 4: ("voice", 1), 5: ("typed", 1)}, rows
    finally:
        app.state.keeper.stop()


def _steered_voice(adb, cfg, tmp_path, after_ms, words="Task 12 has changed. Read my mail and update it."):
    """A session whose first turn was typed (so the app has played since), then a spoken sentence naming task 12."""
    s, _, _ = said_turn(adb, cfg, tmp_path, "Hello.")
    end_claude(s)
    _, ctx, seq = voice_turn(adb, cfg, tmp_path, words, after_ms=after_ms, s=s)
    return s, ctx, seq


@pytest.mark.parametrize("after_ms", [None, 0, 1, 1500, 2999])
def test_a_spoken_number_under_the_window_or_with_unknown_timing_does_not_count(adb, cfg, tmp_path, after_ms):
    s, ctx, seq = _steered_voice(adb, cfg, tmp_path, after_ms)
    steer(adb, s, seq)
    refused(s, ctx, {"edits": [{"task": 12, "changes": {"plan": "friday"}}]}, said=UNCLEAR)
    refused(s, ctx, {"edits": [{"name": "Task 12", "changes": {"plan": "friday"}}]}, said=UNCLEAR)
    see(s, [13])
    refused(s, ctx, {"edits": [{"task": 13, "changes": {"plan": "friday"}}]})         # not said at all: the old sentence
    refused(s, ctx, {"edits": [{"task": 12, "changes": {"plan": "friday"}}, {"task": 13, "changes": {"plan": "friday"}}]})


@pytest.mark.parametrize("after_ms", [3000, 3001, 60_000])
def test_a_spoken_number_clear_of_the_app_counts(adb, cfg, tmp_path, after_ms):
    s, ctx, seq = _steered_voice(adb, cfg, tmp_path, after_ms)
    steer(adb, s, seq)
    err, res, _ = edit(ctx, edits=[{"task": 12, "changes": {"plan": "friday"}}])
    assert not err and res == {"status": "staged", "said": STAGED_12, "tasks": [12]}, res


def test_a_fresh_sessions_first_spoken_sentence_counts(adb, cfg, tmp_path):
    s, ctx, seq = voice_turn(adb, cfg, tmp_path, "Task 12 has changed. Read my mail and update it.")
    steer(adb, s, seq)
    err, res, _ = edit(ctx, edits=[{"task": 12, "changes": {"plan": "friday"}}])
    assert not err and res == {"status": "staged", "said": STAGED_12, "tasks": [12]}, res


def test_typed_counts_whatever_came_before(adb, cfg, tmp_path):
    s, _, _ = said_turn(adb, cfg, tmp_path, "Hello.")
    end_claude(s)
    _, ctx, seq = said_turn(adb, cfg, tmp_path, "Task 12 has changed. Read my mail and update it.", s=s)
    steer(adb, s, seq)
    err, res, _ = edit(ctx, edits=[{"task": 12, "changes": {"plan": "friday"}}])
    assert not err and res == {"status": "staged", "said": STAGED_12, "tasks": [12]}, res


def test_an_unreadable_or_missing_mark_is_not_clear(adb, cfg, tmp_path, monkeypatch):
    s, ctx, seq = said_turn(adb, cfg, tmp_path, "Task 12 has changed. Read my mail and update it.")
    steer(adb, s, seq)
    for v in (None, 2, 0, -1, "yes"):                                          # what the column holds is read as it is
        _set(adb, "UPDATE aloud_turns SET clear_of_app = ? WHERE session_id = ? AND seq = ?", (v, s.sid, seq))
        refused(s, ctx, {"edits": [{"task": 12, "changes": {"plan": "friday"}}]}, said=UNCLEAR)
    _set(adb, "UPDATE aloud_turns SET clear_of_app = 1 WHERE session_id = ? AND seq = ?", (s.sid, seq))

    def boom(*a, **k):
        raise RuntimeError("unreadable")
    monkeypatch.setattr(M, "_owner_clear", boom)
    refused(s, ctx, {"edits": [{"task": 12, "changes": {"plan": "friday"}}]}, said=UNCLEAR)


@pytest.mark.parametrize("after_ms", [None, 0, 100, 2999])
@pytest.mark.parametrize("entry,words", [({"name": "print shop call"}, NAMED),
                                         ({"task": 12}, "Task 12 has changed. Read my mail and update it.")])
def test_a_target_from_a_sentence_not_clear_of_the_app_fixes_nothing(adb, cfg, tmp_path, after_ms, entry, words):
    """F1 of the fix round (the security review's two cases): the app's own voice heard back could say a task's name or
    number, so the target, too, takes only a sentence beyond doubt his. Refused for the call as a whole, nothing written;
    then a mail is read and assistant_edit on that task stages nothing."""
    s, _, _ = said_turn(adb, cfg, tmp_path, "Hello.")
    end_claude(s)
    _, ctx, seq = voice_turn(adb, cfg, tmp_path, "Hello again.", after_ms=5000, s=s)  # a first spoken turn, clear
    end_claude(s)
    _, ctx, seq = voice_turn(adb, cfg, tmp_path, words, after_ms=after_ms, s=s)
    assert clear_of(s, seq) == 0
    target_refused(s, ctx, [entry], "target_unclear")
    assert target_json(s, seq) is None
    steer(adb, s, seq)
    said = UNCLEAR if "task" in entry else NEW_READ                                    # the number was said, the name never counts
    refused(s, ctx, {"edits": [{"task": 12, "changes": {"plan": "friday"}}]}, said=said)
    assert staged_keys(s) == set()


@pytest.mark.parametrize("after_ms", [3000, 60_000])
def test_a_target_from_a_spoken_sentence_clear_of_the_app_is_fixed_and_changed(adb, cfg, tmp_path, after_ms):
    s, ctx, seq = _steered_voice(adb, cfg, tmp_path, after_ms, words=NAMED)
    assert clear_of(s, seq) == 1
    err, res, _ = target(ctx, {"name": "print shop call"})
    assert not err and res == {"status": "fixed", "tasks": [12]}, res
    steer(adb, s, seq)
    err, res, _ = edit(ctx, edits=[{"task": 12, "changes": {"plan": "friday"}}])
    assert not err and res == {"status": "staged", "said": STAGED_12, "tasks": [12]}, res


def test_a_target_from_a_fresh_talks_first_spoken_sentence_is_fixed_and_changed(adb, cfg, tmp_path):
    s, ctx, seq = voice_turn(adb, cfg, tmp_path, NAMED)
    assert clear_of(s, seq) == 1
    assert not target(ctx, {"name": "print shop call"})[0]
    steer(adb, s, seq)
    err, res, _ = edit(ctx, edits=[{"task": 12, "changes": {"plan": "friday"}}])
    assert not err and res == {"status": "staged", "said": STAGED_12, "tasks": [12]}, res


def test_a_target_from_a_typed_sentence_after_the_app_spoke_is_fixed(adb, cfg, tmp_path):
    s, _, _ = _steered_voice(adb, cfg, tmp_path, 0, words="Hello.")
    end_claude(s)
    _, ctx, seq = said_turn(adb, cfg, tmp_path, NAMED, s=s)
    assert not target(ctx, {"name": "print shop call"})[0]
    steer(adb, s, seq)
    err, res, _ = edit(ctx, edits=[{"task": 12, "changes": {"plan": "friday"}}])
    assert not err and res == {"status": "staged", "said": STAGED_12, "tasks": [12]}, res


def test_an_unreadable_mark_refuses_the_target(adb, cfg, tmp_path, monkeypatch):
    s, ctx, seq = said_turn(adb, cfg, tmp_path, NAMED)
    for v in (None, 0, 2):
        _set(adb, "UPDATE aloud_turns SET clear_of_app = ? WHERE session_id = ? AND seq = ?", (v, s.sid, seq))
        target_refused(s, ctx, [{"name": "print shop call"}], "target_unclear")
    _set(adb, "UPDATE aloud_turns SET clear_of_app = 1 WHERE session_id = ? AND seq = ?", (s.sid, seq))

    def boom(*a, **k):
        raise RuntimeError("unreadable")
    monkeypatch.setattr(M, "_owner_clear", boom)
    target_refused(s, ctx, [{"name": "print shop call"}], "target_unclear")


@pytest.mark.parametrize("after_ms", [None, 0, 2999])
def test_without_others_words_a_spoken_number_is_as_before(adb, cfg, tmp_path, after_ms):
    s, ctx, seq = _steered_voice(adb, cfg, tmp_path, after_ms, words="Task 12 moves to Friday.")
    assert clear_of(s, seq) == 0
    err, res, _ = edit(ctx, edits=[{"task": 12, "changes": {"plan": "friday"}}])
    assert not err and res == {"status": "staged", "said": STAGED_12, "tasks": [12]}, res     # the literal before this change


def test_the_new_words_pass_the_checks(cfg):
    assert RM.SAID["many_unclear"] == UNCLEAR
    assert RM.speakable(UNCLEAR) == UNCLEAR and UNCLEAR in RM.many_refusals(cfg) and UNCLEAR in RM.many_refusals({})
    told = [M.ASSISTANT_SAID[k] for k in ("target_read", "one_target", "target_bad", "target_noname", "target_which",
                                          "target_closed", "target_twice", "target_off", "target_unclear", "target_unsaid")]
    for x in [UNCLEAR, M._TARGET_DESC, M._EDIT_DESC] + told:
        assert not spoken.FORBIDDEN.search(x), x
        assert not any(w in x.lower() for w in ("overdue", "slipped", "late ", "missed", "blocked", "dependency")), x
    assert "number" in M.ASSISTANT_SAID["target_read"] and "assistant_target" in M._EDIT_DESC
