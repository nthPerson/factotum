"""The assistant, stage 4, Task 3: the model's `lookup_request` through the session's process (said at once by the server,
nothing of the model's after it), the terminal command's `--lookups` under its ceiling, and `lookup-check`. Stand-ins only:
the session's Claude is tests/aloud_fakes.FakeClaude, the reader tests/fake_reader.py."""
import json

import pytest

from aloud_fakes import FakeClaude
from lookup_helpers import Reader, good_events, pub, web_cfg
from test_aloud_assistant import done, texts
from test_assist_assistant import adb, aw_of  # noqa: F401 — fixtures by name
from test_assist_cli import inproc  # noqa: F401 — the fixture by name
from test_assist_turn import Sess, _days  # noqa: F401

import fake_reader as FR
from factotum import __main__ as MAIN, mcp_server as M, outside
from factotum.db import connect

Q = "when the conference registration closes"


@pytest.fixture
def wcfg(cfg):
    return web_cfg(cfg)


def test_lookup_request_records_and_says_at_once(aw_of, adb, wcfg):
    w = aw_of([], s=Sess(adb, wcfg))
    woke = []
    w.asst.on_lookup = lambda: woke.append(1)
    args = {"question": Q, "about": "none"}
    w.fake.turns = [[{"tool": "lookup_request", "input": args, "run": lambda: w.tool("lookup_request", args)},
                     {"delta": "I am looking that up for you right now."}, {"result": {}}]]
    r, out = w.say("can you look up " + Q)
    assert texts(r) == [f"Looking up “{Q}”."] and r.sentences[0]["part"] == "server"
    assert json.loads(w.fake.tool_results[0][1]) == {"status": "sent", "lookup": "l:1", "say": M.ASSISTANT_SAID["lookup_sent"]}
    assert woke == [1]
    row = w.s.read(lambda c: dict(c.execute("SELECT * FROM lookups").fetchone()))
    assert (row["state"], row["own_words"], row["turn_seq"]) == ("queued", 1, out.claude["seq"])
    assert w.s.read(lambda c: c.execute("SELECT COUNT(*) FROM assistant_read WHERE session_id = ?", (w.s.sid,)).fetchone()[0]) == 0
    args2 = {"question": "visa rules for the winter school", "about": "none"}
    w.fake.turns.append([{"tool": "lookup_request", "input": args2, "run": lambda: w.tool("lookup_request", args2)},
                         {"delta": "Shall I go ahead?"}, {"result": {}}])
    r, out = w.say("and the other thing I mentioned earlier")
    ask = "Look this up on the web? “visa rules for the winter school”. Yes or no."
    assert texts(r) == [ask] and r.others                          # asked by the server, at the end; the model's words not said
    fin = done(r)
    assert fin["final"]["question"]["kind"] == "lookup" and woke == [1]
    assert w.s.read(lambda c: c.execute("SELECT state FROM lookups WHERE id = 2").fetchone()[0]) == "asking"


def test_the_cli_runs_a_lookup_under_its_ceiling(inproc, monkeypatch, capsys, tmp_path):
    p = inproc
    c = connect(p)
    c.execute("INSERT INTO settings (key, value_json) VALUES ('assistant.web.fetch', 'true')")
    c.execute("INSERT INTO runs (kind, started_at, duration_ms, ok, cost_usd, claude, session) VALUES ('aloud-turn', '2026-11-19T08:00:00+00:00', 900, 1, 0.10, 1, '1')")
    c.commit()
    c.close()

    def tool():
        k = connect(p)
        nonce = k.execute("SELECT claude_nonce FROM aloud_sessions WHERE id = 1").fetchone()[0]
        k.close()
        ctx = M.aloud_context(connect(p), MAIN.C.effective(MAIN.C.load(), {"assistant.web.enabled": True, "assistant.web.fetch": True}), 1, db=str(p),
                              run_dir=tmp_path / "mcp", nonce=nonce)
        try:
            r = M.dispatch(ctx, {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                 "params": {"name": "lookup_request", "arguments": {"question": Q, "about": "none"}}})["result"]
            return r["content"][0]["text"], r["isError"]
        finally:
            ctx.conn.close()
    fake = FakeClaude([[{"tool": "lookup_request", "input": {}, "run": tool}, {"result": {"total": 0.01}}]])
    reader = Reader({"events": good_events()})
    monkeypatch.setattr(MAIN, "_ASSISTANT_KW", {"popen_": fake, "killpg_": fake.killpg})
    monkeypatch.setattr(MAIN, "_LOOKUP_KW", {"popen_": reader, "resolve": pub})
    rc = MAIN.main(["assistant", "--db", str(p), "--sentences", "--lookups", "--ceiling", "0.30", "please look up " + Q])
    out = capsys.readouterr()
    lines = out.out.splitlines()
    assert rc == 0, out.err
    assert f"Looking up “{Q}”." in lines and "Your lookup is back." in lines, lines
    assert "One site, example org, says “Registration closes on January twelfth”." in lines
    argv = reader.starts[0]["argv"]
    budget = float(argv[argv.index("--max-budget-usd") + 1])
    assert budget == 0.12           # min(the lookup budget, the ceiling less what was spent: 0.10, and the turn still running at its worst, 0.08)
    k = connect(p)
    assert tuple(k.execute("SELECT kind, session, ok FROM runs WHERE kind = 'lookup'").fetchone()) == ("lookup", "1", 1)
    card = k.execute("SELECT id, said_at, heard_at FROM cards").fetchone()
    assert card[1] and card[2]                                           # said and heard, as the holding page would mark it
    k.close()
    assert MAIN._lookups_spent(connect(p), 1) == 0.02


def test_the_cli_without_lookups_sends_nothing(inproc, monkeypatch, capsys):
    p = inproc
    c = connect(p)
    c.execute("INSERT INTO settings (key, value_json) VALUES ('assistant.web.enabled', 'true')")
    c.commit()
    c.close()
    reader = Reader({"events": good_events()})
    monkeypatch.setattr(MAIN, "_LOOKUP_KW", {"popen_": reader, "resolve": pub})
    rc = MAIN.main(["assistant", "--db", str(p), "what's overdue"])
    assert rc == 0 and reader.starts == []


def _hooked(script, log_line):
    """A reader stand-in whose hook wrote `log_line` into hook.log (as the real hook would, beside the settings file)."""
    reader = Reader(script)

    def popen(cmd, **kw):
        settings = cmd[cmd.index("--settings") + 1]
        if log_line:
            (__import__("pathlib").Path(settings).parent / "hook.log").write_text(log_line + "\n")
        return reader(cmd, **kw)
    popen.reader = reader
    return popen


def test_lookup_check_prints_whether_the_hook_ran(monkeypatch, capsys):
    monkeypatch.setattr(MAIN, "_LOOKUP_KW", {"popen_": _hooked({"events": good_events()}, "allow example.org"), "resolve": pub})
    rc = MAIN.main(["lookup-check", "--budget", "0.05"])
    out = capsys.readouterr().out.splitlines()
    assert rc == 0, out
    assert out[0] == 'init: tools ["WebFetch", "WebSearch"], servers [], skills []' and "hook ran: yes" in out
    assert "call: WebFetch example.org" in out and "end: ok" in out and "cost: $0.0200 at API prices" in out
    assert "finding: example.org (fetched, high): Registration closes on January twelfth." in out
    monkeypatch.setattr(MAIN, "_LOOKUP_KW", {"popen_": _hooked({"init": {"skills": ["x"]}, "events": good_events()}, None), "resolve": pub})
    rc = MAIN.main(["lookup-check"])
    out = capsys.readouterr().out.splitlines()
    assert rc == 1 and "hook ran: no" in out and "end: refused: init_skills" in out        # the start check's exact reason
    assert MAIN.main(["lookup-check", "--budget", "0.06"]) == 2
    assert MAIN.main(["lookup-check", "--question", "see https://example.org"]) == 2
    assert FR.SEEN is not None
    assert outside.SAID["looking"].format(q="x") == "Looking up “x”."


# --- the fix pass (2026-11-24) ---------------------------------------------------------------------------------------------

def test_the_ceiling_counts_a_lookup_that_reported_no_cost_at_its_budget(inproc):
    """H1 for `assistant --ceiling`: two readers that timed out (no envelope, cost 0) count 0.15 each, so a ceiling of 0.30
    leaves the worker nothing and the third lookup is refused; a run that reported a cost counts that cost only."""
    p = inproc
    c = connect(p)
    for _ in range(2):
        c.execute("INSERT INTO runs (kind, started_at, duration_ms, ok, error, cost_usd, claude, session) "
                  "VALUES ('lookup', '2026-11-19T08:00:00+00:00', 90000, 0, 'timeout after 90s', 0.0, 1, '1')")
    c.commit()
    run_cfg = MAIN.C.effective(MAIN.C.load(), {"assistant.web.enabled": True})
    assert MAIN._lookups_spent(c, 1, 0.15) == pytest.approx(0.30)
    cfg = MAIN._lookup_cfg(run_cfg, str(p), {"sid": 1}, 0.30)()
    assert MAIN.C.value(cfg, "claude.budgets_usd.lookup") == 0.0
    assert outside.Lookups(str(p), lambda: cfg).bounds(c, cfg) == (None, "over_cap")
    c.execute("UPDATE runs SET cost_usd = 0.02, input_tokens = 10 WHERE kind = 'lookup'")       # each reported its cost
    c.commit()
    assert MAIN._lookups_spent(c, 1, 0.15) == pytest.approx(0.04)
    cfg = MAIN._lookup_cfg(run_cfg, str(p), {"sid": 1}, 0.30)()
    assert MAIN.C.value(cfg, "claude.budgets_usd.lookup") == 0.15
    c.close()


def test_the_cli_says_a_lookup_refused_over_the_ceiling(inproc, monkeypatch, capsys, tmp_path):
    """Q4: a lookup the worker refuses at once (the ceiling leaves less than a lookup) failed before the command looked, so
    nothing was printed; it is said now, in the failed lookup's own sentence, and no reader started."""
    p = inproc
    c = connect(p)
    c.execute("INSERT INTO settings (key, value_json) VALUES ('assistant.web.fetch', 'true')")
    c.execute("INSERT INTO runs (kind, started_at, duration_ms, ok, cost_usd, claude, session) VALUES ('aloud-turn', '2026-11-19T08:00:00+00:00', 900, 1, 0.22, 1, '1')")
    c.commit()
    c.close()

    def tool():
        k = connect(p)
        nonce = k.execute("SELECT claude_nonce FROM aloud_sessions WHERE id = 1").fetchone()[0]
        k.close()
        ctx = M.aloud_context(connect(p), MAIN.C.effective(MAIN.C.load(), {"assistant.web.enabled": True, "assistant.web.fetch": True}), 1, db=str(p),
                              run_dir=tmp_path / "mcp", nonce=nonce)
        try:
            r = M.dispatch(ctx, {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                 "params": {"name": "lookup_request", "arguments": {"question": Q, "about": "none"}}})["result"]
            return r["content"][0]["text"], r["isError"]
        finally:
            ctx.conn.close()
    fake = FakeClaude([[{"tool": "lookup_request", "input": {}, "run": tool}, {"result": {"total": 0.05}}]])
    reader = Reader({"events": good_events()})
    monkeypatch.setattr(MAIN, "_ASSISTANT_KW", {"popen_": fake, "killpg_": fake.killpg})
    monkeypatch.setattr(MAIN, "_LOOKUP_KW", {"popen_": reader, "resolve": pub})
    rc = MAIN.main(["assistant", "--db", str(p), "--sentences", "--lookups", "--ceiling", "0.30", "please look up " + Q])
    out = capsys.readouterr()
    lines = out.out.splitlines()
    assert rc == 0, out.err
    assert f"Looking up “{Q}”." in lines and outside.SAID["over_cap"] in lines, lines
    assert reader.starts == []
    k = connect(p)
    assert tuple(k.execute("SELECT state, error FROM lookups").fetchone()) == ("failed", "over_cap")
    k.close()


def test_lookup_check_says_why_findings_were_dropped(monkeypatch, capsys):
    long46 = "The " + " ".join(["deadline"] * 44) + " closes."
    answer = {"findings": [{"claim": long46, "url": "https://example.org/register", "date": None, "confidence": "high",
                            "others_disagree": False}], "answered": True}
    monkeypatch.setattr(MAIN, "_LOOKUP_KW", {"popen_": _hooked({"events": good_events(answer)}, "allow example.org"), "resolve": pub})
    rc = MAIN.main(["lookup-check", "--budget", "0.05"])
    out = capsys.readouterr().out.splitlines()
    assert rc == 0 and "findings kept 0, dropped 1 (long)" in out, out
    assert not any("deadline deadline" in x for x in out)
