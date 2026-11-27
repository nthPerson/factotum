"""Task stats 1b, Task 2: the name rules of a suggested list entry, and suggestions kept until they are worth offering."""
import copy
import json

from factotum import tagging
from factotum.db import one, rows
from test_tagging_run import mk, plaud


def test_each_name_rule(conn, cfg):
    c = copy.deepcopy(cfg)
    c["taxonomy"]["projects"][0]["heard_as"] = ["thesis lab"]
    mk(conn, 9, counterpart="Dana Quill")
    assert tagging.NAME_RE.pattern == r"[A-Za-z0-9+#./ -]{1,32}"
    table = [
        ("", "empty"), ("   ", "empty"), ("Survey design", None),
        ("A" * 33, "long"), ("A" * 32, None),
        ("admin@example.com", "link"), ("example.com", "link"), ("see //x", "link"), ("www thing", "link"), ("Node.js", None),
        ("Q&A", "chars"), ("Café work", "chars"), ("C#", None),
        ("+ / #", "letter"), ("R / Shiny", None),
        ("Five words in this name", "words"), ("Four words in name", None),
        ("Room 123", "digits"), ("A 12-step plan", None),
        ("dice LAB", "project"), ("Thesis lab", "project"),
        ("academics", "area"),
        ("WRITING", "exists"), ("led others", "exists"), ("Technical writing", None),
        ("dana quill", "person"), ("Quill method", "person"), ("Data science", None),
    ]
    got = [(name, tagging.name_problem(c, conn, name, "skills")) for name, _ in table]
    assert got == table
    assert {code for _, code in table if code} == set(tagging.NAME_CODES)
    assert tagging.name_problem(c, conn, "Room  42  plan", "skills") is None           # inner spaces collapse first


def test_an_office_counterpart_lets_its_common_words_pass_and_not_a_surname(conn, cfg):
    mk(conn, 1, counterpart="Graduate Office of Made-up Science, Dr. Quill")
    assert tagging.name_problem(cfg, conn, "Data science", "skills") is None
    assert tagging.name_problem(cfg, conn, "Office hours", "skills") is None
    assert tagging.name_problem(cfg, conn, "Quill method", "skills") == "person"
    assert "office" in tagging.PEOPLE_COMMON and len(tagging.PEOPLE_COMMON) == 48          # the planner's list, word for word


def _rec(conn, tid, ref):
    mk(conn, tid)
    plaud(conn, tid, ref)


def test_offered_after_three_tasks_from_two_origins(conn, cfg):
    for tid in (1, 2, 3):
        _rec(conn, tid, "of_a")
    _rec(conn, 4, "of_b")
    assert tagging.note_suggestions(conn, cfg, [{"list": "skills", "name": " Survey   design ", "task_ids": [1, 2]}]) == 1
    tagging.note_suggestions(conn, cfg, [{"list": "skills", "name": "survey design", "task_ids": [3]}])
    r = one(conn, "SELECT * FROM tag_suggestions")
    assert (r["name"], r["state"], r["count"], json.loads(r["refs_json"])) == ("Survey design", "waiting", 3, [1, 2, 3])
    assert json.loads(r["origins_json"]) == ["plaud_note:of_a"]
    tagging.note_suggestions(conn, cfg, [{"list": "skills", "name": "SURVEY DESIGN", "task_ids": [4]}])
    r = one(conn, "SELECT * FROM tag_suggestions")
    assert (r["state"], r["count"], json.loads(r["origins_json"])) == ("offered", 4, ["plaud_note:of_a", "plaud_note:of_b"])
    assert len(rows(conn, "SELECT * FROM tag_suggestions")) == 1
    assert tagging.note_suggestions(conn, cfg, [{"list": "skills", "name": "admin@example.com", "task_ids": [1]},
                                                {"list": "people", "name": "Fine name", "task_ids": [1]}]) == 0
    assert (tagging.OFFER_TASKS, tagging.OFFER_ORIGINS, tagging.MAX_SUGGEST) == (3, 2, 3)


def test_a_dismissed_name_stays_dismissed(conn, cfg):
    for tid, ref in ((1, "of_a"), (2, "of_b"), (3, "of_c")):
        _rec(conn, tid, ref)
    tagging.note_suggestions(conn, cfg, [{"list": "signals", "name": "Ran a workshop", "task_ids": [1]}])
    conn.execute("UPDATE tag_suggestions SET state = 'dismissed', decided_at = '2026-11-01'")
    tagging.note_suggestions(conn, cfg, [{"list": "signals", "name": "ran a workshop", "task_ids": [2, 3]}])
    assert one(conn, "SELECT state, count FROM tag_suggestions") == {"state": "dismissed", "count": 3}
