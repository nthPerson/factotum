"""The assistant, stage 2A, Task 5 commit C: what of an aloud session row leaves the server. `session.public` is a fixed
ALLOWLIST (`session.PUBLIC`: what the page reads, `id` and `device`, and the plainly harmless identity fields), used by
every route that sends a session out; a nonce, a standing question with its single-use token, the Claude turn's columns,
the page token's hash, the focus and every column added later stay on the server. `session.start` and `session.live`
themselves are unchanged for their Python callers."""
import json
import re
from pathlib import Path

from test_aloud_api import _on, client, made  # noqa: F401  (fixtures)

from factotum.aloud import session as S

ROOT = Path(__file__).resolve().parent.parent
NEVER = ("claude_nonce", "question_json", "claude_seq", "claude_presses", "claude_front", "claude_asked", "claude_focus", "claude_viewed",
         "page_token_hash", "focus_heard", "last_act_json", "card_said_json", "thread_id")
NONCE, TOKEN, HASH = "nonce-1f2e3d", "token-9a8b7c", "hash-5d4c3b"


def test_the_allowlist_is_what_the_page_reads_and_identity_only():
    assert S.PUBLIC == ("id", "device", "started_at", "ended_at", "pass_id", "mode")
    assert not set(NEVER) & set(S.PUBLIC)
    page = (ROOT / "factotum" / "web" / "app.js").read_text()
    for key in ("id", "device"):                                                 # the page's reads of a session object
        assert re.search(rf"(r\.session|info\.live|n\.aloud|mine|live)\.{key}\b", page), key
    assert S.public(None) is None
    row = {c: f"v-{c}" for c in S.PUBLIC + NEVER + ("x_later",)}
    assert S.public(row) == {c: f"v-{c}" for c in S.PUBLIC}
    assert S.public({"id": 3, "device": "Desk", "started_at": "t"}) == {"id": 3, "device": "Desk", "started_at": "t"}


def _secrets_on_the_row(conn, sid):
    q = {"kind": "decide", "front": "t:1", "args": {"ref": "t:1"}, "token": TOKEN, "ask": "Mark it done?", "seq": 1, "at": "x"}
    conn.execute("UPDATE aloud_sessions SET claude_nonce = ?, question_json = ?, page_token_hash = ?, claude_focus = '1.2', focus_heard = '1.2',"
                 " claude_seq = 4, claude_front = 't:1', last_act_json = '{}', x_later = 'later-secret' WHERE id = ?",
                 (NONCE, json.dumps(q), HASH, sid))
    conn.commit()


def _clean(answer) -> None:
    text = json.dumps(answer)
    for s in (NONCE, TOKEN, HASH, "later-secret", "question_json", "claude_nonce", "x_later", "page_token_hash"):
        assert s not in text, s


def test_no_route_sends_a_session_rows_secrets(client, monkeypatch):   # noqa: F811
    _on(client, monkeypatch)
    conn = client.app.state.conn
    conn.execute("ALTER TABLE aloud_sessions ADD COLUMN x_later TEXT")             # a column a later build adds
    conn.commit()
    st = client.post("/api/aloud/start", json={"device": "Desk"}).json()
    assert set(st["session"]) == set(S.PUBLIC) and st["session"]["device"] == "Desk"
    sid = st["session"]["id"]
    _secrets_on_the_row(conn, sid)
    got = client.get("/api/aloud").json()
    assert set(got["live"]) <= set(S.PUBLIC) and got["live"]["id"] == sid
    _clean(got)
    now = client.get("/api/review/pass/now").json()
    assert set(now["aloud"]) <= set(S.PUBLIC) and now["aloud"]["id"] == sid
    _clean(now)
    two = client.post("/api/aloud/start", json={"device": "Phone"}).json()           # a takeover: the new row and the one taken
    _clean(two)
    assert set(two["session"]) == set(S.PUBLIC) and two["took_over"] == {"id": sid, "device": "Desk"}
    _secrets_on_the_row(conn, two["session"]["id"])
    gone = client.post("/api/aloud/speak", json={"session_id": sid, "key": "t:1"})   # the old session: 409 with the live one
    assert gone.status_code == 409 and set(gone.json()["live"]) <= set(S.PUBLIC)
    _clean(gone.json())
    _clean(client.post("/api/aloud/stop", json={"session_id": two["session"]["id"], "why": "stopped"}).json())


def test_python_callers_still_get_the_whole_row(conn):
    s, _ = S.start(conn, "Desk")
    conn.commit()
    assert "claude_nonce" in s and "question_json" in s and "walks_open" in s


def test_a_route_projects_whatever_live_hands_it(client, monkeypatch):   # noqa: F811
    """`live` answers three keys today; were it to answer the whole row, the routes would still send PUBLIC only."""
    _on(client, monkeypatch)
    conn = client.app.state.conn
    sid = client.post("/api/aloud/start", json={"device": "Desk"}).json()["session"]["id"]
    conn.execute("ALTER TABLE aloud_sessions ADD COLUMN x_later TEXT")
    conn.commit()
    _secrets_on_the_row(conn, sid)
    monkeypatch.setattr(S, "live", lambda c: S._open_row(c))
    for answer in (client.get("/api/aloud").json()["live"], client.get("/api/review/pass/now").json()["aloud"]):
        assert set(answer) == set(S.PUBLIC) and answer["id"] == sid
        _clean(answer)
    two = client.post("/api/aloud/start", json={"device": "Phone"}).json()["session"]["id"]
    _secrets_on_the_row(conn, two)
    gone = client.post("/api/aloud/speak", json={"session_id": sid, "key": "t:1"})
    assert gone.status_code == 409 and set(gone.json()["live"]) == set(S.PUBLIC)
    _clean(gone.json())


def test_a_row_missing_allowlisted_keys_is_never_sent_whole():
    """M11: the projection takes the PUBLIC keys a row holds and nothing else, whatever it lacks."""
    assert S.public({"id": 1, "claude_nonce": "x"}) == {"id": 1}
    assert S.public({"claude_nonce": "x", "question_json": "{}"}) == {}
