"""Task stats 1b, Task 1: the tag lists (tags.py), their versions, the switch, and tags.state."""
import hashlib
import json
import re
from datetime import date

import yaml

from conftest import FIXTURE, task
from factotum import batches, config as C, tags
from factotum.db import set_setting, upsert_task

TODAY = date(2026, 11, 27)
EXAMPLE = C.EXAMPLE_CONFIG
STARTER = C.STARTER_CONFIG


def _raw(path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def test_the_lists_are_equal_in_code_and_the_three_files():
    for path in (EXAMPLE, STARTER, FIXTURE):
        c = _raw(path)
        assert C.get(c, "taxonomy.task_types") == tags.TASK_TYPES, path.name
        assert C.get(c, "taxonomy.signals") == tags.SIGNALS, path.name
        assert C.get(c, "taxonomy.skills") == tags.SKILLS == [], path.name
        assert C.get(c, "taxonomy.retired_tags") == tags.RETIRED == {}, path.name
        t = C.get(c, "claude.tagging")
        assert (t["delay_minutes"], t["hourly_cap"], t["batch"]) == (15, 6, 20), path.name
    assert C.get(_raw(FIXTURE), "claude.tagging.enabled") is False             # the suite keeps the paid run off
    assert C.get(_raw(EXAMPLE), "claude.tagging.enabled") is True and C.get(_raw(STARTER), "claude.tagging.enabled") is True
    assert tags.file_lists({}) == tags.file_lists(_raw(EXAMPLE))                # the literal default is the files' lists


def test_seventeen_types_and_eleven_signals_with_valid_keys():
    assert len(tags.TASK_TYPES) == 17 and len(tags.SIGNALS) == 11
    for lst in (tags.TASK_TYPES, tags.SIGNALS):
        ks = [e["key"] for e in lst]
        assert len(set(ks)) == len(ks)
        assert all(tags.KEY_RE.fullmatch(k) for k in ks)
        assert all(e["name"] and e["description"] for e in lst)
    words = " ".join(e["name"] + " " + e["description"] for e in tags.SIGNALS)       # fix round 1: lists shipped to other people
    assert not re.search(r"\b(he|him|his|worked)\b|§|\(", words, re.I), words
    assert {e["key"]: e["name"] for e in tags.SIGNALS}["cross_team"] == "Collaborated across teams"
    assert tags.KEY_RE.fullmatch("a" * 32) and not tags.KEY_RE.fullmatch("a" * 33)
    assert not any(tags.KEY_RE.fullmatch(k) for k in ("", "1a", "Ab", "a-b", "a b", "_a"))
    assert batches.TAG_LISTS == tags.LISTS and set(tags.CONFIG_LIST) == set(tags.LISTS) == set(tags.MAX)
    fl = tags.file_lists({"taxonomy": {"skills": [{"key": "py", "name": "Python"}, {"key": "py", "name": "Again"},
                                                  {"key": "Bad", "name": "x"}, {"key": "nameless"}, "text"]}})
    assert [e.key for e in fl["skill"]] == ["py"] and len(fl["type"]) == 17      # a list not named is the default


def test_the_effective_list_adds_accepted_and_drops_retired(conn):
    cfg = {"taxonomy": {"skills": [{"key": "python", "name": "Python", "description": "Python code."},
                                   {"key": "old_stats", "name": "Stats", "description": "Old."}],
                        "retired_tags": {"skills.old_stats": "statistics", "signals.decided": "led_others", "nope.x": "y"}}}
    set_setting(conn, tags.ADDED_KEY, {"skills": [{"key": "statistics", "name": "Statistics", "description": "Methods."},
                                                  {"key": "python", "name": "Dup", "description": "Already in the file."}],
                                       "task_types": [{"key": "fieldwork", "name": "Fieldwork", "description": "Out in the field."}]})
    conn.commit()
    assert tags.retired(cfg) == {("skill", "old_stats"): "statistics", ("signal", "decided"): "led_others"}
    eff = tags.lists(cfg, conn)
    assert [(e.key, e.added) for e in eff["skill"]] == [("python", False), ("statistics", True)]
    assert [e.key for e in eff["type"]][-1] == "fieldwork" and len(eff["type"]) == 18
    assert "decided" not in [e.key for e in eff["signal"]] and len(eff["signal"]) == 10
    assert [e.key for e in tags.added(conn)["skill"]] == ["statistics", "python"]
    k = tags.keys(cfg, conn)
    assert k["skill"] == frozenset({"python", "statistics"}) and isinstance(k["type"], frozenset)
    assert tags.names(cfg, conn)["skill"] == {"python": "Python", "statistics": "Statistics"}
    assert tags.lists_from(cfg, None)["skill"] == [e for e in eff["skill"] if not e.added]


def test_the_version_ignores_a_rename_and_sees_a_new_description():
    a, b = tags.Entry("a", "A", "one"), tags.Entry("b", "B", "two")
    v = tags.version([b, a])
    assert v == hashlib.sha256(json.dumps([["a", "one"], ["b", "two"]], separators=(",", ":")).encode()).hexdigest()[:12]
    assert v == "0a9122887df3"                                                   # computed by hand
    assert tags.version([tags.Entry("a", "Renamed", "one"), b]) == v
    assert tags.version([tags.Entry("a", "A", "one, changed"), b]) != v
    assert tags.version([a, b, tags.Entry("c", "C", "three")]) != v


def test_the_switch_is_on_when_its_key_is_missing():
    """On by the owner's decision D5 (2026-11-26), as ripples and filing are: an ON_WHEN_NEW key, never a paid switch."""
    k = "claude.tagging.enabled"
    assert k in C.SETTINGS_KEYS and C.DEFAULTS[k] is True and C.value({}, k) is True
    assert k in C.ON_WHEN_NEW and k not in C.PAID_SWITCHES and C.OLD_DEFAULTS[k] is False   # `effective --as-before` shows it turning on
    for p in (EXAMPLE, STARTER):
        assert C.get(_raw(p), k) is True, p
    assert C.get(_raw(FIXTURE), k) is False


def _tag(conn, tid, lists, source="tagging", cause=None):
    return batches.apply(conn, [{"op": "tag", "task_id": tid, "fields": {"lists": lists}}], source, TODAY, cause=cause,
                         tag_keys={"type": frozenset({"writing", "study"}), "skill": frozenset({"python", "sql"}),
                                   "signal": frozenset({"decided"})})


def test_state_reads_set_owner_and_version_in_two_statements(conn):
    for i in (1, 2, 3):
        upsert_task(conn, task(id=i, name=f"t{i}"))
    conn.commit()
    _tag(conn, 1, {"type": ["writing"], "skill": ["python"], "signal": []}, cause={"versions": {"type": "v1", "skill": "v2", "signal": "v3"}})
    _tag(conn, 1, {"skill": ["sql"]}, source="ui")
    _tag(conn, 2, {"type": ["study"]}, cause={"versions": {"type": "v9"}})
    seen = []
    conn.set_trace_callback(seen.append)
    st = tags.state(conn, [1, 2, 3])
    conn.set_trace_callback(None)
    assert len(seen) == 2, seen
    s1 = st[1]
    assert s1["type"] == tags.ListState(set=True, owner=False, keys=("writing",), version="v1")
    assert s1["skill"] == tags.ListState(set=True, owner=True, keys=("sql",), version="v2")
    assert s1["signal"] == tags.ListState(set=True, owner=False, keys=(), version="v3")        # set, and empty
    assert st[2]["type"].version == "v9" and st[2]["skill"] == tags.EMPTY
    assert st[3] == {lst: tags.EMPTY for lst in tags.LISTS}                                    # untagged: never counted as tagged
    seen.clear()
    conn.set_trace_callback(seen.append)
    every = tags.state(conn)
    conn.set_trace_callback(None)
    assert len(seen) == 2 and set(every) == {1, 2}
