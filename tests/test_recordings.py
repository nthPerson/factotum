"""Task 3: a recording's length, kept when it is synced."""
import pytest

from factotum import plaud, sync_file
from factotum.db import one, rows

from conftest import TODAY
from test_phase3 import GOOD, _fake_plaud, _runner_seq


def test_the_forms_of_a_length():
    D = plaud.duration_seconds
    assert (D("1m39s"), D("45s"), D("1h02m03s"), D("2h5m"), D("90"), D("1h02m"), D("9h99m"), D("99m99s")) == (99, 45, 3723, 7500, 90, 3720, 9 * 3600 + 99 * 60, 99 * 60 + 99)


@pytest.mark.parametrize("text", ["", None, "n/a", "1:39", "-5s", "1m39", "1m39s later", "x" * 40, 99, "m", "h"])
def test_a_length_in_an_unknown_form_is_no_length(text):
    assert plaud.duration_seconds(text) is None


def _run(conn, cfg, tmp_path, monkeypatch, runner, plaud_run, **kw):
    monkeypatch.setattr(sync_file, "RUNS_DIR", tmp_path / "runs")
    return sync_file.run(conn, cfg, subject=None, received=None, plaud_id="of_7a19f5574ec383b17337cc2fc4757834", today=TODAY, runner=runner,
                         plaud_run=plaud_run, notes=lambda *a, **k: "u", calendar=None, sleep=lambda s: None, alert=lambda t, b: None, **kw)


def test_the_length_is_kept_at_a_sync(cfg, conn, tmp_path, monkeypatch):
    plaud_run, _ = _fake_plaud(tmp_path)
    runner, _ = _runner_seq(GOOD)
    _run(conn, cfg, tmp_path, monkeypatch, runner, plaud_run)
    r = one(conn, "SELECT * FROM recordings")
    assert r["ref"] == "of_7a19f5574ec383b17337cc2fc4757834" and r["duration_s"] == 99 and r["start_utc"].startswith("2026-11-02T05:40") and r["seen_at"]


def test_it_is_kept_when_the_claude_run_fails_and_not_in_a_dry_run(cfg, conn, tmp_path, monkeypatch):
    from factotum.claude.runner import RunResult
    plaud_run, _ = _fake_plaud(tmp_path)
    bad = RunResult(False, None, "Sorry.", 0.05, 900, error="no JSON")
    res = _run(conn, cfg, tmp_path, monkeypatch, _runner_seq(bad, bad)[0], plaud_run)
    assert not res["ok"] and one(conn, "SELECT duration_s FROM recordings")["duration_s"] == 99
    conn.execute("DELETE FROM recordings")
    conn.commit()
    _run(conn, cfg, tmp_path, monkeypatch, _runner_seq(GOOD)[0], plaud_run, dry_run=True)
    assert rows(conn, "SELECT * FROM recordings") == []


def test_a_resync_does_not_lose_it(cfg, conn, tmp_path, monkeypatch):
    plaud_run, _ = _fake_plaud(tmp_path)
    _run(conn, cfg, tmp_path, monkeypatch, _runner_seq(GOOD)[0], plaud_run)
    first = one(conn, "SELECT seen_at FROM recordings")["seen_at"]
    rec = sync_file.recording(cfg, {"id": "of_7a19f5574ec383b17337cc2fc4757834", "name": "n"})
    assert rec["duration_s"] is None and rec["start_utc"] is None
    sync_file.keep_recording(conn, rec)
    r = one(conn, "SELECT * FROM recordings")
    assert r["duration_s"] == 99 and r["start_utc"].startswith("2026-11-02") and r["seen_at"] >= first


def test_the_recording_is_kept_even_when_the_files_cannot_be_fetched(cfg, conn, tmp_path, monkeypatch):
    plaud_run, _ = _fake_plaud(tmp_path)

    def broken(cmd, **kw):
        if cmd[1] in ("summary", "transcript"):
            from types import SimpleNamespace
            return SimpleNamespace(returncode=1, stdout="", stderr="down")
        return plaud_run(cmd, **kw)
    res = _run(conn, cfg, tmp_path, monkeypatch, _runner_seq(GOOD)[0], broken)
    assert not res["ok"] and one(conn, "SELECT duration_s FROM recordings")["duration_s"] == 99
