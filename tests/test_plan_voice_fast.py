"""The plan by voice, stage 3, Task 3 (design 2026-11-28 §7, C13): Assist mode's fixed phrases for a plan, the path with no
model in it. "plan it for Friday", "plan that for next Thursday", "plan the second one for Friday", "clear the plan" are
whole utterances the matcher takes in Assist mode only (never in Review mode, Ruling 13), confirmed by the same table as
every change, staged only as the `plan` op under `<id>:plan` through `review_mcp.plan_entry`, said in the server's fixed
sentences with the day as Task 2's read-back says it (`review_mcp.day_said`), and listed in the voice guide. "I meant
<day>" right after a plan corrects the plan, never the due date. Made-up names only."""
import ast
import dataclasses
import importlib.util
import re
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from test_assist_match import LIST3, OPTION_SETS, STATES, _fill, assist, mi, m as review_match, projects, review, task_opts  # noqa: F401 — fixtures by name
from test_assist_turn import D, NAMES, Sess, _changed_of, _days, _list_on, db, s  # noqa: F401 — fixtures by name

from factotum import batches, dates, plans, review_mcp as RM, spoken, tray, views
from factotum.aloud import assist as A, confirm as CF, guide as G, match as M
from factotum.db import begin_write, connect

ROOT = Path(__file__).resolve().parent.parent
BASE = "866f23c"                         # on main: match.py and guide.py as this stage found them (stage 3 alone changed both)
NEW_ROWS = {"plan it for <day>": "plan", "plan that for <day>": "plan", "plan the <nth> one for <day>": "plan",
            "plan the <nth> for <day>": "plan", "clear the plan": "clear_plan", "clear its plan": "clear_plan"}
PLANNED_ASKS = ("whats planned", "whats planned this week", "whats planned for next week")
NOT_TAKEN = ("plan it", "plan for friday", "plan my week", "what's the plan", "what's the plan for friday", "plan it for the dice lab",
             "plan it for friday and pin it", "make a plan", "plan", "clear", "clear it", "the plan", "plan friday",
             "plan it friday", "plan the second one", "plan the second one for the lab", "plan the eleventh one for friday",
             "plan it for yesterday", "clear the plan please now", "clear plan", "planned for friday", "i planned it for friday")
SAID_NEW = ("q_plan", "q_clear_plan", "s_plan", "s_clear_plan")
GUIDE_NEW = ("d_c_plan", "d_c_clear_plan", "d_c_nth_plan", "d_m_plan")
TID = 4                                  # "Draft the consent form", due Friday the twentieth, on "what's due this week"
FRI = "2026-11-20"


# --- the matcher ------------------------------------------------------------------------------------------------------

def test_the_plan_rows_and_what_they_take(projects):
    st = assist(projects)
    assert mi("plan it for friday", st) == M.Ask("change", "plan", day="friday", words="plan it for friday")
    assert mi("Plan it for Friday.", st) == M.Ask("change", "plan", day="friday", words="plan it for friday")
    assert mi("plan that for next thursday", st) == M.Ask("change", "plan", day="next thursday", words="plan that for next thursday")
    assert mi("plan the second one for friday", st) == M.Ask("change", "plan", nth=2, day="friday", words="plan the second one for friday")
    assert mi("plan the second for friday", st) == M.Ask("change", "plan", nth=2, day="friday", words="plan the second for friday")
    assert mi("plan the last for monday", st) == M.Ask("change", "plan", nth=-1, day="monday", words="plan the last for monday")
    assert mi("plan the tenth one for the third", st).nth == 10 and mi("plan the tenth one for the third", st).day == "the third"
    assert mi("clear the plan", st) == M.Ask("change", "clear_plan", words="clear the plan")
    assert mi("clear its plan", st) == M.Ask("change", "clear_plan", words="clear its plan")
    assert mi("actually, plan it for friday", st).what == "plan"
    assert {p: w for p, w in M.CHANGES.items() if w in ("plan", "clear_plan")} == NEW_ROWS
    assert "plan" not in M._LOOSE_CHANGES and "clear_plan" not in M._LOOSE_CHANGES
    # a plan needs the focus, a compound the list, as every change
    assert mi("plan it for friday", assist(projects, focus=None)) is None
    assert mi("clear the plan", assist(projects, focus=None)) is None
    assert mi("plan the second one for friday", assist(projects, lst=None)) is None


def test_plan_words_inside_other_phrases_are_never_a_plan(projects):
    st = assist(projects)
    for w in NOT_TAKEN:
        assert mi(w, st) is None, w
    for w in ("and plan it for friday", "and clear the plan", "the plan it for friday", "is clear the plan", "a plan that for friday"):
        assert mi(w, st) is None, w                       # never loose: a change with a day, and clear_plan is no loose change
    assert mi("oh clear the plan", st).what == "clear_plan"      # a filler `normalise` takes off, as "oh pin it" is pin it
    r = mi("add a task plan the party for friday", st)
    assert (r.kind, r.what, r.rest) == ("capture", "add a task", "plan the party for friday")
    r = mi("add a task to plan it for friday", st)
    assert (r.kind, r.what) == ("capture", "add a task to")
    r = mi("remind me to plan it for friday at nine", st)
    assert (r.kind, r.what) == ("capture", "remind me to")
    r = mi("note that plan it for friday", st)
    assert (r.kind, r.what, r.said) == ("change", "note", "plan it for friday")
    r = mi("note clear the plan", st)
    assert (r.kind, r.what, r.said) == ("change", "note", "clear the plan")
    # the views of Task 1 are still the views
    for w, window in (("what's planned", None), ("what's planned today", "today"), ("what's planned this week", "this week"),
                      ("what's planned for tomorrow", "tomorrow")):
        r = mi(w, st)
        assert (r.kind, r.view, r.window) == ("view", "planned", window), w


def _review_states(projects):
    item = review(task_opts(), assist_ok=True, projects=projects)
    card = review(OPTION_SETS["card"], assist_ok=True, projects=projects)
    held = [dataclasses.replace(x, focus={"kind": "task", "open": True, "heard": True}, list=LIST3) for x in (item, card)]
    return [item, card] + held + [review(None, "none", assist_ok=True, projects=projects),
                                  review(task_opts(), question="decide", assist_ok=True, projects=projects)]


def _review_phrases():
    out = [_fill(p) for p in NEW_ROWS] + list(PLANNED_ASKS)
    out += ["Plan it for Thursday.", "plan the last for monday", "plan that for next thursday", "clear its plan",
            "actually plan it for friday", "and plan it for friday"]
    return out


def test_review_mode_never_tries_a_plan_row(projects):
    """C13: at a Review item (and on a card, and in a state that holds a focus and a list), with `assist_ok` on, every new
    row and the three planned views answer None, so the sentence goes on as today (to Claude, the item in front); with
    `assist_ok` off match_in is match."""
    for st in _review_states(projects):
        for w in _review_phrases():
            assert mi(w, st) is None, (w, st.review)
            off = dataclasses.replace(st, assist_ok=False)
            rv = st.review or {}
            assert mi(w, off) == review_match(w, rv.get("options"), rv.get("state") or "none", st.question == "decide"), w


# --- before and after: Review's own tables, and the phrases that meant something else -------------------------------

def _at_base(path: str, name: str, package: str, guard: str):
    """`path` as BASE has it, loaded beside today's as a module of `package`; skipped where that commit is missing (a shallow
    clone), the reason naming the guard that was not run against BASE (each test asserts its literal results first, so the
    guard holds without git)."""
    r = subprocess.run(["git", "show", f"{BASE}:{path}"], cwd=ROOT, capture_output=True, text=True)
    if r.returncode != 0:
        pytest.skip(f"{BASE} is not in this clone: {guard} was checked on its literal results only, not against {BASE}'s {path}")
    spec = importlib.util.spec_from_loader(name, loader=None)
    mod = importlib.util.module_from_spec(spec)
    mod.__package__ = package
    sys.modules[name] = mod
    try:
        exec(compile(r.stdout, f"<{BASE}:{path}>", "exec"), mod.__dict__)
    finally:
        sys.modules.pop(name, None)
    return mod


def _plain(x):
    return None if x is None else (type(x).__name__, dataclasses.asdict(x))


def _script_lines() -> list[str]:
    """Every line the said recording's script and the golden walk's typed turns give the matcher."""
    out = []
    for f, calls in (("review_said.py", ("say",)), ("review_parity.py", ("turn",))):
        tree = ast.parse((ROOT / "tests" / f).read_text(encoding="utf-8"))
        for n in ast.walk(tree):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in calls:
                vals = [k.value for k in n.keywords if k.arg in ("text", "voice", "answer")] + list(n.args[:1])
                out += [v.value for v in vals if isinstance(v, ast.Constant) and isinstance(v.value, str)]
    return list(dict.fromkeys(out))


def test_reviews_own_tables_are_as_at_the_base(projects):
    now = datetime(2026, 11, 19, 8, 30)
    opts = task_opts()
    # the literal results, without git: Review's table answers its own words and none of the new ones
    assert _plain(M.match("keep", options=opts, state="item", question=False, today=D, now=now)) == \
        ("Match", dataclasses.asdict(M.Match("decide", option="keep", words="keep")))
    assert M.match("later friday", options=opts, state="item", question=False, today=D, now=now) == \
        M.Match("decide", option="later", day="friday", words="later friday")
    assert M.match("next", options=opts, state="item", question=False, today=D, now=now) == M.Match("move", move="next", words="next")
    assert M.match("yes", options=opts, state="item", question=True, today=D, now=now) == M.Match("yes", words="yes")
    assert M.match("undo", options=opts, state="item", question=False, today=D, now=now) == M.Match("undo", words="undo")
    for t in _review_phrases():
        for st in STATES:
            assert M.match(t, options=opts, state=st, question=False, today=D, now=now) is None, (t, st)
    old = _at_base("factotum/aloud/match.py", "factotum.aloud._match_before_plan_fast", "factotum.aloud",
                   "Review's own tables and answers as at the base")
    for name in ("COMMANDS", "SYNONYMS", "PHRASES", "TEMPLATE_WORDS", "FIXED", "YES", "NO"):
        assert getattr(old, name) == getattr(M, name), name
    lines = _script_lines()
    assert len(lines) > 20 and "keep" in lines and "later friday" in lines
    for opts in OPTION_SETS.values():
        for state in STATES:
            for q in (False, True):
                for t in lines + _review_phrases():
                    a = old.match(t, options=opts, state=state, question=q, today=D, now=now)
                    b = M.match(t, options=opts, state=state, question=q, today=D, now=now)
                    assert _plain(a) == _plain(b), (t, state, q)


def test_nothing_that_meant_something_else_is_taken_as_a_plan(projects):
    """Assist mode, BASE's matcher beside today's: every phrase that is not one of the new forms answers as it did; the new
    forms answered None at BASE (nothing meant them before); the planned views (Task 1, after BASE) are pinned literally above."""
    import datetime as _dt
    now = _dt.datetime(2026, 11, 18, 10, 0)
    st = assist(projects, lst=dict(LIST3, view="due", takes_window=True))
    # the literal results, without git: what these phrases meant before, they still mean
    assert mi("move it to friday", st) == M.Ask("change", "move", day="friday", words="move it to friday")
    assert mi("i meant friday", st) == M.Ask("change", "meant", day="friday", words="i meant friday")
    assert mi("later friday", st) == M.Ask("change", "later", day="friday", words="later friday")
    assert mi("drop the second one", st) == M.Ask("change", "drop", nth=2, words="drop the second one")
    assert mi("the second one", st) == M.Ask("ref", "nth", nth=2, words="the second one")
    for t, lead in (("add a task plan the party for friday", "add a task"), ("remind me to plan it for friday at nine", "remind me to")):
        assert (mi(t, st).kind, mi(t, st).what) == ("capture", lead), t
    for t, said in (("note that plan it for friday", "plan it for friday"), ("note that the plan changed", "the plan changed")):
        assert (mi(t, st).what, mi(t, st).said) == ("note", said), t
    for t in NOT_TAKEN + ("and plan it for friday", "and clear the plan", "clear the plan for me", "plan it for friday please now"):
        assert mi(t, st) is None, t
    old = _at_base("factotum/aloud/match.py", "factotum.aloud._match_before_plan_fast2", "factotum.aloud",
                   "the Assist-mode phrases that meant something else, answered as at the base")
    texts = list(NOT_TAKEN) + ["add a task plan the party for friday", "remind me to plan it for friday at nine",
                               "note that plan it for friday", "and plan it for friday", "and clear the plan", "move it to friday",
                               "i meant friday", "later friday", "drop the second one", "pin the second one", "the second one",
                               "note that the plan changed", "clear the plan for me", "plan it for friday please now"]
    texts += [w for w in _script_lines()]
    for t in texts:
        if "planned" in M.normalise(t):
            continue
        assert _plain(old.match_in(t, st, today=old_today(), now=now)) == _plain(mi(t, st)), t
    for p in NEW_ROWS:
        assert old.match_in(_fill(p), st, today=old_today(), now=now) is None, p


def old_today():
    from test_assist_match import TODAY
    return TODAY


def test_two_slots_only_for_the_plan_compounds():
    two = []
    for table in (M.CHANGES, M.VIEW_ASKS, M.REFERENCES, M.STATS_ASKS, M.STATS_FOLLOW):
        two += [p for p in table if len(re.findall(r"<[a-z]+>", p)) == 2]
        assert all(len(re.findall(r"<[a-z]+>", p)) <= 2 for p in table)
    assert sorted(two) == ["plan the <nth> for <day>", "plan the <nth> one for <day>"]
    with pytest.raises(ValueError):
        M._fit("<nth> <day> <nth>", "second friday second", None, old_today(), None)
    # the split is tried at each "for", left to right, until both halves are a slot's value
    assert M._fit("plan the <nth> for <day>", "plan the second for friday", None, old_today(), None) == {"nth": 2, "day": "friday"}
    assert M._fit("plan the <nth> for <day>", "plan the second for the lab", None, old_today(), None) is None
    assert M._fit("plan the <nth> for <day>", "plan the second one for friday", None, old_today(), None) is None
    assert M._fit("plan the <nth> one for <day>", "plan the second one for the first of december", None, old_today(), None) == \
        {"nth": 2, "day": "the first of december"}
    assert M._fit("plan the <nth> for <day>", "plan the  second for friday", None, old_today(), None) is None
    assert M._fit("plan the <nth> for <day>", "plan the second for ", None, old_today(), None) is None


# --- the turn: staged, read back, undone, applied -----------------------------------------------------------------------

def _rows(s):
    return {k: (e, mm) for k, e, mm in s.entries()}


def test_plan_it_is_staged_and_read_back_and_undone(s, db, cfg):
    lst, key = _list_on(s, db, TID)
    out = s.say("plan it for friday")
    assert out.reply == [f"Staged for {NAMES[TID]}: planned for Friday, November twentieth."]
    rows = _rows(s)
    assert list(rows) == [f"{TID}:plan"]
    e, meta = rows[f"{TID}:plan"]
    assert e == RM.plan_entry(TID, FRI) and meta["origin"] == "said" and meta.get("decides") is None
    assert f"{TID}:due" not in rows and str(TID) not in rows
    assert _changed_of(db, cfg, lst, key) is False
    assert out.turn["how"] == "matched" and out.turn["what"] == "plan"
    out = s.say("undo")
    assert out.reply == [f"Taken back for {NAMES[TID]}: planned for Friday, November twentieth."]
    assert s.entries() == []


def test_clear_the_plan(s, db, cfg):
    _list_on(s, db, TID)
    out = s.say("clear the plan")                           # no plan: nothing to clear
    assert out.reply == ["That's how it is already. Nothing was staged."] and s.entries() == []
    s.say("plan it for friday")
    out = s.say("apply")
    out = s.say("yes", showing=out.question["seq"])
    assert out.applied is not None and s.read(plans.of) == {TID: FRI}
    out = s.say("plan it for friday")                       # the plan it has: nothing staged
    assert out.reply == ["That's how it is already. Nothing was staged."] and s.entries() == []
    s.say("plan it for monday")
    assert f"{TID}:plan" in _rows(s)
    out = s.say("plan it for friday")                       # back to the plan it has: the staged row is taken out, and said so
    assert out.reply == [f"Taken back for {NAMES[TID]}: its plan left as it was."] and s.entries() == []
    out = s.say("clear its plan")
    assert out.reply == [f"Staged for {NAMES[TID]}: its plan cleared."]
    assert _rows(s)[f"{TID}:plan"][0] == RM.plan_entry(TID, None)
    out = s.say("i meant tuesday")                          # a clear is a plan's act too: "I meant" plans, never a due date
    assert out.reply == [f"Staged for {NAMES[TID]}: planned for Tuesday, November twenty-fourth."]
    assert _rows(s)[f"{TID}:plan"][0] == RM.plan_entry(TID, "2026-11-24") and f"{TID}:due" not in _rows(s)


def test_an_unheard_focus_or_a_compound_asks_first(s, db, cfg):
    s.say("what's overdue", by="voice")
    cur = s.cur()
    assert cur["heard"] is False
    tid = cur["task_id"]
    out = s.say("plan it for friday", by="voice")
    line = views.say_task(connect(db), cfg, tid, today=D)["say"]
    assert out.reply == [line, "Plan it for Friday, November twentieth? Yes or no."] and s.entries() == []
    q = s.question()
    assert q["args"]["assist"]["what"] == "plan" and q["args"]["assist"]["day"] == FRI
    out = s.say("yes", by="voice", showing=q["seq"])
    assert out.reply == [f"Staged for {NAMES[tid]}: planned for Friday, November twentieth."]
    assert [k for k, _, _ in s.entries()] == [f"{tid}:plan"]
    # a compound: the focus moves to the second, its line is read and the plan asked, bound to the new focus
    s2 = Sess(db, cfg)
    s2.say("what's overdue")
    out = s2.say("plan the second one for friday")
    cur2 = s2.cur()
    line2 = views.say_task(connect(db), cfg, cur2["task_id"], today=D)["say"]
    assert out.reply == [line2, "Plan it for Friday, November twentieth? Yes or no."]
    q = s2.question()
    assert q["focus"] == cur2["token"] and q["args"]["assist"]["what"] == "plan"
    before = s2.entries()
    out = s2.say("yes", showing=q["seq"])
    assert out.reply == [f"Staged for {NAMES[cur2['task_id']]}: planned for Friday, November twentieth."]
    assert len(s2.entries()) == len(before) + 1 and f"{cur2['task_id']}:plan" in _rows(s2)


def test_clear_the_plan_on_an_unheard_focus_asks_in_its_words(s, db, cfg):
    s.say("what's overdue", by="voice")
    tid = s.cur()["task_id"]
    out = s.say("clear the plan", by="voice")
    assert out.reply[-1] == "Clear its plan? Yes or no." and s.entries() == []
    out = s.say("no", by="voice", showing=s.question()["seq"])
    assert out.reply == ["Left as it is."] and s.entries() == [] and tid


def test_i_meant_after_a_plan_corrects_the_plan_and_never_the_due(s, db, cfg):
    _list_on(s, db, TID)
    s.say("plan it for friday")
    out = s.say("i meant thursday")
    assert out.reply == [f"Staged for {NAMES[TID]}: planned for Thursday, November twenty-sixth."]
    assert out.turn["what"] == "plan"
    rows = _rows(s)
    assert rows[f"{TID}:plan"][0] == RM.plan_entry(TID, "2026-11-26") and f"{TID}:due" not in rows
    out = s.say("i meant today")                            # still the plan: the newest act is a plan again
    assert out.reply == [f"Staged for {NAMES[TID]}: planned for Thursday, November nineteenth."] and f"{TID}:due" not in _rows(s)
    # after a move, "I meant" still moves the due date
    _list_on(s, db, 5)
    s.say("move it to tuesday")
    out = s.say("i meant wednesday")
    rows = _rows(s)
    assert rows["5:due"][0]["fields"]["due"] == "2026-11-25" and "5:plan" not in rows
    assert out.reply[0].startswith(f"Staged for {NAMES[5]}: due Wednesday")
    # after a Later, as it did before: a due date
    _list_on(s, db, 2)
    s.say("later friday")
    s.say("i meant monday")
    rows = _rows(s)
    assert rows["2:due"][0]["fields"]["due"] == "2026-11-23" and "2:plan" not in rows
    # after a plan on ANOTHER task, "I meant" on this one is its due
    _list_on(s, db, TID)
    s.say("plan it for friday")
    _list_on(s, db, 5)
    s.say("i meant saturday")
    assert _rows(s)["5:due"][0]["fields"]["due"] == "2026-11-21" and "5:plan" not in _rows(s)


# --- fix round: "I meant" only while the plan is the newest thing on the tray; a barred task refused before the question;
# a staged plan taken back said so -------------------------------------------------------------------------------------

def _page_due(db, tid, day):
    """A due date staged by a tap on the screen (origin page), under the editor's key."""
    c = connect(db)
    begin_write(c)
    tray.write(c, [{"put": f"{tid}:due", "entry": {"task_id": tid, "op": "set", "fields": {"due": day}, "label": "due"}}], "page")
    c.commit()
    c.close()


def test_i_meant_after_another_origins_tray_write_moves_the_due_as_before(s, db, cfg, tmp_path):
    from test_mcp_assist import call, claude, ctx_of, end_claude
    lst, key = _list_on(s, db, TID)
    s.say("plan it for friday")
    _page_due(db, TID, "2026-11-23")                        # the owner taps a due date on the screen
    out = s.say("i meant tuesday")
    rows = _rows(s)
    assert out.turn["what"] == "meant" and rows[f"{TID}:due"][0]["fields"]["due"] == "2026-11-24"
    assert rows[f"{TID}:plan"][0] == RM.plan_entry(TID, FRI)                 # the plan stays as staged
    # the model's edit tool: "make it due next Monday" through Claude, then "I meant Tuesday" is the due, as at the base
    s.say("plan it for monday")
    claude(s)
    err, res, _ = call(ctx_of(s, tmp_path), "focus_edit", {"ref": key, "changes": {"due": "next monday"}})
    assert not err and res["status"] == "staged", res
    end_claude(s)
    out = s.say("i meant wednesday")
    rows = _rows(s)
    assert out.turn["what"] == "meant" and rows[f"{TID}:due"][0]["fields"]["due"] == "2026-11-25"
    assert rows[f"{TID}:plan"][0] == RM.plan_entry(TID, "2026-11-23")


def test_i_meant_right_after_a_plan_or_after_turns_that_stage_nothing_corrects_the_plan(s, db, cfg):
    _list_on(s, db, TID)
    s.say("plan it for friday")
    assert s.say("i meant tuesday").reply == [f"Staged for {NAMES[TID]}: planned for Tuesday, November twenty-fourth."]
    # two turns that stage nothing (a view ask, a list and a place back on the task): the tray's revision is the plan's still,
    # so by the revision rule "I meant" is still the plan's correction
    rev = s.read(tray.rev)
    s.say("what's planned today")
    _list_on(s, db, TID)
    assert s.read(tray.rev) == rev
    out = s.say("i meant wednesday")
    assert out.reply == [f"Staged for {NAMES[TID]}: planned for Wednesday, November twenty-fifth."] and f"{TID}:due" not in _rows(s)


def _stage_close(db, tid, op):
    c = connect(db)
    begin_write(c)
    tray.write(c, [{"put": str(tid), "entry": {"task_id": tid, "op": op, "fields": {}, "label": op}}], "page")
    c.commit()
    c.close()


CANT = "That plan can't be staged."


def test_a_barred_task_is_refused_in_place_of_the_question(s, db, cfg):
    s.say("what's overdue", by="voice")
    tid = s.cur()["task_id"]
    _stage_close(db, tid, "done")
    out = s.say("plan it for friday", by="voice")           # an unheard focus: refused, never asked
    assert out.reply == [CANT] and s.question() is None and f"{tid}:plan" not in _rows(s)
    assert s.say("clear the plan", by="voice").reply == [CANT] and s.question() is None
    # a compound: the focus moves to the second, as keep's does, and the refusal is said in place of the question
    s2 = Sess(db, cfg)
    keys = s2.say("what's overdue").list["keys_said"]
    t2 = int(keys[1][2:])
    _stage_close(db, t2, "drop")
    out = s2.say("plan the second one for friday")
    assert out.reply == [CANT] and s2.question() is None and s2.cur()["task_id"] == t2 and f"{t2}:plan" not in _rows(s2)
    # a merge staged of the first (not the task staged done above): the same
    t3 = int(keys[0][2:])
    assert t3 not in (tid, t2)
    c = connect(db)
    begin_write(c)
    tray.write(c, [{"put": f"{t3}:merge", "entry": {"task_id": t3, "op": "merge", "fields": {"into": 5}, "label": "merged"}}], "page")
    c.commit()
    c.close()
    assert s2.say("plan the first one for friday").reply == [CANT] and s2.question() is None


def test_asked_first_then_barred_the_yes_stages_no_plan(s, db, cfg, monkeypatch):
    # the other order: the plan asked, then a close staged elsewhere: the yes is bound to the tray's revision and lapses
    s.say("what's overdue", by="voice")
    tid = s.cur()["task_id"]
    s.say("plan it for friday", by="voice")
    q = s.question()
    assert q is not None
    _stage_close(db, tid, "done")
    out = s.say("yes", by="voice", showing=q["seq"])
    assert out.reply == [A.SAID["lapsed"]] and f"{tid}:plan" not in _rows(s)
    # and the write's own check is the last word: with the check before the question taken away, still refused in the write
    real, calls = A._plan_barred, []
    monkeypatch.setattr(A, "_plan_barred", lambda conn, t: (calls.append(t), False if len(calls) == 1 else real(conn, t))[1])
    _list_on(s, db, TID)
    _stage_close(db, TID, "drop")
    out = s.say("plan it for friday")
    assert out.reply == [CANT] and len(calls) == 2 and f"{TID}:plan" not in _rows(s)


def test_a_staged_plan_taken_back_is_said_so_and_undo_has_nothing_left(s, db, cfg):
    _list_on(s, db, TID)
    s.say("plan it for monday")
    out = s.say("clear the plan")                           # no live plan, a staged one: the staged row is taken back
    assert out.reply == [f"Taken back for {NAMES[TID]}: its plan left as it was."] and f"{TID}:plan" not in _rows(s)
    la = __import__("json").loads(s.row()["last_act_json"])
    assert la["keys"] == [] and la["plan"] is True and la["rev"] == s.read(tray.rev) and la["what"] == ""
    assert s.say("undo").reply == [A.SAID["nothing_to_undo"]] and s.entries() == []
    assert s.row()["last_act_json"] is None
    # right after a take-back, "I meant" is still the plan's correction (the tray's newest write is that take-back)
    s.say("plan it for monday")
    s.say("clear its plan")
    out = s.say("i meant tuesday")
    assert out.reply == [f"Staged for {NAMES[TID]}: planned for Tuesday, November twenty-fourth."] and f"{TID}:due" not in _rows(s)
    out = s.say("where were we")
    assert len(out.reply) == 2                              # the line, and the last thing staged (the plan)


# --- the stage's fix pass: "I meant" after a plan the model's edit tool staged; the page's plan; a session that never planned

def _model_edit(s, key, tmp_path, changes):
    """A sentence handed to the model, which calls the real `focus_edit` on the focus (no `claude` runs), then the turn ends."""
    from test_mcp_assist import call, claude, ctx_of, end_claude
    claude(s)
    err, res, _ = call(ctx_of(s, tmp_path), "focus_edit", {"ref": key, "changes": changes})
    end_claude(s)
    assert not err and res["status"] == "staged", res
    return res["said"]


def test_i_meant_after_a_plan_the_models_edit_tool_staged_corrects_the_plan(s, db, cfg, tmp_path):
    lst, key = _list_on(s, db, TID)
    # "I'll work on it Thursday", read by Claude: the plan staged by the edit tool, origin assistant, the session's act untouched
    assert _model_edit(s, key, tmp_path, {"plan": "thursday"}) == "Staged: planned for Thursday, November twenty-sixth."
    assert _rows(s)[f"{TID}:plan"][1]["origin"] == "assistant" and s.row()["last_act_json"] is None
    out = s.say("i meant friday")
    assert out.reply == [f"Staged for {NAMES[TID]}: planned for Friday, November twentieth."]
    assert out.turn["what"] == "plan"
    rows = _rows(s)
    assert list(rows) == [f"{TID}:plan"] and f"{TID}:due" not in rows
    assert rows[f"{TID}:plan"][0] == RM.plan_entry(TID, FRI) and rows[f"{TID}:plan"][1]["origin"] == "said"
    assert _changed_of(db, cfg, lst, key) is False
    # the correction is the session's own plan act now: "I meant" again corrects it again
    out = s.say("i meant monday")
    assert out.reply == [f"Staged for {NAMES[TID]}: planned for Monday, November twenty-third."] and f"{TID}:due" not in _rows(s)
    # the model's plan, then a list said again (a new walk of this session) with the task back in focus: as after the fast
    # path's own plan (turns that stage nothing), the plan is still the tray's newest write and this session's, so "I meant" plans
    _model_edit(s, key, tmp_path, {"plan": "thursday"})
    lst2, key2 = _list_on(s, db, TID)
    assert lst2 != lst and key2 == key
    out = s.say("i meant friday")
    assert out.reply == [f"Staged for {NAMES[TID]}: planned for Friday, November twentieth."] and f"{TID}:due" not in _rows(s)


def test_i_meant_after_the_models_plan_keeps_the_plans_own_day_checks(s, db, cfg, tmp_path, monkeypatch):
    _, key = _list_on(s, db, TID)
    _model_edit(s, key, tmp_path, {"plan": "thursday"})
    before = s.entries()
    monkeypatch.setattr(dates, "resolve_spoken", lambda text, today: today - timedelta(days=1))
    out = s.say("i meant friday")
    assert out.reply == ["A plan is for today or a later day."] == [plans.PAST] and s.entries() == before
    monkeypatch.setattr(dates, "resolve_spoken", lambda text, today: today + timedelta(days=367))
    out = s.say("i meant friday")
    assert out.reply == ["A plan is at most a year ahead."] == [plans.FAR] and s.entries() == before


def test_i_meant_after_the_model_staged_a_due_after_its_plan_corrects_the_due(s, db, cfg, tmp_path):
    _, key = _list_on(s, db, TID)
    _model_edit(s, key, tmp_path, {"plan": "thursday"})
    assert _model_edit(s, key, tmp_path, {"due": "next monday"}) == "Staged: due Monday, November twenty-third."
    out = s.say("i meant tuesday")                          # the plan row is no longer the tray's newest write: the due, as before
    assert out.turn["what"] == "meant"
    assert out.reply == [f"Staged for {NAMES[TID]}: due Tuesday, November twenty-fourth."]
    rows = _rows(s)
    assert rows[f"{TID}:due"][0]["fields"]["due"] == "2026-11-24"
    assert rows[f"{TID}:plan"][0] == RM.plan_entry(TID, "2026-11-26")      # the model's plan stays as staged
    # one call with both: the due is written after the plan in the same call, so it is the newest and "I meant" is the due
    _, key5 = _list_on(s, db, 5)
    assert _model_edit(s, key5, tmp_path, {"plan": "thursday", "due": "friday"}) == \
        "Staged: due Friday, November twentieth, planned for Thursday, November twenty-sixth."
    assert [k for k, _, m in s.entries() if m["rev"] == s.read(tray.rev)] == ["5:due"]
    out = s.say("i meant wednesday")
    assert out.turn["what"] == "meant" and out.reply == [f"Staged for {NAMES[5]}: due Wednesday, November twenty-fifth."]
    assert _rows(s)["5:due"][0]["fields"]["due"] == "2026-11-25" and _rows(s)["5:plan"][0] == RM.plan_entry(5, "2026-11-26")


def test_i_meant_after_a_plan_the_page_staged_moves_the_due(s, db, cfg):
    """Pinned as chosen: a plan the page staged, even as the tray's newest write, is not a day the owner just gave by voice in
    this session (no walk of this session holds it as its own doing), so "I meant" is the due date, as at the base."""
    _list_on(s, db, TID)
    c = connect(db)
    begin_write(c)
    tray.write(c, [{"put": f"{TID}:plan", "entry": RM.plan_entry(TID, "2026-11-26")}], "page")
    c.commit()
    c.close()
    assert [m["rev"] for k, _, m in s.entries() if k == f"{TID}:plan"] == [s.read(tray.rev)]   # the newest write on the tray
    out = s.say("i meant friday")
    assert out.turn["what"] == "meant" and out.reply == [f"Staged for {NAMES[TID]}: due Friday, November twentieth."]
    rows = _rows(s)
    assert rows[f"{TID}:due"][0]["fields"]["due"] == FRI and rows[f"{TID}:plan"][0] == RM.plan_entry(TID, "2026-11-26")


def test_i_meant_after_a_plan_an_earlier_session_staged_moves_the_due(s, db, cfg):
    """The same for a plan an earlier session staged by its own fast path: a new session (it takes the old one over), on that
    task, says "I meant": its own walks hold no such row, so the due date, as at the base."""
    _list_on(s, db, 5)
    assert s.say("plan it for thursday").reply == [f"Staged for {NAMES[5]}: planned for Thursday, November twenty-sixth."]
    s2 = Sess(db, cfg)
    _list_on(s2, db, 5)
    assert [m["rev"] for k, _, m in s2.entries() if k == "5:plan"] == [s2.read(tray.rev)]
    out = s2.say("i meant friday")
    assert out.turn["what"] == "meant" and out.reply == [f"Staged for {NAMES[5]}: due Friday, November twentieth."]
    assert _rows(s2)["5:due"][0]["fields"]["due"] == FRI and _rows(s2)["5:plan"][0] == RM.plan_entry(5, "2026-11-26")


def test_i_meant_in_a_session_that_never_planned_is_the_due_as_at_the_base(s, db, cfg):
    _list_on(s, db, TID)
    out = s.say("i meant friday")
    assert out.turn["what"] == "meant" and out.reply == [f"Staged for {NAMES[TID]}: due Friday, November twentieth."]
    assert list(_rows(s)) == [f"{TID}:due"] and _rows(s)[f"{TID}:due"][0]["fields"]["due"] == FRI
    s.say("move it to tuesday")
    out = s.say("i meant wednesday")
    assert out.turn["what"] == "meant" and out.reply == [f"Staged for {NAMES[TID]}: due Wednesday, November twenty-fifth."]
    assert list(_rows(s)) == [f"{TID}:due"] and _rows(s)[f"{TID}:due"][0]["fields"]["due"] == "2026-11-25"


def test_a_past_or_far_day_is_refused_in_the_plans_own_words(s, db, cfg, monkeypatch):
    _list_on(s, db, TID)
    before = s.entries()
    monkeypatch.setattr(dates, "resolve_spoken", lambda text, today: today - timedelta(days=1))
    out = s.say("plan it for friday")
    assert out.reply == ["A plan is for today or a later day."] == [plans.PAST] and s.entries() == before
    monkeypatch.setattr(dates, "resolve_spoken", lambda text, today: today + timedelta(days=367))
    out = s.say("plan it for friday")
    assert out.reply == ["A plan is at most a year ahead."] == [plans.FAR] and s.entries() == before
    out = s.say("plan the second one for friday")           # a compound is refused before the focus moves
    assert out.reply == [plans.FAR] and s.entries() == before and s.question() is None
    monkeypatch.setattr(dates, "resolve_spoken", lambda text, today: today + timedelta(days=366))
    out = s.say("plan it for friday")                       # the last day a plan may be
    assert out.reply[0].startswith(f"Staged for {NAMES[TID]}: planned for ")


def test_an_assist_apply_writes_it_and_historys_undo_takes_it_back(s, db, cfg):
    _list_on(s, db, TID)
    s.say("plan it for friday")
    out = s.say("apply")
    assert out.question is not None
    out = s.say("yes", showing=out.question["seq"])
    assert out.applied is not None and s.read(plans.of) == {TID: FRI} and s.entries() == []
    c = connect(db)
    batches.undo(c, out.applied["batch_id"])
    c.commit()
    c.close()
    assert s.read(plans.of) == {}


def test_a_closed_focus_is_not_planned(s, db, cfg):
    _list_on(s, db, TID)
    c = connect(db)
    c.execute("UPDATE tasks SET status = 'done' WHERE id = ?", (TID,))
    c.commit()
    c.close()
    out = s.say("plan it for friday")
    assert out.reply == [A.SAID["not_open"]] and s.entries() == []


def test_a_task_staged_closed_or_merged_away_takes_no_plan_in_task_2s_words(s, db, cfg):
    _list_on(s, db, TID)
    s.say("mark it done")
    keys = [k for k, _, _ in s.entries()]
    out = s.say("plan it for friday")
    assert out.reply == ["That plan can't be staged."] == [RM.SAID["cant_field"].format(field=RM.FIELD_SAID["plan"])]
    assert [k for k, _, _ in s.entries()] == keys
    s.say("keep it")                                        # the close taken back: now it may
    assert s.say("plan it for friday").reply[0].startswith("Staged for")
    s.say("undo")
    c = connect(db)
    begin_write(c)
    tray.write(c, [{"put": f"{TID}:merge", "entry": {"task_id": TID, "op": "merge", "fields": {"into": 5}, "label": "merged"}}], "page")
    c.commit()
    c.close()
    out = s.say("plan it for friday")
    assert out.reply == ["That plan can't be staged."] and f"{TID}:plan" not in _rows(s)


# --- the guide and the words -----------------------------------------------------------------------------------------

def test_the_guide_lists_the_plan_phrases(cfg):
    import datetime as _dt
    by_say = {e.say: e for e in G.ENTRIES}
    for say, does, what in (("plan it for Friday", "d_c_plan", ("change", "plan")), ("clear the plan", "d_c_clear_plan", ("change", "clear_plan")),
                            ("plan the second one for Friday", "d_c_nth_plan", ("change", "plan")),
                            ("what's planned this week", "d_planned", ("view", "view")), ("what's planned", "d_planned_today", ("view", "view"))):
        e = by_say[say]
        assert e.does_key == does and e.expect == what, e
        got = M.match_in(say, G.state_for(e.state, cfg), today=old_today(), now=_dt.datetime(2026, 11, 18, 10, 0))
        assert got is not None and (got.kind, got.what) == what, (say, got)
    assert G.NOT_LISTED["CHANGES:plan that for <day>"] == "the same as plan it for a day"
    assert G.NOT_LISTED["CHANGES:plan the <nth> for <day>"] == "the same as plan the second one, without one"
    assert G.NOT_LISTED["CHANGES:clear its plan"] == "the same as clear the plan"
    model = [x for x in G.MODEL_ENTRIES if x.does_key == "d_m_plan"]
    assert model == [G.ModelEntry("ask", "I'll work on this one on Thursday", "d_m_plan", "sentences")]
    for name in G._states(cfg):
        assert M.match_in(model[0].say, G.state_for(name, cfg), today=old_today(), now=_dt.datetime(2026, 11, 18, 10, 0)) is None, name


def test_the_guides_other_entries_are_as_at_the_base(cfg):
    """`_fill` now fills every slot: every entry BASE's guide built is built the same, and the only new ones are the three
    plan changes and Task 1's two planned views."""
    # the literal results, without git: `_fill` of a pattern with no slot or one, as the guide showed it before
    for p, kw, want in (("whats overdue", {}, "what's overdue"), ("whats due <window>", {}, "what's due this week"),
                        ("whats on <window>", {"window": "tomorrow"}, "what's on tomorrow"), ("ive got <minutes>", {}, "I've got ten minutes"),
                        ("<project> tasks", {"project": "{project}"}, "{project} tasks"), ("for <project>", {"project": "{project}"}, "for {project}"),
                        ("go through the <project> ones", {"project": "{project}"}, "go through the {project} ones"),
                        ("the <nth> one", {}, "the second one"), ("what about <window>", {"window": "next week"}, "what about next week"),
                        ("move it to <day>", {}, "move it to Friday"), ("i meant <day>", {}, "I meant Friday"),
                        ("remind me <remind>", {}, "remind me tomorrow at nine"), ("note that <rest>", {}, "note that the venue changed"),
                        ("mark the <nth> one done", {}, "mark the second one done"), ("how was <span>", {}, "how was last month"),
                        ("plan the <nth> one for <day>", {}, "plan the second one for Friday")):
        assert G._fill(p, **kw) == want, p
    by_say = {e.say: e.does_key for e in G.ENTRIES}
    for say, does in (("move it to Friday", "d_c_move"), ("drop the second one", "d_c_nth_drop"), ("what's due this week", "d_due"),
                      ("what's on tomorrow", "d_due"), ("I meant Friday", "d_c_meant"), ("mark it done", "d_c_done")):
        assert by_say[say] == does, say
    old = _at_base("factotum/aloud/guide.py", "factotum.aloud._guide_before_plan_fast", "factotum.aloud",
                   "the guide's other entries and _fill as at the base")
    was = {(e.group, e.say, e.does_key, e.state, e.expect, e.src) for e in old.ENTRIES}
    now = {(e.group, e.say, e.does_key, e.state, e.expect, e.src) for e in G.ENTRIES}
    assert was <= now
    # moved on purpose (calendar edit and Talk, 2026-11-28): the three screen-word entries (tests/test_screen_voice.py) are new too
    # moved on purpose (the suggested link's question, 2026-11-29, design 6.6): the link card's three entries are new too
    assert sorted(x[1] for x in now - was) == sorted(["plan it for Friday", "clear the plan", "plan the second one for Friday",
                                                      "what's planned", "what's planned this week",
                                                      "plan it for this day", "what's due this day", "what's planned on screen",
                                                      "link it", "not related", "the other is a step of this one",
                                                      "what's on this day"])     # and Task V2's view `day`, moved on purpose too
    for p in list(M.VIEW_ASKS) + list(M.REFERENCES) + [p for p in M.CHANGES if p not in NEW_ROWS] + list(M.STATS_ASKS):
        if len(re.findall(r"<[a-z]+>", p)) <= 1:
            assert G._fill(p, project="{project}") == old._fill(p, project="{project}"), p


def test_the_new_sentences_pass_the_checks():
    day = RM.day_said(FRI, D)
    assert day == "Friday, November twentieth"
    assert {k: A.SAID[k] for k in SAID_NEW} == {"q_plan": "plan it for {day}", "q_clear_plan": "clear its plan",
                                               "s_plan": "planned for {day}", "s_clear_plan": "its plan cleared"}
    assert A.SAID["s_plan"] == RM.EDIT_WORDS["plan"] and A.SAID["s_clear_plan"] == RM.EDIT_WORDS["no_plan"]   # one plan, said one way
    assert A.SAID["s_plan"].format(day=day) == RM._plan_words(FRI, D)
    texts = [A.SAID[k].format(day=day) for k in SAID_NEW]
    texts += [A.SAID["staged"].format(name="Draft the consent form", what=A.SAID[k].format(day=day)) for k in ("s_plan", "s_clear_plan")]
    texts += [A.SAID["ask_change"].format(q=spoken._cap(A.SAID[k].format(day=day))) for k in ("q_plan", "q_clear_plan")]
    texts += [G.WORDS[k] for k in GUIDE_NEW] + [plans.PAST, plans.FAR] + [x.say for x in G.MODEL_ENTRIES if x.does_key == "d_m_plan"]
    assert G.WORDS["d_c_plan"] == "Stages the day you mean to work on it. It is never a due date."
    assert G.WORDS["d_c_clear_plan"] == "Takes its planned day away."
    assert G.WORDS["d_c_nth_plan"] == "Plans that one of the list for that day. It asks first."
    assert G.WORDS["d_m_plan"] == "Claude stages the day you mean to work on it, also while Review aloud reads."
    for t in texts:
        assert not spoken.FORBIDDEN.search(t), t
        assert not re.search(r"\b(?:overdue|slipped|late|missed|blocked|dependency)\b", t, re.I), t
        assert RM.speakable(t) == t, t
    assert set(SAID_NEW) <= set(A.SAID) and {"plan", "clear_plan"} <= set(CF.CHANGES)
    for how in (None, "view", "named", "model", "choice"):
        assert CF.needs_ask("plan", how, True, False) is None and CF.needs_ask("clear_plan", how, True, True) is None
        assert CF.needs_ask("plan", how, False, False) == "unheard" and CF.needs_ask("plan", how, True, False, compound=True) == "unheard"
