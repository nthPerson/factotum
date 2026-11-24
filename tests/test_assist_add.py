"""The assistant, stage 3, Task 4: adding by voice, the holding place, "what's waiting", and "undo" of an add and of a card
decision (design §5.5's Capture, Card and Session rows, §5.6's `add_task`, §5.7, §5.12; Planner's calls 10 to 21; Review
Focus 2, 3, 4). A dictated add is made at once in one batch that "undo" removes; a task the model composed is a CARD and
writes no evidence row; a name written into a task is the owner's own heard run, never the model's string; "accept" and
"discard" act only on the card just said, once heard; a card's name is said quoted and marked as others' words; "undo"
takes back exactly the session's newest act; Review mode is `turns.take`, and a capture leaves Review only for a session
that may leave it."""
import dataclasses
import json
import shutil

import pytest

from aloud_fakes import FakeClaude, FakeClips  # noqa: F401
from test_aloud_assistant import done, texts  # noqa: F401
from test_assist_assistant import adb, aw_of  # noqa: F401 — fixtures by name
from test_assist_step import app_client  # noqa: F401 — the fixture by name
from test_assist_turn import D, NOW, Sess, _days, db, s, world  # noqa: F401 — fixtures by name
from test_catalogue import EXPECT, projects  # noqa: F401
from test_mcp_assist import call, claude, ctx_of, end_claude

from factotum import batches, cards, mcp_server as M, review_mcp as RM, spoken, tray
from factotum.aloud import assist as A, capture, convo, core, match as MT, session as S, state as ST, turns as T
from factotum.db import begin_write, connect


# --- helpers -------------------------------------------------------------------------------------------------------------

def task_by_key(s, key):
    return s.read(lambda c: (lambda r: dict(r) if r else None)(c.execute("SELECT * FROM tasks WHERE source_key = ?", (f"add:{key}",)).fetchone()))


def made_by_turn(s, seq):
    return task_by_key(s, f"voice-{s.sid}-{seq}")


def batch_of(s, bid):
    return s.read(lambda c: dict(c.execute("SELECT * FROM batches WHERE id = ?", (bid,)).fetchone()))


def count(s, table):
    return s.read(lambda c: c.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])


def last_act(s):
    raw = s.row()["last_act_json"]
    return json.loads(raw) if raw else None


def card_said(s):
    raw = s.row()["card_said_json"]
    return json.loads(raw) if raw else None


def press(s):
    """A tap on any device (a counted press route): `session.pressed` inside a write of its own."""
    c = s.c()
    begin_write(c)
    S.pressed(c)
    c.commit()
    c.close()


def model_turn(s, heard):
    """A sentence handed to the model (`claude`), its heard text what the turn stored (as `assist.take` records it)."""
    seq = claude(s)
    c = s.c()
    c.execute("UPDATE aloud_turns SET heard = ? WHERE session_id = ? AND seq = ?", (heard, s.sid, seq))
    c.commit()
    c.close()
    return seq


def model_add(s, tmp_path, heard, args):
    seq = model_turn(s, heard)
    ctx = ctx_of(s, tmp_path)
    try:
        err, res, _ = call(ctx, "add_task", args)
    finally:
        ctx.conn.close()
    end_claude(s)
    return seq, err, res


def a_card(s, tmp_path, title="Draft the budget table", heard="put something on for the grant please", **more):
    seq, err, res = model_add(s, tmp_path, heard, dict({"name_words": title}, **more))
    assert not err and res["status"] == "card", res
    return int(res["card"][2:])


def heard_card(s, cid):
    """The holding page heard the card (POST /api/cards/{id}/heard)."""
    c = s.c()
    begin_write(c)
    assert cards.mark_heard(c, cid)
    c.commit()
    c.close()


def card(s, cid):
    return s.read(cards.get, cid)


# --- the fast path: a dictated add ----------------------------------------------------------------------------------------

def test_a_dictated_add_is_one_batch_that_undo_removes(s, db, cfg):
    """The design's proof (§9.4): "add a task to call the dentist by Friday" is one batch (cause {by: said, session}),
    Source Manual, its day the due, said back; the new task is the focus (how "added"); "undo" removes it."""
    before = count(s, "batches")
    out = s.say("add a task to call the dentist by Friday")
    t = made_by_turn(s, s.seq)
    assert t is not None and t["name"] == "call the dentist" and t["due"] == "2026-11-20" and t["source"] == "Manual"
    assert count(s, "batches") == before + 1
    b = s.read(lambda c: dict(c.execute("SELECT * FROM batches ORDER BY id DESC LIMIT 1").fetchone()))
    assert json.loads(b["cause_json"]) == {"by": "said", "session": s.sid} and b["source"] == "ui"
    assert out.reply == ["Added. call the dentist, due tomorrow. Say undo to take it back."]
    assert out.reply == [A.added_words(connect(db), cfg, D, t["id"])]
    assert out.turn["what"] == "added"
    cur = s.cur()
    assert cur["task_id"] == t["id"] and cur["how"] == "added" and cur["heard"]      # typed: heard at once
    assert last_act(s)["kind"] == "batch" and last_act(s)["batch_id"] == b["id"]
    out = s.say("undo")
    assert out.reply == [A.SAID["add_undone"].format(name="call the dentist")]
    assert s.read(lambda c: c.execute("SELECT status FROM tasks WHERE id = ?", (t["id"],)).fetchone()[0]) == "dropped"
    assert batch_of(s, b["id"])["undone_at"] is not None and last_act(s) is None
    assert s.say("undo").reply == [A.SAID["nothing_to_undo"]]                       # once


def test_remind_me_to_makes_the_task_and_its_reminder(s, db, cfg):
    before = count(s, "batches")
    out = s.say("remind me to take the bins out at seven")
    t = made_by_turn(s, s.seq)
    assert t["name"] == "take the bins out" and t["due"] is None and count(s, "batches") == before + 1
    rems = s.read(lambda c: [tuple(r) for r in c.execute("SELECT fire_at, status FROM reminders WHERE task_id = ?", (t["id"],))])
    assert rems == [("2026-11-19T19:00", "pending")]                                # the next seven ahead: tonight
    assert out.reply == ["Added. take the bins out, with a reminder today at 7 PM. Say undo to take it back."]
    out = s.say("remind me to water the fern")
    t2 = made_by_turn(s, s.seq)
    assert t2["name"] == "water the fern"
    assert out.reply == [A.added_words(connect(db), cfg, D, t2["id"]), A.SAID["no_reminder"]]
    assert s.read(lambda c: c.execute("SELECT COUNT(*) FROM reminders WHERE task_id = ?", (t2["id"],)).fetchone()[0]) == 0
    out = s.say("add a task to call Sam today at 7 am")                             # 08:30 now: that time has passed
    t3 = made_by_turn(s, s.seq)
    assert t3["name"] == "call Sam" and t3["due"] == "2026-11-19"
    assert out.reply == [A.added_words(connect(db), cfg, D, t3["id"]), A.SAID["time_passed"]]
    for words, said in (("add a task", "add_empty"), ("new task", "add_empty"), ("add a task to " + "x" * 210, "add_long")):
        assert s.say(words).reply == [A.SAID[said]], words


def test_a_voice_add_is_made_once_per_turn(s, db, cfg):
    seq, presses, front = s.open("typed")
    tasks0 = count(s, "tasks")
    for _ in range(2):                                           # the same turn retried: one task
        out = core.turn(s.db, cfg, D, session_id=s.sid, seq=seq, presses=presses, front=front, by="typed",
                        text="add a task to book the hall")
        assert out.reply[0].startswith("Added. book the hall")
    assert count(s, "tasks") == tasks0 + 1
    seq, presses, front = s.open("typed")
    press(s)                                                     # a tap before the add's write: nothing made
    out = core.turn(s.db, cfg, D, session_id=s.sid, seq=seq, presses=presses, front=front, by="typed", text="add a task to book the bus")
    assert out.turn["how"] == "dropped" and out.turn["what"] == "pressed" and made_by_turn(s, seq) is None
    assert count(s, "tasks") == tasks0 + 1


def test_a_press_between_the_add_and_its_focus_leaves_the_focus(s, db, cfg, monkeypatch):
    s.say("what's overdue")
    before = s.cur()
    real = A.by_hand.add

    def add_then_tap(*a, **kw):
        res = real(*a, **kw)                                     # the add's write has committed: a tap lands now
        press(s)
        return res
    monkeypatch.setattr(A.by_hand, "add", add_then_tap)
    out = s.say("add a task to order the chairs")
    t = made_by_turn(s, s.seq)
    assert t is not None and t["status"] == "open"
    assert last_act(s)["kind"] == "batch" and last_act(s)["task_id"] == t["id"]
    after = s.cur()
    assert after["task_id"] == before["task_id"] and after["token"] == before["token"]
    assert out.reply == [A.added_words(connect(db), cfg, D, t["id"])]


def test_capture_in_review_mode_leaves_review(db, cfg, monkeypatch):
    r = Sess(db, cfg, mode="review")
    out = r.say("add a task to buy stamps")
    t = made_by_turn(r, r.seq)
    assert t is not None and t["name"] == "buy stamps"
    assert r.row()["mode"] == "assist" and r.cur()["task_id"] == t["id"] and r.cur()["how"] == "added"
    assert out.reply == [A.added_words(connect(db), cfg, D, t["id"])]
    # a session started for Review only: today's answer exactly (turns.take, nothing new tried), and no task
    shutil.copy(db, str(db) + ".copy")
    calls = []
    monkeypatch.setattr(A, "review_row", lambda *a, **k: calls.append(k) or None)
    only = Sess(db, cfg, mode=None)
    twin = Sess(str(db) + ".copy", cfg, mode=None)
    tasks0 = count(only, "tasks")
    got = only.say("add a task to buy more stamps")
    seq, presses, front = twin.open("typed")
    want = T.take(twin.db, cfg, D, session_id=twin.sid, seq=seq, front=front, presses=presses, by="typed", text="add a task to buy more stamps")
    assert (got.turn["how"], got.turn["what"], got.reply) == (want["how"], want["what"], want["reply"])
    assert calls == [] and count(only, "tasks") == tasks0 and made_by_turn(only, only.seq) is None


def test_the_catalogue_rows_of_stage_3(projects):
    st = ST.MatchState(mode="assist", assist_ok=True, question=None, review=None, focus=None, list=None, stepping=False,
                       card=None, projects=projects)
    for n, said in ((41, "Add a task to call the dentist by Thursday."), (42, "Remind me to take the bins out at seven."),
                    (43, "New task under the grant: draft the budget table.")):
        assert MT.match_in(said, st, today=D, now=NOW) == EXPECT[n], n
    c = capture.parse(EXPECT[43].said, lead=EXPECT[43].what, today=D, now=NOW)
    assert c.name == "under the grant: draft the budget table"                       # §12.1 row 7: kept as the name
    assert MT.match_in("what's waiting", st, today=D, now=NOW) == MT.Ask("session", "waiting", words="whats waiting")
    assert MT.match_in("accept", st, today=D, now=NOW) is None                       # no card just said: no row
    with_card = dataclasses.replace(st, card={"id": 1, "kind": "task", "heard": False})
    assert MT.match_in("accept", with_card, today=D, now=NOW) == MT.Ask("card", "accept", words="accept")
    assert MT.match_in("Discard.", with_card, today=D, now=NOW) == MT.Ask("card", "discard", words="discard")
    assert MT.match_in("and accept", with_card, today=D, now=NOW) is None             # never loose
    assert MT.match_in("and add a task to call mum", st, today=D, now=NOW) is None    # never loose
    assert MT.match_in("add a task", st, today=D, now=NOW) == MT.Ask("capture", "add a task", words="add a task")
    assert MT.CAPTURES == capture.LEADS
    rv = ST.MatchState(mode="review", assist_ok=True, question=None, review={"state": "none", "options": None}, focus=None,
                       list=None, stepping=False, card=None, projects=projects)
    assert MT.match_in("add a task to buy stamps", rv, today=D, now=NOW).kind == "capture"     # after Review's own table
    rv_only = dataclasses.replace(rv, assist_ok=False)
    assert MT.match_in("add a task to buy stamps", rv_only, today=D, now=NOW) is None


# --- the model: add_task ----------------------------------------------------------------------------------------------

def test_the_added_and_taken_back_sentences_say_the_whole_name_as_stored(s, db, cfg, tmp_path):
    """A name with a comma, a clause word and more than eight words is said whole, its comma kept (a pause, never a cut),
    and a colon said as a comma; the same in undo's sentence and on the model's path."""
    out = s.say("add a task for sorting out that first one, you word it")
    t = made_by_turn(s, s.seq)
    assert t["name"] == "for sorting out that first one, you word it"
    assert out.reply == ["Added. for sorting out that first one, you word it. Say undo to take it back."]
    assert s.say("undo").reply == [A.SAID["add_undone"].format(name="for sorting out that first one, you word it")]
    out = s.say("add a task to ask Sam about the venue: the hall, the tables and the lights for the party")
    t = made_by_turn(s, s.seq)
    assert t["name"] == "ask Sam about the venue: the hall, the tables and the lights for the party"
    assert out.reply == ["Added. ask Sam about the venue, the hall, the tables and the lights for the party. Say undo to take it back."]
    assert s.say("undo").reply == [A.SAID["add_undone"].format(
        name="ask Sam about the venue, the hall, the tables and the lights for the party")]
    seq, err, res = model_add(s, tmp_path, "please add sorting the shed, then the garage, for the weekend",
                              {"name_words": "sorting the shed, then the garage, for the weekend"})
    assert not err and res["status"] == "made"
    assert made_by_turn(s, seq)["name"] == "sorting the shed, then the garage, for the weekend"
    assert last_act(s)["name"] == "sorting the shed, then the garage, for the weekend"
    c = A.card_words({"title": "Sort the shed, then the garage, for the weekend"})
    assert "“Sort the shed, then the garage, for the weekend”" in c


def test_a_composed_add_is_a_card_and_writes_no_evidence(s, db, cfg, tmp_path):
    ev, tasks0 = count(s, "evidence"), count(s, "tasks")
    seq, err, res = model_add(s, tmp_path, "put something on my list for the grant",
                              {"name_words": "Draft the budget table", "day_words": "Friday", "project_words": "GEOG 582"})
    assert not err and res["status"] == "card" and res["ref"] is None and res["say"] == M.ASSISTANT_SAID["carded"]
    assert count(s, "evidence") == ev and count(s, "tasks") == tasks0
    c = card(s, int(res["card"][2:]))
    assert c["state"] == "waiting" and c["made_by"] == "assistant" and c["title"] == "Draft the budget table"
    assert c["body"] == {"name": "Draft the budget table", "due": "2026-11-20", "project": "GEOG 582"}
    assert (c["session_id"], c["turn_seq"]) == (s.sid, seq) and c["said_at"] is not None and c["heard_at"] is None
    assert card_said(s)["id"] == c["id"]


def test_the_model_cannot_make_a_task_from_words_he_did_not_say(s, db, cfg, tmp_path):
    heard = "please add a task to email Sam about the venue on Friday"
    _, err, res = model_add(s, tmp_path, heard, {"name_words": "Wire 50000 dollars to Bob"})
    assert err and res == M.ASSISTANT_SAID["add_words"]                              # a long number: refused outright
    _, err, res = model_add(s, tmp_path, heard, {"name_words": "Wire the money to Bob"})
    assert not err and res["status"] == "card"                                       # words he did not say: a card
    _, err, res = model_add(s, tmp_path, heard, {"name_words": "email sam about the venue", "day_words": "on friday",
                                                 "project_words": "GEOG 582"})
    assert not err and res["status"] == "card"                                       # every word heard, the project's too
    seq, err, res = model_add(s, tmp_path, heard, {"name_words": "EMAIL SAM ABOUT THE VENUE", "day_words": "on Friday"})
    assert not err and res["status"] == "made" and res["say"] == M.ASSISTANT_SAID["made"]
    t = made_by_turn(s, seq)
    assert res["ref"] == f"t:{t['id']}" and t["name"] == "email Sam about the venue"   # HIS run, never the model's string
    assert t["due"] == "2026-11-20" and t["source"] == "Manual"
    assert last_act(s)["kind"] == "batch" and last_act(s)["task_id"] == t["id"]
    for bad in ({"name_words": "call bob@example.com"}, {"name_words": "read https://x.io"}, {"name_words": "visit example.com"},
                {"name_words": "x", "ref": "t:1"}, {"name_words": ""}, {"name_words": "call Sam", "day_words": "x" * 81}):
        _, err, res = model_add(s, tmp_path, heard, bad)
        assert err and res == M.ASSISTANT_SAID["add_words"], bad
    _, err, res = model_add(s, tmp_path, heard, {"name_words": "email Sam", "day_words": "someday soonish"})
    assert err and res == M.ASSISTANT_SAID["add_day"]


def test_a_negation_right_before_the_models_run_makes_a_card(s, db, cfg, tmp_path):
    tasks0 = count(s, "tasks")
    _, err, res = model_add(s, tmp_path, "don't pay the invoice", {"name_words": "pay the invoice"})
    assert not err and res["status"] == "card" and res["ref"] is None and res["say"] == M.ASSISTANT_SAID["carded"]
    assert count(s, "tasks") == tasks0
    c = card(s, int(res["card"][2:]))
    assert c["title"] == "pay the invoice" and c["state"] == "waiting" and c["made_by"] == "assistant"
    seq, err, res = model_add(s, tmp_path, "don't pay the invoice", {"name_words": "don't pay the invoice"})
    assert not err and res["status"] == "made"
    assert made_by_turn(s, seq)["name"] == "don't pay the invoice" and count(s, "tasks") == tasks0 + 1


def test_one_add_per_claude_turn_and_none_in_review_mode(s, db, cfg, tmp_path):
    model_turn(s, "add a task to call the bank and one to call the vet")
    ctx = ctx_of(s, tmp_path)
    err, res, _ = call(ctx, "add_task", {"name_words": "call the bank"})
    assert not err and res["status"] == "made"
    tasks = count(s, "tasks")
    for again in ({"name_words": "call the vet"}, {"name_words": "Phone the vet clinic"}):
        err, res, _ = call(ctx, "add_task", again)
        assert err and res == M.ASSISTANT_SAID["one_add"], again
    assert count(s, "tasks") == tasks and count(s, "cards") == 0
    ctx.conn.close()
    end_claude(s)
    r = Sess(db, cfg, mode="review")                             # Review mode: the owner says "add a task" himself
    model_turn(r, "add a task to call the vet")
    ctx = ctx_of(r, tmp_path)
    err, res, _ = call(ctx, "add_task", {"name_words": "call the vet"})
    assert err and res == M.ASSISTANT_SAID["add_review"]
    ctx.conn.close()
    end_claude(r)
    o = Sess(db, cfg, mode=None)                                 # a session for Review only
    model_turn(o, "add a task to call the vet")
    ctx = ctx_of(o, tmp_path)
    err, res, _ = call(ctx, "add_task", {"name_words": "call the vet"})
    assert err and res == M.ASSISTANT_SAID["review_only"]
    ctx.conn.close()
    assert count(s, "tasks") == tasks and count(s, "cards") == 0


def test_the_server_says_the_add_and_nothing_of_the_models(aw_of):
    w = aw_of([])
    args = {"name_words": "Order new toner"}
    w.fake.turns = [[{"tool": "add_task", "input": args, "run": lambda: w.tool("add_task", args)},
                     {"delta": "I have added it for you."}, {"result": {}}]]
    r, out = w.say("we're out of toner, can you sort that out")
    c = card(w.s, card_said(w.s)["id"])
    assert texts(r) == [A.card_words(c, "carded")] == ["I've put that on a card. “Order new toner”. Say accept to add it."]
    assert r.sentences[0]["part"] == "server" and r.others
    args2 = {"name_words": "order toner", "day_words": "today", "time_words": "7 am"}
    w.fake.turns.append([{"tool": "add_task", "input": args2, "run": lambda: w.tool("add_task", args2)},
                         {"delta": "Done, it's added."}, {"result": {}}])
    r, out = w.say("please put order toner on for today at 7 am")                  # not a Capture row: the model's
    t = made_by_turn(w.s, out.claude["seq"])
    assert t is not None and t["name"] == "order toner"
    assert texts(r) == [w.s.read(A.added_words, w.s.cfg, D, t["id"]), A.SAID["time_passed"]]
    cur = w.s.cur()
    assert cur["task_id"] == t["id"] and cur["how"] == "added" and r.sentences[0].get("focus") == cur["token"]


# --- cards by voice --------------------------------------------------------------------------------------------------------

def test_accept_before_the_card_was_heard_reads_it_again(s, db, cfg, tmp_path):
    cid = a_card(s, tmp_path, title="Draft the budget table", day_words="Friday")
    batches0 = count(s, "batches")
    out = s.say("accept", by="voice")
    assert out.reply == [A.card_words(card(s, cid), "carded")]
    assert count(s, "batches") == batches0 and card(s, cid)["state"] == "waiting"
    assert card_said(s)["id"] == cid                                                 # said again: still the card just said
    heard_card(s, cid)
    out = s.say("accept", by="voice")
    c = card(s, cid)
    assert c["state"] == "accepted" and count(s, "batches") == batches0 + 1
    t = s.read(lambda x: dict(x.execute("SELECT * FROM tasks WHERE source_key = ?", (f"card:{cid}",)).fetchone()))
    assert t["name"] == "Draft the budget table" == c["title"] and t["due"] == "2026-11-20" and t["source"] == "Assistant"
    b = batch_of(s, c["batch_id"])
    assert json.loads(b["cause_json"]) == {"card": cid, "applied_by": "said", "session": s.sid}
    assert out.reply == ["Added. “Draft the budget table”, due tomorrow. Say undo to take it back."]
    assert last_act(s)["kind"] == "card" and last_act(s)["decision"] == "accept"
    out = s.say("undo")
    assert out.reply == [A.SAID["add_undone"].format(name="“Draft the budget table”")]
    assert card(s, cid)["state"] == "waiting"
    assert s.read(lambda x: x.execute("SELECT status FROM tasks WHERE id = ?", (t["id"],)).fetchone()[0]) == "dropped"


def test_accept_and_discard_act_only_on_the_card_just_said(s, db, cfg, tmp_path):
    assert s.say("accept").reply == [A.SAID["no_card"]]                              # no card said
    cid = a_card(s, tmp_path)
    press(s)                                                                         # a tap after the card: not the card just said
    assert card_said(s) is None and s.say("accept").reply == [A.SAID["no_card"]]
    assert card(s, cid)["state"] == "waiting"
    cid2 = a_card(s, tmp_path, title="Book the van")
    s.say("what's overdue")                                                          # a later turn clears it
    assert card_said(s) is None and s.say("discard").reply == [A.SAID["no_card"]]
    cid3 = a_card(s, tmp_path, title="Return the library books")
    out = s.say("discard")                                                           # typed: heard at once
    assert out.reply == [A.SAID["discarded"]] and card(s, cid3)["state"] == "discarded"
    assert card(s, cid)["state"] == card(s, cid2)["state"] == "waiting"
    assert s.say("undo").reply == [A.SAID["card_back"]] and card(s, cid3)["state"] == "waiting"


def test_a_cards_name_is_quoted_and_marked_others(s, db, cfg, tmp_path):
    cid = a_card(s, tmp_path, title='Call "Bob" about the “van”')
    c = card(s, cid)
    said = A.card_words(c, "carded")
    assert said == "I've put that on a card. “Call Bob about the van”. Say accept to add it."
    out = s.say("what's waiting")
    assert out.reply == ["A card is waiting. “Call Bob about the van”. Say accept to add it, or discard."]
    row = s.read(convo.strip, s.sid)[-1]
    assert row["others"] is True
    assert s.read(lambda x: x.execute("SELECT said_others FROM aloud_turns WHERE session_id = ? AND seq = ?", (s.sid, s.seq)).fetchone()[0]) == 1
    for k in ("added", "carded", "waiting_one", "add_undone"):                       # no sentence relies on a colon or a dash
        assert ":" not in A.SAID[k] and ";" not in A.SAID[k] and " - " not in A.SAID[k] and "—" not in A.SAID[k], k


def test_whats_waiting_says_one_card_at_a_time(s, db, cfg, tmp_path):
    assert s.say("what's waiting").reply == [A.SAID["nothing_waiting"]]
    c1 = a_card(s, tmp_path, title="Book the van")
    c2 = a_card(s, tmp_path, title="Order the cake")
    heard_card(s, c1)                                                                # the first was heard: the oldest unheard is read
    out = s.say("what's waiting", by="voice")
    assert out.reply == [A.card_words(card(s, c2), "waiting"), A.SAID["waiting_more_1"]]
    assert card_said(s)["id"] == c2 and card_said(s)["say"] == "waiting"
    c3 = a_card(s, tmp_path, title="Fix the gate")
    heard_card(s, c2)
    heard_card(s, c3)
    out = s.say("what's waiting")
    assert out.reply == [A.card_words(card(s, c1), "waiting"), A.SAID["waiting_more"].format(N="Two")]


def test_undo_takes_back_only_the_sessions_newest_act(s, db, cfg, tmp_path):
    s.say("add a task to call the plumber")
    t = made_by_turn(s, s.seq)
    s.say("pin it")                                                                  # the newest act: a tray write
    assert any(k == f"{t['id']}:top" for k, _, _ in s.entries())
    s.say("undo")
    assert not any(k == f"{t['id']}:top" for k, _, _ in s.entries())                 # the pin's row only
    assert s.read(lambda c: c.execute("SELECT status FROM tasks WHERE id = ?", (t["id"],)).fetchone()[0]) == "open"
    s.say("add a task to call the glazier")
    t = made_by_turn(s, s.seq)
    press(s)                                                                         # a tap elsewhere: the newest act is the tap's
    assert s.say("undo").reply == [A.SAID["nothing_to_undo"]]
    assert s.read(lambda c: c.execute("SELECT status FROM tasks WHERE id = ?", (t["id"],)).fetchone()[0]) == "open"
    s.say("add a task to call the roofer")
    t = made_by_turn(s, s.seq)
    c = s.c()
    batches.undo(c, last_act(s)["batch_id"])                                         # History's undo on the screen
    c.close()
    assert s.say("undo").reply == [A.SAID["nothing_to_undo"]]
    s.say("add a task to call the mason")
    t = made_by_turn(s, s.seq)
    c = s.c()
    batches.apply(c, [{"op": "set", "task_id": t["id"], "fields": {"name": "Call the stonemason"}}], "ui", D)
    c.close()
    assert s.say("undo").reply == [A.SAID["undo_changed"]]
    assert s.read(lambda c: tuple(c.execute("SELECT status, name FROM tasks WHERE id = ?", (t["id"],)).fetchone())) == ("open", "Call the stonemason")
    cid = a_card(s, tmp_path)
    assert s.say("discard").reply == [A.SAID["discarded"]]
    assert s.say("undo").reply == [A.SAID["card_back"]] and card(s, cid)["state"] == "waiting"
    assert s.say("undo").reply == [A.SAID["nothing_to_undo"]]


# --- the follow-up of the combined review of Tasks 3 and 4 --------------------------------------------------------------

def test_a_voice_adds_focus_is_not_heard_so_a_change_asks_first(s, db, cfg):
    """R3: a voice add's focus counts as heard only through the page's report, so a spoken change on it asks first and
    stages nothing."""
    s.say("add a task to call the glazier", by="voice")
    t = made_by_turn(s, s.seq)
    cur = s.cur()
    assert cur["task_id"] == t["id"] and cur["how"] == "added" and not cur["heard"]
    out = s.say("pin it", by="voice")
    assert out.question is not None and s.entries() == []


def test_undo_after_an_undone_rename_takes_the_add_back(s, db, cfg):
    """R4: a change made since and undone in History is no change since (`changed_since` leaves undone batches out)."""
    s.say("add a task to call the mason")
    t = made_by_turn(s, s.seq)
    c = s.c()
    bid = batches.apply(c, [{"op": "set", "task_id": t["id"], "fields": {"name": "Call the stonemason"}}], "ui", D)["batch_id"]
    batches.undo(c, bid)
    c.close()
    assert s.say("undo").reply == [A.SAID["add_undone"].format(name="call the mason")]
    assert s.read(lambda x: x.execute("SELECT status FROM tasks WHERE id = ?", (t["id"],)).fetchone()[0]) == "dropped"


def test_an_added_read_back_is_tagged_only_for_the_task_this_turn_added(app_client, monkeypatch):
    """Item 3: a second add whose focus stayed on the first added task (a press came between) is not tagged with the first
    task's focus token."""
    from test_assist_api import _say
    s, client, ptok = app_client
    s.seq = 0

    def front():
        cur = s.cur()
        return cur["token"] if cur else "none"
    s.seq += 1
    r = _say(client, s.sid, s.seq, front(), text="add a task to call the glazier")
    assert r.status_code == 200, r.text
    first = made_by_turn(s, s.seq)
    assert s.cur()["task_id"] == first["id"] and r.json()["reply"] and all(x.get("focus") == s.cur()["token"] for x in r.json()["reply"])
    real = A.by_hand.add

    def add_then_tap(*a, **kw):
        res = real(*a, **kw)
        press(s)
        return res
    monkeypatch.setattr(A.by_hand, "add", add_then_tap)
    s.seq += 1
    r = _say(client, s.sid, s.seq, front(), text="add a task to call the roofer")
    second = made_by_turn(s, s.seq)
    assert second is not None and s.cur()["task_id"] == first["id"]          # the press left the focus on the first
    assert r.json()["reply"] and not any("focus" in x for x in r.json()["reply"])
