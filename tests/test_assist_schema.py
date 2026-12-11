"""The assistant, stage 2A, Task 4: the session's stage-2 columns and the tables `assistant_seen` and `assistant_read`, added
beside what bb3ab54 (the deployed release) writes, and the aloud mode's six Review tools under their stage-2 names.

The migration only adds (`db.MIGRATIONS`, `db.SCHEMA`; no `VERSIONED` step, `user_version` stays 3): every new column has a
default or may be NULL, so bb3ab54's code, whose INSERTs name only its own columns, runs on the new schema. That is the
rollback (the previous commit and a restart), and it is also what happens at the deploy, when an old service's
`python -m factotum mcp` child runs the new `init_db` before the restart. The tests that run bb3ab54's code do it from a
`git archive bb3ab54` in a subprocess, and skip where git or that commit is missing.

The tool names change in the aloud mode only: the connector's and the skill's `tools/list` are byte for byte bb3ab54's."""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import io
import copy
from pathlib import Path

import pytest

from conftest import FIXTURE, task
from factotum import config as C, db as DB, mcp_server as M, review_pass as P
from factotum.aloud import session as S
from factotum.db import connect, init_db, upsert_task

ROOT = C.ROOT
OLD = "bb3ab54"
D = "2026-11-19"                            # Review's day in the old code's script (a Thursday)

NEW_SESSION_COLS = {                         # name: (type, notnull, default as PRAGMA table_info gives it)
    "mode": ("TEXT", 1, "'review'"), "assist_ok": ("INTEGER", 1, "0"),
    "walk_id": ("INTEGER", 0, None), "list_walk_id": ("INTEGER", 0, None), "list_prev_walk_id": ("INTEGER", 0, None),
    "pending_walk_id": ("INTEGER", 0, None), "focus_heard": ("TEXT", 0, None), "focus_how": ("TEXT", 0, None),
    "misses": ("INTEGER", 1, "0"), "thread_id": ("INTEGER", 0, None), "last_act_json": ("TEXT", 0, None),
    "card_said_json": ("TEXT", 0, None), "page_token_hash": ("TEXT", 0, None), "walks_open": ("INTEGER", 1, "0"),
    "claude_focus": ("TEXT", 0, None), "claude_viewed": ("INTEGER", 0, None)}
SESSION_DEFAULTS = {c: ("review" if c == "mode" else 0 if d == "0" else None) for c, (_, _, d) in NEW_SESSION_COLS.items()}
SEEN_COLS = [("session_id", "INTEGER", 1, 1), ("task_id", "INTEGER", 1, 2), ("how", "TEXT", 1, 0), ("at", "TEXT", 1, 0)]
READ_COLS = [("id", "INTEGER", 0, 1), ("session_id", "INTEGER", 1, 0), ("seq", "INTEGER", 0, 0), ("kind", "TEXT", 1, 0),
             ("label", "TEXT", 1, 0), ("ref", "TEXT", 0, 0), ("at", "TEXT", 1, 0)]
ALOUD_SIX = ("focus_more", "assistant_status", "walk_move", "focus_decide", "focus_undo", "focus_edit")
OLD_SIX = ("review_more", "review_status", "review_next", "review_decide", "review_undo", "review_edit")


def _info(conn, table) -> dict:
    return {r[1]: (r[2], r[3], r[4], r[5]) for r in conn.execute(f"PRAGMA table_info({table})")}


def _env(db=None, **extra) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith("FACTOTUM_")}
    env.update(FACTOTUM_CONFIG=str(FIXTURE), **{k: str(v) for k, v in extra.items()})
    if db is not None:
        env["FACTOTUM_DB"] = str(db)
    return env


# --- bb3ab54's code, from git --------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def old_tree(tmp_path_factory) -> Path:
    """bb3ab54's tree (git archive), or a skip where git or the commit is missing."""
    if shutil.which("git") is None:
        pytest.skip("no git")
    r = subprocess.run(["git", "archive", OLD], cwd=ROOT, capture_output=True)
    if r.returncode != 0:
        pytest.skip(f"{OLD} is not in this repository")
    d = tmp_path_factory.mktemp("bb3ab54")
    with tarfile.open(fileobj=io.BytesIO(r.stdout)) as t:
        t.extractall(d, filter="data")
    return d


# What bb3ab54's code does in a subprocess (its own tree on PYTHONPATH and as the working directory, the tests' config): each
# step's outcome as JSON on the last line of stdout, "ok" or the exception's type and words. `make` builds a file the way the
# deployed service would leave one; `run` is the rollback, the old code on a file the new init_db has migrated.
OLD_SCRIPT = r'''
import json, sys
from datetime import date, datetime
from pathlib import Path
from factotum import config as C, review_mcp as RM, review_pass as P, review_queue, tray
from factotum.aloud import session as S, turns as T
from factotum.db import begin_write, connect, init_db, upsert_task

mode, db, out = sys.argv[1], sys.argv[2], {}
D = date.fromisoformat(sys.argv[3])
review_queue.today = lambda cfg: D
RM._local_now = lambda cfg: datetime(D.year, D.month, D.day, 8, 30)
cfg = C.load(Path(sys.argv[4]))


def step(name, fn):
    try:
        out[name] = ["ok", fn()]
    except Exception as e:                         # noqa: BLE001
        out[name] = ["error", type(e).__name__, str(e)]


def w(fn):
    def go():
        c = connect(db)
        try:
            r = fn(c)
            c.commit()
            return r
        finally:
            c.close()
    return go


def world(c):
    init_db(c)
    for i in range(1, 6):
        upsert_task(c, dict(id=i, name=f"Plain task {i}", project="COMPE 510", status="open", hard=0, mentions=1,
                            created_at="2026-11-18T20:00:00+00:00", edited_at="2026-11-18T20:00:00+00:00", last_mention_at="2026-11-18"))


def turn(text):
    c = connect(db)
    try:
        sid = S.live(c)["id"]
        seq = c.execute("SELECT turn_seq FROM aloud_sessions WHERE id = ?", (sid,)).fetchone()[0] + 1
        front = T.front_seen(c, cfg, D)
        t = S.open_turn(c, sid, seq, front, "typed")
        c.commit()
    finally:
        c.close()
    r = T.take(db, cfg, D, session_id=sid, seq=seq, front=front, presses=t["presses"], by="typed", text=text)
    return {"how": r["how"], "what": r["what"]}


def claude(c):
    sid = S.live(c)["id"]
    begin_write(c)
    S.open_claude(c, sid, 99, 0, T.front_seen(c, cfg, D))
    c.commit()
    opened = S.claude_turn(c, sid)
    S.close_claude(c, sid, 99)
    return [opened is not None, S.claude_turn(c, sid)]


def chat(c):                                   # the thread and the two rows a Claude turn of Review aloud stores (assistant._record)
    from factotum import chat as CH
    th = CH.new_thread(c, "Said aloud")
    begin_write(c)
    c.execute("INSERT INTO chat_messages (thread_id, role, text, created_at, via) VALUES (?, 'user', ?, ?, 'aloud')", (th, "what is it", "2026-11-19T16:30:00+00:00"))
    c.execute("INSERT INTO chat_messages (thread_id, role, text, cost_usd, duration_ms, error, created_at, via) "
              "VALUES (?, 'assistant', ?, ?, ?, ?, ?, 'aloud')", (th, "It is a task.", 0.01, 10, None, "2026-11-19T16:30:01+00:00"))
    return c.execute("SELECT COUNT(*) FROM chat_messages WHERE thread_id = ?", (th,)).fetchone()[0]


if mode == "make":
    step("world", w(world))
    step("pass", w(lambda c: P.begin_or_resume(c, cfg, D, by="page · Desk")["id"]))
    step("start", w(lambda c: S.start(c, "Desk")[0]["id"]))
else:
    step("start", w(lambda c: S.start(c, "Phone")[0]["id"]))
    step("pass", w(lambda c: P.begin_or_resume(c, cfg, D, by="page · Desk")["id"]))
step("move", w(lambda c: [P.move(c, cfg, D, P.live(c)["id"], "next", from_key=P.live(c)["cursor_key"], by="page · Desk")["moved"],
                          P.move(c, cfg, D, P.live(c)["id"], "back", from_key=P.live(c)["cursor_key"], by="page · Desk")["moved"]]))
step("said", w(lambda c: S.said(c, cfg, D, S.live(c)["id"], T.front_seen(c, cfg, D))))
step("keep", lambda: turn("keep"))
step("claude", w(claude))
step("chat", w(chat))
if mode == "run":
    step("apply", w(lambda c: sorted(tray.apply(c, cfg, D, source="review", cause={"applied_by": "page"}))))
    step("stop", w(lambda c: S.stop(c, S.live(c)["id"], "stopped")))
    step("again", w(lambda c: S.start(c, "Desk")[0]["id"]))
    step("end_live", w(lambda c: S.end_live(c, "restart")))
print(json.dumps(out, default=str))
'''


def old_run(old_tree: Path, mode: str, db: Path) -> dict:
    script = old_tree / "_old_script.py"
    script.write_text(OLD_SCRIPT)
    r = subprocess.run([sys.executable, str(script), mode, str(db), D, str(FIXTURE)], cwd=str(old_tree), capture_output=True,
                       text=True, timeout=180, env=_env(PYTHONPATH=str(old_tree)))
    assert r.returncode == 0, r.stderr[-3000:]
    return json.loads(r.stdout.strip().splitlines()[-1])


def _rows(conn, table, cols=None) -> list[dict]:
    cols = cols or list(_info(conn, table))
    return [dict(zip(cols, r)) for r in conn.execute(f"SELECT {', '.join(cols)} FROM {table} ORDER BY rowid")]


def _tables(conn) -> list[str]:
    return [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]


def _schema(conn) -> list:
    return [tuple(r) for r in conn.execute("SELECT type, name, sql FROM sqlite_master ORDER BY type, name")]


# --- the schema ------------------------------------------------------------------------------------------------------

def test_a_fresh_database_has_the_columns_and_tables(conn):
    info = _info(conn, "aloud_sessions")
    for c, (typ, notnull, dflt) in NEW_SESSION_COLS.items():
        assert info[c][:3] == (typ, notnull, dflt), c
    assert _info(conn, "chat_messages")["about"][:3] == ("TEXT", 0, None)
    assert _info(conn, "walks")["own_json"][:3] == ("TEXT", 0, None) and DB.MIGRATIONS["walks"] == {"own_json": "TEXT"}
    assert [(n, *v[:2], v[3]) for n, v in _info(conn, "assistant_seen").items()] == SEEN_COLS
    assert [(n, *v[:2], v[3]) for n, v in _info(conn, "assistant_read").items()] == READ_COLS + [("runs_json", "TEXT", 0, 0),
        ("strangers", "INTEGER", 0, 0)]     # moved on purpose (calendar edit and Talk, 2026-11-28): V3's security round's column; stage 5's column after
    idx = conn.execute("SELECT tbl_name, sql FROM sqlite_master WHERE type = 'index' AND name = 'idx_assistant_read_session'").fetchone()
    assert idx[0] == "assistant_read" and "(session_id)" in idx[1]
    assert DB.schema_version(conn) == 3 == max(m.version for m in DB.VERSIONED)
    # every column any migration adds can be left out of an INSERT: a release before it writes beside it (and never a NOT NULL without one)
    for table, cols in DB.MIGRATIONS.items():
        got = _info(conn, table)
        for c in cols:
            assert got[c][1] == 0 or got[c][2] is not None, (table, c)
    init_db(conn)                                   # again: nothing more to add, nothing changes
    assert _info(conn, "aloud_sessions") == info


def test_a_start_that_names_no_mode_is_todays(conn):
    row, took = S.start(conn, "Desk")
    conn.commit()
    assert took is None and isinstance(row, dict)
    assert {c: row[c] for c in NEW_SESSION_COLS} == SESSION_DEFAULTS
    assert row["mode"] == "review" and row["assist_ok"] == 0 and row["walks_open"] == 0 and row["misses"] == 0
    assert all(row[c] is None for c in ("walk_id", "list_walk_id", "list_prev_walk_id", "pending_walk_id", "thread_id", "page_token_hash"))
    row2, took2 = S.start(conn, "Phone", mode="assist", page_token_hash="h" * 64)
    conn.commit()
    assert took2 == {"id": row["id"], "device": "Desk"}
    assert (row2["mode"], row2["assist_ok"], row2["page_token_hash"], row2["walks_open"]) == ("assist", 1, "h" * 64, 0)
    row3, _ = S.start(conn, "Desk", mode="review")
    conn.commit()
    assert (row3["mode"], row3["assist_ok"], row3["page_token_hash"]) == ("review", 1, None)
    n = conn.execute("SELECT COUNT(*) FROM aloud_sessions").fetchone()[0]
    for bad in ("Review", "assistant", "", 1, ["review"]):
        with pytest.raises(ValueError):
            S.start(conn, "Desk", mode=bad)
        assert not conn.in_transaction                 # refused before anything is written
    assert conn.execute("SELECT COUNT(*) FROM aloud_sessions").fetchone()[0] == n and S.live(conn)["id"] == row3["id"]
    assert S.MODES == ("review", "assist")
    assert S.CLAUDE_COLS.endswith("claude_focus = NULL, claude_viewed = NULL")


def test_a_mode_less_start_runs_bb3ab54s_statements(old_tree, tmp_path):
    """`start(conn, device)` sends SQLite exactly the statements bb3ab54's start sent, on a database each code made itself, but
    for the two Claude columns CLAUDE_COLS gained, cleared where a start ends the session it takes over."""
    probe = r'''
import json, sys
from factotum.aloud import session as S
from factotum.db import connect, init_db
c = connect(sys.argv[1]); init_db(c); c.commit()
seen = []
c.set_trace_callback(seen.append)
S.start(c, "Desk"); c.commit(); S.start(c, "Phone"); c.commit()
c.set_trace_callback(None)
print(json.dumps(seen))
'''
    got = {}
    for name, tree in (("old", old_tree), ("new", ROOT)):
        r = subprocess.run([sys.executable, "-c", probe, str(tmp_path / f"{name}.db")], cwd=str(tree), capture_output=True, text=True,
                           timeout=120, env=_env(PYTHONPATH=str(tree)))
        assert r.returncode == 0, r.stderr[-2000:]
        got[name] = json.loads(r.stdout.strip().splitlines()[-1])
    stamp = __import__("re").compile(r"'\d{4}-\d{2}-\d{2}T[0-9:+.]+'")
    clean = lambda xs: [stamp.sub("'<t>'", x) for x in xs]       # noqa: E731
    gained = ", claude_focus = NULL, claude_viewed = NULL"
    assert sum(gained in x for x in got["new"]) == 1 and not any(gained in x for x in got["old"])
    assert clean([x.replace(gained, "") for x in got["new"]]) == clean(got["old"]) and any("INSERT INTO aloud_sessions" in x for x in got["new"])


# --- bb3ab54's file, migrated; bb3ab54's code on the migrated file ---------------------------------------------------

def _made_by_old(old_tree, tmp_path) -> Path:
    path = tmp_path / "data" / "old.db"
    path.parent.mkdir()
    done = old_run(old_tree, "make", path)
    assert {k: v[0] for k, v in done.items()} == {k: "ok" for k in ("world", "pass", "start", "move", "said", "keep", "claude", "chat")}, done
    assert done["move"][1] == [True, True]
    assert done["keep"][1] == {"how": "matched", "what": "keep"} and done["claude"][1] == [True, None]
    return path


def test_a_database_made_by_bb3ab54_gains_the_columns_and_keeps_its_rows(old_tree, tmp_path):
    path = _made_by_old(old_tree, tmp_path)
    c = sqlite3.connect(path)
    before = {t: (list(_info(c, t)), _rows(c, t)) for t in _tables(c)}
    assert "mode" not in _info(c, "aloud_sessions") and "assistant_seen" not in before and DB.schema_version(c) == 3
    c.close()
    c = connect(path)
    init_db(c)
    c.close()
    c = sqlite3.connect(path)
    try:
        assert DB.schema_version(c) == 3
        assert set(_tables(c)) == set(before) | {"assistant_seen", "assistant_read", "cards", "lookups", "egress", "handoffs", "handoff_tokens",
                                                       "passkeys", "handoff_requests",      # hand-off approval's two
                                                       "stats_days", "stats_day_counts", "stats_day_tasks", "canvas_states", "task_time", "followups", "task_answers", "recordings",
                                                       "assistant_stats",      # task stats 1a's eight; 1v's one (moved on purpose: a new additive table)
                                                       "task_tags", "tag_attempts", "tag_suggestions", "tag_checks",      # task stats 1b's four (moved on purpose)
                                                       "highlights", "stats_publishes", "task_plans",      # task stats 2's two; the planned day's one (moved on purpose: new additive tables)
                                                       "calendar_events",      # the Calendar tab, stage 2 (moved on purpose: a new additive table)
                                                       "runs_open"}      # a Claude run in flight, claude/marks.py (moved on purpose: a new additive table)
        for t, (cols, rows) in before.items():
            assert list(_info(c, t))[:len(cols)] == cols, t                 # the old columns, in their order, then the new
            assert _rows(c, t, cols) == rows, t                             # every row equal on the old columns
        sessions = _rows(c, "aloud_sessions")
        assert sessions and all({k: r[k] for k in NEW_SESSION_COLS} == SESSION_DEFAULTS for r in sessions)
        msgs = _rows(c, "chat_messages")
        assert msgs and all(r["about"] is None for r in msgs)
        walks = _rows(c, "walks")
        assert walks and all(r["own_json"] is None for r in walks) and "own_json" not in before["walks"][0]
        assert _rows(c, "assistant_seen") == [] and _rows(c, "assistant_read") == []
    finally:
        c.close()
    assert not any(p.name == "backups" for p in tmp_path.rglob("*"))         # no data changed, so no copy was made


def test_bb3ab54s_code_runs_on_the_new_schema(old_tree, tmp_path):
    """The rollback: the migrated file under bb3ab54's code. A start (which takes the live session over), said, a pass, a
    typed keep, a Claude turn opened and closed on the session row, a Claude exchange's two chat rows, the tray's Apply, a stop,
    a start again and the restart's end_live: each answers. Values a stage-2 build left in its new columns stay where they
    are (the old code never reads or clears them) and do no harm: the session they are on is ended at the old service's
    start, and every session the old code starts has the defaults."""
    path = _made_by_old(old_tree, tmp_path)
    c = connect(path)
    init_db(c)
    sid = S.live(c)["id"]
    c.execute("UPDATE aloud_sessions SET claude_focus = 'stale-token', claude_viewed = 7, walks_open = 1, mode = 'assist' WHERE id = ?", (sid,))
    c.execute("UPDATE walks SET own_json = '{\"rows\": []}' WHERE ended_at IS NULL")        # what a stage-2 build may leave on Review's walk
    c.commit()
    c.close()
    done = old_run(old_tree, "run", path)
    assert {k: v[0] for k, v in done.items()} == {k: "ok" for k in ("start", "pass", "move", "said", "keep", "claude", "chat", "apply", "stop",
                                                                     "again", "end_live")}, done
    assert done["move"][1] == [True, True]
    assert done["keep"][1] == {"how": "matched", "what": "keep"} and done["claude"][1] == [True, None] and done["chat"][1] == 2
    assert done["end_live"][1] == 1
    c = connect(path)
    try:
        rows = {r["id"]: r for r in _rows(c, "aloud_sessions")}
        assert S.live(c) is None and all(r["ended_at"] for r in rows.values())
        assert (rows[sid]["claude_focus"], rows[sid]["claude_viewed"], rows[sid]["end_why"]) == ("stale-token", 7, "taken_over")
        for r in rows.values():
            if r["id"] > sid:                                               # started by the old code: the defaults
                assert {k: r[k] for k in NEW_SESSION_COLS} == SESSION_DEFAULTS, r["id"]
        row, _ = S.start(c, "Desk")                                         # and forward again: today's start
        c.commit()
        assert {k: row[k] for k in NEW_SESSION_COLS} == SESSION_DEFAULTS
        assert c.execute("SELECT COUNT(*) FROM batches").fetchone()[0] >= 1
        assert c.execute("SELECT own_json FROM walks WHERE kind = 'review' ORDER BY id DESC").fetchone()[0] == '{"rows": []}'   # the old code wrote beside it
    finally:
        c.close()


@pytest.mark.parametrize("cmd", [["aloud-report"], ["view", "most_important"]])
def test_the_read_only_commands_say_a_bb3ab54_file_is_older(old_tree, tmp_path, cmd):
    path = _made_by_old(old_tree, tmp_path)
    c = sqlite3.connect(path)
    schema, version = _schema(c), DB.schema_version(c)
    c.close()
    launch = "from factotum import config as C; C.load_dotenv = lambda *a, **k: False; import runpy; runpy.run_module('factotum', run_name='__main__', alter_sys=True)"
    r = subprocess.run([sys.executable, "-c", launch, *cmd], cwd=str(ROOT), capture_output=True, text=True, timeout=120,
                       env=_env(path, PYTHONPATH=str(ROOT)))
    assert r.returncode == 1 and "older than this code" in r.stdout and "aloud_sessions.mode" in r.stdout, (r.stdout, r.stderr)
    c = sqlite3.connect(path)
    assert _schema(c) == schema and DB.schema_version(c) == version                  # nothing written
    c.close()
    c = connect(path)
    init_db(c)
    c.close()
    r = subprocess.run([sys.executable, "-c", launch, *cmd], cwd=str(ROOT), capture_output=True, text=True, timeout=120,
                       env=_env(path, PYTHONPATH=str(ROOT)))
    assert r.returncode == 0 and "older than this code" not in r.stdout, (r.stdout, r.stderr)


# --- the tool names --------------------------------------------------------------------------------------------------

@pytest.fixture
def live_db(tmp_path, cfg):
    p = tmp_path / "names.db"
    c = connect(p)
    init_db(c)
    for i in range(1, 4):
        upsert_task(c, task(id=i, name=f"Plain task {i}", created_at="2026-11-18T20:00:00+00:00", last_mention_at="2026-11-18"))
    c.commit()
    P.begin_or_resume(c, cfg, P.review_queue.today(cfg), by="page · Desk")
    sid = S.start(c, "Desk")[0]["id"]
    c.execute("UPDATE aloud_sessions SET claude_nonce = 'n' WHERE id = ?", (sid,))
    c.commit()
    c.close()
    return p, sid


def _listed(ctx) -> list[str]:
    return [t["name"] for t in M.dispatch(ctx, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]["tools"]]


def test_the_aloud_mode_names_and_the_connector_keeps_its_own(live_db, tmp_path, cfg):
    p, sid = live_db
    aloud = M.aloud_context(connect(p), cfg, sid, db=str(p), run_dir=tmp_path / "run", nonce="n")
    names = _listed(aloud)
    assert sorted(names) == sorted(M.ASSISTANT_TOOLS) and len(names) == 31 and set(ALOUD_SIX) <= set(names)      # 30 since Task 8, 31 since stage 3's add_task
    assert not set(OLD_SIX) & set(names)
    listing = {t["name"]: t for t in M.dispatch(aloud, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]["tools"]}
    text = json.dumps(listing)
    assert not any(o in text for o in OLD_SIX)             # no description or schema the aloud model reads names an old tool
    by = {t["name"]: t for t in M.TOOLS}
    for new, old in M.ALOUD_NAMES.items():                 # each new name runs the shared tool's function
        assert by[new]["fn"] is by[old]["fn"]
    assert by["focus_edit"]["fn"] is M.focus_edit and "review_edit" not in by
    aloud.conn.close()
    apply_cfg = dict(cfg, server=dict(cfg.get("server") or {}, mcp_writes="apply"))
    for src in ("connector", "skill"):
        for conf in (cfg, apply_cfg):
            ctx = M.Context(connect(p), conf, writer=lambda: connect(p), apply_writes=conf is apply_cfg, source=src)
            theirs = _listed(ctx)
            assert {"review_start", "review_next", "review_more", "review_status", "review_decide", "review_undo"} <= set(theirs)
            assert not set(ALOUD_SIX) & set(theirs) and ("review_apply" in theirs) is (conf is apply_cfg)
            for name in ALOUD_SIX:
                r = M.dispatch(ctx, {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": {}}})["result"]
                assert r["isError"] and r["content"][0]["text"] == f"{name} is not available in this run", (src, name)
            ctx.conn.close()


def test_the_aloud_model_reads_the_new_names_in_a_refusal(live_db, tmp_path, cfg):
    p, sid = live_db
    aloud = M.aloud_context(connect(p), cfg, sid, db=str(p), run_dir=tmp_path / "run", nonce="n")
    r = M.dispatch(aloud, {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "walk_move", "arguments": {"move": "to"}}})["result"]
    assert r["isError"] and r["content"][0]["text"] == "Pass ref: the item to go to, from an earlier answer or from assistant_status with list."
    skill = M.Context(connect(p), cfg, writer=lambda: connect(p), source="skill")
    r = M.dispatch(skill, {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "review_next", "arguments": {"move": "to"}}})["result"]
    assert r["isError"] and r["content"][0]["text"] == M._rv.SAID["need_ref"]          # the skill's words are its own
    aloud.conn.close()
    skill.conn.close()


# The connector's /mcp route and the skill's stdio server, as a client sees them: tools/list's bytes in each mode, under a tree.
WIRE = r'''
import json, os, subprocess, sys
from pathlib import Path
from fastapi.testclient import TestClient
from factotum import config as C
from factotum.api import create_app
from factotum.db import connect, init_db
C.load_dotenv = lambda *a, **k: False
db, out = sys.argv[1], {}
c = connect(db); init_db(c); c.commit(); c.close()
base = C.load(Path(os.environ["FACTOTUM_CONFIG"]))
for mode in ("stage", "apply"):
    c = connect(db)                                   # a Settings row: what the stdio server and the route both read first
    c.execute("INSERT OR REPLACE INTO settings (key, value_json) VALUES ('server.mcp_writes', ?)", (json.dumps(mode),))
    c.commit(); c.close()
    cfg = dict(base, server=dict(base.get("server") or {}, mcp_writes=mode, mcp_http_tools="all"))
    client = TestClient(create_app(cfg, db_path=db))
    r = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, headers={"Authorization": "Bearer s3cret"})
    out["connector_" + mode] = r.content.decode("utf-8")
    launch = "from factotum import config as C; C.load_dotenv = lambda *a, **k: False; import runpy; runpy.run_module('factotum', run_name='__main__', alter_sys=True)"
    msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"}, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}]
    p = subprocess.run([sys.executable, "-c", launch, "mcp"], input="".join(json.dumps(m) + "\n" for m in msgs), capture_output=True,
                       text=True, timeout=60, env=dict(os.environ, FACTOTUM_DB=db))
    out["skill_" + mode] = p.stdout.splitlines()[-1]
print(json.dumps(out))
'''


def _wire(tree: Path, db: Path) -> dict:
    r = subprocess.run([sys.executable, "-c", WIRE, str(db)], cwd=str(tree), capture_output=True, text=True, timeout=300,
                       env=_env(PYTHONPATH=str(tree), FACTOTUM_MCP_TOKEN="s3cret"))
    assert r.returncode == 0, r.stderr[-3000:]
    return json.loads(r.stdout.strip().splitlines()[-1])


def test_the_connectors_and_the_skills_tools_list_is_bb3ab54s_byte_for_byte(old_tree, tmp_path):
    old, new = _wire(old_tree, tmp_path / "old.db"), _wire(ROOT, tmp_path / "new.db")
    assert set(new) == {"connector_stage", "connector_apply", "skill_stage", "skill_apply"}
    for k in new:
        names = [t["name"] for t in json.loads(new[k])["result"]["tools"]]
        assert "review_decide" in names and not set(ALOUD_SIX) & set(names), k
        assert ("review_apply" in names) is k.endswith("apply"), k
        # Task stats 1s added `tasks_stats` on purpose (a read tool for Chat, the connector and the skill): taken out of the new
        # list's bytes, the rest is bb3ab54's byte for byte, and it is the only name added. Never loosened further.
        # Task stats 3 added `stats_resume` on purpose (§19): the names added are exactly these two, both cut out before the
        # byte compare.
        olds = [t["name"] for t in json.loads(old[k])["result"]["tools"]]
        assert [n for n in names if n not in olds] == ["tasks_stats", "stats_resume"] and not {"tasks_stats", "stats_resume"} & set(olds), k
        # The planned day, stage 1, added the `plan` op on purpose: these two entries differ by PLAN_HELP and the enum's `plan`
        # alone; never loosened further. They are cut from both lists before the byte compare.
        cut = ("stage_changes", "apply_changes") if k.endswith("apply") else ("stage_changes",)
        ot, nt = {t["name"]: t for t in json.loads(old[k])["result"]["tools"]}, {t["name"]: t for t in json.loads(new[k])["result"]["tools"]}
        for name in cut:
            o_en, n_en = ot[name]["inputSchema"]["properties"]["changes"]["items"]["properties"]["op"]["enum"], nt[name]["inputSchema"]["properties"]["changes"]["items"]["properties"]["op"]["enum"]
            assert n_en == sorted(o_en + ["plan"]), (k, name)
            assert nt[name]["description"].replace(M.PLAN_HELP, "", 1) == ot[name]["description"], (k, name)
            back = copy.deepcopy(nt[name])                     # the new entry with the two named differences put back is the old entry as a whole
            back["description"] = ot[name]["description"]
            back["inputSchema"]["properties"]["changes"]["items"]["properties"]["op"]["enum"] = o_en
            assert back == ot[name], (k, name)
            assert [n for n in names if n in olds].index(name) == olds.index(name), (k, name)     # the same place once the two added tools are left out
        a, b = _without_tool(_without_tool(new[k], "tasks_stats"), "stats_resume"), old[k]
        for name in cut:
            a, b = _without_tool(a, name), _without_tool(b, name)
        assert a == b, k


def _without_tool(raw: str, name: str) -> str:
    """The wire bytes with one tool's entry (and the comma before it) cut out exactly where it stands."""
    tools = json.loads(raw)["result"]["tools"]
    entry = next(t for t in tools if t["name"] == name)
    for kw in ({}, {"separators": (",", ":")}, {"ensure_ascii": False}, {"ensure_ascii": False, "separators": (",", ":")}):
        text = json.dumps(entry, **kw)
        if raw.count(text) == 1:
            i = raw.index(text)
            for sep in (", ", ","):
                if raw[i - len(sep):i] == sep:
                    return raw[:i - len(sep)] + raw[i + len(text):]
            for sep in (", ", ","):
                if raw[i + len(text):i + len(text) + len(sep)] == sep:
                    return raw[:i] + raw[i + len(text) + len(sep):]
    raise AssertionError(f"{name}'s entry was not found as written")
