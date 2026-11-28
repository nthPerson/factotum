"""Task stats stage 2: what becomes public (design §11.2 to §11.5, §13.1, §13.2, §16). The security core of the stage.

The only strings that can reach the bundle are §11.2's table: the owner's title and intro, the public labels and descriptions
of `detail` projects, the effective tag lists' public names that clear their floor, approved highlight texts, the fixed words
of `WORDS`, numbers, months and days. A project counted without a name (`aggregate`) is in every figure and named nowhere; a
`none` project is nowhere (`stats.select` drops it before anything is computed).

    inputs(conn, cfg, today)   the ONE reader: stats.read, stats.select(…, "public"), the public computes, the newest live tag
                               check, the approved public highlights, the effective lists' public names
    build(inp, cfg, today=)    the tree: numbers, ISO days, months, codes, public keys and `Label`s, nothing else; it reads only
                               the named numeric fields of the computes (listed in the stage's report) and the allowlisted strings
    render(tree, labels, cfg)  index.html, card.html, stats.json and the manifest: static, no script, deterministic bytes
    walk(files, labels, …)     the last check over the FINISHED bytes, fail-closed (the belt; the rule is `build`)
    bundle(conn, cfg, today)   visibility.problems → inputs → build → render → walk; any reason stops it and no file is given

By construction first: no function here takes a task row, an engine `name`, a project's internal name or a highlight's draft.
The public key space (§11.2 step 3): a detail project is its slug, unnamed work the constant `other`; a type, a skill and a
model-read signal are ordinals `k1`, `s1`, `g1` in the order of their public names (never the list key); a counted signal is
its fixed code; a multi-step task is `m1`… within its project in the order reached (never a task id). `forbidden` and `walk`
are the belt: the internal names of non-detail projects, every alias, every person a task waits on and the owner's addresses
are searched for, as whole words and case-insensitively, after every allowed name slot and fixed word is cut out (ruling 5),
and in every name slot itself (the fix pass: a kind, skill, signal or project public name that holds one refuses the build;
a shipped list name never does: its words are Factotum's own defaults).

Nothing here writes a file, runs `git` or reaches the network; `folder_problem` only looks at a path (Task 4 reuses it)."""
from __future__ import annotations

import hashlib
import html
import json
import os
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from html.parser import HTMLParser
from pathlib import Path

from . import config as C, definitions as D, stats, tags as TG, visibility as V

FORMAT = 1
FLOORS = {"follow_class": 30, "kinds_tagged": 50, "entry": 5}      # §11.3; constants, never config
ROUND_TO = 5                                                        # counts and percentages to the nearest 5; under 5: "under 5"
SIGNAL_GATE = (0.8, 5)                                              # §11.4: precision, positives, from the newest live tag check
SKILLS_TOP, KINDS_FOLD_PCT, SKILL_BANDS = 12, 5, ((5, 9), (10, 19), (20, None))
INDEX_MAX = 200_000
PANELS = ("glance", "effort", "kinds", "skills", "follow_through", "goals", "signals", "months", "projects")   # stats.public.panels
PAGES, DATA, MANIFEST = ("index.html", "card.html"), "stats.json", ".factotum-publish.json"
THEME = V.THEME                                                     # Task 1 keeps the literal (the three YAML files equal it)
COLOR_RE, FONT_RE = re.compile(r"#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})"), re.compile(r"[A-Za-z0-9 ,'\"-]{1,120}")
LANG_RE = re.compile(r"[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8}){0,2}")

PERIODS = {"all": "all", "last12": "last_12_months"}               # the page's two periods: anchor id -> engine period
UNDER = "under5"                                                    # the code of a count under ROUND_TO
BANDS = ("b5", "b10", "b20")                                        # SKILL_BANDS' codes
COUNTED_SHOWN = ("c_outside", "c_own", "c_step", "c_delivered", "c_short")   # never c_by_hand, c_waiting (§11.4, §4.6)
SIZES_GATED = ("XS", "S", "M")                                      # the sizes whose starting values enter the effort share
ORDINAL_RE = re.compile(r"[ksgm][1-9][0-9]{0,3}")
DAY_RE, MONTH_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}"), re.compile(r"[0-9]{4}-[0-9]{2}")
SHA_RE = re.compile(r"[0-9a-f]{64}")
HIGHLIGHT_SQL = ("SELECT task_id, text FROM highlights WHERE state = 'approved' AND public_at IS NOT NULL AND text IS NOT NULL "
                 "ORDER BY id")
CHECK_SQL = ("SELECT c.at, c.n, c.signals_json, c.batch_id FROM tag_checks c LEFT JOIN batches b ON b.id = c.batch_id "
             "WHERE c.batch_id IS NULL OR b.undone_at IS NULL ORDER BY c.id DESC LIMIT 1")
CHECKED_SQL = ("SELECT task_id, answer, detail_json FROM task_answers WHERE batch_id = {bid} AND kind = 'tag' AND how = 'check' "
               "ORDER BY id")
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November",
          "December")

# Every fixed word of the pages and of the reasons. D: the design's words (line given in the stage's report); the rest the
# planner's, pronoun-free; read by tests/test_public_bundle.py::test_the_words_pass_the_forbidden_list.
WORDS = {
    "check": "Check build. Not published.",
    "check_says": "A check build, for looking at. Nothing is recorded and this is not a Publish.",
    "covers": "Covers {from} to {to}. Built {day}.",
    "since": "Since {month}",
    "not_enough": "Not enough records yet.",
    "signals_wait": "Signals read by the model are not shown until a sample has been checked.",
    "not_named": "in work not named here",
    "other_work": "Other work",
    "other_kinds": "Other kinds",
    "left_out_projects": "Projects the author chose not to show are left out of every figure.",
    "left_out_sections": "Sections the author chose not to show: {sections}.",
    "may_include": "These figures may include work in projects that are not named here.",
    "method": "Built from the author's own task records. Kinds of work, skills and signals were tagged by a language model and "
              "can be corrected by the author. Highlights are the author's own approved words.",
    "method_check": "A sample of {n} tags was checked on {day}; {k} were corrected.",
    "imported": "Records before {month} were imported from the author's Notion task list. Their finish dates are Notion's and "
                "were not checked. Tasks closed while the list was being moved are left out of the monthly figures, and tasks "
                "that were only sorted out in the move are not counted.",
    "effort_label": "estimated from task sizes, checked against {n} of the author's own answers",
    "outside_course": "outside deadlines (coursework)",
    "outside_course_cal": "outside deadlines (course and calendar deadlines)",
    "own": "the author's own commitments",
    "within_day": "within a day",
    "of_about": "of about {n}",
    "about": "about {n}",
    "under": "under 5",
    "longterm": "long-term goal",
    "index_too_big": "The page would be over 200 KB.",
    "walk_failed": "The finished page held something that is not on the allowlist; nothing was built.",
    # the fix pass (2026-11-27): a name slot holding a hidden name (the slot in fixed words, never the word), and At a glance's
    # line for a class under its floor, the label first as "Commitments that came due" says it
    "name_hidden": "A kind, skill or signal name holds the name of a project that is not shown by name.",
    "project_hidden": "A project's public name holds the name of a project that is not shown by name.",
    "not_enough_of": "{label}: Not enough records yet.",
    "cap_outside_course": "Outside deadlines (coursework)",
    "cap_outside_course_cal": "Outside deadlines (course and calendar deadlines)",
    "cap_own": "The author's own commitments",
    # the planner's words: headings, periods, labels, the definitions fold, the folder's reasons
    "none": "none",
    "untitled": "Work record",
    "p_all": "All time",
    "p_last12": "Last 12 months",
    "h_glance": "At a glance",
    "h_effort": "Share of estimated effort",
    "h_kinds": "Kinds of work",
    "h_skills": "Skills",
    "h_follow_through": "Commitments that came due",
    "h_goals": "Multi-step work",
    "h_signals": "Signals",
    "h_months": "Finished tasks by month",
    "h_projects": "Projects",
    "h_method": "How these numbers are made",
    "g_finished": "Tasks finished",
    "g_multi": "Multi-step work finished",
    "g_longterm": "Long-term goals reached",
    "g_months": "Months with finished work",
    "g_in_progress": "Multi-step work in progress",
    "g_longterm_alone": "Long-term goals without steps",
    "on_time": "on time",
    "f_on_time": "On time",
    "f_within_day": "Within a day",
    "f_late": "Late",
    "f_missed": "Missed",
    "f_aside": "Set aside ahead of time",
    "f_dropped_after": "Dropped after the day",
    "f_lapsed": "Lapsed",
    "f_day_unknown": "Finished on an unknown day, left out of the rate",
    "f_how_unknown": "Finished in an unknown manner, left out of the rate",
    "b5": "5 to 9 tasks",
    "b10": "10 to 19 tasks",
    "b20": "20 or more tasks",
    "c_outside": "Outside deadline",
    "c_own": "Own commitment",
    "c_step": "A step toward a goal",
    "c_delivered": "Delivered",
    "c_short": "On short notice",
    "large_tasks": "large tasks: {n}",
    "usual_late": "usually {n} days late",
    "usual_late_one": "usually a day late",
    "steps_closed": "{closed} of {steps} steps closed",
    "reached_in": "Reached {month}",
    "in_progress": "In progress",
    "recorded_in": "Recorded {month}",
    "spans": "Spans {n} months",
    "spans_one": "Within one month",
    "imported_mark": "Records imported up to {month}",
    "changeover_note": "Closed during the move and not drawn: {n}.",
    "no_day_note": "Finished on an unknown day and not drawn: {n}.",
    "pr_kinds": "Kinds of work",
    "pr_skills": "Skills",
    "pr_goals": "Multi-step work",
    "pr_highlights": "Highlights",
    "card_more": "See the full record",
    "def_commitment": "A commitment is a task with a firm date: an outside deadline, or one of the author's own commitments, a "
                      "date the author set or took on before it came. The two are shown apart, each with its own base.",
    "def_on_time": "On time means finished on or before the day. Closes are recorded to the day, when a sweep or a review saw "
                   "them, so within a day is shown beside it.",
    "def_outcomes": "Missed means the day passed and the work was not done. Set aside ahead of time means let go before the day; "
                    "dropped after the day means let go once it had passed; lapsed means closed by the tool's own rules after "
                    "the date went by.",
    "def_canvas": "A graded course item with nothing handed in online counts as finished work; one graded with no credit and "
                  "nothing handed in counts as a missed deadline.",
    "def_left_out": "Left out of every rate: work finished on an unknown day or in an unknown manner, dates nobody took on, "
                    "and commitments still open. Commitment figures read only the records kept since the tool began.",
    "def_multi": "Multi-step work is a task with steps of its own. Its line gives the steps, how many are closed, and the "
                 "months it spans.",
    "def_longterm": "A long-term goal is one the author marked as long-term.",
    "def_effort": "The effort share is estimated from task sizes and given as a share only, never as a length of time. One "
                  "piece of work may be counted twice where two tasks stand for it.",
    "def_other_work": "Other work is the part of the effort share that belongs to no project named here.",
    "def_not_named": "A kind, skill or signal marked in work not named here was counted only in projects that are not named "
                     "here.",
    "def_rounding": "Counts and percentages are rounded to the nearest 5, and a count under 5 is written as such.",
    "folder_not_absolute": "The folder must be an absolute path.",
    "folder_missing": "The folder does not exist or is not a directory.",
    "folder_link": "The folder is a symbolic link, or lies under one.",
    "folder_root": "The folder cannot be the root of the file system.",
    "folder_home": "The folder cannot be the home directory itself.",
    "folder_checkout": "The folder cannot be inside Factotum's own checkout.",
    "folder_db": "The folder cannot be inside the database's directory.",
    "folder_not_empty": "A check build needs an empty folder.",
    "folder_publish": "A check build cannot go into the publish folder or the site's repository.",
    "folder_git": "A check build cannot go inside a git work tree.",
    **{f"m{i + 1:02d}": m for i, m in enumerate(MONTHS)},
}
OUTSIDE_LABELS = ("outside_course", "outside_course_cal")
WITHHELD = ("follow_outside_floor", "follow_own_floor", "kinds_floor", "effort_answers", "signals_unchecked", "data_file")
DEFS = ("def_commitment", "def_on_time", "def_outcomes", "def_canvas", "def_left_out", "def_multi", "def_longterm",
        "def_effort", "def_other_work", "def_not_named", "def_rounding")
FOLLOW_ROWS = ("on_time", "within_day", "late", "missed", "aside", "dropped_after", "lapsed", "day_unknown", "how_unknown")

# The tree's field names (object keys of stats.json that are not public keys), and the paths where a number may stand.
FIELDS = frozenset((
    "format", "built", "lang", "check", "title", "intro", "coverage", "from", "to", "history", "imported", "last12", "method",
    "n", "day", "corrected", "switched_off", "withheld", "names", "named", "label", "description", "periods", "glance",
    "finished", "multi_finished", "longterm_reached", "months", "outside", "own", "shown", "pct", "within_day_pct", "base",
    "follow_through", "since", "outside_label", "effort", "answers", "rows", "key", "share", "large", "kinds", "other_share",
    "unnamed", "skills", "band", "signals", "wait", "tasks", "goals", "in_progress", "longterm_alone", "lines", "project",
    "steps", "closed", "reached", "recorded", "longterm", "types", "highlight", "month", "imported_until", "changeover",
    "no_close_day", "projects", "highlights", "late_days") + FOLLOW_ROWS)
_P = "periods.*."
NUMERIC = frozenset((
    "format", "method.check.n", "method.check.corrected",
    *(_P + "glance." + k for k in ("finished", "multi_finished", "longterm_reached", "months")),
    *(_P + "glance." + c + "." + k for c in ("outside", "own") for k in ("pct", "within_day_pct", "base")),
    *(_P + "follow_through." + c + "." + k for c in ("outside", "own")
      for k in ("base", "pct", "within_day_pct", "late_days") + FOLLOW_ROWS),
    _P + "projects.*.finished", _P + "projects.*.months.[].finished",
    _P + "effort.answers", _P + "effort.rows.[].share", _P + "effort.rows.[].large",
    _P + "kinds.base", _P + "kinds.other_share", _P + "kinds.rows.[].share",
    _P + "signals.rows.[].tasks",
    *(_P + "goals." + k for k in ("finished", "in_progress", "longterm_reached", "longterm_alone")),
    *(_P + "goals.lines.[]." + k for k in ("steps", "closed", "months")),
    _P + "months.changeover", _P + "months.no_close_day", _P + "months.rows.[].finished",
    _P + "projects.*.share", _P + "projects.*.large"))
# Every fixed code a string value of stats.json may be (beside FIELDS, public keys, labels, days and months).
CODES = frozenset(FIELDS | set(PANELS) | set(WITHHELD) | set(BANDS) | set(OUTSIDE_LABELS) | set(PERIODS) | set(COUNTED_SHOWN)
                  | {UNDER, V.OTHER})

# The page's markup: the only tags, classes, ids and hrefs it writes (the walk refuses any other).
TAGS = frozenset(("html", "head", "meta", "title", "style", "body", "header", "nav", "a", "section", "h1", "h2", "h3", "p",
                  "ul", "li", "span", "b", "div", "svg", "rect", "details", "summary", "footer"))
CLASSES = frozenset(("check", "top", "intro", "covers", "method", "periods", "since", "period", "panel", "tiles", "tile",
                     "rows", "row", "name", "fig", "bar", "note", "mark", "hl", "line", "fold", "card", "more", "pname",
                     "desc", "sub", "t", "cls") + PANELS)
IDS = frozenset(PERIODS)
HREFS = frozenset(("#all", "#last12", "index.html"))
ATTR_VALUES = {"charset": {"utf-8"}, "name": {"viewport", "robots"}, "content": {"width=device-width, initial-scale=1", "noindex"},
               "target": {"_top"}, "preserveaspectratio": {"none"}, "aria-hidden": {"true"}}
NUM_ATTRS = ("viewbox", "width", "height", "x", "y")
NUM_ATTR_RE = re.compile(r"[0-9. ]{1,40}")

CSS = """:root{--bg:@bg@;--fg:@fg@;--muted:@muted@;--accent:@accent@;--line:@line@}
@dark@*{box-sizing:border-box}
body{margin:0 auto;max-width:56rem;padding:1rem;background:var(--bg);color:var(--fg);font-family:@font@;line-height:1.45}
h1{font-size:1.6rem;margin:.2rem 0}
h2{font-size:1.1rem;margin:1.4rem 0 .4rem;border-bottom:1px solid var(--line);padding-bottom:.2rem}
h3{font-size:1rem;margin:.8rem 0 .2rem}
p{margin:.3rem 0}
.covers,.method,.since,.note,.mark,.sub,.desc{color:var(--muted)}
.check{background:var(--accent);color:var(--bg);padding:.4rem .6rem;font-weight:bold}
.periods a{color:var(--accent);margin-right:.8rem}
.period{display:none}
#all{display:block}
#last12:target{display:block}
#last12:target~#all{display:none}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(9rem,1fr));gap:.6rem}
.tile{border:1px solid var(--line);border-radius:6px;padding:.5rem}
.tile b{display:block;font-size:1.3rem}
.rows{list-style:none;padding:0;margin:0}
.row{display:grid;grid-template-columns:minmax(8rem,16rem) 1fr auto;gap:.6rem;align-items:center;padding:.15rem 0}
.bar{width:100%;height:.6rem}
.bar rect{fill:var(--accent)}
.hl{border-left:3px solid var(--accent);padding-left:.6rem}
.line{padding:.3rem 0;border-bottom:1px solid var(--line)}
.fold{margin-top:2rem}
@media (max-width:30rem){.row{grid-template-columns:1fr auto}.row .bar{grid-column:1 / -1}}
"""
CARD_CSS = """:root{--bg:@bg@;--fg:@fg@;--muted:@muted@;--accent:@accent@;--line:@line@}
@dark@*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font-family:@font@;line-height:1.3}
.card{display:block;max-height:260px;overflow:hidden;padding:.6rem;color:var(--fg);text-decoration:none;border:1px solid var(--line);border-radius:6px}
.check{background:var(--accent);color:var(--bg);margin:0 0 .3rem;padding:.2rem .4rem;font-weight:bold;font-size:.8rem}
.t{margin:0 0 .4rem;font-weight:bold;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.tiles{display:grid;grid-template-columns:1fr 1fr;gap:.4rem}
.tile{border:1px solid var(--line);border-radius:4px;padding:.3rem .4rem;font-size:.8rem;color:var(--muted)}
.tile b{display:block;font-size:1.05rem;color:var(--fg)}
.more{margin:.4rem 0 0;color:var(--accent);font-size:.8rem}
"""
DARK = "@media (prefers-color-scheme:dark){:root{--bg:@dbg@;--fg:@dfg@;--muted:@dmuted@;--accent:@daccent@;--line:@dline@}}\n"
CSS_WORDS = frozenset(w.lower() for w in re.findall(r"[A-Za-z][A-Za-z0-9_-]*", CSS + CARD_CSS + DARK))


@dataclass(frozen=True)
class Label:
    """A reference into the allowlist: `i` its index, `text` the allowlisted string, `free` for the owner's free text (title,
    intro, a highlight), which the walk searches for hidden names instead of cutting it out."""
    i: int
    text: str
    free: bool = False
    slot: str = ""                                      # a free text's place, in public keys only ("the description of garden-lab")


@dataclass(frozen=True)
class Bundle:
    files: dict[str, bytes]
    sha: str
    fp: str
    tree: dict
    labels: list[str]
    withheld: list[str]
    reasons: list[str]
    new_names: list[str] = field(default_factory=list)
    # A refused build's name slots that held a hidden name, for HIM only (the preview's `private.conflicts`; never a reason, a
    # file, the egress row, a push, the brief or a log line): [{"slot": "kind" | "skill" | "signal" | "project", "name"}].
    conflicts: list[dict] = field(default_factory=list)


class _Allow:
    """The allowlist being built: every string the tree may hold, each added once, by the sources of §11.2's table only."""

    def __init__(self):
        self.items: list[Label] = []
        self.by: dict[tuple[str, bool], Label] = {}

    def add(self, text: str, free: bool = False, slot: str = "") -> Label:
        k = (text, free)
        if k not in self.by:
            self.by[k] = Label(len(self.items), text, free, slot)
            self.items.append(self.by[k])
        return self.by[k]


# ---- reading ------------------------------------------------------------------------------------------------------------------

def _int(v) -> int:
    return v if isinstance(v, int) and not isinstance(v, bool) else 0


def inputs(conn, cfg, today: date) -> dict:
    """The ONE reader (on the given connection, which the engine holds `query_only` for its read): the record, `select`ed for
    the public audience before anything is computed; a public compute per period (follow-through's lived era, D17, is the
    engine's public `follow.lived`); the newest `tag_checks` row whose batch is not undone, its sentence counted over the
    tasks `select` KEPT only (n distinct tasks, k of them `not_right`; no kept task: no sentence); the approved public
    highlights whose anchor is a task of a detail project; the effective lists' public names; and how many answers each size
    rests on. The private record is dropped here and passed nowhere."""
    sel = stats.select(stats.read(conn, cfg), cfg, "public")
    res = {pid: stats.compute(sel, cfg, {"period": p}, today, audience="public") for pid, p in PERIODS.items()}
    lived = {pid: res[pid]["panels"]["follow"]["lived"] for pid in PERIODS}
    project_of = {t["id"]: t["project"] for t in sel.tasks}
    check = None
    got = stats._select(conn, CHECK_SQL)
    if got:
        r = got[0]
        try:
            sig = json.loads(r["signals_json"]) if isinstance(r["signals_json"], str) else {}
        except ValueError:
            sig = {}
        answers = []
        has_batch = isinstance(r["batch_id"], int) and not isinstance(r["batch_id"], bool)
        if has_batch:
            answers = [a for a in stats._select(conn, CHECKED_SQL.format(bid=int(r["batch_id"]))) if a["task_id"] in project_of]
        # The gate's figures (fix pass, item 5): with the sitting's batch, recounted from its answers on KEPT tasks only, as
        # tagging.check_answers counts signals_json (per answer whose detail asked the signal list: each key the model gave is
        # one given, right when he kept it), so a hidden project's tasks open no gate. A row with no batch (a sitting that
        # stopped between its two writes) has no answers to read: its stored counts are all there is.
        gate = _kept_signals(answers) if has_batch else {key: v for key, v in (sig.items() if isinstance(sig, dict) else ())
                                                           if isinstance(key, str) and isinstance(v, list) and len(v) == 2}
        n = len({a["task_id"] for a in answers})
        if n:
            check = {"n": n, "day": D.owner_day(r["at"], cfg), "corrected": sum(1 for a in answers if a["answer"] == "not_right"),
                     "signals": gate}
        else:                                                   # the gate still reads the check; the sentence is not said
            check = {"n": 0, "day": None, "corrected": 0, "signals": gate}
    fx = stats.facts(sel, cfg, today)
    highlights = []
    for h in stats._select(conn, HIGHLIGHT_SQL):
        p = project_of.get(h["task_id"])
        if p is None or p == V.OTHER or not isinstance(h["text"], str) or not h["text"].strip():
            continue                                            # §11.5: only anchors in a detail project
        if not (fx.get(h["task_id"]) or {}).get("finished"):
            continue                                            # §12: a reopened anchor drops out (the engine's finished); its row stays
        highlights.append({"task_id": h["task_id"], "project": p, "text": h["text"].strip()})
    lists = TG.lists(cfg, conn)
    names = {lst: {e.key: (e.public_name or e.name) for e in es} for lst, es in lists.items()}
    by_size: dict[str, int] = {}
    for f in fx.values():
        if f["counted"] and f["finished"] and not f["has_steps"] and stats._answered(f):
            by_size[f["size"]] = by_size.get(f["size"], 0) + 1
    return {"results": res, "lived": lived, "check": check, "highlights": highlights, "names": names,
            "answers_by_size": by_size, "kept": frozenset(project_of), "shipped": shipped_names(lists)}


def _kept_signals(answers) -> dict[str, list[int]]:
    """{signal key: [right, given]} over the check answers given (already limited to kept tasks): an answer whose detail asked
    the signal list counts each key the model gave once, right when he kept it (tagging.check_answers' own count)."""
    out: dict[str, list[int]] = {}
    for a in answers:
        try:
            d = json.loads(a["detail_json"]) if isinstance(a["detail_json"], str) else None
        except ValueError:
            d = None
        s = d.get("signal") if isinstance(d, dict) else None
        if not isinstance(s, dict) or not isinstance(s.get("was"), list) or not isinstance(s.get("now"), list):
            continue
        now = {k for k in s["now"] if isinstance(k, str)}
        for key in {k for k in s["was"] if isinstance(k, str)}:
            c = out.setdefault(key, [0, 0])
            c[1] += 1
            c[0] += 1 if key in now else 0
    return out


def shipped_names(lists) -> dict[str, frozenset[str]]:
    """{list: the shown names that are Factotum's OWN (fix pass, item 1)}: an effective entry not accepted from a suggestion
    (`state.tags.added`) whose key is one of the shipped defaults' (`tags.DEFAULT_LISTS`: the kinds, the signals; no skill
    ships) and whose shown name (public_name, else name) is that default's name exactly, and no other entry of the list
    shows the same name. A renamed default, a configured or accepted entry and every skill are not."""
    out: dict[str, frozenset[str]] = {}
    for lst, es in (lists or {}).items():
        default = {d["key"]: d["name"] for d in TG.DEFAULT_LISTS.get(lst, [])}
        own = lambda e: not e.added and default.get(e.key) == (e.public_name or e.name)
        mine = {(e.public_name or e.name) for e in es if own(e)}
        other = {(e.public_name or e.name) for e in es if not own(e)}
        out[lst] = frozenset(mine - other)
    return out


# ---- the tree ------------------------------------------------------------------------------------------------------------------

def _count(n) -> int | str:
    """A count rounded to the nearest ROUND_TO; under ROUND_TO: UNDER."""
    n = _int(n)
    return UNDER if n < ROUND_TO else (n + ROUND_TO // 2) // ROUND_TO * ROUND_TO


def _pct(part, base) -> int | None:
    part, base = _int(part), _int(base)
    if base <= 0:
        return None
    return int(100 * part / base / ROUND_TO + 0.5) * ROUND_TO


def _round5(v) -> int | None:
    return int(_int(v) / ROUND_TO + 0.5) * ROUND_TO if isinstance(v, int) and not isinstance(v, bool) else None


def _month(day) -> str | None:
    if isinstance(day, str) and DAY_RE.fullmatch(day[:10] if len(day) >= 10 else ""):
        return day[:7]
    if isinstance(day, date):
        return f"{day.year:04d}-{day.month:02d}"
    return None


def _day(d) -> str | None:
    if isinstance(d, date):
        return d.isoformat()
    return d if isinstance(d, str) and DAY_RE.fullmatch(d) else None


def _months_between(a: str, b: str) -> int:
    ya, ma = int(a[:4]), int(a[5:7])
    yb, mb = int(b[:4]), int(b[5:7])
    return max(1, (yb - ya) * 12 + (mb - ma) + 1)


def _switches(cfg) -> dict[str, bool]:
    raw = C.get(cfg or {}, "stats.public.panels", None)
    raw = raw if isinstance(raw, dict) else {}
    return {p: raw.get(p) is not False for p in PANELS}


def _detail(cfg) -> dict[str, V.Shown]:
    """{slug: Shown} of the detail projects whose slug can be used, in the order of the config."""
    out = {}
    for s in V.of(cfg, "public").values():
        if s.setting == "detail" and V.usable_slug(s.slug) and s.label and s.slug not in out:
            out[s.slug] = s
    return out


def _project_label(s: V.Shown) -> str:
    """A detail project's public name: never its internal name (`s.name`)."""
    return s.label


def _gate(check, key: str) -> bool:
    """§11.4: the newest check measured the model-read signal at SIGNAL_GATE's precision on at least its positives."""
    if not check:
        return False
    v = check["signals"].get(key)
    if not v:
        return False
    right, given = _int(v[0]), _int(v[1])
    return given >= SIGNAL_GATE[1] and right >= 0 and right / given >= SIGNAL_GATE[0]


def _named(projects, slugs) -> bool:
    return isinstance(projects, dict) and any(p in slugs and _int(n) > 0 for p, n in projects.items())


def _ordinals(prefix: str, keys: set, names: dict, allow: _Allow) -> tuple[dict[str, str], dict[str, Label]]:
    """{list key: ordinal} and {ordinal: Label} for the shown keys, in the order of their public names (§11.2 step 3)."""
    order = sorted(keys, key=lambda k: (names[k].casefold(), names[k], k))
    ords = {k: f"{prefix}{i + 1}" for i, k in enumerate(order)}
    return ords, {ords[k]: allow.add(names[k]) for k in order}


def _goal_key(row: dict, n: int) -> str:
    """A multi-step task's public key: its ordinal within its project in the order reached, never the row's task id."""
    return f"m{n}"


@dataclass(frozen=True)
class _Key:
    """A list key standing where an ordinal will go: `_number` numbers only the keys some emitted slot holds."""
    lst: str
    key: str


ORD_PREFIX = {"type": "k", "skill": "s", "signal": "g"}


def _number(tree: dict, names: dict, allow: _Allow) -> dict:
    """Replace every `_Key` of the tree by its ordinal, numbered per list with no gaps over the keys some slot of the tree
    holds (a switched-off panel's keys are in no slot, so they are numbered and named nowhere), and set `names`."""
    found: dict[str, set] = {lst: set() for lst in ORD_PREFIX}

    def collect(v):
        if isinstance(v, _Key):
            found[v.lst].add(v.key)
        elif isinstance(v, dict):
            for x in v.values():
                collect(x)
        elif isinstance(v, list):
            for x in v:
                collect(x)
    collect(tree)
    ords: dict[tuple[str, str], str] = {}
    labels: dict = {}
    for lst, prefix in ORD_PREFIX.items():
        o, lab = _ordinals(prefix, found[lst], names[lst], allow)
        ords.update({(lst, k): v for k, v in o.items()})
        labels.update(lab)

    def put(v):
        if isinstance(v, _Key):
            return ords[(v.lst, v.key)]
        if isinstance(v, dict):
            return {k: put(x) for k, x in v.items()}
        if isinstance(v, list):
            return [put(x) for x in v]
        return v
    out = put(tree)
    out["names"] = labels
    return out


def _by_name(keys, names: dict) -> list:
    """List keys in the order of their public names: the order their ordinals will take."""
    return sorted(keys, key=lambda k: (names[k].casefold(), names[k], k))


def _shown_types(fw: dict, names: dict) -> list[dict]:
    tagged = _int(fw.get("types_tagged"))
    if tagged < FLOORS["kinds_tagged"]:
        return []
    return [r for r in fw.get("types") or [] if r.get("key") in names and _int(r.get("tasks")) >= FLOORS["entry"]
            and 100 * _int(r.get("tasks")) / tagged >= KINDS_FOLD_PCT]


def _shown_skills(fw: dict, names: dict) -> list[dict]:
    rows = [r for r in fw.get("skills") or [] if r.get("key") in names and _int(r.get("tasks")) >= FLOORS["entry"]]
    rows.sort(key=lambda r: (-_int(r["tasks"]), names[r["key"]].casefold(), r["key"]))
    return rows[:SKILLS_TOP]


def _signal_rows(fw: dict, names: dict, check) -> tuple[list[dict], bool]:
    """(the signal rows that may be shown, whether a model-read one was held back by the gate)."""
    out, wait = [], False
    for r in fw.get("signals") or []:
        key, kind, n = r.get("key"), r.get("kind"), _int(r.get("tasks"))
        if kind == "model":
            if key not in names or key == stats.DELIVERABLE:
                continue
            if not _gate(check, key):
                wait = True
                continue
        elif kind == "counted":
            if key not in COUNTED_SHOWN:
                continue
            if key == "c_delivered" and not _gate(check, stats.DELIVERABLE):
                wait = True
                continue
        else:
            continue
        if n >= FLOORS["entry"]:
            out.append(r)
    return out, wait


def _band(n: int) -> str:
    for code, (lo, hi) in zip(BANDS, SKILL_BANDS):
        if n >= lo and (hi is None or n <= hi):
            return code
    return BANDS[0]


def _cls(c: dict, full: bool) -> dict:
    """One follow-through class of the lived era: shown only at its floor (§11.3), never added to the other."""
    resolved = _int(c.get("resolved"))
    if resolved < FLOORS["follow_class"]:
        return {"shown": False}
    out = {"shown": True, "base": _count(resolved), "pct": _pct(c.get("on_time"), resolved),
           "within_day_pct": _pct(c.get("within_day"), resolved)}
    if full:
        for k in ("on_time", "within_day", "late", "missed", "aside", "dropped_after", "lapsed"):
            out[k] = _count(c.get(k))
        out["day_unknown"] = _count(c.get("done_day_unknown"))
        out["how_unknown"] = _count(c.get("done_how_unknown"))
        med = c.get("late_days_median")
        out["late_days"] = med if isinstance(med, int) and not isinstance(med, bool) and _int(c.get("late")) > 0 else None
    return out


def _goal_lines(multi: dict, slugs: dict) -> tuple[dict[int, tuple[str, str]], list[dict]]:
    """({engine row id: (slug, goal key)}, the goals of detail projects reached or in progress in the order reached: the
    multi-step rows and the long-term goals without steps, as one shape): the id is a join inside the builder only and
    never leaves it."""
    rows = [dict(r, first=r.get("first_step_on"), open=bool(r.get("at_least"))) for r in multi.get("rows") or []
            if r.get("project") in slugs and (r.get("reached_on") or r.get("at_least"))]
    rows += [dict(g, steps=0, closed=0, longterm=True, first=g.get("recorded_on")) for g in multi.get("longterm_goals") or []
             if g.get("project") in slugs and (g.get("reached_on") or g.get("open"))]
    rows.sort(key=lambda r: (r.get("reached_on") is None, r.get("reached_on") or "", r.get("recorded_on") or ""))
    keys: dict[int, tuple[str, str]] = {}
    count: dict[str, int] = {}
    for r in rows:
        count[r["project"]] = count.get(r["project"], 0) + 1
        keys[r["id"]] = (r["project"], _goal_key(r, count[r["project"]]))
    return keys, rows


def build(inp: dict, cfg, *, today: date, check: bool = False) -> dict:
    """The tree (§11.2 step 2): numbers, ISO days, months, codes, public keys and `Label`s. It reads only the named fields of
    the computes listed in the stage's report, the config's allowlisted strings (title, intro, detail labels and
    descriptions), the effective lists' public names that clear their floor and the approved highlights' texts."""
    allow = _Allow()
    switch = _switches(cfg)
    detail = _detail(cfg)
    slugs = set(detail)
    res, lived, chk = inp["results"], inp["lived"], inp.get("check")
    names = inp["names"]
    withheld: set[str] = set()
    cov = res["all"]["coverage"]
    last12 = bool(cov.get("from")) and bool(res["last12"]["range"].get("from")) and cov["from"] <= res["last12"]["range"]["from"]
    pids = [p for p in PERIODS if p == "all" or last12]

    # the types and skills that clear their floors in some period: only they may stand on a goal line or a project; each is
    # placed as a `_Key`, and `_number` numbers only those some emitted slot holds
    shown = {"type": set(), "skill": set()}
    for pid in pids:
        fw = res[pid]["panels"]["kinds"]["finished_or_worked"]
        shown["type"] |= {r["key"] for r in _shown_types(fw, names["type"])}
        shown["skill"] |= {r["key"] for r in _shown_skills(fw, names["skill"])}

    title = C.get(cfg or {}, "stats.public.title", None)
    intro = C.get(cfg or {}, "stats.public.intro", None)
    lang = C.get(cfg or {}, "stats.public.lang", V.LANG)
    tree: dict = {"format": FORMAT, "built": today.isoformat(),
                  "lang": lang if isinstance(lang, str) and LANG_RE.fullmatch(lang) else V.LANG}
    if check:
        tree["check"] = True
    if isinstance(title, str) and title.strip():
        tree["title"] = allow.add(title.strip(), free=True, slot="the title")
    if isinstance(intro, str) and intro.strip():
        tree["intro"] = allow.add(intro.strip(), free=True, slot="the intro")
    tree["coverage"] = {"from": _month(cov.get("from")), "to": _month(today.isoformat()),
                        "history": _month(cov.get("history_since")), "imported": bool(cov.get("imported")), "last12": last12}
    tree["method"] = {}
    if chk and _int(chk.get("n")) > 0:
        tree["method"]["check"] = {"n": _count(chk["n"]), "day": _day(chk["day"]), "corrected": _count(chk["corrected"])}
    tree["switched_off"] = [p for p in PANELS if not switch[p]]
    tree["named"] = {}
    for slug, s in detail.items():
        tree["named"][slug] = {"label": allow.add(_project_label(s))}
        if s.description:                               # prose of his: searched whole, like the title (fix round 1)
            tree["named"][slug]["description"] = allow.add(s.description, free=True, slot=f"the description of {slug}")

    goal_of, goal_rows = _goal_lines(res["all"]["panels"]["multi"], slugs)
    hl_goal: dict[int, Label] = {}
    hl_project: dict[str, list[Label]] = {}
    for h in inp.get("highlights") or []:
        if h["project"] not in slugs:
            continue
        where_ = f"a highlight of {goal_of[h['task_id']][0]} {goal_of[h['task_id']][1]}" if h["task_id"] in goal_of \
            else f"a highlight of {h['project']}"
        lab = allow.add(h["text"], free=True, slot=where_)
        hl_project.setdefault(h["project"], []).append(lab)
        if h["task_id"] in goal_of and h["task_id"] not in hl_goal:
            hl_goal[h["task_id"]] = lab

    outside_label = "outside_course_cal" if "Calendar" in D.outside_sources(cfg) else "outside_course"
    tree["periods"] = {}
    for pid in pids:
        r = res[pid]
        p = r["panels"]
        rng = (r["range"].get("from"), r["range"].get("to"))
        within = lambda d: isinstance(d, str) and (rng[0] is None or d >= rng[0]) and (rng[1] is None or d <= rng[1])
        out: dict = {}
        fol = lived[pid]
        multi = p["multi"]
        mrows = multi.get("rows") or []
        lgoals = multi.get("longterm_goals") or []
        lt_reached = (sum(1 for m in mrows if m.get("longterm") and within(m.get("reached_on")))
                      + sum(1 for g in lgoals if within(g.get("reached_on"))))
        months = p["months"]
        if switch["glance"]:
            out["glance"] = {
                "finished": _count(p["flow"]["figures"].get("finished")),
                "multi_finished": _count(multi.get("reached")),
                "longterm_reached": _count(lt_reached),
                "months": sum(1 for m in months.get("rows") or [] if _int(m.get("finished")) > 0),
                "outside": _cls(fol["outside"], False), "own": _cls(fol["own"], False), "outside_label": outside_label}
        if switch["follow_through"] or switch["glance"]:
            if _int(fol["outside"].get("resolved")) < FLOORS["follow_class"]:
                withheld.add("follow_outside_floor")
            if _int(fol["own"].get("resolved")) < FLOORS["follow_class"]:
                withheld.add("follow_own_floor")
        if switch["follow_through"]:
            out["follow_through"] = {"since": _month(cov.get("history_since")), "outside_label": outside_label,
                                     "outside": _cls(fol["outside"], True), "own": _cls(fol["own"], True)}
        where = p["where"]
        sizes = where.get("sizes") or {}
        gate = all(_int(inp["answers_by_size"].get(s)) >= D.MIN_ANSWERS["private"] for s in SIZES_GATED if _int(sizes.get(s)) > 0)
        erows = [w for w in where.get("rows") or [] if w.get("key") in slugs or w.get("key") == V.OTHER]
        effort_ok = gate and bool(erows) and any(isinstance(w.get("share"), int) for w in erows)
        if not effort_ok and (switch["effort"] or switch["projects"]):
            withheld.add("effort_answers")
        if switch["effort"]:
            if effort_ok:
                erows = sorted(erows, key=lambda w: (w["key"] == V.OTHER, -_int(w.get("share")), w["key"]))
                out["effort"] = {"shown": True, "answers": _count(where.get("answers_used")),
                                 "rows": [{"key": w["key"], "share": _round5(w.get("share")), "large": _count(w.get("large"))}
                                          for w in erows]}
            else:
                out["effort"] = {"shown": False}
        kfw = p["kinds"]["finished_or_worked"]
        types = _shown_types(kfw, names["type"])
        if _int(kfw.get("types_tagged")) < FLOORS["kinds_tagged"] and (switch["kinds"] or switch["projects"]):
            withheld.add("kinds_floor")
        if switch["kinds"]:
            tagged = _int(kfw.get("types_tagged"))
            if tagged >= FLOORS["kinds_tagged"]:
                rest = tagged - sum(_int(t["tasks"]) for t in types)
                ordered = [t for k in _by_name([t["key"] for t in types], names["type"]) for t in types if t["key"] == k]
                out["kinds"] = {"shown": True, "base": _count(tagged),
                                "rows": [{"key": _Key("type", t["key"]), "share": _pct(t["tasks"], tagged),
                                          "unnamed": not _named(t.get("projects"), slugs)}
                                         for t in sorted(ordered, key=lambda t: -_int(t["tasks"]))],
                                "other_share": _pct(rest, tagged) if rest > 0 else None}
            else:
                out["kinds"] = {"shown": False}
        skills = _shown_skills(kfw, names["skill"])
        if switch["skills"]:
            out["skills"] = {"shown": bool(skills),
                             "rows": [{"key": _Key("skill", s["key"]), "band": _band(_int(s["tasks"])),
                                       "unnamed": not _named(s.get("projects"), slugs)} for s in skills]}
        if switch["signals"]:
            srows, wait = _signal_rows(p["signals"]["finished_or_worked"], names["signal"], chk)
            if wait:
                withheld.add("signals_unchecked")
            rows = [{"key": _Key("signal", s["key"]) if s["kind"] == "model" else s["key"], "tasks": _count(s["tasks"]),
                     "unnamed": not _named(s.get("projects"), slugs)} for s in srows]
            out["signals"] = {"shown": bool(rows), "wait": wait, "rows": rows}
        lines = []
        for g in goal_rows:
            if pid != "all" and not (g.get("open") or within(g.get("reached_on"))):
                continue                                # Last 12 months: a goal open now or reached inside it (fix round 1)
            slug, key = goal_of[g["id"]]
            first = _month(g.get("first")) or _month(g.get("recorded_on"))
            end = _month(g.get("reached_on")) or _month(rng[1])
            line = {"project": slug, "key": key, "steps": _int(g.get("steps")), "closed": _int(g.get("closed")),
                    "months": _months_between(first, end) if first and end else 1,
                    "reached": _month(g.get("reached_on")), "recorded": _month(g.get("recorded_on")),
                    "longterm": bool(g.get("longterm")),
                    "types": [_Key("type", k) for k in _by_name({k for k in g.get("types") or [] if k in shown["type"]}, names["type"])],
                    "skills": [_Key("skill", k) for k in _by_name({k for k in g.get("skills") or [] if k in shown["skill"]}, names["skill"])]}
            if g["id"] in hl_goal:
                line["highlight"] = hl_goal[g["id"]]
            lines.append(line)
        if switch["goals"]:
            out["goals"] = {"finished": _count(multi.get("reached")),
                            "in_progress": _count(sum(1 for m in mrows if m.get("at_least"))),
                            "longterm_reached": _count(lt_reached),
                            "longterm_alone": _count(sum(1 for g in lgoals if g.get("open"))),
                            "lines": lines}
        if switch["months"]:
            mr = [m for m in months.get("rows") or [] if isinstance(m.get("month"), str) and MONTH_RE.fullmatch(m["month"])]
            out["months"] = {"shown": bool(mr), "rows": [{"month": m["month"], "finished": _count(m.get("finished"))} for m in mr],
                             "imported_until": months.get("imported_until") if isinstance(months.get("imported_until"), str)
                             and MONTH_RE.fullmatch(months["imported_until"]) else None,
                             "changeover": _footnote(months.get("changeover")), "no_close_day": _footnote(months.get("no_close_day"))}
        if switch["projects"]:
            projects = {}
            by_project = months.get("projects") or {}
            for slug in detail:
                pr: dict = {}
                mine = by_project.get(slug) or {}
                pr["finished"] = _count(mine.get("finished"))
                pr["months"] = [{"month": m["month"], "finished": _count(m.get("finished"))} for m in mine.get("rows") or []
                                if isinstance(m.get("month"), str) and MONTH_RE.fullmatch(m["month"])]
                if effort_ok:
                    w = next((w for w in erows if w["key"] == slug), None)
                    pr["share"] = _round5(w.get("share")) if w else None
                    pr["large"] = _count(w.get("large")) if w else UNDER
                pk = sorted((t for t in types if _int((t.get("projects") or {}).get(slug)) > 0),
                            key=lambda t: (-_int(t["projects"][slug]), names["type"][t["key"]].casefold()))
                ps = sorted((s for s in skills if _int((s.get("projects") or {}).get(slug)) > 0),
                            key=lambda s: (-_int(s["projects"][slug]), names["skill"][s["key"]].casefold()))
                pr["kinds"] = [_Key("type", t["key"]) for t in pk[:3]]
                pr["skills"] = [_Key("skill", s["key"]) for s in ps[:5]]
                pr["goals"] = [ln["key"] for ln in lines if ln["project"] == slug]
                pr["highlights"] = list(hl_project.get(slug, []))
                projects[slug] = pr
            out["projects"] = projects
        tree["periods"][pid] = out
    if not (C.get(cfg or {}, "stats.public.indexable", V.INDEXABLE) is True):
        withheld.add("data_file")
    tree["withheld"] = [w for w in WITHHELD if w in withheld]
    return _renumber(_number(tree, names, allow))


def _footnote(n):
    """A footnote's count: None for none (no footnote), else rounded ("under 5" for 1 to 4)."""
    return None if _int(n) <= 0 else _count(n)


def _renumber(tree):
    """The Labels the tree holds, numbered 0, 1, … in the order first met: a string added to the allowlist but placed in no
    slot (a switched-off panel's) is not in the bundle's labels."""
    seen: dict[tuple[str, bool], Label] = {}

    def go(v):
        if isinstance(v, Label):
            k = (v.text, v.free)
            if k not in seen:
                seen[k] = Label(len(seen), v.text, v.free, v.slot)
            return seen[k]
        if isinstance(v, dict):
            return {k: go(x) for k, x in v.items()}
        if isinstance(v, list):
            return [go(x) for x in v]
        return v
    return go(tree)


# ---- labels, plain form, fingerprint ---------------------------------------------------------------------------------------------

def _labels_in(tree) -> list[Label]:
    found: dict[int, Label] = {}

    def go(v):
        if isinstance(v, Label):
            found[v.i] = v
        elif isinstance(v, dict):
            for x in v.values():
                go(x)
        elif isinstance(v, list):
            for x in v:
                go(x)
    go(tree)
    return [found[i] for i in sorted(found)]


def plain(tree, labels: list[str] | None = None):
    """The tree as JSON values: each Label as its allowlisted string."""
    if isinstance(tree, Label):
        return labels[tree.i] if labels is not None else tree.text
    if isinstance(tree, dict):
        return {k: plain(v, labels) for k, v in tree.items()}
    if isinstance(tree, list):
        return [plain(v, labels) for v in tree]
    return tree


def _canon(v) -> bytes:
    return json.dumps(v, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def fingerprint(tree) -> str:
    """sha256 of the canonical JSON of the tree less `built` and `coverage.to` (§14): equal for two builds that would publish
    the same figures on different days."""
    t = plain(tree)
    t = {k: v for k, v in t.items() if k != "built"}
    if isinstance(t.get("coverage"), dict):
        t["coverage"] = {k: v for k, v in t["coverage"].items() if k != "to"}
    return hashlib.sha256(_canon(t)).hexdigest()


# ---- rendering --------------------------------------------------------------------------------------------------------------------

def _e(s: str) -> str:
    return html.escape(s, quote=True)


def _theme(cfg) -> dict:
    """The validated theme: each colour COLOR_RE, the font FONT_RE, else the default token; the dark set only when given."""
    raw = C.get(cfg or {}, "stats.publish.theme", None)
    raw = raw if isinstance(raw, dict) else THEME
    out = {}
    for k in ("bg", "fg", "muted", "accent", "line"):
        v = raw.get(k)
        out[k] = v if isinstance(v, str) and COLOR_RE.fullmatch(v) else THEME[k]
    f = raw.get("font")
    out["font"] = f if isinstance(f, str) and FONT_RE.fullmatch(f) else THEME["font"]
    dark = raw.get("dark")
    if isinstance(dark, dict):
        out["dark"] = {k: (dark.get(k) if isinstance(dark.get(k), str) and COLOR_RE.fullmatch(dark[k]) else THEME["dark"][k])
                       for k in ("bg", "fg", "muted", "accent", "line")}
    return out


def _css(template: str, th: dict) -> str:
    dark = ""
    if "dark" in th:
        dark = DARK
        for k, v in th["dark"].items():
            dark = dark.replace(f"@d{k}@", v)
    out = template.replace("@dark@", dark)
    for k in ("bg", "fg", "muted", "accent", "line", "font"):
        out = out.replace(f"@{k}@", th[k])
    return out


class _R:
    """Small helpers of the renderer: every string drawn goes through `_e`; labels resolve through the allowlist only."""

    def __init__(self, labels: list[str]):
        self.labels = labels

    def s(self, v) -> str:
        if isinstance(v, Label):
            return self.labels[v.i]
        return v if isinstance(v, str) else ""

    @staticmethod
    def ct(c) -> str:
        return WORDS["under"] if c == UNDER else WORDS["about"].format(n=c)

    @staticmethod
    def month(m) -> str:
        if not isinstance(m, str) or not MONTH_RE.fullmatch(m):
            return ""
        return f"{WORDS['m' + m[5:7]]} {m[:4]}"

    @staticmethod
    def bar(pct) -> str:
        w = max(0, min(100, pct if isinstance(pct, int) else 0))
        return (f'<svg class="bar" viewBox="0 0 100 6" preserveAspectRatio="none" aria-hidden="true">'
                f'<rect width="{w}" height="6"></rect></svg>')


def _not_enough() -> str:
    return f'<p class="note">{_e(WORDS["not_enough"])}</p>'


def _panel(name: str, body: str) -> str:
    return f'<section class="panel {name}"><h2>{_e(WORDS["h_" + name])}</h2>{body}</section>'


def _name_of(tree: dict, key: str, r: _R) -> str:
    if key == V.OTHER:
        return WORDS["other_work"]
    if key in tree.get("named", {}):
        return r.s(tree["named"][key]["label"])
    if key in tree.get("names", {}):
        return r.s(tree["names"][key])
    return WORDS.get(key, "")


def _period_html(tree: dict, pid: str, r: _R) -> str:
    p = tree["periods"][pid]
    parts = []
    if "glance" in p:
        g = p["glance"]
        tiles = [(WORDS["g_finished"], r.ct(g["finished"])), (WORDS["g_multi"], r.ct(g["multi_finished"])),
                 (WORDS["g_longterm"], r.ct(g["longterm_reached"])), (WORDS["g_months"], str(g["months"]))]
        body = '<div class="tiles">' + "".join(f'<div class="tile"><b>{_e(v)}</b>{_e(k)}</div>' for k, v in tiles) + "</div>"
        label = WORDS[g["outside_label"]]
        for c, lab, key in (("outside", label, g["outside_label"]), ("own", WORDS["own"], "own")):
            cls = g[c]
            if cls["shown"]:
                body += (f'<p class="cls"><b>{cls["pct"]}%</b> {_e(WORDS["on_time"])}, <b>{cls["within_day_pct"]}%</b> '
                         f'{_e(WORDS["within_day"])}, {_e(WORDS["of_about"].format(n=cls["base"]) if cls["base"] != UNDER else WORDS["under"])}'
                         f' <span class="sub">{_e(lab)}</span></p>')
            else:                                       # the label first (fix pass, item 8)
                body += f'<p class="cls">{_e(WORDS["not_enough_of"].format(label=WORDS["cap_" + key]))}</p>'
        parts.append(_panel("glance", body))
    if "effort" in p:
        e = p["effort"]
        if e["shown"]:
            body = f'<p class="note">{_e(WORDS["effort_label"].format(n=r.ct(e["answers"])))}</p><ul class="rows">'
            for w in e["rows"]:
                body += (f'<li class="row"><span class="name">{_e(_name_of(tree, w["key"], r))}</span>{r.bar(w["share"])}'
                         f'<span class="fig">{w["share"]}% · {_e(WORDS["large_tasks"].format(n=r.ct(w["large"])))}</span></li>')
            body += "</ul>"
        else:
            body = _not_enough()
        parts.append(_panel("effort", body))
    if "kinds" in p:
        k = p["kinds"]
        if k["shown"]:
            body = '<ul class="rows">'
            for row in k["rows"]:
                mark = f' <span class="mark">{_e(WORDS["not_named"])}</span>' if row["unnamed"] else ""
                body += (f'<li class="row"><span class="name">{_e(_name_of(tree, row["key"], r))}{mark}</span>{r.bar(row["share"])}'
                         f'<span class="fig">{row["share"]}%</span></li>')
            if k["other_share"] is not None:
                body += (f'<li class="row"><span class="name">{_e(WORDS["other_kinds"])}</span>{r.bar(k["other_share"])}'
                         f'<span class="fig">{k["other_share"]}%</span></li>')
            body += f'</ul><p class="note">{_e(WORDS["of_about"].format(n=k["base"]))}</p>'
        else:
            body = _not_enough()
        parts.append(_panel("kinds", body))
    if "skills" in p:
        s = p["skills"]
        if s["shown"]:
            body = '<ul class="rows">'
            for row in s["rows"]:
                mark = f' <span class="mark">{_e(WORDS["not_named"])}</span>' if row["unnamed"] else ""
                body += (f'<li class="row"><span class="name">{_e(_name_of(tree, row["key"], r))}{mark}</span>'
                         f'<span class="fig">{_e(WORDS[row["band"]])}</span></li>')
            body += "</ul>"
        else:
            body = _not_enough()
        parts.append(_panel("skills", body))
    if "follow_through" in p:
        f = p["follow_through"]
        body = f'<p class="since">{_e(WORDS["since"].format(month=r.month(f["since"])))}</p>' if f["since"] else ""
        for c, lab in (("outside", WORDS[f["outside_label"]]), ("own", WORDS["own"])):
            cls = f[c]
            body += f'<h3>{_e(lab)}</h3>'
            if not cls["shown"]:
                body += _not_enough()
                continue
            body += (f'<p class="cls"><b>{cls["pct"]}%</b> {_e(WORDS["on_time"])}, <b>{cls["within_day_pct"]}%</b> '
                     f'{_e(WORDS["within_day"])}, {_e(WORDS["of_about"].format(n=cls["base"]) if cls["base"] != UNDER else WORDS["under"])}</p>'
                     '<ul class="rows">')
            for k in FOLLOW_ROWS:
                fig = r.ct(cls[k])
                if k == "late" and isinstance(cls.get("late_days"), int):
                    fig += " · " + (WORDS["usual_late_one"] if cls["late_days"] <= 1 else WORDS["usual_late"].format(n=cls["late_days"]))
                body += f'<li class="row"><span class="name">{_e(WORDS["f_" + k])}</span><span class="fig">{_e(fig)}</span></li>'
            body += "</ul>"
        parts.append(_panel("follow_through", body))
    if "goals" in p:
        g = p["goals"]
        tiles = [(WORDS["g_multi"], r.ct(g["finished"])), (WORDS["g_in_progress"], r.ct(g["in_progress"])),
                 (WORDS["g_longterm"], r.ct(g["longterm_reached"])), (WORDS["g_longterm_alone"], r.ct(g["longterm_alone"]))]
        body = '<div class="tiles">' + "".join(f'<div class="tile"><b>{_e(v)}</b>{_e(k)}</div>' for k, v in tiles) + "</div>"
        for ln in g["lines"]:
            body += _line_html(tree, ln, r)
        parts.append(_panel("goals", body))
    if "signals" in p:
        s = p["signals"]
        body = ""
        if s["shown"]:
            body += '<ul class="rows">'
            for row in s["rows"]:
                mark = f' <span class="mark">{_e(WORDS["not_named"])}</span>' if row["unnamed"] else ""
                body += (f'<li class="row"><span class="name">{_e(_name_of(tree, row["key"], r))}{mark}</span>'
                         f'<span class="fig">{_e(r.ct(row["tasks"]))}</span></li>')
            body += "</ul>"
        else:
            body += _not_enough()
        if s["wait"]:
            body += f'<p class="note">{_e(WORDS["signals_wait"])}</p>'
        parts.append(_panel("signals", body))
    if "months" in p:
        m = p["months"]
        if m["shown"]:
            body = '<ul class="rows">'
            top = max([row["finished"] for row in m["rows"] if isinstance(row["finished"], int)] or [1]) or 1
            for row in m["rows"]:
                n = row["finished"] if isinstance(row["finished"], int) else 0
                body += (f'<li class="row"><span class="name">{_e(r.month(row["month"]))}</span>{r.bar(round(100 * n / top))}'
                         f'<span class="fig">{_e(r.ct(row["finished"]))}</span></li>')
            body += "</ul>"
            if m["imported_until"]:
                body += f'<p class="mark">{_e(WORDS["imported_mark"].format(month=r.month(m["imported_until"])))}</p>'
            if m["changeover"] is not None:
                body += f'<p class="note">{_e(WORDS["changeover_note"].format(n=r.ct(m["changeover"])))}</p>'
            if m["no_close_day"] is not None:
                body += f'<p class="note">{_e(WORDS["no_day_note"].format(n=r.ct(m["no_close_day"])))}</p>'
        else:
            body = _not_enough()
        parts.append(_panel("months", body))
    if "projects" in p:
        body = ""
        for slug, pr in p["projects"].items():
            body += f'<div class="line"><h3>{_e(_name_of(tree, slug, r))}</h3>'
            desc = tree["named"].get(slug, {}).get("description")
            if desc is not None:
                body += f'<p class="desc">{_e(r.s(desc))}</p>'
            body += f'<p>{_e(WORDS["g_finished"])}: {_e(r.ct(pr["finished"]))}</p>'
            if pr["months"]:
                body += '<ul class="rows">' + "".join(
                    f'<li class="row"><span class="name">{_e(r.month(m["month"]))}</span><span class="fig">{_e(r.ct(m["finished"]))}</span></li>'
                    for m in pr["months"]) + "</ul>"
            if "share" in pr and pr["share"] is not None:
                body += (f'<p>{_e(WORDS["h_effort"])}: {pr["share"]}% · '
                         f'{_e(WORDS["large_tasks"].format(n=r.ct(pr["large"])))}</p>')
            if pr["kinds"]:
                body += f'<p>{_e(WORDS["pr_kinds"])}: {_e(", ".join(_name_of(tree, k, r) for k in pr["kinds"]))}</p>'
            if pr["skills"]:
                body += f'<p>{_e(WORDS["pr_skills"])}: {_e(", ".join(_name_of(tree, k, r) for k in pr["skills"]))}</p>'
            if pr["goals"]:
                body += f'<p>{_e(WORDS["pr_goals"])}: {len(pr["goals"])}</p>'
            for h in pr["highlights"]:
                body += f'<p class="hl">{_e(r.s(h))}</p>'
            body += "</div>"
        parts.append(_panel("projects", body))
    return "".join(parts)


def _line_html(tree: dict, ln: dict, r: _R) -> str:
    bits = [WORDS["steps_closed"].format(closed=ln["closed"], steps=ln["steps"]) if ln["steps"] else "",
            WORDS["reached_in"].format(month=r.month(ln["reached"])) if ln["reached"] else WORDS["in_progress"],
            WORDS["spans_one"] if ln["months"] <= 1 else WORDS["spans"].format(n=ln["months"]),
            WORDS["recorded_in"].format(month=r.month(ln["recorded"])) if ln["recorded"] else ""]
    out = (f'<div class="line"><p><span class="pname">{_e(_name_of(tree, ln["project"], r))}</span>'
           + (f' · <span class="sub">{_e(WORDS["longterm"])}</span>' if ln["longterm"] else "")
           + f'</p><p class="sub">{_e(" · ".join(b for b in bits if b))}</p>')
    names = [_name_of(tree, k, r) for k in ln["types"] + ln["skills"]]
    if names:
        out += f'<p class="sub">{_e(", ".join(names))}</p>'
    if "highlight" in ln:
        out += f'<p class="hl">{_e(r.s(ln["highlight"]))}</p>'
    return out + "</div>"


def _head(title: str, lang: str, css: str, indexable: bool) -> str:
    robots = "" if indexable else '<meta name="robots" content="noindex">'
    return (f'<!doctype html>\n<html lang="{_e(lang)}">\n<head>\n<meta charset="utf-8">\n'
            f'<meta name="viewport" content="width=device-width, initial-scale=1">\n{robots}\n'
            f'<title>{_e(title)}</title>\n<style>\n{css}</style>\n</head>\n')


def _fold(tree: dict, r: _R) -> str:
    off = [WORDS["h_" + p] for p in tree.get("switched_off") or []]
    lines = [WORDS[d] for d in DEFS]
    lines += [WORDS["left_out_projects"], WORDS["left_out_sections"].format(sections=", ".join(off) if off else WORDS["none"]),
              WORDS["may_include"]]
    if tree["coverage"].get("imported") and tree["coverage"].get("history"):
        lines.append(WORDS["imported"].format(month=r.month(tree["coverage"]["history"])))
    return (f'<footer class="fold"><details><summary>{_e(WORDS["h_method"])}</summary>'
            + "".join(f"<p>{_e(x)}</p>" for x in lines) + "</details></footer>\n")


def render(tree: dict, labels: list[str], cfg, *, check: bool = False) -> dict[str, bytes]:
    """index.html, card.html, stats.json and the manifest (§13.1): static, no script, no URL outside the folder, every string
    escaped for its context (`html.escape` in HTML, `json.dumps` in JSON; attribute values are fixed words and public keys
    only), deterministic bytes. A check build's pages open with WORDS["check"]; its JSON and manifest carry "check": true."""
    check = check or bool(tree.get("check"))
    r = _R(labels)
    th = _theme(cfg)
    indexable = C.get(cfg or {}, "stats.public.indexable", V.INDEXABLE) is True
    title = r.s(tree["title"]) if "title" in tree else WORDS["untitled"]
    lang = tree.get("lang") if isinstance(tree.get("lang"), str) and LANG_RE.fullmatch(tree["lang"]) else V.LANG
    banner = f'<p class="check">{_e(WORDS["check"])}</p>\n' if check else ""
    cov = tree["coverage"]
    head = (f'<header class="top"><h1>{_e(title)}</h1>'
            + (f'<p class="intro">{_e(r.s(tree["intro"]))}</p>' if "intro" in tree else "")
            + f'<p class="covers">{_e(WORDS["covers"].format(**{"from": r.month(cov["from"]) or r.month(cov["to"]), "to": r.month(cov["to"]), "day": tree["built"]}))}</p>'
            + f'<p class="method">{_e(WORDS["method"])}'
            + (f' {_e(WORDS["method_check"].format(n=r.ct(tree["method"]["check"]["n"]), day=tree["method"]["check"]["day"] or "", k=r.ct(tree["method"]["check"]["corrected"])))}'
               if "check" in tree.get("method", {}) else "") + "</p>")
    nav = f'<nav class="periods"><a href="#all">{_e(WORDS["p_all"])}</a>'
    if cov.get("last12"):
        nav += f'<a href="#last12">{_e(WORDS["p_last12"])}</a>'
    elif cov.get("from"):
        nav += f'<span class="since">{_e(WORDS["since"].format(month=r.month(cov["from"])))}</span>'
    nav += "</nav>"
    body = f"<body>\n{banner}{head}{nav}</header>\n"
    for pid in ("last12", "all"):                       # #last12 first: `#last12:target ~ #all` hides All time
        if pid in tree["periods"]:
            body += f'<section id="{pid}" class="period"><h2>{_e(WORDS["p_" + pid])}</h2>{_period_html(tree, pid, r)}</section>\n'
    body += _fold(tree, r) + "</body>\n</html>\n"
    index = _head(title, lang, _css(CSS, th), indexable) + body
    g = tree["periods"]["all"].get("glance")
    tiles = ""
    if g:
        tiles = '<div class="tiles">' + "".join(
            f'<div class="tile"><b>{_e(v)}</b>{_e(k)}</div>' for k, v in (
                (WORDS["g_finished"], r.ct(g["finished"])), (WORDS["g_multi"], r.ct(g["multi_finished"])),
                (WORDS["g_longterm"], r.ct(g["longterm_reached"])), (WORDS["g_months"], str(g["months"])))) + "</div>"
    card = (_head(title, lang, _css(CARD_CSS, th), indexable)
            + f'<body>\n<a class="card" href="index.html" target="_top">{banner}<p class="t">{_e(title)}</p>{tiles}'
            + f'<p class="more">{_e(WORDS["card_more"])}</p></a>\n</body>\n</html>\n')
    data = plain(tree, labels)
    if check:
        data["check"] = True
    files = {"index.html": index.encode("utf-8"), "card.html": card.encode("utf-8"),
             DATA: (json.dumps(data, ensure_ascii=False, sort_keys=True, indent=1) + "\n").encode("utf-8")}
    listed = sorted(n for n in files if n != DATA or indexable or check)
    man = {"format": FORMAT, "built": tree["built"], "files": {n: hashlib.sha256(files[n]).hexdigest() for n in listed}}
    if check:
        man["check"] = True
    files[MANIFEST] = (json.dumps(man, ensure_ascii=False, sort_keys=True, indent=1) + "\n").encode("utf-8")
    return files


# ---- the last walk ------------------------------------------------------------------------------------------------------------------

def forbidden(conn, cfg, audience: str = "public") -> list[str]:
    """What must never stand in a byte of the bundle (§11.2 step 5), or of the resume export with `audience` "resume" (stage
    3; the one rule, each audience read from its own settings): the internal name of every project that is not detail FOR
    THE AUDIENCE (configured or only on a task) and, read from its config entry, its `public_name`, `public_slug` and
    `resume_name` (fix round 1: a hidden project's own public words are hidden too; its descriptions are prose, not names;
    so a project public by name and aggregate for the resume has its public words hidden from the resume); every `heard_as`
    alias but one that equals its own detail project's label for the audience once normalised; every counterpart and
    waiting-on value; and `owner.emails`."""
    shown = V.of(cfg, audience)
    on_page = V.of(cfg, "public")                 # a project's slug on the public page, set or made from its public name
    out: set[str] = {n for n, s in shown.items() if s.setting != "detail"}
    for p in C.get(cfg or {}, "taxonomy.projects", None) or []:
        if not isinstance(p, dict):
            continue
        s = shown.get(p.get("name")) if isinstance(p.get("name"), str) else None
        detail = s is not None and s.setting == "detail"
        if not detail:
            for key in ("public_name", "public_slug", "resume_name"):
                if isinstance(p.get(key), str):
                    out.add(p[key])
            # stage 3 fix round 1: a slug the public page MADE from the public name (no public_slug set) is its key and in
            # its links, so it is hidden from the resume too; for the public audience it is None here (not detail)
            made = on_page.get(p["name"]) if isinstance(p.get("name"), str) else None
            if made is not None and made.slug:
                out.add(made.slug)
        for a in p.get("heard_as") or []:
            if isinstance(a, str) and not (detail and s.label and _norm(a) == _norm(s.label)):
                out.add(a)
    for r in stats._select(conn, "SELECT DISTINCT project FROM tasks WHERE project IS NOT NULL"):
        if isinstance(r["project"], str) and (r["project"] not in shown or shown[r["project"]].setting != "detail"):
            out.add(r["project"])
    for r in stats._select(conn, "SELECT DISTINCT counterpart, waiting_on FROM tasks"):
        for v in (r["counterpart"], r["waiting_on"]):
            if isinstance(v, str):
                out.add(v)
    for e in C.get(cfg or {}, "owner.emails", None) or []:
        if isinstance(e, str):
            out.add(e)
    return sorted({s.strip() for s in out if isinstance(s, str) and len(s.strip()) >= 2})


def _fragments() -> list[str]:
    """Every literal piece of every fixed word (a WORDS value split at its placeholders), longest first."""
    out = set()
    for v in WORDS.values():
        for piece in re.split(r"\{[a-z_]+\}", v):
            if piece.strip():
                out.add(piece)
    return sorted(out, key=lambda s: (-len(s), s))


FRAGMENTS = _fragments()
RESIDUE_RE = re.compile(r"[\s0-9.,:;%·()\-/+]*")


def _cut(text: str, pieces) -> str:
    for p in pieces:
        if p:
            text = text.replace(p, "\x00")
    return text


SPACE_RE = re.compile(r"\s+")


def _norm(s: str) -> str:
    """The form both a searched text and a hidden name take before the search (fix round 1): NFKC, every format character
    (category Cf: soft hyphen, zero-width characters) dropped, each run of white space one space, casefolded. Look-alike
    letters of another alphabet are not mapped (left open)."""
    s = unicodedata.normalize("NFKC", s if isinstance(s, str) else "")
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Cf")
    return SPACE_RE.sub(" ", s).strip().casefold()


def _pairs(forbidden_: list[str]) -> list[tuple[str, re.Pattern]]:
    """(the normalised hidden name, its whole-word pattern) for each hidden name of 2 characters or more once normalised."""
    out = []
    for f in forbidden_:
        n = _norm(f)
        if len(n) >= 2:
            out.append((n, re.compile(r"(?<![^\W_])" + re.escape(n) + r"(?![^\W_])")))
    return out


def _patterns(forbidden_: list[str]) -> list:
    """Each hidden name, normalised, as a whole-word pattern (no letter or digit of any alphabet on either side)."""
    return [p for _, p in _pairs(forbidden_)]


def _found(text: str, patterns: list) -> bool:
    t = _norm(text)
    return any(p.search(t) for p in patterns)


def hidden_in(text: str, forbidden_: list[str]) -> bool:
    """Whether `text`, searched whole as the walk searches a free text (a highlight, the title), holds a hidden name of
    `forbidden_` (`forbidden(conn, cfg, audience)`): the one rule `highlights.approve` reads for each audience named (fix pass,
    item 2; the resume since stage 3)."""
    return _found(text if isinstance(text, str) else "", _patterns(forbidden_))


def name_conflicts(names, forbidden_: list[str]) -> list[dict]:
    """The name slots that hold a hidden name (fix pass, item 1): `names` is [(slot, label, shipped)], each label searched
    whole, normalised, for every hidden name as whole words. A SHIPPED list name (`shipped_names`) is never refused,
    whether it equals a hidden name or holds one ("Planning and strategy" beside a hidden project "Planning"): the words
    are Factotum's own defaults and reveal nothing (the lead's ruling after the fix pass); any hit in any other label is.
    [{"slot", "name"}] in the order given, each (slot, label) once."""
    pairs = _pairs(forbidden_)
    out, seen = [], set()
    for slot, text, own in names:
        t = _norm(text)
        if not own and any(p.search(t) for _, p in pairs) and (slot, text) not in seen:
            seen.add((slot, text))
            out.append({"slot": slot, "name": text})
    return out


NAME_SLOT = {"k": "kind", "s": "skill", "g": "signal"}      # an ordinal's prefix -> its slot in Bundle.conflicts
SLOT_LIST = {"kind": "type", "skill": "skill", "signal": "signal"}


def name_slots(tree: dict, shipped: dict) -> list[tuple[str, str, bool]]:
    """Every name slot the finished tree emits (fix pass, item 1), as (slot, label, shipped): each kind, skill and signal
    public name (`names`, by its ordinal's prefix) and each detail project's public name (`named`); `shipped` is
    `inputs`' `shipped` ({list: names}). A project's public name is never a shipped name."""
    out = []
    for o, lab in (tree.get("names") or {}).items():
        text = lab.text if isinstance(lab, Label) else lab
        slot = NAME_SLOT.get(str(o)[:1], "kind")
        if isinstance(text, str):
            out.append((slot, text, text in (shipped or {}).get(SLOT_LIST[slot], ())))
    for v in (tree.get("named") or {}).values():
        lab = v.get("label") if isinstance(v, dict) else None
        text = lab.text if isinstance(lab, Label) else lab
        if isinstance(text, str):
            out.append(("project", text, False))
    return out


class _Parse(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tags: list[tuple[str, list]] = []
        self.texts: list[str] = []
        self.style: list[str] = []
        self.bad: list[str] = []
        self._in_style = False

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, attrs))
        self._in_style = tag == "style"

    def handle_startendtag(self, tag, attrs):
        self.tags.append((tag, attrs))

    def handle_endtag(self, tag):
        if tag == "style":
            self._in_style = False

    def handle_data(self, data):
        (self.style if self._in_style else self.texts).append(data)

    def handle_comment(self, data):
        self.bad.append("a comment")

    def handle_decl(self, decl):
        if decl.lower() != "doctype html":
            self.bad.append("a declaration")

    def handle_pi(self, data):
        self.bad.append("a processing instruction")

    def unknown_decl(self, data):
        self.bad.append("a declaration")


def _key_ok(v: str, slugs: set) -> bool:
    return v in slugs or v == V.OTHER or bool(ORDINAL_RE.fullmatch(v)) or v in COUNTED_SHOWN


def _text_check(text: str, cut_names: list[str], free: dict[str, str], forbidden_: list) -> list[str]:
    """One text slot: a free text (title, intro, a description, a highlight) is searched whole and a hit names its slot
    (public keys only, never the word); anything else has every allowed name and fixed word cut out, must then hold only
    digits and punctuation, and is searched for hidden names."""
    t = text.strip()
    if not t:
        return []
    if t in free:
        return [f"a hidden name in {free[t] or 'a text'}"] if _found(t, forbidden_) else []
    rest = _cut(_cut(t, cut_names), FRAGMENTS)
    out = []
    if _found(rest, forbidden_):
        out.append("a hidden name in the page's own words")
    if not RESIDUE_RE.fullmatch(rest.replace("\x00", " ")):
        out.append("text not on the allowlist")
    return out


def _walk_html(name: str, text: str, cut_names, free, slugs, forbidden_) -> list[str]:
    p = _Parse()
    try:
        p.feed(text)
        p.close()
    except Exception:                                   # noqa: BLE001: a page that does not parse is refused
        return [f"{name}: the page does not parse"]
    out = [f"{name}: {b}" for b in p.bad]
    for tag, attrs in p.tags:
        if tag not in TAGS:
            out.append(f"{name}: an unknown tag")
            continue
        for a, v in attrs:
            v = v if isinstance(v, str) else ""
            if a == "id":
                if not (v in IDS or _key_ok(v, slugs)):
                    out.append(f"{name}: an unknown id")
            elif a == "class":
                if not all(c in CLASSES or _key_ok(c, slugs) for c in v.split()):
                    out.append(f"{name}: an unknown class")
            elif a == "href":
                if v not in HREFS and not (v.startswith("#") and _key_ok(v[1:], slugs)):
                    out.append(f"{name}: an unknown href")
            elif a == "lang":
                if not LANG_RE.fullmatch(v):
                    out.append(f"{name}: an unknown lang")
            elif a in ATTR_VALUES:
                if v not in ATTR_VALUES[a]:
                    out.append(f"{name}: an unknown {a}")
            elif a in NUM_ATTRS:
                if not NUM_ATTR_RE.fullmatch(v):
                    out.append(f"{name}: an unknown {a}")
            else:
                out.append(f"{name}: an unknown attribute")
    for t in p.texts:
        out += [f"{name}: {x}" for x in _text_check(t, cut_names, free, forbidden_)]
    css = "".join(p.style)
    low = css.lower()
    if any(x in low for x in ("url(", "@import", "expression", "\\", "</")):
        out.append(f"{name}: an unsafe style")
    words = re.sub(r"[A-Za-z][A-Za-z0-9_-]*", lambda m: " " if m.group().lower() in CSS_WORDS else m.group(), css)
    if _found(words, forbidden_):
        out.append(f"{name}: a hidden name in the style")
    return out


VAR_MAPS = ("periods", "names", "named", "projects")      # objects keyed by a period id or a public key, never by a field


def _path(parts) -> str:
    out = []
    for i, p in enumerate(parts):
        var = i > 0 and parts[i - 1] in VAR_MAPS and (i < 2 or parts[i - 2] not in VAR_MAPS)
        out.append(p if p == "[]" or (p in FIELDS and not var) else "*")
    return ".".join(out)


def _walk_json(name: str, data: bytes, labels: set, cut_names, free, slugs, forbidden_) -> list[str]:
    try:
        tree = json.loads(data.decode("utf-8"))
    except ValueError:
        return [f"{name}: not JSON"]
    out: list[str] = []


    def go(v, parts):
        at = _path(parts)
        if isinstance(v, dict):
            for k, x in v.items():
                if not (k in FIELDS or k in PERIODS or _key_ok(k, slugs)):
                    out.append(f"{name}: an unknown key at {at}")
                    continue
                go(x, parts + [k])
        elif isinstance(v, list):
            for x in v:
                go(x, parts + ["[]"])
        elif isinstance(v, bool) or v is None:
            return
        elif isinstance(v, (int, float)):
            if at not in NUMERIC:
                out.append(f"{name}: a number at {at}")
        elif isinstance(v, str):
            if v in CODES or _key_ok(v, slugs) or DAY_RE.fullmatch(v) or MONTH_RE.fullmatch(v):
                return
            if at == "lang" and LANG_RE.fullmatch(v):
                return
            if v not in labels:
                out.append(f"{name}: a value not on the allowlist at {at}")
                return
            out.extend(f"{name}: {x} at {at}" for x in _text_check(v, cut_names, free, forbidden_))
        else:
            out.append(f"{name}: an unknown value at {at}")
    go(tree, [])
    return out


def _walk_manifest(name: str, data: bytes) -> list[str]:
    try:
        m = json.loads(data.decode("utf-8"))
    except ValueError:
        return [f"{name}: not JSON"]
    ok = (isinstance(m, dict) and set(m) <= {"format", "built", "files", "check"} and m.get("format") == FORMAT
          and isinstance(m.get("built"), str) and DAY_RE.fullmatch(m["built"]) and m.get("check", True) is True
          and isinstance(m.get("files"), dict)
          and all(k in PAGES + (DATA,) and isinstance(v, str) and SHA_RE.fullmatch(v) for k, v in m["files"].items()))
    return [] if ok else [f"{name}: the manifest is not as written"]


def walk(files: dict[str, bytes], labels: list[str], forbidden: list[str], *, slugs=(), free=(), names=()) -> list[str]:
    """The last walk over the FINISHED bytes (§11.2 step 5), fail-closed: [] = clean, else one reason per fault (never the
    offending value). `labels` is the allowlist; `free` its free texts (title, intro, descriptions, highlights), a set or
    {text: slot}, which are searched whole for hidden names instead of being cut out; `slugs` the detail slugs (a public key).
    Each searched text and each hidden name is normalised first (`_norm`). Then (fix pass, item 1) every name slot is ALSO
    searched whole: `names` [(slot, label, shipped)] (`name_slots`), plus any other label that is not a free text, as a list
    name with no exception; a hit is WORDS["project_hidden"] or WORDS["name_hidden"], never the word."""
    out: list[str] = []
    slugs = set(slugs)
    labs = set(labels)
    free = dict(free) if isinstance(free, dict) else {t: "" for t in free}
    raw = list(forbidden)
    forbidden = _patterns(forbidden)
    cut_names = sorted((x for x in labs if x not in free), key=lambda s: (-len(s), s))
    for name in sorted(files):
        data = files[name]
        if name not in PAGES + (DATA, MANIFEST):
            out.append(f"{name}: not a file of the bundle")
            continue
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            out.append(f"{name}: not UTF-8")
            continue
        if name == "index.html" and len(data) > INDEX_MAX:
            out.append(WORDS["index_too_big"])
        if name in PAGES:
            out += _walk_html(name, text, cut_names, free, slugs, forbidden)
        elif name == DATA:
            out += _walk_json(name, data, labs, cut_names, free, slugs, forbidden)
        else:
            out += _walk_manifest(name, data)
    names = list(names)
    listed = {text for _, text, _ in names}
    names += [("", t, False) for t in sorted(labs) if t not in free and t not in listed]    # an unclassified name slot: no exception
    for c in name_conflicts(names, raw):
        out.append(WORDS["project_hidden"] if c["slot"] == "project" else WORDS["name_hidden"])
    return out


# ---- the bundle ----------------------------------------------------------------------------------------------------------------------

def _bundle_sha(files: dict[str, bytes]) -> str:
    return hashlib.sha256(_canon({n: hashlib.sha256(b).hexdigest() for n, b in sorted(files.items())})).hexdigest()


def bundle(conn, cfg, today: date, *, check: bool = False) -> Bundle:
    """visibility.problems (any: refused, verbatim) → inputs → build → render → walk; a reason stops it and no file is given."""
    probs = V.problems(cfg, "public")
    if probs:
        return Bundle({}, "", "", {}, [], [], list(probs), [])
    inp = inputs(conn, cfg, today)
    tree = build(inp, cfg, today=today, check=check)
    labs = _labels_in(tree)
    texts = [l.text for l in labs]
    files = render(tree, texts, cfg, check=check)
    free: dict[str, str] = {}
    for l in labs:
        if l.free:
            free.setdefault(l.text, l.slot)
    hidden = forbidden(conn, cfg)
    slots = name_slots(tree, inp.get("shipped") or {})
    found = walk(files, texts, hidden, slugs=set(_detail(cfg)), free=free, names=slots)
    if found:
        lead = [WORDS["walk_failed"]] if any(x != WORDS["index_too_big"] for x in found) else []
        return Bundle({}, "", "", {}, [], list(tree.get("withheld") or []), lead + sorted(set(found)), [],
                      conflicts=name_conflicts(slots, hidden))
    names = sorted({plain(v) for v in tree["names"].values()})
    return Bundle(files, _bundle_sha(files), fingerprint(tree), plain(tree), texts, list(tree["withheld"]), [], names)


# ---- the folder ----------------------------------------------------------------------------------------------------------------------

def _inside(p: Path, root: Path) -> bool:
    return p == root or root in p.parents


def folder_problem(path, cfg, *, check: bool) -> str | None:
    """Why `path` cannot take a bundle (§13.4, §19), or None. Never writes and never runs git: a git work tree is found by
    walking up for a `.git` entry."""
    if not isinstance(path, (str, Path)) or not str(path).strip():
        return WORDS["folder_not_absolute"]
    p = Path(path)
    if not p.is_absolute():
        return WORDS["folder_not_absolute"]
    if p.is_symlink():
        return WORDS["folder_link"]
    if not p.is_dir():
        return WORDS["folder_missing"]
    rp = p.resolve()
    if Path(os.path.normpath(str(p))) != rp:
        return WORDS["folder_link"]
    if rp == Path(rp.anchor):
        return WORDS["folder_root"]
    try:
        if rp == Path.home().resolve():
            return WORDS["folder_home"]
    except RuntimeError:
        pass
    if _inside(rp, C.ROOT.resolve()):
        return WORDS["folder_checkout"]
    if _inside(rp, C.db_path().resolve().parent):
        return WORDS["folder_db"]
    if check:
        if any(rp.iterdir()):
            return WORDS["folder_not_empty"]
        for key in ("stats.publish.folder", "stats.publish.repo"):
            v = C.get(cfg or {}, key, None)
            if isinstance(v, str) and v.strip() and Path(v).is_absolute() and _inside(rp, Path(v).resolve()):
                return WORDS["folder_publish"]
        for d in (rp, *rp.parents):
            if (d / ".git").exists() or (d / ".git").is_symlink():
                return WORDS["folder_git"]
    return None
