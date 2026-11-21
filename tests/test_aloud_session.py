"""Review aloud, part 2, task 6: the one live session. Which device reads Review aloud now (one live row per database; a
second start takes over), when it was last active (a session quiet for STALE_S is over), and `said`, which records for the
driver `aloud` that an item was read out, with the suggested answer it carried. Nothing in `session` commits: the caller
does, as every pass and tray write's caller does."""
import copy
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
