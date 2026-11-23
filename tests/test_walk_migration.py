"""The storage move of the assistant's stage 1 (Task 2): Review's passes live in `walks` / `walk_items`, and migration 3 carries
a database made by 00c6c5a's code (`review_passes` / `review_pass_items`) across, once, exactly.

Every old database here is built by `make_old_db` (00c6c5a's tables, user_version 2) and its passes are made by the frozen
pass (`frozen()`) under `as_old`, so the rows are the old code's own. The "before" answers are read from a copy made with the
backup API (as the product makes its backups) that is never migrated; the original is then migrated by the real `init_db`."""
import json
import sqlite3
import subprocess
import sys
import time
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from factotum import api, db as DB, mcp_server as M, review_pass
from factotum.db import SCHEMA, Migration, connect, init_db, migrate, schema_version

import review_parity as R
from conftest import FIXTURE
from review_parity import D, as_old, frozen, make_old_db, norm, parity_cfg, parity_world, pass_tables

ROOT = Path(__file__).resolve().parent.parent
LATEST = max(m.version for m in DB.VERSIONED)
WALK_COLS = ["id", "kind", "session_id", "parent_id", "view_json", "stepping", "cursor_rev", "day", "started_at", "started_by", "cursor_key",
             "state", "lap", "looked", "rev", "moved_at", "moved_by", "drivers_json", "ended_at", "end_why"]
WALK_ITEM_COLS = ["walk_id", "key", "pos", "kind", "members_json", "added_at", "arrived_at", "passed_at", "passes", "done_batch_id", "read_at"]
OLD_P = list(R.OLD_PASS_COLS)
OLD_I = list(R.OLD_ITEM_COLS)
DESK = "page · Desk"


# --- helpers ------------------------------------------------------------------------------------------------------------

@pytest.fixture
def clock(monkeypatch):
    """Every clock fixed on Review's day (review_parity.freeze), the frozen pass loaded first so its clock is fixed too."""
    frozen()
    day = {"d": D}
    R.freeze(monkeypatch, day)
    return day


def _names(c) -> set[str]:
    return {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type IN ('table', 'index')")}


def _cols(c, table) -> list[str]:
    return [r[1] for r in c.execute(f"PRAGMA table_info({table})")]


def _seq(c, name):
    r = c.execute("SELECT seq FROM sqlite_sequence WHERE name = ?", (name,)).fetchone()
    return r[0] if r else None


def _backups(path: Path, tag: str = "before-v3") -> list[Path]:
    d = path.parent / "backups"
    return sorted(d.glob(f"*{tag}.db")) if d.exists() else []


def _copy(c, dest: Path) -> sqlite3.Connection:
    """A copy through the backup API (never `cp`: the database runs in WAL mode), opened plainly: never migrated."""
    out = sqlite3.connect(str(dest))
    c.backup(out)
    out.close()
    return connect(dest)


def _exact(c, table: str, cols: list[str], order: str) -> list[tuple]:
    """Each value with its storage type and its bytes: a float, a NULL against '' or 0, and JSON text byte for byte."""
    sel = ", ".join(f"typeof({x}), hex({x}), {x}" for x in cols)
    return [tuple(r) for r in c.execute(f"SELECT {sel} FROM {table} ORDER BY {order}")]


def _old_exact(c) -> tuple[list, list]:
    return _exact(c, "review_passes", OLD_P, "id"), _exact(c, "review_pass_items", OLD_I, "pass_id, key")


def _new_exact(c) -> tuple[list, list]:
    return _exact(c, "walks", OLD_P, "id"), _exact(c, "walk_items", ["walk_id"] + OLD_I[1:], "walk_id, key")


def _old_db(tmp_path, cfg, name="old.db"):
    path = tmp_path / name
    c = make_old_db(path)
    pcfg = parity_cfg(cfg)
    ids = parity_world(c, pcfg)
    return path, c, pcfg, ids


def _old(c, fn):
    """`fn()` with every caller on the frozen pass, committed."""
    with as_old(frozen()):
        out = fn()
    c.commit()
    return out


def _restart(path: Path) -> sqlite3.Connection:
    """What a service start does to the database: a connection and init_db (which migrates)."""
    c = connect(path)
    init_db(c)
    return c


def _tool(ctx, name, args=None):
    r = M.dispatch(ctx, {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args or {}}})["result"]
    text = "".join(x["text"] for x in r["content"] if x["type"] == "text")
    return ("error", text) if r["isError"] else ("ok", json.loads(text))


# --- the schema ---------------------------------------------------------------------------------------------------------

def test_a_fresh_database_has_walks_and_no_pass_tables(conn):
    have = _names(conn)
    assert {"walks", "walk_items", "idx_walk_live"} <= have
    assert not {"review_passes", "review_pass_items", "idx_review_pass_live"} & have
    assert _cols(conn, "walks") == WALK_COLS + ["own_json"] and _cols(conn, "walk_items") == WALK_ITEM_COLS
    assert schema_version(conn) == 3 == LATEST
    fks = [tuple(r)[2:5] for r in conn.execute("PRAGMA foreign_key_list(walk_items)")]
    assert fks == [("walks", "walk_id", "id")]


def test_migration_3_on_a_fresh_database_copies_nothing_and_backs_up_nothing(tmp_path):
    p = tmp_path / "fresh.db"
    c = connect(p)
    c.executescript(SCHEMA)
    assert schema_version(c) == 0
    init_db(c)
    assert c.execute("SELECT COUNT(*) FROM walks").fetchone()[0] == 0 and c.execute("SELECT COUNT(*) FROM walk_items").fetchone()[0] == 0
    assert not (tmp_path / "backups").exists() or not list((tmp_path / "backups").iterdir())
    assert schema_version(c) == 3 and _seq(c, "walks") is None


def test_migration_3_drops_empty_old_tables_without_a_backup(tmp_path):
    p = tmp_path / "old.db"
    make_old_db(p).close()
    c = _restart(p)
    assert not {"review_passes", "review_pass_items", "idx_review_pass_live"} & _names(c)
    assert {"walks", "walk_items", "idx_walk_live"} <= _names(c)
    assert _backups(p) == [] and _seq(c, "walks") is None and schema_version(c) == 3
    assert not c.in_transaction


# --- carrying passes ------------------------------------------------------------------------------------------------------

def test_migration_3_copies_an_ended_pass_with_its_ids_and_backs_up_once(tmp_path, cfg, clock):
    path, c, pcfg, _ = _old_db(tmp_path, cfg)
    old = frozen()
    v = _old(c, lambda: old.begin_or_resume(c, pcfg, D, by=DESK))
    _old(c, lambda: old.decide(c, pcfg, D, v["id"], v["cursor_key"], "keep", origin="page", device="Desk", by=DESK))
    _old(c, lambda: old.end(c, v["id"], "finished"))
    before, exact = pass_tables(c), _old_exact(c)
    assert before["passes"][0]["end_why"] == "finished" and before["items"]
    c.close()
    c = _restart(path)
    assert pass_tables(c) == before and _new_exact(c) == exact
    w = c.execute("SELECT kind, session_id, parent_id, view_json, stepping, cursor_rev FROM walks").fetchall()
    assert [tuple(r) for r in w] == [("review", None, None, None, 0, 0)]
    assert {r[0] for r in c.execute("SELECT read_at FROM walk_items")} == {None}
    backups = _backups(path)
    assert len(backups) == 1
    b = sqlite3.connect(str(backups[0]))
    try:
        assert b.execute("PRAGMA user_version").fetchone()[0] == 2 and b.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert pass_tables(b) == before and _old_exact(b) == exact
    finally:
        b.close()
    c.close()
    c = _restart(path)                                           # a second start: nothing runs, nothing is backed up again
    assert len(_backups(path)) == 1 and pass_tables(c) == before and schema_version(c) == 3


def _mid_way(path, c, pcfg, ids):
    """A live pass part way through, made by the old code: Keep on the urgent task (through the tray), the planner's proposal
    on the next accepted (answered), Next from the third (passes 1), two urgent arrivals (positions between two), the
    recording's group in the pass, and what the connector, the skill and Review aloud read out."""
    old = frozen()
    v = _old(c, lambda: old.begin_or_resume(c, pcfg, D, by=DESK))
    assert v["cursor_key"] == "t:2"
    v = _old(c, lambda: old.decide(c, pcfg, D, v["id"], "t:2", "keep", origin="page", device="Desk", by=DESK))
    pid = old.live(c)["id"]
    assert old.view(c, pcfg, D)["cursor_key"] == "t:7"
    _old(c, lambda: old.decide(c, pcfg, D, pid, "t:7", f"accept:{ids['p_ev']}", origin="page", device="Desk", by=DESK))
    assert old.view(c, pcfg, D)["cursor_key"] == "t:8"
    assert _old(c, lambda: old.move(c, pcfg, D, pid, "next", from_key="t:8", by=DESK))["moved"]
    _old(c, lambda: old.move(c, pcfg, D, pid, "continue", by=DESK))
    R.arrive_urgent(c)
    c.commit()
    _old(c, lambda: old.begin_or_resume(c, pcfg, D, by=DESK))          # the resume persists the arrivals
    _old(c, lambda: old.seen(c, pid, "connector", said={"t:2": {"steps": ["keep"]}, "t:7": {}}))
    _old(c, lambda: old.seen(c, pid, "skill", said={"t:8": {"steps": ["keep"], "members": []}}))
    _old(c, lambda: old.seen(c, pid, "aloud", said={"t:9": {}}))
    return pid


def test_migration_3_carries_a_live_pass_mid_way_exactly(tmp_path, cfg, clock):
    path, c, pcfg, ids = _old_db(tmp_path, cfg)
    pid = _mid_way(path, c, pcfg, ids)
    items = {r["key"]: r for r in pass_tables(c)["items"]}
    assert items["t:8"]["passes"] == 1 and items["t:8"]["passed_at"]
    assert items["g:rec:of_aaa"]["kind"] == "group" and json.loads(items["g:rec:of_aaa"]["members_json"]) == [4, 5, 6]
    assert any(i["pos"] != int(i["pos"]) for i in items.values())                 # an arrival placed between two
    old = frozen()
    b = _copy(c, tmp_path / "before.db")
    with as_old(old):
        old_view, old_now, old_more = old.view(b, pcfg, D), old.now(b), old.now_more(b)
        old_said = {d: old.said_by(old.live(b), d) for d in ("page", "connector", "skill", "aloud")}
        old_entries = {k: old.entry(b, pcfg, D, k) for k in items}
    before, exact = pass_tables(b), _old_exact(b)
    c.close()
    c = _restart(path)
    assert schema_version(c) == 3 and pass_tables(c) == before and _new_exact(c) == exact
    assert review_pass.live(c)["id"] == pid
    new_view = review_pass.view(c, pcfg, D)
    assert norm(new_view) == norm(old_view) and new_view == old_view
    assert review_pass.now(c) == old_now and review_pass.now_more(c) == old_more
    assert {d: review_pass.said_by(review_pass.live(c), d) for d in old_said} == old_said
    assert old_said["connector"] and old_said["skill"] and old_said["aloud"]
    assert {k: review_pass.entry(c, pcfg, D, k) for k in items} == old_entries
    assert b.execute("PRAGMA user_version").fetchone()[0] == 2               # the copy was never migrated
    b.close()


def test_the_tray_and_aloud_rows_are_untouched_by_the_migration(tmp_path, cfg, clock):
    path, c, pcfg, ids = _old_db(tmp_path, cfg)
    old = frozen()
    v = _old(c, lambda: old.begin_or_resume(c, pcfg, D, by=DESK))
    _old(c, lambda: old.decide(c, pcfg, D, v["id"], "t:2", "keep", origin="page", device="Desk", by=DESK))
    c.execute("INSERT INTO aloud_sessions (started_at, device, pass_id, last_at, items_read) VALUES (?, 'Phone', ?, ?, 1)",
              ("2026-11-19T16:30:00+00:00", v["id"], "2026-11-19T16:31:00+00:00"))
    sid = c.execute("SELECT MAX(id) FROM aloud_sessions").fetchone()[0]
    c.execute("INSERT INTO aloud_read (session_id, key, at) VALUES (?, 't:2', '2026-11-19T16:30:30+00:00')", (sid,))
    c.commit()
    tables = ("tray", "tray_rev", "aloud_sessions", "aloud_read")

    def dump(conn):
        return {t: _exact(conn, t, _cols(conn, t), "rowid") for t in tables}
    before = dump(c)
    assert before["tray"] and before["aloud_sessions"]
    c.close()
    c = _restart(path)
    assert dump(c) == before
    assert c.execute("SELECT kind FROM walks WHERE id = (SELECT pass_id FROM aloud_sessions WHERE id = ?)", (sid,)).fetchone()[0] == "review"


@pytest.mark.parametrize("old_seq, want", [(7, 7), (3, 5), (None, 5)])
def test_new_walks_continue_the_old_numbering(tmp_path, cfg, clock, old_seq, want):
    """Five passes, the second deleted (a gap stays a gap); the old sequence above the largest id (7), below it (3: never
    trusted) or missing: walks' sequence is the larger of the two, and a new walk takes the next number."""
    path, c, pcfg, _ = _old_db(tmp_path, cfg)
    old = frozen()
    for _ in range(5):
        _old(c, lambda: old.begin_or_resume(c, pcfg, D, by=DESK, fresh=True))
    c.execute("DELETE FROM review_pass_items WHERE pass_id = 2")
    c.execute("DELETE FROM review_passes WHERE id = 2")
    if old_seq is None:
        c.execute("DELETE FROM sqlite_sequence WHERE name = 'review_passes'")
    else:
        c.execute("UPDATE sqlite_sequence SET seq = ? WHERE name = 'review_passes'", (old_seq,))
    c.commit()
    before = pass_tables(c)
    c.close()
    c = _restart(path)
    assert [p["id"] for p in pass_tables(c)["passes"]] == [1, 3, 4, 5] and pass_tables(c) == before
    assert _seq(c, "walks") == want and _seq(c, "review_passes") is None
    v = review_pass.begin_or_resume(c, pcfg, D, by=DESK, fresh=True)
    c.commit()
    assert v["id"] == want + 1


def test_migration_3_copies_values_exactly(tmp_path):
    """Raw rows with the awkward values: a position a hair above 3, JSON with its own spacing and a non-ASCII letter, NULL
    beside '' and 0, ids with gaps, the old sequence kept."""
    p = tmp_path / "old.db"
    c = make_old_db(p)
    drivers = '{"connector":  {"said": {"t:1": {}}, "tray_rev": 3},"x":"é"}'
    c.executemany("INSERT INTO review_passes (id, day, started_at, started_by, cursor_key, state, lap, looked, rev, moved_at, moved_by, "
                  "drivers_json, ended_at, end_why) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                  [(2, "2026-11-17", "2026-11-17T08:00:00+00:00", None, None, "end", 1, 0, 1, None, None, None, "2026-11-17T09:00:00+00:00", "finished"),
                   (5, "2026-11-18", "2026-11-18T08:00:00+00:00", "", "t:1", "item", 3, 2, 41, "", "connector", "", "2026-11-18T09:00:00+00:00", "replaced"),
                   (9, "2026-11-19", "2026-11-19T08:00:00.123456+00:00", "page · Desk", "g:rec:of_aaa", "checkpoint", 2, 0, 17,
                    "2026-11-19T08:01:00+00:00", "skill", drivers, None, None)])
    c.executemany("INSERT INTO review_pass_items (pass_id, key, pos, kind, members_json, added_at, arrived_at, passed_at, passes, done_batch_id) "
                  "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                  [(9, "t:1", 1.0, "task", None, "2026-11-19T08:00:00+00:00", None, "", 0, None),
                   (9, "t:2", 3.0000000000000004, "task", None, "2026-11-19T08:00:00+00:00", "2026-11-19T08:00:01+00:00", None, 2, 17),
                   (9, "g:rec:of_aaa", 2.5, "group", "[4, 5,6]", "2026-11-19T08:00:00+00:00", "", None, 0, 0),
                   (9, "s:12", 1e-300, "card", "", "2026-11-19T08:00:00+00:00", None, None, 0, None),
                   (5, "t:1", 1.0000001, "task", "null", "2026-11-18T08:00:00+00:00", None, None, 0, None)])
    c.execute("UPDATE sqlite_sequence SET seq = 12 WHERE name = 'review_passes'")
    c.commit()
    exact = _old_exact(c)
    c.close()
    c = _restart(p)
    assert _new_exact(c) == exact
    assert c.execute("SELECT pos FROM walk_items WHERE key = 't:2'").fetchone()[0] == 3.0000000000000004
    assert c.execute("SELECT hex(drivers_json) FROM walks WHERE id = 9").fetchone()[0] == drivers.encode().hex().upper()
    assert c.execute("SELECT members_json FROM walk_items WHERE key = 'g:rec:of_aaa'").fetchone()[0] == "[4, 5,6]"
    assert [r[0] for r in c.execute("SELECT id FROM walks ORDER BY id")] == [2, 5, 9] and _seq(c, "walks") == 12
    assert [tuple(r) for r in c.execute("SELECT typeof(started_by), typeof(moved_at), typeof(drivers_json) FROM walks ORDER BY id")] == \
        [("null", "null", "null"), ("text", "text", "text"), ("text", "text", "text")]
    assert [tuple(r) for r in c.execute("SELECT id FROM walks WHERE ended_at IS NULL")] == [(9,)]


def _hand_built(p: Path, pass_ddl: str, item_ddl: str) -> sqlite3.Connection:
    """A version-2 database whose pass tables are written by hand (another shape than 00c6c5a's)."""
    c = connect(p)
    init_db(c)
    c.executescript("DROP INDEX IF EXISTS idx_walk_live; DROP TABLE IF EXISTS walk_items; DROP TABLE IF EXISTS walks;")
    c.executescript(pass_ddl + item_ddl)
    c.execute("PRAGMA user_version = 2")
    c.commit()
    return c


def test_a_column_the_old_table_lacks_takes_its_default_and_an_unknown_one_is_ignored(tmp_path):
    """No column of the two tables was ever added by ALTER (both shipped whole in e67ff63), so this is a shape no real
    database has: the copy is by name, a column missing from the old table takes the new one's default, one the new table
    lacks is left behind, and nothing is copied by position."""
    p = tmp_path / "odd.db"
    c = _hand_built(p, "CREATE TABLE review_passes (colour TEXT, id INTEGER PRIMARY KEY AUTOINCREMENT, day TEXT NOT NULL, rev INTEGER NOT NULL DEFAULT 1, "
                       "started_at TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'item', cursor_key TEXT, ended_at TEXT, end_why TEXT);",
                    "CREATE TABLE review_pass_items (weight REAL, key TEXT NOT NULL, pass_id INTEGER NOT NULL REFERENCES review_passes(id), "
                    "kind TEXT NOT NULL, pos REAL NOT NULL, added_at TEXT NOT NULL, passes INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (pass_id, key));")
    c.execute("INSERT INTO review_passes (colour, id, day, rev, started_at, state, cursor_key) VALUES ('red', 4, '2026-11-19', 6, "
              "'2026-11-19T08:00:00+00:00', 'checkpoint', 't:3')")
    c.execute("INSERT INTO review_pass_items (weight, key, pass_id, kind, pos, added_at, passes) VALUES (9.5, 't:3', 4, 'task', 2.5, "
              "'2026-11-19T08:00:00+00:00', 3)")
    c.commit()
    c.close()
    c = _restart(p)
    w = dict(zip(WALK_COLS, c.execute(f"SELECT {', '.join(WALK_COLS)} FROM walks").fetchone()))
    assert w == {"id": 4, "kind": "review", "session_id": None, "parent_id": None, "view_json": None, "stepping": 0, "cursor_rev": 0,
                 "day": "2026-11-19", "started_at": "2026-11-19T08:00:00+00:00", "started_by": None, "cursor_key": "t:3", "state": "checkpoint",
                 "lap": 1, "looked": 0, "rev": 6, "moved_at": None, "moved_by": None, "drivers_json": None, "ended_at": None, "end_why": None}
    i = dict(zip(WALK_ITEM_COLS, c.execute(f"SELECT {', '.join(WALK_ITEM_COLS)} FROM walk_items").fetchone()))
    assert i == {"walk_id": 4, "key": "t:3", "pos": 2.5, "kind": "task", "members_json": None, "added_at": "2026-11-19T08:00:00+00:00",
                 "arrived_at": None, "passed_at": None, "passes": 3, "done_batch_id": None, "read_at": None}
    assert "review_passes" not in _names(c) and schema_version(c) == 3


def test_passes_ended_every_way_keep_their_end_and_one_live_review_walk_is_admitted(tmp_path, cfg, clock):
    path = tmp_path / "old.db"
    c = make_old_db(path)
    pcfg = parity_cfg(cfg)
    old = frozen()
    v = _old(c, lambda: old.begin_or_resume(c, pcfg, D, by=DESK))                  # no tasks yet: an empty pass
    assert v["state"] == "empty"
    _old(c, lambda: old.begin_or_resume(c, pcfg, D + timedelta(days=1), by=DESK))   # the next day: the first ends another_day
    parity_world(c, pcfg)
    _old(c, lambda: old.begin_or_resume(c, pcfg, D, by=DESK))                       # back on D: the second ends another_day
    _old(c, lambda: old.begin_or_resume(c, pcfg, D, by=DESK, fresh=True))           # replaced
    pid = old.live(c)["id"]
    _old(c, lambda: old.move(c, pcfg, D, pid, "end", by=DESK))                      # finished
    v = _old(c, lambda: old.begin_or_resume(c, pcfg, D, by=DESK))
    _old(c, lambda: old.end(c, v["id"], "applied"))                                 # applied
    _old(c, lambda: old.begin_or_resume(c, pcfg, D, by=DESK))                       # the live one
    before = pass_tables(c)
    assert [(p["state"], p["end_why"]) for p in before["passes"]][:2] == [("empty", "another_day"), ("empty", "another_day")]
    assert [p["end_why"] for p in before["passes"]] == ["another_day", "another_day", "replaced", "finished", "applied", None]
    assert all(p["ended_at"] for p in before["passes"][:5])
    c.close()
    c = _restart(path)
    assert pass_tables(c) == before
    assert c.execute("SELECT COUNT(*) FROM walks WHERE kind = 'review' AND ended_at IS NULL").fetchone()[0] == 1
    ins = "INSERT INTO walks (kind, session_id, day, started_at, ended_at) VALUES (?, ?, '2026-11-19', '2026-11-19T08:00:00+00:00', ?)"
    with pytest.raises(sqlite3.IntegrityError):
        c.execute(ins, ("review", None, None))
    with pytest.raises(sqlite3.IntegrityError):
        c.execute(ins, ("review", 0, None))                                         # IFNULL(session_id, 0): 0 is the shared one
    c.execute(ins, ("review", None, "2026-11-19T09:00:00+00:00"))                     # an ended one is admitted
    c.execute(ins, ("review", 3, None))                                               # a session's own (stage 2)
    c.execute(ins, ("list", None, None))                                              # another kind
    c.rollback()


def test_review_reads_only_its_own_kind_of_walk(tmp_path, cfg, clock):
    """`live` is the shared live walk of kind review; `_row` refuses a walk of another kind as no review; a walk of another
    kind, of a session, or an ended review walk with a higher id is never taken for the pass."""
    path, c, pcfg, _ = _old_db(tmp_path, cfg)
    old = frozen()
    v = _old(c, lambda: old.begin_or_resume(c, pcfg, D, by=DESK))
    c.close()
    c = _restart(path)
    ins = "INSERT INTO walks (kind, session_id, day, started_at, ended_at) VALUES (?, ?, ?, '2026-11-19T08:00:00+00:00', ?)"
    c.execute(ins, ("review", None, D.isoformat(), "2026-11-19T09:00:00+00:00"))
    c.execute(ins, ("review", 3, D.isoformat(), None))
    other = c.execute(ins, ("list", None, D.isoformat(), None)).lastrowid
    c.execute("INSERT INTO walk_items (walk_id, key, pos, kind, added_at) VALUES (?, 't:1', 1, 'task', '2026-11-19T08:00:00+00:00')", (other,))
    c.commit()
    assert review_pass.live(c)["id"] == v["id"] and review_pass.now(c)["pass_id"] == v["id"]
    assert review_pass.view(c, pcfg, D)["id"] == v["id"]
    with pytest.raises(review_pass.NoPass, match=f"no review {other}"):
        review_pass.move(c, pcfg, D, other, "first", by=DESK)
    c.rollback()
    client = TestClient(api.create_app(pcfg, db_path=str(path)))
    r = client.post(f"/api/review/pass/{other}/move", json={"to": "first", "device": "Desk"})
    assert r.status_code == 404 and r.json() == {"detail": f"no review {other}"}
    assert client.get("/api/review/pass/now").json()["pass_id"] == v["id"]


# --- refusing, and a failure part way ---------------------------------------------------------------------------------------

def test_migration_3_refuses_a_walks_table_that_holds_rows(tmp_path, cfg, clock):
    path, c, pcfg, _ = _old_db(tmp_path, cfg)
    old = frozen()
    _old(c, lambda: old.begin_or_resume(c, pcfg, D, by=DESK))
    c.executescript(SCHEMA)                                       # the new tables beside the old, as a start makes them
    c.execute("INSERT INTO walks (kind, day, started_at, ended_at) VALUES ('review', '2026-11-18', '2026-11-18T08:00:00+00:00', '2026-11-18T09:00:00+00:00')")
    c.commit()
    before, exact = pass_tables(c), _old_exact(c)
    assert before["items"]
    c.close()
    c = connect(path)
    with pytest.raises(RuntimeError, match="^walks already holds rows; migration 3 copies into empty tables only$"):
        init_db(c)
    assert not c.in_transaction and schema_version(c) == 2
    assert pass_tables(c) == before and _old_exact(c) == exact
    assert c.execute("SELECT COUNT(*) FROM walks").fetchone()[0] == 1 and c.execute("SELECT COUNT(*) FROM walk_items").fetchone()[0] == 0
    assert "idx_review_pass_live" in _names(c)


def test_migration_3_refuses_walk_items_that_hold_rows(tmp_path, cfg, clock):
    path, c, pcfg, _ = _old_db(tmp_path, cfg)
    old = frozen()
    _old(c, lambda: old.begin_or_resume(c, pcfg, D, by=DESK))
    c.executescript(SCHEMA)
    c.execute("PRAGMA foreign_keys = OFF")
    c.execute("INSERT INTO walk_items (walk_id, key, pos, kind, added_at) VALUES (77, 't:1', 1, 'task', '2026-11-18T08:00:00+00:00')")
    c.commit()
    before = pass_tables(c)
    c.close()
    c = connect(path)
    with pytest.raises(RuntimeError, match="^walk_items already holds rows"):
        init_db(c)
    assert not c.in_transaction and schema_version(c) == 2 and pass_tables(c) == before


def test_a_failure_after_the_drops_puts_the_old_tables_back(tmp_path, cfg, clock):
    """DROP TABLE inside migrate's transaction is undone by its rollback: a failure after migration 3 has copied and dropped
    leaves the old tables, their rows, their index and their sequence, no walks rows, and user_version 2."""
    path, c, pcfg, ids = _old_db(tmp_path, cfg)
    pid = _mid_way(path, c, pcfg, ids)
    before, exact, seq = pass_tables(c), _old_exact(c), _seq(c, "review_passes")
    c.close()
    c = connect(path)
    c.executescript(SCHEMA)

    def then_fail(conn):
        DB._migration_3(conn)
        assert "review_passes" not in _names(conn) and pass_tables(conn) == before      # copied and dropped, inside the transaction
        raise RuntimeError("after the drops")
    with pytest.raises(RuntimeError, match="after the drops"):
        migrate(c, [Migration(3, "Review's passes become walks", then_fail, DB._migration_3_needs_backup)])
    assert not c.in_transaction and schema_version(c) == 2
    assert {"review_passes", "review_pass_items", "idx_review_pass_live"} <= _names(c)
    assert pass_tables(c) == before and _old_exact(c) == exact and _seq(c, "review_passes") == seq
    assert c.execute("SELECT COUNT(*) FROM walks").fetchone()[0] == 0 and _seq(c, "walks") is None
    c.close()
    c = _restart(path)                                            # and the next start carries it across
    assert schema_version(c) == 3 and pass_tables(c) == before and review_pass.live(c)["id"] == pid


# --- the commands that only read ---------------------------------------------------------------------------------------------

READERS = (["aloud-report"], ["links-check"], ["effective"], ["view", "most_important"])


def test_the_read_only_commands_never_migrate_a_version_2_database(tmp_path, cfg, clock):
    path, c, pcfg, _ = _old_db(tmp_path, cfg)
    old = frozen()
    _old(c, lambda: old.begin_or_resume(c, pcfg, D, by=DESK))
    before, exact = pass_tables(c), _old_exact(c)
    c.close()
    env = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "FACTOTUM_DB": str(path), "FACTOTUM_CONFIG": str(FIXTURE), "PYTHONPATH": str(ROOT)}
    for argv in READERS:
        r = subprocess.run([sys.executable, "-m", "factotum", *argv], cwd=ROOT, env=env, capture_output=True, text=True, timeout=120)
        assert r.returncode in (0, 1), (argv, r.stdout[-500:], r.stderr[-1500:])
        c = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            assert c.execute("PRAGMA user_version").fetchone()[0] == 2, argv
            assert pass_tables(c) == before and _old_exact(c) == exact, argv
            assert "walks" not in _names(c), argv
        finally:
            c.close()


def test_the_read_only_commands_work_on_a_migrated_database(tmp_path, cfg, clock, monkeypatch, capsys):
    from factotum import __main__ as MAIN
    path, c, pcfg, _ = _old_db(tmp_path, cfg)
    old = frozen()
    _old(c, lambda: old.begin_or_resume(c, pcfg, D, by=DESK))
    c.close()
    _restart(path).close()
    monkeypatch.setenv("FACTOTUM_DB", str(path))
    monkeypatch.setenv("FACTOTUM_CONFIG", str(FIXTURE))
    for argv in READERS:
        assert MAIN.main(list(argv)) == 0, argv
        out = capsys.readouterr().out
        assert "older than this code" not in out and "not migrated" not in out, argv


# --- across the deploy ---------------------------------------------------------------------------------------------------------

def test_a_phone_following_across_the_deploy_sees_the_same_pass(tmp_path, cfg, clock):
    """The phone holds the pass's id, rev, state and cursor from before the restart; after it the follow reads the same four
    (so it neither redraws nor calls the pass ended), and its next Next moves as the old code would have moved it."""
    path, c, pcfg, _ = _old_db(tmp_path, cfg)
    old = frozen()
    v = _old(c, lambda: old.begin_or_resume(c, pcfg, D, by="page · Phone"))
    _old(c, lambda: old.move(c, pcfg, D, v["id"], "next", from_key="t:2", by="page · Phone"))
    with as_old(old):
        v = old.view(c, pcfg, D)
    assert v["cursor_key"] == "t:7"
    b = _copy(c, tmp_path / "before.db")                        # the old code's next Next, on a copy that is never migrated
    with as_old(old):
        moved = old.move(b, pcfg, D, v["id"], "next", from_key=v["cursor_key"], by="page · Phone")
        b.commit()
        want = dict(moved, **{"pass": old.view(b, pcfg, D)})
    b.close()
    c.close()
    client = TestClient(api.create_app(pcfg, db_path=str(path)))  # the service's start: init_db migrates
    assert schema_version(client.app.state.conn) == 3 and _backups(path)
    n = client.get("/api/review/pass/now").json()
    assert (n["pass_id"], n["rev"], n["state"], n["cursor_key"]) == (v["id"], v["rev"], v["state"], v["cursor_key"])
    r = client.post(f"/api/review/pass/{v['id']}/move", json={"to": "next", "from": v["cursor_key"], "device": "Phone"})
    assert r.status_code == 200 and r.json()["moved"]
    assert norm(r.json()) == norm(json.loads(json.dumps(want)))


def test_the_connectors_said_record_survives_the_migration(tmp_path, cfg, clock):
    """What the connector read out before the restart counts after it: a decision on an item it read is staged at once, one on
    an item it never read is read back first ("not looked at yet"), as on a database the new code made and never migrated. (The
    item never read is the last task of the list: a decision reads out the item after it, which is then read.)"""
    def run(new: bool):
        sub = tmp_path / ("new" if new else "old")
        sub.mkdir()
        path = sub / "f.db"
        if new:
            c = connect(path)
            init_db(c)
        else:
            c = make_old_db(path)
        pcfg = parity_cfg(cfg)
        parity_world(c, pcfg)
        c.close()
        ctx = M.Context(connect(path), pcfg, writer=lambda: connect(path), apply_writes=True, source="connector", today=D)
        if new:
            s1, a1 = _tool(ctx, "review_start")
            s2, a2 = _tool(ctx, "review_next", {"move": "next", "from": a1["item"]["ref"]})
        else:
            with as_old(frozen()):
                s1, a1 = _tool(ctx, "review_start")
                s2, a2 = _tool(ctx, "review_next", {"move": "next", "from": a1["item"]["ref"]})
        assert (s1, s2) == ("ok", "ok")
        a, b_ = a1["item"]["ref"], a2["item"]["ref"]
        ctx.conn.close()
        if not new:
            _restart(path).close()
        c = connect(path)
        v = review_pass.view(c, pcfg, D)
        never = [x["key"] for x in v["list"] if x["state"] in ("waiting", "passed") and x["key"] not in (a, b_) and x["key"].startswith("t:")][-1]
        c.close()
        ctx = M.Context(connect(path), pcfg, writer=lambda: connect(path), apply_writes=True, source="connector", today=D)
        out = (_tool(ctx, "review_decide", {"ref": b_, "decision": "keep"}), _tool(ctx, "review_decide", {"ref": never, "decision": "keep"}))
        ctx.conn.close()
        return (a, b_, never), out
    (refs_old, out_old), (refs_new, out_new) = run(False), run(True)
    assert refs_old == refs_new
    (s_read, read), (s_never, unread) = out_old
    assert s_read == "ok" and read["status"] == "staged" and "not looked at yet" not in json.dumps(read)
    assert s_never == "ok" and read["status"] != unread["status"] and "not looked at yet" in json.dumps(unread)
    tokenless = lambda out: [[st, {k: v for k, v in a.items() if k != "confirm"}] for st, a in out]   # noqa: E731  (one counter for both runs)
    assert norm(tokenless(out_old)) == norm(tokenless(out_new))


def test_old_code_on_a_migrated_database_loses_only_the_cursor(tmp_path, cfg, clock):
    """Rolling the code back after the migration: 00c6c5a's start makes its tables again (empty), its Review begins a new
    pass numbered 1, the tray's rows still decide their items, and the walks are left as they were."""
    path, c, pcfg, _ = _old_db(tmp_path, cfg)
    old = frozen()
    v = _old(c, lambda: old.begin_or_resume(c, pcfg, D, by=DESK))
    _old(c, lambda: old.decide(c, pcfg, D, v["id"], "t:2", "keep", origin="page", device="Desk", by=DESK))
    c.close()
    c = _restart(path)
    walks, tray_rows = _new_exact(c), _exact(c, "tray", _cols(c, "tray"), "rowid")
    c.executescript(R.FROZEN_SQL.read_text())                    # the old SCHEMA's part, as 00c6c5a's init_db runs it
    with as_old(old):
        w = old.begin_or_resume(c, pcfg, D, by=DESK)
        c.commit()
        assert w["id"] == 1 and w["cursor_key"] != "t:2"
        assert next(x for x in w["list"] if x["key"] == "t:2")["state"] == "decided"
    assert _new_exact(c) == walks and _exact(c, "tray", _cols(c, "tray"), "rowid") == tray_rows
    assert schema_version(c) == 3


# --- the time a start takes ------------------------------------------------------------------------------------------------------

def test_two_hundred_passes_and_three_thousand_items_migrate_in_well_under_a_second(tmp_path):
    p = tmp_path / "big.db"
    c = make_old_db(p)
    c.executemany("INSERT INTO review_passes (id, day, started_at, state, rev, drivers_json, ended_at, end_why) VALUES (?, ?, ?, 'end', ?, ?, ?, 'finished')",
                  [(i, "2026-10-01", "2026-10-01T08:00:00+00:00", i, json.dumps({"page": {"said": {f"t:{j}": {} for j in range(20)}}}),
                    "2026-10-01T09:00:00+00:00") for i in range(1, 201)])
    c.executemany("INSERT INTO review_pass_items (pass_id, key, pos, kind, members_json, added_at, arrived_at, passes) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                  [(1 + n // 15, f"t:{n}", n / 7, "task", None, "2026-10-01T08:00:00+00:00", "2026-10-01T08:01:00+00:00", n % 3) for n in range(3000)])
    c.commit()
    exact = _old_exact(c)
    c.close()
    c = connect(p)
    t0 = time.perf_counter()
    init_db(c)
    took = time.perf_counter() - t0
    assert _new_exact(c) == exact and len(exact[1]) == 3000 and len(exact[0]) == 200
    print(f"init_db with migration 3 and its backup over 200 passes and 3000 items: {took * 1000:.0f} ms")
    assert took < 1.0


# --- the restart tool ------------------------------------------------------------------------------------------------------------

def test_aloud_restart_snapshots_the_walk_tables():
    text = (ROOT / "tools" / "aloud_restart.py").read_text()
    assert 'ROWS = ("tray", "tray_rev", "walks", "walk_items")' in text
    assert "review_passes" not in text and "review_pass_items" not in text
