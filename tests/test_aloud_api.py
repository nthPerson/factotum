"""Review aloud, part 2, task 7: an item as ordered sound clips (`factotum/aloud/clips.py`) and the `/api/aloud*` routes.
The sentences are the server's (`spoken` on the pass View); a clip is one sentence in one voice, made once and kept in
memory by one making thread. The suite speaks with the worker's silent engine: no GPU, no speech package, no sound."""
import sqlite3
import sys
import threading
import time

import pytest
from fastapi.testclient import TestClient

from stage4_helpers import mk

from factotum import speech
from factotum.aloud import clips as K, session as S
from factotum.api import create_app

SILENT = [sys.executable, "-I", str(speech.WORKER), "--engine", "silent"]
HUNG = ("import json, sys, time\nprint(json.dumps({'ready': True, 'voices': ['af_heart']}), flush=True)\n"
        "for line in sys.stdin:\n    if 'quit' in line: break\n    time.sleep(30)\n")


# --- sentences and parts -----------------------------------------------------------------------------------------

LONG = " ".join(["word"] * 140)          # 699 characters, no full stop


@pytest.mark.parametrize("text, want", [
    ("Keep it?", ["Keep it?"]),
    ("A linked task changed. Send the files by Friday.", ["A linked task changed.", "Send the files by Friday."]),
    ("Sahar wrote “Can we meet. Friday?” about it. Keep?", ["Sahar wrote “Can we meet. Friday?” about it.", "Keep?"]),
    ("Dr. Lee wrote.", ["Dr. Lee wrote."]),
    ("Use it e.g. for this. Then stop!", ["Use it e.g. for this.", "Then stop!"]),
    ('She said "Go." Then she went.', ['She said "Go."', "Then she went."]),
    ("", []),
])
def test_sentences(text, want):
    assert K.sentences(text) == want


def test_a_long_piece_is_cut_on_a_word():
    out = K.sentences(LONG)
    assert len(LONG) > 600 and len(out) == 1 and len(out[0]) <= 600
    assert out[0].endswith("word") and LONG.startswith(out[0]) and LONG[len(out[0])] == " "


def test_parts_are_speakable_and_in_order():
    e = {"spoken": {"say": "Mail from mallory@example.com about https://x.test/a came in. It asks for the slides. " * 3,
                    "basis": "It was due last week.", "question": "Keep it?"}}
    ps = K.parts(e)
    names = [p for p, _ in ps]
    assert names[0] == "say" and names[-2:] == ["basis", "question"] and set(names) == {"say", "basis", "question"}
    assert names.index("basis") == len(names) - 2 and names.count("say") >= 2
    assert all("@" not in t and "http" not in t and 0 < len(t) <= 600 for _, t in ps)


def test_empty_parts_are_left_out():
    assert K.parts(None) == [] and K.parts({}) == []
    assert K.parts({"spoken": {"say": "Keep this.", "basis": "", "question": ""}}) == [("say", "Keep this.")]


def test_a_clip_id_is_the_voice_and_the_text():
    a = K.clip_id("af_heart", "Keep it?")
    assert len(a) == 24 and all(c in "0123456789abcdef" for c in a)
    assert a == K.clip_id("af_heart", "Keep it?") != K.clip_id("bf_emma", "Keep it?") != K.clip_id("af_heart", "Keep it.")


# --- the store ---------------------------------------------------------------------------------------------------

def test_the_store_makes_each_clip_once_in_order():
    seen = []
    c = K.Clips(lambda t, v: seen.append((t, v)) or b"RIFF" + t.encode())
    ids = c.request(["One.", "Two.", "One."], "af_heart")
    assert ids[0] == ids[2] and len(set(ids)) == 2
    assert c.get(ids[1], 5) == b"RIFFTwo." and c.get(ids[0], 5) == b"RIFFOne."
    assert c.request(["One."], "af_heart") == ids[:1]
    assert seen == [("One.", "af_heart"), ("Two.", "af_heart")]


def test_a_clip_being_made_is_not_made_twice():
    go, calls = threading.Event(), []

    def make(t, v):
        calls.append(t)
        go.wait(5)
        return b"RIFF"
    c = K.Clips(make)
    (a,) = c.request(["Slow."], "af_heart")
    assert _until(lambda: calls == ["Slow."])
    got = []
    ts = [threading.Thread(target=lambda: got.append(c.request(["Slow."], "af_heart"))) for _ in range(3)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    go.set()
    assert c.get(a, 5) == b"RIFF" and got == [[a]] * 3 and calls == ["Slow."]


def test_a_failed_clip_is_made_again_when_requested_again():
    calls = []

    def make(t, v):
        calls.append(t)
        if len(calls) == 1:
            raise speech.SpeechError("unknown voice zz_none")
        return b"RIFF"
    c = K.Clips(make)
    (a,) = c.request(["Again."], "af_heart")
    with pytest.raises(K.ClipFailed, match="zz_none"):
        c.get(a, 5)
    with pytest.raises(K.ClipFailed):
        c.get(a, 5)                                              # a get does not make it again
    assert c.request(["Again."], "af_heart") == [a]
    assert c.get(a, 5) == b"RIFF" and calls == ["Again.", "Again."]


def test_get_waits_with_its_own_deadline_and_knows_no_stranger():
    go = threading.Event()
    c = K.Clips(lambda t, v: go.wait(5) and b"RIFF")
    (a,) = c.request(["Later."], "af_heart")
    t = time.monotonic()
    with pytest.raises(TimeoutError):
        c.get(a, 0.2)
    assert time.monotonic() - t < 1
    with pytest.raises(KeyError):
        c.get("0" * 24, 0.2)
    go.set()
    assert c.get(a, 5) == b"RIFF"


def test_the_store_keeps_the_newest_cap_clips():
    c = K.Clips(lambda t, v: b"RIFF" + t.encode(), cap=3)
    ids = [c.request([f"S{i}."], "af_heart")[0] for i in range(5)]
    for i in ids:
        try:
            c.get(i, 5)
        except KeyError:
            pass
    c.request(["S9."], "af_heart")
    assert c.drain(5)
    with pytest.raises(KeyError):
        c.get(ids[0], 0.1)
    assert c.get(ids[4], 1) == b"RIFFS4."


# --- the routes --------------------------------------------------------------------------------------------------

def _until(cond, within: float = 3.0) -> bool:
    end = time.monotonic() + within
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.02)
    return cond()


@pytest.fixture
def made():
    """Every Voice and app a test made: background jobs joined, clips drained, workers stopped, so no worker outlives the run."""
    voices, apps = [], []

    def voice(cmd=SILENT, **k):
        v = speech.Voice(cmd, **k)
        voices.append(v)
        return v
    voice.apps = apps
    yield voice
    for app in apps:
        for t in list(getattr(app.state, "aloud_jobs", [])):
            t.join(10)
        c = getattr(app.state, "clips", None)
        if c is not None:
            c.drain(10)
        v = getattr(app.state, "voice", None)
        if v is not None and v not in voices:
            voices.append(v)
    for v in voices:
        v.stop()


@pytest.fixture
def client(cfg, tmp_path, made):
    c = TestClient(create_app(cfg, db_path=str(tmp_path / "a.db")))
    made.apps.append(c.app)
    c.app.state.voice = made()
    return c


def _on(client, monkeypatch, n=3):
    monkeypatch.setattr(speech, "ready", lambda cfg: None)
    assert client.put("/api/settings", json={"values": {"review.aloud.enabled": True}}).status_code == 200
    for i in range(1, n + 1):
        mk(client.app.state.conn, i)
    return client.post("/api/review/pass", json={"device": "Desk"}).json()["pass"]


def _free(client) -> bool:
    """The API's shared connection holds no transaction, and another connection can write at once."""
    c = client.app.state.conn
    if c.in_transaction:
        return False
    path = c.execute("PRAGMA database_list").fetchone()[2]
    o = sqlite3.connect(path, timeout=0.2)
    try:
        o.execute("BEGIN IMMEDIATE")
        o.rollback()
        return True
    except sqlite3.OperationalError:
        return False
    finally:
        o.close()


def test_get_aloud_says_why_when_off(client):
    assert client.get("/api/aloud").json() == {"enabled": False, "ready": False, "why": "Review aloud is off: switch it on in Settings → Review.",
                                               "voice": "af_heart", "live": None}
    r = client.post("/api/aloud/start", json={"device": "Desk"})
    assert r.status_code == 400 and r.json() == {"detail": S.OFF}
    assert client.get("/api/review/pass/now").json()["aloud"] is None


def test_start_speak_hear_said_stop(client, monkeypatch):
    v = _on(client, monkeypatch)
    got = client.get("/api/aloud").json()
    assert got == {"enabled": True, "ready": True, "why": None, "voice": "af_heart", "live": None}
    st = client.post("/api/aloud/start", json={"device": "Chrome on Linux"}).json()
    sid = st["session"]["id"]
    assert st["took_over"] is None and st["voice"] == "af_heart" and st["session"]["device"] == "Chrome on Linux"
    assert client.get("/api/aloud").json()["live"]["id"] == sid and _free(client)
    key = v["cursor_key"]
    sp = client.post("/api/aloud/speak", json={"session_id": sid, "key": key}).json()
    parts = [c["part"] for c in sp["clips"]]
    assert sp["key"] == key and parts[0] == "say" and parts[-1] == "question"
    for c in sp["clips"]:
        a = client.get(f"/api/aloud/audio/{c['id']}")
        assert a.status_code == 200 and a.headers["content-type"] == "audio/wav" and a.content.startswith(b"RIFF")
        assert a.headers["cache-control"] == "no-store" and len(c["text"]) <= 600
    assert client.post("/api/aloud/said", json={"session_id": sid, "key": key}).json() == {"said": True}
    assert client.post("/api/aloud/said", json={"session_id": sid, "key": "t:999"}).json() == {"said": False}
    assert client.app.state.conn.execute("SELECT items_read FROM aloud_sessions WHERE id = ?", (sid,)).fetchone()[0] == 1 and _free(client)
    pa = client.post("/api/aloud/speak", json={"session_id": sid, "say": "paused"}).json()
    assert pa["clips"] == [{"id": pa["clips"][0]["id"], "part": "said", "text": S.SAID["paused"]}]
    assert client.post("/api/aloud/stop", json={"session_id": sid, "why": "stopped"}).json() == {"ended": True}
    assert client.post("/api/aloud/stop", json={"session_id": sid, "why": "stopped"}).json() == {"ended": False}
    r = client.post("/api/aloud/speak", json={"session_id": sid, "key": key})
    assert r.status_code == 409 and r.json()["why"] == "stopped" and r.json()["live"] is None and _free(client)
    r = client.post("/api/aloud/said", json={"session_id": sid, "key": key})
    assert r.status_code == 409 and r.json()["why"] == "stopped" and _free(client)


def test_the_routes_refuse_what_they_cannot_do(client, monkeypatch):
    _on(client, monkeypatch)
    sid = client.post("/api/aloud/start", json={"device": "Desk"}).json()["session"]["id"]
    bad = [{"session_id": sid}, {"session_id": sid, "key": "t:1", "say": "paused"}, {"session_id": sid, "say": "hello"}]
    for body in bad:
        assert client.post("/api/aloud/speak", json=body).status_code == 400, body
    r = client.post("/api/aloud/speak", json={"session_id": sid, "key": "t:999"})
    assert r.status_code == 404 and _free(client)
    r = client.post("/api/aloud/stop", json={"session_id": sid, "why": "idle"})
    assert r.status_code == 400 and S.live(client.app.state.conn)["id"] == sid and _free(client)
    r = client.post("/api/aloud/speak", json={"session_id": 999, "key": "t:1"})
    assert r.status_code == 409 and r.json()["why"] == "unknown" and r.json()["live"]["id"] == sid and _free(client)
    for path in ("abc", "0" * 23, "G" * 24, "0" * 25):
        assert client.get(f"/api/aloud/audio/{path}").status_code == 404
    assert client.get("/api/aloud/audio/" + "0" * 24).status_code == 404


def test_a_second_start_takes_over_and_the_first_page_learns_it(client, monkeypatch):
    v = _on(client, monkeypatch)
    a = client.post("/api/aloud/start", json={"device": "Chrome on Windows"}).json()["session"]
    b = client.post("/api/aloud/start", json={"device": "iPhone"}).json()
    assert b["took_over"]["device"] == "Chrome on Windows" and b["took_over"]["id"] == a["id"]
    for path, body in (("speak", {"session_id": a["id"], "key": v["cursor_key"]}), ("said", {"session_id": a["id"], "key": v["cursor_key"]})):
        r = client.post(f"/api/aloud/{path}", json=body)
        assert r.status_code == 409 and r.json()["why"] == "taken_over" and r.json()["live"]["device"] == "iPhone", path
        assert r.json()["detail"] and _free(client)
    assert client.get("/api/review/pass/now").json()["aloud"]["id"] == b["session"]["id"]


def test_one_sentence_in_one_voice_is_made_once(client, monkeypatch):
    v = _on(client, monkeypatch)
    seen = []
    client.app.state.clips = K.Clips(lambda t, vo: seen.append(t) or b"RIFF")
    sid = client.post("/api/aloud/start", json={"device": "Desk"}).json()["session"]["id"]
    one = client.post("/api/aloud/speak", json={"session_id": sid, "key": v["cursor_key"]}).json()["clips"]
    two = client.post("/api/aloud/speak", json={"session_id": sid, "key": v["cursor_key"]}).json()["clips"]
    assert [c["id"] for c in one] == [c["id"] for c in two] and one
    for c in two:
        assert client.get(f"/api/aloud/audio/{c['id']}").status_code == 200
    assert sorted(seen) == sorted({c["text"] for c in one})


def test_a_clip_that_cannot_be_made_is_503_and_an_unknown_one_404(client, monkeypatch):
    v = _on(client, monkeypatch)
    assert client.put("/api/settings", json={"values": {"speech.voice": "zz_none"}}).status_code == 200
    st = client.post("/api/aloud/start", json={"device": "Desk"}).json()
    assert st["voice"] == "zz_none"
    c = client.post("/api/aloud/speak", json={"session_id": st["session"]["id"], "key": v["cursor_key"]}).json()["clips"][0]
    a = client.get(f"/api/aloud/audio/{c['id']}")
    assert a.status_code == 503 and "zz_none" in a.json()["detail"]
    assert client.get("/api/aloud/audio/abc").status_code == 404
    got = client.get("/api/aloud").json()
    assert got["ready"] is True and got["why"] is None              # one unknown voice is not "speech is not ready"


def test_a_hung_worker_answers_503_in_time(client, monkeypatch, made):
    _on(client, monkeypatch)
    client.app.state.voice = made([sys.executable, "-c", HUNG], call_timeout_s=0.5)
    sid = client.post("/api/aloud/start", json={"device": "Desk"}).json()["session"]["id"]
    (c,) = client.post("/api/aloud/speak", json={"session_id": sid, "say": "paused"}).json()["clips"]
    t = time.monotonic()
    a = client.get(f"/api/aloud/audio/{c['id']}")
    assert a.status_code == 503 and time.monotonic() - t < 4
    assert a.json()["detail"] == "the reading voice took longer than 0.5 s"
    assert client.app.state.voice.running is False                 # the hung worker was killed: the next call starts a fresh one
    assert client.get("/api/aloud").json()["why"] == "the reading voice took longer than 0.5 s"


def test_voices_and_the_sample_need_no_session(client, monkeypatch):
    monkeypatch.setattr(speech, "ready", lambda cfg: None)
    assert client.get("/api/aloud/voices").json() == {"voices": ["af_heart", "am_michael", "bf_emma"], "voice": "af_heart", "why": None}
    s = client.post("/api/aloud/sample", json={"voice": "bf_emma"}).json()
    assert [(c["part"], c["text"]) for c in s["clips"]] == [("sample", S.SAID["sample"])]
    assert s["clips"][0]["id"] == K.clip_id("bf_emma", S.SAID["sample"])
    assert client.get(f"/api/aloud/audio/{s['clips'][0]['id']}").content.startswith(b"RIFF")
    assert client.post("/api/aloud/sample", json={}).json()["clips"][0]["id"] == K.clip_id("af_heart", S.SAID["sample"])
    assert client.post("/api/aloud/sample", json={"voice": "Not A Voice"}).status_code == 400


def test_voices_and_the_sample_say_why_when_speech_is_not_ready(client, monkeypatch):
    monkeypatch.setattr(speech, "ready", lambda cfg: "Speech is not installed.")
    assert client.get("/api/aloud/voices").json() == {"voices": [], "voice": "af_heart", "why": "Speech is not installed."}
    r = client.post("/api/aloud/sample", json={})
    assert r.status_code == 400 and r.json() == {"detail": "Speech is not installed."}
    assert client.app.state.voice.started == 0


def test_voices_say_why_when_the_worker_fails(client, monkeypatch, made, tmp_path):
    monkeypatch.setattr(speech, "ready", lambda cfg: None)
    client.app.state.voice = made([str(tmp_path / "no-python")])
    got = client.get("/api/aloud/voices").json()
    assert got["voices"] == [] and "could not start" in got["why"]


def test_a_restart_ends_the_live_session(client, monkeypatch, cfg, tmp_path, made):
    _on(client, monkeypatch)
    sid = client.post("/api/aloud/start", json={"device": "Desk"}).json()["session"]["id"]
    again = TestClient(create_app(cfg, db_path=str(tmp_path / "a.db")))
    made.apps.append(again.app)
    again.app.state.voice = made()
    assert again.get("/api/aloud").json()["live"] is None
    row = again.app.state.conn.execute("SELECT end_why FROM aloud_sessions WHERE id = ?", (sid,)).fetchone()
    assert row[0] == "restart" and not again.app.state.conn.in_transaction


def test_a_failure_ending_the_session_does_not_stop_the_service(cfg, tmp_path, monkeypatch, capsys, made):
    def boom(conn, why):
        raise RuntimeError("no such table")
    monkeypatch.setattr(S, "end_live", boom)
    c = TestClient(create_app(cfg, db_path=str(tmp_path / "a.db")))
    made.apps.append(c.app)
    assert c.get("/api/aloud").status_code == 200 and not c.app.state.conn.in_transaction
    assert "no such table" in capsys.readouterr().err


def test_the_voice_and_the_clips_are_made_on_first_need(cfg, tmp_path, monkeypatch, made):
    c = TestClient(create_app(cfg, db_path=str(tmp_path / "a.db")))
    made.apps.append(c.app)
    assert getattr(c.app.state, "voice", None) is None and getattr(c.app.state, "clips", None) is None
    monkeypatch.setattr(speech, "voice_for", lambda cfg: made())
    monkeypatch.setattr(speech, "ready", lambda cfg: None)
    assert c.get("/api/aloud/voices").json()["voices"] == ["af_heart", "am_michael", "bf_emma"]
    assert c.app.state.voice is not None
