import json
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from factotum import usage
from factotum.api import create_app
from factotum.claude import runner
from factotum.claude.runner import Usage, usage_of
from factotum.db import log_run
from test_phase5 import FakeProc

ENV = {"result": '{"ok": true}', "total_cost_usd": 0.0123, "duration_ms": 2100, "duration_api_ms": 1900, "num_turns": 3, "session_id": "s1",
       "usage": {"input_tokens": 12, "output_tokens": 345, "cache_creation_input_tokens": 600, "cache_read_input_tokens": 4000},
       "modelUsage": {"claude-sonnet-5-5": {"inputTokens": 12, "outputTokens": 345, "costUSD": 0.0123}}}


def test_usage_of_reads_tokens_turns_and_the_model_that_answered():
    assert usage_of(ENV, "sonnet") == Usage("claude-sonnet-5-5", 12, 345, 4000, 600, 3, 1900)


def test_an_envelope_without_usage_is_a_known_zero_and_only_no_envelope_is_unknown():
    assert usage_of({"result": "x", "is_error": True}, "sonnet") == Usage(model="sonnet")
    assert usage_of(None, "haiku") == Usage(model="haiku", known=False)
    assert usage_of({"usage": {"input_tokens": "many"}}, None) == Usage()          # a usage that says nothing readable is known zeros
    assert usage_of(ENV, "sonnet").known is True


def test_usage_of_never_raises_on_numbers_json_accepts():
    env = json.loads('{"usage": {"input_tokens": Infinity, "output_tokens": NaN, "cache_read_input_tokens": -Infinity, "cache_creation_input_tokens": 1e400},'
                     ' "num_turns": 100000000000000000000000000000, "duration_api_ms": Infinity,'
                     ' "modelUsage": {"a": {"costUSD": Infinity, "outputTokens": Infinity}, "b": {"costUSD": 100000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000, "outputTokens": NaN}, "c": {"costUSD": 0.01, "outputTokens": 3}}}')
    u = usage_of(env, "sonnet")
    assert (u.input_tokens, u.output_tokens, u.cache_read_tokens, u.cache_write_tokens, u.turns, u.api_ms) == (0, 0, 0, 0, 0, 0)
    assert u.model == "c" and u.known is True


def test_usage_of_reads_a_real_result_event():
    env = json.loads((Path(__file__).parent / "fixtures" / "claude-result-event.json").read_text())
    u = usage_of(env, "sonnet")
    assert u.output_tokens > 0 and u.input_tokens + u.cache_read_tokens + u.cache_write_tokens > 0 and u.model
    assert u.model == "claude-sonnet-5-5"


def test_the_model_is_the_one_that_cost_most_not_a_side_call():
    env = dict(ENV, modelUsage={"claude-sonnet-5-5": {"outputTokens": 115, "costUSD": 0.0472}, "claude-haiku-5-5": {"outputTokens": 272, "costUSD": 0.0003}})
    assert usage_of(env, "sonnet").model == "claude-sonnet-5-5"


def test_without_costs_the_model_with_most_output_wins():
    env = dict(ENV, modelUsage={"a": {"outputTokens": 5}, "b": {"outputTokens": 9}})
    assert usage_of(env, "sonnet").model == "b"


def test_every_finished_run_carries_usage_also_a_failed_one():
    ok = runner._finish(ENV, 0, "")
    bad = runner._finish(dict(ENV, is_error=True, result="Not logged in"), 1, "")
    assert ok.usage.output_tokens == 345 and bad.usage.output_tokens == 345 and not bad.ok


def test_a_run_through_run_asks_for_the_configured_model_and_a_timeout_still_has_usage(cfg):
    plain = runner.run(cfg, "sync_file", "p", exec_=lambda cmd, **kw: SimpleNamespace(returncode=0, stdout=json.dumps(ENV), stderr=""))
    assert plain.usage.output_tokens == 345 and plain.usage.model == "claude-sonnet-5-5" and plain.usage.known

    def boom(cmd, **kw):
        import subprocess
        raise subprocess.TimeoutExpired(cmd, 1)
    t = runner.run(cfg, "sync_file", "p", exec_=boom)
    assert not t.ok and t.usage is not None and t.usage.output_tokens == 0 and t.usage.model and t.usage.known is False
    garbled = runner.run(cfg, "sync_file", "p", exec_=lambda cmd, **kw: SimpleNamespace(returncode=1, stdout="Killed", stderr=""))
    assert not garbled.ok and garbled.usage.known is False and garbled.usage.model == t.usage.model
    errored = runner.run(cfg, "sync_file", "p", exec_=lambda cmd, **kw: SimpleNamespace(returncode=1, stdout=json.dumps(dict(ENV, is_error=True)), stderr=""))
    assert not errored.ok and errored.usage.known is True and errored.usage.output_tokens == 345

    def missing(cmd, **kw):
        raise FileNotFoundError("claude")
    assert runner.run(cfg, "sync_file", "p", exec_=missing).usage is None


def test_a_stream_run_that_times_out_returns_usage_and_is_not_ok(cfg, monkeypatch):
    class Instant:                      # a timer that fires the moment it starts
        def __init__(self, s, fn):
            self.fn = fn
            self.daemon = False

        def start(self):
            self.fn()

        def cancel(self):
            pass
    monkeypatch.setattr(runner.threading, "Timer", Instant)
    res = runner.run(cfg, "chat_turn", "p", on_event=lambda e: None, popen_=FakeProc, timeout_s=1)
    assert not res.ok and "timeout" in res.error and res.usage is not None


def test_a_stream_run_that_times_out_reads_its_cost_as_a_number_or_zero(cfg, monkeypatch):
    """Fix pass 2026-11-21, item 4: the timeout's cost goes through `_num` like `_finish`'s: a string or Infinity in the
    result event is 0.0, never an exception and never passed through."""
    class Instant:
        def __init__(self, s, fn):
            self.fn = fn
            self.daemon = False

        def start(self):
            self.fn()

        def cancel(self):
            pass
    monkeypatch.setattr(runner.threading, "Timer", Instant)
    for cost, want in (("0.5", 0.0), (float("inf"), 0.0), ("lots", 0.0), (-1, 0.0), (0.25, 0.25)):
        ev = {"type": "result", "subtype": "success", "is_error": False, "result": "x", "total_cost_usd": cost, "duration_ms": 9}
        res = runner.run(cfg, "chat_turn", "p", on_event=lambda e: None, timeout_s=1,
                         popen_=lambda cmd, **kw: FakeProc(cmd, _events=[ev], **kw))
        assert not res.ok and "timeout" in res.error and res.cost_usd == want and type(res.cost_usd) is float, cost


def test_a_stream_with_no_result_event_is_unknown_usage(cfg):
    res = runner.run(cfg, "chat_turn", "p", on_event=lambda e: None, popen_=lambda cmd, **kw: FakeProc(cmd, _events=[{"type": "system"}], _rc=1, **kw))
    assert not res.ok and res.usage is not None and res.usage.known is False and res.usage.model == "sonnet"


def test_command_and_run_ask_for_one_model(cfg, monkeypatch):
    seen = {}

    def exec_(cmd, **kw):
        seen["cmd"] = cmd
        return SimpleNamespace(returncode=1, stdout="", stderr="")
    for kind, model in (("check", None), ("ripple", "haiku"), ("brand_new", None)):
        res = runner.run(cfg, kind, "p", exec_=exec_, model=model)
        assert seen["cmd"][seen["cmd"].index("--model") + 1] == res.usage.model == runner._asked(cfg, kind, model)


# ---- Task 1.2: `runs` stores it ----
from factotum.db import log_run, get_settings, init_db, connect, schema_version, set_setting, VERSIONED


def _row(conn, rid):
    cur = conn.execute("SELECT * FROM runs WHERE id = ?", (rid,))
    return dict(zip([c[0] for c in cur.description], cur.fetchone()))


def test_a_paid_run_stores_model_tokens_and_the_claude_flag(conn):
    rid = log_run(conn, "mail-triage", 2100, ok=True, cost_usd=0.0123, usage=Usage("claude-sonnet-5-5", 12, 345, 4000, 600, 3, 1900), session="a1")
    r = _row(conn, rid)
    assert (r["model"], r["input_tokens"], r["output_tokens"], r["cache_read_tokens"], r["cache_write_tokens"], r["turns"], r["api_ms"], r["session"], r["claude"]) == \
           ("claude-sonnet-5-5", 12, 345, 4000, 600, 3, 1900, "a1", 1)


def test_a_wrapper_row_that_shares_a_name_is_not_a_claude_run(conn):
    r = _row(conn, log_run(conn, "filing", 40, ok=True, summary="2 filed"))
    assert r["claude"] == 0 and r["output_tokens"] is None and r["model"] is None


def test_a_timed_out_run_is_a_claude_run_with_no_cost(conn):
    r = _row(conn, log_run(conn, "sync-file", 600000, ok=False, error="timeout after 600s", usage=Usage(model="sonnet", known=False)))
    assert r["claude"] == 1 and r["cost_usd"] == 0 and r["model"] == "sonnet"
    assert [r[k] for k in ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens", "turns", "api_ms")] == [None] * 6


def test_a_usage_missing_a_field_still_logs_the_run(conn):
    r = _row(conn, log_run(conn, "ripple", 900, ok=True, cost_usd=0.03, usage=SimpleNamespace(model="m", output_tokens=7)))
    assert (r["claude"], r["model"], r["output_tokens"], r["input_tokens"], r["turns"]) == (1, "m", 7, None, None)


def test_the_claude_argument_overrides_the_guess(conn):
    assert _row(conn, log_run(conn, "x", 1, ok=True, cost_usd=0.5, claude=False))["claude"] == 0
    assert _row(conn, log_run(conn, "x", 1, ok=True, claude=True))["claude"] == 1
    assert _row(conn, log_run(conn, "x", 1, ok=True, cost_usd=0.01))["claude"] == 1


def test_migration_2_flags_old_paid_rows_backs_up_first_and_records_the_day(tmp_path):
    p = tmp_path / "old.db"
    c = connect(p); init_db(c)
    c.execute("UPDATE runs SET claude = NULL"); c.execute("PRAGMA user_version = 1")
    c.execute("INSERT INTO runs (kind, started_at, duration_ms, cost_usd, ok) VALUES ('chat-turn', '2026-11-10T10:00:00+00:00', 9000, 0.06, 1), ('filing', '2026-11-10T10:00:00+00:00', 30, 0, 1)")
    c.execute("DELETE FROM settings WHERE key = 'state.usage.complete_since'"); c.commit()
    init_db(c)
    assert [r[0] for r in c.execute("SELECT claude FROM runs ORDER BY id")] == [1, 0]
    assert schema_version(c) == max(m.version for m in VERSIONED) and get_settings(c)["state.usage.complete_since"]
    assert list((tmp_path / "backups").glob("*before-v2.db"))


def test_migration_2_keeps_a_day_already_recorded(tmp_path):
    c = connect(tmp_path / "old.db"); init_db(c)
    c.execute("PRAGMA user_version = 1"); set_setting(c, "state.usage.complete_since", "2026-11-01"); c.commit()
    init_db(c)
    assert schema_version(c) == max(m.version for m in VERSIONED) and get_settings(c)["state.usage.complete_since"] == "2026-11-01"


def test_migration_2_with_only_free_unflagged_rows_takes_no_backup_and_flags_them_0(tmp_path):
    c = connect(tmp_path / "old.db"); init_db(c)
    c.execute("UPDATE runs SET claude = NULL"); c.execute("PRAGMA user_version = 1")
    c.execute("INSERT INTO runs (kind, started_at, duration_ms, cost_usd, ok) VALUES ('mail', '2026-11-10T10:00:00+00:00', 30, 0, 1), ('canvas', '2026-11-10T10:00:00+00:00', 30, 0, 0)")
    c.commit()
    init_db(c)
    assert [r[0] for r in c.execute("SELECT claude FROM runs ORDER BY id")] == [0, 0] and schema_version(c) == max(m.version for m in VERSIONED)
    assert not (tmp_path / "backups").exists() or not list((tmp_path / "backups").glob("*before-v2.db"))


def test_a_fresh_database_has_the_columns_and_the_setting(tmp_path):
    c = connect(tmp_path / "new.db"); init_db(c)
    cols = {r[1] for r in c.execute("PRAGMA table_info(runs)")}
    assert {"model", "input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens", "turns", "api_ms", "session", "claude"} <= cols
    assert get_settings(c)["state.usage.complete_since"] and schema_version(c) == max(m.version for m in VERSIONED)


# ---- Task 1.3: every paid call site reports it ----
import dataclasses
from datetime import date

import pytest

from factotum.claude.runner import RunResult

U = Usage("claude-sonnet-5-5", 10, 20, 30, 40, 2, 900)


def _with_usage(fake, usage=U):
    """A module's own fake runner, its result carrying `usage` as a real run's does."""
    return lambda *a, **k: dataclasses.replace(fake(*a, **k), usage=usage)


def _newest(conn, kind):
    cur = conn.execute("SELECT * FROM runs WHERE kind = ? ORDER BY id DESC LIMIT 1", (kind,))
    return dict(zip([c[0] for c in cur.description], cur.fetchone()))


def _mail_triage(conn, cfg, tmp_path, monkeypatch):
    from factotum import mail_triage
    from test_phase10 import GOOD, _seed_triage
    monkeypatch.setattr(mail_triage, "RUNS_DIR", tmp_path / "runs")
    _seed_triage(conn)
    fake = lambda cfg, kind, prompt, **kw: RunResult(True, GOOD, json.dumps(GOOD), 0.07, 2500)      # noqa: E731  (test_phase10's)
    assert mail_triage.run(conn, cfg, date(2026, 11, 2), runner=_with_usage(fake), at="2026-11-02T10:00")["ok"]


def _planner(conn, cfg, tmp_path, monkeypatch):
    from factotum import planner
    from test_phase4 import _seed_planner
    monkeypatch.setattr(planner, "RUNS_DIR", tmp_path / "runs")
    _seed_planner(conn, cfg)
    good = {"verdict": "Fine.", "why_now": [{"task_id": 1, "why_now": "x"}], "proposals": [], "dismiss": []}
    fake = lambda cfg, kind, prompt, **kw: RunResult(True, good, json.dumps(good), 0.42, 3000)      # noqa: E731  (test_phase4's)
    assert planner.run(conn, cfg, date(2026, 11, 2), runner=_with_usage(fake))["ok"]


def _summary(conn, cfg, tmp_path, monkeypatch):
    from factotum import summary
    from test_phase4 import _seed_planner
    monkeypatch.setattr(summary, "RUNS_DIR", tmp_path / "runs")
    _seed_planner(conn, cfg)
    good = {"summary": "PCA first.", "task_ids": [1]}
    fake = lambda cfg, kind, prompt, **kw: RunResult(True, good, json.dumps(good), 0.05, 900)      # noqa: E731  (test_phase9's)
    assert summary.run(conn, cfg, date(2026, 11, 2), runner=_with_usage(fake), at="2026-11-02T10:00")["ok"]


def _filing(conn, cfg, tmp_path, monkeypatch):
    from factotum import filing
    from test_stage7_filing import GOODF, _made, _runner
    from stage4_helpers import TODAY as T4
    monkeypatch.setattr(filing, "RUNS_DIR", tmp_path / "runs")
    assert filing.run(conn, cfg, _made(conn), runner=_with_usage(_runner(GOODF)), today=T4)["ok"]


def _ripple(conn, cfg, tmp_path, monkeypatch):
    from factotum import ripple
    from stage5_helpers import entry, fake_runner
    from test_stage5_run import _done_with_two_waiting
    from conftest import TODAY as T
    monkeypatch.setattr(ripple, "RUNS_DIR", tmp_path / "runs")
    _done_with_two_waiting(conn, cfg)
    fake = fake_runner({"ripples": [entry(2, context="Chair settled; send it. https://example.edu/form?id=3 Task-1")]})
    assert ripple.run(conn, cfg, [1], T, runner=_with_usage(fake), at="2026-11-01T09:30")["ok"]


def _chat(conn, cfg, tmp_path, monkeypatch):
    from factotum import chat
    from test_phase5 import _seed_chat
    from conftest import TODAY as T
    monkeypatch.setattr(chat, "RUNS_DIR", tmp_path)
    _seed_chat(conn)
    fake = lambda cfg, kind, prompt, **kw: RunResult(True, {"reply_md": "ok", "proposals": []}, "{}", 0.1, 100, session_id="S1")   # noqa: E731  (test_phase5's)
    assert chat.turn(conn, cfg, chat.new_thread(conn), "hi", [], today=T, runner=_with_usage(fake))["ok"]


@pytest.mark.parametrize("kind,drive", [("mail-triage", _mail_triage), ("planner-morning", _planner), ("today-summary", _summary),
                                        ("filing", _filing), ("ripple", _ripple), ("chat-turn", _chat)])
def test_each_claude_feature_logs_its_tokens(conn, cfg, tmp_path, monkeypatch, kind, drive):
    drive(conn, cfg, tmp_path, monkeypatch)
    r = _newest(conn, kind)
    assert (r["output_tokens"], r["claude"], r["model"]) == (20, 1, "claude-sonnet-5-5")
    assert (r["input_tokens"], r["cache_read_tokens"], r["cache_write_tokens"], r["turns"], r["api_ms"]) == (10, 30, 40, 2, 900)


def test_a_recording_that_succeeds_on_its_second_attempt_is_counted_once(conn, cfg, tmp_path, monkeypatch):
    from factotum import sync_file
    from test_phase3 import GOOD, _fake_plaud, _runner_seq
    from conftest import TODAY as T
    plaud_run, _ = _fake_plaud(tmp_path)
    monkeypatch.setattr(sync_file, "RUNS_DIR", tmp_path / "runs")
    bad = RunResult(False, None, "Sorry.", 0.10, 900, error="final message has no JSON object: Sorry.", usage=U)
    good = RunResult(True, GOOD, json.dumps(GOOD), 0.15, 1200, usage=dataclasses.replace(U, output_tokens=77))
    runner, calls = _runner_seq(bad, good)
    res = sync_file.run(conn, cfg, plaud_id="of_7a19f5574ec383b17337cc2fc4757834", subject="x", received="2026-11-02T05:42:09+00:00", today=T,
                        runner=runner, plaud_run=plaud_run, notes=lambda *a, **k: "u", calendar=None, sleep=lambda s: None, alert=lambda t, b: None)
    assert res["ok"] and len(calls) == 2
    assert conn.execute("SELECT SUM(cost_usd) FROM runs WHERE kind = 'sync-file'").fetchone()[0] == pytest.approx(0.25)
    assert res["cost_usd"] == pytest.approx(0.25)                    # what the caller prints is still the whole recording's cost
    last = _newest(conn, "sync-file")
    assert last["ok"] == 1 and last["cost_usd"] == pytest.approx(0.15) and last["output_tokens"] == 77 and last["claude"] == 1


def test_a_chat_turn_whose_saved_session_was_lost_logs_both_attempts(conn, cfg, tmp_path, monkeypatch):
    from factotum import chat
    from test_phase5 import _seed_chat
    from conftest import TODAY as T
    monkeypatch.setattr(chat, "RUNS_DIR", tmp_path)
    _seed_chat(conn)
    tid = chat.new_thread(conn, "old thread")
    conn.execute("UPDATE chat_threads SET claude_session_id = 'OLD' WHERE id = ?", (tid,)); conn.commit()

    def flaky(cfg, kind, prompt, **kw):                              # test_phase5's: the saved session is gone, the fresh one answers
        if kw.get("resume"):
            return RunResult(False, None, "No conversation found with session ID: OLD", 0.02, 50, error="claude: No conversation found with session ID: OLD", usage=U)
        return RunResult(True, {"reply_md": "fresh", "proposals": []}, "{}", 0.05, 800, session_id="NEW", usage=U)
    assert chat.turn(conn, cfg, tid, "and now?", [], today=T, runner=flaky)["ok"]
    rs = [dict(r) for r in conn.execute("SELECT ok, summary, cost_usd, claude, output_tokens FROM runs WHERE kind = 'chat-turn' ORDER BY id")]
    assert [(r["ok"], r["cost_usd"], r["claude"], r["output_tokens"]) for r in rs] == [(0, 0.02, 1, 20), (1, 0.05, 1, 20)]
    assert "session" in rs[0]["summary"]
    assert rs[0]["summary"].endswith("the resumed run failed; retrying with a fresh session") and "lost" not in rs[0]["summary"]


def test_a_run_that_timed_out_is_logged_as_a_claude_run(conn, cfg, tmp_path, monkeypatch):
    from factotum import mail_triage
    from test_phase10 import _seed_triage
    monkeypatch.setattr(mail_triage, "RUNS_DIR", tmp_path / "runs")
    _seed_triage(conn)
    late = RunResult(False, None, "", 0.0, 120000, error="timeout after 120s", usage=Usage(model="sonnet", known=False))
    assert not mail_triage.run(conn, cfg, date(2026, 11, 2), runner=lambda *a, **k: late, at="2026-11-02T10:00")["ok"]
    r = _newest(conn, "mail-triage")
    assert (r["claude"], r["ok"], r["model"], r["output_tokens"], r["input_tokens"]) == (1, 0, "sonnet", None, None)


@pytest.mark.parametrize("answer", ["signed_out", "missing"])
def test_filing_that_finds_claude_cannot_run_is_a_claude_run_only_when_a_process_started(conn, cfg, tmp_path, monkeypatch, answer):
    from factotum import filing
    from test_stage7_filing import _made
    from stage4_helpers import TODAY as T4
    monkeypatch.setattr(filing, "RUNS_DIR", tmp_path / "runs")
    if answer == "signed_out":
        res = RunResult(False, None, "Not logged in", 0.0, 50, error="auth: Not logged in", auth_failed=True, usage=Usage(model="sonnet", known=False))
    else:
        res = runner.run(cfg, "filing", "p", exec_=lambda *a, **k: (_ for _ in ()).throw(FileNotFoundError(2, "No such file", "claude")))
        assert res.usage is None
    out = filing.run(conn, cfg, _made(conn), runner=lambda *a, **k: res, today=T4)
    assert out["unavailable"] == answer
    r = _newest(conn, "filing")
    assert (r["ok"], r["claude"]) == (0, 1 if answer == "signed_out" else 0)


def _cli(tmp_path, monkeypatch):
    from conftest import FIXTURE
    path = tmp_path / "cli.db"
    c = connect(path); init_db(c)
    monkeypatch.setenv("FACTOTUM_CONFIG", str(FIXTURE)); monkeypatch.setenv("FACTOTUM_DB", str(path))
    return c


def _checks(c):
    return [dict(r) for r in c.execute("SELECT ok, summary, error, cost_usd, claude, output_tokens FROM runs WHERE kind = 'check' ORDER BY id")]


def test_the_check_commands_log_a_check_run(tmp_path, monkeypatch, capsys):
    from factotum import __main__ as cli
    c = _cli(tmp_path, monkeypatch)
    monkeypatch.setattr(runner, "run", lambda *a, **k: RunResult(True, {"ok": True}, '{"ok": true}', 0.003, 700, usage=U))
    assert cli.main(["claude-check"]) == 0
    assert [(r["ok"], r["claude"], r["output_tokens"], r["cost_usd"]) for r in _checks(c)] == [(1, 1, 20, 0.003)]
    monkeypatch.setattr(runner, "run", lambda *a, **k: RunResult(False, None, "Not logged in", 0.0, 50, error="auth: Not logged in", auth_failed=True, usage=U))
    with pytest.raises(SystemExit):
        cli.main(["claude-check"])
    last = _checks(c)[-1]
    assert (last["ok"], last["claude"]) == (0, 1) and "Not logged in" in last["error"]       # a failed check is logged before the command exits


def test_chat_check_logs_a_check_run_too(tmp_path, monkeypatch, capsys):
    from factotum import __main__ as cli, mcp_server

    def no_mail(self):
        raise mcp_server.ToolError("mail is off")
    monkeypatch.setattr(mcp_server.Context, "mail_client", no_mail)
    c = _cli(tmp_path, monkeypatch)
    monkeypatch.setattr(runner, "run", lambda *a, **k: RunResult(True, {"ok": True, "n": 1}, "{}", 0.01, 900, usage=U))
    assert cli.main(["chat-check"]) == 0
    assert [(r["ok"], r["claude"], r["output_tokens"]) for r in _checks(c)] == [(1, 1, 20)]
    monkeypatch.setattr(runner, "run", lambda *a, **k: RunResult(True, {"ok": False}, "{}", 0.01, 900, usage=U))
    with pytest.raises(SystemExit):
        cli.main(["chat-check"])
    assert [r["ok"] for r in _checks(c)] == [1, 0]


# --- the summary and its route (task 1.4) ---------------------------------------------------------

NOW = datetime(2026, 11, 20, 20, 0, tzinfo=timezone.utc)          # noon on Nov 20 in Los Angeles


def _run(conn, kind, at, cost, tokens=(1, 2, 3, 4), ok=True, claude=None):
    u = None if tokens is None else Usage("m", *tokens, 1, 100)
    rid = log_run(conn, kind, 2000, ok=ok, cost_usd=cost, started_at=at, usage=u, claude=claude)
    conn.commit()
    return rid


def test_summary_groups_by_feature_counts_only_claude_runs_and_sorts_by_cost(conn, cfg):
    _run(conn, "mail-triage", "2026-11-20T18:00:00+00:00", 0.05)
    _run(conn, "mail-triage", "2026-11-19T18:00:00+00:00", 0.04, ok=False)
    _run(conn, "sync-file", "2026-11-18T18:00:00+00:00", 0.25)
    _run(conn, "mail_triage", "2026-11-20T18:00:00+00:00", 0, tokens=None)       # the scheduler's wrapper row
    s = usage.summary(conn, cfg, 7, NOW)
    assert [(f["feature"], f["runs"], f["failed"], round(f["cost_usd"], 2)) for f in s["features"]] == [("Recordings", 1, 0, 0.25), ("Mail triage", 2, 1, 0.09)]
    assert s["total"]["runs"] == 3 and s["total"]["input_tokens"] == 3 and s["today"] == {"runs": 1, "cost_usd": 0.05}
    assert len(s["by_day"]) == 7 and s["by_day"][-1]["day"] == "2026-11-20" and s["by_day"][-1]["tokens"] == 10


def test_a_run_late_in_the_owners_evening_counts_on_his_day(conn, cfg):
    _run(conn, "chat-turn", "2026-11-20T07:30:00+00:00", 0.06)                   # 23:30 on Nov 19 in Los Angeles
    s = usage.summary(conn, cfg, 7, NOW)
    assert {d["day"]: d["runs"] for d in s["by_day"]}["2026-11-19"] == 1 and s["today"]["runs"] == 0


def test_old_rows_without_tokens_are_counted_and_named_untracked(conn, cfg):
    _run(conn, "chat-turn", "2026-11-18T18:00:00+00:00", 0.06, tokens=None, claude=True)
    f = usage.summary(conn, cfg, 7, NOW)["features"][0]
    assert f["runs"] == 1 and f["untracked"] == 1 and f["output_tokens"] == 0 and f["cost_usd"] == 0.06


def test_the_window_and_the_days_argument(conn, cfg):
    _run(conn, "ripple", "2026-11-01T18:00:00+00:00", 0.03)
    assert usage.summary(conn, cfg, 7, NOW)["total"]["runs"] == 0 and usage.summary(conn, cfg, 30, NOW)["total"]["runs"] == 1
    assert usage.summary(conn, cfg, 99, NOW)["days"] == 7


def test_a_null_claude_flag_counts_only_with_a_cost_and_a_zero_flag_never(conn, cfg):
    for cost in (0.05, 0):
        conn.execute("INSERT INTO runs (kind, started_at, duration_ms, cost_usd, ok, claude) VALUES ('ripple', '2026-11-20T18:00:00+00:00', 1000, ?, 1, NULL)", (cost,))
    conn.execute("INSERT INTO runs (kind, started_at, duration_ms, cost_usd, ok, claude) VALUES ('ripple', '2026-11-20T18:00:00+00:00', 1000, 0.5, 1, 0)")
    conn.commit()
    s = usage.summary(conn, cfg, 7, NOW)
    assert s["total"]["runs"] == 1 and s["total"]["cost_usd"] == 0.05 and s["total"]["untracked"] == 1


def test_a_naive_time_is_utc_and_an_unreadable_one_is_skipped_and_nulls_are_numbers(conn, cfg):
    _run(conn, "filing", "2026-11-20T18:00:00", 0.04, tokens=None)
    _run(conn, "filing", "not a time", 0.04)
    conn.execute("INSERT INTO runs (kind, started_at, duration_ms, cost_usd, ok, claude) VALUES ('filing', '2026-11-20T18:00:00+00:00', NULL, NULL, 1, 1)")
    conn.commit()
    s = usage.summary(conn, cfg, 7, NOW)
    assert s["total"]["runs"] == 2 and s["total"]["seconds"] == 2.0
    assert all(type(v) in (int, float) for v in s["total"].values()) and all(type(v) in (int, float) for f in s["features"] for k, v in f.items() if k != "feature")
    assert usage.summary(conn, cfg, 7, NOW)["features"][0]["feature"] == "Filing"


def test_a_timed_out_run_is_untracked_with_an_unknown_cost(conn, cfg):
    log_run(conn, "sync-file", 600000, ok=False, error="timeout after 600s", started_at="2026-11-20T18:00:00+00:00", usage=Usage(model="sonnet", known=False))
    _run(conn, "sync-file", "2026-11-20T17:00:00+00:00", 0.2)
    _run(conn, "sync-file", "2026-11-20T16:00:00+00:00", 0.1, ok=False)                         # failed with a cost: known
    _run(conn, "ripple", "2026-11-20T16:00:00+00:00", 0.0, ok=False)                            # failed with zero tokens reported: known
    conn.commit()
    s = usage.summary(conn, cfg, 7, NOW)
    rec = next(f for f in s["features"] if f["feature"] == "Recordings")
    assert (rec["runs"], rec["failed"], rec["untracked"], rec["unknown_cost"]) == (3, 2, 1, 1)
    assert next(f for f in s["features"] if f["feature"] == "Ripples")["unknown_cost"] == 0
    assert s["total"]["unknown_cost"] == 1 and s["total"]["untracked"] == 1


def test_the_first_day_of_the_window_begins_at_the_owners_midnight(conn, cfg):
    _run(conn, "filing", "2026-11-14T08:00:00+00:00", 0.01)                                     # 00:00 on Nov 14 in Los Angeles: the window's first day
    _run(conn, "filing", "2026-11-14T07:59:00+00:00", 0.02)                                     # 23:59 on Nov 13: outside
    s = usage.summary(conn, cfg, 7, NOW)
    assert s["by_day"][0]["day"] == "2026-11-14" and s["by_day"][0]["runs"] == 1
    assert s["total"]["runs"] == 1 and s["total"]["cost_usd"] == pytest.approx(0.01)


def test_a_30_day_window_across_the_end_of_daylight_time_has_30_days(conn, cfg):
    _run(conn, "filing", "2026-11-02T07:30:00+00:00", 0.01)                                     # 23:30 on Nov 1, standard time
    _run(conn, "filing", "2026-11-01T06:30:00+00:00", 0.02)                                     # 23:30 on Oct 31, daylight time
    s = usage.summary(conn, cfg, 30, NOW)
    days = [d["day"] for d in s["by_day"]]
    assert len(days) == len(set(days)) == 30 and days[0] == "2026-10-22" and days[-1] == "2026-11-20"
    per = {d["day"]: d["runs"] for d in s["by_day"]}
    assert per["2026-11-01"] == 1 and per["2026-10-31"] == 1 and per["2026-11-02"] == 0


def test_the_summary_reads_only_the_windows_rows(conn, cfg):
    _run(conn, "filing", "2026-01-01T12:00:00+00:00", 0.01)
    seen = []
    conn.set_trace_callback(seen.append)
    try:
        usage.summary(conn, cfg, 7, NOW)
    finally:
        conn.set_trace_callback(None)
    q = next(s for s in seen if "FROM runs" in s)
    assert "started_at >=" in q and "2026-11-13T08:00:00+00:00" in q


def test_a_kind_outside_the_table_is_its_own_feature(conn, cfg):
    _run(conn, "brand-new", "2026-11-20T18:00:00+00:00", 0.01)
    assert usage.summary(conn, cfg, 7, NOW)["features"][0]["feature"] == "brand-new"


@pytest.fixture
def client(cfg, tmp_path):
    app = create_app(cfg, db_path=str(tmp_path / "api.db"))
    return TestClient(app)


def test_the_route_answers_the_summary_and_the_log_carries_tokens(client):
    c = client.app.state.conn
    log_run(c, "chat-turn", 1500, ok=True, cost_usd=0.07, usage=Usage("claude-x", 11, 22, 33, 44, 2, 900))
    c.commit()
    r = client.get("/api/usage", params={"days": 30})
    assert r.status_code == 200 and set(r.json()) >= {"days", "features", "by_day", "total", "today", "complete_since"}
    assert r.json()["days"] == 30 and r.json()["total"]["runs"] == 1 and r.json()["total"]["input_tokens"] == 11
    first = client.get("/api/log").json()["runs"][0]
    assert (first["model"], first["input_tokens"], first["output_tokens"], first["claude"]) == ("claude-x", 11, 22, 1)
    assert (first["cache_read_tokens"], first["cache_write_tokens"]) == (33, 44)
    assert r.json()["total"]["unknown_cost"] == 0 and r.json()["features"][0]["unknown_cost"] == 0


@pytest.mark.parametrize("cost", [float("inf"), float("nan"), "0.5", -1, None, [1]])
def test_finish_never_raises_on_a_strange_cost_or_duration(cost):
    r = runner._finish(dict(ENV, total_cost_usd=cost, duration_ms="12"), 0, "")
    assert r.ok and r.cost_usd == 0.0 and r.duration_ms == 0


def _sess(conn, at, device="Phone", ended=None, items=0):
    cur = conn.execute("INSERT INTO aloud_sessions (started_at, device, last_at, items_read, ended_at) VALUES (?, ?, ?, ?, ?)", (at, device, ended or at, items, ended or at))
    return cur.lastrowid


def _turn(conn, sid, seq, how, run_id=None):
    conn.execute("INSERT INTO aloud_turns (session_id, seq, at, by, how, run_id) VALUES (?, ?, '2026-11-20T18:00:00+00:00', 'voice', ?, ?)",
                 (sid, seq, how, run_id))


def test_sessions_sum_their_own_turns(conn, cfg):
    a = _sess(conn, "2026-11-20T18:00:00+00:00", ended="2026-11-20T18:09:00+00:00", items=4)
    b = _sess(conn, "2026-11-19T18:00:00+00:00", device=None)
    r1 = log_run(conn, "aloud-turn", 2000, ok=True, cost_usd=0.10, usage=Usage("m", 1, 2, 3, 4, 1, 5), session=str(a), started_at="2026-11-20T18:01:00+00:00", claude=True)
    r2 = log_run(conn, "aloud-turn", 3000, ok=True, cost_usd=0.05, usage=Usage("m", 1, 2, 3, 4, 1, 5), session=str(a), started_at="2026-11-20T18:02:00+00:00", claude=True)
    for i, (how, rid) in enumerate([("claude", r1), ("claude", r2), ("matched", None), ("answered", None), ("noise", None), ("dropped", None),
                                    ("asked", None), ("failed", None), ("not_understood", None)]):
        _turn(conn, a, i + 1, how, rid)
    log_run(conn, "aloud-turn", 9000, ok=False, cost_usd=0.0, usage=Usage(model="m", known=False), session=str(b), started_at="2026-11-19T18:01:00+00:00", claude=True)
    log_run(conn, "aloud-turn", 1000, ok=True, cost_usd=0.5, usage=Usage("m", 1, 2, 3, 4, 1, 5), session=str(b + 10), started_at="2026-11-19T18:01:00+00:00", claude=True)
    log_run(conn, "chat-turn", 1000, ok=True, cost_usd=0.7, usage=Usage("m", 1, 2, 3, 4, 1, 5), session=str(a), started_at="2026-11-20T18:01:00+00:00", claude=True)
    r3 = log_run(conn, "aloud-turn", 1000, ok=False, cost_usd=0.0, session=str(a), started_at="2026-11-20T18:03:00+00:00", claude=False)
    _turn(conn, a, 20, "claude", r3)                     # B8: handed to Claude, but no Claude ran (no program): not a sentence
    _turn(conn, a, 21, "claude", None)                   # nor one whose run was never logged
    conn.commit()
    s = usage.sessions(conn, cfg, 7, NOW)
    assert [x["id"] for x in s] == [a, b]
    x, y = s
    assert (x["sentences"], x["not_run"], x["short"], x["items_read"], x["device"], x["minutes"]) == (2, 2, 2, 4, "Phone", 9.0)
    assert x["cost_usd"] == pytest.approx(0.15) and x["unknown_cost"] == 0 and x["seconds"] == pytest.approx(5.0)
    assert (y["sentences"], y["short"], y["cost_usd"], y["unknown_cost"], y["device"]) == (0, 0, 0.0, 1, None)


def test_sessions_in_the_window(conn, cfg):
    old = _sess(conn, "2026-01-01T12:00:00+00:00")
    ids = [_sess(conn, f"2026-11-20T{h:02d}:00:00+00:00") for h in range(1, 24)]
    conn.commit()
    seen = []
    conn.set_trace_callback(seen.append)
    try:
        s = usage.sessions(conn, cfg, 7, NOW)
    finally:
        conn.set_trace_callback(None)
    assert len(s) == usage.SESSIONS_SHOWN == 20 and old not in [x["id"] for x in s]
    assert [x["id"] for x in s] == ids[::-1][:20]
    assert len([q for q in seen if q.lstrip().upper().startswith("SELECT")]) <= 4
    assert usage.sessions(conn, cfg, 7, datetime(2026, 12, 20, tzinfo=timezone.utc)) == []
    out = usage.summary(conn, cfg, 7, NOW)
    assert "sessions" not in out


def test_the_route_carries_the_sessions_and_how_many_more(client):
    c = client.app.state.conn
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    for _ in range(22):
        _sess(c, now)
    c.commit()
    j = client.get("/api/usage").json()
    assert len(j["sessions"]) == 20 and j["sessions_more"] == 2


def test_sessions_and_the_summary_count_the_same_rows(conn, cfg):
    """B8: one predicate (`usage.COUNTS`) for both: a NULL flag with a cost above zero counts in the sessions table too."""
    a = _sess(conn, "2026-11-20T18:00:00+00:00")
    conn.execute("INSERT INTO runs (kind, started_at, duration_ms, cost_usd, ok, session, claude) VALUES ('aloud-turn', '2026-11-20T18:01:00+00:00', 1000, 0.04, 1, ?, NULL)", (str(a),))
    conn.execute("INSERT INTO runs (kind, started_at, duration_ms, cost_usd, ok, session, claude) VALUES ('aloud-turn', '2026-11-20T18:02:00+00:00', 1000, 0.5, 1, ?, 0)", (str(a),))
    conn.commit()
    s = usage.sessions(conn, cfg, 7, NOW)[0]
    f = next(x for x in usage.summary(conn, cfg, 7, NOW)["features"] if x["feature"] == "Review aloud")
    assert s["cost_usd"] == pytest.approx(0.04) == pytest.approx(f["cost_usd"])


def test_a_killed_turn_with_its_tokens_and_no_cost_is_an_unknown_cost(conn, cfg):
    """A7: the row keeps the tokens the stream showed and a NULL cost; Usage marks it + (unknown), never $0."""
    log_run(conn, "aloud-turn", 60000, ok=False, error="timed out", cost_usd=None, usage=Usage("m", 5, 3000, 40000, 100000, None, None),
            started_at="2026-11-20T18:00:00+00:00", claude=True)
    conn.commit()
    f = usage.summary(conn, cfg, 7, NOW)["features"][0]
    assert (f["unknown_cost"], f["untracked"], f["cost_usd"], f["cache_write_tokens"]) == (1, 0, 0.0, 100000)
