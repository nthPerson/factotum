"""Task stats 1a, Task 2: the nightly snapshot and the day's activity counts (factotum/stats_snapshot.py)."""
import json
import sqlite3
from datetime import date, datetime, timedelta, timezone

from conftest import task
from factotum import batches, relations, stats_snapshot as S
from factotum.db import upsert_task

DAY = date(2026, 11, 1)
THREE = ("stats_days", "stats_day_counts", "stats_day_tasks")


def dump(conn, tables):
    return {t: [tuple(r) for r in conn.execute(f"SELECT * FROM {t} ORDER BY rowid")] for t in tables}


def counts(conn, kind="all", scope="all", day=DAY):
    r = conn.execute("SELECT counts_json FROM stats_day_counts WHERE day = ? AND scope_kind = ? AND scope = ?", (day.isoformat(), kind, scope)).fetchone()
    return json.loads(r[0]) if r else None


def world(conn):
    mk = lambda i, **kw: upsert_task(conn, task(id=i, name=f"t{i}", project=kw.pop("project", None), **kw))
    mk(1, due="2026-10-25", hard=1, effort="S", project="COMPE 510")
    mk(2, due="2026-10-26", hard=0, effort="S", project="COMPE 510")
    mk(3, due="2026-11-01", effort="S", project="COMPE 510")
    mk(4, due="2026-11-05", project="COMPE 510")
    mk(5, snoozed_until="2026-11-10", project="COMPE 510")
    mk(6, waiting_on="Ann", project="COMPE 510")
    mk(7); mk(8, top_rank=1); mk(9, longterm=1); mk(10); mk(11); mk(12)
    mk(13, status="done", effort="M", completed_at="2026-10-30T00:00:00+00:00")
    mk(14, status="done", effort="M", completed_at="2026-10-30T00:00:00+00:00")
    for src in (11, 12):
        conn.execute("INSERT INTO relations (src, dst, kind, source, created_at) VALUES (?, 10, 'part_of', 'test', '2026-10-01T00:00:00+00:00')", (src,))
    if True:
        conn.execute("INSERT INTO relations (src, dst, kind, source, created_at) VALUES (7, 8, 'waits_on', 'test', '2026-10-01T00:00:00+00:00')")
    b = conn.execute("INSERT INTO batches (created_at, applied_at, source) VALUES ('2026-10-30T00:00:00+00:00', '2026-10-30T00:00:00+00:00', 'ui')").lastrowid
    conn.execute("INSERT INTO task_time (task_id, kind, bucket, at, how, batch_id) VALUES (13, 'took', 'hour', '2026-10-30T00:00:00+00:00', 'ask', ?)", (b,))
    conn.commit()


def test_once_a_day(conn, cfg):
    world(conn)
    assert S.take(conn, cfg, DAY)
    first = dump(conn, THREE)
    assert S.take(conn, cfg, DAY) is None
    assert dump(conn, THREE) == first
    assert S.take(conn, cfg, DAY + timedelta(days=1))
    assert counts(conn, day=DAY + timedelta(days=1))["open"] == 12


def test_the_counts_of_a_small_world(conn, cfg):
    world(conn)
    S.take(conn, cfg, DAY)
    a = counts(conn)
    want = {"open": 12, "open_firm": 1, "overdue": 1, "slipped": 1, "due_today": 1, "due_7": 2, "later": 1, "waits_person": 1, "waits_task": 1,
            "top": 1, "longterm": 1, "multistep_open": 1, "unsized": 9, "open_by_size": {"XS": 0, "S": 3, "M": 0, "L": 0},
            "finished_time": {"XS": {"answered": 0, "unanswered": 0}, "S": {"answered": 0, "unanswered": 0},
                              "M": {"answered": 1, "unanswered": 1}, "L": {"answered": 0, "unanswered": 0}}, "v": 1}
    for k, v in want.items():
        assert a[k] == v, k
    assert "after_expire" not in a and {"review_queue", "review_reasons", "fading_soon", "last_call", "review_cards", "undecided"} <= set(a)

    def total(kind):
        acc = {}

        def add(into, d):
            for k, v in d.items():
                if isinstance(v, dict):
                    add(into.setdefault(k, {}), v)
                else:
                    into[k] = into.get(k, 0) + v
        for (s,) in conn.execute("SELECT scope FROM stats_day_counts WHERE scope_kind = ? AND day = ?", (kind, DAY.isoformat())):
            add(acc, counts(conn, kind, s))
        return acc
    for kind in ("project", "area"):
        t = total(kind)
        for k in a:
            if k not in ("review_cards", "undecided", "v", "followups_waiting"):
                assert t[k] == a[k], (kind, k)


def test_the_all_row_counts_the_waiting_followups(conn, cfg):
    world(conn)
    mk = lambda i, **kw: upsert_task(conn, task(id=i, name=f"t{i}", effort="L", **kw))
    mk(20, status="dropped", closed_by="ui")
    for tid, kind in ((13, "took"), (14, "took"), (20, "dropped")):
        conn.execute("INSERT INTO followups (kind, task_id, made_at, why) VALUES (?, ?, '2026-10-30T20:00:00+00:00', 'close')", (kind, tid))
    conn.commit()
    S.take(conn, cfg, DAY)
    assert counts(conn)["followups_waiting"] == {"took": 1, "dropped": 1, "tag": 0}    # Task-13 has its time answer; 1t: the tag kind
    assert "followups_waiting" not in counts(conn, "project", "COMPE 510")


def test_a_failed_followup_count_never_fails_the_snapshot(conn, cfg, monkeypatch):
    world(conn)
    def boom(*a, **kw):
        raise sqlite3.OperationalError("no such table: followups")
    monkeypatch.setattr(S.followups, "waiting_all", boom)
    assert S.take(conn, cfg, DAY)
    assert counts(conn)["followups_waiting"] == {"took": 0, "dropped": 0, "tag": 0} and counts(conn)["open"] == 12   # 1t: the tag kind


def test_one_row_per_open_task(conn, cfg):
    world(conn)
    S.take(conn, cfg, DAY)
    ids = {r[0] for r in conn.execute("SELECT task_id FROM stats_day_tasks")}
    assert ids == set(range(1, 13))
    t1 = relations.scored(conn, [dict(conn.execute("SELECT * FROM tasks WHERE id = 1").fetchone())], DAY, cfg)[0]
    assert conn.execute("SELECT score, due_class FROM stats_day_tasks WHERE task_id = 1").fetchone()[:] == (t1["score"], "overdue")


def test_it_writes_no_task_and_no_text(conn, cfg):
    world(conn)
    conn.execute("UPDATE tasks SET name = 'NAMEMARK', context = 'CTXMARK' WHERE id = 3")
    conn.execute("INSERT INTO aloud_sessions (started_at, last_at) VALUES ('2026-10-31T10:00:00+00:00', '2026-10-31T10:00:00+00:00')")
    conn.execute("INSERT INTO aloud_turns (session_id, seq, at, by, heard, how) VALUES (1, 1, '2026-10-31T10:00:00+00:00', 'voice', 'HEARDMARK', 'matched')")
    conn.execute("INSERT INTO cards (kind, made_at, made_by, title) VALUES ('task', '2026-10-31T10:00:00+00:00', 'assistant', 'TITLEMARK')")
    conn.commit()
    before = dump(conn, ("tasks", "batches", "changes", "settings"))
    S.take(conn, cfg, DAY)
    assert dump(conn, ("tasks", "batches", "changes", "settings")) == before
    blob = json.dumps(dump(conn, THREE), default=str)
    assert not any(m in blob for m in ("NAMEMARK", "CTXMARK", "HEARDMARK", "TITLEMARK"))
    assert counts(conn, "activity", "all", date(2026, 10, 31))["turns"]["by"] == {"voice": 1}


def test_it_never_commits(conn, cfg, tmp_path):
    world(conn)
    S.take(conn, cfg, DAY)
    other = sqlite3.connect(conn.execute("PRAGMA database_list").fetchone()[2])
    assert other.execute("SELECT COUNT(*) FROM stats_days").fetchone()[0] == 0
    conn.commit()
    assert other.execute("SELECT COUNT(*) FROM stats_days").fetchone()[0] == 1


def test_an_event_is_counted_on_the_owners_day(conn, cfg):
    cfg["owner"]["timezone"] = "Etc/GMT+8"            # eight hours behind UTC
    conn.execute("INSERT INTO aloud_sessions (started_at, last_at) VALUES ('2026-10-30T10:00:00+00:00', '2026-10-30T10:00:00+00:00')")
    for seq, at in ((1, "2026-10-10T07:59:00+00:00"), (2, "2026-10-10T08:00:00+00:00")):
        conn.execute("INSERT INTO aloud_turns (session_id, seq, at, by, how) VALUES (1, ?, ?, 'tap', 'matched')", (seq, at))
    conn.commit()
    S.take(conn, cfg, DAY)
    assert counts(conn, "activity", "all", date(2026, 10, 9))["turns"]["by"] == {"tap": 1}
    assert counts(conn, "activity", "all", date(2026, 10, 10))["turns"]["by"] == {"tap": 1}


def test_activity_counts_before_the_prunes(conn, cfg):
    from factotum import cards, egress
    conn.execute("INSERT INTO cards (kind, made_at, made_by, title) VALUES ('task', '2026-10-31T10:00:00+00:00', 'assistant', 'c')")
    conn.execute("INSERT INTO egress (at, kind, dest, what, confirmed_by) VALUES ('2026-10-31T10:00:00+00:00', 'lookup', 'd', 'w', 'tap')")
    conn.commit()
    S.take(conn, cfg, DAY)
    conn.commit()
    cards.prune(conn, now=datetime(2026, 12, 30, tzinfo=timezone.utc), keep=1)
    egress.prune(conn, now=datetime(2027, 12, 30, tzinfo=timezone.utc), keep_days=1)
    conn.commit()
    c = counts(conn, "activity", "all", date(2026, 10, 31))
    assert c["cards"]["made"] == {"task": 1} and c["egress"]["kind"] == {"lookup": 1}


def test_a_missed_day_is_a_gap_for_state_and_filled_late_for_events(conn, cfg):
    d1, d4 = date(2026, 11, 1), date(2026, 11, 4)
    S.take(conn, cfg, d1)
    S.take(conn, cfg, d4)
    assert [r[0] for r in conn.execute("SELECT day FROM stats_days ORDER BY day")] == ["2026-11-01", "2026-11-04"]
    assert counts(conn, "activity", "all", date(2026, 11, 2))["late"] is True
    assert counts(conn, "activity", "all", date(2026, 11, 3))["late"] is False
    S.take(conn, cfg, d1 + timedelta(days=60))
    assert counts(conn, "activity", "all", d1 + timedelta(days=5)) is None


def test_the_horizon_follows_the_shortest_keep(conn, cfg):
    assert S.fill_horizon(cfg) == 30
    cfg.setdefault("assistant", {}).setdefault("cards", {})["keep_days"] = 3
    assert S.fill_horizon(cfg) == 2


def _sched(conn, cfg):
    from factotum.scheduler import Scheduler
    cfg["notify"]["ntfy"]["topic"] = "factotum-test"
    return Scheduler(cfg, conn, push=lambda *a, **k: None, mailer=lambda *a, **k: None, calendar=None)


def test_the_job_runs_on_the_line_before_expire(conn, cfg):
    upsert_task(conn, task(id=1, due=None, last_mention_at="2026-10-05", last_offered_at="2026-10-25"))
    conn.commit()
    s = _sched(conn, cfg)
    s.tick(datetime(2026, 11, 1, 3, 31))
    assert conn.execute("SELECT status FROM tasks WHERE id = 1").fetchone()[0] == "faded"
    other = sqlite3.connect(conn.execute("PRAGMA database_list").fetchone()[2])
    assert other.execute("SELECT task_id FROM stats_day_tasks WHERE day = '2026-11-01'").fetchall() == [(1,)]
    assert "after_expire" not in json.loads(other.execute("SELECT counts_json FROM stats_day_counts WHERE scope_kind = 'all'").fetchone()[0])
    assert conn.execute("SELECT value_json FROM settings WHERE key = 'state.last_run.stats_snapshot'").fetchone()[0] in ('"2026-11-01"', "2026-11-01")
    assert conn.execute("SELECT claude FROM runs WHERE kind = 'stats_snapshot'").fetchone()[0] == 0


def test_a_tick_at_nine_does_the_same(conn, cfg):
    upsert_task(conn, task(id=1)); conn.commit()
    _sched(conn, cfg).tick(datetime(2026, 11, 1, 9, 0))
    assert conn.execute("SELECT COUNT(*) FROM stats_days").fetchone()[0] == 1


def test_a_failure_costs_only_itself_and_the_retry_is_marked(conn, cfg, monkeypatch):
    upsert_task(conn, task(id=1, due=None, last_mention_at="2026-10-05", last_offered_at="2026-10-25")); conn.commit()
    real = S.take
    def boom(*a, **k):
        raise RuntimeError("no")
    monkeypatch.setattr(S, "take", boom)
    s = _sched(conn, cfg)
    s.tick(datetime(2026, 11, 1, 3, 31))
    assert conn.execute("SELECT status FROM tasks WHERE id = 1").fetchone()[0] == "faded"
    assert conn.execute("SELECT COUNT(*) FROM settings WHERE key = 'state.last_fail.stats_snapshot'").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM stats_days").fetchone()[0] == 0
    monkeypatch.setattr(S, "take", real)
    s.tick(datetime(2026, 11, 1, 4, 32))
    assert json.loads(conn.execute("SELECT counts_json FROM stats_day_counts WHERE scope_kind = 'all'").fetchone()[0])["after_expire"] is True
