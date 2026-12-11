"""The Plaud trigger's fallback picked an unrelated recording (2026-12-10): when no title matched exactly in the window,
`plaud.locate` took the newest keyword hit whatever its title, and three late mails resolved to recordings other mails
named. Now a fallback hit (a hit whose name is not the mail's title) is refused when the recording is spoken for: Factotum
holds it already (`recordings.ref`, a `plaud_note` link), or another mail the trigger has seen carries its title exactly.
An exact title match is never refused. A caller that passes nothing (the hand-run `sync-file --subject`) is as before."""
from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import pytest

from factotum import plaud, sync_file
from factotum.db import begin_write, now_iso, one

# made-up recordings in the CLI's own layout: id, name, date, length
WINDOW = [
    ("of_00000000000000000000000000000a01", "12-09 Garden committee planning", "2026-12-09"),
    ("of_00000000000000000000000000000a02", "12-10 Committee budget planning", "2026-12-10"),
]
LATE = "[Plaud] 12-01 Committee planning retrospective"          # its own recording is outside the window
RECEIVED = "2026-12-10"


def _fake(recs):
    """The Plaud CLI's `search`: a case-insensitive substring of the name, listed in its layout; `file` gives details."""
    calls = []

    def run_(cmd, **kw):
        calls.append(cmd)
        if cmd[1] == "search":
            kw_ = cmd[2].lower()
            hits = [r for r in recs if kw_ in r[1].lower()]
            out = f'- Searching for "{cmd[2]}"...\n\nMatched {len(hits)} of 40 scanned\n\n' + \
                "".join(f"  {i}  {n}  {d}  3m10s\n" for i, n, d in hits)
            return SimpleNamespace(returncode=0, stdout=out, stderr="")
        if cmd[1] == "file":
            r = next(r for r in recs if r[0] == cmd[2])
            return SimpleNamespace(returncode=0, stdout=f"File Details:\n\n  id:           {r[0]}\n  name:         {r[1]}\n"
                                                         f"  start_at:     {r[2]}T10:00:00\n  duration:     3m10s\n", stderr="")
        raise AssertionError(cmd)
    return run_, calls


def _seen(conn, *subjects):
    begin_write(conn)
    for i, s in enumerate(subjects, start=100):
        conn.execute("INSERT INTO trigger_seen (account, uid, subject, at, ok) VALUES ('box', ?, ?, ?, 1)", (i, s, now_iso()))
    conn.commit()


def _held(conn, rec_id, how="recording"):
    begin_write(conn)
    if how == "recording":
        conn.execute("INSERT INTO recordings (ref, start_utc, duration_s, seen_at) VALUES (?, NULL, 190, ?)", (rec_id, now_iso()))
    else:
        tid = conn.execute("INSERT INTO tasks (name, status, created_at, edited_at) VALUES ('A made-up task', 'open', ?, ?)",
                           (now_iso(), now_iso())).lastrowid
        conn.execute("INSERT INTO links (task_id, kind, ref, label, created_at) VALUES (?, 'plaud_note', ?, 'x', ?)", (tid, rec_id, now_iso()))
    conn.commit()


def test_a_caller_that_passes_nothing_takes_the_newest_hit_as_before(cfg):
    run_, _ = _fake(WINDOW)
    assert plaud.locate(cfg, LATE, RECEIVED, run_=run_).id == WINDOW[1][0]


def test_the_late_mail_whose_neighbours_are_spoken_for_finds_nothing(cfg, conn):
    """The 12-10 case: one neighbour is a recording another mail named, the other is synced already."""
    run_, _ = _fake(WINDOW)
    _seen(conn, "[Plaud] 12-09 Garden committee planning", "[Plaud-AutoFlow] Something else entirely")
    _held(conn, WINDOW[1][0], how="recording")
    assert plaud.locate(cfg, LATE, RECEIVED, run_=run_, taken=sync_file.spoken_for(conn, cfg, LATE)) is None


def test_a_plaud_note_link_counts_as_held(cfg, conn):
    run_, _ = _fake(WINDOW)
    _held(conn, WINDOW[1][0], how="link")
    assert plaud.locate(cfg, LATE, RECEIVED, run_=run_, taken=sync_file.spoken_for(conn, cfg, LATE)).id == WINDOW[0][0]


def test_a_renamed_recording_nothing_else_names_is_still_found(cfg, conn):
    renamed = ("of_00000000000000000000000000000a03", "Committee planning look back", "2026-12-09")
    run_, _ = _fake(WINDOW + [renamed])
    _seen(conn, "[Plaud] 12-09 Garden committee planning")
    _held(conn, WINDOW[1][0])
    assert plaud.locate(cfg, LATE, RECEIVED, run_=run_, taken=sync_file.spoken_for(conn, cfg, LATE)).id == renamed[0]
    # of two that remain, the newest, as today
    newer = ("of_00000000000000000000000000000a04", "Committee planning second take", "2026-12-10")
    run_, _ = _fake(WINDOW + [renamed, newer])
    assert plaud.locate(cfg, LATE, RECEIVED, run_=run_, taken=sync_file.spoken_for(conn, cfg, LATE)).id == newer[0]


def test_an_exact_title_is_found_even_when_held_and_named(cfg, conn):
    own = ("of_00000000000000000000000000000a05", "12-10 Committee budget planning", "2026-12-10")
    run_, _ = _fake([own])
    _held(conn, own[0])
    _seen(conn, "[Plaud] 12-10 Committee budget planning")
    subject = "[Plaud]  12-10 Committee budget  planning"
    assert plaud.locate(cfg, subject, RECEIVED, run_=run_, taken=sync_file.spoken_for(conn, cfg, subject)).id == own[0]


def test_the_title_comparison_strips_every_configured_prefix_and_spaces(cfg, conn):
    run_, _ = _fake(WINDOW)
    _seen(conn, "[plaud-autoflow]   12-09 GARDEN committee planning", "[Plaud] 12-10 Committee budget planning ")
    assert plaud.locate(cfg, LATE, RECEIVED, run_=run_, taken=sync_file.spoken_for(conn, cfg, LATE)) is None


def test_a_subject_never_becomes_a_cli_flag_with_the_check(cfg, conn):
    run_, calls = _fake(WINDOW)
    plaud.locate(cfg, "[Plaud] --output=/tmp/x --committee", RECEIVED, run_=run_, taken=sync_file.spoken_for(conn, cfg, "x"))
    assert calls and all(not c[2].startswith("-") for c in calls)


def _sync(conn, cfg, tmp_path, monkeypatch, **kw):
    monkeypatch.setattr(sync_file, "RUNS_DIR", tmp_path / "runs")
    alerts = []
    run_, _ = _fake(WINDOW)
    res = sync_file.run(conn, cfg, subject=LATE, received=RECEIVED + "T18:00:00+00:00", today=date(2026, 12, 10), plaud_run=run_, calendar=None,
                        runner=lambda *a, **k: pytest.fail("no Claude run for a recording not found"),
                        alert=lambda t, b: alerts.append((t, b)), **kw)
    return res, alerts


def test_the_trigger_path_reports_not_found_as_today(cfg, conn, tmp_path, monkeypatch):
    _seen(conn, "[Plaud] 12-09 Garden committee planning")
    _held(conn, WINDOW[1][0])
    res, alerts = _sync(conn, cfg, tmp_path, monkeypatch, refuse_spoken_for=True)
    assert not res["ok"] and res["error"] == f"no Plaud recording matches the subject within a day of the mail: {LATE!r}"
    assert len(alerts) == 1 and alerts[0][0].startswith("Plaud sync failed")
    row = one(conn, "SELECT ok, error FROM runs WHERE kind = 'sync-file' ORDER BY id DESC LIMIT 1")
    assert row["ok"] == 0 and row["error"].startswith("no Plaud recording matches")
    assert one(conn, "SELECT COUNT(*) AS n FROM recordings")["n"] == 1                              # nothing kept for the refused neighbour


def test_sync_file_run_without_the_flag_is_as_before(cfg, conn, tmp_path, monkeypatch):
    """The hand-run `sync-file --subject` passes nothing: the newest hit is taken (here it fails later, at the files)."""
    _seen(conn, "[Plaud] 12-09 Garden committee planning")
    _held(conn, WINDOW[1][0])
    seen = []
    real = plaud.locate
    monkeypatch.setattr(plaud, "locate", lambda *a, **k: (seen.append(k.get("taken")), real(*a, **k))[1])
    monkeypatch.setattr(plaud, "fetch_files", lambda *a, **k: (_ for _ in ()).throw(plaud.PlaudError("stop here")))
    res, _ = _sync(conn, cfg, tmp_path, monkeypatch)
    assert seen == [None] and not res["ok"] and res["error"] == "plaud: stop here"


def test_the_trigger_handler_asks_for_the_check(cfg, monkeypatch):
    """`__main__`'s trigger handler is the one caller that passes refuse_spoken_for=True."""
    from factotum import __main__ as M, config as C, plaud_trigger
    got = {}

    class Trig:
        def __init__(self, cfg, conn, handler, *, account):
            got["handler"] = handler

        def start(self, imap):
            pass
    monkeypatch.setattr(M, "connect", lambda *a, **k: SimpleNamespace(execute=None))
    monkeypatch.setattr(M, "get_settings", lambda c: {})
    monkeypatch.setattr(C, "effective", lambda cfg, s: {"sources": {"plaud": {"enabled": True}}})
    monkeypatch.setattr(plaud_trigger, "imap_settings", lambda: {"user": "box"})
    monkeypatch.setattr(plaud_trigger, "PlaudTrigger", Trig)
    monkeypatch.setattr(sync_file, "run", lambda conn, cfg, **kw: (got.setdefault("kw", kw), {"ok": False, "error": "x"})[1])
    M._start_plaud_trigger(cfg)
    got["handler"]("[Plaud] A made-up title", "2026-12-10T18:00:00+00:00")
    assert got["kw"]["refuse_spoken_for"] is True and got["kw"]["subject"] == "[Plaud] A made-up title"
