"""The fix round after the owner's first real hand-offs (2026-11-26), the server's part. A machine's readiness is kept for
display with its time for as long as the process lives (`handoff_machines.last_ready`), so a card and Settings say "ready ·
checked 3 min ago" instead of "not checked yet" after two minutes or after a folder's defaults change in Settings; nothing
about a send changes (the confirm makes its own fresh check, and the cache that may allow a token is the fingerprinted one,
READY_CACHE_S). A draft made under a folder's old default (plan) can be raised to what the machine allows (act). The model
a run will use is said wherever its settings are: the sheet's sentence, the card's machines, Settings' folder rows. The
machine is the conftest's FakeMachine: nothing is reached."""
import json

import pytest

import conftest
from test_assist_step import app_client  # noqa: F401 — the fixture by name
from test_assist_turn import D, NOW, Sess, _days, db, world  # noqa: F401 — fixtures by name
from test_handoff_send import FIELDS, enable, hcfg, local, machine_ok, sheet

from factotum import config as C, handoff as H, handoff_brief as B, handoff_machines as HM
from factotum.db import begin_write, connect, get_settings


def drafted(s, cfg):
    """A draft as the model's tool writes it, under the EFFECTIVE config (Settings' folders included)."""
    s.seq += 1
    c = connect(s.db)
    ecfg = C.effective(hcfg(cfg), get_settings(c))
    begin_write(c)
    res = H.draft(c, ecfg, D, session_id=s.sid, seq=s.seq, fields=dict(FIELDS))
    c.commit()
    c.close()
    assert res["status"] == "drafted", res
    return int(res["handoff"][2:]), int(res["card"][2:])


@pytest.fixture
def ho(app_client, cfg, fake_machine):
    s, client, ptok = app_client
    enable(client)
    machine_ok(fake_machine, cfg, most="act", where=("worktree", "branch"))
    return s, client, fake_machine


def _folder_plan(client, cfg):
    """The fixture's local folder set to plan (the default a draft is made under)."""
    name, key = local(cfg)
    r = client.put(f"/api/handoff/machines/{name}/folders/{key}", json={"may": "plan"})
    assert r.status_code == 200, r.text
    return name, key


def test_the_last_answer_is_kept_with_its_time_after_the_cache_lapses(ho, cfg, monkeypatch):
    s, client, fm = ho
    name, key = _folder_plan(client, cfg)
    hid, _ = drafted(s, cfg)
    assert client.get(f"/api/handoffs/{hid}").json()["machines"][0]["ready"] is None      # never asked: not checked yet
    assert client.post(f"/api/handoff/machines/{name}/check", json={}).status_code == 200
    calls = len(fm.calls)
    monkeypatch.setattr(HM, "READY_CACHE_S", 0)                                               # the cache has lapsed
    m = client.get(f"/api/handoffs/{hid}").json()["machines"][0]
    assert m["ready"] is not None and m["ready"]["ok"] is True and m["ready"]["checked_at"]
    assert m["ready"]["limits"]["most"] == "act"
    row = next(x for x in client.get("/api/handoff/machines").json()["machines"] if x["name"] == name)
    assert row["ready"]["ok"] is True and row["ready"]["checked_at"] and row["limits"]["most"] == "act"
    assert row["folders_ready"][key]["ok"] is True and row["folders_ready"][key]["checked_at"]
    assert len(fm.calls) == calls                                                              # a display read reaches no machine


def test_a_folder_changed_in_settings_keeps_the_machines_limits_on_the_card(ho, cfg):
    """Item 3's cause: the readiness cache is keyed by a fingerprint of the whole `handoff` config, Settings' folders
    included, so changing a folder's default from plan to act dropped every cached answer at once; the card then had no
    limits and offered only its own values (plan). The last answer is kept for display whatever the fingerprint."""
    s, client, fm = ho
    name, key = _folder_plan(client, cfg)
    hid, _ = drafted(s, cfg)
    assert client.get(f"/api/handoffs/{hid}").json()["settings"]["may"] == "plan"
    client.post(f"/api/handoff/machines/{name}/check", json={})
    assert client.put(f"/api/handoff/machines/{name}/folders/{key}", json={"may": "act"}).status_code == 200
    m = client.get(f"/api/handoffs/{hid}").json()["machines"][0]
    assert m["ready"] is not None and m["ready"]["limits"]["most"] == "act"
    # raised on the card and sent: the PUT keeps it, the confirm's fresh check allows it
    p = client.get(f"/api/handoffs/{hid}").json()
    r = client.put(f"/api/handoffs/{hid}", json={"expect_sha256": p["prompt_sha256"], "settings": dict(p["settings"], may="act")})
    assert r.status_code == 200 and r.json()["handoff"]["settings"]["may"] == "act"
    r = sheet(client, cfg, hid)
    assert r.status_code == 200 and "acting without asking" in r.json()["words"]


def test_an_old_answer_never_allows_a_send(ho, cfg, monkeypatch):
    """Nothing about safety changes: the confirm checks the machine afresh, so a machine that answered ready an hour ago and
    is not signed in now is refused; and `_confirmed_ready` (what the approval reads) is the fingerprinted cache only."""
    s, client, fm = ho
    name, key = _folder_plan(client, cfg)
    hid, _ = drafted(s, cfg)
    client.post(f"/api/handoff/machines/{name}/check", json={})
    monkeypatch.setattr(HM, "READY_CACHE_S", 0)
    fm.answer("describe", conftest.v2_describe(most="act", where=("worktree", "branch"), logged_in=False))
    before = len(fm.calls)
    r = sheet(client, cfg, hid)
    assert r.status_code == 409 and r.json()["why"] == "not_ready" and "token" not in r.json()
    assert [x["verb"] for x in fm.calls[before:]][:1] == ["describe"]                       # asked afresh
    assert client.get(f"/api/handoffs/{hid}").json()["machines"][0]["ready"]["ok"] is False  # and the newest answer shown
    HM.forget()
    assert HM.last_ready(name, key) is None
    assert H._confirmed_ready(cfg, name, key) is None


def test_an_off_machine_is_not_offered_on_the_card_whatever_it_answered_before(ho, cfg):
    s, client, fm = ho
    name, key = _folder_plan(client, cfg)
    hid, _ = drafted(s, cfg)
    client.post(f"/api/handoff/machines/{name}/check", json={})
    assert client.post(f"/api/handoff/machines/{name}/enabled", json={"on": False}).status_code == 200
    m = client.get(f"/api/handoffs/{hid}").json()["machines"][0]
    assert m["problem"] and name in m["problem"]


def test_the_model_is_said_in_the_sheet_and_shown_with_the_cards_machines(ho, cfg):
    s, client, fm = ho
    name, key = _folder_plan(client, cfg)
    hid, _ = drafted(s, cfg)
    client.post(f"/api/handoff/machines/{name}/check", json={})
    assert client.get(f"/api/handoffs/{hid}").json()["machines"][0]["model"] is None
    assert "the machine's default model" in sheet(client, cfg, hid).json()["words"]
    assert client.put(f"/api/handoff/machines/{name}/folders/{key}", json={"model": "opus"}).status_code == 200
    assert client.get(f"/api/handoffs/{hid}").json()["machines"][0]["model"] == "opus"
    assert "with the model opus" in sheet(client, cfg, hid).json()["words"]


def test_confirm_words_name_the_model():
    s = B.confirm_words(machine="boxa", folder="app", where="worktree", may="act", budget_usd=5, hours=4, mark_words="", model=None)
    assert s == "Send to boxa, app folder, in a new worktree, acting without asking, capped at $5.00, 4 hours, the machine's default model?"
    s = B.confirm_words(machine="boxa", folder="app", where="worktree", may="plan", budget_usd=5, hours=1, mark_words="two mails", model="sonnet")
    assert s == "Send to boxa, app folder, in a new worktree, planning only, capped at $5.00, 1 hour, with the model sonnet? Drafted after reading two mails."
    with pytest.raises(ValueError):
        B.confirm_words(machine="boxa", folder="app", where="worktree", may="plan", budget_usd=5, hours=1, mark_words="", model="a b")
    assert json.dumps(B.WORDS)


def test_the_sheets_model_pattern_is_the_folders():
    assert B.MODEL_WORD_RE == HM.MODEL_RE
