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
from factotum.aloud import clips as K, session as S, tune as TUNE
from factotum.api import create_app

TUNE_DEFAULTS = TUNE.page({})          # the fixture config carries the defaults (test_aloud_tune pins that)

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


def test_a_long_say_keeps_its_tail():
    """Fix round 1: `speakable` runs with a wide cap before `sentences` splits, so a whole `say` over 600 characters is
    said to its end, each piece at most 600."""
    ss = [f"Sentence {w} " + " ".join([w] * 29) + "." for w in ("alpha", "bravo", "charlie", "delta", "echo")]
    say = " ".join(ss)
    assert 900 < len(say) < 1000
    ps = K.parts({"spoken": {"say": say, "basis": "", "question": "Keep it?"}})
    says = [t for p, t in ps if p == "say"]
    assert len(says) == 5 and all(len(t) <= 600 for t in says)
    assert "echo echo" in " ".join(says) and says[-1].startswith("Sentence echo")
    assert ps[-1] == ("question", "Keep it?")


def test_empty_parts_are_left_out():
    assert K.parts(None) == [] and K.parts({}) == []
    assert K.parts({"spoken": {"say": "Keep this.", "basis": "", "question": ""}}) == [("say", "Keep this.")]


def test_a_clip_id_is_the_voice_and_the_text():
    a = K.clip_id("af_heart", "wav", "Keep it?")
    assert len(a) == 24 and all(c in "0123456789abcdef" for c in a)
    assert a == K.clip_id("af_heart", "wav", "Keep it?") != K.clip_id("bf_emma", "wav", "Keep it?") != K.clip_id("af_heart", "wav", "Keep it.")


def test_clip_id_covers_the_format():
    assert K.clip_id("af_heart", "wav", "Keep it?") != K.clip_id("af_heart", "mp3", "Keep it?")


def test_clips_store_the_format_they_were_asked_in():
    fmt = ["wav"]
    c = K.Clips(lambda t, v, f: f"{f}:{t}".encode(), fmt=lambda: fmt[0])
    a = c.request(["Keep it."], "af_heart")[0]
    fmt[0] = "mp3"
    b = c.request(["Keep it."], "af_heart")[0]
    assert a != b and c.get(a) == b"wav:Keep it." and c.get(b) == b"mp3:Keep it."
    assert c.fmt_of(a) == "wav" and c.fmt_of(b) == "mp3"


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


class Fatal(Exception):
    pass


def test_a_fatal_failure_fails_the_queue_and_the_next_request_is_made_at_once():
    """Fix round 1: the reviewer's probe. Five clips queued over a make that fails after 0.5 s as the worker would; once
    the first fails with a fatal error the other four fail with it at once, and a sixth asked for when the worker
    works again is made within a second."""
    broken, calls = [True], []

    def make(t, v):
        calls.append(t)
        if broken[0]:
            time.sleep(0.5)
            raise Fatal("the reading voice took longer than 0.5 s")
        return b"RIFF" + t.encode()
    c = K.Clips(make, is_fatal=lambda e: isinstance(e, Fatal))
    ids = c.request([f"Clip {i}." for i in range(5)], "af_heart")
    t = time.monotonic()
    for i in ids:
        with pytest.raises(K.ClipFailed, match="took longer than 0.5 s"):
            c.get(i, 5)
    assert time.monotonic() - t < 1.5 and calls == ["Clip 0."]
    broken[0] = False
    (six,) = c.request(["Clip 5."], "af_heart")
    assert c.get(six, 1.0) == b"RIFFClip 5."
    assert c.request(["Clip 1."], "af_heart") == ids[1:2] and c.get(ids[1], 1.0) == b"RIFFClip 1."   # made again on request


def test_a_refused_clip_fails_alone():
    calls = []

    def make(t, v):
        calls.append(t)
        if t == "Bad.":
            raise ValueError("unknown voice")
        return b"RIFF"
    c = K.Clips(make, is_fatal=lambda e: isinstance(e, Fatal))
    a, b = c.request(["Bad.", "Good."], "af_heart")
    with pytest.raises(K.ClipFailed):
        c.get(a, 5)
    assert c.get(b, 5) == b"RIFF" and calls == ["Bad.", "Good."]


def test_clear_queue_drops_what_is_only_queued():
    go, calls = threading.Event(), []

    def make(t, v):
        calls.append(t)
        go.wait(5)
        return b"RIFF"
    c = K.Clips(make)
    a, b, d = c.request(["One.", "Two.", "Three."], "af_heart")
    assert _until(lambda: calls == ["One."])
    c.clear_queue()
    with pytest.raises((KeyError, K.ClipFailed)):
        c.get(b, 0.5)
    go.set()
    assert c.get(a, 5) == b"RIFF"                                 # the one being made is not failed
    assert c.drain(5) and calls == ["One."]
    with pytest.raises(KeyError):
        c.get(d, 0.1)
    assert c.request(["Two."], "af_heart") == [b] and c.get(b, 5) == b"RIFF"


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

    def ear(cmd=SILENT, **k):
        e = speech.Ear(cmd, **k)
        voices.append(e)
        return e
    voice.apps = apps
    voice.ear = ear
    yield voice
    for app in apps:
        for t in list(getattr(app.state, "aloud_jobs", [])):
            t.join(10)
        c = getattr(app.state, "clips", None)
        if c is not None:
            c.drain(10)
        for v in (getattr(app.state, "voice", None), getattr(app.state, "ear", None)):
            if v is not None and v not in voices:
                voices.append(v)
    for v in voices:
        v.stop()


@pytest.fixture
def client(cfg, tmp_path, made):
    c = TestClient(create_app(cfg, db_path=str(tmp_path / "a.db")))
    made.apps.append(c.app)
    c.app.state.voice = made()
    c.app.state.ear = made.ear()          # a start warms the ear when listening is ready: the silent engine, never the owner's install
    return c


def _on(client, monkeypatch, n=3):
    monkeypatch.setattr(speech, "ready", lambda cfg: None)
    monkeypatch.setattr(speech, "ear_ready", lambda cfg: None)      # never the owner's speech install, whatever this machine holds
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
                                               "error": None, "voice": "af_heart", "live": None,
                                               "listen": False, "listen_why": S.OFF, "ear_error": None, "sentences": True, "sentences_why": None, "tune": TUNE_DEFAULTS,
                                               "assist": False, "assist_why": S.OFF}
    r = client.post("/api/aloud/start", json={"device": "Desk"})
    assert r.status_code == 400 and r.json() == {"detail": S.OFF}
    assert client.get("/api/review/pass/now").json()["aloud"] is None


def test_start_speak_hear_said_stop(client, monkeypatch):
    v = _on(client, monkeypatch)
    got = client.get("/api/aloud").json()
    assert got == {"enabled": True, "ready": True, "why": None, "error": None, "voice": "af_heart", "live": None,
                   "listen": True, "listen_why": None, "ear_error": None, "sentences": True, "sentences_why": None, "tune": TUNE_DEFAULTS,
                   "assist": True, "assist_why": None}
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
    for path in ("abc", "0" * 23, "G" * 24, "0" * 25, "0" * 24):
        a = client.get(f"/api/aloud/audio/{path}")
        assert a.status_code == 404 and a.headers["cache-control"] == "no-store", path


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
    assert a.status_code == 503 and "zz_none" in a.json()["detail"] and a.headers["cache-control"] == "no-store"
    a = client.get("/api/aloud/audio/abc")
    assert a.status_code == 404 and a.headers["cache-control"] == "no-store"
    got = client.get("/api/aloud").json()
    assert got["ready"] is True and got["why"] is None and got["error"] is None   # one unknown voice is not "speech is not ready"


def test_a_hung_worker_answers_503_in_time(client, monkeypatch, made):
    _on(client, monkeypatch)
    client.app.state.voice = made([sys.executable, "-c", HUNG], call_timeout_s=0.5)
    sid = client.post("/api/aloud/start", json={"device": "Desk"}).json()["session"]["id"]
    (c,) = client.post("/api/aloud/speak", json={"session_id": sid, "say": "paused"}).json()["clips"]
    t = time.monotonic()
    a = client.get(f"/api/aloud/audio/{c['id']}")
    assert a.status_code == 503 and time.monotonic() - t < 4 and a.headers["cache-control"] == "no-store"
    assert a.json()["detail"] == "the reading voice took longer than 0.5 s"
    assert client.app.state.voice.running is False                 # the hung worker was killed: the next call starts a fresh one
    got = client.get("/api/aloud").json()
    assert got["error"] == "the reading voice took longer than 0.5 s" and got["ready"] is True and got["why"] is None


def test_after_a_hung_worker_the_queue_fails_and_a_fresh_worker_answers_at_once(client, monkeypatch, made):
    """Fix round 1: every clip queued behind the one that hung fails with it, and the next request starts a fresh worker
    (here the silent one) instead of waiting behind a timeout per queued clip."""
    v = _on(client, monkeypatch)
    client.app.state.voice = made([sys.executable, "-c", HUNG], call_timeout_s=0.5)
    sid = client.post("/api/aloud/start", json={"device": "Desk"}).json()["session"]["id"]
    cl = client.post("/api/aloud/speak", json={"session_id": sid, "key": v["cursor_key"]}).json()["clips"]
    assert len(cl) >= 2
    first = client.get(f"/api/aloud/audio/{cl[0]['id']}")
    assert first.status_code == 503 and first.json()["detail"] == "the reading voice took longer than 0.5 s"
    t = time.monotonic()
    for c in cl[1:]:
        a = client.get(f"/api/aloud/audio/{c['id']}")
        assert a.status_code == 503 and a.json()["detail"] == "the reading voice took longer than 0.5 s"
    assert time.monotonic() - t < 0.5                               # failed already, not each after its own timeout
    client.app.state.voice = made()
    t = time.monotonic()
    (c,) = client.post("/api/aloud/speak", json={"session_id": sid, "say": "paused"}).json()["clips"]
    a = client.get(f"/api/aloud/audio/{c['id']}")
    assert a.status_code == 200 and a.content.startswith(b"RIFF") and time.monotonic() - t < 3


def test_a_stop_drops_the_clips_queued_ahead(client, monkeypatch):
    v = _on(client, monkeypatch)
    go, calls = threading.Event(), []
    client.app.state.clips = K.Clips(lambda t, vo: calls.append(t) or go.wait(5) and b"RIFF")
    sid = client.post("/api/aloud/start", json={"device": "Desk"}).json()["session"]["id"]
    cl = client.post("/api/aloud/speak", json={"session_id": sid, "key": v["cursor_key"]}).json()["clips"]
    assert len(cl) >= 2 and _until(lambda: len(calls) == 1)
    assert client.post("/api/aloud/stop", json={"session_id": sid, "why": "stopped"}).json() == {"ended": True}
    go.set()
    assert client.app.state.clips.drain(5) and len(calls) == 1      # nothing queued is made after the stop


def test_a_session_id_out_of_range_is_a_bad_body(client, monkeypatch):
    _on(client, monkeypatch)
    for path, body in (("speak", {"say": "paused"}), ("said", {"key": "t:1"}), ("stop", {"why": "stopped"})):
        for sid in (2 ** 63, 0, -1):
            r = client.post(f"/api/aloud/{path}", json=dict(body, session_id=sid))
            assert r.status_code in (400, 422), (path, sid, r.status_code)
    assert _free(client)


def test_voices_and_the_sample_need_no_session(client, monkeypatch):
    monkeypatch.setattr(speech, "ready", lambda cfg: None)
    monkeypatch.setattr(speech, "voice_names", lambda cfg: ["af_heart", "am_michael", "bf_emma"])
    assert client.get("/api/aloud/voices").json() == {"voices": ["af_heart", "am_michael", "bf_emma"], "voice": "af_heart", "why": None}
    assert client.app.state.voice.started == 0                     # listing the voices starts no worker; the sample does
    s = client.post("/api/aloud/sample", json={"voice": "bf_emma"}).json()
    assert [(c["part"], c["text"]) for c in s["clips"]] == [("sample", S.SAID["sample"])]
    assert s["clips"][0]["id"] == K.clip_id("bf_emma", "wav", S.SAID["sample"])
    assert client.get(f"/api/aloud/audio/{s['clips'][0]['id']}").content.startswith(b"RIFF")
    assert client.post("/api/aloud/sample", json={}).json()["clips"][0]["id"] == K.clip_id("af_heart", "wav", S.SAID["sample"])
    assert client.post("/api/aloud/sample", json={"voice": "Not A Voice"}).status_code == 400


def test_voices_and_the_sample_say_why_when_speech_is_not_ready(client, monkeypatch):
    monkeypatch.setattr(speech, "ready", lambda cfg: "Speech is not installed.")
    assert client.get("/api/aloud/voices").json() == {"voices": [], "voice": "af_heart", "why": "Speech is not installed."}
    r = client.post("/api/aloud/sample", json={})
    assert r.status_code == 400 and r.json() == {"detail": "Speech is not installed."}
    assert client.app.state.voice.started == 0


def test_voices_say_why_when_the_file_cannot_be_listed(client, monkeypatch, tmp_path):
    """Fix pass 2026-11-21, item 1: speech ready, but the voices file is not a zip: no voices, the sentence, no worker."""
    monkeypatch.setenv("HOME", str(tmp_path))                     # never the machine's own voices file
    monkeypatch.setattr(speech, "ready", lambda cfg: None)
    k = speech.paths({})["kokoro"]                                # the suite's speech home (conftest), as the fixture config resolves it
    k.mkdir(parents=True)
    (k / "voices-v1.0.bin").write_bytes(b"not a zip")
    got = client.get("/api/aloud/voices").json()
    assert got == {"voices": [], "voice": "af_heart", "why": "The reading voices could not be listed from the model's voices file."}
    assert client.app.state.voice.started == 0


def test_settings_opening_with_the_feature_off_starts_no_worker(cfg, tmp_path, monkeypatch, made):
    """Fix pass 2026-11-21, item 1: what Settings asks for (GET /api/aloud and /api/aloud/voices) with Review aloud off
    lists the voices from the file and starts nothing."""
    import zipfile
    k = tmp_path / "kokoro"
    k.mkdir()
    with zipfile.ZipFile(k / "voices-v1.0.bin", "w") as z:
        for m in ("bf_emma.npy", "af_heart.npy"):
            z.writestr(m, b"")
    cfg = dict(cfg, speech=dict(cfg["speech"], models=str(k)))
    monkeypatch.setattr(speech, "ready", lambda cfg: None)
    c = TestClient(create_app(cfg, db_path=str(tmp_path / "a.db")))
    made.apps.append(c.app)
    c.app.state.voice = made()
    assert c.get("/api/aloud").json()["enabled"] is False
    assert c.get("/api/aloud/voices").json() == {"voices": ["af_heart", "bf_emma"], "voice": "af_heart", "why": None}
    assert c.app.state.voice.started == 0 and not c.app.state.voice.running and c.app.state.aloud_jobs == []


def test_a_worker_failure_is_error_and_leaves_the_start_ready(client, monkeypatch, made, tmp_path):
    """Fix pass 2026-11-21, item 2: `ready` and `why` are static; the worker's newest failure is `error`, and a start
    (which warms the worker) is the retry."""
    _on(client, monkeypatch)
    v = client.app.state.voice = made([str(tmp_path / "no-python")])
    with pytest.raises(speech.SpeechError):
        v.warm()
    got = client.get("/api/aloud").json()
    assert got["ready"] is True and got["why"] is None and "could not start" in got["error"]
    assert client.post("/api/aloud/start", json={"device": "Desk"}).status_code == 200
    for t in list(client.app.state.aloud_jobs):
        t.join(10)
    assert "could not start" in client.get("/api/aloud").json()["error"]
    client.app.state.voice.cmd = list(SILENT)                      # speech works again: the start's warm clears it
    sid = client.post("/api/aloud/start", json={"device": "Desk"}).json()["session"]["id"]
    for t in list(client.app.state.aloud_jobs):
        t.join(10)
    assert client.get("/api/aloud").json()["error"] is None and S.live(client.app.state.conn)["id"] == sid


def test_speak_and_said_build_the_entry_outside_any_transaction(client, monkeypatch):
    """Fix pass 2026-11-21, item 3: the entry (the whole queue) is built after the touch has committed, with SQLite's
    write lock free, so a decision posted right after `said` does not wait behind it."""
    from factotum import review_pass
    v = _on(client, monkeypatch)
    sid = client.post("/api/aloud/start", json={"device": "Desk"}).json()["session"]["id"]
    real, calls = review_pass.entry, []

    def spy(conn, *a, **k):
        calls.append((conn.in_transaction, _free(client)))
        return real(conn, *a, **k)
    monkeypatch.setattr(review_pass, "entry", spy)
    key = v["cursor_key"]
    assert client.post("/api/aloud/speak", json={"session_id": sid, "key": key}).status_code == 200
    assert client.post("/api/aloud/said", json={"session_id": sid, "key": key}).json() == {"said": True}
    assert calls == [(False, True), (False, True)] and _free(client)
    assert client.app.state.conn.execute("SELECT items_read FROM aloud_sessions WHERE id = ?", (sid,)).fetchone()[0] == 1


def test_a_session_ended_while_said_builds_the_entry_answers_409(client, monkeypatch):
    """The second short write of `said` checks the session again: a stop between the two writes is a 409 and nothing
    is recorded."""
    from factotum import review_pass
    v = _on(client, monkeypatch)
    sid = client.post("/api/aloud/start", json={"device": "Desk"}).json()["session"]["id"]
    real = review_pass.entry

    def stop_meanwhile(conn, *a, **k):
        o = sqlite3.connect(conn.execute("PRAGMA database_list").fetchone()[2])
        o.execute("UPDATE aloud_sessions SET ended_at = '2026-11-21T00:00:00', end_why = 'stopped' WHERE id = ?", (sid,))
        o.commit()
        o.close()
        return real(conn, *a, **k)
    monkeypatch.setattr(review_pass, "entry", stop_meanwhile)
    r = client.post("/api/aloud/said", json={"session_id": sid, "key": v["cursor_key"]})
    assert r.status_code == 409 and r.json()["why"] == "stopped" and _free(client)
    assert client.app.state.conn.execute("SELECT COUNT(*) FROM aloud_read").fetchone()[0] == 0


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
    (clip,) = c.post("/api/aloud/sample", json={}).json()["clips"]
    assert getattr(c.app.state, "clips", None) is not None
    assert c.get(f"/api/aloud/audio/{clip['id']}").content.startswith(b"RIFF")
    assert c.app.state.voice is not None and c.app.state.voice.started == 1


def test_a_reply_clip_is_made_before_the_items_clips_queued_ahead():
    """B6: a Claude reply's sentences (`front`) go ahead of an item's clips made ahead, in their own order."""
    go, calls = threading.Event(), []

    def make(t, v):
        calls.append(t)
        go.wait(5)
        return b"RIFF"
    c = K.Clips(make)
    c.request(["Busy."], "af_heart")
    assert _until(lambda: calls == ["Busy."])
    c.request(["Item one.", "Item two."], "af_heart")
    c.request(["Reply one."], "af_heart", front=True)
    c.request(["Reply two."], "af_heart", front=True)
    c.request(["Item two."], "af_heart", front=True)                  # an item clip asked again as a reply's: moved up behind them
    go.set()
    assert c.drain(5)
    assert calls == ["Busy.", "Reply one.", "Reply two.", "Item two.", "Item one."]


def test_audio_route_type_follows_the_format(client, monkeypatch):
    v = _on(client, monkeypatch)
    sid = client.post("/api/aloud/start", json={"device": "Desk"}).json()["session"]["id"]

    def first_clip():
        client.app.state.clips = None
        sp = client.post("/api/aloud/speak", json={"session_id": sid, "key": v["cursor_key"]}).json()
        return client.get(f"/api/aloud/audio/{sp['clips'][0]['id']}")
    a = first_clip()
    assert a.headers["content-type"] == "audio/wav" and a.content.startswith(b"RIFF")
    import factotum.config as Cfg
    real = Cfg.get
    monkeypatch.setattr(Cfg, "get", lambda cfg, key, default=None: "mp3" if key == "speech.clip_format" else real(cfg, key, default))
    b = first_clip()
    assert b.status_code == 200 and b.headers["content-type"] == "audio/mpeg" and b.content[:2] == b"\xff\xfb"


def test_start_route_warms_only_with_sentences_on(client, monkeypatch):
    """Stage 5, task 4: a start warms the assistant's process (on a job thread, after the commit) only with sentences on and
    Claude not found unable to run today; the keeper is begun either way."""
    from datetime import date
    from factotum.aloud import assistant as A
    from factotum.claude import runner
    _on(client, monkeypatch)
    calls, begun = [], []
    monkeypatch.setattr(A.Assistant, "warm", lambda self, sid: calls.append(sid))
    monkeypatch.setattr(client.app.state.keeper, "begin", lambda: begun.append(1))

    def start():
        sid = client.post("/api/aloud/start", json={"device": "Desk"}).json()["session"]["id"]
        for t in list(client.app.state.aloud_jobs):
            t.join(10)
        return sid
    s1 = start()
    assert calls == [s1] and len(begun) == 1
    assert client.put("/api/settings", json={"values": {"review.aloud.sentences": False}}).status_code == 200
    start()
    assert calls == [s1] and len(begun) == 2
    assert client.put("/api/settings", json={"values": {"review.aloud.sentences": True}}).status_code == 200
    c = client.app.state.conn
    runner.note_unavailable(c, "aloud_turn", "signed_out", date.today())
    c.commit()
    start()
    assert calls == [s1] and len(begun) == 3


def test_shutdown_stops_both_workers(cfg, tmp_path, monkeypatch, made):
    """Part 5, task 7: the service stops, and the reading voice and the listening model are stopped with it (each on a
    thread joined at most speech.STOP_GRACE_S + 1 s), the clips queued ahead dropped first, the keeper stopped, the
    assistant ended as before; a stop that hangs or raises holds nothing past that bound and the handler never raises."""
    class Fake:
        def __init__(self, how=None):
            self.how, self.stops, self.release = how, [], threading.Event()

        def stop(self):
            self.stops.append(time.monotonic())
            if self.how == "hang":
                self.release.wait(30)
            if self.how == "raise":
                raise RuntimeError("the worker would not stop")

    class Clips:
        cleared = 0

        def clear_queue(self):
            Clips.cleared += 1

    class Asst:
        ended = []

        def end(self, why, keep=None, final=False, only=None):
            Asst.ended.append((why, final))

    def shut(voice, ear):
        c = TestClient(create_app(cfg, db_path=str(tmp_path / f"s{len(Asst.ended)}.db")))
        made.apps.append(c.app)
        c.app.state.voice, c.app.state.ear, c.app.state.clips, c.app.state.assistant = voice, ear, Clips(), Asst()
        t0 = time.monotonic()
        for h in c.app.router.on_shutdown:
            h()
        took = time.monotonic() - t0
        c.app.state.voice = c.app.state.ear = c.app.state.clips = c.app.state.assistant = None   # fakes: nothing for `made` to stop
        return took
    v, e = Fake(), Fake()
    assert shut(v, e) < 1.5
    assert len(v.stops) == 1 and len(e.stops) == 1 and Clips.cleared == 1 and Asst.ended == [("restart", True)]
    monkeypatch.setattr(speech, "STOP_GRACE_S", 0.3)
    hung, ear = Fake("hang"), Fake()
    took = shut(hung, ear)
    assert took < 0.3 + 1 + 0.7, took                                # the bound holds; the hung stop is left to its daemon thread
    assert len(hung.stops) == 1 and len(ear.stops) == 1 and Clips.cleared == 2 and len(Asst.ended) == 2
    hung.release.set()
    raises, ear2 = Fake("raise"), Fake()
    assert shut(raises, ear2) < 1.5                                    # never raises; the other worker is still stopped
    assert len(raises.stops) == 1 and len(ear2.stops) == 1 and len(Asst.ended) == 3
    assert shut(None, None) < 1.5                                     # nothing made: nothing to stop


def test_a_warm_job_after_the_shutdown_starts_nothing(client, monkeypatch):
    """M6: a start's warm job whose thread first runs after the shutdown makes no new assistant and starts no `claude`: the
    shutdown sets `app.state.shutting_down` first, and `_assistant()` then hands out a stopped one, never stored."""
    from factotum.aloud import assistant as A
    _on(client, monkeypatch)
    starts = []
    monkeypatch.setattr(A.Assistant, "_start", lambda self, *a, **k: starts.append(a) or (_ for _ in ()).throw(RuntimeError("started")))
    assert client.app.state.assistant is None and client.app.state.shutting_down is False
    for h in client.app.router.on_shutdown:
        h()
    assert client.app.state.shutting_down is True
    r = client.post("/api/aloud/start", json={"device": "Desk"})         # its warm job runs after the shutdown
    assert r.status_code == 200
    for t in list(client.app.state.aloud_jobs):
        t.join(10)
    assert starts == [] and client.app.state.assistant is None


# --- S5: a clip whose MP3 could not be made falls back to WAV, said once -------------------------------------------

def _mp3_refused(calls, fatal=False):
    def make(t, v, f):
        calls.append(f)
        if f == "mp3":
            raise (speech.SpeechError if fatal else speech.Refused)("mp3 could not be made: no lame here")
        return b"RIFF" + t.encode()
    return make


def test_a_clip_whose_mp3_fails_falls_back_to_wav_and_says_so_once():
    calls = []
    c = K.Clips(_mp3_refused(calls), fmt=lambda: "mp3", is_fatal=lambda e: isinstance(e, speech.SpeechError) and not isinstance(e, speech.Refused))
    a, b = c.request(["Keep it.", "Drop it."], "af_heart")
    assert a == K.clip_id("af_heart", "mp3", "Keep it.")              # the id still covers the format asked
    assert c.get(a, 5) == b"RIFFKeep it." and c.get(b, 5) == b"RIFFDrop it."
    assert c.fmt_of(a) == "wav" and c.fmt_of(b) == "wav" and K.CLIP_TYPES[c.fmt_of(a)] == "audio/wav"
    assert calls == ["mp3", "wav", "mp3", "wav"]                     # each clip tries MP3 first, then WAV for that clip
    assert c.mp3_error == K.MP3_FELL_BACK.format(why="mp3 could not be made: no lame here")
    assert c.request(["Keep it."], "af_heart") == [a] and calls == ["mp3", "wav", "mp3", "wav"]   # made once, kept as WAV
    ok = K.Clips(lambda t, v, f: b"\xff\xfb" + t.encode(), fmt=lambda: "mp3")
    ok.mp3_error = "an older failure"
    x = ok.request(["Fine."], "af_heart")[0]
    assert ok.get(x, 5) == b"\xff\xfbFine." and ok.fmt_of(x) == "mp3" and ok.mp3_error is None   # an MP3 made clears it


def test_a_fatal_failure_on_an_mp3_clip_does_not_fall_back():
    calls = []
    c = K.Clips(_mp3_refused(calls, fatal=True), fmt=lambda: "mp3", is_fatal=lambda e: isinstance(e, speech.SpeechError) and not isinstance(e, speech.Refused))
    a = c.request(["Keep it."], "af_heart")[0]
    with pytest.raises(K.ClipFailed):
        c.get(a, 5)
    assert calls == ["mp3"] and c.mp3_error is None and c.fmt_of(a) == "mp3"


def test_the_fallback_reaches_the_audio_route_and_get_aloud_once(client, monkeypatch):
    _on(client, monkeypatch)
    calls = []
    store = client.app.state.clips = K.Clips(_mp3_refused(calls), fmt=lambda: "mp3")
    ids = store.request(["Keep it.", "Drop it.", "Later."], "af_heart")
    for cid in ids:
        r = client.get(f"/api/aloud/audio/{cid}")
        assert r.status_code == 200 and r.headers["content-type"] == "audio/wav" and r.content.startswith(b"RIFF")
    st = client.get("/api/aloud").json()
    assert st["error"] == K.MP3_FELL_BACK.format(why="mp3 could not be made: no lame here")   # one sentence, not one per clip
    client.app.state.voice.last_error = "the reading voice could not start"
    assert client.get("/api/aloud").json()["error"] == "the reading voice could not start"   # the worker's own failure first
    client.app.state.voice.last_error = None
    client.app.state.clips = None
    assert client.get("/api/aloud").json()["error"] is None


def test_mp3_error_is_set_only_when_the_wav_retry_of_that_clip_succeeds():
    """N2 (last round): the WAV retry succeeding is the proof the fault was the MP3 encoding; only then is `mp3_error` set."""
    calls = []
    c = K.Clips(_mp3_refused(calls), fmt=lambda: "mp3")
    c.mp3_error = None
    a = c.request(["Keep it."], "af_heart")[0]
    assert c.get(a, 5) == b"RIFFKeep it." and c.fmt_of(a) == "wav"
    assert c.mp3_error == K.MP3_FELL_BACK.format(why="mp3 could not be made: no lame here")


def test_a_clip_whose_wav_retry_fails_too_is_the_clips_own_failure():
    """N2 (last round): an MP3 refusal that the WAV retry repeats is not about MP3: the clip fails as it did before the
    fallback existed (its first error, its format as asked) and `mp3_error` stays as it was."""
    calls = []

    def make(t, v, f):
        calls.append(f)
        raise speech.Refused("the reading voice has no such voice")
    c = K.Clips(make, fmt=lambda: "mp3", is_fatal=lambda e: isinstance(e, speech.SpeechError) and not isinstance(e, speech.Refused))
    a = c.request(["Keep it."], "af_heart")[0]
    with pytest.raises(K.ClipFailed, match="no such voice"):
        c.get(a, 5)
    assert calls == ["mp3", "wav"] and c.mp3_error is None and c.fmt_of(a) == "mp3"
    c.mp3_error = "an earlier fallback"
    b = c.request(["Drop it."], "af_heart")[0]
    with pytest.raises(K.ClipFailed):
        c.get(b, 5)
    assert c.mp3_error == "an earlier fallback"                     # left as it was
