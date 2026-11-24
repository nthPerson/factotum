"""Review aloud, part 3, task 8 (listening): the server's door. `POST /api/aloud/say` takes a clip of speech, a typed
line or a tapped yes / no, opens the turn on the session row (one short write under commit_lock), has the ear hear a clip
with no lock held and no transaction open, hands the words to `aloud.turns.take` and answers the reply as clips in the
reading voice, the pending question and the new state. `app.state.ear` is the listening model's worker, made on first
need and warmed or stopped only on a thread. The detector's five files are vendored and served from
`/vendor/vad/0.0.31/`. The suite hears through a Python fake and speaks with the worker's silent engine."""
import base64
import hashlib
import json
import sqlite3
import sys
import threading
import time

import pytest
from fastapi.testclient import TestClient

from test_aloud_api import SILENT, _free
from test_aloud_turns import D, world

from factotum import api, review_mcp as RM, review_queue, speech, tray
from factotum.aloud import clips as K, detector, session as S, turns as T
from factotum.api import create_app
from factotum.db import begin_write
from factotum.speech import Heard

from datetime import datetime


@pytest.fixture(autouse=True)
def _reviews_day(monkeypatch):
    monkeypatch.setattr(review_queue, "today", lambda cfg: D)
    monkeypatch.setattr(RM, "_local_now", lambda cfg: datetime(2026, 11, 19, 8, 30))


class FakeEar:
    """The listening model, scripted: `hear` answers `heard` (or raises `error`), after `during(pcm)` when set."""

    def __init__(self, heard=None, error=None, during=None):
        self.heard, self.error, self.during = heard, error, during
        self.started, self.last_error = 0, None
        self.calls, self.warmed, self.stopped = [], [], []

    def hear(self, pcm16, rate=16000):
        self.calls.append(len(pcm16))
        if self.during is not None:
            self.during(pcm16)
        if self.error is not None:
            self.last_error = str(self.error)
            raise self.error
        return self.heard

    def warm(self):
        self.warmed.append(threading.current_thread().name)
        return {}

    def stop(self):
        self.stopped.append(threading.current_thread().name)


@pytest.fixture
def voices():
    made = []
    yield made
    for v in made:
        v.stop()


def _app(cfg, tmp_path, voices, hard=False, name="say.db"):
    c = TestClient(create_app(cfg, db_path=str(tmp_path / name)))
    v = speech.Voice(SILENT)
    voices.append(v)
    c.app.state.voice = v
    world(c.app.state.conn, hard=hard)
    c.app.state.conn.commit()
    return c


def _jobs(client):
    for t in list(client.app.state.aloud_jobs):
        t.join(10)


def _drain(client):
    _jobs(client)
    k = client.app.state.clips
    if k is not None:
        k.drain(10)


@pytest.fixture
def on(cfg, tmp_path, voices, monkeypatch):
    """Review aloud on, listening ready, a fake ear, a pass begun and a session started: (client, session id, pass)."""
    monkeypatch.setattr(speech, "ready", lambda cfg: None)
    monkeypatch.setattr(speech, "ear_ready", lambda cfg: None)

    def make(hard=False, ear=None):
        c = _app(cfg, tmp_path, voices, hard=hard)
        c.app.state.ear = ear or FakeEar(Heard("Keep.", -0.3, 600, 120))
        assert c.put("/api/settings", json={"values": {"review.aloud.enabled": True}}).status_code == 200
        p = c.post("/api/review/pass", json={"device": "Desk"}).json()["pass"]
        sid = c.post("/api/aloud/start", json={"device": "Desk"}).json()["session"]["id"]
        _jobs(c)
        c.app.state._made = make
        return c, sid, p
    yield make


KEYS = {"turn", "reply", "question", "reread", "pause", "stop", "applied", "tray", "pass", "claude"}     # claude: stage 4 (a sentence handed off), null otherwise


def _say(client, sid, seq, front, **what):
    return client.post("/api/aloud/say", json=dict({"session_id": sid, "seq": seq, "front": front}, **what))


def _pcm(n=3200) -> str:
    return base64.b64encode(bytes(n)).decode("ascii")


def _turn(client, sid, seq):
    r = client.app.state.conn.execute("SELECT * FROM aloud_turns WHERE session_id = ? AND seq = ?", (sid, seq)).fetchone()
    cols = [d[0] for d in client.app.state.conn.execute("SELECT * FROM aloud_turns LIMIT 0").description]
    return dict(zip(cols, r)) if r else None


def _decisions(client):
    return {int(m["decides"][2:]): e.get("op") for k, e, m in tray.read(client.app.state.conn)["entries"]
            if m.get("decides") and k == m["decides"][2:]}


# --- the turns ---------------------------------------------------------------------------------------------------

def test_say_keep_by_text_and_by_voice(on):
    client, sid, p = on()
    assert p["cursor_key"] == "t:1"
    r = _say(client, sid, 1, "t:1", text="keep")
    assert r.status_code == 200 and _free(client)
    out = r.json()
    assert set(out) == KEYS and out["turn"] == {"seq": 1, "how": "matched", "what": "keep", "heard": "keep"}
    assert [(c["part"], c["text"]) for c in out["reply"]] == [("reply", "Kept.")]
    a = client.get(f"/api/aloud/audio/{out['reply'][0]['id']}")
    assert a.status_code == 200 and a.headers["content-type"] == "audio/wav" and a.content.startswith(b"RIFF")
    assert out["pass"]["cursor_key"] == "t:2" and out["question"] is None and _decisions(client) == {1: "keep"}
    assert _turn(client, sid, 1)["by"] == "typed"
    assert client.post("/api/aloud/said", json={"session_id": sid, "key": "t:2"}).json() == {"said": True}
    client.app.state.ear.heard = Heard("Done.", -0.3, 600, 120)
    r = _say(client, sid, 2, "t:2", pcm=_pcm(3200))
    out = r.json()
    assert r.status_code == 200 and out["turn"]["how"] == "matched" and out["turn"]["what"] == "done" and out["turn"]["heard"] == "Done."
    assert _decisions(client) == {1: "keep", 2: "done"} and client.app.state.ear.calls == [3200] and _free(client)
    row = _turn(client, sid, 2)
    assert row["by"] == "voice" and row["audio_ms"] == 100 and row["logprob"] == -0.3 and row["hear_ms"] == 120
    _drain(client)


def test_say_answers_a_question_by_tap(on):
    client, sid, p = on(hard=True)
    assert p["cursor_key"] == "t:6"
    asked = _say(client, sid, 1, "t:6", text="done").json()
    q = asked["question"]
    assert asked["turn"]["how"] == "matched" and set(q) == {"seq", "ask", "kind"} and q["kind"] == "decide" and q["seq"] == 1 and _decisions(client) == {}
    assert " ".join(c["text"] for c in asked["reply"]).endswith(q["ask"]) and len(asked["reply"]) >= 2      # said sentence by sentence
    out = _say(client, sid, 2, "t:6", answer="yes", question=q["seq"]).json()
    # A tap's reply comes as words with no clip (ruling 17, fix round 1 of task 10): nothing is spoken after a tap.
    assert set(out) == KEYS and out["turn"]["how"] == "answered" and out["question"] is None
    assert out["reply"] and all(c["id"] is None and c["part"] == "reply" and c["text"] for c in out["reply"])
    assert _decisions(client) == {6: "done"} and _turn(client, sid, 2)["by"] == "tap" and _free(client)
    _drain(client)


def test_no_token_leaves_the_server(on):
    client, sid, p = on(hard=True)
    asked = _say(client, sid, 1, "t:6", text="done")
    stored = S.question(client.app.state.conn, sid)
    assert stored["token"] and stored["token"] not in asked.text and "token" not in asked.text
    got = client.get("/api/aloud")
    assert "token" not in got.text and stored["token"] not in got.text
    _drain(client)


def test_say_refuses_bad_bodies(on, monkeypatch):
    client, sid, p = on()
    body = {"session_id": sid, "seq": 1, "front": "t:1"}
    one = "Send one of pcm, text or answer."
    for extra in ({}, {"text": "keep", "answer": "yes", "question": 1}, {"text": "keep", "pcm": _pcm()}, {"answer": "maybe", "question": 1},
                  {"text": ""}, {"text": 5}):
        r = client.post("/api/aloud/say", json=dict(body, **extra))
        assert r.status_code == 400 and r.json() == {"detail": one}, extra
    r = client.post("/api/aloud/say", json=dict(body, pcm=_pcm(960_002)))
    assert r.status_code == 400 and r.json() == {"detail": "A clip is at most 30 seconds."}
    for bad in (base64.b64encode(bytes(3201)).decode(), "not base64 at all!", ""):
        r = client.post("/api/aloud/say", json=dict(body, pcm=bad))
        assert r.status_code == 400 and r.json() == {"detail": "The clip is not 16-bit audio."}, bad
    for q in ({}, {"question": "1"}, {"question": 0}, {"question": True}):
        r = client.post("/api/aloud/say", json=dict(body, answer="yes", **q))
        assert r.status_code == 400 and r.json() == {"detail": "An answer names the question it answers."}, q
    r = client.post("/api/aloud/say", json=dict(body, text="x" * 301))
    assert r.status_code == 400 and r.json() == {"detail": "A typed line is at most 300 characters."}
    for turn in ({"session_id": "x"}, {"seq": 0}, {"seq": 2 ** 31 + 1}, {"front": "t" * 201}, {"session_id": 0}, {"seq": True}):
        r = client.post("/api/aloud/say", json=dict(body, text="keep", **turn))
        assert r.status_code == 400 and r.json() == {"detail": api.SAY_TURN}, turn
    for raw in (b"[1, 2]", b'"keep"', b"{not json"):
        r = client.post("/api/aloud/say", content=raw, headers={"Content-Type": "application/json"})
        assert r.status_code == 400 and r.json() == {"detail": one}, raw
    assert client.app.state.ear.calls == [] and _decisions(client) == {} and _free(client)
    assert client.app.state.conn.execute("SELECT COUNT(*) FROM aloud_turns").fetchone()[0] == 0
    assert client.put("/api/settings", json={"values": {"review.aloud.listen": False}}).status_code == 200
    r = _say(client, sid, 1, "t:1", pcm=_pcm())
    assert r.status_code == 400 and r.json() == {"detail": S.LISTEN_OFF} and client.app.state.ear.calls == []
    r = _say(client, sid, 1, "t:1", text="keep")                    # a typed line needs only Review aloud
    assert r.status_code == 200 and r.json()["turn"]["how"] == "matched"
    _drain(client)


def test_a_bad_clip_is_never_echoed(on):
    """The owner's audio never comes back in an answer: an oversized, malformed or mistyped body is refused with a
    plain sentence."""
    client, sid, p = on()
    marker = base64.b64encode(b"\x01\x02" * 600_000).decode()       # 1.6 MB of base64: over the body's cap
    r = _say(client, sid, 1, "t:1", pcm=marker)
    assert r.status_code == 400 and len(r.content) < 200 and marker[:40] not in r.text
    odd = base64.b64encode(b"\x07" * 4001).decode()
    r = _say(client, sid, 1, "t:1", pcm=odd)
    assert r.status_code == 400 and odd[:40] not in r.text
    r = client.post("/api/aloud/say", json={"session_id": sid, "seq": 1, "front": "t:1", "pcm": ["AAAA" * 5000]})
    assert r.status_code == 400 and "AAAA" not in r.text
    r = client.post("/api/aloud/say", content=b'{"session_id": "' + b"Q" * 50_000 + b'", "pcm": "AAAA"}', headers={"Content-Type": "application/json"})
    assert r.status_code == 400 and "QQQQ" not in r.text
    assert client.app.state.ear.calls == [] and _free(client)


def test_an_old_seq_is_dropped(on):
    client, sid, p = on()
    assert _say(client, sid, 2, "t:1", text="keep").json()["turn"]["how"] == "matched"
    r = _say(client, sid, 1, "t:2", text="keep")
    out = r.json()
    assert r.status_code == 200 and set(out) == KEYS
    assert out["turn"] == {"seq": 1, "how": "dropped", "what": "old", "heard": None}
    assert out["reply"] == [] and out["question"] is None and out["reread"] is False and out["pause"] is False
    assert out["stop"] is False and out["applied"] is None and out["tray"]["rev"] == tray.rev(client.app.state.conn)
    assert out["pass"]["cursor_key"] == "t:2" and _decisions(client) == {1: "keep"} and _free(client)
    _drain(client)


def test_a_session_that_is_not_live_is_409(on):
    client, sid, p = on()
    client.post("/api/aloud/stop", json={"session_id": sid, "why": "stopped"})
    r = _say(client, sid, 1, "t:1", text="keep")
    assert r.status_code == 409 and r.json()["why"] == "stopped" and _free(client) and _decisions(client) == {}
    _jobs(client)


def test_the_say_route_holds_nothing_while_hearing(on):
    seen = {}

    def during(pcm):
        c = client.app.state.conn
        seen["in_transaction"] = c.in_transaction
        seen["free"] = _free(client)
        got = {}

        def tap():
            got["r"] = client.post("/api/review/decide", json={"key": "t:2", "option": "keep"})
        t = threading.Thread(target=tap)
        t0 = time.monotonic()
        t.start()
        t.join(5)
        seen["decide"] = (got["r"].status_code if "r" in got else None, time.monotonic() - t0)

    client, sid, p = on(ear=FakeEar(Heard("Done.", -0.3, 600, 120), during=during))
    r = _say(client, sid, 1, "t:1", pcm=_pcm())
    assert seen["in_transaction"] is False and seen["free"] is True
    assert seen["decide"][0] == 200 and seen["decide"][1] < 5
    out = r.json()
    assert r.status_code == 200 and out["turn"]["how"] == "dropped" and out["turn"]["what"] == "pressed" and out["reply"] == []
    assert _decisions(client) == {2: "keep"} and _turn(client, sid, 1)["how"] == "dropped" and _free(client)


def test_a_failing_ear_is_503_and_recorded(on):
    client, sid, p = on(ear=FakeEar(error=speech.SpeechError("the listening model died")))
    r = _say(client, sid, 1, "t:1", pcm=_pcm())
    assert r.status_code == 503 and r.json() == {"detail": "the listening model died"} and _free(client)
    assert _turn(client, sid, 1)["how"] == "failed" and _decisions(client) == {}
    assert client.get("/api/aloud").json()["ear_error"] == "the listening model died"
    client.app.state.ear = FakeEar(error=speech.Refused("audio is not 16 kHz"))
    r = _say(client, sid, 2, "t:1", pcm=_pcm())
    assert r.status_code == 400 and r.json() == {"detail": "audio is not 16 kHz"} and _free(client)
    assert _turn(client, sid, 2)["how"] == "failed"


def test_a_failing_turn_is_500_and_frees_the_connection(on, monkeypatch):
    client, sid, p = on()

    def boom(*a, **k):
        raise RuntimeError("an internal thing at /home/somewhere")
    monkeypatch.setattr(T, "take", boom)
    r = _say(client, sid, 1, "t:1", text="keep")
    assert r.status_code == 500 and r.json() == {"detail": api.SAY_FAILED} and "somewhere" not in r.text and _free(client)

    def staged_then_boom(db, *a, **k):
        w = sqlite3.connect(db)
        tray.write(w, [{"put": "1", "entry": {"op": "keep", "task_id": 1}, "decides": "t:1"}], "said")
        w.commit()
        w.close()
        raise RuntimeError("after a write")
    monkeypatch.setattr(T, "take", staged_then_boom)
    r = _say(client, sid, 2, "t:1", text="keep")
    assert r.status_code == 500 and r.json() == {"detail": api.SAY_FAILED_CHANGED} and _free(client)


def test_get_aloud_says_whether_it_listens(cfg, tmp_path, voices, monkeypatch):
    client = _app(cfg, tmp_path, voices)
    ear = speech.Ear(SILENT)
    client.app.state.ear = ear
    got = client.get("/api/aloud").json()
    assert got["listen"] is False and got["listen_why"] == S.OFF and got["ear_error"] is None
    monkeypatch.setattr(speech, "ready", lambda cfg: None)
    monkeypatch.setattr(speech, "ear_ready", lambda cfg: "The listening model is missing: /x (docs/SETUP.md §23).")
    client.put("/api/settings", json={"values": {"review.aloud.enabled": True}})
    got = client.get("/api/aloud").json()
    assert got["ready"] is True and got["listen"] is False and got["listen_why"].startswith("The listening model is missing")
    monkeypatch.setattr(speech, "ear_ready", lambda cfg: None)
    got = client.get("/api/aloud").json()
    assert got["listen"] is True and got["listen_why"] is None and got["ear_error"] is None
    ear.last_error = "the listening model could not start"
    assert client.get("/api/aloud").json()["ear_error"] == "the listening model could not start"
    client.put("/api/settings", json={"values": {"review.aloud.listen": False}})
    assert client.get("/api/aloud").json()["listen_why"] == S.LISTEN_OFF
    assert client.app.state.ear is ear and ear.started == 0 and not ear.running
    assert client.app.state.voice.started == 0 and client.app.state.aloud_jobs == []


def test_get_aloud_makes_no_ear(cfg, tmp_path, voices, monkeypatch):
    made = []
    monkeypatch.setattr(speech, "ear_for", lambda cfg: made.append(1) or FakeEar())
    client = _app(cfg, tmp_path, voices)
    assert client.get("/api/aloud").json()["ear_error"] is None and made == [] and client.app.state.ear is None


def test_start_warms_the_ear_and_stop_stops_it_on_a_thread(cfg, tmp_path, voices, monkeypatch):
    monkeypatch.setattr(speech, "ready", lambda cfg: None)
    monkeypatch.setattr(speech, "ear_ready", lambda cfg: None)
    ears = []
    monkeypatch.setattr(speech, "ear_for", lambda cfg: ears.append(FakeEar()) or ears[-1])
    client = _app(cfg, tmp_path, voices)
    client.put("/api/settings", json={"values": {"review.aloud.enabled": True}})
    sid = client.post("/api/aloud/start", json={"device": "Desk"}).json()["session"]["id"]
    _jobs(client)
    assert len(ears) == 1 and client.app.state.ear is ears[0] and ears[0].warmed == ["aloud-job"]
    assert client.post("/api/aloud/stop", json={"session_id": sid, "why": "stopped"}).json() == {"ended": True}
    _jobs(client)
    assert ears[0].stopped == ["aloud-job"]
    client.put("/api/settings", json={"values": {"review.aloud.listen": False}})
    client.post("/api/aloud/start", json={"device": "Desk"})
    _jobs(client)
    assert ears[0].warmed == ["aloud-job"] and len(ears) == 1               # listening off: no warm
    client.app.state.voice.stop()


# --- the detector's files ----------------------------------------------------------------------------------------

def test_the_detector_files(cfg, tmp_path, voices):
    client = _app(cfg, tmp_path, voices)
    assert detector.VERSION == "0.0.31" and set(detector.FILES) == set(detector.SOURCES)
    for name, (mtype, sha, size) in detector.FILES.items():
        data = (detector.DIR / name).read_bytes()
        assert len(data) == size and hashlib.sha256(data).hexdigest() == sha, name
        r = client.get(f"/vendor/vad/0.0.31/{name}")
        assert r.status_code == 200 and r.content == data, name
        assert r.headers["content-type"].split(";")[0] == mtype, name
        assert r.headers["cache-control"] == "private, max-age=31536000, immutable", name
        assert name not in api.STAMPED
    assert (detector.DIR / "NOTICE.txt").read_text().count("MIT") >= 2
    for bad in ("README.md", "NOTICE.txt", "..%2Fapi.py", "..%2F..%2F..%2Fapi.py", "bundle.dev.js", ""):
        r = client.get(f"/vendor/vad/0.0.31/{bad}")
        assert r.status_code == 404 and "<html" not in r.text.lower(), bad
    for bad in ("/vendor/vad/0.0.30/bundle.min.js", "/vendor/vad/0.0.31/sub/bundle.min.js", "/vendor/x", "/vendor"):
        r = client.get(bad)
        assert r.status_code == 404 and "<html" not in r.text.lower(), bad
    assert not any(t in ("vendor",) for t in api.PAGE_TABS + api.SHORTCUT_PATHS)


def test_a_taps_reply_is_words_and_no_clip(on):
    """Ruling 17 (fix round 1 of task 10): a tapped answer's reply is the server's sentences as text, `id` null, and the
    reading voice is not touched; a typed or spoken turn's reply keeps its clips."""
    client, sid, p = on()
    made = []

    def fresh_voice():
        _drain(client)
        v = speech.Voice(SILENT)
        made.append(v)
        client.app.state.voice = v
        return v

    try:
        assert _say(client, sid, 1, p["cursor_key"], text="keep").status_code == 200
        asked = _say(client, sid, 2, "t:2", text="apply").json()
        q = asked["question"]
        assert q and asked["reply"] and all(isinstance(c["id"], str) for c in asked["reply"])      # typed: clips, as before
        v = fresh_voice()
        no = _say(client, sid, 3, "t:2", answer="no", question=q["seq"])
        assert no.status_code == 200
        assert no.json()["reply"] == [{"id": None, "part": "reply", "text": "Nothing was applied; everything staged stays in the tray."}]
        _drain(client)
        assert v.started == 0
        asked = _say(client, sid, 4, "t:2", text="apply").json()
        assert asked["question"]
        v = fresh_voice()
        lapsed = _say(client, sid, 5, "t:2", answer="yes", question=asked["question"]["seq"] + 100)
        assert lapsed.status_code == 200 and lapsed.json()["turn"]["how"] == "dropped"
        assert lapsed.json()["reply"] == [{"id": None, "part": "reply", "text": "That question has lapsed."}]
        _drain(client)
        assert v.started == 0 and _free(client)
    finally:
        for v in made:
            v.stop()


# --- the fix pass after the whole-stage review (2026-11-21) -------------------------------------------------------

def test_say_checks_showing_after_ms_and_tail(on):
    client, sid, p = on()
    body = {"session_id": sid, "seq": 1, "front": "t:1"}
    one = "Send one of pcm, text or answer."
    for extra in ({"text": "keep", "showing": "1"}, {"text": "keep", "showing": 0}, {"text": "keep", "showing": True},
                  {"pcm": _pcm(), "after_ms": -1}, {"pcm": _pcm(), "after_ms": 600_001}, {"pcm": _pcm(), "after_ms": 1.5},
                  {"pcm": _pcm(), "tail": 7}, {"pcm": _pcm(), "showing": 2 ** 31 + 1}):
        r = client.post("/api/aloud/say", json=dict(body, **extra))
        assert r.status_code == 400 and r.json() == {"detail": one}, extra
    assert client.app.state.ear.calls == [] and _free(client)
    s = api.say_body(dict(body, pcm=_pcm(), after_ms=300, tail="x" * 500, showing=4))
    assert s["after_ms"] == 300 and s["tail"] == "x" * 200 and s["showing"] == 4
    s = api.say_body(dict(body, text="keep", after_ms=300, tail="drop", showing=4))
    assert s["showing"] == 4 and "after_ms" not in s and "tail" not in s
    s = api.say_body(dict(body, answer="yes", question=3, showing=4))
    assert s["question"] == 3 and "showing" not in s
    _drain(client)


def test_say_passes_showing_and_the_echo_fields_to_the_turn(on, monkeypatch):
    client, sid, p = on()
    got = {}
    real = T.take

    def spy(*a, **k):
        got.update(k)
        return real(*a, **k)
    monkeypatch.setattr(T, "take", spy)
    out = _say(client, sid, 1, "t:1", pcm=_pcm(), showing=9, after_ms=250, tail="Keep, or drop?").json()
    assert got["showing"] == 9 and got["after_ms"] == 250 and got["tail"] == "Keep, or drop?" and isinstance(got["t0"], float)
    assert out["turn"]["how"] in ("matched", "noise")
    _drain(client)


def test_a_turn_overtaken_before_it_is_heard_is_never_transcribed(on, monkeypatch):
    """B8: a press (or a newer turn) committed between the turn's open and the ear: recorded dropped, the ear not asked."""
    client, sid, p = on()
    real = S.open_turn

    def then_press(conn, *a, **k):
        t = real(conn, *a, **k)
        S.pressed(conn)                                          # a tap that lands right after, before the ear is asked
        return t
    monkeypatch.setattr(S, "open_turn", then_press)
    out = _say(client, sid, 1, "t:1", pcm=_pcm()).json()
    assert out["turn"] == {"seq": 1, "how": "dropped", "what": "pressed", "heard": None} and set(out) == KEYS
    assert client.app.state.ear.calls == [] and _turn(client, sid, 1)["what"] == "pressed" and _free(client)

    def then_newer(conn, session_id, seq, *a, **k):
        t = real(conn, session_id, seq, *a, **k)
        conn.execute("UPDATE aloud_sessions SET turn_seq = turn_seq + 1 WHERE id = ?", (session_id,))
        return t
    monkeypatch.setattr(S, "open_turn", then_newer)
    out = _say(client, sid, 2, "t:1", pcm=_pcm()).json()
    assert out["turn"]["what"] == "newer" and client.app.state.ear.calls == [] and _turn(client, sid, 2)["how"] == "dropped"
    _drain(client)


def test_a_turn_that_comes_back_late_is_dropped(on, monkeypatch):
    """B8: the ear took a model load; the page gave the say up at 25 s: the Drop is never staged."""
    now = [1000.0]
    monkeypatch.setattr(T, "clock", lambda: now[0])

    def slow(pcm):
        now[0] += T.SAY_LATE_S + 5
    client, sid, p = on(ear=FakeEar(Heard("Drop.", -0.2, 600, 120), during=slow))
    out = _say(client, sid, 1, "t:1", pcm=_pcm()).json()
    assert out["turn"]["how"] == "dropped" and out["turn"]["what"] == "late" and out["reply"] == []
    assert _decisions(client) == {} and _turn(client, sid, 1)["what"] == "late" and _free(client)
    _drain(client)


def test_the_aloud_routes_touch_the_ear(on):
    client, sid, p = on()
    client.app.state.keeper.stop()                       # a keeper's tick touches the workers too: this app's is stopped first
    ear = client.app.state.ear
    ear.touched = []

    def touch():
        ear.touched.append(threading.current_thread().name)
    ear.touch = touch
    client.post("/api/aloud/speak", json={"session_id": sid, "key": "t:1"})
    client.post("/api/aloud/said", json={"session_id": sid, "key": "t:1"})
    _say(client, sid, 1, "t:1", text="keep")
    mine = [n for n in ear.touched if n != "aloud-keeper"]          # the request's own touches: speak, said, say
    assert len(mine) == 3, ear.touched
    _drain(client)


def test_the_detectors_notice_carries_the_licence_texts():
    """C9: every copy carries the permission notices the ISC and MIT licences require; the tool writes the same notice, and
    a package's own licence file, when it ships one, verbatim."""
    import importlib.util
    from factotum import config as C
    text = (detector.DIR / "NOTICE.txt").read_text()
    assert text.count("Permission is hereby granted, free of charge") == 2 and text.count("Permission to use, copy, modify") == 1
    assert "Copyright (c) Microsoft Corporation" in text and "Silero Team" in text and "standard ISC text" in text
    spec = importlib.util.spec_from_file_location("vendor_vad", C.ROOT / "tools" / "vendor_vad.py")
    vv = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(vv)
    vad = {"name": "@ricky0123/vad-web", "version": "0.0.31", "license": "ISC", "homepage": "https://github.com/ricky0123/vad"}
    ort = {"name": "onnxruntime-web", "version": "1.22.0", "license": "MIT", "author": "fs-eire",
           "repository": {"url": "https://github.com/Microsoft/onnxruntime.git"}}
    banner = text[text.index("/*!"):text.index("*/") + 2]
    assert vv.notice(vad, ort, banner) == text
    own = vv.notice(vad, ort, banner, vad_own="Its own words, kept as they are.\n")
    assert "ships its own licence file; verbatim:\n\nIts own words, kept as they are." in own and "standard ISC text" not in own


# --- stage 4, task 1: stage 3's leftovers ----------------------------------------------------------------------------

def test_overtaken_reads_committed_state(on):
    """Ruling 28, item 5: a press another request has written on the shared connection and not committed (a refused Apply
    rolls its press back) does not drop the turn before it is heard: the check reads committed state only."""
    client, sid, p = on()
    conn = client.app.state.conn
    ear = client.app.state.ear
    seen = {}

    def touch():                                                 # runs after the turn's open committed, before the check
        if "pressed" not in seen:
            begin_write(conn)                                    # another request's own write, as a decide route takes it
            S.pressed(conn)                                      # its press, not committed yet
            seen["pressed"] = conn.in_transaction

    def during(pcm):
        conn.rollback()                                          # that request is refused: its press rolled back
    assert client.post("/api/aloud/said", json={"session_id": sid, "key": "t:1"}).json() == {"said": True}
    ear.touch, ear.during = touch, during
    out = _say(client, sid, 1, "t:1", pcm=_pcm()).json()
    assert seen["pressed"] is True and ear.calls != []
    assert out["turn"]["how"] == "matched" and out["turn"]["what"] == "keep" and _decisions(client) == {1: "keep"}
    assert _free(client)
    _drain(client)


def test_the_tail_keeps_its_end(on):
    """Ruling 28, item 6: the server keeps the LAST SAY_TAIL_CAP characters of `tail`, so a long clip's echo is still caught."""
    client, sid, p = on(ear=FakeEar(Heard("Drop.", -0.2, 300, 50)))
    tail = "y" * 239 + " Done, keep, later, or drop?"
    assert len(tail) > api.SAY_TAIL_CAP
    body = {"session_id": sid, "seq": 1, "front": "t:1"}
    assert api.say_body(dict(body, pcm=_pcm(), after_ms=300, tail=tail))["tail"] == tail[-api.SAY_TAIL_CAP:]
    out = _say(client, sid, 1, "t:1", pcm=_pcm(), after_ms=300, tail=tail).json()
    assert out["turn"]["how"] == "noise" and out["turn"]["what"] == "echo" and _decisions(client) == {}
    _drain(client)
