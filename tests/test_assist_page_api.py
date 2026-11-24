"""The assistant, stage 2B, Task 3: what the page reads from the server, made before the page (Planner's call 20). A say of a
session that may leave Review names its `mode`; a finished model reply of such a session carries `mode`, `focus`, `walk`
and `revs` read after the turn ended; the strip names its thread; a walk row says `changed`; the Chat routes list the
voice sessions' own threads apart from the owner's; and a typed turn that moves the focus drops an open Claude turn at
once (the eager drop). A session started with no mode (the deployed page's) sees none of it. The voice is a stand-in, the
model a FakeClaude: never a speech worker, never Claude."""
import json
import time

import pytest

from aloud_fakes import FakeClaude
from test_assist_api import (D, NAMES, REVIEW_SAY_KEYS, _cur, _days, _jobs, _row, _say, _start, _wait,  # noqa: F401 — fixtures by name
                             client)

from factotum import batches, chat, mcp_server as M, walk
from factotum.aloud import assistant as AS, session as S, turns as T
from factotum.db import begin_write, connect, now_iso

ASK = "tell me something about the weather tomorrow"         # no fast-path row takes it: a sentence for the model
REPLY_KEYS = {"seq", "sentences", "status", "done", "passed", "question", "tray", "pass"}
EXTRA = {"mode", "walk", "focus", "revs"}


def _front(client):
    c = connect(client.db)
    try:
        return T.front_seen(c, client.app.state.cfg, D)
    finally:
        c.close()


def _assistant(client, turns_):
    """Sentences on, and an Assistant over a FakeClaude in app.state.assistant."""
    assert client.put("/api/settings", json={"values": {"review.aloud.sentences": True}}).status_code == 200
    fake = FakeClaude(turns_)
    client.app.state.assistant = AS.Assistant(client.db, lambda: client.app.state.cfg, lambda: None, lambda: "af_test",
                                              popen_=fake, killpg_=fake.killpg)
    return fake


def _end(client, fake):
    client.app.state.assistant.end("closed", final=True)
    client.app.state.assistant = None
    _jobs(client)
    assert not fake.alive(), "a fake process was left running"


def _tool(client, tmp_path, sid, name, args):
    """A tool call as the aloud MCP server answers the newest process's child (the nonce on the row)."""
    nonce = _row(client, sid)["claude_nonce"]
    ctx = M.aloud_context(connect(client.db), client.app.state.cfg, sid, db=client.db, run_dir=tmp_path / "mcp-run", nonce=nonce)
    try:
        r = M.dispatch(ctx, {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}})["result"]
        return r["content"][0]["text"], r["isError"]
    finally:
        ctx.conn.close()


def _done(client, sid, seq):
    end = time.monotonic() + 20
    got = None
    while time.monotonic() < end:
        got = client.get("/api/aloud/reply", params={"session_id": sid, "seq": seq}).json()
        if got["done"]:
            return got
    raise AssertionError(f"the reply of turn {seq} did not end: {got}")


# --- mode on a say ----------------------------------------------------------------------------------------------------

def test_a_say_in_a_session_that_may_leave_review_names_its_mode(client):
    sid = _start(client, mode="review").json()["session"]["id"]
    out = _say(client, sid, 1, _front(client), text="keep").json()
    assert set(out) == REVIEW_SAY_KEYS | EXTRA and out["mode"] == "review" and out["turn"]["what"] == "keep"
    assert out["focus"] is None and out["pass"] is not None
    out = _say(client, sid, 2, _front(client), text="what's overdue").json()
    assert set(out) == REVIEW_SAY_KEYS | EXTRA and out["mode"] == "assist"
    assert out["focus"]["token"] == _cur(client, sid)["token"] and out["walk"]["kind"] == "list"
    client.post("/api/aloud/stop", json={"session_id": sid, "why": "stopped"})
    plain = _start(client).json()["session"]["id"]                   # the deployed page's start: no mode
    for i, words in enumerate(("keep", "what's overdue", "back"), start=1):
        got = _say(client, plain, i, _front(client), text=words).json()
        assert set(got) == REVIEW_SAY_KEYS and "mode" not in got, words


def test_a_dropped_say_names_its_mode_too(client):
    """A turn dropped before core (a retry of a seq) answers with the extras for such a session, `mode` among them."""
    a = _start(client, mode="assist").json()
    sid = a["session"]["id"]
    first = _say(client, sid, 1, "none", text="what's overdue").json()
    again = _say(client, sid, 1, first["focus"]["token"], text="what's overdue").json()
    assert again["turn"]["what"] == "old" and set(again) == REVIEW_SAY_KEYS | EXTRA and again["mode"] == "assist"


# --- a finished reply ---------------------------------------------------------------------------------------------------

def test_a_finished_reply_carries_the_mode_and_the_focus_for_assist_ok_only(client, tmp_path):
    fake = _assistant(client, [])
    try:
        a = _start(client, mode="assist", task_id=6).json()
        sid, tok0 = a["session"]["id"], a["focus"]["token"]
        seen = {}

        def view():
            seen["view"] = _tool(client, tmp_path, sid, "assistant_view", {"view": "overdue"})
            return seen["view"]
        fake.turns = [[{"tool": "assistant_view", "input": {"view": "overdue"}, "run": view}, {"result": {}}]]
        out = _say(client, sid, 1, tok0, text=ASK).json()
        assert out["claude"] == {"seq": 1} and out["mode"] == "assist"
        got = _done(client, sid, 1)
        assert not seen["view"][1], seen
        cur = _cur(client, sid)
        assert set(got) == REPLY_KEYS | EXTRA and got["mode"] == "assist"
        assert got["focus"]["token"] == cur["token"] != tok0                  # the token AFTER the turn: the page's next front
        assert got["walk"]["kind"] == "list" and set(got["revs"]) == {"strip", "walk", "focus", "cards"}
        flat = json.dumps(got)
        row = _row(client, sid)
        for secret in (row["claude_nonce"], row["page_token_hash"], a["page_token"]):
            assert not secret or secret not in flat                         # never the nonce or the page token
        mid = client.get("/api/aloud/reply", params={"session_id": sid, "seq": 99}).json()   # an unknown seq: done, with the extras
        assert mid["done"] and set(mid) == REPLY_KEYS | EXTRA
    finally:
        _end(client, fake)
    client.post("/api/aloud/stop", json={"session_id": sid, "why": "stopped"})
    _jobs(client)
    fake = _assistant(client, [[{"delta": "Fine."}, {"result": {}}]])
    try:
        plain = _start(client).json()["session"]["id"]                     # a Review-only session: today's keys
        out = _say(client, plain, 1, _front(client), text="what did her mail say about the budget").json()
        assert out["claude"] == {"seq": 1} and "mode" not in out
        got = _done(client, plain, 1)
        assert set(got) == REPLY_KEYS
        assert set(client.get("/api/aloud/reply", params={"session_id": plain, "seq": 99}).json()) == REPLY_KEYS
    finally:
        _end(client, fake)


def test_a_finished_replys_focus_is_read_after_the_turn_ended(client):
    """The extras are read once the turn has ended, never when the poll began: the focus moves late in the turn (as the
    model's `assistant_focus` moves it), after the poll that ends with `done` has started, and the done answer names the
    focus as it is after the move."""
    from factotum.aloud import focus as F
    fake = _assistant(client, [])
    try:
        a = _start(client, mode="assist", task_id=6).json()
        sid, tok0 = a["session"]["id"], a["focus"]["token"]

        def move():
            c = connect(client.db)
            try:
                begin_write(c)
                F.open_one(c, client.app.state.cfg, D, sid, 5, how="model", by="aloud")
                c.commit()
            finally:
                c.close()
        fake.turns = [[{"sleep": 1.0}, {"call": move}, {"result": {}}]]
        assert _say(client, sid, 1, tok0, text=ASK).json()["claude"] == {"seq": 1}
        got = _done(client, sid, 1)
        cur = _cur(client, sid)
        assert cur["task_id"] == 5 and got["focus"]["token"] == cur["token"] != tok0
    finally:
        _end(client, fake)


def test_a_reply_still_running_carries_no_extras(client):
    fake = _assistant(client, [[{"delta": "Let me look"}, {"hang": True}]])
    try:
        a = _start(client, mode="assist", task_id=6).json()
        sid = a["session"]["id"]
        assert _say(client, sid, 1, a["focus"]["token"], text=ASK).json()["claude"] == {"seq": 1}
        assert _wait(lambda: fake.lines and fake.procs)
        got = client.get("/api/aloud/reply", params={"session_id": sid, "seq": 1}).json()
        assert not got["done"] and set(got) == REPLY_KEYS
    finally:
        _end(client, fake)


# --- the strip, the walk ------------------------------------------------------------------------------------------------

def test_the_strip_names_its_thread(client):
    sid = _start(client, mode="assist").json()["session"]["id"]
    _say(client, sid, 1, "none", text="what's overdue")
    st = client.get("/api/assistant/strip").json()
    assert st["thread_id"] == _row(client, sid)["thread_id"] is not None
    c = connect(client.db)
    assert c.execute("SELECT origin FROM chat_threads WHERE id = ?", (st["thread_id"],)).fetchone()[0] == chat.SESSION_ORIGIN
    c.close()


def test_a_strip_before_the_first_turn_names_no_thread(client):
    _start(client, mode="assist")
    assert client.get("/api/assistant/strip").json()["thread_id"] is None


def test_walk_rows_say_changed_since(client):
    sid = _start(client, mode="assist").json()["session"]["id"]
    _say(client, sid, 1, "none", text="what's overdue")
    wk = client.get("/api/assistant/walk").json()
    rows0 = wk["working"]["rows"]
    assert rows0 and all(r["changed"] is False for r in rows0)
    c = connect(client.db)
    c.execute("UPDATE walks SET started_at = '2026-01-01T00:00:00+00:00' WHERE session_id = ?", (sid,))
    c.commit()
    target = rows0[1]["task_id"]
    batches.apply(c, [{"op": "set", "task_id": target, "fields": {"name": "Renamed elsewhere"}}], "ui", D)
    snap = walk.snapshot(c, client.app.state.cfg, D, wk["working"]["id"])
    c.close()
    got = {r["task_id"]: r["changed"] for r in client.get("/api/assistant/walk").json()["working"]["rows"]}
    assert got[target] is True and not any(v for k, v in got.items() if k != target)
    assert got == {it["task_id"]: it["changed"] for it in snap["items"]}       # the snapshot's, unchanged in meaning


# --- Chat ---------------------------------------------------------------------------------------------------------------

SESSION_THREAD_KEYS = {"id", "title", "created_at", "origin", "task_id", "card_id", "last_at", "n", "device", "started_at"}


def test_chat_lists_session_threads_apart_and_a_thread_says_its_origin(client):
    c = connect(client.db)
    own = [chat.new_thread(c, f"Own {i}") for i in range(35)]
    c.execute("UPDATE chat_threads SET created_at = '2026-01-01T00:00:00+00:00'")   # the sessions' threads are the newest
    c.commit()
    sids = []
    for i in range(12):
        cur = c.execute("INSERT INTO aloud_sessions (started_at, device, last_at, ended_at, end_why, mode, assist_ok, claude_nonce, "
                        "page_token_hash) VALUES (?, ?, ?, ?, 'stopped', 'assist', 1, 'nonce-secret', 'hash-secret')",
                        (f"2026-11-{10 + i:02d}T08:00:00+00:00", f"Phone {i}", now_iso(), now_iso()))
        sids.append(cur.lastrowid)
    c.commit()
    for sid in sids:
        begin_write(c)
        from factotum.aloud import convo
        convo.record(c, sid, 1, heard="hello", said="Hello.", by="typed", about=None, via="typed")
        c.commit()
    orphan = c.execute("INSERT INTO chat_threads (title, origin, created_at) VALUES ('Spoken session', 'assistant', '2020-01-01T00:00:00+00:00')").lastrowid
    c.commit()
    out = client.get("/api/chat/threads").json()
    assert set(out) == {"threads", "sessions"}
    assert out["threads"] == chat.threads(c) and len(out["threads"]) == 30
    assert {t["id"] for t in out["threads"]} <= set(own) and all(t["origin"] != chat.SESSION_ORIGIN for t in out["threads"])
    ses = out["sessions"]
    assert len(ses) == chat.SESSION_THREADS_SHOWN == 10 and all(set(t) == SESSION_THREAD_KEYS for t in ses)
    by_thread = {r["thread_id"]: r for r in (dict(x) for x in c.execute("SELECT id, thread_id, device, started_at FROM aloud_sessions"))}
    assert [t["id"] for t in ses] == [by_thread[t["id"]]["thread_id"] for t in ses]
    assert all(t["device"] == by_thread[t["id"]]["device"] and t["started_at"] == by_thread[t["id"]]["started_at"] for t in ses)
    assert "nonce-secret" not in json.dumps(ses) and "hash-secret" not in json.dumps(ses)
    assert orphan not in [t["id"] for t in ses]                         # the oldest: past the ten
    every = chat.session_threads(c, 50)
    lone = next(t for t in every if t["id"] == orphan)
    assert lone["device"] is None and lone["started_at"] is None        # no session names it: listed, with nothing of a session
    one = client.get(f"/api/chat/threads/{ses[0]['id']}").json()
    assert one["thread"]["origin"] == chat.SESSION_ORIGIN and all(isinstance(m["rejected"], list) for m in one["messages"])
    assert client.get(f"/api/chat/threads/{own[0]}").json()["thread"]["origin"] is None
    assert client.request("DELETE", f"/api/chat/threads/{ses[0]['id']}", json={}).status_code == 409
    assert client.post("/api/chat/turn", json={"thread_id": ses[0]["id"], "text": "hi"}).status_code == 409
    c.close()


# --- the eager drop -----------------------------------------------------------------------------------------------------

def _hanging(client, mode="assist", **start):
    """A session with an open Claude turn (seq 1) whose stand-in process hangs mid-turn: (sid, start answer, fake)."""
    fake = _assistant(client, [[{"delta": "Let me look"}, {"hang": True}]])
    a = _start(client, mode=mode, **start).json()
    sid = a["session"]["id"]
    front = a["focus"]["token"] if mode == "assist" else _front(client)
    out = _say(client, sid, 1, front, text=ASK).json()
    assert out["claude"] == {"seq": 1}, out
    assert _wait(lambda: fake.lines and fake.procs)
    return sid, a, fake


def _dropped_row(client):
    c = connect(client.db)
    try:
        r = c.execute("SELECT * FROM runs WHERE kind = 'aloud-turn' ORDER BY id DESC LIMIT 1").fetchone()
        return dict(r) if r else None
    finally:
        c.close()


def test_a_typed_turn_that_moves_the_focus_drops_the_open_claude_turn(client):
    sid, a, fake = _hanging(client, task_id=6)
    try:
        nonce = _row(client, sid)["claude_nonce"]
        r = client.app.state.assistant.reply(sid, 1)
        out = _say(client, sid, 2, a["focus"]["token"], text="what's overdue").json()
        assert out["claude"] is None and out["focus"]["token"] != a["focus"]["token"]
        _jobs(client)
        assert fake.procs[0].returncode is not None                         # the process went first
        assert S.claude_turn(client.app.state.conn, sid) is None            # then the turn on the row
        assert r.passed and r.done
        n = len(r.sentences)
        c = connect(client.db)
        begin_write(c)
        with pytest.raises(S.Dropped):                                      # what the stand-in's child would try now is refused
            S.assistant_guard(c, sid, front_bound=False, nonce=nonce)
        c.rollback()
        c.close()
        got = client.get("/api/aloud/reply", params={"session_id": sid, "seq": 1}).json()
        assert got["done"] and got["passed"] and len(r.sentences) == n      # nothing more is said
        assert _wait(lambda: _dropped_row(client) is not None)
        row = _dropped_row(client)
        assert str(row["error"]).startswith("killed: dropped") and row["cost_usd"] is None
        assert AS.counted_usd(row) == AS.UNKNOWN_TURN_USD                   # counted at the floor
    finally:
        _end(client, fake)


def test_a_typed_turn_that_moves_nothing_leaves_the_claude_turn(client):
    sid, a, fake = _hanging(client, task_id=6)
    try:
        out = _say(client, sid, 2, a["focus"]["token"], text="what's staged").json()
        assert out["claude"] is None and out["focus"]["token"] == a["focus"]["token"]
        _jobs(client)
        assert fake.procs[0].returncode is None and S.claude_turn(client.app.state.conn, sid)["seq"] == 1
    finally:
        _end(client, fake)


def _alive(client, fake, sid):
    _jobs(client)
    return fake.procs[0].returncode is None and (S.claude_turn(client.app.state.conn, sid) or {}).get("seq") == 1


def test_with_nothing_in_focus_a_turn_that_moves_nothing_leaves_the_claude_turn(client):
    """Fix round 1, I1: an Assist session with nothing in focus sends the front "none" and the focus after is None; that is
    no move, so "what's staged" (answered by the fast path) leaves the open Claude turn running."""
    fake = _assistant(client, [[{"delta": "Let me look"}, {"hang": True}]])
    try:
        sid = _start(client, mode="assist").json()["session"]["id"]
        assert _say(client, sid, 1, "none", text=ASK).json()["claude"] == {"seq": 1}
        assert _wait(lambda: fake.lines and fake.procs)
        out = _say(client, sid, 2, "none", text="what's staged").json()
        assert out["claude"] is None and out["turn"]["how"] == "matched" and out["focus"] is None
        assert _alive(client, fake, sid)
    finally:
        _end(client, fake)


@pytest.mark.parametrize("words", ["what's staged", "mm hmm", "uh"])
def test_a_say_after_the_claude_turn_moved_the_focus_leaves_that_turn(client, words):
    """Fix round 1, I1: the Claude turn moves the focus itself (as its `assistant_focus` does) and is still running; the page
    learns the new token only at `done`, so its next say carries the OLD front. That say (a fast-path answer, a
    back-channel, a filler dropped `moved`) moved nothing, and the turn that moved the focus runs on."""
    from factotum.aloud import focus as F
    fake = _assistant(client, [])
    try:
        a = _start(client, mode="assist", task_id=6).json()
        sid, tok0 = a["session"]["id"], a["focus"]["token"]

        def move():
            c = connect(client.db)
            try:
                begin_write(c)
                F.open_one(c, client.app.state.cfg, D, sid, 5, how="model", by="aloud")
                c.commit()
            finally:
                c.close()
        fake.turns = [[{"call": move}, {"delta": "Here is"}, {"hang": True}]]
        assert _say(client, sid, 1, tok0, text=ASK).json()["claude"] == {"seq": 1}
        assert _wait(lambda: fake.lines and fake.procs) and _wait(lambda: _cur(client, sid)["task_id"] == 5)
        out = _say(client, sid, 2, tok0, text=words).json()
        assert out["claude"] is None, out["turn"]
        assert _alive(client, fake, sid), (words, out["turn"])
    finally:
        _end(client, fake)


def test_a_review_mode_turn_never_drops_the_open_claude_turn(client):
    sid, a, fake = _hanging(client, mode="review")
    try:
        out = _say(client, sid, 2, _front(client), text="keep").json()
        assert out["claude"] is None and out["mode"] == "review" and out["turn"]["what"] == "keep"
        _jobs(client)
        assert fake.procs[0].returncode is None and S.claude_turn(client.app.state.conn, sid)["seq"] == 1
    finally:
        _end(client, fake)


def test_a_review_only_session_never_drops_the_open_claude_turn(client):
    """The eager drop is not even looked for in a session started with no mode (its statements are pinned by
    tests/test_assist_api.py::test_a_review_only_say_pays_only_for_the_session_thread); its turn runs on."""
    fake = _assistant(client, [[{"delta": "Let me look"}, {"hang": True}]])
    try:
        plain = _start(client).json()["session"]["id"]
        assert _say(client, plain, 1, _front(client), text="what did her mail say about the budget").json()["claude"] == {"seq": 1}
        assert _wait(lambda: fake.lines and fake.procs)
        out = _say(client, plain, 2, _front(client), text="keep").json()
        assert set(out) == REVIEW_SAY_KEYS and out["turn"]["what"] == "keep"
        _jobs(client)
        assert fake.procs[0].returncode is None and S.claude_turn(client.app.state.conn, plain)["seq"] == 1
    finally:
        _end(client, fake)


def test_a_sentence_handed_to_claude_is_never_dropped_by_its_own_say(client):
    """A fresh Assist session with nothing in focus: the page's front is "none" and the focus after the hand-off has no
    token, so they differ; the turn's own hand-off must still run (it is the newest turn, not an earlier one)."""
    fake = _assistant(client, [[{"delta": "Let me look"}, {"hang": True}]])
    try:
        sid = _start(client, mode="assist").json()["session"]["id"]
        out = _say(client, sid, 1, "none", text=ASK).json()
        if out["claude"] is None:
            pytest.skip("this session hands no sentence to the model with nothing in focus")
        assert _wait(lambda: fake.lines and fake.procs)
        _jobs(client)
        assert fake.procs[0].returncode is None and S.claude_turn(client.app.state.conn, sid)["seq"] == 1
    finally:
        _end(client, fake)


# --- fix round 1: the reviewer's surviving mutants -----------------------------------------------------------------------

def test_the_strip_names_only_a_session_thread(client):
    """M3 (m16): a session row naming a thread of another origin (a hand edit) gives the strip no `thread_id`."""
    sid = _start(client, mode="assist").json()["session"]["id"]
    _say(client, sid, 1, "none", text="what's overdue")
    c = connect(client.db)
    other = chat.new_thread(c, "Mine", origin="search")
    c.execute("UPDATE aloud_sessions SET thread_id = ? WHERE id = ?", (other, sid))
    c.commit()
    c.close()
    assert client.get("/api/assistant/strip").json()["thread_id"] is None


def test_sessions_lists_session_threads_only_whatever_is_newest(client):
    """M3 (m14): the owner's own threads NEWER than the session threads are never listed under `sessions`."""
    sid = _start(client, mode="assist").json()["session"]["id"]
    _say(client, sid, 1, "none", text="what's overdue")
    c = connect(client.db)
    c.execute("UPDATE chat_threads SET created_at = '2026-01-01T00:00:00+00:00'")
    c.execute("UPDATE chat_messages SET created_at = '2026-01-01T00:00:00+00:00'")
    c.commit()
    for i in range(3):
        chat.new_thread(c, f"Own {i}")
    c.close()
    ses = client.get("/api/chat/threads").json()["sessions"]
    assert ses and all(t["origin"] == chat.SESSION_ORIGIN for t in ses)
    assert [t["id"] for t in ses] == [_row(client, sid)["thread_id"]]


def test_a_review_only_finished_poll_reads_one_statement_on_one_connection(client, monkeypatch):
    """M1: the reply route's liveness read also gives `assist_ok` (the row `session._live_one` read), so a Review-only
    session's finished poll costs what it did before stage 2B: one connection, its three PRAGMAs and one SELECT."""
    from factotum import api as API
    fake = _assistant(client, [[{"delta": "Fine."}, {"result": {}}]])
    try:
        plain = _start(client).json()["session"]["id"]
        assert _say(client, plain, 1, _front(client), text="what did her mail say about the budget").json()["claude"] == {"seq": 1}
        r = client.app.state.assistant.reply(plain, 1)
        assert _wait(lambda: r.wait(0, 0.1)["done"])
        seen, conns = [], []
        real = API.connect

        def counted(*a, **k):
            c = real(*a, **k)
            conns.append(c)
            c.set_trace_callback(seen.append)
            return c
        monkeypatch.setattr(API, "connect", counted)
        got = client.get("/api/aloud/reply", params={"session_id": plain, "seq": 1}).json()
        monkeypatch.setattr(API, "connect", real)
        assert got["done"] and set(got) == REPLY_KEYS
        assert len(conns) == 1 and len(seen) == 1, seen                     # the SELECT (connect's PRAGMAs run before the trace)
    finally:
        _end(client, fake)


@pytest.mark.parametrize("words", ["uh", "mm hmm"])
def test_a_turn_that_did_nothing_never_drops_even_when_the_focus_moved_meanwhile(client, monkeypatch, words):
    """Fix round 1, I1: a turn answered dropped, noise or not understood did nothing, so it drops no Claude turn, even when
    the focus moved while it was taken (here the Claude turn's own move lands in the middle of the say)."""
    from factotum.aloud import core, focus as F
    fake = _assistant(client, [[{"delta": "Let me look"}, {"hang": True}]])
    try:
        a = _start(client, mode="assist", task_id=6).json()
        sid, tok0 = a["session"]["id"], a["focus"]["token"]
        assert _say(client, sid, 1, tok0, text=ASK).json()["claude"] == {"seq": 1}
        assert _wait(lambda: fake.lines and fake.procs)
        real = core.turn

        def turn_then_move(*x, **k):
            out = real(*x, **k)
            c = connect(client.db)
            try:
                begin_write(c)
                F.open_one(c, client.app.state.cfg, D, sid, 5, how="model", by="aloud")
                c.commit()
            finally:
                c.close()
            return out
        monkeypatch.setattr(core, "turn", turn_then_move)
        out = _say(client, sid, 2, tok0, text=words).json()
        assert out["turn"]["how"] in ("dropped", "noise", "not_understood") and out["focus"]["token"] != tok0, out["turn"]
        assert _alive(client, fake, sid), (words, out["turn"])
    finally:
        _end(client, fake)
