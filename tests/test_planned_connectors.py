"""The planned day, stage 1, Task 4: the connectors, the planner skill and Chat take the `plan` op (the validator refuses what the op
would refuse, with the op's sentences), the read tools show `planned` on a planned open task only, and the help text is plain.
Made-up task names only."""
import json
from datetime import timedelta

from factotum import batches, chat, definitions, mcp_server as M, plans
from factotum.db import connect, init_db
from stage4_helpers import TODAY, mk

FORBIDDEN = ("overdue", "slipped", "blocked", "dependency")


def _rpc(ctx, method, params=None):
    msg = {"jsonrpc": "2.0", "id": 1, "method": method}
    if params is not None:
        msg["params"] = params
    return M.dispatch(ctx, msg)


def _call(ctx, name, **args):
    resp = _rpc(ctx, "tools/call", {"name": name, "arguments": args})
    text = "".join(c["text"] for c in resp["result"]["content"] if c["type"] == "text")
    assert not resp["result"]["isError"], text
    return json.loads(text)


def _ctx(cfg, tmp_path, **kw):
    return M.Context(connect(tmp_path / "t.db"), cfg, today=TODAY, **kw)


def _wctx(cfg, tmp_path, **kw):
    return _ctx(cfg, tmp_path, run_dir=tmp_path / "run", writer=lambda: connect(tmp_path / "t.db"), **kw)


def _db(tmp_path, n=3):
    c = connect(tmp_path / "t.db")
    init_db(c)
    for i in range(1, n + 1):
        mk(c, i)
    return c


def _p(tid, day):
    return {"op": "plan", "task_id": tid, "fields": {"day": day}}


def test_the_validator_takes_a_plan_and_refuses_what_the_op_would(cfg, tmp_path):
    c = _db(tmp_path, 3)
    mk(c, 4, status="done")
    ctx = _ctx(cfg, tmp_path)
    today = TODAY.isoformat()
    far_ok = (TODAY + timedelta(days=366)).isoformat()
    far = (TODAY + timedelta(days=367)).isoformat()
    past = (TODAY - timedelta(days=1)).isoformat()
    ok, rej, ign = M._validate_changes(ctx, [_p(1, today), _p(2, far_ok), _p(3, None)])
    assert rej == [] and ign == [] and ok == [_p(1, today), _p(2, far_ok), _p(3, None)]
    ok, rej, ign = M._validate_changes(ctx, [{"op": "plan", "task_id": 1, "fields": {"day": today, "due": today}}])
    assert ok == [_p(1, today)] and rej == [] and len(ign) == 1 and "due is not read" in ign[0]
    creates = [{"op": "create", "fields": {"name": "Made-up new task", "ref": "n"}}, _p("n", today)]
    ok, rej, _ = M._validate_changes(ctx, creates)
    assert rej == [] and ok[1] == _p("n", today)
    ok, rej, _ = M._validate_changes(ctx, [_p("n", today)])
    assert ok == [] and "must be an integer" in rej[0]
    before = [_p("n", today), {"op": "create", "fields": {"name": "Made-up later task", "ref": "n"}}]
    ok, rej, _ = M._validate_changes(ctx, before)
    assert [c["op"] for c in ok] == ["create"] and "must be an integer" in rej[0]
    ok, rej, _ = M._validate_changes(ctx, [_p(1.0, today)])
    assert ok == [] and "must be an integer" in rej[0]
    ok, rej, _ = M._validate_changes(ctx, [_p(1, past), _p(1, far), _p(1, "fri"), {"op": "plan", "task_id": 1, "fields": {}},
                                           _p(4, today), _p(True, today), _p(99, today)])
    assert ok == []
    assert rej[0] == f"#0: {plans.PAST}" and rej[1] == f"#1: {plans.FAR}" and rej[2] == f"#2: {plans.SHAPE}"
    assert rej[3] == "#3: plan needs fields.day, YYYY-MM-DD or null"
    assert rej[4] == "#4: Task-4 is not open (done)" and "must be an integer" in rej[5] and rej[6] == "#6: no task 99"


def test_stage_changes_then_the_trays_apply_writes_the_plan(cfg, tmp_path):
    from fastapi.testclient import TestClient
    from factotum.api import create_app
    app = create_app(cfg, db_path=str(tmp_path / "t.db"))
    mk(app.state.conn, 1)
    day = (definitions.today(cfg) + timedelta(days=2)).isoformat()
    ctx = _wctx(cfg, tmp_path)
    ctx.today = definitions.today(cfg)
    res = _call(ctx, "stage_changes", changes=[_p(1, day)])
    assert res["staged"] == 1 and res["rejected"] == []
    out = TestClient(app).post(f"/api/proposals/{res['proposal_id']}/apply", json={}).json()
    assert out["applied"] == 1
    assert plans.of(app.state.conn) == {1: day}


def test_apply_changes_counts_one_row_a_plan(cfg, tmp_path):
    c = _db(tmp_path, 1)
    assert M._rows_written(_p(1, "2026-11-02")) == 1 and M.ROWS_PER_OP["plan"] == 1
    day = (definitions.today(cfg) + timedelta(days=1)).isoformat()
    ctx = _wctx(cfg, tmp_path, apply_writes=True, source="connector")
    ctx.today = definitions.today(cfg)
    res = _call(ctx, "apply_changes", changes=[_p(1, day)])
    assert res["applied"] == 1 and plans.of(c) == {1: day}


def test_a_chat_proposal_takes_a_plan_and_refuses_a_past_day(conn, cfg):
    mk(conn, 1)
    mk(conn, 2, status="done")
    today = definitions.today(cfg)
    good, past = (today + timedelta(days=1)).isoformat(), (today - timedelta(days=1)).isoformat()
    data = {"proposals": [_p(1, good), _p(1, None), _p(1, past), {"op": "plan", "task_id": 1, "fields": {}}, _p(2, good), _p(1, "fri")]}
    kept, rej = chat._clean_proposals(conn, cfg, data, {})
    assert [(k["op"], k["task_id"], k["fields"]) for k in kept] == [("plan", 1, {"day": good}), ("plan", 1, {"day": None})]
    assert [r.split(": ", 1)[1] for r in rej] == [plans.PAST, "plan needs fields.day", "Task-2 is not open", plans.SHAPE]


def test_chats_attached_tasks_carry_an_open_tasks_plan_and_are_as_before_without_one(conn, cfg, monkeypatch):
    for i in (1, 2, 3):
        mk(conn, i)
    batches.apply(conn, [_p(1, "2026-11-03"), _p(3, "2026-11-03")], "ui", TODAY)
    batches.apply(conn, [{"op": "done", "task_id": 3, "fields": {}}], "ui", TODAY)
    conn.commit()
    now = {r["id"]: r for r in chat.attached_rows(conn, cfg, [1, 2, 3], TODAY)}
    prompt_now = chat.build_prompt(cfg, conn, "What next?", [2, 3], TODAY)
    assert now[1][plans.FIELD] == "2026-11-03"
    assert plans.FIELD not in now[2] and plans.FIELD not in now[3]
    monkeypatch.setattr(plans, "attach", lambda conn, rows_: rows_)      # the context before the planned day: no plan read
    before = {r["id"]: r for r in chat.attached_rows(conn, cfg, [1, 2, 3], TODAY)}
    assert json.dumps(now[2]) == json.dumps(before[2]) and json.dumps(now[3]) == json.dumps(before[3])
    assert chat.build_prompt(cfg, conn, "What next?", [2, 3], TODAY) == prompt_now
    assert {k: v for k, v in now[1].items() if k != plans.FIELD} == before[1]


def test_the_read_tools_carry_planned_only_for_a_planned_open_task(cfg, tmp_path):
    c = _db(tmp_path, 3)
    mk(c, 4, name="Made-up closed planned")
    batches.apply(c, [_p(1, "2026-11-03"), _p(4, "2026-11-03")], "ui", TODAY)
    batches.apply(c, [{"op": "done", "task_id": 4, "fields": {}}], "ui", TODAY)
    ctx = _ctx(cfg, tmp_path)
    by = {t["id"]: t for t in _call(ctx, "tasks_query", status="all")["tasks"]}
    assert by[1]["planned"] == "2026-11-03" and all("planned" not in by[i] for i in (2, 3, 4))
    assert _call(ctx, "task_get", task_id=1)["task"]["planned"] == "2026-11-03"
    for i in (2, 4):
        assert "planned" not in _call(ctx, "task_get", task_id=i)["task"]
    found = {t["id"]: t for t in _call(ctx, "tasks_search", q="Made-up closed planned", status=["open", "done"])["tasks"]}
    assert 4 in found and "planned" not in found[4]
    s = {t["id"]: t for t in _call(ctx, "tasks_search", q="Task 1")["tasks"]}
    assert s[1]["planned"] == "2026-11-03"


def test_plan_help_passes_the_forbidden_words():
    text = M.PLAN_HELP.lower()
    assert not [w for w in FORBIDDEN if w in text]
    assert M.PLAN_HELP in M.OPS_HELP and M.OPS_HELP.count(M.PLAN_HELP) == 1
    assert "plan" in M.STAGE_OPS and "plan" in M.CHANGES_SCHEMA["items"]["properties"]["op"]["enum"] and "plan" in chat.CHAT_OPS


def test_one_apply_changes_call_creates_a_task_and_plans_it_by_its_ref(cfg, tmp_path):
    c = _db(tmp_path, 1)
    day = (definitions.today(cfg) + timedelta(days=3)).isoformat()
    ctx = _wctx(cfg, tmp_path, apply_writes=True, source="connector")
    ctx.today = definitions.today(cfg)
    res = _call(ctx, "apply_changes", changes=[{"op": "create", "fields": {"name": "Made-up planned create", "ref": "n"}}, _p("n", day)])
    assert res["applied"] == 2 and res["rejected"] == [] and len(res["created"]) == 1
    assert plans.of(c) == {res["created"][0]["task_id"]: day}
