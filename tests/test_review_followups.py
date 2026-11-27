"""Task stats, stage 1f: follow-up questions on Review. Task 1: the source (keys and entries of the ten waiting), their
place last in Review's order, and every count that adds them (the number beside Review, the pass's "N left", the icon's
badge, the morning reminder). Answering them is Task 2's; here an applied answer is stood in for by `batches.apply`."""
import json
import math
from datetime import date, datetime, timedelta, timezone

from fastapi.testclient import TestClient

from conftest import task
from test_polish import _card as kind_card

from factotum import app_push, batches, config as C, definitions, followups as F, lifecycle, review_pass as P, review_queue
from factotum.api import create_app
from factotum.db import connect, upsert_task
from factotum.scheduler import Scheduler

DAY0 = date(2026, 11, 20)                                  # the day the rows are made
MADE = datetime(2026, 11, 20, 18, 0, tzinfo=timezone.utc)   # 10:00 that day where the fixture's owner is (Los Angeles)
TODAY = date(2026, 11, 21)                                 # Review's day: the rows were made the day before
BY = "page · Desk"


def mk(conn, i, **kw):
    kw.setdefault("name", f"Fix the bike {i}")
    upsert_task(conn, task(id=i, **kw))
    conn.commit()


def on_review(conn, i):
    """An open task Review offers today: new (made yesterday)."""
    mk(conn, i, name=f"Write the report {i}", created_at="2026-11-20T08:00:00+00:00", last_mention_at="2026-11-20")


def made(conn, cfg, ids, op="done", when=MADE, day=DAY0):
    """Close large tasks `ids` with `op` in one batch applied an hour before `when`, then the job's run at `when`."""
    if F.SINCE_KEY not in {r[0] for r in conn.execute("SELECT key FROM settings")}:
        F.make_rows(conn, cfg, when - timedelta(hours=2))      # the first run: marks (and seeds nothing: nothing is done yet)
        conn.commit()
    for i in ids:
        mk(conn, i, effort="L")
    r = batches.apply(conn, [{"op": op, "task_id": i} for i in ids], "ui", day)
    s = (when - timedelta(hours=1)).isoformat()
    conn.execute("UPDATE batches SET created_at = ?, applied_at = ? WHERE id = ?", (s, s, r["batch_id"]))
    conn.commit()
    F.make_rows(conn, cfg, when)
    conn.commit()


def stage_raw(conn, key, decides):
    """A tray row deciding a follow-up, written as Task 2's rule will write it (tray.write learns `f:` keys there)."""
    now = "2026-11-21T18:00:00+00:00"
    rev = (conn.execute("SELECT COALESCE(MAX(rev), 0) FROM tray").fetchone()[0] or 0) + 1
    conn.execute("INSERT INTO tray (key, pos, entry_json, decides, origin, device, rev, staged_at, updated_at) VALUES (?, ?, ?, ?, 'page', NULL, ?, ?, ?)",
                 (key, rev, json.dumps(F.stage_entry("took", int(decides.split(":")[2]), "hour")), decides, rev, now, now))
    conn.commit()


def fkeys(n):
    return [f"f:took:{i}" for i in n]


def test_a_followup_is_an_item_after_every_task_and_card(conn, cfg):
    mk(conn, 1, hard=1, due=TODAY.isoformat())
    eid = kind_card(conn, "planner")
    made(conn, cfg, [10])
    made(conn, cfg, [11], op="drop")
    q = review_queue.items(conn, cfg, TODAY)
    every = sorted(q["tasks"] + q["cards"] + q["followups"], key=lambda e: review_queue.order_key(e, TODAY, cfg))
    assert [e["key"] for e in every] == ["t:1", f"s:{eid}", "f:took:10", "f:dropped:11"]
    f = q["followups"][0]
    assert review_queue.order_key(f, TODAY, cfg)[0] == 3 and "task" not in f
    assert f["about"]["id"] == 10 and f["about"]["name"] == "Fix the bike 10" and f["about"]["closed_on"] == DAY0.isoformat()
    assert f["followup"] == "took" and f["reasons"] == ["followup_took"] and f["recommendation"] is None and f["order"] == 0
    assert q["followups"][1]["primary"] == "followup_dropped"
    v = P.begin_or_resume(conn, cfg, TODAY, by=BY)
    conn.commit()
    assert [r["key"] for r in v["list"]] == ["t:1", f"s:{eid}", "f:took:10", "f:dropped:11"]


def test_the_ten_are_stable_inside_a_day(conn, cfg):
    made(conn, cfg, range(101, 113))                       # twelve waiting rows
    assert [e["key"] for e in F.items(conn, cfg, TODAY)] == fkeys(range(101, 111))
    made(conn, cfg, [113], when=MADE + timedelta(days=1), day=TODAY)     # a row made today waits for tomorrow
    assert conn.execute("SELECT COUNT(*) FROM followups").fetchone()[0] == 13
    assert F.waiting_keys(conn, cfg, TODAY) == fkeys(range(101, 111))
    assert F.item(conn, cfg, TODAY, "f:took:111") is None and F.item(conn, cfg, TODAY, "f:took:113") is None
    assert F.item(conn, cfg, TODAY, "f:took:105")["order"] == 4
    C.set_(cfg, "review.followups.per_sitting", 3)
    assert F.waiting_keys(conn, cfg, TODAY) == fkeys(range(101, 104))


def test_the_row_after_an_applied_answer_arrives_at_the_end(conn, cfg):
    on_review(conn, 1)
    made(conn, cfg, range(101, 112))                       # eleven: the ten and one left over
    v = P.begin_or_resume(conn, cfg, TODAY, by=BY)
    conn.commit()
    assert [r["key"] for r in v["list"]] == ["t:1"] + fkeys(range(101, 111))
    r = batches.apply(conn, [{"op": "time_answer", "task_id": 101, "fields": {"bucket": "hour", "how": "review"}}], "review", TODAY,
                      time_bounds=definitions.time_bounds(cfg))
    P.after_apply(conn, ["f:took:101"], r["batch_id"])     # what tray.apply tells the pass (Task 2 stages it through the rule)
    conn.commit()
    v = P.view(conn, cfg, TODAY)
    keys = [x["key"] for x in v["list"]]
    assert keys[-1] == "f:took:111" and keys[:-1] == ["t:1"] + fkeys(range(101, 111))
    assert {x["key"]: x["state"] for x in v["list"]}["f:took:101"] == "decided"


def test_every_count_adds_the_waiting_followups_and_drops_a_staged_answer(conn, cfg):
    on_review(conn, 1)
    made(conn, cfg, [101, 102])
    made(conn, cfg, [103], op="drop")
    assert review_queue.count(conn, cfg, TODAY) == 4 and review_queue.undecided_count(conn, cfg, TODAY) == 4
    assert review_queue.followup_count(conn, cfg, TODAY) == 3
    stage_raw(conn, "101:time", "f:took:101")
    assert review_queue.undecided_count(conn, cfg, TODAY) == 3 and review_queue.count(conn, cfg, TODAY) == 4
    C.set_(cfg, "stats.time.ask", False)                   # the two "how long" rows leave both counts; their staged row is not taken off
    assert review_queue.count(conn, cfg, TODAY) == 2 and review_queue.undecided_count(conn, cfg, TODAY) == 2


def test_the_badge_the_view_and_the_checkpoint_count_them(conn, cfg, monkeypatch):
    for i in (1, 2, 3):
        on_review(conn, i)
    made(conn, cfg, [101, 102])
    monkeypatch.setattr(review_queue, "today", lambda cfg: TODAY)
    C.set_(cfg, "notify.app.badge", True)
    assert app_push.with_badge(conn, cfg, {"title": "x"})["badge"] == review_queue.count(conn, cfg, TODAY) == 5
    C.set_(cfg, "lifecycle.review_cap", 2)
    v = P.begin_or_resume(conn, cfg, TODAY, by=BY)
    conn.commit()
    c = v["counts"]
    assert c["items"] == 5 and c["undecided"] == 5 and c["minutes_left"] == math.ceil(5 * P.SECONDS_PER_ITEM / 60)
    assert c["left"] == review_queue.undecided_count(conn, cfg, TODAY) == 5
    assert [r["key"] for r in v["list"]] == ["t:1", "t:2", "t:3", "f:took:101", "f:took:102"]
    out = P.move(conn, cfg, TODAY, v["id"], "next", by=BY, from_key="t:1")
    conn.commit()
    assert out.get("moved") is not False and P.view(conn, cfg, TODAY)["cursor_key"] == "t:2"
    P.move(conn, cfg, TODAY, v["id"], "next", by=BY, from_key="t:2")
    conn.commit()
    v = P.view(conn, cfg, TODAY)
    assert v["state"] == "checkpoint" and v["checkpoint"]["looked"] == 2
    order = [r["key"] for r in v["list"]]
    assert order.index(v["cursor_key"]) < order.index("f:took:101")


class Rec:
    def __init__(self):
        self.sent = []

    def push(self, cfg, title, body, **kw):
        self.sent.append((title, body))
        return "m1"


def test_the_nudge_is_sent_with_only_followups_waiting(conn, cfg):
    made(conn, cfg, [101, 102])
    C.set_(cfg, "notify.provider", "ntfy")
    rec = Rec()
    out = Scheduler(cfg, conn, push=rec.push)._review_push(cfg, TODAY, {})
    assert out == "2 items" and rec.sent == [("Review: 2 items", "2 items waiting")]
    conn.execute("DELETE FROM followups WHERE task_id = 102")
    on_review(conn, 1)
    rec = Rec()
    Scheduler(cfg, conn, push=rec.push)._review_push(cfg, TODAY, {})
    assert rec.sent[0][0] == "Review: 2 items" and "Write the report 1" in rec.sent[0][1]


def test_get_review_ships_followups_only_when_there_are_some(cfg, tmp_path, monkeypatch):
    path = tmp_path / "api.db"
    app = create_app(cfg, db_path=str(path))
    monkeypatch.setattr(review_queue, "today", lambda cfg: TODAY)
    client = TestClient(app)
    c = connect(path)
    on_review(c, 1)
    got = client.get("/api/review").json()
    assert set(got) == {"today", "last_review_at", "cap", "total", "labels", "items", "suggestions"}
    assert got["labels"] == lifecycle.REVIEW_LABELS
    made(c, cfg, [101])
    made(c, cfg, [102], op="drop")
    got = client.get("/api/review").json()
    assert [f["key"] for f in got["followups"]] == ["f:took:101", "f:dropped:102"] and got["total"] == 1
    assert got["labels"]["followup_took"] == "A question about finished work"
    assert got["labels"]["followup_dropped"] == "A question about a dropped task"
    assert client.get("/api/review/count").json()["count"] == 3


def test_the_source_tolerates_a_missing_table(conn, cfg):
    on_review(conn, 1)
    before = len(review_queue.queue(conn, cfg, TODAY)) + review_queue.card_count(conn)
    conn.execute("DROP TABLE followups")
    conn.commit()
    assert F.waiting_keys(conn, cfg, TODAY) == [] and F.items(conn, cfg, TODAY) == []
    assert review_queue.count(conn, cfg, TODAY) == before == 1 and review_queue.undecided_count(conn, cfg, TODAY) == 1
