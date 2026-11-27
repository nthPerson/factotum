"""Task stats, stage 1f: follow-up questions on Review. Task 1: the source (keys and entries of the ten waiting), their
place last in Review's order, and every count that adds them (the number beside Review, the pass's "N left", the icon's
badge, the morning reminder). Task 2 (the second half): the rule, the tray and the pass answer them."""
import math
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from conftest import task
from test_polish import _card as kind_card

from factotum import app_push, batches, config as C, definitions, followups as F, lifecycle, review_pass as P, review_queue, tray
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
    """A tray row deciding a follow-up, as the rule writes it (Task 2: `tray.write` takes `f:` keys)."""
    tray.write(conn, [{"put": key, "entry": F.stage_entry("took", int(decides.split(":")[2]), "hour"), "decides": decides}], "page")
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
    stage_raw(conn, "f:took:101", "f:took:101")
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


# --- Task 2: the rule, the tray and the pass -----------------------------------------------------------------------------

def api(cfg, tmp_path, monkeypatch):
    """(client, the test's own connection) on one file, Review's day pinned."""
    path = tmp_path / "api.db"
    app = create_app(cfg, db_path=str(path))
    monkeypatch.setattr(review_queue, "today", lambda cfg: TODAY)
    return TestClient(app), connect(path)


def begin(conn, cfg):
    v = P.begin_or_resume(conn, cfg, TODAY, by=BY)
    conn.commit()
    return v


def decide(conn, cfg, key, option, **kw):
    out = P.decide(conn, cfg, TODAY, P.live(conn)["id"], key, option, origin="page", by=BY, **kw)
    conn.commit()
    return out


def rows_of(conn):
    return [(k, e, m["decides"]) for k, e, m in tray.read(conn)["entries"]]


def apply_all(conn, cfg):
    return tray.apply(conn, cfg, TODAY, finish=True, cause={"applied_by": "page"})


def states(conn, cfg):
    return {x["key"]: x["state"] for x in P.view(conn, cfg, TODAY)["list"]}


def test_a_followup_offers_its_answers_and_nothing_else(cfg, tmp_path, monkeypatch):
    client, c = api(cfg, tmp_path, monkeypatch)
    made(c, cfg, [101])
    made(c, cfg, [102], op="drop")
    v = begin(c, cfg)
    assert v["cursor_key"] == "f:took:101"
    opts = v["current"]["options"]
    assert [o["id"] for o in opts] == list(F.ANSWERS["took"]) == ["under_30", "hour", "few_hours", "day", "few_days", "week_plus", "unsure"]
    assert [o["label"] for o in opts] == ["Under 30 min", "About an hour", "A few hours", "About a day", "A few days", "A week or more", "Not sure"]
    assert {o["kind"] for o in opts} == {"answer_f"}
    d = P.entry(c, cfg, TODAY, "f:dropped:102")
    assert [o["id"] for o in d["options"]] == ["not_needed", "someone_else", "no_time", "decided_against", "not_real", "unsure"]
    assert d["options"][-2]["label"] == "It wasn't a real task" and d["later_choices"] == [] and d["evidence_lines"] == []
    for body in ({"option": "done"}, {"option": "keep"}, {"option": "later", "args": {"until": "tomorrow"}}, {"option": "pin"},
                 {"option": "rec"}, {"option": "accept:1"}, {"option": "keep_all"}, {"option": "not_needed"},
                 {"option": "hour", "note": "took longer than I hoped"}):
        r = client.post("/api/review/decide", json=dict(body, key="f:took:101"))
        assert r.status_code == 400, (body, r.json())
    assert rows_of(c) == []
    r = client.post("/api/review/decide", json={"key": "f:took:101", "option": "hour"})
    assert r.status_code == 200, r.json()
    ids = [o["id"] for o in P.entry(c, cfg, TODAY, "f:took:101")["options"]]
    assert ids[-1] == "undecide" and ids[:-1] == list(F.ANSWERS["took"])


def test_an_answer_stages_one_row_and_moves_on(cfg, tmp_path, monkeypatch):
    from factotum.aloud import session as S
    client, c = api(cfg, tmp_path, monkeypatch)
    made(c, cfg, [101, 102])
    begin(c, cfg)
    sid = S.start(c, "Desk")[0]["id"]
    c.commit()
    before = c.execute("SELECT presses FROM aloud_sessions WHERE id = ?", (sid,)).fetchone()[0]
    r = client.post("/api/review/decide", json={"key": "f:took:101", "option": "few_hours"})
    assert r.status_code == 200 and r.json()["keys"] == ["f:took:101"]
    assert rows_of(c) == [("f:took:101", {"task_id": 101, "op": "time_answer", "fields": {"bucket": "few_hours", "how": "review"},
                                          "label": "your time: a few hours"}, "f:took:101")]
    assert r.json()["pass"]["cursor_key"] == "f:took:102"
    assert c.execute("SELECT presses FROM aloud_sessions WHERE id = ?", (sid,)).fetchone()[0] == before + 1


def test_a_second_answer_replaces_the_first(cfg, tmp_path, monkeypatch):
    client, c = api(cfg, tmp_path, monkeypatch)
    made(c, cfg, [101, 102])
    begin(c, cfg)
    assert client.post("/api/review/decide", json={"key": "f:took:101", "option": "hour", "device": "Desk"}).status_code == 200
    assert client.post("/api/review/decide", json={"key": "f:took:101", "option": "day", "device": "Phone"}).status_code == 200
    got = rows_of(c)
    assert len(got) == 1 and got[0][0] == "f:took:101" and got[0][1]["fields"]["bucket"] == "day" and got[0][2] == "f:took:101"
    assert states(c, cfg)["f:took:101"] == "decided"


def test_take_back_and_history_undo(conn, cfg):
    made(conn, cfg, [101, 102])
    task_before = dict(conn.execute("SELECT * FROM tasks WHERE id = 101").fetchone())
    begin(conn, cfg)
    decide(conn, cfg, "f:took:101", "hour")
    assert states(conn, cfg)["f:took:101"] == "decided"
    decide(conn, cfg, "f:took:101", "undecide")
    assert rows_of(conn) == [] and states(conn, cfg)["f:took:101"] in P.UNDECIDED
    decide(conn, cfg, "f:took:101", "hour")
    res = apply_all(conn, cfg)
    t = conn.execute("SELECT bucket, how, batch_id FROM task_time WHERE task_id = 101 AND kind = 'took'").fetchone()
    assert (t[0], t[1], t[2]) == ("hour", "review", res["batch_id"])
    assert P.live(conn) is not None and states(conn, cfg)["f:took:101"] == "decided"
    assert "f:took:101" not in F.waiting_keys(conn, cfg, TODAY)
    assert batches.undo(conn, res["batch_id"])["undone"] is True
    conn.commit()
    assert states(conn, cfg)["f:took:101"] in P.UNDECIDED
    assert "f:took:101" in F.waiting_keys(conn, cfg, TODAY)
    assert dict(conn.execute("SELECT * FROM tasks WHERE id = 101").fetchone()) == task_before


def test_apply_writes_the_answer_with_the_configs_bounds(conn, cfg):
    C.set_(cfg, "stats.time.day_minutes", [480, 720])
    assert definitions.time_bounds(cfg)["day"] != definitions.time_bounds({})["day"]
    made(conn, cfg, [101])
    made(conn, cfg, [102], op="drop")
    edited = {i: conn.execute("SELECT edited_at, outcome FROM tasks WHERE id = ?", (i,)).fetchone()[:] for i in (101, 102)}
    begin(conn, cfg)
    decide(conn, cfg, "f:took:101", "day")
    decide(conn, cfg, "f:dropped:102", "not_needed")
    res = apply_all(conn, cfg)
    assert res["applied"] == 2 and res["ripple_queued"] == []
    lo, hi = conn.execute("SELECT lo_min, hi_min FROM task_time WHERE task_id = 101").fetchone()
    assert (lo, hi) == definitions.time_bounds(cfg)["day"]
    a = conn.execute("SELECT answer, how FROM task_answers WHERE task_id = 102 AND kind = 'dropped'").fetchone()
    assert (a[0], a[1]) == ("not_needed", "review")
    assert {i: conn.execute("SELECT edited_at, outcome FROM tasks WHERE id = ?", (i,)).fetchone()[:] for i in (101, 102)} == edited
    assert conn.execute("SELECT COUNT(*) FROM ripple_queue").fetchone()[0] == 0


def test_an_unsure_answer_has_no_bounds(conn, cfg):
    made(conn, cfg, [101])
    made(conn, cfg, [102], op="drop")
    begin(conn, cfg)
    decide(conn, cfg, "f:took:101", "unsure")
    decide(conn, cfg, "f:dropped:102", "unsure")
    apply_all(conn, cfg)
    r = conn.execute("SELECT bucket, lo_min, hi_min FROM task_time WHERE task_id = 101").fetchone()
    assert (r[0], r[1], r[2]) == ("unsure", None, None)
    assert conn.execute("SELECT answer FROM task_answers WHERE task_id = 102").fetchone()[0] == "unsure"
    assert F.waiting_keys(conn, cfg, TODAY) == []


def test_an_apply_of_answers_alone_marks_the_day_reviewed_and_ends_a_pass_with_nothing_left(conn, cfg):
    from factotum.db import get_settings
    made(conn, cfg, [101, 102])
    v = begin(conn, cfg)
    decide(conn, cfg, "f:took:101", "hour")
    P.move(conn, cfg, TODAY, v["id"], "next", by=BY, from_key="f:took:102")
    conn.commit()
    apply_all(conn, cfg)                                   # one skipped: the pass stays
    assert P.live(conn)["id"] == v["id"]
    P.move(conn, cfg, TODAY, v["id"], "end", by=BY)
    conn.commit()
    assert conn.execute("SELECT end_why FROM walks WHERE id = ?", (v["id"],)).fetchone()[0] == "finished"
    conn.execute("DELETE FROM settings WHERE key = 'state.last_review_at'")
    conn.commit()
    v2 = begin(conn, cfg)
    assert [x["key"] for x in v2["list"]] == ["f:took:102"]
    decide(conn, cfg, "f:took:102", "few_days")
    res = apply_all(conn, cfg)
    assert res["finished"] is True and get_settings(conn).get("state.last_review_at") == TODAY.isoformat()
    assert conn.execute("SELECT end_why FROM walks WHERE id = ?", (v2["id"],)).fetchone()[0] == "applied"


def test_a_followup_whose_task_reopened_is_settled(cfg, tmp_path, monkeypatch):
    client, c = api(cfg, tmp_path, monkeypatch)
    made(c, cfg, [101, 102, 103])
    begin(c, cfg)
    batches.apply(c, [{"op": "reopen", "task_id": 101}], "ui", TODAY)
    c.commit()
    cur = P.view(c, cfg, TODAY)["current"]
    assert cur["key"] == "f:took:101" and cur["settled"] == "It is no longer asked."
    assert cur["item"]["about"]["status"] == "open" and cur["options"] == []
    r = client.post("/api/review/decide", json={"key": "f:took:101", "option": "hour"})
    assert r.status_code == 404 and rows_of(c) == []
    batches.apply(c, [{"op": "time_answer", "task_id": 103, "fields": {"bucket": "hour", "how": "close"}}], "ui", TODAY,
                  time_bounds=definitions.time_bounds(cfg))
    c.commit()
    assert P.entry(c, cfg, TODAY, "f:took:103")["settled"] == "It was answered."
    decide(c, cfg, "f:took:102", "hour")
    apply_all(c, cfg)
    assert P.entry(c, cfg, TODAY, "f:took:102")["settled"] == "Its decision was applied."


def test_a_followup_is_never_grouped_and_never_suggested(conn, cfg):
    C.set_(cfg, "review.group_alike", True)
    C.set_(cfg, "review.recommend", True)
    made(conn, cfg, [101, 102, 103])
    for i in (101, 102, 103):
        conn.execute("UPDATE tasks SET source_key = ? WHERE id = ?", (f"plaud:rec1:{i}", i))
    conn.commit()
    v = begin(conn, cfg)
    assert [x["key"] for x in v["list"]] == fkeys([101, 102, 103])
    for k in fkeys([101, 102, 103]):
        e = P.entry(conn, cfg, TODAY, k)
        assert e["recommendation"] is None and not [o for o in e["options"] if o["id"] == "rec"]


def test_the_tray_summary_counts_answers_only_when_there_are_some(conn, cfg):
    made(conn, cfg, [101, 102])
    begin(conn, cfg)
    assert set(tray.summary(conn)["decisions"]) == {"keep", "done", "drop", "later", "create", "dismiss"}
    decide(conn, cfg, "f:took:101", "hour")
    decide(conn, cfg, "f:took:102", "day")
    assert tray.summary(conn)["decisions"]["answer"] == 2


def test_no_outside_path_stages_an_answer(cfg, tmp_path, monkeypatch):
    from factotum import chat, mcp_server as M
    client, c = api(cfg, tmp_path, monkeypatch)
    made(c, cfg, [7])
    assert not (batches.RECORD_OPS & (set(M.STAGE_OPS) | set(chat.CHAT_OPS)))
    p = tmp_path / "api.db"
    for source in ("connector", "skill"):
        ctx = M.Context(connect(p), cfg, run_dir=tmp_path / "r", writer=lambda: connect(p), source=source)
        with pytest.raises(M.ToolError):
            M.stage_changes(ctx, {"changes": [F.stage_entry("took", 7, "hour")]})
    entry = F.stage_entry("took", 7, "hour")
    r = client.post("/api/tray/ops", json={"ops": [{"put": "f:took:7", "entry": entry, "decides": "f:took:7"}]})
    assert r.status_code == 200
    assert not [k for k, _, d in rows_of(c) if d == "f:took:7"]
    assert client.post("/api/tray/ops", json={"ops": [{"put": "7:time", "entry": entry}]}).status_code == 200
    res = apply_all(c, cfg)                                # rows that decide no follow-up: an Apply leaves their answer out
    assert res["applied"] == 0 and [s["why"] for s in res["skipped"]] == [tray.RECORD_ELSEWHERE] * 2
    assert c.execute("SELECT COUNT(*) FROM task_time").fetchone()[0] == 0
    res = client.post("/api/batches/apply", json={"changes": [entry], "source": "ui"}).json()
    assert res["applied"] == 0 and c.execute("SELECT COUNT(*) FROM task_time").fetchone()[0] == 0


def test_the_list_and_the_settled_screen_name_the_task(conn, cfg):
    made(conn, cfg, [101, 102])
    v = begin(conn, cfg)
    row = next(x for x in v["list"] if x["key"] == "f:took:101")
    assert row["name"] == "Fix the bike 101" and row["why"] == "A question about finished work" and row["due"] is None
    assert row["kind"] == "followup"
    decide(conn, cfg, "f:took:101", "hour")
    apply_all(conn, cfg)
    e = P.entry(conn, cfg, TODAY, "f:took:101")
    assert e["settled"] == "Its decision was applied." and e["item"]["name"] == "Fix the bike 101"
    row = next(x for x in P.view(conn, cfg, TODAY)["list"] if x["key"] == "f:took:101")
    assert row["name"] == "Fix the bike 101" and row["applied"] is True


def test_an_answer_whose_question_went_is_not_written(conn, cfg):
    """Stage 1f's fix pass: an answer staged on Review is written only while its question is still asked (its task in the
    kind's state, within its three weeks, the "how long" switch on), whether or not it is still among today's ten."""
    made(conn, cfg, [101, 103, 104])
    made(conn, cfg, [102], op="drop")
    begin(conn, cfg)
    for key, option in (("f:took:101", "hour"), ("f:dropped:102", "not_needed"), ("f:took:103", "day")):
        decide(conn, cfg, key, option)
    batches.apply(conn, [{"op": "reopen", "task_id": 101}, {"op": "reopen", "task_id": 102}], "ui", TODAY)
    conn.commit()
    res = apply_all(conn, cfg)
    assert [s["why"] for s in res["skipped"]] == [tray.NOT_ASKED] * 2 == ["Not written: that question is no longer asked."] * 2
    assert [r[0] for r in conn.execute("SELECT task_id FROM task_time")] == [103]
    assert conn.execute("SELECT COUNT(*) FROM task_answers").fetchone()[0] == 0
    assert rows_of(conn) == []
    begin(conn, cfg)
    decide(conn, cfg, "f:took:104", "hour")
    C.set_(cfg, "stats.time.ask", False)                   # the "how long" switch turned off before the Apply
    res = apply_all(conn, cfg)
    assert [s["why"] for s in res["skipped"]] == [tray.NOT_ASKED] and rows_of(conn) == []
    assert conn.execute("SELECT COUNT(*) FROM task_time WHERE task_id = 104").fetchone()[0] == 0
