import json
from pathlib import Path
from types import SimpleNamespace

from factotum.claude import runner
from factotum.claude.runner import Usage, usage_of
from test_phase5 import FakeProc

ENV = {"result": '{"ok": true}', "total_cost_usd": 0.0123, "duration_ms": 2100, "duration_api_ms": 1900, "num_turns": 3, "session_id": "s1",
       "usage": {"input_tokens": 12, "output_tokens": 345, "cache_creation_input_tokens": 600, "cache_read_input_tokens": 4000},
       "modelUsage": {"claude-sonnet-5-5": {"inputTokens": 12, "outputTokens": 345, "costUSD": 0.0123}}}


def test_usage_of_reads_tokens_turns_and_the_model_that_answered():
    assert usage_of(ENV, "sonnet") == Usage("claude-sonnet-5-5", 12, 345, 4000, 600, 3, 1900)


def test_usage_of_an_envelope_without_usage_is_zeros_with_the_model_asked_for():
    assert usage_of({"result": "x", "is_error": True}, "sonnet") == Usage(model="sonnet")
    assert usage_of(None, "haiku") == Usage(model="haiku")
    assert usage_of({"usage": {"input_tokens": "many"}}, None) == Usage()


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
    assert plain.usage.output_tokens == 345 and plain.usage.model == "claude-sonnet-5-5"

    def boom(cmd, **kw):
        import subprocess
        raise subprocess.TimeoutExpired(cmd, 1)
    t = runner.run(cfg, "sync_file", "p", exec_=boom)
    assert not t.ok and t.usage is not None and t.usage.output_tokens == 0 and t.usage.model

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


# ---- Task 1.2: `runs` stores it ----
from factotum.db import log_run, get_settings, init_db, connect, schema_version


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
    r = _row(conn, log_run(conn, "sync-file", 600000, ok=False, error="timeout after 600s", usage=Usage(model="sonnet")))
    assert r["claude"] == 1 and r["cost_usd"] == 0 and r["output_tokens"] == 0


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
    assert schema_version(c) == 2 and get_settings(c)["state.usage.complete_since"]
    assert list((tmp_path / "backups").glob("*before-v2.db"))


def test_a_fresh_database_has_the_columns_and_the_setting(tmp_path):
    c = connect(tmp_path / "new.db"); init_db(c)
    cols = {r[1] for r in c.execute("PRAGMA table_info(runs)")}
    assert {"model", "input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens", "turns", "api_ms", "session", "claude"} <= cols
    assert get_settings(c)["state.usage.complete_since"] and schema_version(c) == 2
