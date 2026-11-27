"""The owner's request of 2026-11-27 on a follow-up question (task stats 1f): the spoken lead names the project the task is
from (never "project project"), the time question no longer reads its six answers, and "what are the options" says them,
at a time follow-up only, in a Review-mode session that may leave Review. The page's part is in
`tests/test_review_followups_page.py`; the reader of a spoken length is in `tests/test_followup_lengths.py`."""
from datetime import datetime

import pytest

from test_review_followups import BY, TODAY
from test_review_followups_voice import _world

from factotum import definitions, review_pass as P, review_queue, review_mcp as RM, spoken
from factotum.aloud import core, match as M, session as S, state as ST, turns as T
from factotum.db import connect, init_db

NOW = datetime(2026, 11, 21, 8, 30)
OPTIONS = spoken.TEMPLATES["q_took_options"]


@pytest.fixture(autouse=True)
def _reviews_day(monkeypatch):
    monkeypatch.setattr(review_queue, "today", lambda cfg: TODAY)
    monkeypatch.setattr(RM, "_local_now", lambda cfg: NOW)


def _ve(kind, project, closed_on="2026-11-20"):
    return {"key": f"f:{kind}:7", "kind": "followup", "state": "waiting", "options": [], "staged": {"decision": None, "beside": []},
            "item": {"key": f"f:{kind}:7", "followup": kind, "about": {"id": 7, "name": "Fix the bike", "project": project,
                                                                        "closed_on": closed_on}}}


def test_the_lead_names_the_project_and_keeps_the_day():
    say = lambda kind, project, closed_on="2026-11-20": spoken.entry(_ve(kind, project, closed_on), TODAY, {})["say"]
    assert say("took", "Garden") == "A question about finished work from the Garden project: Fix the bike, done yesterday."
    assert say("took", "Garden", None) == "A question about finished work from the Garden project: Fix the bike."
    assert say("dropped", "Garden") == "A question about a dropped task from the Garden project: Fix the bike, dropped yesterday."
    assert say("dropped", "Garden", None) == "A question about a dropped task from the Garden project: Fix the bike."
    for p in (None, ""):
        assert say("took", p) == "A question about finished work: Fix the bike, done yesterday."
        assert say("took", p, None) == "A question about finished work: Fix the bike."
        assert say("dropped", p) == "A question about a dropped task: Fix the bike, dropped yesterday."
        assert say("dropped", p, None) == "A question about a dropped task: Fix the bike."
    # never "project project": a configured name ending in the word is said without it
    assert say("took", "Thesis Project") == "A question about finished work from the Thesis project: Fix the bike, done yesterday."
    assert say("took", "garden project") == "A question about finished work from the garden project: Fix the bike, done yesterday."
    assert say("took", "Project") == "A question about finished work: Fix the bike, done yesterday."      # the word alone: none said
    assert spoken.followup_project("Projector repair") == "Projector repair"
    assert spoken.entry(_ve("took", "Garden"), TODAY, {})["question"] == "About how much of your own time did it take?"


def _state(options, assist_ok=True, mode="review"):
    return ST.MatchState(mode=mode, assist_ok=assist_ok, question=None, review={"state": "item", "options": options}, focus=None,
                         list=None, stepping=False, card=None, projects={})


def _opts(*ids):
    return [{"id": i, "words": spoken.TEMPLATES[f"o_{i}"]} for i in ids]


TOOK = _opts("under_30", "hour", "few_hours", "day", "few_days", "week_plus", "unsure")
DROPPED = _opts("not_needed", "someone_else", "no_time", "decided_against", "not_real", "unsure")
TASK = _opts("done", "keep", "later", "drop", "pin", "longterm")


def test_the_options_ask_is_taken_at_a_time_follow_up_only():
    assert M.TOOK_IDS == definitions.TIME_BUCKETS
    for w in ("what are the options", "What are my options?", "options", "ok what are the options", "and options"):
        r = M.match_in(w, _state(TOOK), today=TODAY, now=NOW)
        assert isinstance(r, M.Ask) and (r.kind, r.what) == ("session", "options"), w
    for opts in (DROPPED, TASK, None):
        for w in ("what are the options", "options"):
            assert M.match_in(w, _state(opts), today=TODAY, now=NOW) is None, (opts, w)
    # a Review-only session (match_in IS match) and Review's own table take nothing new
    for w in ("what are the options", "options"):
        assert M.match_in(w, _state(TOOK, assist_ok=False), today=TODAY, now=NOW) is None
        assert M.match(w, options=TOOK, state="item", question=False, today=TODAY, now=NOW) is None


@pytest.fixture
def db(tmp_path, cfg):
    p = tmp_path / "f.db"
    c = connect(p)
    init_db(c)
    _world(c, cfg)
    c.close()
    return p


def _turn(db, cfg, sid, seq, words):
    c = connect(db)
    front = T.front_seen(c, cfg, TODAY)
    t = S.open_turn(c, sid, seq, front, "typed")
    c.commit()
    c.close()
    return front, core.turn(str(db), cfg, TODAY, session_id=sid, seq=seq, presses=t["presses"], front=front, by="typed", text=words)


def test_asked_for_the_options_a_session_says_them_and_stages_nothing(db, cfg):
    c = connect(db)
    P.begin_or_resume(c, cfg, TODAY, by=BY)
    sid = S.start(c, "Desk", mode="review")[0]["id"]
    c.commit()
    c.close()
    front, out = _turn(db, cfg, sid, 1, "what are the options")
    assert front == "f:took:101"
    assert out.reply == [OPTIONS] and (out.turn["how"], out.turn["what"]) == ("matched", "options")
    c = connect(db)
    assert c.execute("SELECT COUNT(*) FROM tray").fetchone()[0] == 0
    c.close()
    front, out = _turn(db, cfg, sid, 2, "a few hours")                      # the answer, as before
    assert out.reply == ["Answered: a few hours."], out.reply
    front, out = _turn(db, cfg, sid, 3, "what are the options")            # a dropped follow-up: not this row
    assert front == "f:dropped:102" and out.turn["what"] != "options"
