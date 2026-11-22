"""Review aloud, part 4, task 8: the routes of a sentence. `POST /api/aloud/say` hands a sentence (`turns.take` answered
`sentence`) to Claude: `turns.hand_off` opens the Claude turn on the session row and `app.state.assistant.begin` runs it on
a thread of its own, and the say answers at once with `claude: {seq}`; `GET /api/aloud/reply` is the long-poll the page
reads the reply from (reads only, no lock, no transaction, at most REPLY_WAIT_S a request); `say: "end"` is the ending's
clip; the assistant's process ends at a takeover, at a stop that leaves nothing live and at the app's shutdown; a GET
starts nothing. The assistant is an `Assistant` over tests/aloud_fakes.py's FakeClaude: never Claude."""
import threading
import time
from datetime import date

import pytest

from aloud_fakes import FakeClaude, FakeClips
from test_aloud_api import _free
from test_aloud_say import KEYS, FakeEar, _drain, _jobs, _reviews_day, _say, _turn, on, voices  # noqa: F401 — fixtures by name
from test_aloud_turns import D

from factotum import api, config as C, tray
from factotum.aloud import assistant as A, session as S, turns as T
from factotum.claude import runner
from factotum.db import begin_write, connect, get_settings, set_setting
from factotum.speech import Heard

SAY_KEYS = KEYS | {"claude"}
REPLY_KEYS = {"seq", "sentences", "status", "done", "passed", "question", "tray", "pass"}
WORDS = "what did her mail say"


def _db(client) -> str:
    return client.app.state.conn.execute("PRAGMA database_list").fetchone()[2]


@pytest.fixture
def sent(on, cfg):
    """`on`'s world with an Assistant over a FakeClaude in app.state.assistant: (client, sid, assistant, fake, clips)."""
    made = []

    def make(turns_=None, hard=False):
        client, sid, p = on(hard=hard)
        db = _db(client)

        def cfg_fn():
            c = connect(db)
            try:
                return C.effective(cfg, get_settings(c))
            finally:
                c.close()
        fake, clips = FakeClaude(turns_ or []), FakeClips()
        a = A.Assistant(db, cfg_fn, lambda: clips, lambda: "af_test", popen_=fake, killpg_=fake.killpg)
        client.app.state.assistant = a
        made.append((client, a, fake))
        return client, sid, a, fake, clips
    yield make
    for client, a, fake in made:
        a.end("test")
        _drain(client)
        assert not fake.alive(), "a fake process was left running"


def _poll(client, sid, seq, after=0):
    return client.get("/api/aloud/reply", params={"session_id": sid, "seq": seq, "after": after})


def _reply(client, sid, seq, timeout_s=15, had=0):
    """Every poll's answer until `done`, each read with `after` = the sentences had so far."""
    polls = []
    end = time.monotonic() + timeout_s
    while time.monotonic() < end:
        r = _poll(client, sid, seq, had)
        assert r.status_code == 200, r.text
        out = r.json()
        assert set(out) == REPLY_KEYS and out["seq"] == seq
        polls.append(out)
        had += len(out["sentences"])
        if out["done"]:
            return polls
    raise AssertionError("the reply did not end")


def _texts(polls):
    return [s["text"] for p in polls for s in p["sentences"]]


def _claude_seq(client, sid):
    c = connect(_db(client))
    try:
        return c.execute("SELECT claude_seq FROM aloud_sessions WHERE id = ?", (sid,)).fetchone()[0]
    finally:
        c.close()


def _question_of(client, key):
    from factotum import review_mcp as RM, review_pass as P
    c = connect(_db(client))
    try:
        return RM.speakable(((P.entry(c, client.app.state.cfg, D, key) or {}).get("spoken") or {}).get("question"))
    finally:
        c.close()


# --- the hand-off --------------------------------------------------------------------------------------------------

def test_a_sentence_is_handed_off(sent):
    client, sid, a, fake, clips = sent([[{"delta": "Her mail asks for Friday. "}, {"sleep": 0.3}, {"delta": "She needs the slides."},
                                         {"sleep": 0.3}, {"result": {}}]])
    r = _say(client, sid, 1, "t:1", text=WORDS)
    out = r.json()
    assert r.status_code == 200 and set(out) == SAY_KEYS and _free(client)
    assert out["turn"] == {"seq": 1, "how": "claude", "what": None, "heard": WORDS}
    assert out["reply"] == [] and out["question"] is None and out["claude"] == {"seq": 1}
    assert out["pass"]["cursor_key"] == "t:1" and out["tray"]["entries"] == []
    polls = _reply(client, sid, 1)
    assert _texts(polls) == ["Her mail asks for Friday.", "She needs the slides.", _question_of(client, "t:1")]
    assert polls[0]["sentences"] == [{"id": "c0", "part": "reply", "text": "Her mail asks for Friday."}]   # each as it comes
    assert len(polls) >= 3 and all(not p["done"] and p["tray"] is None and p["pass"] is None for p in polls[:-1])
    last = polls[-1]
    assert last["done"] and not last["passed"] and last["question"] is None and last["status"] is None
    assert last["tray"]["rev"] == tray.rev(client.app.state.conn) and last["pass"]["cursor_key"] == "t:1"
    assert [s["id"] for p in polls for s in p["sentences"]] == ["c0", "c1", "c2"] and clips.texts == _texts(polls)
    assert _turn(client, sid, 1)["how"] == "claude" and _claude_seq(client, sid) is None and _free(client)
    again = _poll(client, sid, 1, 3).json()                       # read again after the end: done, nothing new, at once
    assert again["done"] and again["sentences"] == [] and again["tray"] is not None


def test_every_other_say_answer_carries_claude_null(sent):
    client, sid, a, fake, clips = sent()
    out = _say(client, sid, 1, "t:1", text="keep").json()
    assert set(out) == SAY_KEYS and out["claude"] is None and out["turn"]["how"] == "matched"
    out = _say(client, sid, 1, "t:2", text="keep").json()      # an old seq: dropped
    assert set(out) == SAY_KEYS and out["claude"] is None and out["turn"]["what"] == "old"
    assert fake.procs == []


def test_the_say_route_does_not_wait_for_claude(sent):
    client, sid, a, fake, clips = sent([[{"sleep": 3}, {"delta": "Late answer."}, {"result": {}}]])
    t0 = time.monotonic()
    r = _say(client, sid, 1, "t:1", text=WORDS)
    assert r.status_code == 200 and time.monotonic() - t0 < 1 and r.json()["claude"] == {"seq": 1}
    assert _texts(_reply(client, sid, 1))[0] == "Late answer."


def test_sentences_off_is_stage_3(sent):
    client, sid, a, fake, clips = sent()
    assert client.put("/api/settings", json={"values": {"review.aloud.sentences": False}}).status_code == 200
    out = _say(client, sid, 1, "t:1", text=WORDS).json()
    assert set(out) == SAY_KEYS and out["claude"] is None
    assert out["turn"] == {"seq": 1, "how": "not_understood", "what": None, "heard": WORDS}
    assert " ".join(c["text"] for c in out["reply"]) == T.SAID["not_understood"].format(heard=WORDS, choices="done, keep, later, with a day, or drop")
    assert fake.procs == [] and a.reply(sid, 1) is None and _claude_seq(client, sid) is None
    assert client.get("/api/aloud").json()["sentences"] is False


def test_unavailable_is_said_once(sent):
    client, sid, a, fake, clips = sent()
    a._signed_out_at = time.monotonic()                          # a dead login a moment ago: why_not says no_claude
    out = _say(client, sid, 1, "t:1", text=WORDS).json()
    said = " ".join(c["text"] for c in out["reply"])
    stage3 = T.SAID["not_understood"].format(heard=WORDS, choices="done, keep, later, with a day, or drop")
    assert out["claude"] is None and out["turn"]["how"] == "not_understood" and said == stage3 + " " + A.SAID["no_claude"]
    out = _say(client, sid, 2, "t:1", text="and who sent it then").json()
    said = " ".join(c["text"] for c in out["reply"])
    assert out["claude"] is None and said.startswith("I heard “and who sent it then”") and "Claude" not in said
    assert fake.procs == [] and _claude_seq(client, sid) is None


def test_a_tap_passes_the_turn(sent):
    client, sid, a, fake, clips = sent([[{"delta": "First thing. "}, {"sleep": 0.8}, {"delta": "Second thing."}, {"sleep": 0.2}, {"result": {}}]])
    assert _say(client, sid, 1, "t:1", text=WORDS).json()["claude"] == {"seq": 1}
    first = _poll(client, sid, 1, 0).json()
    assert [s["text"] for s in first["sentences"]] == ["First thing."] and not first["passed"]
    assert client.post("/api/review/decide", json={"key": "t:1", "option": "keep"}).status_code == 200
    nxt = _poll(client, sid, 1, 1).json()
    assert nxt["passed"] is True and nxt["sentences"] == []
    polls = _reply(client, sid, 1, had=1)
    assert _texts(polls) == [] and polls[-1]["passed"] and polls[-1]["question"] is None and clips.texts == ["First thing."]


def test_the_reply_route_holds_nothing(sent):
    seen = {}
    holder = {}

    def inside():
        seen["in_transaction"] = holder["client"].app.state.conn.in_transaction
    client, sid, a, fake, clips = sent([[{"call": inside}, {"sleep": 2.5}, {"delta": "At last."}, {"result": {}}]])
    holder["client"] = client
    assert _say(client, sid, 1, "t:1", text=WORDS).json()["claude"] == {"seq": 1}
    got = {}

    def poll():
        got["r"] = _poll(client, sid, 1, 0)
    t = threading.Thread(target=poll)
    t.start()
    time.sleep(0.3)                                             # the poll is waiting on the Reply now
    assert t.is_alive() and _free(client)
    t0 = time.monotonic()
    r = client.post("/api/review/decide", json={"key": "t:2", "option": "keep"})
    assert r.status_code == 200 and time.monotonic() - t0 < 2
    t.join(12)
    assert not t.is_alive() and got["r"].status_code == 200 and seen["in_transaction"] is False
    _reply(client, sid, 1)


def test_the_reply_route_checks_its_query(sent):
    client, sid, a, fake, clips = sent()
    for q in ({"session_id": "abc", "seq": 1, "after": 0}, {"session_id": sid, "seq": 0, "after": 0},
              {"session_id": sid, "seq": 2 ** 31 + 1, "after": 0}, {"session_id": sid, "seq": 1, "after": -1},
              {"session_id": sid, "seq": 1, "after": api.REPLY_AFTER_MAX + 1}, {"session_id": sid, "seq": "1e3", "after": 0},
              {"seq": 1, "after": 0}, {"session_id": "<script>", "seq": 1}):
        r = client.get("/api/aloud/reply", params=q)
        assert r.status_code == 400 and r.json() == {"detail": api.REPLY_QUERY}, q
        assert "script" not in r.text and "abc" not in r.text
    unknown = _poll(client, sid, 7).json()
    assert unknown == {"seq": 7, "sentences": [], "status": None, "done": True, "passed": True, "question": None, "tray": None, "pass": None}
    assert client.get("/api/aloud/reply", params={"session_id": sid, "seq": 7}).status_code == 200      # `after` may be left out
    client.post("/api/aloud/stop", json={"session_id": sid, "why": "stopped"})
    r = _poll(client, sid, 7)
    assert r.status_code == 409 and r.json()["why"] == "stopped"
    assert _poll(client, sid + 1000, 7).json()["why"] == "unknown"


def test_the_final_question_is_three_keys(sent, monkeypatch):
    client, sid, a, fake, clips = sent()
    real = A.Reply.wait

    def wait(self, after, timeout_s):
        out = real(self, after, timeout_s)
        if out["done"]:
            out = dict(out, final=dict(out["final"] or {}, question={"seq": 1, "ask": "Mark it done?", "kind": "decide", "token": "tok", "args": {"x": 1}}))
        return out
    monkeypatch.setattr(A.Reply, "wait", wait)
    _say(client, sid, 1, "t:1", text=WORDS)
    last = _reply(client, sid, 1)[-1]
    assert last["question"] == {"seq": 1, "ask": "Mark it done?", "kind": "decide"}


# --- the open Claude turn and the next sentence (Ruling 16) -------------------------------------------------------

def test_a_sentence_while_claude_answers_is_busy_and_after_a_press_replaces_it(sent):
    client, sid, a, fake, clips = sent([[{"delta": "Still thinking. "}, {"hang": True}], [{"delta": "Fresh answer."}, {"result": {}}]])
    assert _say(client, sid, 1, "t:1", text=WORDS).json()["claude"] == {"seq": 1}
    assert [s["text"] for s in _poll(client, sid, 1, 0).json()["sentences"]] == ["Still thinking."]
    t0 = time.monotonic()
    out = _say(client, sid, 2, "t:1", text="and who sent it then").json()     # no press: he is waiting for that answer
    assert time.monotonic() - t0 < 1 and set(out) == SAY_KEYS and out["claude"] is None
    assert out["turn"]["how"] == "dropped" and out["turn"]["what"] == "busy"
    assert [c["text"] for c in out["reply"]] == [T.SAID["busy_claude"]] and out["question"] is None
    assert fake.procs[0].returncode is None and _claude_seq(client, sid) == 1
    assert client.post("/api/review/decide", json={"key": "t:1", "option": "keep"}).status_code == 200   # he pressed past it
    t0 = time.monotonic()
    out = _say(client, sid, 3, "t:2", text="what is this next one about").json()
    took = time.monotonic() - t0
    assert took < runner.KEPT_KILL_WAIT_S + runner.KEPT_JOIN_S + 1, took   # a kill and a reap, never the 60 s deadline
    assert out["turn"]["how"] == "claude" and out["claude"] == {"seq": 3} and _free(client)
    assert fake.procs[0].returncode is not None                 # the old process ended before the new turn opened
    old = _poll(client, sid, 1, 1).json()
    assert old["passed"] and old["done"] and old["sentences"] == []
    assert _texts(_reply(client, sid, 3))[0] == "Fresh answer." and len(fake.procs) == 2


def test_a_failing_begin_closes_the_claude_turn(sent, monkeypatch):
    client, sid, a, fake, clips = sent()

    def boom(**kw):
        raise RuntimeError("an internal thing at /home/somewhere")
    monkeypatch.setattr(a, "begin", boom)
    r = _say(client, sid, 1, "t:1", text=WORDS)
    assert r.status_code == 500 and r.json() == {"detail": api.SAY_FAILED} and "somewhere" not in r.text and WORDS not in r.text
    assert _claude_seq(client, sid) is None and _turn(client, sid, 1)["how"] == "failed" and _free(client)
    monkeypatch.undo()
    out = _say(client, sid, 2, "t:1", text="and who sent it then").json()    # never answered busy after it
    assert out["turn"]["how"] == "claude"
    _reply(client, sid, 2)


# --- the ending, the process's life, the GETs ------------------------------------------------------------------------

def test_the_ending_clip(sent):
    client, sid, a, fake, clips = sent()
    r = client.post("/api/aloud/speak", json={"session_id": sid, "say": "end"})
    assert r.status_code == 200
    out = r.json()
    assert [(c["part"], c["text"]) for c in out["clips"]] == [("said", T.SAID["end_nothing"])] and out["clips"][0]["id"]
    _say(client, sid, 1, "t:1", text="keep")
    texts = [c["text"] for c in client.post("/api/aloud/speak", json={"session_id": sid, "say": "end"}).json()["clips"]]
    assert texts == [T.ending(_db(client), client.app.state.cfg, D)]
    assert texts[0].startswith("That's everything.") and texts[0].endswith("Say apply to apply them, or stop to leave them for the screen.")
    assert S.question(client.app.state.conn, sid) is None and fake.procs == []
    assert client.post("/api/aloud/speak", json={"session_id": sid, "say": "ending"}).status_code == 400


def test_a_takeover_ends_the_process(sent):
    client, sid, a, fake, clips = sent()
    _say(client, sid, 1, "t:1", text=WORDS)
    _reply(client, sid, 1)
    assert len(fake.alive()) == 1                               # kept open for the session's next sentence
    first = fake.procs[0]
    took = client.post("/api/aloud/start", json={"device": "Phone"}).json()
    assert took["took_over"] and took["took_over"]["id"] == sid
    _jobs(client)
    assert first.returncode is not None and len(fake.alive()) == 1    # the first session's process ended; the new one's waits (stage 5: warm)
    sid2 = took["session"]["id"]
    _say(client, sid2, 1, "t:1", text=WORDS)
    _reply(client, sid2, 1)
    assert len(fake.alive()) == 1 and len(fake.procs) == 2          # the warm process answered: no start at the sentence
    assert client.post("/api/aloud/stop", json={"session_id": sid2, "why": "stopped"}).json() == {"ended": True}
    _jobs(client)
    assert fake.alive() == []
    sid3 = client.post("/api/aloud/start", json={"device": "Desk"}).json()["session"]["id"]
    _jobs(client)
    assert len(fake.alive()) == 1
    _say(client, sid3, 1, "t:1", text=WORDS)
    _reply(client, sid3, 1)
    assert len(fake.alive()) == 1
    for h in client.app.router.on_shutdown:                     # the service stops: the process goes with it
        h()
    assert fake.alive() == [] and len(fake.procs) == 3


def test_the_gets_start_nothing(sent):
    client, sid, a, fake, clips = sent()
    _jobs(client)
    jobs = list(client.app.state.aloud_jobs)
    got = client.get("/api/aloud").json()
    assert got["sentences"] is True and got["sentences_why"] is None
    assert _poll(client, sid, 1).json()["done"] is True
    assert fake.procs == [] and a.reply(sid, 1) is None and client.app.state.aloud_jobs == jobs
    c = client.app.state.conn
    set_setting(c, runner.UNAVAILABLE_KEY, {"day": date.today().isoformat(), "why": "signed_out", "logged": []})
    c.commit()
    assert client.get("/api/aloud").json()["sentences_why"] == A.SAID["why_signed_out"]
    set_setting(c, runner.UNAVAILABLE_KEY, {"day": date.today().isoformat(), "why": "missing", "logged": []})
    c.commit()
    assert client.get("/api/aloud").json()["sentences_why"] == A.SAID["why_missing"]
    client.put("/api/settings", json={"values": {"review.aloud.sentences": False}})
    assert client.get("/api/aloud").json()["sentences"] is False
    assert fake.procs == []


def test_the_assistant_is_made_on_first_need(on):
    """No assistant put in by the test: the API makes the real one at a start with sentences on (stage 5: its warm start;
    never at a GET), on connections of its own. The suite's Popen refuses (conftest `_no_real_claude`): the warm start says
    nothing and remembers nothing, and the first sentence's turn says Claude cannot be reached."""
    client, sid, p = on()
    _jobs(client)
    a0 = client.app.state.assistant
    assert isinstance(a0, A.Assistant) and a0._proc is None and a0._missing_at is None
    client.get("/api/aloud")
    _poll(client, sid, 1)
    assert client.app.state.assistant is a0
    out = _say(client, sid, 1, "t:1", text=WORDS).json()
    assert out["claude"] == {"seq": 1} and client.app.state.assistant is a0
    polls = _reply(client, sid, 1)
    assert A.SAID["no_claude"] in _texts(polls) and all(s["id"] for p in polls for s in p["sentences"])
    assert _claude_seq(client, sid) is None
    out = _say(client, sid, 2, "t:1", text="and who sent it then").json()     # B4: a missing program is remembered for MISSING_S as a
    assert out["claude"] is None                                              # dead login is: stage 3's reply and the reason, no start
    assert A.SAID["no_claude"] in " ".join(x["text"] for x in out["reply"])
    client.app.state.assistant.end("test")
    _drain(client)


# --- the whole-stage fix pass ----------------------------------------------------------------------------------------

def test_a_reply_the_page_released_is_dropped_and_the_next_sentence_handed_off(sent):
    """A8 (Ruling 29): the page let reply 1 go (an uncounted tap, a pause, a failed poll); its next say names it as `released`,
    and the server drops that turn as it drops a passed one (the process first): the new sentence is handed off at once."""
    client, sid, a, fake, clips = sent([[{"delta": "Still thinking. "}, {"hang": True}], [{"delta": "Fresh answer."}, {"result": {}}]])
    assert _say(client, sid, 1, "t:1", text=WORDS).json()["claude"] == {"seq": 1}
    assert [s["text"] for s in _poll(client, sid, 1, 0).json()["sentences"]] == ["Still thinking."]
    t0 = time.monotonic()
    out = _say(client, sid, 2, "t:1", text="and who sent it then", released=1).json()
    assert time.monotonic() - t0 < runner.KEPT_KILL_WAIT_S + runner.KEPT_JOIN_S + 1
    assert out["turn"]["how"] == "claude" and out["claude"] == {"seq": 2} and fake.procs[0].returncode is not None
    assert _texts(_reply(client, sid, 2))[0] == "Fresh answer."


def test_a_released_seq_that_is_not_the_open_turn_is_ignored(sent):
    client, sid, a, fake, clips = sent([[{"delta": "Still thinking. "}, {"hang": True}]])
    assert _say(client, sid, 1, "t:1", text=WORDS).json()["claude"] == {"seq": 1}
    _poll(client, sid, 1, 0)
    out = _say(client, sid, 2, "t:1", text="and who sent it then", released=3).json()
    assert out["claude"] is None and out["turn"]["what"] == "busy" and fake.procs[0].returncode is None and _claude_seq(client, sid) == 1


def test_a_short_answer_after_a_release_is_not_answered_busy(sent):
    """The release is honoured before the match too: "keep" after a let-go reply drops the turn, so Claude stages nothing more."""
    client, sid, a, fake, clips = sent([[{"delta": "Still thinking. "}, {"hang": True}]])
    assert _say(client, sid, 1, "t:1", text=WORDS).json()["claude"] == {"seq": 1}
    _poll(client, sid, 1, 0)
    out = _say(client, sid, 2, "t:1", text="keep", released=1).json()
    assert out["turn"]["how"] == "matched" and fake.procs[0].returncode is not None and _claude_seq(client, sid) is None


@pytest.mark.parametrize("bad", [0, -1, "1", 1.5, True, 2 ** 63])
def test_released_is_checked(sent, bad):
    client, sid, a, fake, clips = sent()
    r = _say(client, sid, 1, "t:1", text=WORDS, released=bad)
    assert r.status_code == 400


def test_a_busy_turn_with_no_thread_running_it_is_dropped_at_once(sent):
    """B7: an open Claude turn on the row that no thread here runs (its thread died) is a leftover: the next sentence drops it
    and is handed off, without the watchdog's minute; the turn row of the retried hand-off keeps no `busy`."""
    client, sid, a, fake, clips = sent([[{"delta": "Fresh answer."}, {"result": {}}]])
    c = connect(_db(client))
    seq0 = 1
    begin_write(c)
    S.open_turn(c, sid, seq0, "t:1", "typed")
    S.open_claude(c, sid, seq0, 0, "t:1")
    c.commit()
    c.close()
    out = _say(client, sid, 2, "t:1", text=WORDS).json()
    assert out["claude"] == {"seq": 2} and out["turn"]["how"] == "claude"
    assert _turn(client, sid, 2)["what"] is None
    assert _texts(_reply(client, sid, 2))[0] == "Fresh answer."


def test_a_stop_ends_only_its_own_sessions_process(sent):
    """B7: a stop's end job names the stopped session, so a late one never ends a newer session's process."""
    client, sid, a, fake, clips = sent([[{"delta": "Fine."}, {"result": {}}]])
    assert _say(client, sid, 1, "t:1", text=WORDS).json()["claude"] == {"seq": 1}
    _reply(client, sid, 1)
    assert len(fake.alive()) == 1
    a.end("stopped", only=sid + 1)
    assert len(fake.alive()) == 1
    a.end("stopped", only=sid)
    assert not fake.alive()


def test_only_the_live_session_is_remembered_as_told(sent, monkeypatch):
    client, sid, a, fake, clips = sent()
    client.app.state.aloud_told = {sid + 5, sid + 6}
    monkeypatch.setattr(a, "why_not", lambda *x, **k: A.SAID["no_claude"])
    _say(client, sid, 1, "t:1", text=WORDS)
    assert client.app.state.aloud_told == {sid}


def test_pass_now_names_the_open_claude_turn(sent):
    """B10: the page that let a reply go learns from the follow when the server's turn has ended."""
    client, sid, a, fake, clips = sent([[{"delta": "Still thinking. "}, {"hang": True}]])
    assert client.get("/api/review/pass/now").json()["aloud_claude"] is None
    assert _say(client, sid, 1, "t:1", text=WORDS).json()["claude"] == {"seq": 1}
    _poll(client, sid, 1, 0)
    assert client.get("/api/review/pass/now").json()["aloud_claude"] == {"seq": 1}
    a.drop(sid, 1)
    assert client.get("/api/review/pass/now").json()["aloud_claude"] is None
