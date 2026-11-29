"""Calendar edit and Talk, Task V1 (design 2026-11-28-calendar-edit-and-talk §5.1, §5.2, L7, L8): the screen in a turn and
the fixed phrases. The say route takes an optional `screen` ({from, to, day}: the days the Calendar tab shows and the day
selected) and carries it through `core.turn` to an Assist-mode turn only; the matcher takes "this day" / "that day" / "the day
on screen" in a `<day>` slot and those or "on screen" / "the days on screen" / "these days" in a `<window>` slot, in Assist
mode only (never in Review mode); a turn reads them from the screen it was said from, refused in fixed words when the screen
cannot answer; a sentence handed to Claude carries the screen on its own turn row for its tools. Made-up names only."""
import dataclasses
import importlib.util
import json
import subprocess
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from test_assist_api import _say, _start, client  # noqa: F401 — fixtures by name
from test_assist_match import LIST3, OPTION_SETS, STATES, assist, mi, projects, review, task_opts  # noqa: F401 — fixtures by name
from test_assist_turn import D, NAMES, Sess, _days, _list_on, db, expected, s  # noqa: F401 — fixtures by name
from test_plan_voice_fast import _plain, _review_states, _script_lines

from factotum import api, dates, plans, review_mcp as RM, spoken, views
from factotum.aloud import assist as A, core, guide as G, match as M, session as S, state as ST, turns as T
from factotum.db import begin_write, connect

ROOT = Path(__file__).resolve().parent.parent
BASE = "c9cae66"                       # on main: the release before this stage (the matcher, the views and the guide as they were)
TID = 4                                # "Draft the consent form", due Friday the twentieth, on "what's due this week"
FRI, TUE = "2026-11-20", "2026-11-24"
WEEK = {"from": "2026-11-16", "to": "2026-11-22", "day": FRI}      # the week on screen, Monday to Sunday, Friday selected
SCREEN_WORDS = dates.SCREEN_DAY + dates.SCREEN_SPAN
NEW_SAID = {"no_screen_day": "No day is selected on the calendar.", "no_screen": "The calendar is not on the screen.",
            "day_passed": "That day has passed."}
NEW_GUIDE = {"d_c_plan_screen": "Plans it for the day you selected on the calendar.",
             "d_screen_day": "Lists that for the day you selected on the calendar.",
             "d_screen_span": "Lists that for the days the calendar shows."}


def _at_base(path: str, name: str):
    """`path` as BASE has it, loaded beside today's as a module of factotum.aloud; skipped where that commit is missing."""
    r = subprocess.run(["git", "show", f"{BASE}:{path}"], cwd=ROOT, capture_output=True, text=True)
    if r.returncode != 0:
        pytest.skip(f"{BASE} is not in this clone: the differential was checked on its literal results only")
    spec = importlib.util.spec_from_loader(name, loader=None)
    mod = importlib.util.module_from_spec(spec)
    mod.__package__ = "factotum.aloud"
    sys.modules[name] = mod
    try:
        exec(compile(r.stdout, f"<{BASE}:{path}>", "exec"), mod.__dict__)
    finally:
        sys.modules.pop(name, None)
    return mod


def _rows(sess):
    return {k: e for k, e, _ in sess.entries()}


def _slot_rows():
    """Every row of the stage-2 pattern tables holding a `<day>` or a `<window>` slot, each filled with each screen word that
    slot could hold (a `<day>` a SCREEN_DAY word, a `<window>` any), the other slots with a plain example."""
    out = []
    for table in (M.CHANGES, M.VIEW_ASKS, M.REFERENCES):
        for p in table:
            for slot, words in (("<day>", dates.SCREEN_DAY), ("<window>", SCREEN_WORDS)):
                if slot in p:
                    out += [p.replace(slot, w).replace("<nth>", "second") for w in words]
    return out


# --- the say body -----------------------------------------------------------------------------------------------------

def test_say_body_takes_a_screen_and_refuses_a_bad_one(client):
    typed = {"session_id": 1, "seq": 1, "front": "none", "text": "what's due this day"}
    pcm = {"session_id": 1, "seq": 1, "front": "none", "pcm": "AAAAAA=="}
    tap = {"session_id": 1, "seq": 1, "front": "none", "answer": "yes", "question": 1}
    assert "screen" not in api.say_body(typed) and "screen" not in api.say_body(dict(typed, screen=None))
    assert api.say_body(dict(typed, screen=WEEK))["screen"] == WEEK
    assert api.say_body(dict(typed, screen={"from": "2026-11-16", "to": "2026-11-22"}))["screen"] == \
        {"from": "2026-11-16", "to": "2026-11-22", "day": None}
    assert api.say_body(dict(typed, screen=dict(WEEK, day=None)))["screen"]["day"] is None
    assert api.say_body(dict(pcm, screen=WEEK))["screen"] == WEEK
    assert "screen" not in api.say_body(dict(tap, screen=WEEK))                     # a tap keeps none
    long = {"from": "2026-01-01", "to": (date(2026, 1, 1) + timedelta(days=400)).isoformat(), "day": None}
    assert api.say_body(dict(typed, screen=long))["screen"] == long                  # 400 days apart: the most
    one = {"from": FRI, "to": FRI, "day": FRI}
    assert api.say_body(dict(typed, screen=one))["screen"] == one
    bad = ["x-secret-1", 5, True, [], [FRI, FRI], {}, {"from": FRI}, {"to": FRI}, {"from": FRI, "to": FRI, "day": FRI, "x": "x-secret-2"},
           {"from": "2026-11-22", "to": "2026-11-16", "day": None}, dict(long, to=(date(2026, 1, 1) + timedelta(days=401)).isoformat()),
           {"from": "2026-13-01", "to": "2026-13-02"}, {"from": "2026-02-30", "to": "2026-03-02"}, {"from": "2026-11-1", "to": "2026-11-22"},
           {"from": 20261116, "to": "2026-11-22"}, {"from": "2026-11-16T00:00", "to": "2026-11-22"},
           dict(WEEK, day="2026-11-23"), dict(WEEK, day="2026-11-15"), dict(WEEK, day=5), dict(WEEK, day="friday-secret-3"),
           dict(WEEK, day=""), {"from": None, "to": "2026-11-22"}]
    for b in bad:
        for body in (typed, pcm, tap):
            with pytest.raises(ValueError) as e:
                api.say_body(dict(body, screen=b))
            assert str(e.value) == api.SAY_ONE, b
            assert "secret" not in str(e.value)
    sid = _start(client, mode="assist").json()["session"]["id"]
    r = _say(client, sid, 1, "none", text="what's due this day", screen={"from": "x-secret-4", "to": FRI})
    assert r.status_code == 400 and r.json() == {"detail": api.SAY_ONE}


def test_the_route_passes_a_screen_only_when_sent(client, monkeypatch):
    sid = _start(client, mode="assist").json()["session"]["id"]
    real, seen = core.turn, []
    monkeypatch.setattr(api.aloud_core, "turn", lambda *a, **k: seen.append(dict(k)) or real(*a, **k))
    got = _say(client, sid, 1, "none", text="what's due on screen", screen=WEEK).json()
    assert seen[-1]["screen"] == WEEK
    assert "Then one due from today to Sunday." in " ".join(x["text"] for x in got["reply"])
    assert _say(client, sid, 2, got["focus"]["token"], text="what's overdue").status_code == 200
    assert "screen" not in seen[-1]                                               # a say without it: core.turn as before


# --- before and after: a turn without a screen, and Review mode ---------------------------------------------------------

def test_a_turn_without_a_screen_is_as_before(projects):
    # the literal results, without git: the screen's field is last and empty, and no reader of a day takes a screen word
    f = {x.name: x for x in dataclasses.fields(ST.MatchState)}
    assert list(f)[-1] == "screen" and f["screen"].default is None
    st = ST.MatchState(mode="assist", assist_ok=True, question=None, review=None, focus=None, list=None, stepping=False, card=None, projects={})
    assert st.screen is None
    for w in SCREEN_WORDS:
        assert dates.resolve_spoken(w, D) is None and dates.resolve_window(w, D) is None and dates.resolve_window("on " + w, D) is None, w
        assert M.day(w, D) is None, w
    assert mi("move it to friday", assist(projects)) == M.Ask("change", "move", day="friday", words="move it to friday")
    old = _at_base("factotum/aloud/match.py", "factotum.aloud._match_before_screen")
    for name in ("COMMANDS", "SYNONYMS", "PHRASES", "TEMPLATE_WORDS", "FIXED", "YES", "NO", "CHANGES", "VIEW_ASKS", "REFERENCES"):
        assert getattr(old, name) == getattr(M, name), name
    now = datetime(2026, 11, 19, 8, 30)
    lines = _script_lines()
    assert len(lines) > 20 and "keep" in lines and "later friday" in lines
    for opts in OPTION_SETS.values():                                              # Review's own table: every recorded line
        for state in STATES:
            for q in (False, True):
                for t in lines:
                    a = old.match(t, options=opts, state=state, question=q, today=D, now=now)
                    b = M.match(t, options=opts, state=state, question=q, today=D, now=now)
                    assert _plain(a) == _plain(b), (t, state, q)
    held = assist(projects, lst=dict(LIST3, view="due", takes_window=True))
    for st in _review_states(projects) + [held, assist(projects, focus=None, lst=None)]:
        for t in lines + ["what's due this week", "move it to friday", "plan it for friday", "what about next week", "later monday"]:
            assert _plain(old.match_in(t, st, today=D, now=now)) == _plain(M.match_in(t, st, today=D, now=now)), (t, st.mode)
    # V1's review (lead's ruling c): a turn with no screen takes no screen word, in Assist mode too, so every screen-word phrase
    # is matched exactly as at the base (off the Calendar tab "plan it for that day" goes on to Claude as it did)
    phrases = _slot_rows() + ["whats due on this day", "whats planned on that day", "what about on the day on screen"]
    for st in [held, assist(projects), assist(projects, focus=None, lst=None)]:
        assert st.screen is None
        for t in phrases:
            assert _plain(old.match_in(t, st, today=D, now=now)) == _plain(M.match_in(t, st, today=D, now=now)), t


def test_review_mode_never_reads_a_screen_word(projects, s, db, cfg, monkeypatch):
    now = datetime(2026, 11, 19, 8, 30)
    old = _at_base("factotum/aloud/match.py", "factotum.aloud._match_before_screen2")
    phrases = _slot_rows()
    assert "whats due this day" in phrases and "plan the second one for the day on screen" in phrases and "what about these days" in phrases
    for st in _review_states(projects):
        for on in (True, False):
            for screen in (None, WEEK):
                x = dataclasses.replace(st, assist_ok=on, screen=screen)
                for t in phrases:
                    got = M.match_in(t, x, today=D, now=now)
                    assert got is None or _plain(got) == _plain(old.match_in(t, x, today=D, now=now)), (t, on, screen)
                    assert got is None or getattr(got, "day", None) not in SCREEN_WORDS and getattr(got, "window", None) not in SCREEN_WORDS
    # Assist mode takes each only when the turn carries a screen (moved on purpose, calendar edit and Talk, 2026-11-28: the
    # lead's ruling after V1's review; V1 took them whether or not a screen was sent); with none, as at the base
    held = assist(projects, lst=dict(LIST3, view="due", takes_window=True))
    for t in phrases:
        got = M.match_in(t, dataclasses.replace(held, screen=WEEK), today=D, now=now)
        assert got is not None and (got.day in SCREEN_WORDS or got.window in SCREEN_WORDS), t
        got = M.match_in(t, dataclasses.replace(held, screen=dict(WEEK, day=None)), today=D, now=now)
        assert got is not None, t                                                   # no day selected: still taken, then refused
        assert _plain(M.match_in(t, held, today=D, now=now)) == _plain(old.match_in(t, held, today=D, now=now)), t
    # a Review-mode turn never hands the screen to Review's turn
    seen = []
    real = T.take
    monkeypatch.setattr(T, "take", lambda *a, **k: seen.append(dict(k)) or real(*a, **k))
    rv = Sess(db, cfg, mode="review")
    out = rv.say("what's due this day", screen=WEEK)
    assert seen and all("screen" not in k for k in seen)
    assert out.turn["how"] == "not_understood" and rv.entries() == []


# --- the fixed phrases: changes -----------------------------------------------------------------------------------------

def test_plan_it_for_this_day_stages_the_selected_day(s, db, cfg):
    _list_on(s, db, TID)
    out = s.say("plan it for this day", screen={"from": "2026-11-23", "to": "2026-11-29", "day": TUE})
    assert out.reply == [f"Staged for {NAMES[TID]}: planned for Tuesday, November twenty-fourth."]
    assert _rows(s) == {f"{TID}:plan": RM.plan_entry(TID, TUE)}                     # no `:due` row, no decision
    out = s.say("i meant the day on screen", screen=WEEK)                           # right after a plan: the plan, never the due
    assert out.reply == [f"Staged for {NAMES[TID]}: planned for Friday, November twentieth."]
    assert _rows(s) == {f"{TID}:plan": RM.plan_entry(TID, FRI)}
    s.say("undo")
    s.say("undo")
    assert s.entries() == []
    out = s.say("plan the second one for that day", screen=WEEK)                    # a compound asks, bound to its place
    assert out.reply[-1] == "Plan it for Friday, November twentieth? Yes or no." and s.entries() == []
    assert s.question()["args"]["assist"]["day"] == FRI


def test_move_it_to_this_day_stages_the_due_date(s, db, cfg):
    _list_on(s, db, TID)
    out = s.say("move it to this day", screen=dict(WEEK, day="2026-11-22"))
    assert out.reply == [f"Staged for {NAMES[TID]}: due Sunday, November twenty-second."]
    rows = _rows(s)
    assert f"{TID}:plan" not in rows and [e["fields"].get("due") for e in rows.values()] == ["2026-11-22"]
    out = s.say("later that day", screen=WEEK)
    assert out.reply == [f"Staged for {NAMES[TID]}: later, until Friday, November twentieth."]


def test_no_selected_day_is_said_and_nothing_is_staged(s, db, cfg):
    _list_on(s, db, TID)
    before = s.cur()
    # moved on purpose (calendar edit and Talk, 2026-11-28): with no screen at all the words are no fixed phrase (the lead's
    # ruling after V1's review), so only a screen with no day selected is refused in these words
    phrases = ("plan it for this day", "move it to that day", "later the day on screen", "i meant this day", "plan the second one for this day")
    for t in phrases:
        out = s.say(t, screen=dict(WEEK, day=None))
        assert out.reply == ["No day is selected on the calendar."], t
        assert s.entries() == [] and s.question() is None, t
        assert s.cur()["token"] == before["token"], t                              # the focus did not move
    for t in phrases:                                                                # no screen: as at the base, nothing staged
        out = s.say(t)
        assert out.reply != ["No day is selected on the calendar."] and out.turn["how"] == "not_understood", t
        assert s.entries() == [] and s.question() is None, t


def test_a_passed_or_far_selected_day_is_refused_in_the_plans_own_words(s, db, cfg):
    _list_on(s, db, TID)
    past = {"from": "2026-11-16", "to": "2026-11-22", "day": "2026-11-18"}
    far = {"from": "2027-11-01", "to": "2027-11-30", "day": "2027-11-30"}
    for screen, t, said in ((past, "plan it for this day", plans.PAST), (far, "plan it for this day", plans.FAR),
                            (past, "move it to this day", RM.SAID["due_past"]), (far, "move it to this day", RM.SAID["too_far"]),
                            (past, "later this day", RM.SAID["after_today"]), (dict(WEEK, day=D.isoformat()), "later this day", RM.SAID["after_today"])):
        out = s.say(t, screen=screen)
        assert out.reply == [said], (t, screen)
        assert s.entries() == [], t
    out = s.say("plan it for this day", screen=dict(WEEK, day=D.isoformat()))      # today is a day a plan may take
    assert out.reply == [f"Staged for {NAMES[TID]}: planned for Thursday, November nineteenth."]


# --- the fixed phrases: asks --------------------------------------------------------------------------------------------

def test_whats_due_and_planned_this_day_and_on_screen(s, db, cfg):
    on_fri = {"key": "on_day", "start": FRI, "end": FRI, "starts_today": False}
    out = s.say("what's due this day", screen=WEEK)
    want = expected(db, cfg, "due", {"window": on_fri}, "list")
    assert out.reply == [want["say"]] and out.list["keys_said"] == want["keys_said"] == [f"t:{TID}"]
    assert "due tomorrow" in want["say"]                                           # Friday is tomorrow here
    span = {"key": dates.SCREEN_KEY, "start": D.isoformat(), "end": "2026-11-22", "starts_today": True}   # began Monday: read from today
    out = s.say("what's due on screen", screen=WEEK)
    want = expected(db, cfg, "due", {"window": span}, "list")
    assert out.reply == [want["say"]] and "Then one due from today to Sunday." in want["say"]
    assert "t:1" in want["keys_said"]                                               # a span from today carries what is overdue
    ahead = {"from": "2026-11-23", "to": "2026-11-29", "day": None}                  # next week on screen: its own days
    out = s.say("what's due the days on screen", screen=ahead)
    want = expected(db, cfg, "due", {"window": {"key": dates.SCREEN_KEY, "start": "2026-11-23", "end": "2026-11-29", "starts_today": False}}, "list")
    assert out.reply == [want["say"]] and want["keys_said"] == ["t:5"] and "One due from Monday to Sunday the twenty-ninth." in want["say"]
    _list_on(s, db, TID)
    s.say("plan it for this day", screen=WEEK)
    out = s.say("what's planned that day", screen=WEEK)
    want = expected(db, cfg, "planned", {"window": on_fri}, "list")
    assert out.reply == [want["say"]] and want["keys_said"] == [f"t:{TID}"]
    out = s.say("what's planned on screen", screen=WEEK)
    assert out.reply == [expected(db, cfg, "planned", {"window": span}, "list")["say"]]
    s.say("what's due this week")
    out = s.say("what about these days", screen=WEEK)                               # the list's view, over the days on screen
    assert out.reply == [expected(db, cfg, "due", {"window": span}, "list")["say"]]
    # moved on purpose (calendar edit and Talk, 2026-11-28): Task V2 answers "what's on this day" with its view `day`
    out = s.say("what's on this day", screen=WEEK)
    assert out.reply == [expected(db, cfg, "day", {"window": on_fri}, "list")["say"]]
    # the lead's ruling d: in a `<window>` slot a screen-day word may carry a leading "on"
    for t, view in (("what's due on this day", "due"), ("what about on the day on screen", "due"), ("what's planned on that day", "planned")):
        out = s.say(t, screen=WEEK)
        assert out.reply == [expected(db, cfg, view, {"window": on_fri}, "list")["say"]], t
    # the reading itself, pure: views.resolve with and without a screen
    c = connect(db)
    try:
        assert views.resolve(c, cfg, "due", {"window": "this day"}, today=D, screen=WEEK).params == {"window": on_fri}
        assert views.resolve(c, cfg, "due", {"window": "these days"}, today=D, screen=WEEK).params == {"window": span}
        assert views.resolve(c, cfg, "due", {"window": "this day"}, today=D).problem == "no_screen_day"
        assert views.resolve(c, cfg, "due", {"window": "on this day"}, today=D, screen=WEEK).params == {"window": on_fri}
        assert views.resolve(c, cfg, "due", {"window": "on on screen"}, today=D, screen=WEEK).problem == "no_window"
        assert views.resolve(c, cfg, "due", {"window": "on these days"}, today=D, screen=WEEK).problem == "no_window"
        assert views.resolve(c, cfg, "due", {"window": "on screen"}, today=D).problem == "no_screen"
        assert views.resolve(c, cfg, "added", {"window": "on screen"}, today=D, screen=WEEK).problem == "no_window"   # a view that looks back
        assert views.resolve(c, cfg, "due", {"window": "this week"}, today=D, screen=WEEK) == views.resolve(c, cfg, "due", {"window": "this week"}, today=D)
    finally:
        c.close()
    assert set(dates.SCREEN_PROBLEMS) <= set(views.PROBLEMS)


def test_asks_without_a_screen_or_on_a_passed_day(s, db, cfg):
    def lst():
        return s.row()["list_walk_id"]
    first = lst()
    # moved on purpose (calendar edit and Talk, 2026-11-28): with no screen at all the words are no fixed phrase (the lead's
    # ruling after V1's review); `no_screen` is now said only to the model's view (tests/test_screen_day_view.py)
    for t in ("what's due on screen", "what's planned these days", "what's due this day", "what's on this day", "what about these days"):
        out = s.say(t)
        assert out.turn["how"] == "not_understood" and out.reply not in ([NEW_SAID["no_screen"]], [NEW_SAID["no_screen_day"]]), t
        assert out.list is None and lst() == first and s.entries() == [], t
    for t, screen, said in (("what's planned this day", dict(WEEK, day=None), NEW_SAID["no_screen_day"]),
                            ("what's on that day", dict(WEEK, day=None), NEW_SAID["no_screen_day"]),
                            ("what's due this day", dict(WEEK, day="2026-11-17"), NEW_SAID["day_passed"]),
                            ("what's planned for the day on screen", dict(WEEK, day="2026-11-18"), NEW_SAID["day_passed"]),
                            ("due in these days", {"from": "2026-11-09", "to": "2026-11-15", "day": None}, NEW_SAID["day_passed"]),
                            ("what's due on screen", {"from": "2026-11-09", "to": "2026-11-18", "day": None}, NEW_SAID["day_passed"])):
        out = s.say(t, **({"screen": screen} if screen is not None else {}))
        assert out.reply == [said], (t, screen)
        assert out.list is None and lst() == first and s.entries() == [], t
    out = s.say("what's due on screen", screen={"from": "2026-11-09", "to": D.isoformat(), "day": None})   # its last day is today
    assert out.reply == [expected(db, cfg, "due", {"window": {"key": dates.SCREEN_KEY, "start": D.isoformat(), "end": D.isoformat(),
                                                              "starts_today": True}}, "list")["say"]]


# --- a sentence handed to Claude carries the screen on its turn's row ---------------------------------------------------

class Stand:
    def __init__(self):
        self.begun = []

    def why_not(self, conn, cfg, sid, today):
        return None

    def running(self, sid, seq):
        return False

    def drop(self, sid, seq):
        pass

    def begin(self, **kw):
        self.begun.append(kw)


def _close_claude(sess):
    c = sess.c()
    begin_write(c)
    S.close_claude(c, sess.sid, sess.row()["claude_seq"])
    c.commit()
    c.close()


def test_the_screen_is_on_the_turns_row_only_for_a_sentence_to_claude_and_cleared_without_one(s, db, cfg):
    def turn_screen(seq):
        return s.read(lambda c: c.execute("SELECT screen_json FROM aloud_turns WHERE session_id = ? AND seq = ?", (s.sid, seq)).fetchone()[0])
    st = Stand()
    s.say("what's overdue", screen=WEEK)                                            # a fixed phrase: nothing kept
    assert turn_screen(s.seq) is None
    out = s.say("what do you think about this one then", sentences=True, assistant=st, screen=WEEK)
    assert out.claude == {"seq": s.seq} and s.row()["claude_seq"] == s.seq
    assert json.loads(turn_screen(s.seq)) == WEEK
    assert s.read(A.screen_of, s.sid, s.seq) == WEEK                                 # what the turn's tools read
    assert "screen_json" not in s.row()                                             # nothing on the session's row
    first = s.seq
    _close_claude(s)
    out = s.say("and what about the other one then", sentences=True, assistant=st)
    assert out.claude == {"seq": s.seq} and turn_screen(s.seq) is None and s.read(A.screen_of, s.sid, s.seq) is None
    assert s.read(A.screen_of, s.sid, first) == WEEK and s.read(A.screen_of, s.sid, 999) is None and s.read(A.screen_of, s.sid, None) is None
    c = s.c()
    c.execute("UPDATE aloud_turns SET screen_json = '{\"from\": \"2026-11-22\", \"to\": \"2026-11-16\"}' WHERE session_id = ? AND seq = ?", (s.sid, first))
    c.commit()
    c.close()
    assert s.read(A.screen_of, s.sid, first) is None                                # a value that is no screen is none
    # Review mode: a sentence keeps nothing
    _close_claude(s)
    rv = Sess(db, cfg, mode="review")
    rv.say("what do you think about this one then", screen=WEEK)
    assert rv.read(lambda c: c.execute("SELECT COUNT(*) FROM aloud_turns WHERE screen_json IS NOT NULL AND session_id = ?", (rv.sid,)).fetchone()[0]) == 0


# --- the guide and the words ------------------------------------------------------------------------------------------

def test_the_guide_lists_the_screen_phrases(cfg):
    now = datetime(2026, 11, 19, 8, 30)
    by_say = {e.say: e for e in G.ENTRIES}
    for say, does, what, src in (("plan it for this day", "d_c_plan_screen", ("change", "plan"), ("CHANGES", "plan it for <day>")),
                                 ("what's due this day", "d_screen_day", ("view", "view"), ("VIEW_ASKS", "whats due <window>")),
                                 ("what's planned on screen", "d_screen_span", ("view", "view"), ("VIEW_ASKS", "whats planned <window>"))):
        e = by_say[say]
        assert (e.does_key, e.expect, e.src) == (does, what, src), e
        got = M.match_in(say, G.state_for(e.state, cfg), today=D, now=now)
        assert got is not None and (got.kind, got.what) == what, (say, got)
        for st in ("review item assist", "review item"):                            # never in Review mode
            assert M.match_in(say, G.state_for(st, cfg), today=D, now=now) is None, (say, st)
        # moved on purpose (calendar edit and Talk, 2026-11-28): the entries run in a state carrying a screen; with none the
        # words are no fixed phrase (the lead's ruling after V1's review)
        assert e.state in ("calendar start", "calendar focus heard") and G.state_for(e.state, cfg).screen is not None, e
        plain = "focus heard" if e.state == "calendar focus heard" else "assist start"
        assert M.match_in(say, G.state_for(plain, cfg), today=D, now=now) is None, say
    assert {k: G.WORDS[k] for k in NEW_GUIDE} == NEW_GUIDE
    assert [e.say for e in G.ENTRIES if e.does_key in NEW_GUIDE] == ["what's due this day", "what's planned on screen", "plan it for this day"]


def test_the_new_words_pass_the_checks():
    assert {k: A.SAID[k] for k in NEW_SAID} == NEW_SAID
    assert dates.SCREEN_DAY == ("this day", "that day", "the day on screen")
    assert dates.SCREEN_SPAN == ("on screen", "the days on screen", "these days")
    for x in list(NEW_SAID.values()) + list(NEW_GUIDE.values()) + list(SCREEN_WORDS):
        assert not spoken.FORBIDDEN.search(x), x
        assert RM.speakable(x) == x, x
        assert not any(c.isdigit() for c in x), x
        assert not any(w in x.lower() for w in ("overdue", "slipped", "late", "missed")), x
    for w in SCREEN_WORDS:
        assert M.normalise(w) == w, w                                               # a slot reads normalised words


# --- V1's review: a voice turn on an unheard focus, and a Review-only say with a screen ------------------------------------

def test_a_voice_plan_for_this_day_on_an_unheard_focus_asks_and_holds_the_day(s, db, cfg):
    s.say("what's overdue", by="voice")
    cur = s.cur()
    assert cur["heard"] is False
    tid = cur["task_id"]
    out = s.say("plan it for this day", by="voice", screen=WEEK)
    line = views.say_task(connect(db), cfg, tid, today=D)["say"]
    assert out.reply == [line, "Plan it for Friday, November twentieth? Yes or no."] and s.entries() == []
    q = s.question()
    assert q["args"]["assist"]["what"] == "plan" and q["args"]["assist"]["day"] == FRI      # the screen's day, as an ISO day
    other = {"from": "2026-11-23", "to": "2026-11-29", "day": TUE}
    out = s.say("yes", by="voice", showing=q["seq"], screen=other)                        # another screen now: the day asked holds
    assert out.reply == [f"Staged for {NAMES[tid]}: planned for Friday, November twentieth."]
    assert _rows(s) == {f"{tid}:plan": RM.plan_entry(tid, FRI)}
    s.say("undo")
    s.say("what's overdue", by="voice")
    out = s.say("plan it for that day", by="voice", screen=WEEK)
    q = s.question()
    assert q["args"]["assist"]["day"] == FRI
    out = s.say("yes", by="voice", showing=q["seq"])                                     # no screen on the answer: the same
    assert out.reply == [f"Staged for {NAMES[s.cur()['task_id']]}: planned for Friday, November twentieth."]


def test_a_review_only_say_is_the_same_with_and_without_a_screen(client):
    sid = _start(client).json()["session"]["id"]
    seq = 0

    def say(words, **kw):
        nonlocal seq
        seq += 1
        front = T.front_seen(connect(client.db), client.app.state.cfg, D)
        r = _say(client, sid, seq, front, text=words, **kw)
        assert r.status_code == 200, (words, r.text)
        out = r.json()
        turn = {k: v for k, v in (out.get("turn") or {}).items() if k not in ("seq", "id", "ms", "at")}
        return dict(out, turn=turn)
    for words in ("what's due this day", "plan it for this day", "what's on this day", "what's due on screen", "what's on friday",
                  "what's due on this day", "repeat"):
        a = say(words)
        b = say(words, screen=WEEK)
        assert set(a) == set(b) == {"turn", "reply", "question", "reread", "pause", "stop", "applied", "tray", "pass", "claude"}, words
        assert a == b, words
