"""The assistant, stage 4, Task 5 (the lead's merge c9ca953): a finding's card tag through the ROUTES. A finding said at a gap
(`GET /api/cards/next`) or in a turn ("what's waiting") has every clip of its sentences tagged {card: id}; the heard report
of the page that holds the session is accepted for it (the card was said to this page), after which "add that to the task"
stages at once and "accept" keeps it; a finding said but not reported heard is asked about first; a heard report for a
finding no clip of this session carried is 409 `not_said`; `cut: true` marks it said, not heard (Planner's call 12)."""
from test_assist_step import app_client  # noqa: F401 — the fixture by name
from test_assist_turn import NAMES, db, world  # noqa: F401 — fixtures by name
from test_cards_api import _say_v, _seq0
from test_findings import TASK, card, make_finding

from factotum import outside, tray
from factotum.aloud import clips as K


def _finding_words(s, cid, hint):
    from factotum import cards
    said = s.read(lambda c: outside.say_card(c, s.cfg, cards.get(c, cid), hint=hint))
    return {t for _, t in K.reply_parts(said)}


def _tray_keys(s):
    return [k for k, _, _ in s.read(lambda c: tray.read(c)["entries"])]


def test_a_findings_clips_are_tagged_and_its_heard_report_lets_the_voice_act(app_client):
    s, client, ptok = app_client
    _seq0(s)
    # 1. said at a gap: every clip tagged, heard whole accepted, then "add that to the task" stages at once on the lookup's task
    a = make_finding(s)
    nxt = client.get(f"/api/cards/next?session_id={s.sid}").json()
    assert nxt["card"]["id"] == a and nxt["clips"] and all(x.get("card") == a for x in nxt["clips"])
    r = client.post(f"/api/cards/{a}/heard", json={"session_id": s.sid, "page_token": ptok, "cut": False})
    assert r.status_code == 200 and r.json() == {"heard": True, "why": None}
    assert card(s, a)["heard_at"] is not None
    r = _say_v(client, s, "add that to the task")
    assert r.status_code == 200, r.text
    assert outside.note_key(TASK, a) in _tray_keys(s) and r.json()["question"] is None
    # 2. read by a spoken "what's waiting": its clips tagged, its heard report accepted, then "accept" keeps it
    b = make_finding(s, title="when does the library open")
    r = _say_v(client, s, "what's waiting")
    assert r.status_code == 200, r.text
    words = _finding_words(s, b, True) | _finding_words(s, b, False)
    mine = [x for x in r.json()["reply"] if x["text"] in words]
    assert mine and all(x.get("card") == b for x in mine)
    assert all("card" not in x for x in r.json()["reply"] if x not in mine)
    r = client.post(f"/api/cards/{b}/heard", json={"session_id": s.sid, "page_token": ptok, "cut": False})
    assert r.status_code == 200 and r.json() == {"heard": True, "why": None}
    r = _say_v(client, s, "accept")
    assert r.status_code == 200, r.text
    assert card(s, b)["state"] == "accepted"
    # 3. read by "what's waiting" and never reported heard: the spoken change asks first and stages nothing
    c3 = make_finding(s, title="what time does the pool close")
    r = _say_v(client, s, "what's waiting")
    assert any(x.get("card") == c3 for x in r.json()["reply"])
    keys0 = _tray_keys(s)
    r = _say_v(client, s, "add that to the task")
    assert r.status_code == 200, r.text
    q = r.json()["question"]
    assert q and q["kind"] == "note" and _tray_keys(s) == keys0
    # 4. cut short: said, not heard
    e = make_finding(s, title="is the museum open on monday")
    nxt = client.get(f"/api/cards/next?session_id={s.sid}").json()
    assert nxt["card"]["id"] == e and all(x.get("card") == e for x in nxt["clips"])
    r = client.post(f"/api/cards/{e}/heard", json={"session_id": s.sid, "page_token": ptok, "cut": True})
    assert r.status_code == 200, r.text
    got = card(s, e)
    assert got["said_at"] is not None and got["heard_at"] is None
    # 5. a finding no clip of this session carried: 409 not_said, nothing marked
    d = make_finding(s, title="when is the next train")
    r = client.post(f"/api/cards/{d}/heard", json={"session_id": s.sid, "page_token": ptok, "cut": False})
    assert r.status_code == 409 and r.json()["why"] == "not_said"
    got = card(s, d)
    assert got["said_at"] is None and got["heard_at"] is None
