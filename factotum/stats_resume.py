"""Task stats stage 3: the resume export (design §15, §16 as §15 adopts them, §19). One private Markdown document for a span (two
days, or all time), built by Python from the resume audience of the stats engine, for the owner to paste into a resume or to
hand to a Claude conversation (the `stats_resume` tool). Its readers are he and whatever he pastes it into: a model reads the
tool's result, and through the claude.ai connector that result leaves the machine.

The only strings that can reach the text: the fixed words of `WORDS`, his resume labels and descriptions of `resume: detail`
projects, highlights he approved for the resume, the tag lists' SHOWN names (`public_name`, else `name`; never the compute's
`tag_names`, which are the lists' private names), numbers, ISO days and months. A project counted without a name
(`aggregate`) is in every figure and named nowhere; a `none` project is nowhere (`stats.select` drops it before anything is
computed). A detail project is named by its resume label only, never its internal name and never its key.

    span(frm, to)                     both days or neither (ValueError(WORDS["bad_span"]) else)
    inputs(conn, cfg, today, frm, to) the ONE reader: stats.select(…, "resume"), one resume compute, the engine's facts (the
                                      highlights' anchors and the multi-step work worked on in the span), the approved resume
                                      highlights, the lists' shown names, stats_public.shipped_names and forbidden(…, "resume")
    build(inp, cfg, today)            the tree: numbers, days, months, codes and `Label`s only
    render(tree)                      the Markdown text
    walk(text, labels, forbidden_, shipped)   the last check over the finished text, fail-closed, built from stats_public's
                                      own search (name_conflicts, hidden_in, _cut, _found, _patterns): never a second rule
    export(conn, cfg, today, frm, to, budget=)   span → visibility.problems → nothing set → inputs → build → render → walk

By construction first: no function here takes a task row, an engine `name`, an internal project name, a highlight's draft, a
list key, a task id or a project key into the text; ids and keys are joins inside `inputs` and `build` only. Nothing here writes
anything (no file, no row, no setting) or reaches the network; stats_public never imports this module."""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date

from . import stats, stats_public as SP, tags as TG, visibility as V

HIGHLIGHT_SQL = ("SELECT task_id, text FROM highlights WHERE state = 'approved' AND resume_at IS NOT NULL AND text IS NOT NULL "
                 "ORDER BY id")
DAY_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
MONTHS = SP.MONTHS
COUNTED = ("c_outside", "c_own", "c_waiting", "c_step", "c_delivered", "c_short")     # §4.6's resume column: never c_by_hand
CLASSES = ("outside", "own")

# Every fixed word of the export and of its refusals. D: the design's line (2026-11-25-task-stats-design.md); the rest the
# planner's (the plan's Task 2) or this builder's variants for one (each said in the task's report). Read by
# tests/test_resume_export.py::test_the_words_pass_the_forbidden_list.
WORDS = {
    "first": "Private. Built by Factotum from your own task records on {day}. Check it before pasting it anywhere.",   # D 2640
    "title": "# Resume context",
    "covers": "Covers {from} to {to}.",                                                    # D 2647, as days
    "cut": "{n} rows were left out to keep this short; the Stats tab's Resume context has them all.",
    "cut_one": "1 row was left out to keep this short; the Stats tab's Resume context has it.",
    "too_long": "This span is too long for one answer; ask for a shorter span, or open Resume context on the Stats tab.",
    "all_head": "All the work counted here",
    "finished": "Tasks finished: {n}",
    "not_named": ", {k} of them in work not named here",                                   # D 2291, 2627
    "kinds": "Kinds of work",
    "skills": "Skills",
    "signals": "Signals",
    "active": "Active from {first} to {last}.",
    "active_one": "Active in {month}.",
    # the effort line says its base (fix pass, item 1; §16.7): which of the finished tasks the hours are for, and why the rest
    # are not in them, so "Tasks finished: 29" beside it can never read as 29 tasks in those hours
    "effort": "Effort: {hours} for {base}, {how}{large}{rest}.",
    "effort_large": "Effort: large tasks, a few days to several weeks each, for {base}{rest}.",
    "effort_large_one": "Effort: a large task, a few days to several weeks, for {base}{rest}.",
    "effort_none": "Effort: not estimated; the {n} tasks finished are not in the hours (no size, no close day of their own, or "
                   "counted through their steps).",
    "effort_none_one": "Effort: not estimated; the 1 task finished is not in the hours (no size, no close day of its own, or "
                       "counted through its steps).",
    "base_all": "all {n} tasks finished",
    "base_one": "the 1 task finished",
    "base_some": "{n} of the {of} tasks finished",
    "rest": "; the other {n} are not in the hours (no size, no close day of their own, or counted through their steps)",
    "rest_one": "; the other 1 is not in the hours (no size, no close day of its own, or counted through its steps)",
    "at_least": "at least ",
    "hours_about": "about {lo} to {hi} hours",
    "hours_up_to": "up to {hours}",
    "hours_under": "under 10 hours",
    "from_answers": "estimated from your answers",                                         # D 2614; the number once, m_answers
    "from_sizes": "estimated from task sizes, not yet checked against your answers",       # D 2615
    "large": "; plus {n} large tasks, a few days to several weeks each",                   # D 2616
    "large_one": "; plus 1 large task, a few days to several weeks",
    # a counted noun that reads right at 1 (fix pass, item 10): `_count` picks the pair, never a number word
    "n_step": "{n} step",
    "n_steps": "{n} steps",
    "n_task": "{n} task",
    "n_tasks": "{n} tasks",
    "n_hour": "{n} hour",
    "n_hours": "{n} hours",
    "n_week": "{n} week",
    "n_weeks": "{n} weeks",
    "n_day": "{n} day",
    "n_days": "{n} days",
    "meetings": "About {n} hours of recorded meetings.",                                   # D 2617
    "meetings_one": "About an hour of recorded meetings.",
    "meetings_under": "Under an hour of recorded meetings.",
    "outside": "Outside deadlines",
    "own": "Your own commitments",
    "came": "{came} came due: {on_time} on time, {within_day} within a day, {late} late, {missed} missed, {aside} set aside, "
            "{lapsed} let lapse; {outside_rate} outside the rate.",
    "came_dropped": "{came} came due: {on_time} on time, {within_day} within a day, {late} late, {missed} missed, {aside} set "
                    "aside, {dropped_after} dropped after the day, {lapsed} let lapse; {outside_rate} outside the rate.",
    "usual": " Late ones were usually {days} late.",
    "usual_one": " Late ones were usually a day late.",
    "since": " Since {month}.",
    "imported_outside": " Before that, {n} outside deadlines closed as recorded by the tools of the time.",   # D 2602
    "imported_outside_one": " Before that, 1 outside deadline closed as recorded by the tools of the time.",
    "kinds_of": "Kinds of work: {rows}.",
    "kind_row": "{name} {n} of {of} ({pct}%)",
    "skills_of": "Skills: {rows}.",
    "signals_of": "Signals: {rows}.",
    "c_outside": "Outside deadline",
    "c_own": "Own commitment",
    "c_waiting": "Someone was waiting",
    "c_step": "Step toward a goal",
    "c_delivered": "Delivered",
    "c_short": "On short notice",
    "multi": "Multi-step work",
    "multi_done": "Multi-step work finished in {month}, {steps}",                          # D 2610
    "goal_done": "A long-term goal reached in {month}, {steps}",                           # D 2611
    # a reached one with a resume highlight (fix pass, item 4): his words as he ended them, then the month and the steps
    "hl_done": "; finished in {month}, {steps}",
    "hl_done_new": " Finished in {month}, {steps}",
    "hl_goal": "; a long-term goal reached in {month}, {steps}",
    "hl_goal_new": " A long-term goal reached in {month}, {steps}",
    "multi_open": "Multi-step work in progress, {closed} of {steps} closed",
    "goal_open": "A long-term goal in progress, {closed} of {steps} closed",
    "left_open": ", with {steps} left open",
    "span": ", across about {weeks}",                                                       # D 2606
    "span_one": ", within about a week",
    "recorded": "; recorded in {month}",                                                   # §16.11
    "kinds_line": "; kinds: {list}",
    "skills_line": "; skills: {list}",
    "highlights": "Highlights",
    "other_work": "Other work",                                                            # D 2619
    "method": "How these numbers are made",
    "m_exact": "Every count here is exact and comes from your own task records.",
    "m_left_out": "Projects you chose not to include are left out of every figure.",
    "m_unnamed": "These figures may include work in projects that are not named here.",
    "m_counted": "A task counts in kinds of work, skills and signals when it was finished in the span, marked as being worked on "
                 "in it, or when one of its steps was finished in it; tasks finished count by the day they were closed.",
    "m_on_time": "On time means on or before the day. Closes are recorded to the day, when a sweep or a review saw them.",
    "m_classes": "Outside deadlines and your own commitments are two figures and are never added.",
    "m_effort": "Effort is an estimate from task sizes and your answers, never a record of hours; one piece of work may be "
                "counted twice where two tasks stand for it.",
    "m_answers": "Effort ranges are estimated from your answers on {tasks}.",              # fix pass, item 2: the number once
    "m_tags": "Kinds of work, skills and signals were tagged by a language model and can be corrected by you.",
    "m_longterm": "A long-term goal is work you marked as one.",
    "m_imported": "Records before {month} were imported from your Notion task list. Their finish dates are Notion's and were "
                  "not checked.",                                                          # D 2652, adapted
    "nothing": "No project is set for the resume yet. To include one, give it resume: detail and a resume_name (or resume: "
               "aggregate to count it without a name) in taxonomy.projects in your config file, then restart Factotum.",
    "refused_tool": "The resume settings in the config file need putting right before this can be built; the Stats tab's Resume "
                    "context says what.",
    "walk_failed": "The finished text held something that is not on the allowlist; nothing was built.",
    "name_hidden": "A kind, skill or signal name holds the name of a project you do not name here; give the entry a "
                   "public_name, or retire it.",
    "project_hidden": "A project's resume name holds the name of a project you do not name here.",
    "free_hidden": "A hidden name stands in {slot}.",
    "slot_description": "the description of {label}",
    "slot_highlight": "a highlight of {label}",
    "bad_span": "from and to are days (YYYY-MM-DD) and go together; neither means all time.",
    **{f"m{i + 1:02d}": m for i, m in enumerate(MONTHS)},
}
METHOD = ("m_exact", "m_left_out", "m_unnamed", "m_counted", "m_on_time", "m_classes", "m_effort", "m_tags", "m_longterm")


@dataclass(frozen=True)
class Label:
    """An allowlisted string of the text: a name slot (`slot` kind, skill, signal or project: his config's or the lists' shown
    words) or one of his free texts (`slot` description or highlight, searched whole; `project` the label of the project it
    stands under, for the reason that names its slot)."""
    text: str
    slot: str
    project: str = ""

    @property
    def free(self) -> bool:
        return self.slot in ("description", "highlight")


@dataclass(frozen=True)
class Export:
    state: str                                     # ok | nothing_visible | refused
    text: str
    frm: str | None
    to: str | None
    reasons: list[str] = field(default_factory=list)
    conflicts: list[dict] = field(default_factory=list)    # [{slot, name}]: HIS only (the page route's `private`)
    cut: int = 0                                   # rows and lines the tool's budget left out; -1: the too_long sentence alone


# ---- the span -------------------------------------------------------------------------------------------------------------------

def _day(v) -> date | None:
    if not isinstance(v, str) or not DAY_RE.fullmatch(v):
        return None
    try:
        return date.fromisoformat(v)
    except ValueError:
        return None


def span(frm, to) -> tuple[str | None, str | None]:
    """(from, to) as ISO days, or (None, None) for all time: both days or neither (a blank is absent), and from on or before to;
    else ValueError(WORDS["bad_span"])."""
    frm = None if frm is None or (isinstance(frm, str) and not frm.strip()) else frm
    to = None if to is None or (isinstance(to, str) and not to.strip()) else to
    if frm is None and to is None:
        return None, None
    a, b = _day(frm.strip() if isinstance(frm, str) else frm), _day(to.strip() if isinstance(to, str) else to)
    if a is None or b is None or a > b:
        raise ValueError(WORDS["bad_span"])
    return a.isoformat(), b.isoformat()


# ---- reading --------------------------------------------------------------------------------------------------------------------

def _int(v) -> int:
    return v if isinstance(v, int) and not isinstance(v, bool) else 0


def _detail(cfg) -> dict[str, V.Shown]:
    """{resume key: Shown} of the resume-detail projects (their key a usable slug), in the order of the config."""
    out = {}
    for name, s in V.of(cfg, "resume").items():
        k = V.public_key(cfg, "resume", name)
        if s.setting == "detail" and k and k != V.OTHER and s.label and k not in out:
            out[k] = s
    return out


def inputs(conn, cfg, today: date, frm: str | None, to: str | None) -> dict:
    """The ONE reader (only once `visibility.problems(cfg, "resume")` is empty): the record `select`ed for the resume before
    anything is computed; one resume compute for the span (custom, or all time); the engine's facts on the selected record (a
    highlight's anchor finished and closed in the span; the multi-step tasks worked on in it, by `stats._worked_days`); the
    approved resume highlights whose anchor is a task of a detail key; the lists' shown names; the shipped names; and the
    resume's hidden list. The private record is dropped here and passed nowhere."""
    sel = stats.select(stats.read(conn, cfg), cfg, "resume")
    params = {"period": "custom", "from": frm, "to": to} if frm else {"period": "all"}
    res = stats.compute(sel, cfg, params, today, audience="resume")
    fx = stats.facts(sel, cfg, today)
    x = stats._Ctx(sel, fx, cfg, res["params"], today, audience="resume")
    worked = stats._worked_days(x)
    goals_worked = frozenset(i for i, days in worked.items() if any(stats._within(d, x.rng) for d in days))
    detail = _detail(cfg)
    highlights = []
    for h in stats._select(conn, HIGHLIGHT_SQL):
        f = fx.get(h["task_id"])
        if f is None or f["project"] not in detail or not isinstance(h["text"], str) or not h["text"].strip():
            continue                                    # §15: only anchors in a detail project
        if not (f["finished"] and stats._within(f["close_day"], x.rng)):
            continue                                    # finished, by the engine's facts, and closed in the span
        highlights.append({"task_id": h["task_id"], "key": f["project"], "text": h["text"].strip()})
    lists = TG.lists(cfg, conn)
    names = {lst: {e.key: (e.public_name or e.name) for e in es} for lst, es in lists.items()}
    return {"res": res, "detail": detail, "highlights": highlights, "names": names, "goals_worked": goals_worked,
            "rng": x.rng, "shipped": SP.shipped_names(lists), "forbidden": SP.forbidden(conn, cfg, "resume"),
            "kept": frozenset(t["id"] for t in sel.tasks)}


# ---- the tree -------------------------------------------------------------------------------------------------------------------

MONTH_RE = re.compile(r"[0-9]{4}-[0-9]{2}")


def _month(d) -> str | None:
    """A day or a month as "YYYY-MM", else None."""
    if isinstance(d, date):
        return f"{d.year:04d}-{d.month:02d}"
    if isinstance(d, str) and (DAY_RE.fullmatch(d) or MONTH_RE.fullmatch(d)):
        return d[:7]
    return None


def _project_label(s: V.Shown) -> str:
    """A detail project's resume label (resume_name, else public_name): never its internal name (`s.name`), never its key."""
    return s.label


def _within(day, rng) -> bool:
    d = _day(day) if isinstance(day, str) else day
    return isinstance(d, date) and stats._within(d, rng)


def _effort(w: dict | None, where: dict) -> dict | None:
    """One key's effort from its Where it went row (`lo`, `hi`, `form`, `at_least`, `large`, and its base: `finished`,
    `in_hours`, `not_in_hours`) and the panel's label. The export sums nothing: every count is the engine's."""
    if not isinstance(w, dict):
        return None
    large, rest = _int(w.get("large")), _int(w.get("not_in_hours"))
    form = w.get("form") if w.get("form") in ("about", "up_to", "under_10") else None
    if form is None and large <= 0 and rest <= 0:
        return None
    checked = where.get("label") == "checked"
    return {"form": form, "lo": _int(w.get("lo")), "hi": _int(w.get("hi")), "at_least": w.get("at_least") is True,
            "how": "from_answers" if checked else "from_sizes", "large": large, "finished": _int(w.get("finished")),
            "in_hours": _int(w.get("in_hours")), "rest": rest}


def _meetings(where: dict, key: str) -> float | None:
    for r in (where.get("meetings") or {}).get("rows") or []:
        if r.get("key") == key and isinstance(r.get("hours"), (int, float)) and not isinstance(r.get("hours"), bool):
            return float(r["hours"]) if r["hours"] > 0 else None
    return None


def _classes(follow: dict, key: str, rng) -> tuple[list[dict], str | None, int]:
    """([each class with work in it, from the lived era's row of the key], the lived era's month when the span reaches before
    it, the imported era's outside deadlines of the key that closed (D17))."""
    lived = (follow.get("lived_rows") or {}).get(key) or {}
    out = []
    for cls in CLASSES:
        c = lived.get(cls) or {}
        came = _int(c.get("came"))
        if came <= 0:
            continue
        row = {"cls": cls, "came": came, "rate_out": max(0, came - _int(c.get("resolved")))}
        for k in ("on_time", "within_day", "late", "missed", "aside", "dropped_after", "lapsed"):
            row[k] = _int(c.get(k))
        med = c.get("late_days_median")
        row["usual"] = med if isinstance(med, int) and not isinstance(med, bool) and row["late"] > 0 and med > 0 else None
        out.append(row)
    imported = 0
    for r in follow.get("split_rows") or []:
        if r.get("key") == key:
            imported = _int((r.get("outside") or {}).get("imported"))
    since_day = _day(lived.get("since")) if isinstance(lived.get("since"), str) else None
    since = _month(since_day) if since_day and (rng[0] is None or rng[0] < since_day) and (out or imported) else None
    return out, since, imported


def _shown_rows(fw_rows, lst: str, names: dict, keep) -> list[dict]:
    """The list's rows that have a shown name (a model-read signal but `deliverable`, a counted one of COUNTED), as
    {name: Label | code, n, projects}: the list key is a lookup here and goes no further."""
    out = []
    for r in fw_rows or []:
        key, n = r.get("key"), _int(r.get("tasks"))
        if n <= 0 or not keep(r):
            continue
        if lst == "signal" and r.get("kind") == "counted":
            if key not in COUNTED:
                continue
            name = key                                  # a code: render says WORDS[code]
        elif key in names[lst] and not (lst == "signal" and key == stats.DELIVERABLE):
            name = Label(names[lst][key], {"type": "kind"}.get(lst, lst))
        else:
            continue
        out.append({"name": name, "n": n, "projects": r.get("projects") if isinstance(r.get("projects"), dict) else {}})
    return out


def _sort_key(r):
    return (-r["n"], (r["name"].text if isinstance(r["name"], Label) else WORDS[r["name"]]).casefold())


def _multi_line(row: dict, names: dict, highlight: Label | None) -> dict:
    """One multi-step task's line, never its name: a reached one as its resume highlight if it has one, else in fixed words;
    an open one in fixed words; the steps, the span (reached work only, §15; fix pass, item 8), when it was recorded, its
    kinds and skills by shown name."""
    reached = row.get("reached_on") is not None
    steps, closed = _int(row.get("steps")), _int(row.get("closed"))
    kind = ("goal_done" if row.get("longterm") else "multi_done") if reached else (
        "goal_open" if row.get("longterm") else "multi_open")
    days = row.get("span_days")
    line = {"kind": kind, "month": _month(row.get("reached_on")), "steps": steps, "closed": closed,
            "left_open": max(0, steps - closed) if reached else 0,
            "weeks": int(days / 7 + 0.5) if reached and isinstance(days, int) and not isinstance(days, bool) and days >= 0 else None,
            "recorded": _month(row.get("recorded_on")),
            "kinds": [Label(names["type"][k], "kind") for k in sorted(row.get("types") or [], key=lambda k: names["type"].get(k, k).casefold())
                      if k in names["type"]],
            "skills": [Label(names["skill"][k], "skill") for k in sorted(row.get("skills") or [], key=lambda k: names["skill"].get(k, k).casefold())
                       if k in names["skill"]]}
    if reached and highlight is not None:
        line["highlight"] = highlight
    return line


def build(inp: dict, cfg, today: date) -> dict:
    """The tree: numbers, ISO days, months, codes and `Label`s. It reads only the fields of the resume compute that Task 1's
    report allows (never `tag_names`, an engine `name`, a task id or a key as text), the config's resume labels and
    descriptions of detail projects, the lists' shown names and the approved resume highlights."""
    res, detail, names, rng = inp["res"], inp["detail"], inp["names"], inp["rng"]
    p = res["panels"]
    flow, follow, where, kinds, signals, multi, months = (p[k] for k in ("flow", "follow", "where", "kinds", "signals", "multi", "months"))
    by_project = months.get("projects") or {}
    active = months.get("active") or {}
    kfw, sfw = kinds.get("finished_or_worked") or {}, signals.get("finished_or_worked") or {}
    tagged = {**(kfw.get("tagged_by_project") or {}), **(sfw.get("tagged_by_project") or {})}
    sig_keep = lambda r: r.get("kind") in ("model", "counted")
    rows = {"kinds": _shown_rows(kfw.get("types"), "type", names, lambda r: True),
            "skills": _shown_rows(kfw.get("skills"), "skill", names, lambda r: True),
            "signals": _shown_rows(sfw.get("signals"), "signal", names, sig_keep)}
    frm = res["range"].get("from") or res["coverage"].get("from") or res["range"].get("to")
    tree: dict = {"day": today.isoformat(), "from": frm, "to": res["range"].get("to"), "cut": 0}
    finished = _int((flow.get("figures") or {}).get("finished"))
    other_finished = _int((by_project.get(V.OTHER) or {}).get("finished"))
    tree["all"] = {"finished": finished, "other": other_finished,
                   **{k: [{"name": r["name"], "n": r["n"], "other": _int(r["projects"].get(V.OTHER))}
                          for r in sorted(v, key=_sort_key)] for k, v in rows.items()}}

    hl_goal: dict[int, Label] = {}
    hl_rest: dict[str, list[Label]] = {}
    mrows = [r for r in multi.get("rows") or [] if r.get("project") in detail]
    goal_ids = {r.get("id") for r in mrows if r.get("reached_on") is not None}
    for h in inp.get("highlights") or []:
        if h["key"] not in detail:
            continue
        lab = Label(h["text"], "highlight", _project_label(detail[h["key"]]))
        if h["task_id"] in goal_ids and h["task_id"] not in hl_goal:
            hl_goal[h["task_id"]] = lab
        else:
            hl_rest.setdefault(h["key"], []).append(lab)

    projects = []
    for key, s in sorted(detail.items(), key=lambda kv: (_project_label(kv[1]).casefold(), _project_label(kv[1]))):
        label = _project_label(s)
        w = next((r for r in where.get("rows") or [] if r.get("key") == key), None)
        cls, since, imported = _classes(follow, key, rng)
        lines = []
        for r in mrows:
            if r.get("project") != key:
                continue
            if r.get("reached_on") is not None:
                if not _within(r["reached_on"], rng):
                    continue
            elif not (r.get("at_least") and r.get("id") in inp.get("goals_worked", ())):
                continue                                # a6: reached in the span, or open and worked on in it
            lines.append(_multi_line(r, names, hl_goal.get(r.get("id"))))
        lines.sort(key=lambda ln: (ln["month"] is None, ln["month"] or "", ln["recorded"] or ""))
        pr = {"label": Label(label, "project"),
              "description": Label(s.description, "description", label) if s.description else None,
              "active": list(active[key]) if isinstance(active.get(key), list) and len(active[key]) == 2 else None,
              "finished": _int((by_project.get(key) or {}).get("finished")),
              "effort": _effort(w, where), "meetings": _meetings(where, key),
              "classes": cls, "since": since, "imported": imported,
              "kinds": [{"name": r["name"], "n": _int(r["projects"].get(key)), "of": _int((tagged.get("types") or {}).get(key))}
                        for r in sorted(rows["kinds"], key=lambda r: (-_int(r["projects"].get(key)), _sort_key(r)))
                        if _int(r["projects"].get(key)) > 0 and _int((tagged.get("types") or {}).get(key)) > 0],
              "skills": [{"name": r["name"], "n": _int(r["projects"].get(key))}
                         for r in sorted(rows["skills"], key=lambda r: (-_int(r["projects"].get(key)), _sort_key(r)))
                         if _int(r["projects"].get(key)) > 0],
              "signals": [{"name": r["name"], "n": _int(r["projects"].get(key))}
                          for r in sorted(rows["signals"], key=lambda r: (-_int(r["projects"].get(key)), _sort_key(r)))
                          if _int(r["projects"].get(key)) > 0],
              "multi": lines, "highlights": hl_rest.get(key, [])}
        if (pr["active"] or pr["finished"] or pr["effort"] or pr["meetings"] or pr["classes"] or pr["imported"] or lines
                or pr["highlights"]):
            projects.append(pr)
    tree["projects"] = projects

    w = next((r for r in where.get("rows") or [] if r.get("key") == V.OTHER), None)
    cls, since, imported = _classes(follow, V.OTHER, rng)
    other = {"finished": other_finished, "effort": _effort(w, where), "meetings": _meetings(where, V.OTHER), "classes": cls,
             "since": since, "imported": imported}
    tree["other"] = other if (V.OTHER in active or other_finished or other["effort"] or other["meetings"] or cls or imported) else None
    # the answers the checked hours rest on are said once, in the method notes (fix pass, item 2), when some line gives hours
    efforts = [pr["effort"] for pr in projects] + ([other["effort"]] if tree["other"] else [])
    n = _int(where.get("answers_used"))
    tree["answers"] = n if where.get("label") == "checked" and n > 0 and any(e and e["form"] for e in efforts) else None
    cov = res.get("coverage") or {}
    tree["imported"] = _month(cov.get("history_since")) if cov.get("imported") and cov.get("history_since") else None
    return tree


def labels_in(tree) -> list[Label]:
    """Every Label the tree holds, in the order met."""
    out: list[Label] = []

    def go(v):
        if isinstance(v, Label):
            out.append(v)
        elif isinstance(v, dict):
            for x in v.values():
                go(x)
        elif isinstance(v, list):
            for x in v:
                go(x)
    go(tree)
    return out


# ---- the text -------------------------------------------------------------------------------------------------------------------

MD_SPECIAL = re.compile(r"([\\`\[\]<>#])")
MD_LEAD = re.compile(r"^([-+=*_~]|[0-9]+[.)])")


def md(s: str) -> str:
    """A text of his (a label, a description, a highlight) as one Markdown line that cannot change the document's structure:
    every run of white space (line breaks and the Unicode line and paragraph separators included) one space, control
    characters dropped, a backslash, a backtick, `[`, `]`, `<`, `>` and `#` escaped with a backslash wherever they stand, and a
    leading list, rule, fence or numbered-list mark (`- + = * _ ~`, `1.`, `1)`) escaped. So a leading `#` is no heading,
    `[x](y)` no link, `<a>` no tag and a line of three backticks no code block; emphasis is left as he wrote it."""
    s = "".join(" " if unicodedata.category(ch) in ("Cc", "Zl", "Zp") else ch for ch in (s if isinstance(s, str) else ""))
    s = re.sub(r"\s+", " ", s).strip()
    s = MD_SPECIAL.sub(r"\\\1", s)
    m = MD_LEAD.match(s)
    if m:
        s = s[:m.end() - 1] + "\\" + s[m.end() - 1:]
    return s


def _m(month: str | None) -> str:
    """A month as said: "September 2026"."""
    return f"{WORDS['m' + month[5:7]]} {month[:4]}" if isinstance(month, str) and len(month) == 7 else ""


def _name(v) -> str:
    return md(v.text) if isinstance(v, Label) else WORDS[v]


def _count(n: int, noun: str) -> str:
    """A counted noun that reads right at 1 ("1 step", "2 steps"), from WORDS' paired entries (fix pass, item 10)."""
    return WORDS[f"n_{noun}" if n == 1 else f"n_{noun}s"].format(n=n)


def _base(n: int, of: int) -> str:
    """Which of the finished tasks a figure is for: all of them, the one, or n of them."""
    if n == of:
        return WORDS["base_one"] if n == 1 else WORDS["base_all"].format(n=n)
    return WORDS["base_some"].format(n=n, of=of)


def _effort_line(e: dict) -> str:
    """The effort line with its base said (fix pass, item 1): the hours are for `in_hours` of the `finished` tasks, the large
    ones stand beside them, and the rest are said to be outside the hours; when none is in the hours, no hours at all."""
    rest = "" if e["rest"] <= 0 else WORDS["rest_one"] if e["rest"] == 1 else WORDS["rest"].format(n=e["rest"])
    if e["form"] is None and e["large"] <= 0:
        return WORDS["effort_none_one"] if e["finished"] == 1 else WORDS["effort_none"].format(n=e["finished"])
    if e["form"] is None:
        words = WORDS["effort_large_one"] if e["large"] == 1 else WORDS["effort_large"]
        return words.format(base=_base(e["large"], e["finished"]), rest=rest)
    hours = (WORDS["hours_about"].format(lo=e["lo"], hi=e["hi"]) if e["form"] == "about" else
             WORDS["hours_up_to"].format(hours=_count(e["hi"], "hour")) if e["form"] == "up_to" else WORDS["hours_under"])
    large = "" if e["large"] <= 0 else WORDS["large_one"] if e["large"] == 1 else WORDS["large"].format(n=e["large"])
    return WORDS["effort"].format(hours=(WORDS["at_least"] if e["at_least"] else "") + hours,
                                  base=_base(e["in_hours"], e["finished"]), how=WORDS[e["how"]], large=large, rest=rest)


def _meetings_line(h: float) -> str:
    n = int(h + 0.5)
    return WORDS["meetings_under"] if h < 1 else WORDS["meetings_one"] if n == 1 else WORDS["meetings"].format(n=n)


def _class_lines(classes: list, since, imported: int) -> list[str]:
    out = []
    for c in classes:
        words = WORDS["came_dropped"] if c["dropped_after"] else WORDS["came"]
        line = words.format(came=c["came"], on_time=c["on_time"], within_day=c["within_day"], late=c["late"],
                            missed=c["missed"], aside=c["aside"], dropped_after=c["dropped_after"], lapsed=c["lapsed"],
                            outside_rate=c["rate_out"])
        if c["usual"] is not None:
            line += WORDS["usual_one"] if c["usual"] == 1 else WORDS["usual"].format(days=_count(c["usual"], "day"))
        if since:
            line += WORDS["since"].format(month=_m(since))
        if c["cls"] == "outside" and imported:
            line += _imported(imported)
        out += [f"### {WORDS[c['cls']]}", "", line, ""]
    if imported and not any(c["cls"] == "outside" for c in classes):
        out += [f"### {WORDS['outside']}", "", _imported(imported).strip(), ""]
    return out


def _imported(n: int) -> str:
    return WORDS["imported_outside_one"] if n == 1 else WORDS["imported_outside"].format(n=n)


def _figures(pr: dict) -> list[str]:
    """The lines a named project and Other work share: finished, effort, meetings."""
    out = [WORDS["finished"].format(n=pr["finished"]), ""]
    if pr["effort"]:
        out += [_effort_line(pr["effort"]), ""]
    if pr["meetings"]:
        out += [_meetings_line(pr["meetings"]), ""]
    return out


def _multi_text(ln: dict) -> str:
    steps = _count(ln["steps"], "step")
    if "highlight" in ln:
        # his words unchanged, ending as he ended them; then the month reached and the steps (fix pass, item 4): a new
        # sentence after his own full stop, else a clause
        head = md(ln["highlight"].text)
        new = head.endswith((".", "!", "?"))
        key = ("hl_goal" if ln["kind"] == "goal_done" else "hl_done") + ("_new" if new else "")
        head += WORDS[key].format(month=_m(ln["month"]), steps=steps)
    elif ln["kind"] in ("multi_done", "goal_done"):
        head = WORDS[ln["kind"]].format(month=_m(ln["month"]), steps=steps)
    else:
        head = WORDS[ln["kind"]].format(closed=ln["closed"], steps=steps)
    if ln["left_open"]:
        head += WORDS["left_open"].format(steps=_count(ln["left_open"], "step"))
    if ln["weeks"] is not None:
        head += WORDS["span_one"] if ln["weeks"] <= 1 else WORDS["span"].format(weeks=_count(ln["weeks"], "week"))
    if ln["recorded"]:
        head += WORDS["recorded"].format(month=_m(ln["recorded"]))
    if ln["kinds"]:
        head += WORDS["kinds_line"].format(list=", ".join(md(k.text) for k in ln["kinds"]))
    if ln["skills"]:
        head += WORDS["skills_line"].format(list=", ".join(md(k.text) for k in ln["skills"]))
    return f"- {head}."


def render(tree: dict) -> str:
    """The Markdown text. Exact numbers stand once, here; every string is a WORDS entry, a month, a day, a number or a Label
    drawn through `md`. Ends with one newline."""
    L = [WORDS["first"].format(day=tree["day"]), "", WORDS["title"], "", WORDS["covers"].format(**{"from": tree["from"], "to": tree["to"]})]
    if tree.get("cut"):
        L.append(WORDS["cut_one"] if tree["cut"] == 1 else WORDS["cut"].format(n=tree["cut"]))
    a = tree["all"]
    tot = WORDS["finished"].format(n=a["finished"]) + (WORDS["not_named"].format(k=a["other"]) if a["other"] > 0 else "")
    L += ["", f"## {WORDS['all_head']}", "", tot, ""]
    for k in ("kinds", "skills", "signals"):
        if a[k]:
            L += [f"### {WORDS[k]}", ""]
            L += [f"- {_name(r['name'])}: {r['n']}" + (WORDS["not_named"].format(k=r["other"]) if r["other"] > 0 else "") for r in a[k]]
            L.append("")
    for pr in tree["projects"]:
        L += [f"## {md(pr['label'].text)}", ""]
        if pr["description"]:
            L += [md(pr["description"].text), ""]
        if pr["active"]:
            first, last = pr["active"]
            L += [WORDS["active_one"].format(month=_m(first)) if first == last else WORDS["active"].format(first=_m(first), last=_m(last)), ""]
        L += _figures(pr)
        if pr["kinds"]:
            L += [WORDS["kinds_of"].format(rows=", ".join(WORDS["kind_row"].format(name=_name(r["name"]), n=r["n"], of=r["of"],
                                                                                   pct=int(100 * r["n"] / r["of"] + 0.5))
                                                          for r in pr["kinds"])), ""]
        for k in ("skills", "signals"):
            if pr[k]:
                L += [WORDS[k + "_of"].format(rows=", ".join(f"{_name(r['name'])} {r['n']}" for r in pr[k])), ""]
        L += _class_lines(pr["classes"], pr["since"], pr["imported"])
        if pr["multi"]:
            L += [f"### {WORDS['multi']}", ""] + [_multi_text(ln) for ln in pr["multi"]] + [""]
        if pr["highlights"]:
            L += [f"### {WORDS['highlights']}", ""] + [f"- {md(h.text)}" for h in pr["highlights"]] + [""]
    o = tree.get("other")
    if o:
        L += [f"## {WORDS['other_work']}", ""] + _figures(o) + _class_lines(o["classes"], o["since"], o["imported"])
    L += [f"## {WORDS['method']}", ""]
    for k in METHOD:
        L.append(f"- {WORDS[k]}")
        if k == "m_effort" and tree.get("answers"):
            L.append("- " + WORDS["m_answers"].format(tasks=_count(tree["answers"], "task")))
    if tree.get("imported"):
        L.append("- " + WORDS["m_imported"].format(month=_m(tree["imported"])))
    while L and L[-1] == "":
        L.pop()
    return "\n".join(L) + "\n"


# ---- the last walk --------------------------------------------------------------------------------------------------------------

def _fragments() -> list[str]:
    """Every literal piece of every WORDS value (split at its placeholders), longest first: what the walk cuts out. A piece
    that opens with a space is also listed without it: a sentence the renderer can write at a line's START (the imported
    line under its own heading, when a project has no lived outside deadline) is stripped there, and its fixed words must
    still be cut (seen on real data the day after the release: the export refused itself)."""
    out = set()
    for v in WORDS.values():
        for piece in re.split(r"\{[a-z_]+\}", v):
            if piece.strip():
                out.add(piece)
                out.add(piece.lstrip())
    return sorted(out, key=lambda s: (-len(s), s))


FRAGMENTS = _fragments()
MARK_RE = re.compile(r"^(?:#{1,3} |- )")                    # the only Markdown marks the renderer writes, at a line's start
RESIDUE_RE = re.compile(r"[\s0-9.,:;%()\-/+'\x00]*")


def name_slots(labels, shipped) -> list[tuple[str, str, bool]]:
    """Every name slot written (each kind, skill and signal shown name, each project label) as stats_public.name_conflicts takes
    them: (slot, text, shipped); a list name is shipped when it is Factotum's own (`stats_public.shipped_names`), a project
    label never is."""
    out = []
    for l in labels:
        if l.free:
            continue
        own = l.slot != "project" and l.text in (shipped or {}).get(SP.SLOT_LIST.get(l.slot, l.slot), ())
        out.append((l.slot, l.text, own))
    return out


def walk(text: str, labels: list[Label], forbidden_: list[str], shipped) -> list[str]:
    """The last walk over the FINISHED text, fail-closed ([] = clean), from stats_public's own search: (1) every name slot
    through `name_conflicts` (a shipped list name is never refused); (2) each free text (a description, a highlight) searched
    whole with `hidden_in`; (3) the text with every free text, every label and every WORDS fragment cut out (`_cut`) must hold
    only digits, white space, `.,:;%()-/+'` and the renderer's marks at a line's start, and no hidden name (`_found` over
    `_patterns`). A reason names a slot, never the word; the failed labels are `name_conflicts`' for the owner only."""
    out: list[str] = []
    try:
        conflicts = SP.name_conflicts(name_slots(labels, shipped), forbidden_)
        for c in conflicts:
            out.append(WORDS["project_hidden"] if c["slot"] == "project" else WORDS["name_hidden"])
        bad = {c["name"] for c in conflicts if c["slot"] == "project"}
        for l in labels:
            if l.free and (SP.hidden_in(l.text, forbidden_) or SP.hidden_in(md(l.text), forbidden_)):
                if l.project in bad or not l.project:
                    out.append(WORDS["walk_failed"])            # the slot's own label is refused already: never said again
                else:
                    slot = WORDS["slot_description" if l.slot == "description" else "slot_highlight"].format(label=l.project)
                    out.append(WORDS["free_hidden"].format(slot=slot))
        by_len = lambda s: (-len(s), s)
        free = sorted({md(l.text) for l in labels if l.free} | {md(l.text)[:-1] for l in labels if l.free and md(l.text).endswith(".")},
                      key=by_len)
        named = sorted({md(l.text) for l in labels if not l.free}, key=by_len)
        rest = SP._cut(SP._cut(SP._cut(text if isinstance(text, str) else "", free), named), FRAGMENTS)
        if SP._found(rest, SP._patterns(forbidden_)):
            out.append(WORDS["walk_failed"])
        for line in rest.split("\n"):
            if not RESIDUE_RE.fullmatch(MARK_RE.sub("", line, count=1)):
                out.append(WORDS["walk_failed"])
                break
    except Exception:                                       # noqa: BLE001: a walk that cannot finish refuses
        out.append(WORDS["walk_failed"])
    if not out:
        return []
    return [WORDS["walk_failed"]] + sorted(set(out) - {WORDS["walk_failed"]})


# ---- the export -----------------------------------------------------------------------------------------------------------------

LIST_KEYS = ("kinds", "skills", "signals")


def _longest_first(lists: list[tuple[tuple, list[int]]]) -> list[tuple]:
    """The order whole items leave a set of lists: always from the end of the longest list (the first of the longest on a tie),
    each item as its list's path plus its index."""
    left = [list(ix) for _, ix in lists]
    out = []
    while True:
        i = max(range(len(left)), key=lambda j: len(left[j]), default=None)
        if i is None or not left[i]:
            return out
        out.append(lists[i][0] + (left[i].pop(),))


def _units(tree: dict) -> list[tuple]:
    """What the tool may leave out, in the order it leaves it (fix pass, item 6), each a whole line or a whole row: (1) the
    kinds, skills and signals rows, All the work's and each project's (a project's line goes with its last row); (2) the
    multi-step lines without a highlight; (3) the highlights (a highlighted multi-step line, then the Highlights rows); (4) the
    descriptions, from the last project. Never the first line, a heading, a total, Tasks finished, an effort line, a
    commitment line, Other work or a method note."""
    ps = tree["projects"]
    out = _longest_first([(("all", k), list(range(len(tree["all"][k])))) for k in LIST_KEYS]
                         + [(("p", pi, k), list(range(len(pr[k])))) for pi, pr in enumerate(ps) for k in LIST_KEYS])
    out += _longest_first([(("p", pi, "multi"), [i for i, ln in enumerate(pr["multi"]) if "highlight" not in ln])
                           for pi, pr in enumerate(ps)])
    out += _longest_first([(("p", pi, "multi"), [i for i, ln in enumerate(pr["multi"]) if "highlight" in ln])
                           for pi, pr in enumerate(ps)] + [(("p", pi, "highlights"), list(range(len(pr["highlights"]))))
                                                          for pi, pr in enumerate(ps)])
    out += [("p", pi, "description") for pi in reversed(range(len(ps))) if ps[pi]["description"]]
    return out


def _drop(tree: dict, gone: set) -> dict:
    """A copy of the tree without the units in `gone`, `cut` their count; the tree itself is not changed."""
    keep = lambda path, xs: [x for i, x in enumerate(xs) if path + (i,) not in gone]
    t = dict(tree, cut=len(gone), all=dict(tree["all"], **{k: keep(("all", k), tree["all"][k]) for k in LIST_KEYS}))
    t["projects"] = [dict(pr, **{k: keep(("p", pi, k), pr[k]) for k in LIST_KEYS + ("multi", "highlights")},
                          description=None if ("p", pi, "description") in gone else pr["description"])
                     for pi, pr in enumerate(tree["projects"])]
    return t


def _fit(tree: dict, frm, to, budget: int) -> tuple[dict | None, str]:
    """The tool's text under `budget` as whole JSON (fix pass, item 6): the fewest units of `_units`, in their order, left out
    (found by halving, a handful of renders), `cut` their count; when even all of them leave it over, (None, WORDS["too_long"])."""
    size = lambda t, text: len(json.dumps({"text": text, "from": frm, "to": to, "cut": t["cut"]}, ensure_ascii=False))
    text = render(tree)
    if size(tree, text) <= budget:
        return tree, text
    units = _units(tree)
    lo, hi, best = 1, len(units), None
    while lo <= hi:
        mid = (lo + hi) // 2
        t = _drop(tree, set(units[:mid]))
        s = render(t)
        if size(t, s) <= budget:
            best, hi = (t, s), mid - 1
        else:
            lo = mid + 1
    return best if best is not None else (None, WORDS["too_long"])


def export(conn, cfg, today: date, frm=None, to=None, *, budget: int | None = None) -> Export:
    """span (ValueError) → visibility.problems(cfg, "resume") (any: refused, verbatim) → every project none: nothing_visible and
    WORDS["nothing"], nothing built → inputs → build → render → walk (any: refused, no text). With `budget` (the tool's), whole
    lines and rows are cut to fit, and the cut text is walked again; when nothing left out makes it fit, the text is
    WORDS["too_long"] and `cut` -1. Built, `frm` / `to` are the days the text says it covers (all time: `frm` None); refused
    or nothing set, the days asked (fix pass, item 5)."""
    frm, to = span(frm, to)
    probs = V.problems(cfg, "resume")
    end = to or today.isoformat()
    if probs:
        return Export("refused", "", frm, end, list(probs), [], 0)
    if all(s.setting == "none" for s in V.of(cfg, "resume").values()):
        return Export("nothing_visible", WORDS["nothing"], frm, end, [], [], 0)
    inp = inputs(conn, cfg, today, frm, to)
    tree = build(inp, cfg, today)
    text = render(tree)
    labs = labels_in(tree)
    found = walk(text, labs, inp["forbidden"], inp["shipped"])
    if found:
        return Export("refused", "", frm, end, found, SP.name_conflicts(name_slots(labs, inp["shipped"]), inp["forbidden"]), 0)
    c_frm, c_to = (tree["from"] if frm else None), tree["to"]       # the span the text covers (`Covers …`)
    if budget is not None:
        cut, text = _fit(tree, c_frm, c_to, budget)
        if cut is None:
            return Export("ok", text, c_frm, c_to, [], [], -1)
        tree = cut
        found = walk(text, labels_in(tree), inp["forbidden"], inp["shipped"])
        if found:
            return Export("refused", "", frm, end, found, [], 0)
    return Export("ok", text, c_frm, c_to, [], [], tree["cut"])


def file_name(e: Export) -> str:
    """The download's name: resume-context-<from or 'start'>-to-<to>.md."""
    return f"resume-context-{e.frm or 'start'}-to-{e.to}.md"
