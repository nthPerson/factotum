"""The assistant, stage 5, Task 7: the voice guide's server side. Every phrase the guide lists is taken by the real matcher
in the state its entry names, a phrase from a matcher table is that table's own text, every command the matcher knows is
listed or left out on purpose, a switched-off feature is listed with where to turn it on, the route reads only, and Assist
mode's "what can I say" points to the screen while Review mode's answer stays as it was."""
import copy
import re
from dataclasses import replace
from datetime import date, datetime
from pathlib import Path

import pytest

from test_assist_api import _start, client, world  # noqa: F401 — the fixture and its world by name
from test_assist_turn import Sess, _days, db  # noqa: F401 — fixtures by name

from factotum import api, review_mcp as RM, spoken
from factotum.aloud import assist as A, guide as G, match as M, session as S

TODAY = date(2026, 11, 18)
NOW = datetime(2026, 11, 18, 10, 0)
APP_JS = (Path(api.__file__).parent / "web" / "app.js").read_text(encoding="utf-8")
ALL_ON = {"review_aloud": True, "listen": True, "assist": True, "sentences": True, "web": True, "sources": ["Claude Context"], "handoff": True}
ALL_OFF = {"review_aloud": False, "listen": False, "assist": False, "sentences": False, "web": False, "sources": [], "handoff": False}
TABLES = {"COMMANDS": M.COMMANDS, "SESSION_ASKS": M.SESSION_ASKS, "MODE_ASKS": M.MODE_ASKS, "WALKS": M.WALKS, "CARDS": M.CARDS,
          "CAPTURES": {k: k for k in M.CAPTURES}, "VIEW_ASKS": M.VIEW_ASKS, "CHANGES": M.CHANGES, "REFERENCES": M.REFERENCES,
          "STATS_ASKS": M.STATS_ASKS, "STATS_FOLLOW": M.STATS_FOLLOW}      # the two stats tables: task stats 1v, on purpose
PATTERN_TABLES = ("VIEW_ASKS", "CHANGES", "REFERENCES", "STATS_ASKS", "STATS_FOLLOW")


def _got(m, say):
    if m is None:
        return None
    if isinstance(m, M.Match):
        return (m.kind, m.option or m.move)
    return (m.kind, m.what)


def _run(entry, cfg, entries_project=None):
    say = entry.say.replace("{project}", entries_project or G.example_project(cfg) or "")
    say = say.replace("{kind}", G.example_kind(cfg) or "")         # moved on purpose (1t, Task 3): a tag question's kind, his first
    if entry.expect[0] == "reply":
        return say, ("reply", A._later_ask(M.normalise(say)))
    return say, _got(M.match_in(say, G.state_for(entry.state, cfg, TODAY), today=TODAY, now=NOW), say)


def test_every_listed_phrase_is_taken_by_the_real_matcher(cfg):
    assert G.example_project(cfg) is not None
    assert len(G.ENTRIES) > 80
    for e in G.ENTRIES:
        say, got = _run(e, cfg)
        assert got == tuple(e.expect), (e.group, say, e.state, got)
    # task stats 1v: the stats group is taken in Review aloud too, after Review's own table (a fixed question at an item, a
    # follow-up right after a stats answer there)
    stats = [e for e in G.ENTRIES if e.group == "stats"]
    assert len(stats) == 10
    for e in stats:
        st = "review stats just said" if e.state == "stats just said" else "review item assist"
        say, got = _run(replace(e, state=st), cfg)
        assert got == tuple(e.expect), (e.group, say, st, got)
    # what only Claude answers is never a fixed command, in any state the guide names
    for m in G.MODEL_ENTRIES:
        for st in ("assist start", "focus heard", "list heard", "review item"):
            assert M.match_in(m.say, G.state_for(st, cfg, TODAY), today=TODAY, now=NOW) is None, (m.say, st)
        assert A._later_ask(M.normalise(m.say)) is None, m.say


def test_a_planted_phrase_the_matcher_does_not_take_fails_the_check(cfg):
    """The check above is not vacuous: an entry the matcher does not take in its state is caught."""
    bad = G.Entry("session", "please tidy everything up", "d_staged", "assist start", ("session", "staged"))
    assert _run(bad, cfg)[1] != bad.expect
    wrong_state = G.Entry("cards", "accept", "d_accept", "assist start", ("card", "accept"))
    assert _run(wrong_state, cfg)[1] != wrong_state.expect


def _covered():
    have = {(e.src[0], e.src[1]) for e in G.ENTRIES if e.src}
    missing = []
    for name, table in TABLES.items():
        for key in table:
            if (name, key) not in have and f"{name}:{key}" not in G.NOT_LISTED:
                missing.append(f"{name}:{key}")
    return missing


def test_every_command_the_matcher_knows_is_listed_or_left_out_on_purpose(cfg, monkeypatch):
    assert _covered() == []
    for k, why in G.NOT_LISTED.items():
        name, key = k.split(":", 1)
        assert name in TABLES and key in TABLES[name], k                  # a stale line fails
        assert isinstance(why, str) and len(why.split()) >= 3, k
        assert (name, key) not in {e.src for e in G.ENTRIES if e.src}, k   # left out, not listed as well
    # an entry from a pattern table fits its pattern (the whole utterance, its slot a closed value)
    for e in G.ENTRIES:
        if e.src and e.src[0] in PATTERN_TABLES:
            say = M.normalise(e.say.replace("{project}", G.example_project(cfg)))
            assert M._fit(e.src[1], say, G.state_for(e.state, cfg, TODAY), TODAY, NOW) is not None, e
    # a new command added to a table, with no entry and no NOT_LISTED line, fails
    monkeypatch.setitem(M.COMMANDS, "rewind", {"rewind"})
    monkeypatch.setitem(M.VIEW_ASKS, "whats late", ("overdue", "list"))
    assert _covered() == ["COMMANDS:rewind", "VIEW_ASKS:whats late"]


def test_a_phrase_from_a_table_is_the_tables_own_text(monkeypatch):
    by_src = {e.src: e for e in G.ENTRIES if e.src}
    literal = ("COMMANDS", "SESSION_ASKS", "MODE_ASKS", "CONTINUE", "CHOICE_ANSWERS")
    for (name, key), e in by_src.items():
        n = M.normalise(e.say)
        if name in literal:
            table = {"COMMANDS": M.COMMANDS, "SESSION_ASKS": M.SESSION_ASKS, "MODE_ASKS": M.MODE_ASKS}.get(name)
            if table is not None:
                assert n in table[key], e
        elif name == "WALKS" or name == "CARDS" or name == "FINDING_ROWS":
            assert n == key, e
        elif name == "CAPTURES":
            assert n.startswith(key + " "), e
        elif name == "TEMPLATES":
            assert e.say == spoken.TEMPLATES[key], e
    # changing a table's phrase changes the guide
    monkeypatch.setitem(M.COMMANDS, "stop", {"halt the reading"})
    monkeypatch.setitem(M.SESSION_ASKS, "help", frozenset({"what are my words"}))
    monkeypatch.setitem(M.MODE_ASKS, "review", frozenset({"to the review"}))
    monkeypatch.setitem(spoken.TEMPLATES, "o_done", "finished it")
    monkeypatch.setattr(M, "CAPTURES", ("jot down",) + M.CAPTURES)
    monkeypatch.setitem(M.WALKS, "onward", "next")
    built = {e.src: e.say for e in G.build_entries() if e.src}
    assert built[("COMMANDS", "stop")] == "halt the reading"
    assert built[("SESSION_ASKS", "help")] == "what are my words"
    assert built[("MODE_ASKS", "review")] == "to the review"
    assert built[("TEMPLATES", "o_done")] == "finished it"
    assert built[("CAPTURES", "jot down")].startswith("jot down")
    assert built[("WALKS", "onward")] == "onward"


def test_switched_off_features_are_listed_with_where_to_turn_them_on(cfg):
    on = G.reference(cfg, mode=None, on=ALL_ON)
    assert all(x["off"] is None for g in on["groups"] for x in g["entries"])
    off = G.reference(cfg, mode=None, on=ALL_OFF)
    assert [g["key"] for g in off["groups"]] == [g["key"] for g in on["groups"]]                 # still listed
    assert sum(len(g["entries"]) for g in off["groups"]) == sum(len(g["entries"]) for g in on["groups"])
    assert all(x["off"] for g in off["groups"] for x in g["entries"])
    assert all("Settings" in x["off"] for g in off["groups"] for x in g["entries"])
    grp = lambda ref, k: next(g for g in ref["groups"] if g["key"] == k)

    def only(**changes):
        return G.reference(cfg, mode="assist", on=dict(ALL_ON, **changes))
    look = grp(only(web=False), "lookups")["entries"]
    assert look and all(x["off"] == G.WORDS["off_web"] for x in look) and "Web lookups" in G.WORDS["off_web"]
    src = only(sources=[])
    assert all(x["off"] == G.WORDS["off_sources"] for x in grp(src, "sources")["entries"])
    assert grp(src, "sources")["when"] == G.WORDS["w_sources"]
    assert grp(G.reference(cfg, mode=None, on=ALL_ON), "sources")["when"] == "Claude reads Claude Context, the sources named in Settings."
    ho = grp(only(handoff=False), "handoff")["entries"]
    assert ho and all(x["off"] == G.WORDS["off_handoff"] for x in ho) and "Hand-off" in G.WORDS["off_handoff"]
    sent = only(sentences=False)
    models = [x for g in sent["groups"] for x in g["entries"] if x["via"] == "model"]
    assert models and all(x["off"] == G.WORDS["off_sentences"] for x in models)
    assert all(x["off"] is None for g in sent["groups"] for x in g["entries"] if x["via"] == "fast")
    rv = only(review_aloud=False)
    assert all(x["off"] == G.WORDS["off_review_aloud"] for g in rv["groups"] for x in g["entries"])
    asst = only(assist=False)
    assert all(x["off"] is None for x in grp(asst, "review")["entries"])
    assert all(x["off"] == G.WORDS["off_assist"] for g in asst["groups"] if g["key"] != "review" for x in g["entries"])
    assert G.WORDS["h_listen_off"] in only(listen=False)["howto"][1]["steps"]
    assert G.WORDS["h_listen_off"] not in only()["howto"][1]["steps"]


def test_the_current_modes_group_comes_first(cfg):
    keys = lambda mode: [g["key"] for g in G.reference(cfg, mode=mode, on=ALL_ON)["groups"]]
    assert keys(None) == list(G.GROUPS)
    assert keys("review")[0] == "review" and sorted(keys("review")) == sorted(G.GROUPS)
    assert keys("assist")[0] == "lists" and keys("assist")[1:] == [k for k in G.GROUPS if k != "lists"]
    r = G.reference(cfg, mode="assist", on=ALL_ON)
    assert r["mode"] == "assist" and r["costs"] == G.WORDS["costs"] and [h["title"] for h in r["howto"]] == ["Start", "Answer", "Nothing is final until you apply"]
    # a project's name is the config's, in the examples that take one; with none configured those examples are left out
    says = [x["say"] for g in r["groups"] for x in g["entries"]]
    assert "BDA M.S. tasks" in says and "put it under BDA M.S." in says and not any("{project}" in s for s in says)
    bare = copy.deepcopy(cfg)
    bare["taxonomy"]["projects"] = []
    says = [x["say"] for g in G.reference(bare, mode=None, on=ALL_ON)["groups"] for x in g["entries"]]
    assert not any("{project}" in s or "BDA" in s for s in says) and "what's overdue" in says


def _traced(monkeypatch):
    seen = []
    real = api.connect

    def traced(path, shared=False):
        c = real(path, shared=shared)
        c.set_trace_callback(seen.append)
        return c
    monkeypatch.setattr(api, "connect", traced)
    return seen


def test_the_route_reads_only_and_needs_no_session(client, monkeypatch):
    conn = client.app.state.conn
    shared = []
    conn.set_trace_callback(shared.append)
    seen = _traced(monkeypatch)
    before = conn.total_changes
    r = client.get("/api/voice/guide")
    assert r.status_code == 200
    g = r.json()
    assert g["mode"] is None and g["groups"][0]["key"] == "review"
    assert set(g) == {"mode", "howto", "groups", "costs"}
    assert all(set(x) == {"say", "does", "via", "off"} for gr in g["groups"] for x in gr["entries"])
    assert seen and all(re.match(r"\s*(SELECT|PRAGMA)\b", s, re.I) for s in seen), seen
    assert all(re.match(r"\s*SELECT\b", x, re.I) for x in shared) and conn.total_changes == before      # eff_cfg's read of Settings only
    # with a live session in Assist mode: its mode, and no press counted, nothing written
    assert client.put("/api/settings", json={"values": {"assistant.enabled": True}}).status_code == 200
    st = _start(client, mode="assist").json()
    sid = st["session"]["id"]
    row = lambda: client.app.state.conn.execute("SELECT presses, last_at, turn_seq FROM aloud_sessions WHERE id = ?", (sid,)).fetchone()
    was = tuple(row())
    seen.clear()
    shared.clear()
    r = client.get("/api/voice/guide")
    assert r.status_code == 200 and r.json()["mode"] == "assist" and r.json()["groups"][0]["key"] == "lists"
    assert all(re.match(r"\s*(SELECT|PRAGMA)\b", s, re.I) for s in seen), seen
    assert all(re.match(r"\s*SELECT\b", x, re.I) for x in shared) and tuple(row()) == was
    _start(client, mode="review")
    assert client.get("/api/voice/guide").json()["mode"] == "review"
    conn.set_trace_callback(None)


def test_help_in_assist_mode_points_to_the_screen_and_review_mode_is_unchanged(db, cfg):
    guide = A.SAID["guide_on_screen"]
    assert guide == "The whole list is under What can I say, on the screen."
    a = Sess(db, cfg)
    got = a.say("what can I say").reply
    assert got[-1] == guide and got[:-1] == [A.can_say("start")] + A.can_do_more(connect_ro(db), cfg)
    rv = Sess(db, cfg, mode="review")                         # a Review-mode session that may leave Review: Review's examples alone
    out = rv.say("what can I say")
    assert out.reply == [A.can_say("review")] and guide not in out.reply
    only = Sess(db, cfg, mode=None)                             # a Review-only session: turns.take's answer, no guide sentence
    out2 = only.say("what can I say")
    assert guide not in (out2.reply or []) and out2.turn["what"] != "help"


def connect_ro(db):
    from factotum.db import connect
    return connect(db)


def test_the_guides_words_pass_the_forbidden_words_check(cfg):
    texts = list(G.WORDS.values())
    m = re.search(r"\n  const GUIDE_WORD = (\{.*?\});", APP_JS)
    assert m, "GUIDE_WORD"
    texts += re.findall(r"'([^']*)'", m.group(1))
    for mode in (None, "review", "assist"):
        for on in (ALL_ON, ALL_OFF):
            r = G.reference(cfg, mode=mode, on=on)
            texts += [r["costs"]] + [s for h in r["howto"] for s in [h["title"], *h["steps"]]]
            texts += [s for g in r["groups"] for s in [g["title"], g["when"]] + [x for e in g["entries"] for x in (e["say"], e["does"], e["off"] or "")]]
    for t in texts:
        assert not spoken.FORBIDDEN.search(t), t
    assert RM.speakable(A.SAID["guide_on_screen"]) == A.SAID["guide_on_screen"]
    assert len(texts) > 200
