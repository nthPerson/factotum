"""Task stats 1b, Task 3: Check tags. He judges a sample of the model's tags; his answers are one undoable `ui` batch and one
`tag_checks` row of counts; no task is asked twice."""
import json
from datetime import date

import pytest
from fastapi.testclient import TestClient

from factotum import api, batches, tagging, tags
from factotum.db import one, rows
from test_tagging_run import keys_of, mk
from test_tag_offers import model_tag, owner_tag

DAY = date(2026, 11, 27)
RECENT = "2026-11-01T12:00:00+00:00"
TYPES = ("writing", "engineering", "admin")


def closed(conn, tid, at=RECENT, status="done"):
    return mk(conn, tid, status=status, completed_at=at)


def test_the_sample_is_stratified_and_never_a_checked_task(conn, cfg):
    for tid in range(1, 61):
        closed(conn, tid)
        model_tag(conn, cfg, tid, type=[TYPES[tid % 3]], skill=[], signal=["led_others"] if tid <= 20 else [])
    closed(conn, 61, at="2025-10-01T12:00:00+00:00")                       # closed over a year ago
    model_tag(conn, cfg, 61, type=["writing"])
    mk(conn, 62)                                                          # open
    model_tag(conn, cfg, 62, type=["writing"])
    closed(conn, 63)
    owner_tag(conn, cfg, 63, type=["writing"])                            # only his lists: nothing to ask
    closed(conn, 64)
    model_tag(conn, cfg, 64, type=["writing"])
    batches.apply(conn, [{"op": "followup_answer", "task_id": 64, "fields": {"kind": "tag", "answer": "right", "how": "check"}}], "ui", DAY)
    sample = tagging.check_sample(conn, cfg, DAY)
    ids = [t["task_id"] for t in sample]
    assert len(ids) == tagging.CHECK_N == 40 and len(set(ids)) == 40 and not {61, 62, 63, 64} & set(ids)
    assert {t["lists"]["type"]["keys"][0] for t in sample[:3]} == set(TYPES)                 # one per kind used, first
    assert sum(1 for t in sample if t["lists"]["signal"]["keys"]) >= 3 + 15 - 3              # then signals, up to 15 more
    assert sum(1 for t in sample[3:18] if t["lists"]["signal"]["keys"]) == tagging.CHECK_SIGNALS == 15
    assert tagging.check_sample(conn, cfg, DAY) == sample                                     # the same all day
    assert sample[0]["lists"]["type"] == {"keys": [TYPES[sample[0]["task_id"] % 3]], "owner": False, "asked": True}
    assert tagging.settings_view(conn, cfg, DAY)["check"] == {"last": None, "unchecked": 60}


def _world(conn, cfg):
    closed(conn, 1)
    model_tag(conn, cfg, 1, type=["writing"], skill=[], signal=["led_others"])
    closed(conn, 2)
    model_tag(conn, cfg, 2, type=["writing"], skill=[], signal=["decided"])


def test_answers_apply_as_one_undoable_ui_batch_and_one_check_row(cfg, tmp_path, monkeypatch):
    app = api.create_app(cfg, db_path=str(tmp_path / "a.db"))
    client, conn = TestClient(app), app.state.conn
    monkeypatch.setattr(tagging.definitions, "today", lambda c=None: DAY)
    _world(conn, cfg)
    model_batch = one(conn, "SELECT MAX(id) AS b FROM batches")["b"]
    versions = tags.versions(cfg, conn)
    assert [t["task_id"] for t in client.get("/api/stats/tags/check").json()["tasks"]] == [1, 2]
    r = client.post("/api/stats/tags/check", json={"answers": {"1": {"type": ["writing"], "signal": ["led_others"]},
                                                               "2": {"type": ["engineering"], "signal": [], "skill": ["nope"]}}})
    assert r.status_code == 200, r.text
    out = r.json()["checked"]
    assert out["checked"] == 2 and out["type_right"] == 1
    b = one(conn, "SELECT id, source, cause_json FROM batches WHERE id = ?", (out["batch_id"],))
    assert b["source"] == "ui" and json.loads(b["cause_json"]) == {"kind": "check"} and b["id"] == model_batch + 1
    assert keys_of(conn, 2) == {"type": ["engineering"], "skill": [], "signal": []} and keys_of(conn, 1)["type"] == ["writing"]
    st = tags.state(conn, [1, 2])
    assert st[2]["type"].owner and st[2]["signal"].owner and not st[1]["type"].owner and not st[2]["skill"].owner
    ans = {r["task_id"]: r for r in rows(conn, "SELECT task_id, kind, answer, how, detail_json, batch_id FROM task_answers ORDER BY task_id")}
    assert {t: (a["kind"], a["answer"], a["how"], a["batch_id"]) for t, a in ans.items()} == {
        1: ("tag", "right", "check", out["batch_id"]), 2: ("tag", "not_right", "check", out["batch_id"])}
    assert json.loads(ans[2]["detail_json"]) == {"type": {"was": ["writing"], "now": ["engineering"]},
                                                 "signal": {"was": ["decided"], "now": []},
                                                 "skill": {"was": [], "now": []},
                                                 "versions": {"type": versions["type"], "signal": versions["signal"], "skill": versions["skill"]}}
    chk = one(conn, "SELECT n, versions_json, type_right, type_asked, batch_id, skills_json, signals_json FROM tag_checks")
    assert chk == {"n": 2, "versions_json": json.dumps(versions), "type_right": 1, "type_asked": 2, "batch_id": out["batch_id"],
                   "skills_json": json.dumps({"precision": [0, 0], "recall": [0, 0]}),
                   "signals_json": json.dumps({"decided": [0, 1], "led_others": [1, 1]})}
    again = client.post("/api/stats/tags/check", json={"answers": {"1": {"type": ["admin"]}}})
    assert again.status_code == 400 and again.json()["detail"] == tagging.WORDS["check_empty"]          # never asked twice
    assert client.get("/api/stats/tags").json()["check"]["last"]["n"] == 2
    u = client.post(f"/api/batches/{out['batch_id']}/undo", json={}).json()
    assert u["skipped"] == [], u
    assert keys_of(conn, 2) == {"type": ["writing"], "skill": [], "signal": ["decided"]} and not tags.state(conn, [2])[2]["type"].owner
    assert one(conn, "SELECT COUNT(*) AS n FROM task_answers WHERE removed_batch_id IS NULL")["n"] == 0          # marked removed
    assert [t["task_id"] for t in tagging.check_sample(conn, cfg, DAY)] == [1, 2]              # live again: may be checked again
    assert client.get("/api/stats/tags").json()["check"]["last"] is None                        # its sitting's batch undone: skipped


def test_a_list_he_set_is_shown_not_asked(conn, cfg):
    closed(conn, 1)
    model_tag(conn, cfg, 1, type=["writing"], signal=["decided"])
    owner_tag(conn, cfg, 1, type=["admin"])
    sample = tagging.check_sample(conn, cfg, DAY)
    assert sample[0]["lists"] == {"type": {"keys": ["admin"], "owner": True, "asked": False},
                                  "skill": {"keys": [], "owner": False, "asked": False},
                                  "signal": {"keys": ["decided"], "owner": False, "asked": True}}
    out = tagging.check_answers(conn, cfg, {1: {"type": ["engineering"], "signal": ["decided"]}}, DAY)
    assert out["checked"] == 1 and keys_of(conn, 1)["type"] == ["admin"]
    a = one(conn, "SELECT answer, detail_json FROM task_answers WHERE task_id = 1")
    assert a["answer"] == "right" and set(json.loads(a["detail_json"])) == {"signal", "versions"}
    with pytest.raises(tagging.Refused):
        tagging.check_answers(conn, cfg, {1: {"signal": []}}, DAY)
