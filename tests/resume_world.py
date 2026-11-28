"""The made-up world of task stats stage 3 (the resume export), shared by Tasks 1 and 2: `tests/public_world.py`'s world, never
edited (and tags_world's and stats_world's under it), with each project's `resume` setting in a copy of its config
(`resume_cfg`), a fourth project D and one more task. Every name here is made up.

    cfg = RW.resume_cfg(cfg)          # public_world's config with the resume lines and Project D
    ids = RW.build(conn, cfg)         # public_world's {key: task id}, plus "d_task"

The projects, for the two audiences:
  Project A   public: detail ("Garden Lab", slug garden-lab); resume: detail, resume_name "Seed Ledger", resume_description
              "Records of the seed trials" (no public_slug, so its resume key is RESUME_KEY_A, "seed-ledger")
  Project B   public: aggregate; resume: aggregate, with a resume_name that is a marker (never shown anywhere)
  Project C   public: none; resume: none (said outright)
  Project D   public: detail, public_name "Night Shelf", public_slug "night-shelf"; resume: aggregate. THE CASE THE PUBLIC
              PAGE NEVER HAD: its internal name, its public name and its public slug are shown on the public page and hidden
              from the resume.
Tasks with no project, and the Canvas course's, are `none` for both (no setting).

The task added: d_task, Project D, S, made by hand 2026-11-19 with a firm due 2026-11-23 and a counterpart (a marker), done
2026-11-23; tagged (one tagging batch on 2026-11-25) type writing, skill python, signal decided.

Helpers: `resume_cfg(cfg)`, `build(conn, cfg)`, `set_resume(cfg, project, setting, **lines)` (a copy with one project's
`resume` set, None removing the line, and any other lines given, None removing). Constants: A, B, C, D (the internal names),
LABEL_A, DESC_A, RESUME_KEY_A, D_PUBLIC_NAME, D_SLUG, RMARKERS ({what: marker}: every string that must never reach the
resume's selected record, a field of its compute the export reads, or a byte of the export)."""
from __future__ import annotations

import copy

import public_world as PW
import stats_world as W
import tags_world as TW

A, B, C, D = PW.A, PW.B, PW.C, "Project D"
LABEL_A, DESC_A, RESUME_KEY_A = "Seed Ledger", "Records of the seed trials", "seed-ledger"
D_PUBLIC_NAME, D_SLUG = "Night Shelf", "night-shelf"
B_RESUME_NAME = "zqmark B resume name"
D_TASK_NAME, D_COUNTERPART = "zqmark D finished task", "zqmark Counterpart Dee"

# Public_world's markers but A's internal name (A is named on the resume by its label; its internal name is checked apart,
# never in the export's hidden list: stage 2's rule for a detail project), plus every word that names B or D for the resume.
RMARKERS = {k: v for k, v in PW.MARKERS.items() if k != "project_a"}
RMARKERS.update({"b_resume_name": B_RESUME_NAME, "project_d": D, "d_public_name": D_PUBLIC_NAME, "d_slug": D_SLUG,
                 "name_d_task": D_TASK_NAME, "counterpart_d": D_COUNTERPART})


def resume_cfg(cfg) -> dict:
    """public_world's config with the resume lines of the docstring and Project D."""
    c = PW.public_cfg(cfg)
    for p in c["taxonomy"]["projects"]:
        if p.get("name") == A:
            p.update(resume="detail", resume_name=LABEL_A, resume_description=DESC_A)
        elif p.get("name") == B:
            p.update(resume="aggregate", resume_name=B_RESUME_NAME)
        elif p.get("name") == C:
            p.update(resume="none")
    c["taxonomy"]["projects"].append({"name": D, "area": "Work", "weight": "medium", "public": "detail",
                                      "public_name": D_PUBLIC_NAME, "public_slug": D_SLUG, "resume": "aggregate"})
    return c


def set_resume(cfg, project: str, setting: str | None, **lines) -> dict:
    """A copy of `cfg` with `project`'s `resume` set (None: the line removed) and any other lines given (None removes)."""
    c = copy.deepcopy(cfg)
    for p in c["taxonomy"]["projects"]:
        if p.get("name") == project:
            for k, v in dict(lines, resume=setting).items():
                if v is None:
                    p.pop(k, None)
                else:
                    p[k] = v
    return c


def build(conn, cfg) -> dict:
    """public_world, then d_task and its tag; returns {key: task id} (public_world's included)."""
    ids = PW.build(conn, cfg)
    res = W._act(conn, cfg, [{"op": "create", "fields": {"name": D_TASK_NAME, "project": D, "effort": "S", "due": "2026-11-23",
                                                         "hard": 1, "counterpart": D_COUNTERPART}}], "ui", "2026-11-19")
    ids["d_task"] = res["created"][0]
    W._act(conn, cfg, [{"op": "done", "task_id": ids["d_task"]}], "ui", "2026-11-23")
    TW._tag(conn, ids, "2026-11-25", [("d_task", {"type": ["writing"], "skill": ["python"], "signal": ["decided"]})], hh=21)
    conn.commit()
    return ids
