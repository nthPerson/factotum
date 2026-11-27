"""One made-up world for the Stats tab's tests (task stats 1s, Tasks 2 to 5). `build(conn)` writes it through the real write
paths where cheap (`db.upsert_task`, `batches.apply`, `batches.undo`), every instant fixed (`at`), and returns {key: task id}.
The owner's zone is the fixture's (America/Los_Angeles); every stamp is 20:00 UTC (noon there) unless named. TODAY is
2026-11-26; the first batch is on 2026-11-01, so the history starts that day. Names, projects and people are made up.

What it holds (51 tasks; the ids are the returned map's):

Imported from Notion (a `notion_page` link each, created in October, no batch), 8:
  imp_done          Manual, S, done 2026-10-20
  imp_drop          Manual, dropped 2026-10-22
  imp_canvas        Canvas, due 10-14 firm, done 10-15, no Canvas state kept
  imp_change_done   Manual, XS, done 2026-11-01 (a changeover close)
  imp_change_drop   Plaud, dropped 2026-11-02 (a changeover close)
  imp_faded         Plaud, faded by the import 2026-11-01
  imp_lapsed        Plaud, due 10-20 firm, lapsed by the import 2026-11-01
  imp_open          Manual, open (the first batch, 11-01 16:00 UTC, is a Keep on it)
Plaud, from recording rec_a (created 11-02), 5:
  p_heard           Project A, due 11-12 firm, never touched, open                      -> a date heard
  p_keep            Project A, due 11-20 firm, Person B; Kept 11-10; done 11-21 (review, applied by voice)  -> accepted, within a day
  p_firm            Project A, S, soft due 11-18; made firm by hand 11-08; done 11-17   -> his own, on time
  p_untouched       Project A, undated, open                                          -> no commitment
  p_later           Project A, due 11-16 firm; a Later on 11-09 (snoozed + reviewed)  -> a date heard, open overdue
Plaud, from rec_b (created 11-10), 4:
  p_large1          Project B, L, done 11-14 (review, applied on the page); answered "a few days"
  p_notreal         Project B, dropped 11-12; answered "it wasn't a real task"
  p_dup, p_keepdup  Project B; p_dup merged into p_keepdup on 11-11 (p_dup is not counted; p_keepdup open)
Canvas, course "Made-up 101" (created 11-02), 8:
  c_on 11-10 handed in, done 11-09 (on time) · c_within 11-12 handed in, done 11-13 (within a day) · c_zero 11-14 an
  automatic zero, done 11-16 (missed, not finished work) · c_excused 11-16 excused, done 11-16 (set aside) · c_nostate
  11-18 no state, done 11-18 (how unknown) · c_late 11-20 handed in, done 11-25 (late, 5 days) · c_open 11-24, open
  (open overdue) · c_next 12-03, open (not this month)
Made by hand (ui creates), 26:
  created 11-03: m_goal (L, long-term, Project A, steps m_step1 + m_step2, open), m_bike (S, Project B, dropped 11-06,
    answered "no time"), m_move (M, Project B, due 11-13 firm, Person A; moved to 11-15 on 11-10; done 11-18: late 3;
    answered "about a day"), m_past (Project B, due 11-14 firm; moved to 11-30 on 11-20, after it passed; open),
    m_lapse (Project B, due 11-08 firm, lapsed by the lifecycle 11-15), m_drop (Project B, due 11-22 firm, dropped 11-21:
    set aside), m_alone (long-term, no steps, open), m_large2 (L, done 11-15, "a week or more"), m_large3 (L, done 11-16,
    "about a day"), m_large4 (L, done 11-17, "a few days"), m_large5 (L, done 11-18, no answer)
  created 11-03 also: m_report (S, Project A, done 11-05, "about an hour")
  created 11-04: m_reopen (S, Project A, done 11-06, reopened 11-08, done again 11-12, "not sure"), m_step1 (S, done 11-10),
    m_step2 (S, open)
  created 11-05: m_undated (Project B, open; a date set on 11-07 and undone the same day), m_fade (Project B, faded by the
    lifecycle 11-24)
  created 11-06: m_trip (M, Project B, steps m_tstep1 (S, done 11-18) and m_tstep2 (no size, done 11-15); done 11-20)
  created 11-07: m_ontime (M, Project A, due 11-20 firm, Person A; done 11-20: on time; "a few hours")
  created 11-10: m_xs1 (XS, done 11-11), m_xs2 (XS, done 11-12), m_xs3 (XS, done 11-19), m_xs4 (XS, open)
  created 11-15 and taken back the same day: m_undo (closed by `undo`, not counted)
Also: recordings rec_a (11-02 18:00 UTC, 30 min) and rec_b (11-10 18:00 UTC, 60 min); p_keep mentioned in both; review walks
11-12 (looked 6) and 11-19 (looked 10); voice sessions 11-20 (review) and 11-22 (assist); seven follow-up rows; five offers
(a planner proposal applied, a mail card dismissed, a ripple card waiting, a recording's link suggestion applied then
undone, a filing chip waiting); one activity row (11-20: two cards made, one accepted)."""
from __future__ import annotations

import json
from datetime import date

from factotum import batches, definitions
from factotum.db import add_link, upsert_task

TODAY = date(2026, 11, 26)
HISTORY = date(2026, 11, 1)
CANVAS = "Made-up 101"


def at(day: str, hh: int = 20) -> str:
    return f"{day}T{hh:02d}:00:00+00:00"


def _act(conn, cfg, changes, source, day, *, hh=20, cause=None, closed_by=None) -> dict:
    """One batch through batches.apply, its instants (and its records' and new tasks') set to `day` at `hh` UTC."""
    res = batches.apply(conn, changes, source, today=date.fromisoformat(day), cause=cause, closed_by=closed_by,
                        time_bounds=definitions.time_bounds(cfg))
    bid = res["batch_id"]
    if bid:
        conn.execute("UPDATE batches SET created_at = ?, applied_at = ? WHERE id = ?", (at(day, hh), at(day, hh), bid))
        for table in ("task_time", "task_answers"):
            conn.execute(f"UPDATE {table} SET at = ? WHERE batch_id = ?", (at(day, hh), bid))
        conn.execute("UPDATE relations SET created_at = ? WHERE batch_id = ?", (at(day, hh), bid))
        conn.execute("UPDATE relations SET removed_at = ? WHERE removed_batch_id = ?", (at(day, hh), bid))
    for tid in res["created"]:
        conn.execute("UPDATE tasks SET created_at = ?, edited_at = ? WHERE id = ?", (at(day, hh), at(day, hh), tid))
    conn.commit()
    return res


def _task(conn, tid, name, **kw) -> int:
    base = dict(id=tid, name=name, status="open", hard=0, mentions=1, created_at=kw.get("created_at"),
                edited_at=kw.get("created_at"), last_mention_at=(kw.get("created_at") or "")[:10] or None)
    base.update(kw)
    return upsert_task(conn, base)


def build(conn, cfg) -> dict[str, int]:
    ids: dict[str, int] = {}

    def make(day, key, name, hh=20, **fields):
        res = _act(conn, cfg, [{"op": "create", "fields": dict(name=name, **fields)}], "ui", day, hh=hh)
        ids[key] = res["created"][0]
        return ids[key]

    def do(day, op, key, source="ui", **kw):
        return _act(conn, cfg, [{"op": op, "task_id": ids[key]}], source, day, **kw)

    def setf(day, key, fields, source="ui", **kw):
        return _act(conn, cfg, [{"op": "set", "task_id": ids[key], "fields": fields}], source, day, **kw)

    def answer(day, key, bucket):
        return _act(conn, cfg, [{"op": "time_answer", "task_id": ids[key], "fields": {"bucket": bucket, "how": "later"}}], "ui", day)

    def why(day, key, reason):
        return _act(conn, cfg, [{"op": "followup_answer", "task_id": ids[key], "fields": {"kind": "dropped", "answer": reason, "how": "review"}}],
                    "review", day)

    # Imported, before any batch.
    imported = [
        (1, "imp_done", "Read the old notes", dict(source="Manual", effort="S", status="done", created_at=at("2026-10-05"), completed_at="2026-10-20")),
        (2, "imp_drop", "Call the old landlord", dict(source="Manual", status="dropped", created_at=at("2026-10-06"), completed_at="2026-10-22")),
        (3, "imp_canvas", "Essay one", dict(source="Canvas", project=CANVAS, due="2026-10-14", hard=1, status="done",
                                            created_at=at("2026-10-01"), completed_at="2026-10-15", source_key="canvas:assignment:1")),
        (4, "imp_change_done", "Sort the drawer", dict(source="Manual", effort="XS", status="done", created_at=at("2026-10-07"), completed_at="2026-11-01")),
        (5, "imp_change_drop", "Old plan", dict(source="Plaud", status="dropped", created_at=at("2026-10-08"), completed_at="2026-11-02")),
        (6, "imp_faded", "Old idea", dict(source="Plaud", status="faded", closed_by="import", created_at=at("2026-10-09"), completed_at="2026-11-01")),
        (7, "imp_lapsed", "Old deadline", dict(source="Plaud", due="2026-10-20", hard=1, status="lapsed", closed_by="import",
                                               created_at=at("2026-10-09"), completed_at="2026-11-01")),
        (8, "imp_open", "Keep the old list", dict(source="Manual", created_at=at("2026-10-05"))),
    ]
    for tid, key, name, kw in imported:
        ids[key] = _task(conn, tid, name, **kw)
        add_link(conn, tid, "notion_page", f"{tid:032x}", "Notion task row")
    conn.commit()
    do("2026-11-01", "keep", "imp_open", hh=16)                              # the first batch: the history starts on 11-01

    # Plaud and Canvas rows, written outside a batch as sync_file and the Canvas sweep write them.
    plaud = [
        (100, "p_heard", "Send the slides", "rec_a", "2026-11-02", dict(project="Project A", due="2026-11-12", hard=1)),
        (101, "p_keep", "Book the lab", "rec_a", "2026-11-02", dict(project="Project A", due="2026-11-20", hard=1, counterpart="Person B")),
        (102, "p_firm", "Draft the poster", "rec_a", "2026-11-02", dict(project="Project A", effort="S", due="2026-11-18")),
        (103, "p_untouched", "Think about the budget", "rec_a", "2026-11-02", dict(project="Project A")),
        (104, "p_later", "Return the cables", "rec_a", "2026-11-02", dict(project="Project A", due="2026-11-16", hard=1)),
        (105, "p_large1", "Rewrite the parser", "rec_b", "2026-11-10", dict(project="Project B", effort="L")),
        (106, "p_notreal", "Ask about the thing", "rec_b", "2026-11-10", dict(project="Project B")),
        (107, "p_dup", "Book the room", "rec_b", "2026-11-10", dict(project="Project B")),
        (108, "p_keepdup", "Reserve a meeting space", "rec_b", "2026-11-10", dict(project="Project B")),
    ]
    for tid, key, name, ref, day, kw in plaud:
        ids[key] = _task(conn, tid, name, source="Plaud", source_key=f"plaud:{ref}:{tid}", created_at=at(day), **kw)
        add_link(conn, tid, "plaud_note", ref, "Plaud note")
    canvas = [
        (200, "c_on", "Quiz one", "2026-11-10", dict(submitted=1)),
        (201, "c_within", "Quiz two", "2026-11-12", dict(submitted=1)),
        (202, "c_zero", "Quiz three", "2026-11-14", dict(graded=1, zero_unsubmitted=1)),
        (203, "c_excused", "Quiz four", "2026-11-16", dict(excused=1)),
        (204, "c_nostate", "Quiz five", "2026-11-18", None),
        (205, "c_late", "Lab report", "2026-11-20", dict(submitted=1)),
        (206, "c_open", "Final paper", "2026-11-24", None),
        (207, "c_next", "Next essay", "2026-12-03", None),
    ]
    for tid, key, name, due, state in canvas:
        ids[key] = _task(conn, tid, name, source="Canvas", project=CANVAS, due=due, hard=1, created_at=at("2026-11-02"),
                         source_key=f"canvas:assignment:{tid}")
        if state is not None:
            s = dict(excused=0, graded=0, submitted=0, marked_complete=0, late=0, missing=0)
            s.update(state)
            conn.execute("INSERT INTO canvas_states (task_id, state, excused, graded, submitted, marked_complete, late, missing, "
                         "zero_unsubmitted, seen_at) VALUES (?, 'x', ?, ?, ?, ?, ?, ?, ?, ?)",
                         (tid, s["excused"], s["graded"], s["submitted"], s["marked_complete"], s["late"], s["missing"],
                          s.get("zero_unsubmitted"), at("2026-11-20")))
    conn.commit()

    # By hand, day by day.
    for key, name, kw in (("m_goal", "Ship the app", dict(effort="L", longterm=1, project="Project A")),
                          ("m_bike", "Fix the bike", dict(effort="S", project="Project B")),
                          ("m_move", "Pay the fee", dict(effort="M", project="Project B", due="2026-11-13", hard=1, counterpart="Person A")),
                          ("m_past", "Renew the permit", dict(project="Project B", due="2026-11-14", hard=1)),
                          ("m_lapse", "Sign the lease", dict(project="Project B", due="2026-11-08", hard=1)),
                          ("m_drop", "Clear the shed", dict(project="Project B", due="2026-11-22", hard=1)),
                          ("m_alone", "Learn the language", dict(longterm=1)),
                          ("m_large2", "Move the server", dict(effort="L", project="Project B")),
                          ("m_large3", "Paint the hall", dict(effort="L", project="Project B")),
                          ("m_large4", "Write the grant", dict(effort="L", project="Project A")),
                          ("m_large5", "Sort the archive", dict(effort="L", project="Project A")),
                          ("m_report", "Write the report", dict(effort="S", project="Project A"))):
        make("2026-11-03", key, name, **kw)
    for key, name in (("m_reopen", "Clean the desk"), ("m_step1", "Design the screens"), ("m_step2", "Build the screens")):
        make("2026-11-04", key, name, effort="S", project="Project A")
    _act(conn, cfg, [{"op": "link", "task_id": ids[s], "fields": {"kind": "part_of", "other": ids["m_goal"]}} for s in ("m_step1", "m_step2")],
         "ui", "2026-11-04", hh=21)
    do("2026-11-05", "done", "m_report")
    make("2026-11-05", "m_undated", "Plan the garden", hh=21, project="Project B")
    make("2026-11-05", "m_fade", "Tidy the photos", hh=21, project="Project B")
    do("2026-11-06", "drop", "m_bike")
    why("2026-11-06", "m_bike", "no_time")
    make("2026-11-06", "m_trip", "Plan the trip", hh=21, effort="M", project="Project B")
    make("2026-11-06", "m_tstep1", "Book the hotel", hh=21, effort="S", project="Project B")
    make("2026-11-06", "m_tstep2", "Pack the bags", hh=21, project="Project B")
    _act(conn, cfg, [{"op": "link", "task_id": ids[s], "fields": {"kind": "part_of", "other": ids["m_trip"]}} for s in ("m_tstep1", "m_tstep2")],
         "ui", "2026-11-06", hh=22)
    do("2026-11-06", "done", "m_reopen", hh=23)
    make("2026-11-07", "m_ontime", "Mail the form", effort="M", project="Project A", due="2026-11-20", hard=1, counterpart="Person A")
    void = setf("2026-11-07", "m_undated", {"due": "2026-11-20", "hard": 1}, hh=21)
    batches.undo(conn, void["batch_id"])
    conn.execute("UPDATE batches SET undone_at = ? WHERE id = ?", (at("2026-11-07", 22), void["batch_id"]))
    conn.commit()
    do("2026-11-08", "reopen", "m_reopen")
    setf("2026-11-08", "p_firm", {"hard": 1}, hh=21)
    setf("2026-11-09", "p_later", {"snoozed_until": "2026-11-14", "last_reviewed_at": "2026-11-09"}, source="review")
    do("2026-11-09", "done", "c_on", source="canvas", hh=21)
    for key, name in (("m_xs1", "Water the plants"), ("m_xs2", "Buy stamps"), ("m_xs3", "Charge the drill"), ("m_xs4", "Find the receipt")):
        make("2026-11-10", key, name, effort="XS", project="Project A")
    do("2026-11-10", "done", "m_step1", hh=21)
    do("2026-11-10", "keep", "p_keep", source="review", hh=21)
    setf("2026-11-10", "m_move", {"due": "2026-11-15"}, hh=22)
    do("2026-11-11", "done", "m_xs1")
    _act(conn, cfg, [{"op": "merge", "task_id": ids["p_dup"], "fields": {"into": ids["p_keepdup"]}}], "ui", "2026-11-11", hh=21)
    do("2026-11-12", "done", "m_xs2")
    do("2026-11-12", "done", "m_reopen", hh=21)
    do("2026-11-12", "drop", "p_notreal", source="review", hh=22)
    why("2026-11-12", "p_notreal", "not_real")
    do("2026-11-13", "done", "c_within", source="canvas")
    do("2026-11-14", "done", "p_large1", source="review", cause={"applied_by": "page"})
    do("2026-11-15", "lapse", "m_lapse", source="automation")
    undo = make("2026-11-15", "m_undo", "Wrong task", hh=21)
    b = conn.execute("SELECT batch_id FROM changes WHERE task_id = ? AND field = 'created'", (undo,)).fetchone()[0]
    batches.undo(conn, b)
    conn.execute("UPDATE batches SET undone_at = ? WHERE id = ?", (at("2026-11-15", 22), b))
    conn.execute("UPDATE tasks SET completed_at = '2026-11-15' WHERE id = ?", (undo,))
    conn.commit()
    do("2026-11-15", "done", "m_large2", hh=23)
    do("2026-11-15", "done", "m_tstep2", hh=23)
    do("2026-11-16", "done", "c_zero", source="canvas")
    do("2026-11-16", "done", "c_excused", source="canvas", hh=21)
    do("2026-11-16", "done", "m_large3", hh=22)
    do("2026-11-17", "done", "p_firm")
    do("2026-11-17", "done", "m_large4", hh=21)
    do("2026-11-18", "done", "m_move")
    do("2026-11-18", "done", "c_nostate", source="canvas", hh=21)
    do("2026-11-18", "done", "m_tstep1", hh=22)
    do("2026-11-18", "done", "m_large5", hh=23)
    do("2026-11-19", "done", "m_xs3")
    do("2026-11-20", "done", "m_ontime")
    do("2026-11-20", "done", "m_trip", hh=21)
    setf("2026-11-20", "m_past", {"due": "2026-11-30"}, hh=22)
    do("2026-11-21", "done", "p_keep", source="review", cause={"applied_by": "said"})
    do("2026-11-21", "drop", "m_drop", hh=21)
    for key, bucket in (("m_report", "hour"), ("m_ontime", "few_hours"), ("m_move", "day"), ("m_reopen", "unsure"),
                        ("p_large1", "few_days"), ("m_large2", "week_plus"), ("m_large3", "day"), ("m_large4", "few_days")):
        answer("2026-11-22", key, bucket)
    do("2026-11-24", "fade", "m_fade", source="automation")
    do("2026-11-25", "done", "c_late", source="canvas")

    # Records of stage 1a and the rest, inserted as their writers would leave them.
    conn.executemany("INSERT INTO recordings (ref, start_utc, duration_s, seen_at) VALUES (?, ?, ?, ?)",
                     [("rec_a", at("2026-11-02", 18), 1800, at("2026-11-02")), ("rec_b", at("2026-11-10", 18), 3600, at("2026-11-10"))])
    conn.executemany("INSERT INTO mentions (task_id, source_kind, source_ref, at) VALUES (?, 'plaud', ?, ?)",
                     [(ids["p_keep"], "rec_a", at("2026-11-02")), (ids["p_keep"], "rec_b", at("2026-11-10"))])
    for day, looked in (("2026-11-12", 6), ("2026-11-19", 10)):
        conn.execute("INSERT INTO walks (kind, day, started_at, looked, state, ended_at) VALUES ('review', ?, ?, ?, 'ended', ?)",
                     (day, at(day, 17), looked, at(day, 18)))
    for day, mode in (("2026-11-20", "review"), ("2026-11-22", "assist")):
        conn.execute("INSERT INTO aloud_sessions (started_at, last_at, mode, ended_at) VALUES (?, ?, ?, ?)", (at(day), at(day), mode, at(day, 21)))
    for kind, key, day in (("took", "m_report", "2026-11-05"), ("took", "m_ontime", "2026-11-20"), ("took", "m_reopen", "2026-11-12"),
                           ("took", "m_xs2", "2026-11-12"), ("took", "imp_done", "2026-11-02"), ("dropped", "m_bike", "2026-11-06"),
                           ("dropped", "p_notreal", "2026-11-12")):
        conn.execute("INSERT INTO followups (kind, task_id, made_at, why) VALUES (?, ?, ?, ?)", (kind, ids[key], at(day, 21), "close"))
    ev = lambda tid, kind, ref, day, account=None, verdict=None: conn.execute(
        "INSERT INTO evidence (task_id, kind, ref, account, label, at, judged_at, verdict) VALUES (?, ?, ?, ?, 'x', ?, ?, ?)",
        (tid, kind, json.dumps(ref), account, at(day), at(day, 21) if verdict else None, verdict)).lastrowid
    ev(ids["m_report"], "proposal", {"op": "done", "task_id": ids["m_report"]}, "2026-11-05", verdict="applied")
    ev(None, "proposal", {"op": "create", "fields": {"name": "Answer the letter"}, "mail": {"ref": "c1"}}, "2026-11-06", account="mail-1", verdict="dismissed")
    ev(ids["m_past"], "proposal", {"op": "set", "task_id": ids["m_past"], "fields": {"context": "x"}}, "2026-11-07", account="ripple")
    link = ev(ids["p_heard"], "link_suggestion", {"kind": "part_of", "a": ids["p_heard"], "b": ids["p_keep"], "signal": "recording"}, "2026-11-08")
    ev(ids["m_alone"], "filing", {"field": "project", "value": "Project A"}, "2026-11-09")
    conn.commit()
    judged = _act(conn, cfg, [{"op": "judge_evidence", "fields": {"evidence_id": link, "verdict": "applied"}}], "review", "2026-11-08", hh=21)
    batches.undo(conn, judged["batch_id"])
    conn.execute("UPDATE batches SET undone_at = ? WHERE id = ?", (at("2026-11-08", 22), judged["batch_id"]))
    conn.execute("INSERT INTO stats_day_counts (day, scope_kind, scope, counts_json) VALUES ('2026-11-20', 'activity', 'all', ?)",
                 (json.dumps({"cards": {"made": {"task": 2}, "accepted": 1, "discarded": 0, "expired": 0},
                              "lookups": {"asked": 0, "asked_first": 0, "sent": 0, "ended": {}}, "egress": {"kind": {}}}),))
    conn.commit()
    return ids
