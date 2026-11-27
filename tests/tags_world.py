"""A small tagged world for task stats 1b's figures (Task 4): `tests/stats_world.py`'s world, never edited, with seven more
finished M tasks and tags planted on top through the real write path (`batches.apply(..., tag_keys=...)`). The lists are made up
and live in the test's own config (`tag_cfg`), so no test depends on a default entry's name or description.

The lists (`tag_cfg`):
  type:   writing "Writing words", building "Building things", leading "Leading"
  skill:  python "Python", sql "Databases", new_skill "Statistics"; the file retires skills.old_skill -> new_skill
          (gone_skill was a key when it was written and is in no list now)
  signal: decided "Made a decision", led_others "Led others", deliverable "A deliverable"

Seven more tasks, made by hand on 2026-11-19 (source Manual), each M, done on the day named:
  k1..k5     Project C, done 11-20, each answered "about a day" (the five answers of one type, building)
  k_build    Project A, done 11-21, no answer, type building   -> the kind cell (M, building) holds it
  k_write    Project A, done 11-21, no answer, type writing    -> no kind cell: as before

The tags (a model run on 2026-11-23, source tagging, unless named):
  k1         type building, skills python + sql, signals decided
  k2         type building, skills python, signals decided
  k3         type building, skills python, signals deliverable           (-> Delivered)
  k4, k5     type building, skills set and empty, signals set and empty
  k_build    type building, skills set and empty, signals led_others
  k_write    type writing, skills old_skill (retired: counts as new_skill), signals set and empty
  m_report   type writing, skills gone_skill (left out: set, empty), signals deliverable   (done 11-05; -> Delivered)
  m_bike     type leading                                                (dropped 11-06)
  m_drop     type leading                                                (dropped 11-21)
  m_move     type writing (counterpart Person A, done 11-18): its only change on 11-23 is this tag
  m_xs1      type set and empty ("(none)")                               (done 11-11)
  p_firm     type writing by the run, then building by the OWNER (source ui) on 11-24   (done 11-17)
  m_xs2      type writing, skills python, signals decided by a run on 11-23 that an OLDER build undid: its batch is
             marked undone and its rows are left, so m_xs2 is untagged
Every other task is untagged (no list set)."""
from __future__ import annotations

import copy
from datetime import date

import stats_world as W
from factotum import batches

TYPES = [{"key": "writing", "name": "Writing words"}, {"key": "building", "name": "Building things"}, {"key": "leading", "name": "Leading"}]
SKILLS = [{"key": "python", "name": "Python"}, {"key": "sql", "name": "Databases"}, {"key": "new_skill", "name": "Statistics"}]
SIGNALS = [{"key": "decided", "name": "Made a decision"}, {"key": "led_others", "name": "Led others"},
           {"key": "deliverable", "name": "A deliverable"}]
RETIRED = {"skills.old_skill": "new_skill"}
# the keys a run could write when the world was tagged: old_skill and gone_skill were keys of the list then
WRITE_KEYS = {"type": frozenset(t["key"] for t in TYPES), "skill": frozenset(["python", "sql", "new_skill", "old_skill", "gone_skill"]),
              "signal": frozenset(s["key"] for s in SIGNALS)}
NEW = ("k1", "k2", "k3", "k4", "k5", "k_build", "k_write")
RUN_DAY, OWNER_DAY = "2026-11-23", "2026-11-24"


def tag_cfg(cfg) -> dict:
    c = copy.deepcopy(cfg)
    tx = c.setdefault("taxonomy", {})
    tx["task_types"], tx["skills"], tx["signals"], tx["retired_tags"] = copy.deepcopy(TYPES), copy.deepcopy(SKILLS), copy.deepcopy(SIGNALS), dict(RETIRED)
    return c


def _tag(conn, ids, day: str, rows: list[tuple[str, dict]], source: str = "tagging", hh: int = 20) -> int:
    """One batch of `tag` ops through batches.apply with the keys of the lists as they were, its instants set to `day`."""
    cause = {"versions": {"type": "aaaaaaaaaaaa", "skill": "bbbbbbbbbbbb", "signal": "cccccccccccc"}} if source == "tagging" else None
    changes = [{"op": "tag", "task_id": ids[k], "fields": {"lists": lists}} for k, lists in rows]
    res = batches.apply(conn, changes, source, today=date.fromisoformat(day), cause=cause, tag_keys=WRITE_KEYS)
    assert not res["skipped"], res["skipped"]
    conn.execute("UPDATE batches SET created_at = ?, applied_at = ? WHERE id = ?", (W.at(day, hh), W.at(day, hh), res["batch_id"]))
    conn.commit()
    return res["batch_id"]


def extend(conn, cfg, ids: dict) -> dict:
    """The seven M tasks and the five answers."""
    for key in NEW:
        res = W._act(conn, cfg, [{"op": "create", "fields": {"name": f"Made-up task {key}", "effort": "M",
                                                              "project": "Project C" if key in NEW[:5] else "Project A"}}],
                     "ui", "2026-11-19")
        ids[key] = res["created"][0]
    for key in NEW[:5]:
        W._act(conn, cfg, [{"op": "done", "task_id": ids[key]}], "ui", "2026-11-20")
    for key in NEW[5:]:
        W._act(conn, cfg, [{"op": "done", "task_id": ids[key]}], "ui", "2026-11-21")
    for key in NEW[:5]:
        W._act(conn, cfg, [{"op": "time_answer", "task_id": ids[key], "fields": {"bucket": "day", "how": "later"}}], "ui", "2026-11-22", hh=21)
    return ids


def plant(conn, ids: dict) -> dict:
    """The tags, as the module docstring lists them; returns the batch ids by name."""
    e = []
    run = _tag(conn, ids, RUN_DAY, [
        ("k1", {"type": ["building"], "skill": ["python", "sql"], "signal": ["decided"]}),
        ("k2", {"type": ["building"], "skill": ["python"], "signal": ["decided"]}),
        ("k3", {"type": ["building"], "skill": ["python"], "signal": ["deliverable"]}),
        ("k4", {"type": ["building"], "skill": e, "signal": e}),
        ("k5", {"type": ["building"], "skill": e, "signal": e}),
        ("k_build", {"type": ["building"], "skill": e, "signal": ["led_others"]}),
        ("k_write", {"type": ["writing"], "skill": ["old_skill"], "signal": e}),
        ("m_report", {"type": ["writing"], "skill": ["gone_skill"], "signal": ["deliverable"]}),
        ("m_bike", {"type": ["leading"]}),
        ("m_drop", {"type": ["leading"]}),
        ("m_move", {"type": ["writing"]}),
        ("m_xs1", {"type": e}),
        ("p_firm", {"type": ["writing"]}),
    ])
    undone = _tag(conn, ids, RUN_DAY, [("m_xs2", {"type": ["writing"], "skill": ["python"], "signal": ["decided"]})], hh=21)
    conn.execute("UPDATE batches SET undone_at = ? WHERE id = ?", (W.at(RUN_DAY, 22), undone))     # an older build's undo
    conn.commit()
    owner = _tag(conn, ids, OWNER_DAY, [("p_firm", {"type": ["building"]})], source="ui")
    return {"run": run, "undone": undone, "owner": owner}


def build(conn, cfg) -> dict:
    """stats_world, the seven tasks, the tags; returns {key: task id} with the batch ids under "_batches"."""
    ids = W.build(conn, cfg)
    extend(conn, cfg, ids)
    ids["_batches"] = plant(conn, ids)
    return ids
