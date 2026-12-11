"""Review aloud, part 2, task 6: the one live session. Which device reads Review aloud now (one live row per database; a
second start takes over), when it was last active (a session quiet for STALE_S is over), and `said`, which records for the
driver `aloud` that an item was read out, with the suggested answer it carried. Nothing in `session` commits: the caller
does, as every pass and tray write's caller does."""
import copy
import json
import threading
from datetime import date, datetime, timedelta, timezone

import pytest

from stage4_helpers import mk

from factotum import review_mcp, review_pass as P, speech
from factotum.aloud import session as S
from factotum.db import connect, init_db

D = date(2026, 11, 19)                   # Review's day, as in tests/test_review_pass.py


def _ago(minutes: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(minutes=minutes)).replace(microsecond=0).isoformat()


def _row(c, sid) -> dict:
    return dict(c.execute("SELECT * FROM aloud_sessions WHERE id = ?", (sid,)).fetchone())


def _start(c, device):
    out = S.start(c, device)
    c.commit()
    return out


@pytest.fixture
def world(conn, cfg):
    """Three tasks and a pass begun on them, as tests/test_review_pass.py builds."""
    for i in (1, 2, 3):
        mk(conn, i)
    v = P.begin_or_resume(conn, cfg, D, by="page · Desk")
    conn.commit()
    return v


# --- one live session --------------------------------------------------------------------------------------------

def test_one_live_session_and_a_second_start_takes_over(conn):
    a, took = _start(conn, "Chrome on Windows")
    assert took is None and a["device"] == "Chrome on Windows" and a["items_read"] == 0
    b, took = _start(conn, "iPhone")
    assert took == {"id": a["id"], "device": "Chrome on Windows"}
    assert S.live(conn)["id"] == b["id"] and S.live(conn)["device"] == "iPhone"
    assert _row(conn, a["id"])["end_why"] == "taken_over" and _row(conn, a["id"])["ended_at"]
    assert conn.execute("SELECT COUNT(*) FROM aloud_sessions WHERE ended_at IS NULL").fetchone()[0] == 1


def test_start_records_the_live_pass(conn, world):
    s, _ = _start(conn, "Desk")
    assert s["pass_id"] == world["id"] == _row(conn, s["id"])["pass_id"]


def test_start_with_no_pass_records_none(conn):
    s, _ = _start(conn, None)
    assert s["pass_id"] is None and s["device"] is None


def test_a_session_taken_over_is_refused_with_the_live_one(conn):
    a, _ = _start(conn, "Chrome on Windows")
    _start(conn, "iPhone")
    with pytest.raises(S.NotLive) as e:
        S.touch(conn, a["id"])
    conn.rollback()
    assert e.value.why == "taken_over" and e.value.live["device"] == "iPhone"


def test_touch_on_an_unknown_session_says_unknown(conn):
    with pytest.raises(S.NotLive) as e:
        S.touch(conn, 999)
    conn.rollback()
    assert e.value.why == "unknown" and e.value.live is None


def test_touch_moves_last_at(conn):
    a, _ = _start(conn, "Desk")
    conn.execute("UPDATE aloud_sessions SET last_at = ? WHERE id = ?", (_ago(5), a["id"]))
    conn.commit()
    before = _row(conn, a["id"])["last_at"]
    S.touch(conn, a["id"])
    conn.commit()
    assert _row(conn, a["id"])["last_at"] > before


def test_stop_ends_only_the_live_session(conn):
    a, _ = _start(conn, "Chrome on Windows")
    b, _ = _start(conn, "iPhone")
    assert S.stop(conn, a["id"], "stopped") is False          # taken over already: not ended again
    assert _row(conn, a["id"])["end_why"] == "taken_over"
    assert S.stop(conn, b["id"], "stopped") is True
    conn.commit()
    assert S.stop(conn, b["id"], "stopped") is False
    assert S.live(conn) is None and _row(conn, b["id"])["end_why"] == "stopped"


def test_stop_refuses_a_reason_the_table_does_not_know(conn):
    a, _ = _start(conn, "Desk")
    with pytest.raises(ValueError):
        S.stop(conn, a["id"], "whatever")
    assert S.live(conn)["id"] == a["id"]


# --- a quiet session ---------------------------------------------------------------------------------------------

def test_a_quiet_session_is_not_live_and_the_next_start_ends_it_idle(conn):
    a, _ = _start(conn, "Desk")
    conn.execute("UPDATE aloud_sessions SET last_at = ? WHERE id = ?", (_ago(31), a["id"]))
    conn.commit()
    assert S.live(conn) is None
    assert _row(conn, a["id"])["ended_at"] is None             # over, though not ended until the next start
    b, took = _start(conn, "iPhone")
    assert took is None and _row(conn, a["id"])["end_why"] == "idle"
    assert S.live(conn)["id"] == b["id"]


def test_a_session_quiet_for_less_than_stale_s_is_live(conn):
    a, _ = _start(conn, "Desk")
    conn.execute("UPDATE aloud_sessions SET last_at = ? WHERE id = ?", (_ago(29), a["id"]))
    conn.commit()
    assert S.live(conn)["id"] == a["id"]


def test_touch_on_a_quiet_session_says_idle_and_stop_ends_it(conn):
    a, _ = _start(conn, "Desk")
    conn.execute("UPDATE aloud_sessions SET last_at = ? WHERE id = ?", (_ago(31), a["id"]))
    conn.commit()
    with pytest.raises(S.NotLive) as e:
        S.touch(conn, a["id"])
    conn.rollback()
    assert e.value.why == "idle" and e.value.live is None
    assert S.stop(conn, a["id"], "closed") is True
    conn.commit()
    assert _row(conn, a["id"])["end_why"] == "closed"


def test_end_live_ends_the_live_row(conn):
    a, _ = _start(conn, "Desk")
    assert S.end_live(conn, "restart") == 1
    conn.commit()
    assert _row(conn, a["id"])["end_why"] == "restart" and S.live(conn) is None
    assert S.end_live(conn, "restart") == 0


def test_two_starts_on_two_connections_leave_one_live(cfg, tmp_path):
    path = tmp_path / "two.db"
    c0 = connect(path)
    init_db(c0)
    gate, ids, errors = threading.Barrier(2), [], []

    def run(device):
        c = connect(path)
        try:
            gate.wait()
            ids.append(S.start(c, device)[0]["id"])
            c.commit()
        except Exception as e:                    # pragma: no cover - reported below
            errors.append(repr(e))
            c.rollback()
    ts = [threading.Thread(target=run, args=(d,)) for d in ("Desk", "iPhone")]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert errors == [] and len(set(ids)) == 2
    got = {r[0]: (r[1], r[2]) for r in c0.execute("SELECT id, ended_at, end_why FROM aloud_sessions")}
    live = [i for i, (ended, _) in got.items() if ended is None]
    assert len(live) == 1 and S.live(c0)["id"] == live[0]
    assert [why for i, (_, why) in got.items() if i != live[0]] == ["taken_over"]


# --- said --------------------------------------------------------------------------------------------------------

def test_said_records_the_item_for_the_aloud_driver_with_its_suggested_answer(conn, cfg, world):
    s, _ = _start(conn, "Desk")
    assert S.said(conn, cfg, D, s["id"], "t:1") is True
    conn.commit()
    want = review_mcp._said_recs(P.entry(conn, cfg, D, "t:1"))["t:1"]
    assert P.said_by(P.live(conn), "aloud")["t:1"] == want
    assert _row(conn, s["id"])["items_read"] == 1
    assert S.said(conn, cfg, D, s["id"], "t:99999") is False
    conn.commit()
    assert "t:99999" not in P.said_by(P.live(conn), "aloud") and _row(conn, s["id"])["items_read"] == 1
    assert P.said_by(P.live(conn), "connector") == {}           # the aloud driver's record only


def _read_rows(c, sid=None) -> list[tuple[int, str]]:
    sql, args = "SELECT session_id, key FROM aloud_read", ()
    if sid is not None:
        sql, args = sql + " WHERE session_id = ?", (sid,)
    return [(r[0], r[1]) for r in c.execute(sql + " ORDER BY session_id, key", args)]


def test_said_twice_for_one_item_counts_it_once(conn, cfg, world):
    s, _ = _start(conn, "Desk")
    assert S.said(conn, cfg, D, s["id"], "t:2") is True
    assert S.said(conn, cfg, D, s["id"], "t:2") is True
    assert S.said(conn, cfg, D, s["id"], "t:3") is True
    conn.commit()
    assert _row(conn, s["id"])["items_read"] == 2
    assert list(P.said_by(P.live(conn), "aloud")) == ["t:2", "t:3"]
    assert _read_rows(conn, s["id"]) == [(s["id"], "t:2"), (s["id"], "t:3")]


def test_one_session_counts_each_item_once_however_long_the_pass(conn, cfg):
    """The pass's said record keeps the newest SAID_KEPT (40); the count is the session's own (review of task 6)."""
    for i in range(1, 46):
        mk(conn, i)
    v = P.begin_or_resume(conn, cfg, D, by="page · Desk")
    conn.commit()
    keys = [r["key"] for r in v["list"]]
    assert len(keys) == 45 and P.SAID_KEPT < 45
    s, _ = _start(conn, "Desk")
    for k in keys:
        assert S.said(conn, cfg, D, s["id"], k) is True
    conn.commit()
    assert keys[0] not in P.said_by(P.live(conn), "aloud")        # dropped from the pass's record
    assert S.said(conn, cfg, D, s["id"], keys[0]) is True
    conn.commit()
    assert _row(conn, s["id"])["items_read"] == 45
    assert keys[0] in P.said_by(P.live(conn), "aloud")            # recorded again, its answer as it is now


def test_a_session_that_takes_over_counts_what_it_reads_itself(conn, cfg, world):
    a, _ = _start(conn, "Desk")
    assert S.said(conn, cfg, D, a["id"], "t:1") is True
    conn.commit()
    b, _ = _start(conn, "iPhone")
    assert S.said(conn, cfg, D, b["id"], "t:1") is True
    conn.commit()
    assert _row(conn, b["id"])["items_read"] == 1 and _row(conn, a["id"])["items_read"] == 1
    assert _read_rows(conn) == [(a["id"], "t:1"), (b["id"], "t:1")]


def test_a_key_the_pass_does_not_hold_adds_no_read_row(conn, cfg, world):
    s, _ = _start(conn, "Desk")
    assert S.said(conn, cfg, D, s["id"], "t:99999") is False
    conn.commit()
    assert _read_rows(conn) == [] and _row(conn, s["id"])["items_read"] == 0


def test_said_on_another_day_records_nothing(conn, cfg, world):
    s, _ = _start(conn, "Desk")
    assert S.said(conn, cfg, D + timedelta(days=1), s["id"], "t:1") is False
    conn.commit()
    assert P.said_by(P.live(conn), "aloud") == {} and _row(conn, s["id"])["items_read"] == 0


def test_said_touches_and_a_session_taken_over_records_nothing(conn, cfg, world):
    a, _ = _start(conn, "Desk")
    conn.execute("UPDATE aloud_sessions SET last_at = ? WHERE id = ?", (_ago(5), a["id"]))
    conn.commit()
    before = _row(conn, a["id"])["last_at"]
    S.said(conn, cfg, D, a["id"], "t:99999")
    conn.commit()
    assert _row(conn, a["id"])["last_at"] > before
    _start(conn, "iPhone")
    with pytest.raises(S.NotLive) as e:
        S.said(conn, cfg, D, a["id"], "t:1")
    conn.rollback()
    assert e.value.why == "taken_over" and P.said_by(P.live(conn), "aloud") == {}


# --- ready and the fixed sentences -------------------------------------------------------------------------------

def test_ready_says_off_first(cfg, tmp_path):
    off = copy.deepcopy(cfg)
    off["review"]["aloud"]["enabled"] = False
    assert S.ready(off) == "Review aloud is off: switch it on in Settings → Review."
    assert S.ready({}) == S.OFF                                   # absent means off
    on = copy.deepcopy(cfg)
    on["review"]["aloud"]["enabled"] = True
    on["speech"]["home"] = str(tmp_path / "nothing-here")
    assert S.ready(on) == speech.ready(on) and isinstance(S.ready(on), str)


def test_ready_is_none_when_on_and_speech_is_installed(cfg, tmp_path):
    py = tmp_path / "venv/bin/python"
    py.parent.mkdir(parents=True)
    py.write_text("")
    py.chmod(0o755)
    k = tmp_path / "models/kokoro"
    k.mkdir(parents=True)
    for f in ("kokoro-v1.0.onnx", "voices-v1.0.bin"):
        (k / f).write_bytes(b"x")
    on = copy.deepcopy(cfg)
    on["review"]["aloud"]["enabled"] = True
    on["speech"]["home"] = str(tmp_path)
    assert S.ready(on) is None


def test_the_fixed_sentences_are_speakable():
    for s in S.SAID.values():
        assert review_mcp.speakable(s) == s
    assert set(S.PAGE_WHY) <= set(S.ENDS) and {"idle", "taken_over", "restart"} <= set(S.ENDS)


def test_listen_ready_says_why(cfg, tmp_path):
    off = copy.deepcopy(cfg)
    off["review"]["aloud"]["enabled"] = False
    assert S.listen_ready(off) == S.OFF
    on = copy.deepcopy(cfg)
    on["review"]["aloud"].update(enabled=True, listen=False)
    on["speech"]["home"] = str(tmp_path)
    py = tmp_path / "venv/bin/python"
    py.parent.mkdir(parents=True)
    py.write_text("")
    py.chmod(0o755)
    k = tmp_path / "models/kokoro"
    k.mkdir(parents=True)
    for f in ("kokoro-v1.0.onnx", "voices-v1.0.bin"):
        (k / f).write_bytes(b"x")
    assert S.listen_ready(on) == S.LISTEN_OFF == "Listening is off: switch it on in Settings → Review."
    assert review_mcp.speakable(S.LISTEN_OFF) == S.LISTEN_OFF
    on["review"]["aloud"]["listen"] = True
    assert S.listen_ready(on) == speech.ear_ready(on) and "listening model is missing" in S.listen_ready(on)


# --- stage 3, task 6: turns, presses and the question on the session row ------------------------------------------

from fastapi.testclient import TestClient  # noqa: E402

from factotum import tray  # noqa: E402
from factotum.api import create_app  # noqa: E402
from factotum.db import begin_write, set_setting  # noqa: E402

QUESTION = {"kind": "decide", "front": "t:1", "args": {"option": "done"}, "token": "tok", "ask": "Mark it done?"}


def _live(c, device="Desk") -> int:
    return _start(c, device)[0]["id"]


def _open(c, sid, seq, front="t:1", by="voice", **kw):
    out = S.open_turn(c, sid, seq, front, by, **kw)
    c.commit()
    return out


def _turns(c, sid) -> list[dict]:
    return [dict(r) for r in c.execute("SELECT * FROM aloud_turns WHERE session_id = ? ORDER BY seq", (sid,))]


def _press(c):
    begin_write(c)
    S.pressed(c)
    c.commit()


def _dropped(c, *a) -> str:
    begin_write(c)
    try:
        with pytest.raises(S.Dropped) as e:
            S.guard(c, *a)
    finally:
        c.rollback()
    return e.value.why


def test_the_new_columns_and_the_turns_table_on_a_fresh_database(conn):
    cols = {r[1] for r in conn.execute("PRAGMA table_info(aloud_sessions)")}
    assert {"turn_seq", "presses", "question_json"} <= cols
    tcols = [r[1] for r in conn.execute("PRAGMA table_info(aloud_turns)")]
    # moved on purpose (calendar edit and Talk, 2026-11-28): screen_json, the calendar's screen a sentence to Claude was said from
    assert tcols == ["id", "session_id", "seq", "at", "front", "by", "heard", "how", "what", "logprob", "speech_ms",
                     "audio_ms", "hear_ms", "act_ms",
                     "claude_ms", "first_ms", "run_id", "cost_usd", "said", "said_others", "presses", "screen_json",
                     "claude_mode", "named_json",     # moved on purpose (calendar edit and Talk, 2026-11-28): V3's fix round
                     "fed_strangers",                 # moved on purpose (calendar edit and Talk, 2026-11-28): V3's security round
                     "target_json", "clear_of_app"]   # moved on purpose (2026-12-11): the target fixed before reading, the app's own voice
    s, _ = _start(conn, "Desk")
    assert s["turn_seq"] == 0 and s["presses"] == 0 and s["question_json"] is None


def test_a_database_from_stage_2_gains_the_columns(tmp_path):
    """Stage 2 is deployed: its aloud_sessions has none of the three columns; init_db adds them (db.MIGRATIONS)."""
    import sqlite3
    old = sqlite3.connect(tmp_path / "old.db")
    old.executescript("""
CREATE TABLE aloud_sessions (id INTEGER PRIMARY KEY AUTOINCREMENT, started_at TEXT NOT NULL, device TEXT, pass_id INTEGER,
  last_at TEXT NOT NULL, items_read INTEGER NOT NULL DEFAULT 0, ended_at TEXT, end_why TEXT);
INSERT INTO aloud_sessions (started_at, device, last_at, ended_at, end_why) VALUES ('2026-11-21T08:00:00+00:00', 'Desk',
  '2026-11-21T08:00:00+00:00', '2026-11-21T08:10:00+00:00', 'stopped');
""")
    old.commit()
    old.close()
    c = connect(tmp_path / "old.db")
    init_db(c)
    r = _row(c, 1)
    assert r["turn_seq"] == 0 and r["presses"] == 0 and r["question_json"] is None and r["device"] == "Desk"
    sid = _live(c)
    assert _open(c, sid, 1) == {"presses": 0} and len(_turns(c, sid)) == 1


def test_a_turn_opens_once_per_newer_seq(conn):
    sid = _live(conn)
    assert _open(conn, sid, 1, audio_ms=1200) == {"presses": 0}
    t = _turns(conn, sid)
    assert len(t) == 1 and t[0]["how"] == "hearing" and t[0]["front"] == "t:1" and t[0]["by"] == "voice" and t[0]["audio_ms"] == 1200
    assert _open(conn, sid, 1) is None and len(_turns(conn, sid)) == 1
    assert _open(conn, sid, 3, by="typed") == {"presses": 0}
    assert [x["seq"] for x in _turns(conn, sid)] == [1, 3] and _row(conn, sid)["turn_seq"] == 3
    assert _open(conn, sid, 2) is None and len(_turns(conn, sid)) == 2
    _press(conn)
    assert _open(conn, sid, 4) == {"presses": 1}


def test_a_turn_on_a_session_not_live_is_refused_and_a_bad_by_too(conn):
    sid = _live(conn)
    S.stop(conn, sid, "stopped")
    conn.commit()
    with pytest.raises(S.NotLive) as e:
        S.open_turn(conn, sid, 1, "t:1", "voice")
    conn.rollback()
    assert e.value.why == "stopped" and _turns(conn, sid) == []
    sid = _live(conn)
    with pytest.raises(ValueError):
        S.open_turn(conn, sid, 1, "t:1", "shout")
    conn.rollback()
    assert _turns(conn, sid) == []


def test_opening_a_turn_moves_last_at(conn):
    sid = _live(conn)
    conn.execute("UPDATE aloud_sessions SET last_at = ? WHERE id = ?", (_ago(20), sid))
    conn.commit()
    before = _row(conn, sid)["last_at"]
    _open(conn, sid, 1)
    assert _row(conn, sid)["last_at"] > before


def test_the_guard_passes_a_turn_nothing_overtook(conn, cfg, world):
    sid = _live(conn)
    _open(conn, sid, 1, front=S.front_of(conn))
    assert S.front_of(conn) == "t:1"
    begin_write(conn)
    S.guard(conn, sid, 1, 0, "t:1")                          # reads only, in a write another module began
    S.guard(conn, sid, 1, 0, None)
    assert conn.in_transaction
    conn.rollback()


def test_the_guard_drops_a_turn_the_owner_tapped_past(conn, tmp_path):
    sid = _live(conn)
    _open(conn, sid, 2)
    other = connect(tmp_path / "t.db")                       # the press lands on another connection, as a route's does
    _press(other)
    assert _dropped(conn, sid, 2, 0, None) == "pressed"
    assert _row(conn, sid)["presses"] == 1


def test_the_guard_drops_a_turn_about_another_item(conn, cfg, world):
    sid = _live(conn)
    _open(conn, sid, 1, front="t:1")
    P.move(conn, cfg, D, world["id"], "next", from_key="t:1", by="page · Desk")
    conn.commit()
    assert S.front_of(conn) == "t:2"
    assert _dropped(conn, sid, 1, 0, "t:1") == "moved"
    # at a checkpoint the front is the checkpoint before the cursor's item
    two = copy.deepcopy(cfg)
    two["lifecycle"]["review_cap"] = 2
    P.move(conn, two, D, world["id"], "next", from_key="t:2", by="page · Desk")
    conn.commit()
    assert P.now(conn)["state"] == "checkpoint" and S.front_of(conn) == "checkpoint:t:3"
    _open(conn, sid, 2, front="checkpoint:t:3")
    begin_write(conn)
    S.guard(conn, sid, 2, 0, "checkpoint:t:3")
    conn.rollback()
    assert _dropped(conn, sid, 2, 0, "t:3") == "moved"


def test_front_of_with_no_pass_and_at_the_end(conn, cfg, world):
    conn.execute("UPDATE walks SET state = 'end', cursor_key = NULL WHERE id = ?", (world["id"],))   # the row as stored
    conn.commit()
    assert S.front_of(conn) == P.now(conn)["state"] == "end"
    P.end(conn, world["id"], "finished")
    conn.commit()
    assert P.now(conn)["pass_id"] is None and S.front_of(conn) == "none"


def test_the_guard_drops_an_older_turn(conn):
    sid = _live(conn)
    _open(conn, sid, 1)
    _open(conn, sid, 2)
    assert _dropped(conn, sid, 1, 0, None) == "newer"
    begin_write(conn)
    S.guard(conn, sid, 2, 0, None)
    conn.rollback()


def test_the_guard_drops_a_turn_of_a_session_that_ended(conn):
    sid = _live(conn)
    _open(conn, sid, 1)
    S.stop(conn, sid, "stopped")
    conn.commit()
    assert _dropped(conn, sid, 1, 0, None) == "ended"
    sid2 = _live(conn)
    _open(conn, sid2, 1)
    conn.execute("UPDATE aloud_sessions SET last_at = ? WHERE id = ?", (_ago(31), sid2))
    conn.commit()
    assert _dropped(conn, sid2, 1, 0, None) == "ended"          # quiet for STALE_S: not live
    assert _dropped(conn, 999, 1, 0, None) == "ended"


def test_a_press_with_no_session_reads_the_open_row_by_its_index(conn):
    plan = " ".join(str(tuple(r)) for r in conn.execute("EXPLAIN QUERY PLAN " + S.PRESS_READ))
    assert "idx_aloud_live" in plan


def test_pressed_does_nothing_with_no_live_session(conn):
    sid = _live(conn)
    S.stop(conn, sid, "stopped")
    conn.commit()
    set_setting(conn, S.CONFIRM_KEY, {"token": "t"})
    conn.commit()
    _press(conn)
    assert _row(conn, sid)["presses"] == 0
    assert conn.execute("SELECT COUNT(*) FROM settings WHERE key = ?", (S.CONFIRM_KEY,)).fetchone()[0] == 1


def test_pressed_counts_clears_and_never_raises(conn, monkeypatch):
    sid = _live(conn)
    _open(conn, sid, 1)
    S.close_turn(conn, sid, 1, how="asked", what="done", question=dict(QUESTION))
    set_setting(conn, S.CONFIRM_KEY, {"token": "tok"})
    set_setting(conn, review_mcp.CONFIRM_KEY, {"token": "connector's"})
    conn.commit()
    _press(conn)
    r = _row(conn, sid)
    assert r["presses"] == 1 and r["question_json"] is None
    assert conn.execute("SELECT key FROM settings WHERE key LIKE 'state.review.confirm%'").fetchall()[0][0] == review_mcp.CONFIRM_KEY
    # a failure half way leaves nothing of the hook and the transaction it is in still open
    begin_write(conn)
    conn.execute("UPDATE aloud_sessions SET device = 'Kept' WHERE id = ?", (sid,))
    real = conn.execute

    class Boom:
        def __getattr__(self, n):
            return getattr(conn, n)

        def execute(self, sql, *a):
            if sql.lstrip().upper().startswith("DELETE"):
                raise RuntimeError("boom")
            return real(sql, *a)
    S.pressed(Boom())
    assert conn.in_transaction
    conn.commit()
    r = _row(conn, sid)
    assert r["presses"] == 1 and r["device"] == "Kept"


def test_a_question_is_kept_by_close_and_read_back(conn):
    sid = _live(conn)
    assert S.question(conn, sid) is None
    _open(conn, sid, 1)
    S.close_turn(conn, sid, 1, how="asked", what="done", heard="done", logprob=-0.2, speech_ms=600, hear_ms=300, act_ms=40,
                 question=dict(QUESTION))
    conn.commit()
    q = S.question(conn, sid)
    assert {k: q[k] for k in QUESTION} == QUESTION and q["seq"] == 1 and q["at"]
    t = _turns(conn, sid)[0]
    assert (t["how"], t["what"], t["heard"], t["logprob"], t["speech_ms"], t["hear_ms"], t["act_ms"]) == ("asked", "done", "done", -0.2, 600, 300, 40)
    # KEEP leaves it; None clears it
    _open(conn, sid, 2)
    S.close_turn(conn, sid, 2, how="noise")
    conn.commit()
    assert S.question(conn, sid)["seq"] == 1
    _open(conn, sid, 3)
    S.close_turn(conn, sid, 3, how="answered", what="no", question=None)
    conn.commit()
    assert S.question(conn, sid) is None and _row(conn, sid)["question_json"] is None


def test_a_closed_turn_overtaken_sets_no_question_and_heard_is_capped(conn):
    sid = _live(conn)
    _open(conn, sid, 1)
    _open(conn, sid, 2)
    S.close_turn(conn, sid, 1, how="asked", what="done", heard="x" * 400, question=dict(QUESTION))
    conn.commit()
    assert S.question(conn, sid) is None
    t = _turns(conn, sid)[0]
    assert t["how"] == "asked" and len(t["heard"]) == 300


def test_a_question_lapses(conn):
    sid = _live(conn)
    _open(conn, sid, 1)
    S.close_turn(conn, sid, 1, how="asked", what="done", question=dict(QUESTION))
    conn.commit()
    q = json.loads(_row(conn, sid)["question_json"])
    q["at"] = _ago(11)
    conn.execute("UPDATE aloud_sessions SET question_json = ? WHERE id = ?", (json.dumps(q), sid))
    conn.commit()
    assert S.QUESTION_S == review_mcp.CONFIRM_S == 600
    assert S.question(conn, sid) is None
    q["at"] = _ago(9)
    conn.execute("UPDATE aloud_sessions SET question_json = ? WHERE id = ?", (json.dumps(q), sid))
    conn.commit()
    assert S.question(conn, sid)["token"] == "tok"
    conn.execute("UPDATE aloud_sessions SET question_json = 'not json' WHERE id = ?", (sid,))
    conn.commit()
    assert S.question(conn, sid) is None


def test_close_records_even_when_ended(conn):
    sid = _live(conn)
    _open(conn, sid, 1)
    S.close_turn(conn, sid, 1, how="asked", what="apply", question=dict(QUESTION, kind="apply"))
    conn.commit()
    stored = _row(conn, sid)["question_json"]
    S.stop(conn, sid, "stopped")
    conn.commit()
    S.close_turn(conn, sid, 1, how="dropped", what="ended", question=None)
    conn.commit()
    assert _turns(conn, sid)[0]["how"] == "dropped" and _turns(conn, sid)[0]["what"] == "ended"
    assert _row(conn, sid)["question_json"] == stored


# --- the press hook on the routes ----------------------------------------------------------------------------------

def _client(cfg, tmp_path):
    client = TestClient(create_app(cfg, db_path=str(tmp_path / "p.db")))
    c = client.app.state.conn
    for i in (1, 2, 3):
        mk(c, i)
    c.commit()
    p = client.post("/api/review/pass", json={}).json()["pass"]
    return client, c, p


def _asked(c, sid, seq=1):
    _open(c, sid, seq, front="t:1")
    S.close_turn(c, sid, seq, how="asked", what="done", question=dict(QUESTION))
    set_setting(c, S.CONFIRM_KEY, {"token": "tok", "what": "decide"})
    c.commit()


def _confirm_row(c):
    return c.execute("SELECT COUNT(*) FROM settings WHERE key = ?", (S.CONFIRM_KEY,)).fetchone()[0]


def test_a_press_clears_the_question(cfg, tmp_path):
    client, c, p = _client(cfg, tmp_path)
    sid = _live(c)
    _asked(c, sid)
    assert S.question(c, sid) is not None and _confirm_row(c) == 1
    r = client.post("/api/review/decide", json={"key": p["cursor_key"], "option": "keep"})
    assert r.status_code == 200 and r.json()["keys"] and not c.in_transaction
    assert S.question(c, sid) is None and _row(c, sid)["presses"] == 1 and _confirm_row(c) == 0


def test_a_refused_decision_is_no_press(cfg, tmp_path):
    client, c, p = _client(cfg, tmp_path)
    sid = _live(c)
    _asked(c, sid)
    r = client.post("/api/review/decide", json={"key": p["cursor_key"], "option": "explode"})
    assert r.status_code == 400 and not c.in_transaction
    assert _row(c, sid)["presses"] == 0 and S.question(c, sid) is not None and _confirm_row(c) == 1


def test_a_move_presses_only_when_it_moved(cfg, tmp_path):
    client, c, p = _client(cfg, tmp_path)
    sid = _live(c)
    r = client.post(f"/api/review/pass/{p['id']}/move", json={"to": "next", "from": "t:3"})
    assert r.status_code == 200 and r.json()["moved"] is False and _row(c, sid)["presses"] == 0
    r = client.post(f"/api/review/pass/{p['id']}/move", json={"to": "next", "from": p["cursor_key"]})
    assert r.status_code == 200 and r.json()["moved"] is not False and _row(c, sid)["presses"] == 1 and not c.in_transaction
    assert client.get("/api/review/pass").status_code == 200 and _row(c, sid)["presses"] == 1     # a read is no press


def test_the_group_route_presses(cfg, tmp_path, monkeypatch):
    from test_review_groups import new, owners_day
    owners_day(monkeypatch)
    client = TestClient(create_app(cfg, db_path=str(tmp_path / "g.db")))
    c = client.app.state.conn
    for i in (1, 2, 3):
        new(c, i, rec="of_aaa")
    p = client.post("/api/review/pass", json={}).json()["pass"]
    sid = _live(c)
    r = client.post(f"/api/review/pass/{p['id']}/group", json={"key": "g:rec:of_aaa", "op": "explode"})
    assert r.status_code == 400 and _row(c, sid)["presses"] == 0
    r = client.post(f"/api/review/pass/{p['id']}/group", json={"key": "g:rec:of_aaa", "op": "take_out", "task_id": 2})
    assert r.status_code == 200 and _row(c, sid)["presses"] == 1 and not c.in_transaction


def test_the_trays_apply_presses_in_its_own_transaction(cfg, tmp_path):
    client, c, p = _client(cfg, tmp_path)
    sid = _live(c)
    client.post("/api/review/decide", json={"key": p["cursor_key"], "option": "keep"})
    assert _row(c, sid)["presses"] == 1
    _asked(c, sid, seq=2)
    rev = tray.rev(c)
    r = client.post("/api/tray/apply", json={"seen_rev": rev - 1})                  # refused: the tray changed since: no press
    assert r.status_code == 409 and _row(c, sid)["presses"] == 1 and S.question(c, sid) is not None and not c.in_transaction
    r = client.post("/api/tray/apply", json={"seen_rev": rev})
    assert r.status_code == 200 and r.json()["batch_id"] and not c.in_transaction
    assert _row(c, sid)["presses"] == 2 and S.question(c, sid) is None and _confirm_row(c) == 0


def test_with_no_live_session_a_press_writes_nothing_of_aloud(cfg, tmp_path):
    client, c, p = _client(cfg, tmp_path)
    sid = _live(c)
    S.stop(c, sid, "stopped")
    c.commit()
    r = client.post("/api/review/decide", json={"key": p["cursor_key"], "option": "keep"})
    assert r.status_code == 200 and _row(c, sid)["presses"] == 0


def test_a_failing_hook_never_fails_the_route(cfg, tmp_path, monkeypatch):
    client, c, p = _client(cfg, tmp_path)
    sid = _live(c)
    _asked(c, sid)

    def boom(*a, **k):
        raise RuntimeError("boom")
    monkeypatch.setattr(S, "_stale", boom)                   # inside the hook
    r = client.post("/api/review/decide", json={"key": p["cursor_key"], "option": "keep"})
    assert r.status_code == 200 and r.json()["keys"] == ["1"] and not c.in_transaction
    assert "1" in [k for k, _, _ in tray.read(c)["entries"]]
    monkeypatch.undo()
    monkeypatch.setattr(S, "pressed", boom)                  # the hook itself
    r = client.post("/api/review/decide", json={"key": "t:2", "option": "keep"})
    assert r.status_code == 200 and r.json()["keys"] == ["2"] and not c.in_transaction
    r = client.post(f"/api/review/pass/{p['id']}/move", json={"to": "next", "from": r.json()["pass"]["cursor_key"]})
    assert r.status_code == 200
    r = client.post("/api/tray/apply", json={"seen_rev": tray.rev(c)})
    assert r.status_code == 200 and r.json()["batch_id"] and tray.read(c)["entries"] == []
    assert _row(c, sid)["presses"] == 0 and S.question(c, sid) is not None


# --- fix round 1: a question after a press, the View's front, a press with no transaction ----------------------------

def test_a_question_after_a_press_is_not_stored_and_its_token_goes(conn, tmp_path):
    """The reviewer's order: the review tool asks (its token row written) and commits; the owner taps on another
    connection; then close_turn with the press count open_turn gave stores nothing and deletes the token."""
    sid = _live(conn)
    n = _open(conn, sid, 1)["presses"]
    set_setting(conn, S.CONFIRM_KEY, {"token": "tok", "what": "decide"})
    conn.commit()
    _press(connect(tmp_path / "t.db"))
    assert S.close_turn(conn, sid, 1, how="asked", what="done", heard="done", question=dict(QUESTION), presses=n) is False
    conn.commit()
    assert S.question(conn, sid) is None and _row(conn, sid)["question_json"] is None
    assert conn.execute("SELECT COUNT(*) FROM settings WHERE key = ?", (S.CONFIRM_KEY,)).fetchone()[0] == 0
    t = _turns(conn, sid)[0]
    assert (t["how"], t["what"], t["heard"]) == ("asked", "done", "done")


def test_a_question_with_no_press_between_is_stored(conn):
    sid = _live(conn)
    n = _open(conn, sid, 1)["presses"]
    set_setting(conn, S.CONFIRM_KEY, {"token": "tok", "what": "decide"})
    assert S.close_turn(conn, sid, 1, how="asked", what="done", question=dict(QUESTION), presses=n) is True
    conn.commit()
    assert S.question(conn, sid)["token"] == "tok"
    assert conn.execute("SELECT COUNT(*) FROM settings WHERE key = ?", (S.CONFIRM_KEY,)).fetchone()[0] == 1


def test_close_turn_without_presses_keeps_the_old_rule(conn):
    sid = _live(conn)
    _open(conn, sid, 1)
    _press(conn)
    assert S.close_turn(conn, sid, 1, how="asked", what="done", question=dict(QUESTION)) is True     # presses=None
    conn.commit()
    assert S.question(conn, sid) is not None
    assert S.close_turn(conn, sid, 1, how="answered", what="no", question=None) is True
    assert S.close_turn(conn, sid, 1, how="noise") is True
    conn.commit()
    assert S.question(conn, sid) is None


@pytest.mark.parametrize("why", ["newer", "ended"])
def test_a_question_not_stored_for_another_reason_takes_its_token_too(conn, why):
    sid = _live(conn)
    _open(conn, sid, 1)
    if why == "newer":
        _open(conn, sid, 2)
    else:
        S.stop(conn, sid, "stopped")
        conn.commit()
    set_setting(conn, S.CONFIRM_KEY, {"token": "tok"})
    conn.commit()
    assert S.close_turn(conn, sid, 1, how="asked", what="done", question=dict(QUESTION), presses=0) is False
    conn.commit()
    assert _row(conn, sid)["question_json"] is None
    assert conn.execute("SELECT COUNT(*) FROM settings WHERE key = ?", (S.CONFIRM_KEY,)).fetchone()[0] == 0


def _stored_front(conn, world, cfg, key):
    """The pass row's cursor set directly: the stored front lags the View (an item gone, a group collapsed)."""
    conn.execute("UPDATE walks SET cursor_key = ?, state = 'item' WHERE id = ?", (key, world["id"]))
    conn.commit()


def test_the_guard_asks_the_views_front_when_the_stored_one_differs(conn, cfg, world):
    sid = _live(conn)
    _open(conn, sid, 1, front="t:2")
    _stored_front(conn, world, cfg, "t:1")
    calls = []

    def view_says(f):
        def seen():
            calls.append(f)
            return f
        return seen
    begin_write(conn)
    S.guard(conn, sid, 1, 0, "t:2", seen_front=view_says("t:2"))
    assert calls == ["t:2"] and conn.in_transaction
    conn.rollback()
    calls.clear()
    begin_write(conn)
    with pytest.raises(S.Dropped) as e:
        S.guard(conn, sid, 1, 0, "t:2", seen_front=view_says("t:3"))
    conn.rollback()
    assert e.value.why == "moved" and calls == ["t:3"]
    assert _dropped(conn, sid, 1, 0, "t:2") == "moved"                      # no seen_front: as before


def test_the_views_front_is_not_asked_when_it_need_not_be(conn, cfg, world):
    sid = _live(conn)
    _open(conn, sid, 1, front="t:1")
    called = []

    def seen():
        called.append(1)
        return "t:9"
    begin_write(conn)
    S.guard(conn, sid, 1, 0, "t:1", seen_front=seen)                         # the stored front agrees
    S.guard(conn, sid, 1, 0, None, seen_front=seen)                          # no front given
    with pytest.raises(S.Dropped) as e:
        S.guard(conn, sid, 1, 1, "t:2", seen_front=seen)                     # an earlier check drops it
    conn.rollback()
    assert e.value.why == "pressed" and called == []


def test_a_views_front_that_raises_propagates(conn, cfg, world):
    sid = _live(conn)
    _open(conn, sid, 1, front="t:2")

    def seen():
        raise RuntimeError("view broke")
    begin_write(conn)
    with pytest.raises(RuntimeError, match="view broke"):
        S.guard(conn, sid, 1, 0, "t:2", seen_front=seen)
    assert conn.in_transaction
    conn.rollback()


def test_pressed_with_no_transaction_open_writes_nothing(conn):
    sid = _live(conn)
    set_setting(conn, S.CONFIRM_KEY, {"token": "tok"})
    conn.commit()
    assert not conn.in_transaction
    S.pressed(conn)
    assert not conn.in_transaction
    assert _row(conn, sid)["presses"] == 0
    assert conn.execute("SELECT COUNT(*) FROM settings WHERE key = ?", (S.CONFIRM_KEY,)).fetchone()[0] == 1


# --- fix round 2: a late close of an older turn leaves a newer turn's token --------------------------------------------

def _token(c):
    r = c.execute("SELECT value_json FROM settings WHERE key = ?", (S.CONFIRM_KEY,)).fetchone()
    return json.loads(r[0])["token"] if r else None


def test_a_late_close_of_an_older_turn_leaves_the_newer_turns_token(conn):
    sid = _live(conn)
    n = _open(conn, sid, 1)["presses"]
    set_setting(conn, S.CONFIRM_KEY, {"token": "T1", "what": "decide"})            # turn 1's tool asks
    conn.commit()
    _open(conn, sid, 2)
    set_setting(conn, S.CONFIRM_KEY, {"token": "T2", "what": "decide"})            # turn 2's tool asks
    assert S.close_turn(conn, sid, 2, how="asked", what="done", question=dict(QUESTION, token="T2"), presses=n) is True
    conn.commit()
    assert S.close_turn(conn, sid, 1, how="asked", what="keep", heard="keep it", question=dict(QUESTION, token="T1"), presses=n) is False
    conn.commit()
    assert _token(conn) == "T2" and S.question(conn, sid)["token"] == "T2" and S.question(conn, sid)["seq"] == 2
    t = _turns(conn, sid)[0]
    assert (t["seq"], t["how"], t["what"], t["heard"]) == (1, "asked", "keep", "keep it")


def test_a_question_with_no_token_deletes_no_token_row(conn):
    sid = _live(conn)
    _open(conn, sid, 1)
    _open(conn, sid, 2)
    set_setting(conn, S.CONFIRM_KEY, {"token": "T2"})
    conn.commit()
    q = {k: v for k, v in QUESTION.items() if k != "token"}
    assert S.close_turn(conn, sid, 1, how="asked", what="done", question=q, presses=0) is False
    conn.commit()
    assert _token(conn) == "T2"


# --- the clock fix (ruling 12): a stamp a little in the future is not an expired one -----------------------------------

def _ahead(seconds: int) -> str:
    return (datetime.now(timezone.utc) + timedelta(seconds=seconds)).replace(microsecond=0).isoformat()


@pytest.mark.parametrize("at, read", [(13, True), (61, False), (-599, True), (-600, False)])
def test_a_question_reads_across_a_clock_that_steps_ahead(conn, at, read):
    """`at` seconds ahead of now (negative: that long ago)."""
    sid = _live(conn)
    _open(conn, sid, 1)
    S.close_turn(conn, sid, 1, how="asked", what="done", question=dict(QUESTION))
    conn.commit()
    q = json.loads(_row(conn, sid)["question_json"])
    q["at"] = _ahead(at)
    conn.execute("UPDATE aloud_sessions SET question_json = ? WHERE id = ?", (json.dumps(q), sid))
    conn.commit()
    assert (S.question(conn, sid) is not None) is read


# --- stage 4: the open Claude turn (sentences) --------------------------------------------------------------------

def _open_claude(c, sid, seq, presses=0, front="t:1"):
    begin_write(c)
    S.open_claude(c, sid, seq, presses, front)
    c.commit()


def _close_claude(c, sid, seq):
    S.close_claude(c, sid, seq)
    c.commit()


def _assist(c, sid, **kw) -> str | None:
    """assistant_guard inside a write; the Dropped reason, or None when it passed."""
    begin_write(c)
    try:
        S.assistant_guard(c, sid, **kw)
        return None
    except S.Dropped as e:
        return e.why
    finally:
        c.rollback()


def test_the_open_claude_turn(conn):
    sid = _live(conn)
    assert S.claude_turn(conn, sid) is None
    _open(conn, sid, 4)
    _open_claude(conn, sid, 4, presses=0, front="t:1")
    assert S.claude_turn(conn, sid) == {"seq": 4, "presses": 0, "front": "t:1"}
    _close_claude(conn, sid, 3)                              # another turn's close leaves it
    assert S.claude_turn(conn, sid) == {"seq": 4, "presses": 0, "front": "t:1"}
    _close_claude(conn, sid, 4)
    assert S.claude_turn(conn, sid) is None
    r = _row(conn, sid)
    assert r["claude_seq"] is None and r["claude_presses"] is None and r["claude_front"] is None


def test_opening_a_claude_turn_clears_what_was_asked(conn):
    sid = _live(conn)
    _open(conn, sid, 1)
    begin_write(conn)
    S.mark_asked(conn, sid, "t:1")
    conn.commit()
    assert S.asked_on(conn, sid) == "t:1"
    _open_claude(conn, sid, 1)
    assert S.asked_on(conn, sid) is None
    begin_write(conn)
    S.mark_asked(conn, sid, "t:2")
    conn.commit()
    begin_write(conn)
    S.mark_asked(conn, sid, None)
    conn.commit()
    assert S.asked_on(conn, sid) is None


def _set_nonce(c, sid, nonce):
    c.execute("UPDATE aloud_sessions SET claude_nonce = ? WHERE id = ?", (nonce, sid))
    c.commit()


def test_the_assistant_guard(conn, cfg, world, tmp_path):
    sid = _live(conn)
    _set_nonce(conn, sid, "n1")
    n = {"nonce": "n1"}
    _open(conn, sid, 1, front="t:1")
    assert _assist(conn, sid, front_bound=True, **n) == "closed"                  # none open
    _open_claude(conn, sid, 1, presses=0, front="t:1")
    assert _assist(conn, sid, front_bound=True, **n) is None
    _open(conn, sid, 2, front="t:1")                                              # a newer turn
    assert _assist(conn, sid, front_bound=False, **n) == "newer"
    _open_claude(conn, sid, 2, presses=0, front="t:1")
    other = connect(tmp_path / "t.db")
    _press(other)
    assert _assist(conn, sid, front_bound=False, **n) == "pressed"
    _open(conn, sid, 3, front="t:A")
    _open_claude(conn, sid, 3, presses=1, front="t:A")                            # the pass holds t:1, the turn was about t:A
    assert _assist(conn, sid, front_bound=True, **n) == "moved"
    assert _assist(conn, sid, front_bound=False, **n) is None
    assert _assist(conn, sid, front_bound=True, seen_front=lambda: "t:A", **n) is None


@pytest.mark.parametrize("row, mine", [(None, None), ("", ""), (None, "n1"), ("n1", None), ("n1", ""), ("", "n1"), ("n1", "n2")])
def test_the_assistant_guard_refuses_a_missing_or_empty_nonce_on_either_side(conn, row, mine):
    """M2 (final round): a NULL or empty nonce on the row or in the child is refused, even when both are missing."""
    sid = _live(conn)
    _set_nonce(conn, sid, row)
    _open(conn, sid, 1, front="t:1")
    _open_claude(conn, sid, 1, presses=0, front="t:1")
    assert _assist(conn, sid, front_bound=False, nonce=mine) == "stale"


def test_ask_stores_a_question_the_next_turn_names(conn):
    sid = _live(conn)
    _open(conn, sid, 5)
    _open_claude(conn, sid, 5)
    begin_write(conn)
    S.ask(conn, sid, 5, {"kind": "decide", "front": "t:1", "args": {"ref": "t:1", "decision": "done"}, "token": "tok", "ask": "Done?"})
    conn.commit()
    q = S.question(conn, sid)
    assert q["seq"] == 5 and q["at"] and q["ask"] == "Done?"


def test_ending_a_session_closes_its_claude_turn(conn):
    for how in ("stop", "end_live", "start"):
        sid = _live(conn, how)
        _open(conn, sid, 1)
        _open_claude(conn, sid, 1)
        begin_write(conn)
        if how == "stop":
            S.stop(conn, sid, "stopped")
        elif how == "end_live":
            S.end_live(conn, "restart")
        else:
            S.start(conn, "Other")
        conn.commit()
        r = _row(conn, sid)
        assert r["ended_at"] and r["claude_seq"] is None and r["claude_presses"] is None and r["claude_front"] is None
        assert r["claude_asked"] is None
        S.stop(conn, S.live(conn)["id"], "stopped") if S.live(conn) else None
        conn.commit()


def test_migrations_add_the_columns(tmp_path):
    import sqlite3
    from factotum import db
    old = tmp_path / "old.db"
    c = sqlite3.connect(old)
    c.executescript(db.SCHEMA)
    for t, cols in (("aloud_sessions", ("claude_seq", "claude_presses", "claude_front", "claude_asked")),
                    ("aloud_turns", ("claude_ms", "first_ms", "run_id", "cost_usd", "said", "said_others", "presses")),
                    ("chat_messages", ("via",))):
        keep = [r[1] for r in c.execute(f"PRAGMA table_info({t})") if r[1] not in cols]
        defs = {r[1]: r for r in c.execute(f"PRAGMA table_info({t})")}
        c.execute(f"CREATE TABLE {t}_old AS SELECT {', '.join(keep)} FROM {t}")
        c.execute(f"DROP TABLE {t}")
        c.execute(f"ALTER TABLE {t}_old RENAME TO {t}")
    c.commit()
    c.close()
    c = connect(old)
    for t, cols in (("aloud_sessions", {"claude_seq", "claude_presses", "claude_front", "claude_asked"}),
                    ("aloud_turns", {"claude_ms", "first_ms", "run_id", "cost_usd", "said", "said_others", "presses"}),
                    ("chat_messages", {"via"})):
        assert not cols & {r[1] for r in c.execute(f"PRAGMA table_info({t})")}, t
    init_db(c)
    for t, cols in (("aloud_sessions", {"claude_seq", "claude_presses", "claude_front", "claude_asked"}),
                    ("aloud_turns", {"claude_ms", "first_ms", "run_id", "cost_usd", "said", "said_others", "presses"}),
                    ("chat_messages", {"via"})):
        assert cols <= {r[1] for r in c.execute(f"PRAGMA table_info({t})")}, t


def test_a_fresh_database_has_the_columns(conn):
    have = {r[1] for r in conn.execute("PRAGMA table_info(aloud_sessions)")}
    assert {"claude_seq", "claude_presses", "claude_front", "claude_asked"} <= have
    assert {"via"} <= {r[1] for r in conn.execute("PRAGMA table_info(chat_messages)")}
    assert S.SAID_CAP == 600


def test_ask_refuses_a_question_no_yes_could_answer(conn):
    sid = _live(conn)
    _open(conn, sid, 1)
    good = {"kind": "decide", "front": "t:1", "args": {"ref": "t:1"}, "token": "tok", "ask": "Done?"}
    for bad in ({**good, "args": {"decision": "done"}}, {**good, "token": ""}, {k: v for k, v in good.items() if k != "token"},
                {**good, "kind": "shout"}, {**good, "kind": "day", "ask": None}, {**good, "kind": "heard", "match": {}}, "x"):
        begin_write(conn)
        with pytest.raises(ValueError):
            S.ask(conn, sid, 1, bad)
        conn.rollback()
        assert S.question(conn, sid) is None and _row(conn, sid)["question_json"] is None


def test_the_asks_check_agrees_with_the_turns_check(conn):
    from factotum.aloud import turns as T
    assert S.ASK_KINDS == T.KINDS
    good = {"kind": "decide", "front": "t:1", "args": {"ref": "t:1"}, "token": "tok", "ask": "Done?", "seq": 1}
    samples = [good, {**good, "token": ""}, {**good, "args": {}}, {**good, "kind": "apply", "token": "t"}, {**good, "kind": "apply", "token": None},
               {**good, "kind": "day", "token": None}, {**good, "kind": "day", "front": None}, {**good, "kind": "heard", "match": {"kind": "keep"}},
               {**good, "kind": "heard", "match": {"kind": "nonsense"}}, {**good, "kind": "nope"}, {**good, "args": []}]
    for q in samples:
        assert (S._ask_problem(q) is None) == (T._valid_question(q) is not None), q


def test_a_write_after_the_session_ended_changes_nothing(conn):
    sid = _live(conn)
    _open(conn, sid, 1)
    begin_write(conn)
    S.stop(conn, sid, "stopped")
    S.open_claude(conn, sid, 1, 0, "t:1")
    S.mark_asked(conn, sid, "t:1")
    S.ask(conn, sid, 1, {"kind": "decide", "front": "t:1", "args": {"ref": "t:1"}, "token": "tok", "ask": "Done?"})
    conn.commit()
    r = _row(conn, sid)
    assert r["claude_seq"] is None and r["claude_front"] is None and r["claude_asked"] is None and r["question_json"] is None


def test_a_press_clears_what_claude_asked(conn):
    sid = _live(conn)
    _open(conn, sid, 1)
    begin_write(conn)
    S.mark_asked(conn, sid, "t:1")
    conn.commit()
    assert S.asked_on(conn, sid) == "t:1"
    _press(conn)
    assert S.asked_on(conn, sid) is None and _row(conn, sid)["claude_asked"] is None


def test_what_claude_asked_lasts_asked_s(conn, monkeypatch):
    real = datetime
    sid = _live(conn)
    begin_write(conn)
    S.mark_asked(conn, sid, "t:1")
    conn.commit()
    assert S.ASKED_S == 120 and json.loads(_row(conn, sid)["claude_asked"])["front"] == "t:1"
    for ago, want in ((S.ASKED_S - 5, "t:1"), (S.ASKED_S + 1, None), (-13, "t:1"), (-(review_mcp.CLOCK_SLACK_S + 5), None)):
        at = (real.now(timezone.utc) - timedelta(seconds=ago)).replace(microsecond=0).isoformat()
        conn.execute("UPDATE aloud_sessions SET claude_asked = ? WHERE id = ?", (json.dumps({"front": "t:1", "at": at}), sid))
        conn.commit()
        assert S.asked_on(conn, sid) == want, ago
    for bad in ("t:1", "[1]", '{"front": 3, "at": "x"}', "{"):
        conn.execute("UPDATE aloud_sessions SET claude_asked = ? WHERE id = ?", (bad, sid))
        conn.commit()
        assert S.asked_on(conn, sid) is None, bad
