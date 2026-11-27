"""Task stats 1b, Task 2: who wants tagging and when the job runs. Nothing older than the stamp is tagged without a request."""
import copy
import sqlite3
from datetime import timedelta

from factotum import tagging, tags
from factotum.claude.runner import RunResult
from factotum.db import get_settings, log_run, one, set_setting, upsert_task
from test_tagging_run import NOW, Stand, mk, on, plaud, refs_of, all_set, ok  # noqa: F401
from test_tagging_run import _runs_dir  # noqa: F401  (the autouse fixture: run folders under tmp_path)


def test_nothing_older_than_the_stamp_is_tagged_without_a_request(conn, cfg):
    c = on(cfg)
    for tid in (1, 2, 3):
        mk(conn, tid)
    run = Stand()
    assert tagging.job(conn, c, None, runner=run, now_utc=NOW) is None and run.calls == []
    assert get_settings(conn)[tagging.SINCE_KEY] == 3
    mk(conn, 4)
    tagging.job(conn, c, None, runner=run, now_utc=NOW)
    assert len(run.calls) == 1 and len(refs_of(run.calls[0][1])) == 1 and all_set(conn, 4)
    assert not any(all_set(conn, t) for t in (1, 2, 3))
    assert tagging.job(conn, c, None, runner=run, now_utc=NOW) is None and len(run.calls) == 1
    w = tagging.wants(conn, c, now_utc=NOW)
    assert w["arrival"] == [] and w["since_id"] == 3


def test_the_stamp_is_written_once_and_is_zero_on_a_fresh_install(conn, cfg):
    run = Stand()
    tagging.job(conn, cfg, None, runner=run, now_utc=NOW)                  # off: no stamp
    assert tagging.SINCE_KEY not in get_settings(conn)
    c = on(cfg)
    tagging.job(conn, c, None, runner=run, now_utc=NOW)
    assert get_settings(conn)[tagging.SINCE_KEY] == 0
    mk(conn, 1)
    tagging.job(conn, c, None, runner=run, now_utc=NOW)
    mk(conn, 2)
    tagging.due(conn, c, None, now_utc=NOW)
    assert get_settings(conn)[tagging.SINCE_KEY] == 0 and all_set(conn, 1)


def test_a_task_imported_after_the_stamp_is_not_arrival(conn, cfg):
    c = on(cfg)
    set_setting(conn, tagging.SINCE_KEY, 0)
    conn.commit()
    mk(conn, 1)
    conn.execute("INSERT INTO links (task_id, kind, ref, created_at) VALUES (1, 'notion_page', 'abc', '2026-10-01')")
    mk(conn, 2)
    conn.commit()
    assert tagging.wants(conn, c, now_utc=NOW)["arrival"] == [2]


def test_the_queue_finds_a_task_made_by_upsert_task(conn, cfg):
    c = on(cfg)
    set_setting(conn, tagging.SINCE_KEY, 0)
    conn.commit()
    tid = upsert_task(conn, {"name": "Made by a sync", "status": "open", "source": "Plaud", "source_key": "plaud:x:1"})
    conn.commit()
    made = tagging._utc(one(conn, "SELECT created_at FROM tasks WHERE id = ?", (tid,))["created_at"])
    assert tagging.wants(conn, c, now_utc=made + timedelta(minutes=1))["young"] == [tid]
    assert tagging.wants(conn, c, now_utc=made + timedelta(minutes=15))["arrival"] == [tid]


def test_the_delay_and_the_hourly_cap(conn, cfg):
    c = on(cfg, hourly_cap=2)
    set_setting(conn, tagging.SINCE_KEY, 0)
    conn.commit()
    made = NOW - timedelta(minutes=10)
    mk(conn, 1, created_at=made.isoformat())
    mk(conn, 2, created_at=(made - timedelta(hours=1)).isoformat())
    plaud(conn, 1, "of_r"); plaud(conn, 2, "of_r")                          # one recording: it waits for its youngest task
    run = Stand()
    assert tagging.job(conn, c, None, runner=run, now_utc=made + timedelta(minutes=14, seconds=59)) is None and run.calls == []
    assert not tagging.due(conn, c, None, now_utc=made + timedelta(minutes=14))
    assert tagging.due(conn, c, None, now_utc=made + timedelta(minutes=15))
    for _ in range(2):
        log_run(conn, "tagging", 1, ok=True, summary="x", started_at=(NOW - timedelta(minutes=5)).isoformat())
    conn.commit()
    assert tagging.job(conn, c, None, runner=run, now_utc=NOW) is None and run.calls == []          # two runs in the last hour
    assert tagging.job(conn, c, None, runner=run, now_utc=NOW + timedelta(minutes=56)) and len(run.calls) == 1
    assert len(refs_of(run.calls[0][1])) == 2 and tagging.DELAY_MINUTES == 15 and tagging.HOURLY_CAP == 6 and tagging.BATCH == 20


def test_off_or_with_no_type_list_nothing_runs(conn, cfg):
    set_setting(conn, tagging.SINCE_KEY, 0)
    conn.commit()
    mk(conn, 1)
    run = Stand()
    assert tagging.job(conn, cfg, None, runner=run, now_utc=NOW) is None and not tagging.due(conn, cfg, None, now_utc=NOW)
    c = on(cfg)
    c["taxonomy"]["task_types"] = []
    assert tagging.job(conn, c, None, runner=run, now_utc=NOW) is None and not tagging.due(conn, c, None, now_utc=NOW)
    assert run.calls == [] and not all_set(conn, 1)
    assert tagging.run_group(conn, c, [1], runner=run)["ok"] is False and run.calls == []


def test_the_scheduler_runs_one_group_a_tick_and_an_idle_tick_writes_nothing(conn, cfg, monkeypatch):
    from datetime import datetime
    from factotum.claude import runner as R
    from factotum.scheduler import Scheduler
    run = Stand()
    monkeypatch.setattr(R, "run", run)
    c = on(cfg)
    mk(conn, 1)
    s = Scheduler(c, conn, push=lambda *a, **k: None)
    s.tick(datetime(2026, 11, 1, 10, 0))
    assert get_settings(conn)[tagging.SINCE_KEY] == 1 and run.calls == [] and "state.last_run.tags" not in get_settings(conn)
    mk(conn, 2); mk(conn, 3)
    plaud(conn, 2, "of_a"); plaud(conn, 3, "of_b")
    did = s.tick(datetime(2026, 11, 1, 10, 1))
    assert len(run.calls) == 1 and any(d.startswith("tags: 1 task tagged, one recording") for d in did)
    s.tick(datetime(2026, 11, 1, 10, 2))
    assert len(run.calls) == 2 and all_set(conn, 2) and all_set(conn, 3) and not conn.in_transaction
    assert one(conn, "SELECT COUNT(*) AS n FROM runs WHERE kind = 'tags'")["n"] == 0                 # each run logged itself
    assert one(conn, "SELECT COUNT(*) AS n FROM runs WHERE kind = 'tagging'")["n"] == 2


def test_the_job_commits_and_never_holds_the_write_lock(conn, cfg, tmp_path):
    other = sqlite3.connect(tmp_path / "t.db", timeout=0.2)

    def free():
        assert not conn.in_transaction
        other.execute("BEGIN IMMEDIATE")
        other.rollback()
    c = on(cfg)
    run = Stand()
    tagging.job(conn, cfg, None, runner=run, now_utc=NOW); free()                 # off
    tagging.job(conn, c, None, runner=run, now_utc=NOW); free()                   # the stamp written, nothing to run
    mk(conn, 1); mk(conn, 2); mk(conn, 3); mk(conn, 4)
    tagging.job(conn, c, None, runner=Stand(lambda p: ok({"tags": "x"})), now_utc=NOW); free()   # a failed run: split
    tagging.job(conn, c, None, runner=run, now_utc=NOW); free()                   # a pending group, tagged
    tagging.job(conn, c, None, runner=Stand(lambda p: ok({"tags": []})), now_utc=NOW); free()     # nothing answered: split
    tagging.job(conn, c, None, runner=Stand(lambda p: RunResult(False, None, "", 0.0, 0, error="claude: boom")), now_utc=NOW); free()
    tagging.job(conn, c, None, runner=Stand(lambda p: RunResult(False, None, "", 0.0, 0, auth_failed=True, error="auth: x")), now_utc=NOW); free()
    tagging.job(conn, c, None, runner=run, now_utc=NOW); free()                   # unavailable today
    assert tagging.due(conn, c, None, now_utc=NOW) is False; free()
    set_setting(conn, "state.claude.unavailable", None)
    conn.commit()
    c2 = on(cfg, hourly_cap=1)
    tagging.job(conn, c2, None, runner=run, now_utc=NOW); free()                  # capped
    other.close()
