"""The planned day, stage 1, Task 5: the page. The plan's mark on a row, Plan for… and its picker, the editor's Planned field
and Clear plan, Soft / Hard beside every date the page sets, the words of the `plan` op in the tray, History and the Log, and
the page's `view()` laying a staged plan over a row exactly as the server's `views.overlay` does. The page's functions are cut
out of factotum/web/app.js by name and run in node on its stdin, with the owner's day fixed to Wednesday 2026-11-25."""
import json
import re
import subprocess

import pytest

from factotum import plans, views
from screen_helpers import cut
from test_aloud_page import JS, NODE, _fn

BAD = "<img src=x onerror=alert(1)> & \"q\""

# editKey and view are cut to their closing bracket (screen_helpers.cut): _fn would take the const lines after them too.
CONSTS = ("TODAY", "esc", "isoPlus", "dayWords", "PLAN_WORD", "PLAN_AHEAD", "PLAN_DAY", "PLAN_TAP_MS", "planOpenedAt", "ADD_RE", "BESIDE",
          "EDIT_FIELDS", "edNorm", "editKey", "view")
FUNCS = ("startOfDay", "daysTo", "planRefusal", "planWords", "planChipHtml", "stagePlan", "planPickHtml", "planFormHtml", "wirePlan",
         "edPlan", "edPlanClearHtml", "wireEdPlan", "stageExtra", "stageKey", "changeWords", "fieldSaid", "historyWords",
         "softHardHtml", "softHardShow", "dueForm", "wireDue", "stageDue", "editorHtml", "sendPrompt", "addPreviewHtml", "stageEdit", "edDue",
         "edHard")

HARNESS = r"""
let data = { today: '2026-11-25', tasks: [], projects: ['Alpha', 'Beta'] };
const staged = new Map(), editorsDrawn = new Set();
let renders = 0, trays = 0, refreshes = []; const toasts = [];
const render = () => { renders++; }, syncTray = () => { trays++; }, persistStaged = () => { trays++; }, chipLeft = () => {}, toast = m => { toasts.push(m); };
const editRefresh = id => { refreshes.push(id); };
const byId = id => data.tasks.find(t => t.id === id);
let ui = { planOpen: null, dueOpen: null, dueHard: null, bulkHard: null, sel: new Set(), tab: 'today' };
const draft = { cmd: '', newLine: '' };
const EFFORTS = ['XS', 'S', 'M', 'L'];
const edKind = () => 'for', edValue = (x, f) => x[f] == null ? '' : String(x[f]), edStagedHtml = () => '';
const linkTasks = s => String(s), cut60 = s => String(s), tref = n => 'Task-' + n, isNote = () => false, textOf = v => v == null ? '' : String(v);
const addPrev = { new: null, cmd: null }; const addText = slot => slot === 'cmd' ? draft.cmd : draft.newLine;
let apiAnswer = null; const calls = [];
const api = async (path, opts) => { calls.push(path); return apiAnswer; };
const stageChange = (c, label) => { staged.set(c.task_id + ':' + c.op, { task_id: c.task_id, op: c.op, fields: c.fields, label }); render(); };
const addTask = async () => null, placeOf = () => ({ loaded: true }), loadPlace = async () => {}, sendTurn = () => {}, sendChat = () => {}, attachedIds = () => [];
const chat = { busy: false };
const overlayRel = () => null;      // view()'s links: none in these tests
// A fake element holding HTML: its tags are read with bounded patterns, each a stub with its attributes, dataset and value.
function attrsOf(s) { const a = {}; for (const m of s.matchAll(/([\w-]+)(?:="([^"]*)")?/g)) a[m[1]] = m[2] === undefined ? '' : m[2]; return a; }
const camel = k => k.replace(/-(\w)/g, (_, c) => c.toUpperCase());
function one(a, tag, sel) {
  let m = /^#([\w-]+)$/.exec(sel); if (m) return a.id === m[1];
  m = /^\[([\w-]+)(?:="([^"]*)")?\]$/.exec(sel); if (m) return m[1] in a && (m[2] === undefined || a[m[1]] === m[2]);
  return tag === sel;
}
function holder(html) {
  const stubs = new Map();
  return {
    html,
    querySelectorAll(sel) {
      const last = sel.trim().split(/\s+/).pop(), out = []; let i = 0;
      for (const m of this.html.matchAll(/<(\w+)([^>]*)>/g)) {
        const key = i++, a = attrsOf(m[2]);
        if (!one(a, m[1], last)) continue;
        if (!stubs.has(key)) {
          const ds = {}; for (const k of Object.keys(a)) if (k.startsWith('data-')) ds[camel(k.slice(5))] = a[k];
          stubs.set(key, { tag: m[1], attrs: a, dataset: ds, value: a.value || '', onclick: null, onchange: null, onblur: null, keys: [],
            setAttribute(k, v) { this.attrs[k] = String(v); }, getAttribute(k) { return this.attrs[k]; }, addEventListener(t, f) { this.keys.push([t, f]); } });
        }
        out.push(stubs.get(key));
      }
      return out;
    },
    querySelector(sel) { return this.querySelectorAll(sel)[0] || null; },
  };
}
const document = { activeElement: null, querySelectorAll: () => [], getElementById: () => null };
"""


def _decl(name):
    if name == "planOpenedAt":
        m = re.search(r"\n  let planOpenedAt = .*", JS)
        assert m, name
        return m.group(0)
    return cut(JS, name)


def _run(body, harness=None, consts=CONSTS, funcs=FUNCS):
    if NODE is None:
        pytest.skip("node is not installed")
    code = "\n".join(_decl(c) for c in consts) + "\n" + "\n".join(_fn(f) for f in funcs)
    script = ((HARNESS if harness is None else harness) + code + "\n(async () => {\nconst out = {};\n" + body
              + "\nconsole.log(JSON.stringify(out));\n})().then(() => process.exit(0), e => { console.error(e && e.stack || e); process.exit(1); });\n")
    got = subprocess.run([NODE, "-"], input=script, capture_output=True, text=True, timeout=30, env={"PATH": "", "TZ": "UTC"})
    assert got.returncode == 0, got.stderr[-3000:]
    return json.loads(got.stdout.strip().splitlines()[-1])


# --- view(): the staged plan laid over, equal to views.overlay ------------------------------------------------------------

def _rel():
    return {"links": [], "waits_on_open": [], "frees_open": [], "goal_id": None, "steps_open": 0, "steps_total": 0,
            "needed_by": None, "needed_by_id": None, "needed_by_via": None, "changed": None, "suggestions": []}


# today's view() and what it reads (the frozen copy's list less the grouping, which moved to Python)
VIEW_NAMES = ("TODAY", "esc", "byId", "BESIDE", "view", "suggestionStaged", "nameOf", "isOpenTask", "REL_OPS", "emptyRel", "overlayRel",
              "EDIT_FIELDS", "editKey")


def _page_view(data, entries):
    if NODE is None:
        pytest.skip("node is not installed")
    pairs = [[int(k) if re.fullmatch(r"\d+", k) else k, e] for k, e in entries]
    body = ("const out = {};\nfor (const t of data.tasks) { const v = view(t); out[t.id] = v.planned === undefined ? 'absent' : v.planned; }\n"
            "console.log(JSON.stringify(out));\n")
    script = (f"let data = {json.dumps(data)};\nlet staged = new Map({json.dumps(pairs)});\nlet linkView = 'all';\n"
              + "\n".join(cut(JS, n) for n in VIEW_NAMES) + "\n" + body)
    got = subprocess.run([NODE, "-"], input=script, capture_output=True, text=True, timeout=30, env={"PATH": "", "TZ": "UTC"})
    assert got.returncode == 0, got.stderr[-3000:]
    return json.loads(got.stdout.strip().splitlines()[-1])


def test_view_lays_a_staged_plan_over_and_clears_it():
    P = plans.SUFFIX
    rows = [
        {"id": 1, "status": "open", "name": "planned in the tray", "rel": _rel()},
        {"id": 2, "status": "open", "name": "stored plan cleared", "planned": "2026-11-20", "rel": _rel()},
        {"id": 3, "status": "open", "name": "stored plan moved", "planned": "2026-11-20", "rel": _rel()},
        {"id": 4, "status": "open", "name": "a set under the plan key", "rel": _rel()},
        {"id": 5, "status": "open", "name": "a day that is a word", "planned": "2026-11-21", "rel": _rel()},
        {"id": 6, "status": "open", "name": "full-width digits", "rel": _rel()},
        {"id": 7, "status": "open", "name": "no day key at all", "planned": "2026-11-21", "rel": _rel()},
        {"id": 8, "status": "open", "name": "a number for a day", "planned": "2026-11-21", "rel": _rel()},
        {"id": 9, "status": "open", "name": "plan and done", "rel": _rel()},
        {"id": 10, "status": "open", "name": "stored plan, nothing staged", "planned": "2026-11-22", "rel": _rel()},
        {"id": 11, "status": "open", "name": "nothing", "rel": _rel()},
    ]
    entries = [
        [f"1{P}", {"task_id": 1, "op": "plan", "fields": {"day": "2026-11-27"}}],
        [f"2{P}", {"task_id": 2, "op": "plan", "fields": {"day": None}}],
        [f"3{P}", {"task_id": 3, "op": "plan", "fields": {"day": "2026-12-03"}}],
        [f"4{P}", {"task_id": 4, "op": "set", "fields": {"day": "2026-11-27", "planned": "2026-11-27"}}],
        [f"5{P}", {"task_id": 5, "op": "plan", "fields": {"day": "fri"}}],
        [f"6{P}", {"task_id": 6, "op": "plan", "fields": {"day": "２０２６-１１-２７"}}],
        [f"7{P}", {"task_id": 7, "op": "plan", "fields": {}}],
        [f"8{P}", {"task_id": 8, "op": "plan", "fields": {"day": 5}}],
        ["9", {"task_id": 9, "op": "done", "fields": {}}],
        [f"9{P}", {"task_id": 9, "op": "plan", "fields": {"day": "2026-11-26"}}],
        ["10:due", {"task_id": 10, "op": "set", "fields": {"due": "2026-11-29", "hard": 1}}],
    ]
    data = {"today": "2026-11-25", "tasks": rows, "neighbours": {}}
    page = _page_view(data, entries)
    server = {str(v["id"]): v.get("planned", "absent") for v in views.overlay(rows, entries, lambda i: None)}
    assert page == server
    assert page["1"] == "2026-11-27" and page["2"] == "absent" and page["3"] == "2026-12-03" and page["4"] == "absent"
    assert page["5"] == "2026-11-21" and page["6"] == "absent" and page["7"] == "absent" and page["8"] == "2026-11-21"
    assert page["9"] == "2026-11-26" and page["10"] == "2026-11-22" and page["11"] == "absent"


# --- the mark ------------------------------------------------------------------------------------------------------------

def test_the_plan_chip_words():
    r = _run(r"""
const at = n => isoPlus(n);
out.words = [0, 1, 6, 15, -1, -10].map(n => planWords(at(n)));
out.chips = [0, -1, -10].map(n => planChipHtml({ id: 7, planned: at(n) }));
staged.set('8:plan', { task_id: 8, op: 'plan', fields: { day: at(2) }, label: 'x' });
out.staged = planChipHtml({ id: 8, planned: at(2) });
out.none = planChipHtml({ id: 9 });
out.title = planChipHtml({ id: 7, planned: '2026-12-03' });
""")
    texts = [w["text"] for w in r["words"]]
    assert texts == ["▸ today", "▸ Thu", "▸ Tue", "▸ Dec 10", "▸ planned Tue", "▸ planned Nov 15"]
    assert [w["passed"] for w in r["words"]] == [False, False, False, False, True, True]
    assert 'class="chip plan"' in r["chips"][0] and 'class="chip plan past"' in r["chips"][1] and 'class="chip plan past"' in r["chips"][2]
    assert 'class="chip plan staged"' in r["staged"] and r["none"] == ""
    assert 'title="Planned for Thu Dec 3"' in r["title"] and "data-" not in r["title"]
    for h in r["chips"] + [r["staged"]] + texts:
        for bad in ("overdue", "late", "slipped"):
            assert not re.search(rf"\b{bad}\b", h, re.I)


def test_the_mark_is_drawn_after_the_due_chip_and_is_not_wired():
    body = _fn("chipsHtml")
    due = body.index("data-due=")
    assert body.index("planChipHtml(x)") > due and body.index("planChipHtml(x)") < body.index("chip eff")
    assert "plan" not in _fn("wireDueChips")


# --- the ops' words ------------------------------------------------------------------------------------------------------

def test_the_ops_words():
    r = _run(r"""
const c = { task_id: 7, op: 'plan', fields: { day: '2026-12-03' } }, n = { task_id: 7, op: 'plan', fields: { day: null } };
out.key = stageKey(c); out.keyNone = stageKey(n, 'x');
out.words = changeWords(c); out.cleared = changeWords(n);
out.said = fieldSaid({ field: 'planned', old: null, new: '2026-12-03' });
out.saidCleared = fieldSaid({ field: 'planned', old: '2026-12-03', new: null });
out.hist = historyWords({ field: 'planned', old: null, new: '2026-12-03' }, 7);
out.histCleared = historyWords({ field: 'planned', old: '2026-12-03', new: null }, 7);
""")
    assert r["key"] == "7:plan" and r["keyNone"] == "7:plan"
    assert r["words"] == "planned for Thu Dec 3" and r["cleared"] == "its plan cleared"
    assert r["said"] == "planned for Thu Dec 3" and r["saidCleared"] == "its plan cleared"
    assert r["hist"] == "Planned for Thu Dec 3." and r["histCleared"] == "Its plan cleared."
    line, digest, lines = _fn("batchLine"), _fn("batchDigest"), _fn("changeLines")
    assert "c.field === 'planned'" in line and "fieldSaid(c)" in digest and "c.field === 'planned'" in lines


# --- the picker ----------------------------------------------------------------------------------------------------------

def test_the_picker_offers_today_tomorrow_five_days_and_a_date_box():
    r = _run(r"""
out.h = planPickHtml(5);
out.closed = planFormHtml(5, null);
out.moved = planFormHtml(5, isoPlus(1));
ui.planOpen = 5; out.open = planFormHtml(5, null);
staged.set('5:plan', { task_id: 5, op: 'plan', fields: { day: isoPlus(2) }, label: 'planned for Fri Nov 27' });
out.staged = planFormHtml(5, isoPlus(2));
""")
    h = r["h"]
    days = re.findall(r'<button[^>]*data-plan-day="([\d-]+)"[^>]*>([^<]*)</button>', h)
    assert [d for d, _ in days] == ["2026-11-25", "2026-11-26", "2026-11-27", "2026-11-28", "2026-11-29", "2026-11-30", "2026-12-01"]
    assert [w for _, w in days] == ["Today", "Tomorrow", "Fri", "Sat", "Sun", "Mon", "Tue"]
    box = re.search(r'<input type="date"[^>]*data-plan-box="5"[^>]*>', h).group(0)
    assert 'min="2026-11-25"' in box and 'max="2027-11-26"' in box
    assert "data-plan-set=\"5\"" in h and "data-plan-cancel=\"5\"" in h
    assert 'data-plan-open="5"' in r["closed"] and ">Plan for…<" in r["closed"]
    assert "▸ Thu · Move plan…" in r["moved"] and "Clear plan" not in r["moved"] + r["closed"] + h
    assert r["open"] == h
    assert 'class="chip plan staged"' in r["staged"] and 'data-plan-undo="5"' in r["staged"]


def test_the_picker_stages_a_day_and_the_opener_only_opens():
    r = _run(r"""
data.tasks = [{ id: 5, status: 'open', name: 'n' }];
let root = holder(planFormHtml(5, null));
wirePlan(root);
root.querySelector('[data-plan-open="5"]').onclick();
out.open = ui.planOpen; out.afterOpen = staged.size;
root = holder(planFormHtml(5, null)); wirePlan(root);
root.querySelector('[data-plan-day="2026-11-25"]').onclick();
out.fast = staged.size;
planOpenedAt = 0;
root.querySelector('[data-plan-day="2026-11-27"]').onclick();
out.entry = staged.get('5:plan'); out.closed = ui.planOpen; out.toast = toasts[toasts.length - 1];
staged.clear(); ui.planOpen = 5; root = holder(planFormHtml(5, null)); wirePlan(root);
root.querySelector('[data-plan-box="5"]').value = '2026-12-10';
root.querySelector('[data-plan-set="5"]').onclick();
out.boxed = staged.get('5:plan').fields;
""")
    assert r["open"] == 5 and r["afterOpen"] == 0 and r["fast"] == 0
    assert r["entry"] == {"task_id": 5, "op": "plan", "fields": {"day": "2026-11-27"}, "label": "planned for Fri Nov 27"}
    assert r["closed"] is None and r["toast"] == "Plan staged · press Apply in the tray to save it"
    assert r["boxed"] == {"day": "2026-12-10"}


def test_a_past_or_far_day_is_refused_with_the_servers_sentence():
    assert plans.WORDS == {"past": plans.PAST, "far": plans.FAR}
    r = _run(r"""
out.past = stagePlan(5, isoPlus(-1)); out.t1 = toasts.slice();
out.far = stagePlan(5, isoPlus(367)); out.t2 = toasts.slice();
out.size = staged.size;
out.edge = stagePlan(5, isoPlus(366), true); out.today = planRefusal(isoPlus(0)); out.clear = planRefusal(null);
out.word = { past: PLAN_WORD.past, far: PLAN_WORD.far };
""")
    assert r["past"] is False and r["far"] is False and r["size"] == 0
    assert r["t1"] == [plans.PAST] and r["t2"] == [plans.PAST, plans.FAR]
    assert r["word"] == {"past": plans.PAST, "far": plans.FAR}
    assert r["edge"] is True and r["today"] == "" and r["clear"] == ""
    assert f"PLAN_AHEAD = {plans.MAX_AHEAD};" in JS


# --- Soft or hard ---------------------------------------------------------------------------------------------------------

def test_the_due_form_has_soft_and_hard_with_the_tasks_value_pressed():
    r = _run(r"""
const pressed = h => (h.match(/data-due-hard="\d+" data-v="(\d)" aria-pressed="true"/) || [])[1] || null;
ui.dueOpen = 5;
out.hard = pressed(dueForm(5, '2026-12-01', 1));
out.soft = pressed(dueForm(5, '2026-12-01', 0));
out.undated = pressed(dueForm(5, null, 1));
ui.dueOpen = null;
let root = holder(dueForm(5, '2026-12-01', 1)); wireDue(root);
ui.dueHard = 1; root.querySelector('[data-due-open="5"]').onclick();
out.reset = ui.dueHard;
root = holder(dueForm(5, '2026-12-01', 1)); wireDue(root);
const box = root.querySelector('[data-due-form="5"] input'); box.value = '2026-12-04';
const r0 = renders;
root.querySelectorAll('[data-due-hard="5"]').find(b => b.dataset.v === '0').onclick();
out.flipped = root.querySelectorAll('[data-due-hard="5"]').map(b => b.attrs['aria-pressed']);
out.noRender = renders === r0; out.kept = box.value; out.dueHard = ui.dueHard;
root.querySelector('[data-due-set="5"]').onclick();
out.entry = staged.get('5:due'); out.after = [ui.dueOpen, ui.dueHard];
ui.dueOpen = 6; root = holder(dueForm(6, null, 0)); wireDue(root);
root.querySelector('[data-due-form="6"] input').value = '2026-12-02';
root.querySelector('[data-due-set="6"]').onclick();
out.present = staged.get('6:due');
""")
    assert r["hard"] == "1" and r["soft"] == "0" and r["undated"] == "0"
    assert r["reset"] is None
    assert r["flipped"] == ["true", "false"] and r["noRender"] and r["kept"] == "2026-12-04" and r["dueHard"] == 0
    assert r["entry"] == {"task_id": 5, "op": "set", "fields": {"due": "2026-12-04", "hard": 0}, "label": "due Fri Dec 4 · soft date"}
    assert r["after"] == [None, None]
    # The fix pass (finding 2): the undated task's Soft is shown pressed, but nothing was pressed in the form, so the date goes
    # alone (the server keeps the task soft); before, the shown value was sent as `hard: 0`.
    assert r["present"]["fields"] == {"due": "2026-12-02"} and r["present"]["label"] == "due Wed Dec 2"
    assert "${dueForm(x.id, x.due, x.hard)}${planFormHtml(x.id, x.planned)}${reminderForm(x.id)}" in _fn("taskItemHtml")
    assert "${dueForm(x.id, x.due, x.hard)}${planFormHtml(x.id, x.planned)}" in _fn("actionsHtml")


def test_stage_due_without_hard_sends_the_date_alone():
    r = _run(r"""
stageDue(5, '2026-12-04'); out.a = staged.get('5:due');
stageDue(6, null, false, 1); out.b = staged.get('6:due');
stageDue(7, '2026-12-04', true, 1); out.c = staged.get('7:due');
""")
    assert r["a"]["fields"] == {"due": "2026-12-04"} and r["a"]["label"] == "due Fri Dec 4"
    assert r["b"]["fields"] == {"due": None} and r["b"]["label"] == "due date removed"
    assert r["c"]["fields"] == {"due": "2026-12-04", "hard": 1} and r["c"]["label"] == "due Fri Dec 4 · hard deadline"


def test_the_bulk_bar_and_the_sheet_offer_soft_and_hard():
    for name in ("bulkBarHtml", "shortBar"):
        assert "softHardHtml('data-bulk-hard', ui.bulkHard)" in _fn(name), name
        assert "PLAN_WORD.keepEach" in _fn(name), name
    assert "ui.bulkHard" in _fn("act")
    sheet = _fn("sheetHtml")
    assert "data-sheet-hard" in sheet and "PLAN_WORD.soft" in sheet and "PLAN_WORD.hard" in sheet
    assert "hard: s.due && s.hard ? 1 : null" in _fn("sheetAdd")
    r = _run(r"""
out.none = softHardHtml('data-bulk-hard', null);
let root = holder(out.none); wireDue(root);
ui.sel = new Set([1, 2]);
root = holder(out.none); wireDue(root);
root.querySelectorAll('[data-bulk-hard]').find(b => b.dataset.v === '1').onclick();
out.on = ui.bulkHard; out.flip = root.querySelectorAll('[data-bulk-hard]').map(b => b.attrs['aria-pressed']);
root.querySelectorAll('[data-bulk-hard]').find(b => b.dataset.v === '1').onclick();
out.off = ui.bulkHard;
""")
    assert r["none"].count('aria-pressed="false"') == 2 and ">Soft<" in r["none"] and ">Hard<" in r["none"]
    assert r["on"] == 1 and r["flip"] == ["false", "true"] and r["off"] is None


# --- the editor ----------------------------------------------------------------------------------------------------------

def test_the_editor_rows():
    r = _run(r"""
const x = { id: 5, name: 'n', due: '2026-12-01', hard: 1, effort: 'S', project: 'Alpha', planned: '2026-11-27' };
out.with = editorHtml(x);
out.without = editorHtml(Object.assign({}, x, { planned: undefined }));
""")
    rows = r["with"].split('<div class="row2')
    first = next(x for x in rows if 'id="ed-due-5"' in x)
    assert 'id="ed-hard-5"' in first and 'id="ed-plan-5"' in first
    assert 'Hard deadline: something breaks if this is late' in first
    plan = re.search(r'<input id="ed-plan-5"[^>]*>', first).group(0)
    assert 'type="date"' in plan and 'min="2026-11-25"' in plan and 'max="2027-11-26"' in plan and 'value="2026-11-27"' in plan
    assert 'data-ed-plan-clear="5"' in first and ">Clear plan<" in first
    second = next(x for x in rows if 'id="ed-project-5"' in x)
    assert "data-ed-effort" in second and "ed-due-5" not in second
    assert "data-ed-plan-clear" not in r["without"] and 'id="ed-plan-5"' in r["without"]
    sg = _fn("sgFormHtml").split('<div class="row2')
    assert any("sg-due-${id}" in x and "sg-hard-${id}" in x for x in sg)
    assert any("sg-project-${id}" in x and "data-sg-effort" in x and "sg-due-" not in x for x in sg)


def test_the_editors_planned_field_and_clear_plan():
    r = _run(r"""
data.tasks = [{ id: 5, status: 'open', name: 'n', planned: '2026-11-27' }, { id: 6, status: 'open', name: 'm' }];
const el = { value: '2026-12-03' };
edPlan(5, el); out.moved = staged.get('5:plan');
el.value = '2026-11-27'; edPlan(5, el); out.back = staged.has('5:plan');
el.value = ''; edPlan(5, el); out.emptied = [staged.has('5:plan'), el.value];
el.value = '2026-11-20'; edPlan(5, el); out.past = [staged.has('5:plan'), el.value, toasts[toasts.length - 1]];
let root = holder(edPlanClearHtml(5, '2026-11-27')); wireEdPlan(root);
root.querySelector('[data-ed-plan-clear="5"]').onclick();
out.cleared = staged.get('5:plan');
const e6 = { value: '2026-11-28' }; edPlan(6, e6); out.six = staged.has('6:plan');
root = holder(edPlanClearHtml(6, '2026-11-28')); wireEdPlan(root);
root.querySelector('[data-ed-plan-clear="6"]').onclick();
out.sixGone = staged.has('6:plan'); out.renders = renders; out.refreshes = refreshes;
""")
    assert r["moved"] == {"task_id": 5, "op": "plan", "fields": {"day": "2026-12-03"}, "label": "planned for Thu Dec 3"}
    assert r["back"] is False
    assert r["emptied"] == [False, "2026-11-27"]
    assert r["past"] == [False, "2026-11-27", plans.PAST]
    assert r["cleared"] == {"task_id": 5, "op": "plan", "fields": {"day": None}, "label": "its plan cleared"}
    assert r["six"] is True and r["sixGone"] is False
    assert r["renders"] == 0 and 5 in r["refreshes"] and 6 in r["refreshes"]


# --- the command and the add line ----------------------------------------------------------------------------------------

def test_a_plan_command_goes_through_stage_plan():
    r = _run(r"""
apiAnswer = { is_command: true, changes: [{ task_id: 212, op: 'plan', fields: { day: '2026-11-27' } }, { task_id: 213, op: 'plan', fields: { day: null } }] };
await sendPrompt('plan 212 fri');
out.a = staged.get('212:plan'); out.b = staged.get('213:plan'); out.keys = [...staged.keys()];
apiAnswer = { is_command: true, changes: [{ task_id: 214, op: 'plan', fields: { day: '2026-11-20' } }] };
await sendPrompt('plan 214 fri');
out.refused = staged.has('214:plan'); out.last = toasts[toasts.length - 1];
""")
    assert r["a"] == {"task_id": 212, "op": "plan", "fields": {"day": "2026-11-27"}, "label": "planned for Fri Nov 27"}
    assert r["b"] == {"task_id": 213, "op": "plan", "fields": {"day": None}, "label": "its plan cleared"}
    assert r["keys"] == ["212:plan", "213:plan"]
    assert r["refused"] is False and r["last"] == plans.PAST


def test_the_add_preview_draws_a_plan_part():
    r = _run(r"""
draft.newLine = 'Write it @thu %s';
addPrev.new = { text: draft.newLine, res: { is_add: true, name: %s, parts: [{ kind: 'plan', words: '@thu', value: '2026-11-26', label: '▸ Thu Nov 26', legend: 'is the planned day' }], refused: [] } };
out.h = addPreviewHtml('new');
""" % ("x", json.dumps(BAD)))
    h = r["h"]
    assert '<span class="chip plan">▸ Thu Nov 26</span>' in h and "is the planned day" in h
    assert "<img" not in h and "&lt;img src=x onerror=alert(1)&gt;" in h


# --- the words --------------------------------------------------------------------------------------------------------------

def test_every_plan_word_passes_the_forbidden_words():
    line = cut(JS, "PLAN_WORD")
    r = _run("out.w = PLAN_WORD;")
    w = r["w"]
    assert w == {"planFor": "Plan for…", "move": "Move plan…", "clear": "Clear plan", "planned": "Planned", "today": "Today",
                 "tomorrow": "Tomorrow", "past": plans.PAST, "far": plans.FAR,
                 "staged": "Plan staged · press Apply in the tray to save it", "cleared": "its plan cleared",
                 "plannedFor": "planned for {day}", "earlier": "planned {day}", "soft": "Soft", "hard": "Hard",
                 "softDate": "Soft date", "hardDeadline": "Hard deadline", "keepEach": "each keeps its own",
                 "notDay": "A plan needs a date."}
    for bad in ("overdue", "slipped", "late", "blocked", "dependency"):      # as words: plans.PAST says "a later day"
        assert not re.search(rf"\b{bad}\b", line, re.I)
        assert not any(re.search(rf"\b{bad}\b", v, re.I) for v in w.values())


def test_the_new_code_names_nothing_of_the_voice_controller():
    for name in FUNCS[:12] + ("softHardHtml", "softHardShow"):
        src = _fn(name)
        assert "aloud" not in src and "rvSettles" not in src and "RV_" not in src, name


def test_node_check_passes():
    if NODE is None:
        pytest.skip("node is not installed")
    got = subprocess.run([NODE, "--check", "factotum/web/app.js"], capture_output=True, text=True, timeout=30,
                         cwd=__import__("pathlib").Path(__file__).resolve().parent.parent)
    assert got.returncode == 0, got.stderr


def test_the_css_has_the_plan_marks_and_the_toggles():
    css = (__import__("pathlib").Path(__file__).resolve().parent.parent / "factotum" / "web" / "app.css").read_text(encoding="utf-8")
    for sel in (".chip.plan {", ".chip.plan.past", ".chip.plan.staged", ".planpick", ".softhard"):
        assert sel in css, sel


# --- the fix round: a Soft / Hard staged with the date and the editor ------------------------------------------------------

SEEN = "const seen = id => { const v = view(byId(id)); return { due: v.due || null, hard: v.hard ? 1 : 0 }; };"


def test_the_editor_keeps_a_soft_or_hard_staged_with_the_date():
    r = _run(SEEN + r"""
data.tasks = [{ id: 5, status: 'open', name: 'n', due: '2026-12-01', hard: 0 }, { id: 6, status: 'open', name: 'm', due: '2026-12-01', hard: 0 },
  { id: 7, status: 'open', name: 'o', due: '2026-12-01', hard: 0 }, { id: 8, status: 'open', name: 'p', due: '2026-12-01', hard: 0 }];
stageDue(5, '2026-12-04', true, 1);
edDue(5, { value: '2026-12-07' });
out.moved = [...staged.entries()].filter(([k]) => k.startsWith('5:')); out.movedSeen = seen(5);
stageDue(6, '2026-12-04', true, 1);
edDue(6, { value: '2026-12-01' });
out.back = [...staged.entries()].filter(([k]) => k.startsWith('6:')); out.backSeen = seen(6);
stageDue(7, '2026-12-04', true, 1);
edHard(7, 0);
out.untick = [...staged.entries()].filter(([k]) => k.startsWith('7:')); out.untickSeen = seen(7);
edDue(8, { value: '2026-12-09' });
out.plain = [...staged.entries()].filter(([k]) => k.startsWith('8:')); out.plainSeen = seen(8);
""")
    assert r["moved"] == [["5:due", {"task_id": 5, "op": "set", "fields": {"due": "2026-12-07", "hard": 1}, "label": "due Mon Dec 7 · hard deadline"}]]
    assert r["movedSeen"] == {"due": "2026-12-07", "hard": 1}
    assert r["back"] == [["6:edit-hard", {"task_id": 6, "op": "set", "fields": {"hard": 1}, "label": "hard deadline"}]]
    assert r["backSeen"] == {"due": "2026-12-01", "hard": 1}
    assert r["untick"] == [["7:due", {"task_id": 7, "op": "set", "fields": {"due": "2026-12-04"}, "label": "due Fri Dec 4"}]]
    assert r["untickSeen"] == {"due": "2026-12-04", "hard": 0}
    assert r["plain"] == [["8:due", {"task_id": 8, "op": "set", "fields": {"due": "2026-12-09"}, "label": "due Wed Dec 9"}]]
    assert r["plainSeen"] == {"due": "2026-12-09", "hard": 0}
    assert "edHard(id, hard.checked ? 1 : 0)" in _fn("wireEditors")


def test_the_last_choice_wins_between_the_editor_and_the_due_form():
    r = _run(SEEN + r"""
data.tasks = [{ id: 5, status: 'open', name: 'n', due: '2026-12-01', hard: 1 }, { id: 6, status: 'open', name: 'm', due: '2026-12-01', hard: 0 }];
edHard(5, 0); out.edit = [...staged.keys()];
stageDue(5, '2026-12-04', true, 1);
out.form = [...staged.entries()]; out.formSeen = seen(5);
edHard(5, 0); out.again = [...staged.entries()]; out.againSeen = seen(5);
stageDue(6, '2026-12-04', true, 0); edHard(6, 1);
out.tick = staged.get('6:due'); out.tickSeen = seen(6);
""")
    assert r["edit"] == ["5:edit-hard"]
    assert r["form"] == [["5:due", {"task_id": 5, "op": "set", "fields": {"due": "2026-12-04", "hard": 1}, "label": "due Fri Dec 4 · hard deadline"}]]
    assert r["formSeen"] == {"due": "2026-12-04", "hard": 1}
    assert r["again"] == [["5:due", {"task_id": 5, "op": "set", "fields": {"due": "2026-12-04", "hard": 0}, "label": "due Fri Dec 4 · soft date"}]]
    assert r["againSeen"] == {"due": "2026-12-04", "hard": 0}
    assert r["tick"]["fields"] == {"due": "2026-12-04", "hard": 1} and r["tickSeen"] == {"due": "2026-12-04", "hard": 1}


REFRESH = r"""
const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
let data = { today: '2026-11-25', tasks: [{ id: 5, status: 'open', name: 'n', planned: '2026-11-27' }] };
const staged = new Map(), byId = id => data.tasks.find(t => t.id === id), view = t => t;
const renderTray = () => {}, bottomRule = () => {}, placePageBar = () => {}, renderRail = () => {}, wireRail = () => {}, afterPress = (k, f) => f();
const patchHtml = () => {}, keysFor = () => new Set(), edStagedHtml = () => '', wireEdStaged = () => {}, edWordsHtml = () => '';
let made = 0, wired = 0;
const node = () => ({ n: ++made });
const slot = { first: node(), get firstElementChild() { return this.first; }, set innerHTML(h) { this.first = /<button/.test(h) ? node() : null; }, querySelectorAll: () => { wired++; return []; } };
const box = { value: '2026-11-27' };
const document = { activeElement: null, querySelectorAll: sel => sel.includes('data-ed-plan-slot') ? [slot] : sel.includes('#ed-plan-') ? [box] : [] };
"""


def test_a_refresh_with_the_plan_unchanged_keeps_clear_plans_button():
    r = _run(r"""
const first = slot.firstElementChild;
editRefresh(5); out.same = slot.firstElementChild === first; out.wired = wired;
data.tasks[0].planned = '2026-11-28'; editRefresh(5); out.moved = slot.firstElementChild === first;
delete data.tasks[0].planned; editRefresh(5); out.gone = slot.firstElementChild; out.box = box.value;
data.tasks[0].planned = '2026-11-29'; editRefresh(5); out.back = !!slot.firstElementChild && slot.firstElementChild !== first;
""", harness=REFRESH, consts=("PLAN_WORD",), funcs=("editRefresh", "edPlanClearHtml", "wireEdPlan"))
    assert r["same"] is True and r["wired"] == 0 and r["moved"] is True
    assert r["gone"] is None and r["box"] == "" and r["back"] is True


def test_a_malformed_day_is_refused_with_no_sentence():
    r = _run(r"""
out.words = ['fri', '２０２６-１１-２７', '2026-11-27T09:00', ''].map(d => planRefusal(d));
out.staged = ['fri', '２０２６-１１-２７', '2026-11-27T09:00'].map(d => stagePlan(5, d));
out.toasts = toasts.slice(); out.size = staged.size;
""")
    assert r["words"] == ["", "", "", ""] and r["staged"] == [False, False, False]
    assert r["toasts"] == [] and r["size"] == 0


def test_a_refused_plan_is_said_after_the_count_of_what_was_staged():
    r = _run(r"""
apiAnswer = { is_command: true, changes: [{ task_id: 212, op: 'done', fields: {} }, { task_id: 213, op: 'plan', fields: { day: '2026-11-20' } }] };
await sendPrompt('done 212 plan 213 fri');
out.last = toasts[toasts.length - 1]; out.keys = [...staged.keys()];
toasts.length = 0;
apiAnswer = { is_command: true, changes: [{ task_id: 212, op: 'done', fields: {} }] };
await sendPrompt('done 212');
out.plain = toasts.slice();
""")
    assert r["last"] == "Staged 1 change · " + plans.PAST and r["keys"] == ["212:done"]
    assert r["plain"] == ["Staged 1 change"]


# --- the fix pass: the quick due form sends only a press, stageDue carries a staged choice, a plan Chat proposes --------

def test_the_due_form_sends_soft_or_hard_only_when_pressed_in_it():
    r = _run(r"""
const setVia = (id, due, hard, press) => {
  ui.dueOpen = id; ui.dueHard = null; const root = holder(dueForm(id, due, hard)); wireDue(root);
  root.querySelector(`[data-due-form="${id}"] input`).value = '2026-12-04';
  if (press !== undefined) root.querySelectorAll(`[data-due-hard="${id}"]`).find(b => b.dataset.v === String(press)).onclick();
  root.querySelector(`[data-due-set="${id}"]`).onclick();
  return staged.get(id + ':due');
};
out.hardTask = setVia(5, '2026-12-01', 1);
out.softTask = setVia(6, '2026-12-01', 0);
out.hardAgain = setVia(7, '2026-12-01', 1, 1);
out.softAgain = setVia(8, '2026-12-01', 0, 0);
ui.dueOpen = 9; ui.dueHard = null; out.shown = (dueForm(9, '2026-12-01', 1).match(/data-v="(\d)" aria-pressed="true"/) || [])[1];
""")
    assert r["hardTask"]["fields"] == {"due": "2026-12-04"} and r["hardTask"]["label"] == "due Fri Dec 4"
    assert r["softTask"]["fields"] == {"due": "2026-12-04"} and r["softTask"]["label"] == "due Fri Dec 4"
    assert r["hardAgain"]["fields"] == {"due": "2026-12-04", "hard": 1} and r["hardAgain"]["label"] == "due Fri Dec 4 · hard deadline"
    assert r["softAgain"]["fields"] == {"due": "2026-12-04", "hard": 0} and r["softAgain"]["label"] == "due Fri Dec 4 · soft date"
    assert r["shown"] == "1"
    assert "data-hard-now" not in _fn("dueForm") and "hardNow" not in _fn("wireDue")


def test_stage_due_without_hard_carries_a_staged_choice_and_removing_the_date_drops_it():
    r = _run(r"""
data.tasks = [{ id: 5, status: 'open', name: 'n', due: '2026-12-01', hard: 0 }, { id: 6, status: 'open', name: 'm', due: '2026-12-01', hard: 0 },
  { id: 7, status: 'open', name: 'o', due: '2026-12-01', hard: 0 }];
stageDue(5, '2026-12-04', true, 1);
act(5, 'due', '2026-11-26'); out.chip = staged.get('5:due');
stageDue(6, '2026-12-04', true, 1);
ui.bulkHard = null; act(6, 'setdue', '2026-12-07'); out.bulk = staged.get('6:due');
stageDue(7, '2026-12-04', true, 1);
act(7, 'cleardue'); out.removed = staged.get('7:due');
act(7, 'due', '2026-11-26'); out.afterRemoved = staged.get('7:due');
""", funcs=FUNCS + ("act", "stage", "unstage"))
    assert r["chip"]["fields"] == {"due": "2026-11-26", "hard": 1} and r["chip"]["label"] == "due Thu Nov 26 · hard deadline"
    assert r["bulk"]["fields"] == {"due": "2026-12-07", "hard": 1} and r["bulk"]["label"] == "due Mon Dec 7 · hard deadline"
    assert r["removed"]["fields"] == {"due": None} and r["removed"]["label"] == "due date removed"
    assert r["afterRemoved"]["fields"] == {"due": "2026-11-26"}


PROP_HARNESS = r"""
let data = { today: '2026-11-25', tasks: [{ id: 5, status: 'open', name: 'n', due: null, hard: 0 }] };
const staged = new Map(), places = new Map(), chat = { messages: [], busy: false };
let renders = 0; const toasts = [], decided = [];
const render = () => { renders++; }, syncTray = () => {}, persistStaged = () => {}, chipLeft = () => {}, toast = m => { toasts.push(m); };
const byId = id => data.tasks.find(t => t.id === id), view = t => t, tref = n => 'Task-' + n, PHONE = () => false;
const md = s => '<p>' + esc(s) + '</p>', textExpect = () => undefined, decideOn = (...a) => { decided.push(a); };
let ui = { planOpen: null };
"""
PROP_CONSTS = ("TODAY", "esc", "isoPlus", "dayWords", "PLAN_WORD", "PLAN_AHEAD", "PLAN_DAY", "appliedProps", "propApplied", "linkTasks",
               "propKey", "threadWords", "cut40", "PLACE_OPS", "REL_OPS", "propStaged", "cardDecision", "cardDecisionKey", "propNoop",
               "placeOpen", "cardDraft", "andList", "placeTicked")
PROP_FUNCS = ("planRefusal", "stagePlan", "stageExtra", "stageKey", "relKey", "cut60", "changeWords", "stageChange", "stage", "setWords",
              "proposalsOf", "siblingOf", "placeKey", "stageProposal", "stageProposalAs", "stagePlanProposal", "chatStagedSaid",
              "proposalsHtml", "proposalText", "placeMsgHtml", "placeLeftOut", "stagePlace", "cardDecisionEntry")


def _prop(body):
    """_run with every name cut to its closing bracket (screen_helpers.cut): _fn would take the const lines after some of them."""
    if NODE is None:
        pytest.skip("node is not installed")
    code = "\n".join(cut(JS, n) for n in PROP_CONSTS + PROP_FUNCS)
    script = (PROP_HARNESS + code + "\n(async () => {\nconst out = {};\n" + body
              + "\nconsole.log(JSON.stringify(out));\n})().then(() => process.exit(0), e => { console.error(e && e.stack || e); process.exit(1); });\n")
    got = subprocess.run([NODE, "-"], input=script, capture_output=True, text=True, timeout=30, env={"PATH": "", "TZ": "UTC"})
    assert got.returncode == 0, got.stderr[-3000:]
    return json.loads(got.stdout.strip().splitlines()[-1])


def test_a_plan_chat_proposes_is_drawn_in_place_with_its_checkbox_and_the_pages_words():
    r = _prop(r"""
const pl = { key: 'task:5', task_id: 5, origin: 'task', off: new Set(), opts: {}, more: false, messages: [] };
const m = { id: 7, role: 'assistant', text: 'Sure.', proposals: [
  { op: 'plan', task_id: 5, fields: { day: '2026-12-03' }, label: '<b>Claude says</b>' },
  { op: 'plan', task_id: 5, fields: { day: null }, label: 'clear' }] };
out.html = placeMsgHtml(pl, m, true);
out.bad = placeMsgHtml(pl, { id: 8, role: 'assistant', text: '', proposals: [{ op: 'plan', task_id: 5, fields: { day: '<img src=x>' } }] }, true);
out.chat = proposalsHtml(m);
""")
    h = r["html"]
    assert '<input type="checkbox" data-pprop="task:5|7|0" checked aria-label="Stage this">' in h
    assert '<input type="checkbox" data-pprop="task:5|7|1" checked aria-label="Stage this">' in h
    assert "Task-5: planned for Thu Dec 3" in h and "Task-5: its plan cleared" in h
    assert "<b>Claude says</b>" not in h and 'data-place-stage="task:5|7"' in h and "Stage 2" in h
    assert "<img" not in r["bad"] and "&lt;img src=x&gt;" in r["bad"]
    c = r["chat"]
    assert '<input type="checkbox" data-chat-prop="7" data-i="0" checked>' in c and "planned for Thu Dec 3" in c and "its plan cleared" in c
    assert "<b>Claude says</b>" not in c and "Stage selected" in c


def test_stage_selected_stages_a_plan_under_its_plan_key_a_clear_and_says_a_refused_day():
    r = _prop(r"""
const said = [];
out.ok = stageProposal({ op: 'plan', task_id: 5, fields: { day: '2026-12-03' } }, 7, 0, said);
out.entry = staged.get('5:plan');
out.toastOk = chatStagedSaid(1, said);
out.clear = stageProposal({ op: 'plan', task_id: 6, fields: { day: null } }, 7, 1, said);
out.cleared = staged.get('6:plan');
const before = staged.size;
out.refused = ['2026-11-20', '2027-12-01', 'fri', '2026-02-31', undefined].map(d => stageProposal({ op: 'plan', task_id: 5, fields: d === undefined ? {} : { day: d } }, 7, 2, said));
out.size = staged.size - before; out.said = said.slice(); out.toasts = toasts.slice();
out.mixed = chatStagedSaid(1, [PLAN_WORD.past]);
out.none = chatStagedSaid(0, [PLAN_WORD.past, PLAN_WORD.past]);
out.nothing = chatStagedSaid(0, []);
""")
    assert r["ok"] is True and r["entry"] == {"task_id": 5, "op": "plan", "fields": {"day": "2026-12-03"}, "label": "planned for Thu Dec 3", "prop": "7-0"}
    assert r["toastOk"] == "1 proposal staged · press Apply in the tray"
    assert r["clear"] is True and r["cleared"]["fields"] == {"day": None} and r["cleared"]["label"] == "its plan cleared"
    assert r["refused"] == [False] * 5 and r["size"] == 0 and r["toasts"] == []
    assert r["said"] == [plans.PAST, plans.FAR, "A plan needs a date.", "A plan needs a date.", "A plan needs a date."]
    assert r["mixed"] == "1 proposal staged · press Apply in the tray · " + plans.PAST
    assert r["none"] == "Nothing staged · " + plans.PAST and r["nothing"] == "Nothing selected"
    wire = _fn("wire")
    assert "stageProposal(m.proposals[+ck.dataset.i], mid, +ck.dataset.i, said)" in wire and "toast(chatStagedSaid(n, said))" in wire


def test_a_plan_for_a_task_the_page_does_not_hold_is_staged_as_a_set_for_one_is():
    r = _prop(r"""
out.plan = stageProposal({ op: 'plan', task_id: 99, fields: { day: '2026-12-03' } }, 7, 0, []);
out.set = stageProposal({ op: 'set', task_id: 99, fields: { due: '2026-12-03' } }, 7, 1, []);
out.keys = [...staged.keys()];
""")
    assert r["plan"] is True and r["set"] is True and r["keys"] == ["99:plan", "99:c7-1"]


def test_stage_place_says_a_refused_plan_after_its_count():
    r = _prop(r"""
const pl = { key: 'task:5', task_id: 5, origin: 'task', off: new Set(), opts: {}, more: false, messages: [] };
pl.messages.push({ id: 7, role: 'assistant', text: '', proposals: [{ op: 'plan', task_id: 5, fields: { day: '2026-11-20' } }, { op: 'set', task_id: 5, fields: { effort: 'S' } }] });
places.set(pl.key, pl);
stagePlace(pl, 7, false); out.mixed = toasts.pop(); out.keys = [...staged.keys()];
const p2 = { key: 'today', task_id: null, origin: 'today', off: new Set(), opts: {}, more: false, messages: [{ id: 9, role: 'assistant', text: '', proposals: [{ op: 'plan', task_id: 5, fields: { day: '2026-11-20' } }] }] };
places.set(p2.key, p2);
stagePlace(p2, 9, false); out.only = toasts.pop();
""")
    assert r["mixed"] == "1 staged · press Apply in the tray · " + plans.PAST and r["keys"] == ["5:c7-1"]
    assert r["only"] == "Nothing staged · " + plans.PAST
