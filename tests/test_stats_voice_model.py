"""Task stats 1v, Task 4: stats by voice through the model. The aloud-only tool `assistant_stats` by which the voice assistant's
model says only WHAT is asked (a figure and the owner's own words) and is handed back ids and configured names, never a number;
after it the SERVER says Factotum's own sentences (`stats_voice.answer`); a model sentence that holds a number in such a turn is
never said (the numbers hold); a Review-mode stats turn is recorded in the session's thread only and ends with the item's
question; the prompt's four lines and the Assist message's `stats` key. Stand-in model events as tests/test_assist_assistant.py
plays them (tests/aloud_fakes.py's FakeClaude); no `claude` runs. Projects are made up (`PROJECTS`): the no-digit checks of
the tool's answers hold for these names (a configured project name that itself held a digit would carry it, as data)."""
import copy
import json
import re
import time

import pytest

from aloud_fakes import FakeClaude, FakeClips  # noqa: F401
from test_aloud_assistant import done, texts
from test_aloud_turns import _reviews_day  # noqa: F401 — the autouse fixture by name
from test_assist_assistant import ASK, AW, NEW_RULES, NO_TEXT_AFTER_VIEW, _new_lines_only_say_what_they_may, not_said, turn_said
from test_assist_turn import D, Sess, _days, db, world  # noqa: F401 — the autouse fixture and the world by name
from test_mcp_assist import call, claude, ctx_of, end_claude

from factotum import config as C, mcp_server as M, review_mcp as RM, review_pass as P, stats_voice as V
from factotum.aloud import assistant as A, clips as clipmod, focus as F, session as S, turns as T
from factotum.db import connect

PROJECTS = [{"name": "Project A", "heard_as": ["alpha"]}, {"name": "Project B"}, {"name": "Garden Plan"}, {"name": "Garden Shed"}]
FOUR = [
    "Unless the message's `mode` is review_only, for a question about how the owner's work went (what came in, what he finished or "
    "dropped, follow-through, what went past its day, effort, meetings, sources, days to finish, reviews, people, his estimates, what "
    "Claude proposed) call `assistant_stats` with the `figure` and his own words for the span, a comparison and a project: say at most "
    "one sentence before it and nothing after.",
    "After `assistant_stats` answers said, end your turn without writing any text: Factotum says the numbers. When it answers "
    "refused, say in one sentence with no number in it what it could not tell, or ask him which of its `candidates` he meant.",
    "For a question about how his work went never count, add up, or give a share or a percentage yourself, from any tool's answer: "
    "only `assistant_stats` answers it.",
    "When the message's `mode` is review_only, never call `assistant_stats`: say in one sentence that the Stats tab has his statistics.",
]


@pytest.fixture
def pcfg(cfg):
    c = copy.deepcopy(cfg)
    c["taxonomy"]["projects"] = copy.deepcopy(PROJECTS)
    return c


def dump(s):
    """Every table's rows, the session row without `claude_viewed`: what the tool may change is that column and its one row."""
    def go(c):
        out = {}
        for (name,) in c.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name").fetchall():
            cols = [r[1] for r in c.execute(f'PRAGMA table_info("{name}")') if not (name == "aloud_sessions" and r[1] == "claude_viewed")]
            out[name] = sorted(repr(tuple(r)) for r in c.execute(f'SELECT {", ".join(chr(34) + x + chr(34) for x in cols)} FROM "{name}"'))
        return out
    return s.read(go)


def ask_of(cfg, figure, words=None, **kw):
    a, problem = V.resolve(cfg, D, figure, words, **kw)
    assert problem is None, problem
    return a


def stats_step(w, args):
    return {"tool": "assistant_stats", "input": args, "run": lambda: w.tool("assistant_stats", args)}


def aw(s, tmp_path, made):
    w = AW(s, [], tmp_path)
    made.append(w)
    return w


@pytest.fixture
def made():
    out = []
    yield out
    for w in out:
        w.asst.end("test", final=True)
        assert not w.fake.alive(), "a fake process was left running"


# --- the tool -----------------------------------------------------------------------------------------------------------

def test_the_tool_hands_the_model_no_number(db, pcfg, tmp_path, monkeypatch):
    s = Sess(db, pcfg)
    seq = claude(s)
    ctx = ctx_of(s, tmp_path)
    try:
        before = dump(s)
        args = {"figure": "follow_through", "words": {"period": "last month", "project": "Project A"}}
        err, res, text = call(ctx, "assistant_stats", args)
        assert not err and not re.search(r"\d", text), text
        a = ask_of(pcfg, "follow_through", {"period": "last month", "project": "Project A"})
        assert res == {"status": "said", "understood": V.understood(a), "say": M.ASSISTANT_SAID["stats_said"]}
        assert res["understood"] == {"figure": "follow_through", "period": "last_month", "compare": False, "split": "project",
                                     "project": "Project A"}
        after = dump(s)                                          # writes only claude_viewed and one row
        assert {k: v for k, v in after.items() if k != "assistant_stats"} == {k: v for k, v in before.items() if k != "assistant_stats"}
        assert len(after["assistant_stats"]) == len(before["assistant_stats"]) + 1
        assert s.row()["claude_viewed"] == seq
        stored = s.read(lambda c: c.execute("SELECT seq, by, ask_json FROM assistant_stats WHERE session_id = ?", (s.sid,)).fetchall())
        assert [(r[0], r[1]) for r in stored] == [(seq, "model")] and V.from_json(stored[0][2]) == a
        err, res, _ = call(ctx, "assistant_stats", {"figure": "flow"})               # a second call in the turn
        assert err and res == M.ASSISTANT_SAID["one_view"]
        rec = M.ALOUD_RECORDS["assistant_stats"]
        assert (rec.kind, rec.label, rec.others, rec.ids({"status": "said"})) == ("view", "statistics", False, [])
        assert S.read_record(connect(s.db), s.sid) == []         # nothing others wrote was handed: no read recorded
    finally:
        ctx.conn.close()
    end_claude(s)
    claude(s)                                                    # after a view in the same turn: one per turn
    ctx = ctx_of(s, tmp_path)
    try:
        err, res, _ = call(ctx, "assistant_view", {"view": "overdue"})
        assert not err and res["status"] == "listed"
        err, res, _ = call(ctx, "assistant_stats", {"figure": "flow"})
        assert err and res == M.ASSISTANT_SAID["one_view"]
    finally:
        ctx.conn.close()
    end_claude(s)
    claude(s)                                                    # a refusal per problem: it writes nothing, so one turn holds them all
    ctx = ctx_of(s, tmp_path)
    try:
        before = dump(s)
        for args, want in (({"figure": "flow", "words": {"period": "the blue moon"}}, {"problem": "no_period"}),
                           ({"figure": "flow", "words": {"period": "December 2026"}}, {"problem": "future"}),
                           ({"figure": "flow", "words": {"project": "Garden"}}, {"problem": "which_project", "candidates": ["Garden Plan", "Garden Shed"]}),
                           ({"figure": "flow", "words": {"project": "Zebra"}}, {"problem": "no_project"}),
                           ({"figure": "effort", "split": "area"}, {"problem": "split"}),
                           ({"figure": "went_past", "words": {"compare": "before"}}, {"problem": "compare"}),
                           ({"figure": "meetings", "words": {"project": "Project B"}}, {"problem": "project"})):
            err, res, text = call(ctx, "assistant_stats", args)
            assert not err and res == dict({"status": "refused"}, **want) and not re.search(r"\d", text), (args, res)
        for args in ({"figure": "flow", "words": {"project": "task 12"}},             # an id-like word
                     {"figure": "flow", "words": {"person": "Person C"}},             # a key the words do not take
                     {"figure": "flow", "top": 4}, {"figure": "nothing"}, {"figure": "flow", "extra": 1}):
            err, res, _ = call(ctx, "assistant_stats", args)
            assert err and res == M.ASSISTANT_SAID["not_a_stat"], args
        assert V.resolve(pcfg, D, "flow", {"person": "Person C"}) == (None, {"problem": "not_a_stat"})    # the two checks agree
        assert dump(s) == before
        monkeypatch.setattr(F, "seen", lambda *x, **k: (_ for _ in ()).throw(RuntimeError("disk full")))
        err, res, text = call(ctx, "assistant_stats", {"figure": "flow"})             # a failed record hands the model nothing
        assert err and res == M.ASSISTANT_SAID["done_unrecorded"] and "understood" not in text
    finally:
        ctx.conn.close()


def test_who_has_the_tool(db, cfg, pcfg, tmp_path):
    c = connect(db)
    sid = S.start(c, "Desk")[0]["id"]                            # no mode: Review only for its life
    c.commit()
    c.close()
    only = Sess.__new__(Sess)
    only.db, only.cfg, only.seq, only.sid = str(db), pcfg, 0, sid
    assert only.row()["assist_ok"] == 0
    on = copy.deepcopy(pcfg)
    C.set_(on, "assistant.web.enabled", True)
    C.set_(on, "handoff.enabled", True)
    assert M.aloud_names(on, only.row(), connect(db)) == M.ASSISTANT_TOOLS and len(M.ASSISTANT_TOOLS) == 31
    claude(only)
    ctx = ctx_of(only, tmp_path)
    try:
        assert [t["name"] for t in M.dispatch(ctx, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]["tools"]] == list(M.ASSISTANT_TOOLS)
        err, res, _ = call(ctx, "assistant_stats", {"figure": "flow"})
        assert err and res == "assistant_stats is not available in this run"
        t = next(x for x in M.TOOLS if x["name"] == "assistant_stats")
        with pytest.raises(M.ToolError) as e:                    # behind the list, the tool itself refuses a Review-only session
            M._aloud_call(ctx, t, {"figure": "flow"})
        assert str(e.value) == M.ASSISTANT_SAID["review_only"]
    finally:
        ctx.conn.close()
    end_claude(only)
    want = M.ASSISTANT_TOOLS + M.STATS_TOOLS + M.EDIT_TOOLS + M.OUTSIDE_TOOLS + M.HANDOFF_TOOLS   # moved on purpose (calendar edit and Talk, 2026-11-28): + assistant_edit
    for mode in ("review", "assist"):                            # assist_ok 1, in Review mode and in Assist mode
        s = Sess(db, on, mode=mode)
        assert s.row()["assist_ok"] == 1 and s.row()["mode"] == mode
        assert M.aloud_names(on, s.row(), connect(db)) == want and len(want) == 40             # moved on purpose (calendar edit and Talk, 2026-11-28): 38 became 39; (2026-12-11) + assistant_target: 40
        claude(s)
        ctx = ctx_of(s, tmp_path)
        try:
            assert [t["name"] for t in M.dispatch(ctx, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]["tools"]] == list(want)
        finally:
            ctx.conn.close()
        end_claude(s)
    for ctx in (M.Context(connect(db), cfg), M.Context(connect(db), cfg, writer=lambda: connect(db))):    # the connector, the skill
        names = [t["name"] for t in M.dispatch(ctx, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]["tools"]]
        assert "assistant_stats" not in names
        ctx.conn.close()


# --- the server says the numbers ------------------------------------------------------------------------------------------

def test_factotum_says_the_numbers_and_the_model_nothing_after(db, pcfg, tmp_path, made):
    """ADVERSARIAL: the model writes a number after the call; only Factotum's sentences are said."""
    w = aw(Sess(db, pcfg), tmp_path, made)
    w.fake.turns = [[{"delta": "Let me look. "}, stats_step(w, {"figure": "flow"}),
                     {"delta": "That's 82 percent. "}, {"delta": "Mostly coursework this month."}, {"result": {}}],
                    [{"delta": "Fine."}, {"result": {}}]]
    r, out = w.say()
    ans = V.answer(pcfg, D, ask_of(pcfg, "flow"), w.s.db)
    assert ans["say"] and ans["refused"] is None
    assert texts(r) == ["Let me look."] + ans["say"]
    assert [x["part"] for x in r.sentences] == ["model"] + ["server"] * len(ans["say"])
    seq = out.claude["seq"]
    assert turn_said(w.s, seq) == " ".join(["Let me look."] + ans["say"])
    kept = not_said(w.s, seq)
    assert not [x for x in kept if "82" in x or "percent" in x.lower() or "eighty" in x.lower()], kept     # not even as not said
    assert all("82" not in row[1] for row in w.thread())
    assert w.message(0)["stats"] is None                         # the Assist message's `stats`: the session's newest ask
    w.say()
    assert w.message(1)["stats"] == V.understood(ask_of(pcfg, "flow"))


def test_a_number_before_the_call_or_after_a_refusal_is_never_said(db, pcfg, tmp_path, made):
    """ADVERSARIAL: a number the model writes before the call, or after a refusal, is never said; a turn that never calls the
    tool says what it said without the hold, in the same order, at the turn's end."""
    for s in ("That was 14 tasks.", "You hit 82% of them.", "Since the 3rd.", "About forty.", "Most of them.", "All on time.", "A third, half."):
        assert A.STATS_NUMBER_RE.search(s), s
    for s in ("Which one did you mean?", "This one waits on her.", "I can't tell which days this semester covers.", "Often, yes."):
        assert not A.STATS_NUMBER_RE.search(s), s
    assert all(A.holds_number(s) for s in ("Dozens of them.", "Hundreds came in.", "The twentieth was late.")) \
        and not A.holds_number("Which one?")                    # fix round 1: the endings and the new words; "one" stays out
    w = aw(Sess(db, pcfg), tmp_path, made)
    w.fake.turns = [[{"delta": "You finished about forty. "}, stats_step(w, {"figure": "finished"}), {"result": {}}]]
    r, out = w.say()
    ans = V.answer(pcfg, D, ask_of(pcfg, "finished"), w.s.db)
    assert texts(r) == ans["say"] and ans["say"]
    assert not [x for x in not_said(w.s, out.claude["seq"]) if "forty" in x], "on the card"
    w.fake.turns = [[stats_step(w, {"figure": "flow", "words": {"project": "Zebra"}}),
                     {"delta": "I can't tell which days this semester covers. "}, {"delta": "That was 14 tasks."}, {"result": {}}]]
    r, out = w.say()
    assert w.fake.tool_results[-1][1] == json.dumps({"status": "refused", "problem": "no_project"})
    assert texts(r) == ["I can't tell which days this semester covers."]
    assert not [x for x in not_said(w.s, out.claude["seq"]) if "14" in x or "fourteen" in x.lower()]
    w.fake.turns = [[{"delta": "Two tasks wait on her. Ask me"}, {"sleep": 0.8}, {"delta": " about either."}, {"result": {}}]]
    r, out = w.say(wait=False)
    time.sleep(0.4)
    assert r.sentences == []                                     # held to the turn's end
    done(r)
    assert texts(r) == ["Two tasks wait on her.", "Ask me about either."]


def test_a_project_name_or_a_year_is_no_number_and_a_stats_turn_never_ends_silent(db, cfg, tmp_path, made):
    """Fix round 1: a configured project's name with a digit in it, and a year, are not a number of his work, so the model's
    question after a refusal is said; a number beside the name still is one. A statistics turn the tool did not answer `said`
    and in which the model said nothing ends with Factotum's fixed sentence, once; in Review mode the item's question follows."""
    ccfg = copy.deepcopy(cfg)
    ccfg["taxonomy"]["projects"] = [{"name": "CS 576"}, {"name": "CS 596"}]         # made up, with digits as real names have
    w = aw(Sess(db, ccfg), tmp_path, made)
    cs = {"figure": "flow", "words": {"period": "this month", "project": "CS"}}
    w.fake.turns = [[stats_step(w, cs), {"delta": "Did you mean CS 576 or CS 596?"}, {"result": {}}]]
    r, _ = w.say()
    assert json.loads(w.fake.tool_results[-1][1]) == {"status": "refused", "problem": "which_project", "candidates": ["CS 576", "CS 596"]}
    assert texts(r) == ["Did you mean CS 576 or CS 596?"]
    w.fake.turns = [[stats_step(w, cs), {"delta": "CS 576 had 14 late."}, {"result": {}}]]
    r, _ = w.say()
    assert texts(r) == [A.SAID["stats_none"]]                    # the number beside the name is dropped; never silence
    w.fake.turns = [[stats_step(w, {"figure": "flow", "words": {"period": "December 2026"}}), {"delta": "December 2026 has not come yet."},
                     {"result": {}}]]
    r, _ = w.say()
    assert json.loads(w.fake.tool_results[-1][1])["problem"] == "future" and texts(r) == ["December 2026 has not come yet."]
    w.fake.turns = [[stats_step(w, {"figure": "flow", "words": {"project": "Zebra"}}), {"delta": "That was 14 tasks."}, {"result": {}}]]
    r, _ = w.say()
    assert texts(r) == [A.SAID["stats_none"]]
    s = Sess(db, ccfg, mode="review")
    rv = aw(s, tmp_path, made)
    key = s.front()
    rv.fake.turns = [[stats_step(rv, {"figure": "flow", "words": {"project": "Zebra"}}), {"delta": "That was 14 tasks."}, {"result": {}}]]
    r, _ = rv.say()
    e = s.read(lambda c: P.entry(c, ccfg, D, key))
    assert texts(r) == [A.SAID["stats_none"], RM.speakable(e["spoken"]["question"], clipmod.MAX_CHARS, D)]


def test_a_stats_turn_says_something_after_the_call_and_the_items_question_follows_the_numbers(db, pcfg, tmp_path, made, monkeypatch):
    """1v fix pass. M3: `stats_none` is said when nothing was said since the call (a sentence before it does not count; nor
    does a said answer whose sentences never came). M4: in Review mode a model question before the call does not take the
    item's question's place after the numbers."""
    w = aw(Sess(db, pcfg), tmp_path, made)
    w.fake.turns = [[{"delta": "Let me look. "}, stats_step(w, {"figure": "flow", "words": {"project": "Zebra"}}),
                     {"delta": "That was 14 tasks."}, {"result": {}}]]
    r, _ = w.say()
    assert texts(r) == ["Let me look.", A.SAID["stats_none"]]
    s = Sess(db, pcfg, mode="review")
    rv = aw(s, tmp_path, made)
    key = s.front()
    question = RM.speakable(s.read(lambda c: P.entry(c, pcfg, D, key))["spoken"]["question"], clipmod.MAX_CHARS, D)
    rv.fake.turns = [[{"delta": "Which span did you mean? "}, stats_step(rv, {"figure": "follow_through"}), {"result": {}}]]
    r, _ = rv.say()
    ans = V.answer(pcfg, D, ask_of(pcfg, "follow_through"), s.db)
    assert texts(r) == ["Which span did you mean?"] + ans["say"] + [question]
    monkeypatch.setattr(V, "answer", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("the engine fell over")))
    rv.fake.turns = [[{"delta": "Let me look. "}, stats_step(rv, {"figure": "flow"}), {"result": {}}]]
    r, _ = rv.say()
    assert texts(r) == ["Let me look.", A.SAID["stats_none"], question]


def test_review_mode_without_the_tool_says_the_models_sentences_in_order(db, pcfg, tmp_path, made):
    """The reviewer's scratch check, kept: Review mode, assist_ok 1, a number sentence and the one after it, no stats tool.
    Both are said once, in order, as the model's, then the item's question."""
    s = Sess(db, pcfg, mode="review")
    assert s.row()["assist_ok"] == 1
    w = aw(s, tmp_path, made)
    key = s.front()
    question = RM.speakable(s.read(lambda c: P.entry(c, pcfg, D, key))["spoken"]["question"], clipmod.MAX_CHARS, D)
    w.fake.turns = [[{"delta": "It is due on the 27th. "}, {"delta": "It waits on nobody."}, {"result": {}}]]
    r, _ = w.say()
    assert texts(r) == ["It is due on the 27th.", "It waits on nobody.", question]
    assert [x["part"] for x in r.sentences] == ["model", "model", "server"]


def test_in_review_mode_the_items_question_follows_and_the_card_gets_nothing(db, pcfg, tmp_path, made):
    s = Sess(db, pcfg, mode="review")
    assert s.row()["assist_ok"] == 1
    w = aw(s, tmp_path, made)
    w.fake.turns = [[stats_step(w, {"figure": "follow_through"}), {"result": {}}]]
    key = s.front()
    assert T._item_key(key)
    r, out = w.say()
    ans = V.answer(pcfg, D, ask_of(pcfg, "follow_through"), s.db)
    e = s.read(lambda c: P.entry(c, pcfg, D, key))
    question = RM.speakable(((e.get("spoken") or {}).get("question")) or "", clipmod.MAX_CHARS, D)
    assert question and texts(r) == ans["say"] + [question]
    assert s.row()["mode"] == "review" and A.mode_of(connect(s.db), s.sid) == "review"
    assert w.card_threads() == 0                                 # no message on the card's conversation
    rows = w.thread()
    assert rows[-2][:2] == ("user", ASK) and rows[-1][1] == " ".join(ans["say"] + [question]) and rows[-1][2] == "aloud"
    assert json.loads(w.fake.lines[0]["message"]["content"][0]["text"].split("\n\n")[-1]).get("stats", "absent") == "absent"


# --- the prompt -----------------------------------------------------------------------------------------------------------

def test_the_prompt_has_the_four_lines_after_the_pinned_pair(pcfg):
    lines = A.PROMPT.read_text(encoding="utf-8").splitlines()
    i = lines.index(NEW_RULES[0])
    assert lines[i + 1] == NO_TEXT_AFTER_VIEW and lines[i + 2: i + 6] == FOUR
    _new_lines_only_say_what_they_may(FOUR, pcfg, keys=("assistant_stats", "mode", "figure", "candidates"))
    head = A.head(pcfg).splitlines()
    assert all(x in head for x in FOUR)
