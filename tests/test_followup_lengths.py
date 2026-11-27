"""A spoken length of time at a time follow-up (2026-11-27, the owner's request: with the six answers no longer read, he
answers in his own words): `match.length_answer`, tried last by `match.match` and only at a time follow-up whose options
carry their bounds (`definitions.time_option_facts`, put on by `review_pass._speak`). Review's own words are read exactly as
before, at a time follow-up and at a task."""
import re
from datetime import date, datetime
from pathlib import Path

import pytest

from test_assist_turn import _said_script_words
from test_review_followups import BY, TODAY
from test_review_followups_voice import _world

from factotum import definitions, review_pass as P, review_queue, review_mcp as RM, spoken, tray
from factotum.aloud import core, match as M, session as S, state as ST, turns as T
from factotum.db import connect, init_db

NOW = datetime(2026, 11, 21, 8, 30)
OWNER = {"stats": {"time": {"day_minutes": [480, 720], "week_days": 7}}}      # a made-up long working day and a full week


def _took(cfg):
    facts = definitions.time_option_facts(cfg)
    return [dict({"id": i, "words": spoken.TEMPLATES[f"o_{i}"]}, **facts.get(i, {})) for i in M.TOOK_IDS + ("unsure",)]


def _plain(*ids):
    return [{"id": i, "words": spoken.TEMPLATES["o_card_dismiss" if i == "dismiss" else f"o_{i}"]} for i in ids]


TASK = _plain("rec", "done", "keep", "later", "drop", "pin", "longterm")
DROPPED = _plain("not_needed", "someone_else", "no_time", "decided_against", "not_real", "unsure")


def m(text, options, state="item", question=False):
    return M.match(text, options=options, state=state, question=question, today=TODAY, now=NOW)


# (words, with the code's neutral day of 360 to 480 minutes and five days, with a long day of 480 to 720 and seven)
TABLE = [
    ("twenty minutes", "under_30", "under_30"), ("about twenty minutes", "under_30", "under_30"), ("5 minutes", "under_30", "under_30"),
    ("took me twenty five minutes", "under_30", "under_30"), ("30 minutes", "under_30", "under_30"),
    ("about half an hour", "under_30", "under_30"),
    ("forty five minutes", "hour", "hour"), ("45 minutes", "hour", "hour"), ("an hour", "hour", "hour"), ("it took an hour", "hour", "hour"),
    ("an hour and a half", "hour", "hour"), ("90 minutes", "hour", "hour"), ("roughly an hour and a half", "hour", "hour"),
    ("two hours", "few_hours", "few_hours"), ("2 hours", "few_hours", "few_hours"), ("about two hours", "few_hours", "few_hours"),
    ("a couple of hours", "few_hours", "few_hours"), ("maybe a couple of hours", "few_hours", "few_hours"),
    ("two and a half hours", "few_hours", "few_hours"), ("two hours or so", "few_hours", "few_hours"),
    ("probably about six hours", "day", "few_hours"), ("half a day", "few_hours", "few_hours"),
    ("a day", "day", "day"), ("it took me a day", "day", "day"), ("the whole day", "day", "day"), ("1 day", "day", "day"),
    ("two days", "few_days", "few_days"), ("about 3 days", "few_days", "few_days"), ("like four days", "few_days", "few_days"),
    ("a week", "week_plus", "week_plus"), ("maybe like a week", "week_plus", "week_plus"), ("three weeks", "week_plus", "week_plus"),
    ("10 weeks", "week_plus", "week_plus"), ("a few weeks", "week_plus", "week_plus"), ("7 days", "week_plus", "week_plus"),
]
REFUSED = ["two hours but mostly waiting", "about two hours but mostly waiting", "next week", "a few", "two", "about", "hours",
           "1.5 hours", "2,5 hours", "a day off", "about two hours ago", "tomorrow", "all week long", "zero minutes", "1000 days",
           "an hour and a half ago", "for two hours"]


@pytest.mark.parametrize("words,neutral,owner", TABLE)
def test_a_length_picks_its_answer_by_the_bounds(words, neutral, owner, cfg):
    assert m(words, _took({})).option == neutral, words
    assert m(words, _took(OWNER)).option == owner, words
    r = m(words, _took(OWNER))
    assert (r.kind, r.day, r.loose) == ("decide", None, False)


def test_what_it_refuses():
    for w in REFUSED:
        assert m(w, _took(OWNER)) is None, w
    # only at a time follow-up whose options carry their bounds, and only at an item
    for w in [x[0] for x in TABLE]:
        for opts in (TASK, DROPPED, _plain(*M.TOOK_IDS, "unsure"), _plain("create", "dismiss"), _plain("keep_all", "drop"), None):
            got = m(w, opts)
            assert got is None or got == M._table(w, options=opts, state="item", question=False, today=TODAY, now=NOW), (w, opts)
        for state in ("checkpoint", "end", "empty", "none"):
            assert m(w, _took(OWNER), state=state) == M._table(w, options=_took(OWNER), state=state, question=False, today=TODAY, now=NOW)
    broken = [dict(o, minutes=[0, 0]) if o["id"] == "hour" else o for o in _took(OWNER)]
    assert m("forty five minutes", broken) is None


def _golden_words():
    src = (Path(__file__).parent / "review_parity.py").read_text()
    return sorted(set(re.findall(r'\.turn\("([^"]+)"', src)))


def test_reviews_own_words_are_read_as_before_at_a_time_follow_up_and_at_a_task():
    """The required guard: every line of the said recording's script and of the golden walk's script, and every follow-up
    answer word, read by the matcher (`match`, and `match_in` in a Review-mode session) exactly as Review's own table reads
    it (`_table`, the matcher of before), with a time follow-up in front and with a task in front."""
    said = [w for _, w in _said_script_words()]
    golden = _golden_words()
    assert len(said) > 60 and {"keep", "next", "later friday", "apply"} <= set(golden)
    answers = {M._clean(spoken.TEMPLATES[f"o_{i}"].lower()) for i in M.TOOK_IDS} | {w for i in M.TOOK_IDS for w in M.SYNONYMS[i]}
    for opts in (_took(OWNER), _took({}), TASK):
        for q in (False, True):
            for w in said + golden + sorted(answers):
                before = M._table(w, options=opts, state="item", question=q, today=TODAY, now=NOW)
                assert m(w, opts, question=q) == before, (w, q)
        for assist_ok in (False, True):
            st = ST.MatchState(mode="review", assist_ok=assist_ok, question=None, review={"state": "item", "options": opts}, focus=None,
                               list=None, stepping=False, card=None, projects={})
            for w in said + golden:
                got = M.match_in(w, st, today=TODAY, now=NOW)
                before = M._table(w, options=opts, state="item", question=False, today=TODAY, now=NOW)
                assert before is None or got == before, (w, assist_ok)
                assert not (isinstance(got, M.Match) and got.kind == "decide" and before is None), (w, got)


@pytest.fixture(autouse=True)
def _reviews_day(monkeypatch):
    monkeypatch.setattr(review_queue, "today", lambda cfg: TODAY)
    monkeypatch.setattr(RM, "_local_now", lambda cfg: NOW)


def test_the_options_carry_the_configs_bounds_and_a_turn_stages_the_answer(tmp_path, cfg):
    p = tmp_path / "f.db"
    c = connect(p)
    init_db(c)
    _world(c, cfg)
    P.begin_or_resume(c, cfg, TODAY, by=BY)
    sid = S.start(c, "Desk")[0]["id"]
    c.commit()
    e = P.entry(c, cfg, TODAY, "f:took:101")
    facts = definitions.time_option_facts(cfg)
    assert [(o["id"], o.get("minutes")) for o in e["spoken"]["options"]] == [(i, facts[i]["minutes"]) for i in M.TOOK_IDS] + [("unsure", None)]
    assert all(o["day_minutes"] == 416 and o["week_days"] == 5 for o in e["spoken"]["options"] if o["id"] != "unsure")   # 360 to 480
    assert all("minutes" not in o for o in P.entry(c, cfg, TODAY, "f:dropped:102")["spoken"]["options"])
    front = T.front_seen(c, cfg, TODAY)
    assert front == "f:took:101"
    t = S.open_turn(c, sid, 1, front, "typed")
    c.commit()
    c.close()
    out =T.take(str(p), cfg, TODAY, session_id=sid, seq=1, front=front, presses=t["presses"], by="typed", text="about forty five minutes")
    assert out["how"] == "matched" and out["reply"] == ["Answered: about an hour."], out
    c = connect(p)
    rows = {k: e for k, e, _ in tray.read(c)["entries"]}
    assert rows["f:took:101"]["fields"]["bucket"] == "hour"
