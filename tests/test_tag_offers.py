"""Task stats 1b, Task 3: what the owner asks for by a tap: the seed, the backfill, re-tag, accepting or dismissing a suggestion,
clearing a set-aside task, the estimates, the routes (a request and a wake; the API never runs Claude), the commands."""
import json
import sqlite3
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from factotum import api, batches, tagging, tags
from factotum.api import NOT_PRESS
from factotum.claude import runner
from factotum.claude.runner import RunResult
from factotum.db import connect, get_settings, init_db, log_run, one, rows, set_setting
from conftest import TODAY
from test_tagging_run import NOW, Stand, all_set, keys_of, mk, name_of, ok, on, plaud, refs_of
from test_tagging_run import _runs_dir  # noqa: F401  (the autouse fixture: run folders under tmp_path)
from test_tagging_command import _main

OLD = "2026-01-05T10:00:00+00:00"                       # long before the arrival horizon


def boom(*a, **k):
    raise AssertionError("no Claude run here")


def model_tag(conn, cfg, tid, versions=None, **lists):
    return batches.apply(conn, [{"op": "tag", "task_id": tid, "fields": {"lists": lists}}], "tagging", TODAY,
                         cause={"kind": "tagging", "versions": versions or tags.versions(cfg, conn)}, tag_keys=tags.keys(cfg, conn))["batch_id"]


def owner_tag(conn, cfg, tid, **lists):
    return batches.apply(conn, [{"op": "tag", "task_id": tid, "fields": {"lists": lists}}], "ui", TODAY, tag_keys=tags.keys(cfg, conn))["batch_id"]


def ids_of(prompt):
    return sorted(int(name_of(prompt, r).split()[-1]) for r in refs_of(prompt))


def drain(conn, cfg, run, limit=40):
    for _ in range(limit):
        before = len(run.calls)
        tagging.job(conn, cfg, None, runner=run, now_utc=NOW)
        if len(run.calls) == before and tagging.current_request(conn) is None:
            return
    raise AssertionError("the job did not stop")


def offered(conn, name="survey design", refs=(1, 2, 3), lst="skills", state="offered"):
    conn.execute("INSERT INTO tag_suggestions (list, key, name, refs_json, origins_json, count, first_at, last_at, state) "
                 "VALUES (?, NULL, ?, ?, ?, ?, ?, ?, ?)", (lst, name, json.dumps(list(refs)), json.dumps(["o1", "o2"]), len(refs),
                                                           NOW.isoformat(), NOW.isoformat(), state))
    conn.commit()
    return conn.execute("SELECT MAX(id) FROM tag_suggestions").fetchone()[0]


def seed_reply(prompt):
    rs = refs_of(prompt)
    return ok({"suggest": [{"name": "Survey design", "refs": rs[:2]}, {"name": "Statistics", "refs": rs[2:3]},
                           {"name": "BDA M.S.", "refs": rs[:1]}, {"name": "Dana Quill", "refs": rs[:2]},
                           {"name": "No refs at all", "refs": ["zzzz"]}]})


def test_the_seed_keeps_suggestions_and_writes_no_tag(conn, cfg):
    assert (tagging.SEED_N, tagging.SEED_TEXT, tagging.SEED_MAX, tagging.SEED_TASKS) == (60, 200, 25, 2)
    for tid in range(1, 63):
        mk(conn, tid, name=f"Task {tid}", status="done", completed_at=f"2026-10-{1 + tid % 28:02d}T10:00:00+00:00",
           context="Q" * 250, counterpart="Dana Quill" if tid == 5 else None)
    mk(conn, 70, name="Task 70", status="open")
    run = Stand(seed_reply)
    c = on(cfg)
    tagging.request(conn, "seed", now=NOW)
    conn.commit()
    assert tagging.due(conn, c, None, now_utc=NOW)
    line = tagging.job(conn, c, None, runner=run, now_utc=NOW)
    assert line == "Skills suggested: 2 kept of 4." and len(run.calls) == 1 and tagging.current_request(conn) is None
    kind, prompt, kw = run.calls[0]
    assert kind == "tagging" and kw["tools"] == "" and kw["allowed_tools"] == []
    shown = ids_of(prompt)
    assert len(shown) == 60 and 70 not in shown                       # the newest 60 finished; never an open task
    assert '  text: "' + "Q" * 200 + '"' in prompt and "Q" * 201 not in prompt and "Dana" not in prompt
    got = {r["name"]: r["state"] for r in rows(conn, "SELECT name, state FROM tag_suggestions")}
    assert got == {"Survey design": "offered", "Statistics": "waiting"}  # 2 tasks of 1 origin: offered; a project, a person: refused
    assert one(conn, "SELECT COUNT(*) n FROM task_tags")["n"] == 0 and one(conn, "SELECT COUNT(*) n FROM batches")["n"] == 0
    r = one(conn, "SELECT kind, ok, summary FROM runs WHERE kind = 'tagging'")
    assert r == {"kind": "tagging", "ok": 1, "summary": "By request: Skills suggested: 2 kept of 4."}
    assert tagging.job(conn, c, None, runner=run, now_utc=NOW) is None and len(run.calls) == 1      # one run, then cleared


def _backfill_world(conn):
    """Tasks 1-5 and 12 earlier (two recordings, two lone tasks), 6 an imported faded task (last), 11 newly arrived."""
    projects = {1: "P1", 2: "P2", 3: "P1", 4: "P2", 5: "P1", 12: "P1", 6: "P2"}
    for tid in (1, 2, 3, 4, 5):
        mk(conn, tid, created_at=OLD, project=projects[tid])
    mk(conn, 6, created_at=OLD, project="P2", status="faded")
    conn.execute("INSERT INTO links (task_id, kind, ref, created_at) VALUES (6, 'notion_page', 'abc', '2026-01-01')")
    plaud(conn, 1, "of_a"); plaud(conn, 2, "of_a"); plaud(conn, 3, "of_b"); plaud(conn, 4, "of_b")
    set_setting(conn, tagging.SINCE_KEY, 10)
    conn.commit()
    mk(conn, 11)                                                          # an hour old: arrival, never the backfill's
    mk(conn, 12, created_at=(NOW - timedelta(days=30)).isoformat(), project="P1")     # above the stamp, past the horizon


def test_the_backfill_runs_one_origin_unless_asked_mixed(conn, cfg, tmp_path):
    c = on(cfg, hourly_cap=50)
    _backfill_world(conn)
    assert tagging.backfill_ids(conn, c) == [1, 2, 3, 4, 5, 12, 6]      # imported faded tasks last; 11 is arrival
    run = Stand()
    assert tagging.wants(conn, c, now_utc=NOW)["arrival"] == [11]
    tagging.request(conn, "backfill", now=NOW)
    conn.commit()
    drain(conn, c, run)
    assert [ids_of(p) for _, p, _ in run.calls] == [[11], [1, 2], [3, 4], [5], [12], [6]]
    assert all(all_set(conn, t) for t in (1, 2, 3, 4, 5, 6, 11, 12))
    assert all(r["summary"].startswith("By request: ") for r in rows(conn, "SELECT summary FROM runs WHERE kind = 'tagging' ORDER BY id")[1:])
    assert rows(conn, "SELECT summary FROM runs WHERE kind = 'tags'") == [{"summary": "Earlier tasks: 7 tagged, 0 set aside."}]
    assert tagging.current_request(conn) is None and tagging.backfill_ids(conn, c) == []

    m = connect(tmp_path / "m.db")
    init_db(m)
    _backfill_world(m)
    run = Stand()
    tagging.request(m, "backfill", mixed=True, limit=5, now=NOW)
    m.commit()
    drain(m, c, run)
    assert [ids_of(p) for _, p, _ in run.calls] == [[11], [1, 3, 5, 12], [2]]     # by project; the limit cuts the second run
    assert rows(m, "SELECT summary FROM runs WHERE kind = 'tags'") == [{"summary": "Earlier tasks: 5 tagged, 0 set aside."}]
    assert tagging.backfill_ids(m, c) == [4, 6]


def test_retag_takes_only_earlier_versions_of_model_lists(conn, cfg):
    c = on(cfg, hourly_cap=50)
    for tid in (1, 2, 3, 4):
        mk(conn, tid, created_at=OLD)
    plaud(conn, 1, "of_x"); plaud(conn, 4, "of_x")                      # one origin: one run of two
    old = tags.versions(c, conn)
    for tid in (1, 2, 3, 4):
        model_tag(conn, c, tid, type=["writing"], skill=[], signal=[])
    set_setting(conn, tags.ADDED_KEY, {"skills": [{"key": "sql", "name": "SQL", "description": "Databases and queries."}]})
    conn.commit()
    assert tags.versions(c, conn)["skill"] != old["skill"] and tags.versions(c, conn)["type"] == old["type"]
    model_tag(conn, c, 2, skill=["sql"])                                  # tagged against today's version
    owner_tag(conn, c, 3, skill=["sql"])                                  # his: never re-tagged
    assert tagging.retag_ids(conn, c, "skill") == [1, 4] and tagging.retag_ids(conn, c, "type") == []
    set_setting(conn, tagging.SINCE_KEY, 10)
    tagging.request(conn, "retag", list_="skill", now=NOW)
    conn.commit()
    fails = [True]

    def reply(p):
        if fails and len(refs_of(p)) == 2:
            fails.clear()
            return RunResult(False, None, "", 0.01, 10, error="claude: the reply broke")
        return ok({"tags": [{"ref": r, "type": "engineering", "skills": ["sql"], "signals": ["decided"]} for r in refs_of(p)]})
    run = Stand(reply)
    tagging.job(conn, c, None, runner=run, now_utc=NOW)
    assert [g["lists"] for g in get_settings(conn)[tagging.GROUPS_KEY]] == [["skill"], ["skill"]]    # the halves keep their list
    drain(conn, c, run)
    assert [ids_of(p) for _, p, _ in run.calls] == [[1, 4], [1], [4]]
    for tid in (1, 4):
        assert keys_of(conn, tid) == {"type": ["writing"], "skill": ["sql"], "signal": []}         # only the list named
    assert tagging.retag_ids(conn, c, "skill") == [] and tags.state(conn, [3])[3]["skill"].owner
    assert rows(conn, "SELECT summary FROM runs WHERE kind = 'tags'") == [{"summary": "Re-tag of skills: 2 tagged."}]
    assert not tagging.current_request(conn) and tagging._pending(conn) == []


def test_a_request_runs_whatever_the_switch_says(conn, cfg, monkeypatch):
    """The lead's resolution (design §6.10 is silent): the switch is about tasks tagged by themselves; a request is his tap.
    With the switch off and no request nothing runs and nothing is written; with a request it runs, and no stamp is written."""
    from factotum.scheduler import Scheduler
    mk(conn, 1, created_at=OLD); mk(conn, 2, created_at=OLD)
    run = Stand()
    assert not tagging.due(conn, cfg, None, now_utc=NOW) and tagging.job(conn, cfg, None, runner=run, now_utc=NOW) is None
    s = Scheduler(cfg, conn, push=lambda *a, **k: None)
    monkeypatch.setattr(runner, "run", run)
    s.tick(datetime(2026, 11, 1, 10, 0))
    assert run.calls == [] and tagging.SINCE_KEY not in get_settings(conn) and "state.last_run.tags" not in get_settings(conn)
    tagging.request(conn, "backfill", now=NOW)
    conn.commit()
    assert tagging.due(conn, cfg, None, now_utc=NOW)
    did = s.tick(datetime(2026, 11, 1, 10, 1))
    assert len(run.calls) == 1 and all_set(conn, 1) and any("Earlier tasks" in d or "tagged" in d for d in did)
    s.tick(datetime(2026, 11, 1, 10, 2))
    assert len(run.calls) == 2 and all_set(conn, 2) and tagging.current_request(conn) is None
    assert tagging.SINCE_KEY not in get_settings(conn) and not conn.in_transaction


def test_accept_makes_the_key_from_his_words_and_tags_the_calling_tasks_with_no_run(conn, cfg, monkeypatch):
    monkeypatch.setattr(runner, "run", boom)
    for tid in (1, 2, 3, 4):
        mk(conn, tid, created_at=OLD)
    set_setting(conn, tags.ADDED_KEY, {"skills": [{"key": "sql", "name": "SQL", "description": "Databases and queries."}]})
    conn.commit()
    model_tag(conn, cfg, 1, type=["writing"], skill=[], signal=[])
    owner_tag(conn, cfg, 3, skill=["sql"])                                # his skills list: skipped
    sid = offered(conn, refs=(1, 2, 3))
    assert tagging._slug("Survey Design!") == "survey_design" and tagging._slug("3D printing") == "s_3d_printing"
    out = tagging.accept(conn, cfg, sid, "  Survey   Design. ", "Designing questionnaires\nand samples.", TODAY)
    assert out["key"] == "survey_design" and out["name"] == "Survey Design." and out["tagged"] == 2 and not conn.in_transaction
    entry = tags.lists(cfg, conn)["skill"][1]
    assert (entry.key, entry.name, entry.description, entry.added) == ("survey_design", "Survey Design.", "Designing questionnaires and samples.", True)
    assert one(conn, "SELECT state, key FROM tag_suggestions WHERE id = ?", (sid,)) == {"state": "accepted", "key": "survey_design"}
    assert keys_of(conn, 1)["skill"] == ["survey_design"] and keys_of(conn, 2)["skill"] == ["survey_design"] and keys_of(conn, 3)["skill"] == ["sql"]
    b = one(conn, "SELECT source, cause_json FROM batches WHERE id = ?", (out["batch_id"],))
    cause = json.loads(b["cause_json"])
    assert b["source"] == "tagging" and cause["queue"] == "accept" and cause["versions"] == tags.versions(cfg, conn)
    assert not tags.state(conn, [1])[1]["skill"].owner                    # the model's list, the key added to it
    sid2 = offered(conn, name="survey stuff", refs=(4,))
    assert tagging.accept(conn, cfg, sid2, "Survey/Design", "Another one.", TODAY)["key"] == "survey_design_2"
    batches.undo(conn, out["batch_id"])
    assert keys_of(conn, 1)["skill"] == [] and keys_of(conn, 2)["skill"] == []
    assert [e.key for e in tags.lists(cfg, conn)["skill"]] == ["sql", "survey_design", "survey_design_2"]      # the entry stays
    proj = offered(conn, name="bda thing", refs=(4,))
    assert tagging.accept(conn, cfg, proj, "BDA M.S.", "His own words are his.", TODAY)["key"] == "bda_m_s"   # ruling 1: no project refusal


def test_accept_refuses_a_bad_name_or_an_empty_description(conn, cfg):
    mk(conn, 1)
    sid = offered(conn, refs=(1,))
    waiting = offered(conn, name="later", refs=(1,), state="waiting")
    for name, desc, why in (("", "x", "name_empty"), ("Survey Design!", "x", "name_chars"), ("a@b.example.com", "x", "name_link"),
                            ("Writing", "x", "name_exists"), ("Led others", "x", "name_exists"), ("one two three four five", "x", "name_words"),
                            ("Room 123", "x", "name_digits"), ("Survey design", "   ", "bad_description"),
                            ("Survey design", "d" * 301, "bad_description")):
        with pytest.raises(tagging.Refused) as e:
            tagging.accept(conn, cfg, sid, name, desc, TODAY)
        conn.rollback()
        assert e.value.status == 400 and str(e.value) == tagging.WORDS[why], (name, desc)
    with pytest.raises(tagging.Refused) as e:
        tagging.accept(conn, cfg, waiting, "Later", "x", TODAY)
    conn.rollback()
    assert e.value.status == 409 and str(e.value) == tagging.WORDS["not_offered"]
    assert tags.ADDED_KEY not in get_settings(conn) and one(conn, "SELECT state FROM tag_suggestions WHERE id = ?", (sid,))["state"] == "offered"
    assert tagging.accept(conn, cfg, sid, "Survey design", "d" * 300, TODAY)["key"] == "survey_design"


def test_dismiss_and_clear_aside(conn, cfg):
    mk(conn, 1, created_at=OLD); mk(conn, 2, created_at=OLD)
    sid = offered(conn, name="Survey design", refs=(1,))
    tagging.dismiss(conn, sid)
    conn.commit()
    tagging.note_suggestions(conn, cfg, [{"list": "skills", "name": "survey DESIGN", "task_ids": [1, 2]}], threshold_tasks=1, threshold_origins=1)
    conn.commit()
    assert one(conn, "SELECT state, count FROM tag_suggestions WHERE id = ?", (sid,)) == {"state": "dismissed", "count": 2}
    with pytest.raises(tagging.Refused) as e:
        tagging.dismiss(conn, sid)
    assert e.value.status == 409
    conn.execute("INSERT INTO tag_attempts (task_id, attempts, set_aside_at, last_error) VALUES (2, 2, ?, 'shape')", (NOW.isoformat(),))
    conn.commit()
    assert tagging.backfill_ids(conn, cfg) == [1]
    tagging.clear_aside(conn, 2)
    conn.commit()
    assert one(conn, "SELECT COUNT(*) n FROM tag_attempts")["n"] == 0 and tagging.backfill_ids(conn, cfg) == [1, 2]
    with pytest.raises(tagging.Refused) as e:
        tagging.clear_aside(conn, 2)
    assert e.value.status == 409 and str(e.value) == tagging.WORDS["not_aside"]


def test_the_estimates_and_counts(conn, cfg):
    # measured by T1, 2026-11-27 (one task $0.0312, twenty $0.0542 to $0.0610, the seed $0.0508): the design's estimates replaced
    assert (tagging.EST_ONE, tagging.EST_TWENTY, tagging.EST_SEED) == ((0.03, 0.04), (0.05, 0.065), (0.05, 0.06))
    assert (tagging.CHECK_N, tagging.CHECK_SIGNALS) == (40, 15)
    assert tagging._price(1, 0) == 0.03 and tagging._price(20, 1) == 0.065 and abs(tagging._price(10, 0) - (0.03 + 0.02 * 9 / 19)) < 1e-12
    for tid in range(1, 41):
        mk(conn, tid, created_at=OLD, project="P1")
        plaud(conn, tid, f"of_{(tid + 1) // 2}")                          # twenty recordings of two tasks each
    ids = tagging.backfill_ids(conn, cfg)
    one_ = tagging.estimate(conn, cfg, ids, mixed=False)
    mixed = tagging.estimate(conn, cfg, ids, mixed=True)
    two = 0.03 + 0.02 / 19                                                # measured by T1, 2026-11-27
    assert one_ == {"tasks": 40, "runs": 20, "usd": [round(20 * two, 2), round(20 * (0.04 + 0.025 / 19), 2)], "hours": round(20 / 6, 1)}
    assert mixed == {"tasks": 40, "runs": 2, "usd": [0.10, 0.13], "hours": 0.3}
    assert one_["usd"][0] > mixed["usd"][1]                               # one origin a run is the dearer way
    v = tagging.settings_view(conn, cfg, TODAY)
    assert v["earlier"] == {"tasks": 40, "origins": 20, "one_origin": one_, "mixed": mixed}
    assert v["seed"] == {"finished": 0, "usd": [0.05, 0.06]} and v["older"]["skill"]["tasks"] == 0      # measured by T1, 2026-11-27


def _app(cfg, tmp_path):
    app = api.create_app(cfg, db_path=str(tmp_path / "a.db"))
    return app, TestClient(app), app.state.conn


def test_the_routes_ask_the_scheduler_and_never_run(cfg, tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "run", boom)
    monkeypatch.setattr(tagging, "run_group", boom)
    monkeypatch.setattr(tagging, "seed", boom)
    app, client, conn = _app(cfg, tmp_path)
    mk(conn, 1, created_at=OLD); mk(conn, 2, created_at=OLD)
    post = lambda path, body: client.post(f"/api/stats/tags/{path}", json=body)      # noqa: E731
    r = post("backfill", {"mixed": False})
    assert r.status_code == 409 and r.json()["detail"] == "This instance runs no scheduler, so nothing here can start a run."
    woke = []
    app.state.scheduler = SimpleNamespace(wake=lambda: woke.append(1))
    assert post("backfill", {"limit": 0}).status_code == 400 and post("retag", {"list": "kind"}).status_code == 400
    assert post("seed", {}).json()["detail"] == tagging.WORDS["no_finished"] and not woke
    assert post("retag", {"list": "skill"}).json()["detail"] == tagging.WORDS["no_retag"]
    r = post("backfill", {"mixed": True, "limit": 5})
    assert r.status_code == 200 and r.json()["asked"] is True and woke == [1]
    req = get_settings(conn)[tagging.REQUEST_KEY]
    assert {k: req[k] for k in ("kind", "mixed", "list", "limit", "done")} == {"kind": "backfill", "mixed": True, "list": None, "limit": 5, "done": 0}
    assert r.json()["stats_tags"]["request"]["left"] == 2 and r.json()["stats_tags"]["scheduler"] is True
    assert req["estimate_usd"] == r.json()["stats_tags"]["earlier"]["mixed"]["usd"][1] == 0.04 and req["version"] is None     # measured by T1, 2026-11-27
    r = post("backfill", {})
    assert r.status_code == 409 and r.json()["detail"] == "A request is already running." and woke == [1]
    r = post("stop", {})
    assert r.status_code == 200 and r.json()["line"] == "Earlier tasks: 0 tagged, 0 set aside. Stopped by request."
    assert tagging.current_request(conn) is None and post("stop", {}).status_code == 409
    sid = offered(conn, refs=(1,))
    assert post(f"suggestions/{sid}/accept", {"name": "Survey design", "description": ""}).status_code == 400
    r = post(f"suggestions/{sid}/accept", {"name": "Survey design", "description": "Questionnaires."})
    assert r.status_code == 200 and r.json()["accepted"]["key"] == "survey_design" and keys_of(conn, 1)["skill"] == ["survey_design"]
    assert post(f"suggestions/{sid}/dismiss", {}).status_code == 409
    sid2 = offered(conn, name="other", refs=(1,))
    assert post(f"suggestions/{sid2}/dismiss", {}).json()["dismissed"] == sid2
    assert post("aside/2/clear", {}).status_code == 409
    assert client.get("/api/stats/tags/check").json() == {"tasks": []}
    assert post("check", {"answers": {}}).status_code == 400
    for path in ("backfill", "seed", "retag", "stop", "suggestions/{sid}/accept", "suggestions/{sid}/dismiss", "aside/{task_id}/clear", "check"):
        assert ("POST", f"/api/stats/tags/{path}") in NOT_PRESS, path
    assert NOT_PRESS[("POST", "/api/stats/tags/backfill")] == "It asks the scheduler to tag tasks; it changes no task or item now."


def test_the_month_at_the_last_30_days_rate(conn, cfg):
    """The fix pass's follow-up: the switch's month is the server's, from the origins of the counted tasks that reached Factotum in
    the last 30 days, at a run's estimate each (never the owner's own figure written into the page)."""
    assert tagging.month(conn) == {"origins": 0, "usd": [0, 0]} and tagging.run_cents() == [3, 6]
    mk(conn, 1); mk(conn, 2); mk(conn, 3); mk(conn, 4)                      # made an hour ago
    plaud(conn, 1, "rec_a"); plaud(conn, 2, "rec_a")                         # one recording: one origin; 3 and 4 one each
    mk(conn, 5, created_at=OLD)                                              # long before the window
    m = tagging.month(conn)
    assert m == {"origins": 3, "usd": [round(3 * tagging.EST_ONE[0], 2), round(3 * tagging.EST_ONE[1], 2)]} == {"origins": 3, "usd": [0.09, 0.12]}
    assert tagging.settings_view(conn, cfg, TODAY)["month"] == m and "month" not in tagging.settings_brief(conn, cfg, TODAY)
    # only what arrival tagging runs for: an imported task (a notion_page link) that reached Factotum yesterday is not counted
    yesterday = (NOW - timedelta(days=1)).isoformat()
    mk(conn, 6, created_at=yesterday)
    conn.execute("INSERT INTO links (task_id, kind, ref, created_at) VALUES (6, 'notion_page', 'page6', ?)", (yesterday,))
    mk(conn, 7, created_at=yesterday)                                        # a hand-made one is
    assert tagging.month(conn)["origins"] == 4


def test_a_tap_on_a_day_the_breaker_tripped_is_refused_and_stores_nothing(cfg, tmp_path):
    """The stage fix pass, F6: three failed runs today rest tagging; a tap answers 409 with the rest's own sentence, stores no
    request and wakes nothing (it used to be stored and end at the next tick, "its runs failed today")."""
    app, client, conn = _app(cfg, tmp_path)
    mk(conn, 1, created_at=OLD); mk(conn, 2, created_at=OLD)
    for _ in range(3):
        log_run(conn, "tagging", 10, ok=False, summary="t1: shape, one failed run alone", error="shape")
    conn.commit()
    woke = []
    app.state.scheduler = SimpleNamespace(wake=lambda: woke.append(1))
    for path, body in (("backfill", {"mixed": False}), ("seed", {}), ("retag", {"list": "skill"})):
        r = client.post(f"/api/stats/tags/{path}", json=body)
        assert r.status_code == 409 and r.json()["detail"] == "Tagging rests until tomorrow: 3 runs failed today.", path
    assert get_settings(conn).get(tagging.REQUEST_KEY) is None and woke == []


BRIEF = {"full", "enabled", "scheduler", "request", "rest", "stopped", "suggestions_offered", "aside_count",
         "day_usd", "day_failures", "run_cents"}   # the day's two bounds and a run's cents: the switch's sentence says them (fix pass, F2)
KEYS = BRIEF | {"month", "lists", "since_id", "arrival_waiting", "earlier", "seed", "older", "aside", "suggestions", "check"}


def test_settings_carries_stats_tags(cfg, tmp_path, monkeypatch):
    app, client, conn = _app(cfg, tmp_path)
    mk(conn, 1, created_at=OLD, name="Book the room", project="BDA M.S.")
    mk(conn, 2, created_at=OLD, project="Unlisted")
    conn.execute("INSERT INTO tag_attempts (task_id, attempts, set_aside_at, last_error) VALUES (2, 2, '2026-11-01T10:00:00+00:00', 'shape')")
    conn.commit()
    offered(conn, name="Survey design", refs=(1, 2))
    brief = client.get("/api/settings").json()["stats_tags"]        # fix round 1: the Settings read is the cheap part only
    assert brief == {"full": False, "enabled": False, "scheduler": False, "request": None, "rest": None, "stopped": None,
                     "suggestions_offered": 1, "aside_count": 1, "day_usd": 0.5, "day_failures": 3, "run_cents": [3, 6]}
    st = client.get("/api/stats/tags").json()
    assert set(st) == KEYS and st["full"] is True and {k: st[k] for k in BRIEF if k != "full"} == {k: brief[k] for k in BRIEF if k != "full"}
    assert set(st["lists"]) == {"type", "skill", "signal"} and st["lists"]["type"]["entries"][0]["key"] == "writing"
    assert st["aside"] == [{"task_id": 2, "name": "Task 2", "attempts": 2, "at": "2026-11-01T10:00:00+00:00"}]
    assert st["suggestions"] == [{"id": 1, "list": "skill", "name": "Survey design", "tasks": 2, "origins": 2, "projects": ["BDA M.S."],
                                  "not_shown": True}]
    assert st["earlier"]["tasks"] == 1 and st["check"] == {"last": None, "unchecked": 0}
    monkeypatch.setattr(tagging, "settings_view", boom)
    assert client.get("/api/settings").json()["stats_tags"] == brief            # the Settings read never passes over the tasks
    r = client.post("/api/stats/tags/suggestions/1/dismiss", json={})
    assert r.status_code == 200 and r.json() == {"dismissed": 1, "stats_tags": None}    # a committed write never answers 500 for its view
    monkeypatch.setattr(tagging, "settings_brief", boom)
    r = client.get("/api/settings")
    assert r.status_code == 200 and r.json()["stats_tags"] is None


def test_the_seed_check_refuses_the_configured_database_and_keeps_its_ceiling(conn, tmp_path, monkeypatch, capsys):
    conn.close()
    db = tmp_path / "t.db"
    copy = tmp_path / "copy.db"
    c2 = connect(copy)
    init_db(c2)
    for tid in (1, 2, 3):
        mk(c2, tid, name=f"Secret name {tid}", status="done", completed_at="2026-10-01T10:00:00+00:00")
    c2.close()
    run = Stand(seed_reply)
    monkeypatch.setattr(runner, "run", run)
    assert _main(monkeypatch, capsys, db, "--seed-skills", "--dry-run", "--ceiling", "0.10")[0] == 2           # no --db
    assert _main(monkeypatch, capsys, db, "--seed-skills", "--dry-run", "--db", str(db), "--ceiling", "0.10")[0] == 2
    assert _main(monkeypatch, capsys, db, "--seed-skills", "--dry-run", "--db", str(tmp_path / "none.db"), "--ceiling", "0.10")[0] == 2
    assert _main(monkeypatch, capsys, db, "--seed-skills", "--dry-run", "--db", str(copy))[0] == 2              # no ceiling
    assert _main(monkeypatch, capsys, db, "--seed-skills", "--db", str(copy), "--ceiling", "0.10")[0] == 2      # not dry: no --db
    assert _main(monkeypatch, capsys, db, "--seed-skills", "--backfill")[0] == 2
    code, out, _ = _main(monkeypatch, capsys, db, "--seed-skills", "--dry-run", "--db", str(copy), "--ceiling", "0.05")
    assert code == 0 and "stopped before the seed" in out and run.calls == []

    def counts():
        k = sqlite3.connect(copy)
        try:
            return {t: k.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("batches", "task_tags", "tag_suggestions", "runs", "settings")}
        finally:
            k.close()
    before = counts()
    code, out, _ = _main(monkeypatch, capsys, db, "--seed-skills", "--dry-run", "--db", str(copy), "--ceiling", "0.10")
    assert code == 0 and len(run.calls) == 1 and run.calls[0][2]["budget_usd"] == 0.10
    assert counts() == dict(before, runs=before["runs"] + 1)
    assert '"Survey design" · would be offered · from Task-' in out
    assert "  refused (project) · from Task-" in out and "BDA M.S." not in out and "Secret name" not in out and "dry run" in out


def test_the_backfill_command_runs_at_once_and_its_dry_run_runs_nothing(conn, tmp_path, monkeypatch, capsys):
    for tid in (1, 2, 3):
        mk(conn, tid, created_at=OLD)
    conn.close()
    db = tmp_path / "t.db"
    run = Stand()
    monkeypatch.setattr(runner, "run", run)
    code, out, _ = _main(monkeypatch, capsys, db, "--backfill", "--dry-run")
    assert code == 0 and run.calls == [] and "earlier tasks: 3 tasks in 3 runs, one origin a run" in out and "(dry run: nothing ran)" in out
    assert _main(monkeypatch, capsys, db, "--backfill", "--limit", "0")[0] == 2 and _main(monkeypatch, capsys, db, "--mixed")[0] == 2
    code, out, _ = _main(monkeypatch, capsys, db, "--backfill", "--mixed", "--limit", "2")
    assert code == 0 and len(run.calls) == 1 and "Earlier tasks: 2 tagged, 0 set aside." in out and "1 left" in out
    code, out, _ = _main(monkeypatch, capsys, db, "--retag", "skill", "--dry-run")
    assert code == 0 and "re-tag of skills: 0 tasks" in out


# --- fix round 1: one tap never spends unattended for long --------------------------------------------------------------------

def failing(p):
    return RunResult(False, None, "", 0.01, 10, error="claude: the reply broke")


def test_a_failing_request_ends_on_the_day_its_runs_fail(conn, cfg):
    for tid in (1, 2, 3, 4, 5):
        mk(conn, tid, created_at=OLD)                                     # five origins; the switch is off: only the request runs
    tagging.request(conn, "backfill", now=NOW, estimate_usd=10.0)
    conn.commit()
    run = Stand(failing)
    for _ in range(6):
        tagging.job(conn, cfg, None, runner=run, now_utc=NOW)
    assert len(run.calls) == 3 and tagging.current_request(conn) is None                 # a tap costs at most three failed runs
    said = "Stopped: its runs failed today. Tap again to go on."
    assert tagging.WORDS["stop_failed"] == said and tagging.settings_brief(conn, cfg, TODAY)["stopped"] == said
    assert tagging.settings_view(conn, cfg, TODAY)["stopped"] == said
    assert rows(conn, "SELECT summary FROM runs WHERE kind = 'tags' AND ok = 1") == [{"summary": "Earlier tasks: 0 tagged, 1 set aside. " + said}]
    tomorrow = datetime.now() + timedelta(days=1)
    assert tagging.job(conn, cfg, tomorrow, runner=run, now_utc=NOW + timedelta(days=1)) is None and len(run.calls) == 3
    tagging.request(conn, "backfill", now=NOW, estimate_usd=10.0)                        # the next tap clears the sentence
    assert tagging.settings_brief(conn, cfg, TODAY)["stopped"] is None


def test_a_reply_answering_nothing_is_a_failed_run(conn, cfg):
    c = on(cfg)
    for tid in (1, 2, 3, 4):
        mk(conn, tid, created_at=OLD)
    res = tagging.run_group(conn, c, [1, 2], runner=Stand(lambda p: ok({"tags": []})))
    r = one(conn, "SELECT ok, error FROM runs WHERE kind = 'tagging' ORDER BY id DESC LIMIT 1")
    assert res["ok"] is False and res["code"] == "omitted" and r == {"ok": 0, "error": "omitted: no task was answered"}
    from factotum import definitions
    assert tagging._rested(conn, on(cfg, day_failures=1), definitions.today(cfg))["why"] == "failures"     # the breaker counts it
    some = Stand(lambda p: ok({"tags": [{"ref": refs_of(p)[0], "type": "writing", "skills": [], "signals": []}]}))
    assert tagging.run_group(conn, c, [3, 4], runner=some)["ok"] is True
    assert one(conn, "SELECT ok FROM runs WHERE kind = 'tagging' ORDER BY id DESC LIMIT 1")["ok"] == 1


def test_a_request_ends_past_twice_its_estimate(conn, cfg):
    for tid in (1, 2, 3, 4):
        mk(conn, tid, created_at=OLD)
    tagging.request(conn, "backfill", now=NOW, estimate_usd=0.02)
    conn.commit()
    first = [True]

    def reply(p):
        if first:                                                         # $0.03: not past twice $0.02, so a second run
            first.clear()
            return ok({"tags": [{"ref": x, "type": "writing", "skills": [], "signals": []} for x in refs_of(p)]}, cost=0.03)
        return RunResult(False, None, "", 0.0, 10, error="timeout after 180 s")         # no cost: counted at the budget
    run = Stand(reply)
    for _ in range(5):
        tagging.job(conn, cfg, None, runner=run, now_utc=NOW)
    assert len(run.calls) == 2 and tagging.current_request(conn) is None
    said = "Stopped: its runs came to more than twice the estimate. Tap again to go on."
    assert tagging.WORDS["stop_cost"] == said and tagging.settings_brief(conn, cfg, TODAY)["stopped"] == said
    assert abs(tagging._request_spent(conn, cfg, {"since": "2000-01-01"}) - (0.03 + 0.15)) < 1e-9


def test_a_retag_ends_when_its_list_changes(conn, cfg):
    for tid in (1, 4):
        mk(conn, tid, created_at=OLD)
        model_tag(conn, cfg, tid, type=["writing"], skill=[], signal=[])
    set_setting(conn, tags.ADDED_KEY, {"skills": [{"key": "sql", "name": "SQL", "description": "Databases and queries."}]})
    conn.commit()
    plan = tagging.tap_plan(conn, cfg, "retag", list_="skill")
    assert plan["tasks"] == 2 and plan["version"] == tags.versions(cfg, conn)["skill"]
    tagging.request(conn, "retag", list_="skill", now=NOW, estimate_usd=plan["estimate_usd"], version=plan["version"])
    conn.commit()
    run = Stand(lambda p: ok({"tags": [{"ref": r, "type": "writing", "skills": ["sql"], "signals": []} for r in refs_of(p)]}))
    tagging.job(conn, cfg, None, runner=run, now_utc=NOW)
    assert len(run.calls) == 1 and tagging.current_request(conn) is not None
    sid = offered(conn, name="survey design", refs=(1,))
    tagging.accept(conn, cfg, sid, "Survey design", "Questionnaires.", TODAY)                  # moves the skills list's version
    for _ in range(3):
        tagging.job(conn, cfg, None, runner=run, now_utc=NOW)
    assert len(run.calls) == 1 and tagging.current_request(conn) is None
    said = "Stopped: the list changed. Tap again for a new estimate."
    assert tagging.WORDS["stop_changed"] == said and tagging.settings_brief(conn, cfg, TODAY)["stopped"] == said


def test_accept_maps_a_retired_key_to_its_replacement(conn, cfg):
    import copy
    mk(conn, 1, created_at=OLD)
    set_setting(conn, tags.ADDED_KEY, {"skills": [{"key": "old_one", "name": "Old one", "description": "x."},
                                                  {"key": "sql", "name": "SQL", "description": "y."}]})
    conn.commit()
    model_tag(conn, cfg, 1, skill=["old_one"])
    c2 = copy.deepcopy(cfg)
    c2["taxonomy"]["retired_tags"] = {"skills.old_one": "sql"}
    sid = offered(conn, refs=(1,))
    assert tagging.accept(conn, c2, sid, "Survey design", "Questionnaires.", TODAY)["tagged"] == 1
    assert keys_of(conn, 1)["skill"] == ["sql", "survey_design"]


def test_the_backfill_command_stops_at_the_days_failures(conn, tmp_path, monkeypatch, capsys):
    for tid in (1, 2, 3, 4, 5):
        mk(conn, tid, created_at=OLD)
    conn.close()
    run = Stand(failing)
    monkeypatch.setattr(runner, "run", run)
    code, out, _ = _main(monkeypatch, capsys, tmp_path / "t.db", "--backfill", "--limit", "5")
    assert code == 0 and len(run.calls) == 3 and "stopped: Tagging rests until tomorrow: 3 runs failed today." in out
