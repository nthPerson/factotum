"""The planned day's stage 1, Task 3: `plan 212 fri`, and `@day` on the add line."""
from datetime import date
from pathlib import Path

import pytest

from factotum import batches, by_hand, commands, config as C, plans
from factotum.db import connect, init_db, rows

TODAY = date(2026, 11, 25)       # a Wednesday
PROJECTS = ["Hardware Lab", "COMPE 510"]
EFFORTS = ["XS", "S", "M", "L"]


@pytest.fixture
def cfg():
    return C.load(Path(__file__).parent / "fixtures" / "factotum.fixture.yaml")


@pytest.fixture
def conn(tmp_path):
    c = connect(tmp_path / "t.db")
    init_db(c)
    return c


def add(text):
    return commands.parse_add("add " + text, TODAY, PROJECTS, EFFORTS)


def plan_of(r):
    return r["plan"], r["name"], [x["why"] for x in r["refused"]]


def test_plan_command_sets_and_clears():
    p = lambda s: commands.parse(s, TODAY)   # noqa: E731
    assert p("plan 212 fri") == [{"task_id": 212, "op": "plan", "fields": {"day": "2026-11-27"}}]
    assert p("plan Task-212 to fri") == [{"task_id": 212, "op": "plan", "fields": {"day": "2026-11-27"}}]
    assert p("plan 212 213 tomorrow") == [{"task_id": n, "op": "plan", "fields": {"day": "2026-11-26"}} for n in (212, 213)]
    assert p("plan 212 none") == [{"task_id": 212, "op": "plan", "fields": {"day": None}}]
    assert p("plan 212") is None and p("plan my week") is None and p("plan 212 whenever") is None


def test_plan_fri_at_the_end_still_means_due():
    r = add("Call the lab plan fri")
    assert r["fields"]["due"] == "2026-11-27" and r["name"] == "Call the lab plan" and r["plan"] is None


def test_the_add_line_reads_an_at_day_anywhere():
    r = add("Email the lab the dataset @thu #hardware ~S")
    assert r["name"] == "Email the lab the dataset" and r["plan"] == "2026-11-26" and r["refused"] == []
    assert r["fields"]["project"] == "Hardware Lab" and r["fields"]["effort"] == "S" and "due" not in r["fields"]
    part = [p for p in r["parts"] if p["kind"] == "plan"][0]
    assert part == {"kind": "plan", "words": "@thu", "value": "2026-11-26", "label": "▸ Thu Nov 26", "legend": "is the planned day"}
    r = add("Pay the fee @dec 10")
    assert r["name"] == "Pay the fee" and r["plan"] == "2026-12-10" and r["refused"] == []
    r = add("Call the office @next fri")
    assert r["name"] == "Call the office" and r["plan"] == "2026-12-04" and "due" not in r["fields"] and r["refused"] == []
    r = add("Call it @fri fri")
    assert r["plan"] == "2026-11-27" and r["fields"]["due"] == "2026-11-27" and r["name"] == "Call it"
    r = add("Draft it fri @thu")
    assert r["fields"]["due"] == "2026-11-27" and r["plan"] == "2026-11-26" and r["name"] == "Draft it"


def test_an_address_a_bare_at_and_another_word_stay_in_the_name():
    for text, name in (("Ask dana@example.org about the form @fri", "Ask dana@example.org about the form"),
                       ("Meet @ the library", "Meet @ the library"), ("Lunch @noon", "Lunch @noon"),
                       ("Write dana@example.org", "Write dana@example.org")):
        r = add(text)
        assert r["name"] == name and r["refused"] == [], text
        assert r["plan"] == ("2026-11-27" if text.endswith("@fri") else None), text


def test_a_past_day_and_a_second_plan_are_refused_and_kept():
    r = add("Pay it @2026-11-01")
    assert r["plan"] is None and r["name"] == "Pay it @2026-11-01"
    assert [x["why"] for x in r["refused"]] == ["a plan is for today or a later day; kept in the name"]
    r = add("Pay it @thu @fri")
    assert r["plan"] == "2026-11-27" and r["name"] == "Pay it @thu"
    assert [x["why"] for x in r["refused"]] == ["a second plan; kept in the name"]
    r = add("Pay it @2030-01-01")
    assert r["plan"] is None and [x["why"] for x in r["refused"]] == ["a plan is at most a year ahead; kept in the name"]


def test_an_add_with_a_plan_is_one_batch_and_one_undo(conn, cfg):
    res = by_hand.add(conn, cfg, text="Email the lab @thu", today=TODAY)
    conn.commit()
    assert res["skipped"] == [] and res["name"] == "Email the lab"
    assert plans.of(conn) == {res["task_id"]: "2026-11-26"}
    got = rows(conn, "SELECT field FROM changes WHERE batch_id = ? ORDER BY id", (res["batch_id"],))
    fields = [r["field"] for r in got]
    assert "created" in fields and "planned" in fields
    assert rows(conn, "SELECT COUNT(*) AS n FROM batches")[0]["n"] == 1
    u = batches.undo(conn, res["batch_id"])
    assert u["undone"] is True and u["skipped"] == []
    assert plans.of(conn) == {} and rows(conn, "SELECT COUNT(*) AS n FROM task_plans")[0]["n"] == 0
    assert rows(conn, "SELECT status FROM tasks WHERE id = ?", (res["task_id"],))[0]["status"] == "dropped"
