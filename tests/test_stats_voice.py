"""Task stats 1v, Task 2: the one ask the three callers of stats by voice share (factotum/stats_voice.py): the owner's words
read in Python, the problems named, a follow-up built on the last ask, the stored ask holding no number and no name, the
one-statement check that a stats answer was the last thing answered, the answer through the engine and the words on a
connection of its own, the table pruned with its session, and `_not_migrated` naming the table. Projects and the world are
made up."""
import copy
import json
import re
import sqlite3
from datetime import date, datetime, timedelta, timezone

import pytest

import stats_world as W
from factotum import definitions as D, mcp_server, reminders, stats, stats_voice as V, stats_words as SW
from factotum.aloud import report as R
from factotum.db import begin_write, connect, init_db

TODAY = W.TODAY
PROJECTS = [{"name": "Project A", "heard_as": ["alpha"]}, {"name": "Project B"}, {"name": "Garden Plan"}, {"name": "Garden Shed"}]
NAMES = {p["name"] for p in PROJECTS}


@pytest.fixture
def pcfg(cfg):
    c = copy.deepcopy(cfg)
    c["taxonomy"]["projects"] = copy.deepcopy(PROJECTS)
    return c


def ask(cfg, figure, words=None, **kw):
    a, problem = V.resolve(cfg, TODAY, figure, words, **kw)
    assert problem is None, problem
    return a


def refused(cfg, figure, words=None, **kw):
    a, problem = V.resolve(cfg, TODAY, figure, words, **kw)
    assert a is None, a
    return problem


def test_resolve_reads_every_word_in_python(pcfg):
    # the defaults per figure: flow and finished this week, every other this month
    for fig in stats.FIGURES:
        a = ask(pcfg, fig)
        assert (a.period, a.frm, a.to, a.against, a.split, a.project, a.top) == \
            (V.DEFAULT_SPAN.get(fig, "this_month"), None, None, None, "none", None, 3), fig
    assert ask(pcfg, "flow").period == ask(pcfg, "finished").period == "this_week"
    assert ask(pcfg, "follow_through").period == ask(pcfg, "people").period == "this_month"
    # a span
    assert ask(pcfg, "flow", {"period": "last month"}).period == "last_month"
    a = ask(pcfg, "flow", {"period": "the last two weeks"})
    assert (a.period, a.frm, a.to) == ("custom", "2026-11-13", "2026-11-26")
    # a comparison by month, and by "before" (the period just before the span)
    a = ask(pcfg, "follow_through", {"period": "November", "compare": "October"})
    assert (a.period, a.against) == ("this_month", ("2026-10-01", "2026-10-31"))
    a = ask(pcfg, "flow", {"period": "last week", "compare": "before"})
    assert (a.period, a.against) == ("last_week", ("2026-11-09", "2026-11-15"))
    # a project by its name and by an alias: the configured name, and the split by project
    for said in ("Project A", "project a", "alpha"):
        a = ask(pcfg, "flow", {"project": said})
        assert (a.project, a.split) == ("Project A", "project"), said
    # top: 1 to 3, anything else 3
    assert ask(pcfg, "flow", top=1).top == 1 and ask(pcfg, "flow", top=7).top == 3 and ask(pcfg, "flow", top=True).top == 3
    # a tag figure or a tag split resolves (it is said as "once tagged")
    assert ask(pcfg, "kinds").figure == "kinds" and ask(pcfg, "flow", split="type").split == "type"


def test_resolve_refuses_and_names_the_problem(pcfg):
    assert refused(pcfg, "flow", {"period": "whenever"}) == {"problem": "no_period"}
    assert refused(pcfg, "flow", {"period": "December 2026"}) == {"problem": "future"}
    for figure, words in (("weather", None), ("flow", {"person": "Person A"}), ("flow", {"period": "task 12"}),
                          ("flow", {"project": "t:4"}), ("flow", {"period": "  "}), ("flow", {"period": 3}),
                          ("flow", {"period": "x" * 81}), ("flow", ["period"])):
        assert refused(pcfg, figure, words) == {"problem": "not_a_stat"}, (figure, words)
    assert ask(pcfg, "flow", {"period": " last month" + " " * 70}).period == "last_month"     # stripped first, then counted
    two = refused(pcfg, "flow", {"project": "garden"})
    assert two == {"problem": "which_project", "candidates": ["Garden Plan", "Garden Shed"]}   # both names, the config's order
    assert refused(pcfg, "flow", {"project": "zebra"}) == {"problem": "no_project"}
    for figure, kw in (("meetings", {"split": "project"}), ("effort", {"split": "area"}), ("flow", {"split": "colour"}),
                       ("flow", {"split": "area", "words": {"project": "Project A"}})):
        words = kw.pop("words", None)
        assert refused(pcfg, figure, words, **kw) == {"problem": "split"}, (figure, kw)
    assert ask(pcfg, "effort", split="project").split == "project"                        # effort takes a split by project only
    assert refused(pcfg, "went_past", {"compare": "before"}) == {"problem": "compare"}
    assert refused(pcfg, "flow", {"compare": "before", "project": "Project A"}) == {"problem": "compare"}
    assert refused(pcfg, "flow", {"period": "all time", "compare": "before"}) == {"problem": "compare"}
    assert refused(pcfg, "effort", {"project": "Project B"}) == {"problem": "project"}
    assert refused(pcfg, "meetings", {"project": "Project B"}) == {"problem": "project"}
    # 1v fix pass (L5): a span compared with itself, by the days each resolves to, is refused `same` (moved on purpose)
    assert refused(pcfg, "follow_through", {"period": "October", "compare": "last month"}) == {"problem": "same"}
    assert V.follow(pcfg, TODAY, ask(pcfg, "flow", {"period": "October"}), "compare", "October") == (None, {"problem": "same"})
    assert set(V.PROBLEMS) == {"no_period", "future", "not_a_stat", "which_project", "no_project", "split", "compare", "project",
                               "same"}
    # the module's copy of the server's id pattern cannot drift from it
    assert V._ID_IN_WORDS.pattern == mcp_server._ID_IN_WORDS.pattern and V._ID_IN_WORDS.flags == mcp_server._ID_IN_WORDS.flags


def test_follow_builds_on_the_last_ask(pcfg):
    last = ask(pcfg, "flow")                                                   # this week: 23 to 26 November
    a, p = V.follow(pcfg, TODAY, last, "span", "last month")
    assert p is None and (a.figure, a.period, a.against) == ("flow", "last_month", None)
    a, p = V.follow(pcfg, TODAY, last, "compare", "before")
    assert p is None and (a.period, a.against) == ("this_week", ("2026-11-19", "2026-11-22"))
    a, p = V.follow(pcfg, TODAY, last, "compare", "last week")
    assert p is None and a.against == ("2026-11-16", "2026-11-22")
    a, p = V.follow(pcfg, TODAY, a, "span", "last month")                      # a new span drops the comparison of the old one
    assert p is None and (a.period, a.against) == ("last_month", None)
    a, p = V.follow(pcfg, TODAY, last, "split_project")
    assert p is None and (a.split, a.project) == ("project", None)
    one = ask(pcfg, "flow", {"project": "alpha"})
    assert V.follow(pcfg, TODAY, one, "compare", "before") == (None, {"problem": "compare"})
    assert V.follow(pcfg, TODAY, ask(pcfg, "meetings"), "split_project") == (None, {"problem": "split"})
    assert V.follow(pcfg, TODAY, ask(pcfg, "went_past"), "compare", "before") == (None, {"problem": "compare"})
    assert V.follow(pcfg, TODAY, last, "span") == (None, {"problem": "no_period"})
    assert V.follow(pcfg, TODAY, last, "span", "December 2026") == (None, {"problem": "future"})
    assert V.follow(pcfg, TODAY, last, "span", "task 7") == (None, {"problem": "not_a_stat"})
    assert V.follow(pcfg, TODAY, last, "again") == (None, {"problem": "not_a_stat"})


def _session(c, ended_ago=None, now=None):
    now = now or datetime.now(timezone.utc)
    iso = lambda d: (now - timedelta(days=d)).replace(microsecond=0).isoformat()
    return c.execute("INSERT INTO aloud_sessions (started_at, device, last_at, ended_at, end_why, mode, assist_ok, walks_open) "
                     "VALUES (?, 'Phone', ?, ?, ?, 'assist', 1, 1)",
                     (iso((ended_ago or 0) + 1), iso(ended_ago or 0), iso(ended_ago) if ended_ago is not None else None,
                      "stopped" if ended_ago is not None else None)).lastrowid


def _turn(c, sid, seq, how):
    c.execute("INSERT INTO aloud_turns (session_id, seq, at, by, how) VALUES (?, ?, '2026-11-26T17:00:00+00:00', 'voice', ?)",
              (sid, seq, how))


def test_the_stored_ask_holds_no_number_and_no_name(pcfg, conn):
    sid = _session(conn)
    days = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
    for seq, fig in enumerate(stats.FIGURES, 1):
        words = {"period": "the last two weeks"}
        if fig in SW.COMPARE_FIGURES:
            words["compare"] = "before"
        elif fig in SW.PROJECT_FIGURES:
            words["project"] = "alpha"
        a = ask(pcfg, fig, words)
        V.store(conn, sid, seq, "fast" if seq % 2 else "model", a)
        assert V.from_json(V.to_json(a)) == a
        assert set(V.understood(a)) == {"figure", "period", "compare", "split", "project"}
        assert not days.search(json.dumps(V.understood(a))), V.understood(a)
    conn.commit()
    for (seq, by, raw) in conn.execute("SELECT seq, by, ask_json FROM assistant_stats WHERE session_id = ? ORDER BY seq", (sid,)):
        d = json.loads(raw)
        assert set(d) == {"figure", "period", "from", "to", "against", "split", "project", "top"} and by in ("fast", "model")
        assert d["project"] is None or d["project"] in NAMES
        assert d["top"] in (1, 2, 3)
        left = days.sub("", json.dumps({k: v for k, v in d.items() if k != "top"}))
        assert not re.search(r"\d", left), raw                                 # keys and ISO days only: no count
        assert "Person" not in raw and "@" not in raw
    assert V.last(conn, sid) == ask(pcfg, stats.FIGURES[-1], {"period": "the last two weeks"})
    assert V.last(conn, sid + 1) is None
    with pytest.raises(ValueError):
        V.store(conn, sid, 99, "someone", ask(pcfg, "flow"))
    for bad in ("", "{}", "[]", '{"figure": "weather"}', V.to_json(ask(pcfg, "flow")).replace('"top": 3', '"top": 9')):
        assert V.from_json(bad) is None, bad


def test_just_answered_is_one_statement(conn):
    sid = _session(conn)
    seen = []
    conn.set_trace_callback(seen.append)

    def just():
        seen.clear()
        got = V.just_answered(conn, sid)
        assert len(seen) == 1, seen
        return got
    assert just() is False                                                     # no turn, no ask
    _turn(conn, sid, 1, "matched")                                             # a view
    _turn(conn, sid, 2, "matched")                                             # a stats answer, stored at its seq
    V.store(conn, sid, 2, "fast", V.StatsAsk("flow", "this_week", None, None, None, "none", None, 3))
    assert just() is True
    _turn(conn, sid, 3, "noise")
    _turn(conn, sid, 4, "not_understood")
    _turn(conn, sid, 5, "hearing")                                             # the turn being heard now
    assert just() is True
    _turn(conn, sid, 6, "matched")                                             # a matched view after it
    assert just() is False
    other = _session(conn, ended_ago=1)                                        # one live session at a time: another, ended
    _turn(conn, other, 1, "claude")
    V.store(conn, other, 1, "model", V.StatsAsk("flow", "this_week", None, None, None, "none", None, 3))
    assert just() is False and V.just_answered(conn, other) is True


@pytest.fixture
def world(conn, pcfg, monkeypatch):
    monkeypatch.setattr(reminders, "local_now", lambda c: datetime(2026, 11, 26, 9, 0))
    return W.build(conn, pcfg)


def _words(conn, cfg, a):
    p = V._params(a, a.period, a.frm, a.to)
    res = stats.run(conn, cfg, p, TODAY)
    against = stats.run(conn, cfg, V._params(a, "custom", *a.against), TODAY) if a.against else None
    return SW.answer(res, a.figure, TODAY, split=a.split, top=a.top, against=against, project=a.project,
                     week_start=D.week_start(cfg))


def test_answer_writes_nothing_and_equals_the_words(pcfg, conn, world, tmp_path, monkeypatch):
    conn.commit()
    opened = []
    real = V.connect
    monkeypatch.setattr(V, "connect", lambda p: opened.append(real(p)) or opened[-1])
    version = conn.execute("PRAGMA data_version").fetchone()[0]
    changes = conn.total_changes
    asks = [ask(pcfg, "flow"), ask(pcfg, "follow_through", {"period": "November", "compare": "October"}),
            ask(pcfg, "flow", {"period": "last week", "compare": "before"}), ask(pcfg, "finished", {"project": "alpha"}),
            ask(pcfg, "people"), ask(pcfg, "turnaround", split="project"), ask(pcfg, "kinds")]
    for a in asks:
        got = V.answer(pcfg, TODAY, a, tmp_path / "t.db")
        assert got["text"] == _words(conn, pcfg, a)["text"], a
        assert got["refused"] in (None, "tags_missing"), got
    lw = ask(pcfg, "flow", {"compare": "last week"})                         # sent as custom days, said by its name (week_start)
    assert lw.against == ("2026-11-16", "2026-11-22")
    assert V.answer(pcfg, TODAY, lw, tmp_path / "t.db")["say"][0] == "This week, against last week."
    # 1v fix pass (M1): a span, or a comparison span, ending before the earliest day the data holds is one sentence
    old = [ask(pcfg, "flow", {"period": "last year"}), ask(pcfg, "follow_through", {"period": "November", "compare": "last year"})]
    for a in old:
        assert V.answer(pcfg, TODAY, a, tmp_path / "t.db")["say"] == ["There are no records that far back."], a
    assert conn.execute("PRAGMA data_version").fetchone()[0] == version and conn.total_changes == changes
    # one connection each and one for lw. Moved on purpose by stage 1b (Task 4): the tag figure reads too (it had none before
    # tags existed); on this world, which holds no tag, it still says "once your tasks are tagged"
    assert len(opened) == len(asks) + 1 + len(old)
    for c in opened:
        with pytest.raises(sqlite3.ProgrammingError):                         # each closed
            c.execute("SELECT 1")


def test_the_table_is_pruned_with_the_session(conn):
    now = datetime.now(timezone.utc)
    old, live, recent = _session(conn, ended_ago=100, now=now), _session(conn, now=now), _session(conn, ended_ago=10, now=now)
    a = V.StatsAsk("flow", "this_week", None, None, None, "none", None, 3)
    for sid in (old, live, recent):
        for seq in (1, 2):
            V.store(conn, sid, seq, "fast", a)
    conn.commit()
    begin_write(conn)
    got = R.prune_assistant(conn, 90, now=now)
    conn.commit()
    assert got["stats"] == 2
    left = {r[0] for r in conn.execute("SELECT DISTINCT session_id FROM assistant_stats")}
    assert left == {live, recent}


def test_not_migrated_names_the_new_table(tmp_path):
    from factotum.__main__ import _not_migrated
    c = connect(tmp_path / "f.db")
    init_db(c)
    assert [r[1] for r in c.execute("PRAGMA table_info(assistant_stats)")] == ["id", "session_id", "seq", "by", "ask_json", "at"]
    assert c.execute("PRAGMA user_version").fetchone()[0] == 3
    c.execute("DROP TABLE assistant_stats")
    c.commit()
    assert _not_migrated(c) == "it has no assistant_stats"
    c.close()
    # a bb3ab54 file: its nine tables, 1a's eight, this table, and the two columns, the mode column still reached
    c = connect(tmp_path / "g.db")
    init_db(c)
    nine = ("assistant_seen", "assistant_read", "cards", "lookups", "egress", "handoffs", "handoff_tokens", "passkeys", "handoff_requests")
    eight = ("stats_days", "stats_day_counts", "stats_day_tasks", "canvas_states", "task_time", "followups", "task_answers", "recordings")
    for t in nine + eight + ("assistant_stats",):
        c.execute(f"DROP TABLE {t}")
    c.execute("ALTER TABLE chat_messages DROP COLUMN about")
    c.commit()
    c.execute("ALTER TABLE aloud_sessions DROP COLUMN mode")
    c.commit()
    why = _not_migrated(c)
    c.close()
    assert why == "it has no " + ", ".join(nine + eight + ("assistant_stats", "chat_messages.about", "aloud_sessions.mode"))
