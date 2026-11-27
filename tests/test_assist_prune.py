"""The assistant, stage 2B, Task 3: the nightly pruning of what a voice session leaves beside its turns (Planner's call 11,
Review Focus 8). `review.aloud.turns_keep_days` (file-only, 90, at least 31, 0 never) also bounds a session's chat thread
with its messages, `assistant_seen`, `assistant_read`, and its ENDED walks of kind `list` / `one` with their items: each only
for a session that ENDED before the cut. Never a live session, a session ended within the cut, a session that never
ended, Review's walks, or a chat thread of any other origin. No Claude, no speech."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from factotum import chat, kinds, usage, walk  # noqa: F401 — kinds registers the walk kinds
from factotum.aloud import convo, report as R, session as S
from factotum.db import begin_write, connect, init_db

NOW = datetime(2026, 11, 24, 12, 0, tzinfo=timezone.utc)


def _iso(days_ago, now=NOW):
    return (now - timedelta(days=days_ago)).replace(microsecond=0).isoformat()


def _session(c, *, ended_ago=None, started_ago=None, last_ago=None, now=NOW, device="Phone"):
    started = started_ago if started_ago is not None else (ended_ago if ended_ago is not None else 0) + 0.1
    cur = c.execute("INSERT INTO aloud_sessions (started_at, device, last_at, ended_at, end_why, mode, assist_ok, walks_open) "
                    "VALUES (?, ?, ?, ?, ?, 'assist', 1, 1)",
                    (_iso(started, now), device, _iso(last_ago if last_ago is not None else (ended_ago or 0), now),
                     _iso(ended_ago, now) if ended_ago is not None else None, "stopped" if ended_ago is not None else None))
    return cur.lastrowid


def _thread(c, sid, n=2):
    begin_write(c)
    for i in range(1, n + 1):
        convo.record(c, sid, i, heard=f"words {i}", said=f"Said {i}.", by="typed", about=None, via="typed")
    c.commit()
    return c.execute("SELECT thread_id FROM aloud_sessions WHERE id = ?", (sid,)).fetchone()[0]


def _seen_read(c, sid):
    c.execute("INSERT INTO assistant_seen (session_id, task_id, how, at) VALUES (?, 1, 'view', ?)", (sid, _iso(1)))
    c.execute("INSERT INTO assistant_read (session_id, seq, kind, label, ref, at) VALUES (?, 1, 'mail', 'a mail', 'm1', ?)", (sid, _iso(1)))


def _walk(c, kind, sid, ended_ago=None, keys=("t:1", "t:2"), now=NOW):
    wid = c.execute("INSERT INTO walks (kind, session_id, day, started_at, ended_at, end_why) VALUES (?, ?, '2026-08-01', ?, ?, ?)",
                    (kind, sid, _iso(200, now), _iso(ended_ago, now) if ended_ago is not None else None,
                     "session_ended" if ended_ago is not None else None)).lastrowid
    for i, k in enumerate(keys):
        c.execute("INSERT INTO walk_items (walk_id, key, pos, kind, added_at) VALUES (?, ?, ?, 'task', ?)", (wid, k, i, _iso(200, now)))
    return wid


def _counts(c, table, col, ids):
    q = f"SELECT COUNT(*) FROM {table} WHERE {col} IN ({','.join('?' * len(ids))})"
    return c.execute(q, list(ids)).fetchone()[0]


@pytest.fixture
def db(tmp_path):
    c = connect(tmp_path / "prune.db")
    init_db(c)
    for i in (1, 2):
        c.execute("INSERT INTO tasks (id, name, status, created_at, edited_at) VALUES (?, ?, 'open', ?, ?)", (i, f"Task {i}", _iso(300), _iso(300)))
    c.commit()
    yield c
    c.close()


def _world(c, now=NOW, open_one="live"):
    """Every kind of session and walk the rule must tell apart; answers the ids by name. One session at most is open
    (`idx_aloud_live`): `live` (started two days ago, active now) or `orphan` (never ended, quiet for 200 days: the next
    start ends it), named `live` either way."""
    w = {"open_one": open_one}
    w["live"] = (_session(c, started_ago=2, last_ago=0, now=now) if open_one == "live"
                 else _session(c, started_ago=200, last_ago=200, now=now))
    w["recent"] = _session(c, ended_ago=10, now=now)
    w["old"] = _session(c, ended_ago=100, now=now)
    w["late"] = _session(c, ended_ago=10, now=now)                              # ended within the cut; names a thread that is gone
    w["quiet"] = _session(c, ended_ago=5, now=now)                              # ended within the cut, never recorded a turn: no thread
    c.commit()
    for k in ("live", "recent", "old"):
        w[f"{k}_thread"] = _thread(c, w[k])
        _seen_read(c, w[k])
    c.execute("UPDATE aloud_sessions SET thread_id = 99999 WHERE id = ?", (w["late"],))
    w["live_list"] = _walk(c, "list", w["live"], now=now)                       # a live walk of the live session
    w["live_old_one"] = _walk(c, "one", w["live"], ended_ago=100, now=now)      # long ended, but its session is live
    w["recent_list"] = _walk(c, "list", w["recent"], ended_ago=10, now=now)
    w["recent_old_one"] = _walk(c, "one", w["recent"], ended_ago=100, now=now)  # long ended, but its session ended within the cut
    w["old_list"] = _walk(c, "list", w["old"], ended_ago=100, now=now)
    w["old_one"] = _walk(c, "one", w["old"], ended_ago=100, now=now)
    w["old_late_one"] = _walk(c, "one", w["old"], ended_ago=5, now=now)         # its session ended long ago, the walk only lately
    w["live_list2"] = _walk(c, "list", w["live"], ended_ago=150, now=now)       # another long-ended walk of the open session
    w["review"] = _walk(c, "review", None, ended_ago=100, now=now)              # Review's pass: never pruned, whatever its age
    w["chat"] = c.execute("INSERT INTO chat_threads (title, origin, created_at) VALUES ('Old chat', NULL, ?)", (_iso(400, now),)).lastrowid
    c.execute("INSERT INTO chat_messages (thread_id, role, text, created_at) VALUES (?, 'user', 'hi', ?)", (w["chat"], _iso(400, now)))
    w["lone"] = c.execute("INSERT INTO chat_threads (title, origin, created_at) VALUES ('Spoken session', 'assistant', ?)", (_iso(400, now),)).lastrowid
    c.execute("INSERT INTO chat_messages (thread_id, role, text, created_at) VALUES (?, 'user', 'hi', ?)", (w["lone"], _iso(400, now)))
    w["review_thread"] = c.execute("INSERT INTO chat_threads (title, origin, task_id, created_at) VALUES ('Card', 'review', 1, ?)", (_iso(400, now),)).lastrowid
    c.execute("INSERT INTO chat_messages (thread_id, role, text, created_at) VALUES (?, 'user', 'hi', ?)", (w["review_thread"], _iso(400, now)))
    c.commit()
    return w


def _snapshot(c):
    out = {}
    for t, key in (("chat_threads", "id"), ("chat_messages", "id"), ("assistant_seen", "session_id, task_id"),
                   ("assistant_read", "id"), ("walks", "id"), ("walk_items", "walk_id, key"), ("aloud_sessions", "id")):
        out[t] = [tuple(r) for r in c.execute(f"SELECT * FROM {t} ORDER BY {key}")]
    return out


@pytest.mark.parametrize("open_one", ["live", "orphan"])
def test_pruning_touches_only_ended_sessions_older_than_the_cut(db, open_one):
    c = db
    w = _world(c, open_one=open_one)
    before = _snapshot(c)
    got = R.prune_assistant(c, 90, now=NOW)
    c.commit()
    assert got == {"threads": 1, "messages": 4, "seen": 1, "read": 1, "walks": 2, "stats": 0}   # "stats" (task stats 1v, moved on purpose): assistant_stats joined ASSISTANT_PRUNED; this world writes none
    gone_threads = {w["old_thread"]}
    assert {r[0] for r in before["chat_threads"]} - {r[0] for r in c.execute("SELECT id FROM chat_threads")} == gone_threads
    assert _counts(c, "chat_messages", "thread_id", [w["old_thread"]]) == 0
    for k in ("live", "recent"):
        assert _counts(c, "chat_messages", "thread_id", [w[f"{k}_thread"]]) == 4, k
        assert _counts(c, "assistant_seen", "session_id", [w[k]]) == 1, k
        assert _counts(c, "assistant_read", "session_id", [w[k]]) == 1, k
    assert _counts(c, "assistant_seen", "session_id", [w["old"]]) == 0 and _counts(c, "assistant_read", "session_id", [w["old"]]) == 0
    for k in ("chat", "review_thread", "lone"):
        assert _counts(c, "chat_messages", "thread_id", [w[k]]) == 1, k     # another origin, or a session thread no ended session names
    left = {r[0] for r in c.execute("SELECT id FROM walks")}
    assert left == {w[k] for k in ("live_list", "live_old_one", "recent_list", "recent_old_one", "old_late_one", "live_list2", "review")}
    assert _counts(c, "walk_items", "walk_id", [w["old_list"], w["old_one"]]) == 0
    assert _counts(c, "walk_items", "walk_id", [w["review"], w["old_late_one"], w["live_list"]]) == 6
    sess = {r[0]: r[1] for r in c.execute("SELECT id, thread_id FROM aloud_sessions")}
    assert sess[w["old"]] is None                                           # the pruned thread is named nowhere
    assert sess[w["late"]] == 99999                                         # a session ended within the cut: untouched
    assert all(sess[w[k]] == w[f"{k}_thread"] for k in ("live", "recent"))
    after = _snapshot(c)
    keep_sessions = [r for r in before["aloud_sessions"] if r[0] != w["old"]]
    assert [r for r in after["aloud_sessions"] if r[0] != w["old"]] == keep_sessions
    assert R.prune_assistant(c, 90, now=NOW) == dict.fromkeys(R.ASSISTANT_PRUNED, 0)   # a second night: nothing more


def test_a_thread_another_live_session_names_is_kept(db):
    """One thread per session (convo.thread_of); should two ever share one, the live one keeps it."""
    c = db
    live, old = _session(c, started_ago=1, last_ago=0), _session(c, ended_ago=100)
    c.commit()
    tid = _thread(c, old)
    c.execute("UPDATE aloud_sessions SET thread_id = ? WHERE id = ?", (tid, live))
    c.commit()
    assert R.prune_assistant(c, 90, now=NOW)["threads"] == 0
    assert c.execute("SELECT thread_id FROM aloud_sessions WHERE id = ?", (old,)).fetchone()[0] == tid
    assert _counts(c, "chat_messages", "thread_id", [tid]) == 4


def test_an_old_sessions_thread_of_another_origin_is_never_deleted(db):
    c = db
    old = _session(c, ended_ago=100)
    tid = c.execute("INSERT INTO chat_threads (title, origin, created_at) VALUES ('Mine', 'chat', ?)", (_iso(100),)).lastrowid
    c.execute("INSERT INTO chat_messages (thread_id, role, text, created_at) VALUES (?, 'user', 'hi', ?)", (tid, _iso(100)))
    c.execute("UPDATE aloud_sessions SET thread_id = ? WHERE id = ?", (tid, old))
    c.commit()
    assert R.prune_assistant(c, 90, now=NOW)["threads"] == 0
    assert _counts(c, "chat_messages", "thread_id", [tid]) == 1
    assert c.execute("SELECT thread_id FROM aloud_sessions WHERE id = ?", (old,)).fetchone()[0] == tid


def test_prune_ended_refuses_reviews_walks(db):
    c = db
    w = _world(c)
    before = _snapshot(c)
    for bad in (("review",), ("list", "review"), "list", (), ("nope",), (1,)):
        with pytest.raises(ValueError):
            walk.prune_ended(c, bad, _iso(90))
    assert _snapshot(c) == before and not c.in_transaction
    with pytest.raises(ValueError):
        walk.prune_ended(c, ("list",), "")
    assert walk.prune_ended(c, ("list",), _iso(90)) == 1                      # the kinds named only: the old `one` stays
    c.commit()
    left = {r[0] for r in c.execute("SELECT id FROM walks")}
    assert w["old_list"] not in left and w["old_one"] in left


def test_the_nightly_job_prunes_and_says_so(tmp_path, cfg):
    from factotum.scheduler import Scheduler
    cfg["notify"]["ntfy"]["topic"] = "factotum-test"
    now = datetime.now(timezone.utc)
    for keep, pruned in ((90, True), (0, False), (5, True)):              # 5 is below the floor: read as the default, 90
        c = connect(tmp_path / f"job{keep}.db")
        init_db(c)
        w = _world(c, now=now)
        mid = _session(c, ended_ago=40, now=now)                            # older than 5 days but younger than the floor
        c.commit()
        tid = _thread(c, mid)
        cfg.setdefault("review", {}).setdefault("aloud", {})["turns_keep_days"] = keep
        s = Scheduler(cfg, c, push=lambda *a, **k: None, mailer=lambda *a, **k: None, calendar=None)
        s.tick(datetime(2026, 11, 21, 3, 31))
        r = c.execute("SELECT summary FROM runs WHERE kind = 'expire'").fetchone()
        summary = r[0] if r else None                                        # nothing done: no Log line
        threads = {r[0] for r in c.execute("SELECT id FROM chat_threads")}
        assert tid in threads, keep                                          # never 5 days (nor the floor 31): ended 40 days ago, it stays
        if pruned:
            assert "assistant records pruned 9" in summary and w["old_thread"] not in threads, (keep, summary)
        else:
            assert "assistant records" not in (summary or "") and w["old_thread"] in threads, (keep, summary)
        assert not c.in_transaction
        c.close()


def test_a_failing_prune_never_stops_the_night(tmp_path, cfg, monkeypatch, capsys):
    from factotum.scheduler import Scheduler
    cfg["notify"]["ntfy"]["topic"] = "factotum-test"
    c = connect(tmp_path / "fail.db")
    init_db(c)
    w = _world(c, now=datetime.now(timezone.utc))

    def boom(conn, kinds_, before):
        conn.execute("DELETE FROM assistant_seen")                           # a half-done prune, then a failure
        raise RuntimeError("boom")
    monkeypatch.setattr(walk, "prune_ended", boom)
    s = Scheduler(cfg, c, push=lambda *a, **k: None, mailer=lambda *a, **k: None, calendar=None)
    s.tick(datetime(2026, 11, 21, 3, 31))
    from factotum.db import get_settings
    st = get_settings(c)
    assert st.get("state.last_run.expire") == "2026-11-21" and "state.last_fail.expire" not in st     # the job ran and did not fail
    assert c.execute("SELECT COUNT(*) FROM assistant_seen").fetchone()[0] == 3 and w["old_thread"] in {r[0] for r in c.execute("SELECT id FROM chat_threads")}
    assert "the assistant's records were not pruned: RuntimeError" in capsys.readouterr().err
    assert not c.in_transaction
    c.close()


def test_pruning_never_breaks_a_later_session(tmp_path, cfg, monkeypatch):
    from fastapi.testclient import TestClient
    from test_assist_api import world
    from test_press_routes import FakeWorker
    from factotum import speech
    from factotum.api import create_app
    from factotum.aloud import focus as F
    monkeypatch.setattr(speech, "ready", lambda cfg: None)
    monkeypatch.setattr(speech, "ear_ready", lambda cfg: None)
    path = tmp_path / "later.db"
    app = create_app(cfg, db_path=str(path))
    app.state.voice, app.state.ear = FakeWorker(), FakeWorker()
    world(app.state.conn)
    app.state.conn.commit()
    client = TestClient(app)
    assert client.put("/api/settings", json={"values": {"review.aloud.enabled": True, "review.aloud.sentences": False}}).status_code == 200
    client.post("/api/review/pass", json={"device": "Desk"})
    first = client.post("/api/aloud/start", json={"device": "Desk", "mode": "assist"}).json()["session"]["id"]
    out = client.post("/api/aloud/say", json={"session_id": first, "seq": 1, "front": "none", "text": "what's overdue"}).json()
    assert out["walk"]["kind"] == "list"
    client.post("/api/aloud/stop", json={"session_id": first, "why": "stopped"})
    for t in list(app.state.aloud_jobs):
        t.join(10)
    c = connect(path)
    old_thread = c.execute("SELECT thread_id FROM aloud_sessions WHERE id = ?", (first,)).fetchone()[0]
    c.execute("UPDATE aloud_sessions SET ended_at = ? WHERE id = ?", (_iso(100, datetime.now(timezone.utc)), first))
    c.execute("UPDATE walks SET ended_at = ? WHERE session_id = ?", (_iso(100, datetime.now(timezone.utc)), first))
    c.commit()
    got = R.prune_assistant(c, 90)
    c.commit()
    assert got["threads"] == 1 and got["walks"] >= 1 and got["messages"] >= 2
    assert c.execute("SELECT thread_id FROM aloud_sessions WHERE id = ?", (first,)).fetchone()[0] is None
    assert c.execute("SELECT COUNT(*) FROM walks WHERE session_id = ?", (first,)).fetchone()[0] == 0
    a = client.post("/api/aloud/start", json={"device": "Desk", "mode": "assist"}).json()
    sid = a["session"]["id"]
    out = client.post("/api/aloud/say", json={"session_id": sid, "seq": 1, "front": "none", "text": "what's overdue"}).json()
    assert out["walk"]["kind"] == "list" and out["focus"]["n"] == 1
    new_thread = c.execute("SELECT thread_id FROM aloud_sessions WHERE id = ?", (sid,)).fetchone()[0]
    assert new_thread is not None and new_thread != old_thread
    begin_write(c)
    assert convo.thread_of(c, sid) == new_thread
    assert convo.thread_of(c, first) not in (None, old_thread)                # a pruned session asked again gets a new, empty thread
    c.rollback()
    assert client.get("/api/assistant/strip").json()["thread_id"] == new_thread
    ses = client.get("/api/chat/threads").json()["sessions"]
    assert [t["id"] for t in ses] == [new_thread]
    assert usage.sessions(c, cfg, 30) is not None
    begin_write(c)
    assert S.end_live(c, "restart") == 1
    c.commit()
    assert F.current(c, cfg, datetime.now(timezone.utc).date(), sid) is None
    c.close()
    from factotum.__main__ import main
    monkeypatch.setenv("FACTOTUM_DB", str(path))
    assert main(["aloud-report", "--days", "3650"]) == 0
    app.state.keeper.stop()


# --- fix round 1: the reviewer's surviving mutants -----------------------------------------------------------------------

def test_a_session_and_a_walk_ended_exactly_at_the_cut_are_kept(db):
    """M3 (m1, m2): "before the cut" is strict. A session ended exactly at the cut keeps its thread, seen and read; a walk
    ended exactly at the cut, of a session ended long before it, keeps its rows."""
    c = db
    at = _session(c, ended_ago=90)
    old = _session(c, ended_ago=100)
    c.commit()
    tid = _thread(c, at)
    _seen_read(c, at)
    w_at = _walk(c, "list", old, ended_ago=90)
    w_old = _walk(c, "one", old, ended_ago=95)
    c.commit()
    assert c.execute("SELECT ended_at FROM aloud_sessions WHERE id = ?", (at,)).fetchone()[0] == _iso(90)
    got = R.prune_assistant(c, 90, now=NOW)
    c.commit()
    assert got["walks"] == 1 and got["seen"] == 0 and got["read"] == 0 and got["threads"] == 0
    assert _counts(c, "chat_messages", "thread_id", [tid]) == 4
    assert _counts(c, "assistant_seen", "session_id", [at]) == 1 and _counts(c, "assistant_read", "session_id", [at]) == 1
    left = {r[0] for r in c.execute("SELECT id FROM walks")}
    assert w_at in left and w_old not in left and _counts(c, "walk_items", "walk_id", [w_at]) == 2


def test_the_assistant_prune_is_committed_before_expire_reads(tmp_path, cfg, monkeypatch):
    """M3 (m5): the nightly job commits the assistant prune with the turns' prune, before `lifecycle.expire` reads every open
    task: inside expire the scheduler's connection holds no transaction and another connection already sees the prune."""
    from factotum import scheduler as SCH
    from factotum.scheduler import Scheduler
    cfg["notify"]["ntfy"]["topic"] = "factotum-test"
    path = tmp_path / "m5.db"
    c = connect(path)
    init_db(c)
    w = _world(c, now=datetime.now(timezone.utc))
    seen = []
    real = SCH.lifecycle.expire

    def expire(rows_, today, ecfg):
        other = connect(path)
        try:
            seen.append((c.in_transaction, other.execute("SELECT COUNT(*) FROM chat_threads WHERE id = ?", (w["old_thread"],)).fetchone()[0],
                         other.execute("SELECT COUNT(*) FROM assistant_seen WHERE session_id = ?", (w["old"],)).fetchone()[0]))
        finally:
            other.close()
        return real(rows_, today, ecfg)
    monkeypatch.setattr(SCH.lifecycle, "expire", expire)
    Scheduler(cfg, c, push=lambda *a, **k: None, mailer=lambda *a, **k: None, calendar=None).tick(datetime(2026, 11, 21, 3, 31))
    assert seen == [(False, 0, 0)]
    c.close()


def test_the_nightly_job_prunes_with_the_configured_keep(tmp_path, cfg):
    """M3 (m7): keep 31 (the floor) prunes a session ended 40 days ago; the default 90 would not."""
    from factotum.scheduler import Scheduler
    cfg["notify"]["ntfy"]["topic"] = "factotum-test"
    cfg.setdefault("review", {}).setdefault("aloud", {})["turns_keep_days"] = 31
    now = datetime.now(timezone.utc)
    c = connect(tmp_path / "keep31.db")
    init_db(c)
    sid = _session(c, ended_ago=40, now=now)
    c.commit()
    tid = _thread(c, sid)
    Scheduler(cfg, c, push=lambda *a, **k: None, mailer=lambda *a, **k: None, calendar=None).tick(datetime(2026, 11, 21, 3, 31))
    assert tid not in {r[0] for r in c.execute("SELECT id FROM chat_threads")}
    assert "assistant records pruned" in c.execute("SELECT summary FROM runs WHERE kind = 'expire'").fetchone()[0]
    c.close()
