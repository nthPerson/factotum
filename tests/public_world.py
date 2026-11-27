"""The made-up world of task stats stage 2 (the public page), shared by Tasks 1 to 4: `tests/tags_world.py`'s world, never
edited (and `tests/stats_world.py`'s under it), with three made-up projects set in a copy of the fixture's config
(`public_cfg`), a few more tasks, and a distinct marker string planted in every text column a leak could come from
(`MARKERS`). Every name here is made up.

    cfg = PW.public_cfg(cfg)          # the fixture's config, tagged as tags_world's, with the three projects and two entries
    ids = PW.build(conn, cfg)         # {key: task id}; tags_world's keys, its "_batches", and the keys below

The projects (stats_world already files tasks under "Project A" and "Project B", tags_world under "Project C"):
  Project A   public: detail, public_name "Garden Lab", public_description "Raised beds and their records", no slug
              (so its slug is SLUG, "garden-lab")
  Project B   public: aggregate, with a public_name "Shadow Name", a description and a heard_as alias, none of which may
              ever be shown
  Project C   public: none, with a public_name, a description and an alias
Tasks with no project, and the Canvas course's, are `none` too (no setting).

The lists gain a kind and a skill only Project B's tasks carry: type B_TYPE "fieldwork" ("Fieldwork") and skill B_SKILL
"zz_marker_key", whose name is a marker and whose public_name is "Soil science" (a reworded entry: the key must never show).

The tasks added (made by hand, 2026-11-19 unless named; GOAL_ID last so no other id holds its digits):
  a_goal      GOAL_ID 987654, Project A, L, open; steps a_step_a (A, S, done 11-21, waiting on a marker), a_step_b (B, S,
              done 11-22), a_step_c (C, S, done 11-22): a goal in A with a step in each project
  c_goal      Project C, M, open; its step c_step_a (A, XS, done 11-23): a C goal's step in A
  b_goal      Project B, L, long-term, open; steps b_step1 (B, M, done 11-20) and b_step2 (B, S, open, a start mark 11-24)
  b_only      Project B, M, done 11-24, counterpart and waiting_on markers; renamed, its context, outcome and why-now set by
              hand on 11-20 (changes old/new hold markers); a reminder with a marker label; a mail link, a recording, a
              mention, an evidence row, a chat message and a card, each holding markers
  c_task      Project C, S, done 11-22, a counterpart marker, a recording of its own (no kept task is linked to it)
Also (fix round 1): one ripple batch on 11-25 with no change, its cause holding markers under every key `select` cuts or
checks (what, from, noted, session, applied_by, by, a staged_by key); and `state.tags.added` holding one entry whose key
the file already has (python, so the effective lists do not change) and whose description is a marker.
The tags (one tagging batch on 11-25):
  b_only fieldwork + zz_marker_key + signal decided; b_step1 fieldwork + zz_marker_key; b_step2 fieldwork;
  a_step_a building + python; a_step_b building + sql; a_step_c writing; c_task writing + sql

Helpers: `public_cfg(cfg)`, `build(conn, cfg)`, `set_public(cfg, project, setting, **lines)` (a copy with one project's lines
changed; None removes a line). Constants: A, B, C (the internal names), LABEL_A, DESC_A, SLUG, GOAL_ID, B_TYPE, B_SKILL,
B_SKILL_PUBLIC, MARKERS ({what: marker}), NEW (the added keys but a_goal)."""
from __future__ import annotations

import copy
import json

import stats_world as W
import tags_world as TW
from factotum import batches
from factotum.db import add_link

A, B, C = "Project A", "Project B", "Project C"
LABEL_A, DESC_A, SLUG = "Garden Lab", "Raised beds and their records", "garden-lab"
GOAL_ID = 987654
B_TYPE, B_SKILL, B_SKILL_PUBLIC = "fieldwork", "zz_marker_key", "Soil science"

# A distinct marker in every text column a leak could come from. None of them may survive `stats.select`, or reach a byte
# of the bundle, the preview, the confirmation or a log line that leaves (Tasks 2 and 4).
MARKERS = {
    "project_a": A, "project_b": B, "project_c": C,                              # every internal name (A's too: a slug shows)
    "b_public_name": "Shadow Name", "b_description": "zqmark B description of the hidden bench",
    "b_alias": "zqmark b alias", "c_public_name": "zqmark C public name", "c_description": "zqmark C description",
    "c_alias": "zqmark c alias",
    "skill_name": "zqmark private skill name",                                   # B_SKILL's own name; its public_name is shown
    "name_a_goal": "zqmark goal of A", "name_a_step_a": "zqmark step a in A", "name_a_step_b": "zqmark step b in B",
    "name_a_step_c": "zqmark step c in C", "name_c_goal": "zqmark goal of C", "name_c_step_a": "zqmark C step in A",
    "name_b_goal": "zqmark long goal of B", "name_b_step1": "zqmark B step one", "name_b_step2": "zqmark B step two",
    "name_b_only": "zqmark B only task", "name_b_renamed": "zqmark B renamed task", "name_c_task": "zqmark C task",
    "counterpart_b": "zqmark Counterpart Bee", "waiting_b": "zqmark Waiting Bee", "counterpart_c": "zqmark Counterpart Cee",
    "waiting_a": "zqmark Waiting Ay", "person_a": "Person A", "person_b": "Person B",       # stats_world's two people
    "context_b": "zqmark context of B", "outcome_b": "zqmark outcome of B", "why_now_b": "zqmark why now of B",
    "context_a": "zqmark context of A", "outcome_c": "zqmark outcome of C",
    "source_link": "zqmark-source-link", "account": "zqmark-account", "calendar": "zqmark-calendar-event",
    "close_to": "zqmark-close@example.invalid", "legacy": "zqmark legacy status",
    "reminder_label": "zqmark reminder label",
    "link_ref": "zqmark-mail-thread-ref", "link_label": "zqmark mail link label", "link_account": "zqmark-link-account",
    "rec_ref": "zqmark-recording-b", "rec_ref_c": "zqmark-recording-c", "mention_ref": "zqmark-recording-mention",
    "evidence_ref": "zqmark evidence ref", "evidence_label": "zqmark evidence label",
    "evidence_excerpt": "zqmark evidence excerpt", "evidence_account": "zqmark-evidence-account",
    "chat_title": "zqmark chat thread title", "chat_text": "zqmark chat message text",
    "card_title": "zqmark card title", "card_body": "zqmark card body",
    # fix round 1: a batch's cause beyond its codes, and an accepted entry's description (`select` cuts both)
    "cause_what": "zqmark cause what", "cause_from": "zqmark cause from", "cause_noted": "zqmark cause noted",
    "cause_session": "zqmark cause session", "cause_applied_by": "zqmark cause applied by", "cause_by": "zqmark cause by",
    "cause_staged_key": "zqmark staged key", "added_description": "zqmark accepted skill description",
}

NEW = ("a_step_a", "a_step_b", "a_step_c", "c_goal", "c_step_a", "b_goal", "b_step1", "b_step2", "b_only", "c_task")


def public_cfg(cfg) -> dict:
    """The fixture's config as tags_world tags it, with the three projects and B's kind and skill."""
    c = TW.tag_cfg(cfg)
    tx = c["taxonomy"]
    tx["projects"] = list(tx.get("projects") or []) + [
        {"name": A, "area": "Work", "weight": "high", "public": "detail", "public_name": LABEL_A, "public_description": DESC_A},
        {"name": B, "area": "Work", "weight": "medium", "heard_as": [MARKERS["b_alias"]], "public": "aggregate",
         "public_name": MARKERS["b_public_name"], "public_description": MARKERS["b_description"]},
        {"name": C, "area": "Research", "weight": "low", "heard_as": [MARKERS["c_alias"]], "public": "none",
         "public_name": MARKERS["c_public_name"], "public_description": MARKERS["c_description"]},
    ]
    tx["task_types"] = tx["task_types"] + [{"key": B_TYPE, "name": "Fieldwork"}]
    tx["skills"] = tx["skills"] + [{"key": B_SKILL, "name": MARKERS["skill_name"], "public_name": B_SKILL_PUBLIC}]
    return c


def set_public(cfg, project: str, setting: str | None, **lines) -> dict:
    """A copy of `cfg` with `project`'s `public` set (None: the line removed) and any other lines given (None removes)."""
    c = copy.deepcopy(cfg)
    for p in c["taxonomy"]["projects"]:
        if p.get("name") == project:
            for k, v in dict(lines, public=setting).items():
                if v is None:
                    p.pop(k, None)
                else:
                    p[k] = v
    return c


def build(conn, cfg) -> dict:
    """tags_world, then the tasks, tags and markers of the docstring; returns {key: task id} (tags_world's included)."""
    ids = TW.build(conn, cfg)
    for key, project, effort, extra in (
            ("a_step_a", A, "S", {"waiting_on": MARKERS["waiting_a"]}), ("a_step_b", B, "S", {}), ("a_step_c", C, "S", {}),
            ("c_goal", C, "M", {}), ("c_step_a", A, "XS", {}), ("b_goal", B, "L", {"longterm": 1}), ("b_step1", B, "M", {}),
            ("b_step2", B, "S", {}),
            ("b_only", B, "M", {"counterpart": MARKERS["counterpart_b"], "waiting_on": MARKERS["waiting_b"]}),
            ("c_task", C, "S", {"counterpart": MARKERS["counterpart_c"]})):
        res = W._act(conn, cfg, [{"op": "create", "fields": dict(name=MARKERS["name_" + key], project=project, effort=effort, **extra)}],
                     "ui", "2026-11-19")
        ids[key] = res["created"][0]
    ids["a_goal"] = W._task(conn, GOAL_ID, MARKERS["name_a_goal"], source="Manual", project=A, effort="L",
                            created_at=W.at("2026-11-19", 19))
    conn.commit()
    link = lambda steps, goal: W._act(conn, cfg, [{"op": "link", "task_id": ids[s], "fields": {"kind": "part_of", "other": ids[goal]}}
                                                  for s in steps], "ui", "2026-11-19", hh=21)
    link(("a_step_a", "a_step_b", "a_step_c"), "a_goal")
    link(("c_step_a",), "c_goal")
    link(("b_step1", "b_step2"), "b_goal")
    done = lambda key, day, hh=20: W._act(conn, cfg, [{"op": "done", "task_id": ids[key]}], "ui", day, hh=hh)
    W._act(conn, cfg, [{"op": "set", "task_id": ids["b_only"], "fields": {
        "name": MARKERS["name_b_renamed"], "context": MARKERS["context_b"], "outcome": MARKERS["outcome_b"],
        "why_now": MARKERS["why_now_b"]}}, {"op": "set", "task_id": ids["a_step_a"], "fields": {"context": MARKERS["context_a"]}},
        {"op": "add_reminder", "task_id": ids["b_only"], "fields": {"fire_at": "2026-11-30T17:00:00+00:00",
                                                                    "label": MARKERS["reminder_label"]}}], "ui", "2026-11-20", hh=18)
    done("b_step1", "2026-11-20")
    done("a_step_a", "2026-11-21")
    done("a_step_b", "2026-11-22")
    done("a_step_c", "2026-11-22", hh=21)
    done("c_task", "2026-11-22", hh=22)
    W._act(conn, cfg, [{"op": "set", "task_id": ids["c_task"], "fields": {"outcome": MARKERS["outcome_c"]}}], "ui", "2026-11-22", hh=23)
    done("c_step_a", "2026-11-23")
    W._act(conn, cfg, [{"op": "start_mark", "task_id": ids["b_step2"]}], "ui", "2026-11-24", hh=17)
    done("b_only", "2026-11-24")
    keys = {lst: frozenset(ks) | ({B_TYPE} if lst == "type" else {B_SKILL} if lst == "skill" else frozenset())
            for lst, ks in TW.WRITE_KEYS.items()}
    e = []
    res = batches.apply(conn, [{"op": "tag", "task_id": ids[k], "fields": {"lists": lists}} for k, lists in (
        ("b_only", {"type": [B_TYPE], "skill": [B_SKILL], "signal": ["decided"]}),
        ("b_step1", {"type": [B_TYPE], "skill": [B_SKILL], "signal": e}),
        ("b_step2", {"type": [B_TYPE]}),
        ("a_step_a", {"type": ["building"], "skill": ["python"]}),
        ("a_step_b", {"type": ["building"], "skill": ["sql"]}),
        ("a_step_c", {"type": ["writing"]}),
        ("c_task", {"type": ["writing"], "skill": ["sql"]}))],
        "tagging", cause={"versions": {"type": "aaaaaaaaaaaa", "skill": "bbbbbbbbbbbb", "signal": "cccccccccccc"}}, tag_keys=keys)
    assert not res["skipped"], res["skipped"]
    conn.execute("UPDATE batches SET created_at = ?, applied_at = ? WHERE id = ?", (W.at("2026-11-25"), W.at("2026-11-25"), res["batch_id"]))
    _plant(conn, ids)
    conn.commit()
    return ids


def _plant(conn, ids: dict) -> None:
    """The markers written as their writers would leave them, outside a batch."""
    m = MARKERS
    for key in ("b_only", "c_task", "a_step_a", "a_goal"):
        conn.execute("UPDATE tasks SET source_link = ?, account = ?, calendar_event = ?, close_on_sent_to = ?, legacy_status = ? "
                     "WHERE id = ?", (m["source_link"], m["account"], m["calendar"], m["close_to"], m["legacy"], ids[key]))
    add_link(conn, ids["b_only"], "mail_thread", m["link_ref"], m["link_label"], m["link_account"])
    add_link(conn, ids["b_only"], "plaud_note", m["rec_ref"], m["link_label"])
    add_link(conn, ids["c_task"], "plaud_note", m["rec_ref_c"], m["link_label"])
    conn.executemany("INSERT INTO recordings (ref, start_utc, duration_s, seen_at) VALUES (?, ?, ?, ?)",
                     [(m["rec_ref"], W.at("2026-11-19", 18), 1200, W.at("2026-11-19")),
                      (m["rec_ref_c"], W.at("2026-11-21", 18), 2400, W.at("2026-11-21"))])
    conn.execute("INSERT INTO mentions (task_id, source_kind, source_ref, at) VALUES (?, 'plaud', ?, ?)",
                 (ids["b_only"], m["mention_ref"], W.at("2026-11-19")))
    conn.execute("INSERT INTO evidence (task_id, kind, ref, account, label, excerpt, at) VALUES (?, 'proposal', ?, ?, ?, ?, ?)",
                 (ids["b_only"], json.dumps({"why": m["evidence_ref"]}), m["evidence_account"], m["evidence_label"],
                  m["evidence_excerpt"], W.at("2026-11-21")))
    thread = conn.execute("INSERT INTO chat_threads (title, created_at) VALUES (?, ?)", (m["chat_title"], W.at("2026-11-21"))).lastrowid
    conn.execute("INSERT INTO chat_messages (thread_id, role, text, created_at) VALUES (?, 'user', ?, ?)",
                 (thread, m["chat_text"], W.at("2026-11-21")))
    conn.execute("INSERT INTO cards (kind, made_at, made_by, task_id, title, body_json) VALUES ('task', ?, 'assistant', ?, ?, ?)",
                 (W.at("2026-11-21"), ids["b_only"], m["card_title"], json.dumps({"name": m["card_body"]})))
    cause = {"kind": "ripple", "from": [m["cause_from"]], "what": {"1": [m["cause_what"]]}, "noted": [m["cause_noted"]],
             "session": m["cause_session"], "applied_by": m["cause_applied_by"], "by": m["cause_by"],
             "staged_by": {m["cause_staged_key"]: 1}}
    conn.execute("INSERT INTO batches (created_at, applied_at, source, cause_json) VALUES (?, ?, 'ripple', ?)",
                 (W.at("2026-11-25", 22), W.at("2026-11-25", 22), json.dumps(cause)))
    conn.execute("INSERT INTO settings (key, value_json) VALUES ('state.tags.added', ?)",
                 (json.dumps({"skills": [{"key": "python", "name": "Python", "description": m["added_description"]}]}),))
