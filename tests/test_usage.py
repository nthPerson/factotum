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
