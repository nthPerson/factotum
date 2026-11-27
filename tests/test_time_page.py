"""Stats, stage 1a, Task 6: the page's part of the record. After an Apply off Review that closed a task as done, the toast may
ask how long it took (six answers, Not sure, Skip), in the Apply's own toast or, when that toast offers "Say how it went", in
the next one; an answer saves at once with its own Undo; Working on it on an open task; History and the Log say the records in
words; Settings → Stats has the one switch.

The page's functions are cut out of factotum/web/app.js by name and run in node on its stdin, with the routes, the timers and
the toast's element stubbed (a small fake that reads the attributes of the HTML it was given)."""
import json
import re
import subprocess

import pytest

from factotum import definitions as D
from test_aloud_page import JS, NODE, _fn

BAD = "<img src=x onerror=alert(1)> &quot; ' \" $&"
FORBIDDEN = {"worked", "logged", "spent", "weekend", "blocked", "dependency"}


def _const(name):
    m = re.search(rf"\n  const {name} = .*", JS)
    assert m, name
    return m.group(0)


CONSTS = ("TIME_WORD", "TIME_KEYS", "DROP_WORD", "OUTCOME_MAX", "monDay", "tref", "linkTasks", "STATS_WORD", "stv", "TAG_WORD", "tgs")      # STATS_WORD and stv: stats 1s's Canvas read in Settings → Stats; TAG_WORD: 1b's switch beside it; tgs: 1b's tags section
FUNCS = ("applyAll", "toast", "toastEnd", "timeDue", "timeAsk", "timeShow", "timeLineHtml", "timeWire", "timeAnswer", "startMark",
         "startBtnHtml", "askOutcome", "outcomeHtml", "closeAsk", "saveOutcome", "fieldSaid", "timeSaid", "batchLine", "historyWords",
         "statsSettingsHtml", "statsCanvasLine", "statsFill", "tagsSettingsHtml", "tagsState")

HARNESS = r"""
const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
// timers on a clock of our own
let clock = 0, timers = [], tid = 0;
const setTimeout = (fn, ms) => { const id = ++tid; timers.push({ id, at: clock + (ms || 0), fn }); return id; };
const clearTimeout = id => { timers = timers.filter(t => t.id !== id); };
const settle = async () => { for (let i = 0; i < 6; i++) await new Promise(r => setImmediate(r)); };
async function advance(ms) {
  const end = clock + ms;
  for (;;) { timers.sort((a, b) => a.at - b.at); const t = timers[0]; if (!t || t.at > end) break; timers.shift(); clock = t.at; t.fn(); await settle(); }
  clock = end;
}
// the toast's element: its HTML, its classes, and its buttons as stubs read from the HTML
const draws = [];
function attrsOf(s) { const a = {}; for (const m of s.matchAll(/([\w-]+)(?:="([^"]*)")?/g)) a[m[1]] = m[2] === undefined ? '' : m[2]; return a; }
const camel = k => k.replace(/-(\w)/g, (_, c) => c.toUpperCase());
function matches(a, sel) {
  return sel.split(',').map(x => x.trim()).some(one => {
    let m = /^#([\w-]+)$/.exec(one); if (m) return a.id === m[1];
    m = /^\[([\w-]+)(?:="([^"]*)")?\]$/.exec(one); if (m) return m[1] in a && (m[2] === undefined || a[m[1]] === m[2]);
    return false;
  });
}
const el = {
  _html: '', stubs: new Map(), classes: new Set(), onkeydown: null,
  get innerHTML() { return this._html; }, set innerHTML(v) { this._html = v; this.stubs = new Map(); if (v) draws.push(v); },
  insertAdjacentHTML(pos, h) { this._html += h; draws.push(this._html); },
  classList: { add: (...c) => c.forEach(x => el.classes.add(x)), remove: (...c) => c.forEach(x => el.classes.delete(x)), contains: c => el.classes.has(c) },
  querySelectorAll(sel) {
    const out = []; let i = 0;
    for (const m of this._html.matchAll(/<(\w+)([^>]*)>/g)) {
      const key = i++ + m[0], a = attrsOf(m[2]);
      if (!matches(a, sel)) continue;
      if (!this.stubs.has(key)) { const ds = {}; for (const k of Object.keys(a)) if (k.startsWith('data-')) ds[camel(k.slice(5))] = a[k]; this.stubs.set(key, { attrs: a, dataset: ds, disabled: false, onclick: null, value: '', focus() {}, oninput: null, onkeydown: null }); }
      out.push(this.stubs.get(key));
    }
    return out;
  },
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; },
};
const document = { getElementById: id => id === 'toast' ? el : el.querySelector('#' + id), querySelectorAll: sel => el.querySelectorAll(sel.replace(/#toast \.acts /g, '')) };
const shown = () => el.classes.has('on') ? el._html : '';
const press = sel => { const b = el.querySelector(sel); if (!b) throw new Error('no ' + sel + ' in ' + el._html); return b.onclick(); };
// the routes
const calls = [];
let answer = (path, body) => ({});
const api = async (path, opts) => { const body = opts && opts.body ? JSON.parse(opts.body) : null; calls.push([path, body]); return answer(path, body); };
const asks = () => calls.filter(c => c[0] === '/api/stats/time/ask');
// the page around them
let ui = { tab: 'today', sel: new Set(), trayOpen: false, trayOff: new Set() };
let lastBatch = null, logData = {}, asking = null;
const draft = { outcome: '', sg: {} };
const staged = new Map(), appliedProps = new Map(), cardMade = new Map(), sayable = new Map(), detailCache = new Map();
const tray = { busy: Promise.resolve() };
let hangs = false, applyRes = null, renders = 0, loads = 0, undone = [];
const hangsOn = t => hangs, sayInfo = t => ({ id: t.id, name: t.name, frees: [6], goal: null });
const byId = id => ({ id, name: 'Task ' + id, rel: {} }), nameOf = id => ({ name: 'Task ' + id });
const trayApply = async () => applyRes;
const persistApplied = () => {}, reviewStale = () => {}, reloadPlacesWith = () => {}, watchRipple = () => {}, goTask = () => {};
const passReread = async () => {}, render = () => { renders++; }, load = async () => { loads++; };
const undoBatch = async id => { undone.push(id); return { undone: true }; }, undoSaid = () => 'Undone';
const fmtWhen = s => s;
function stageDone(id) { staged.set(id, { task_id: id, op: 'done', fields: {}, label: 'done' }); }
const APPLIED = (extra) => Object.assign({ batch_id: 40, applied: 1, skipped: [], created: [], gone: [], cards: [], finished: false }, extra || {});
"""


def _run(body):
    if NODE is None:
        pytest.skip("node is not installed")
    code = "\n".join(_const(c) for c in CONSTS) + "\n" + "\n".join(_fn(f) for f in FUNCS)
    script = (HARNESS + code + "\n(async () => {\nconst out = {};\n" + body
              + "\nconsole.log(JSON.stringify(out));\n})().then(() => process.exit(0), e => { console.error(e && e.stack || e); process.exit(1); });\n")
    got = subprocess.run([NODE, "-"], input=script, capture_output=True, text=True, timeout=30)
    assert got.returncode == 0, got.stderr[-3000:]
    return json.loads(got.stdout.strip().splitlines()[-1])


TASK = "answer = (p, b) => p === '/api/stats/time/ask' ? { task: { id: 5, name: 'Write the report' } } : p === '/api/tasks/5/time' ? { batch_id: 77, applied: 1, bucket: b.bucket } : p === '/api/batches/apply' ? { applied: 1, batch_id: 50, skipped: [] } : {};"


def test_the_line_is_drawn_with_seven_answers_and_skip():
    r = _run(f"out.h = timeLineHtml({{ id: 5, name: {json.dumps(BAD)} }}, TIME_WORD);")
    h = r["h"]
    assert re.findall(r'data-time="(\w+)"', h) == list(D.TIME_BUCKETS) + ["unsure"]
    assert h.index("data-time-skip") > h.index('data-time="unsure"')
    assert "About how much of your own time did Task-5 take?" in h and ">Skip<" in h and ">Not sure<" in h
    assert "<img" not in h and "&lt;img src=x onerror=alert(1)&gt;" in h


def test_an_apply_on_review_asks_nothing():
    r = _run(TASK + r"""
const go = async (tab, op, res) => { calls.length = 0; ui.tab = tab; staged.clear(); staged.set(5, { task_id: 5, op, fields: {}, label: op }); applyRes = res; await applyAll(); await settle(); return asks().length; };
out.review = await go('review', 'done', APPLIED());
out.drop = await go('today', 'drop', APPLIED());
out.skipped = await go('today', 'done', APPLIED({ applied: 0, skipped: [{ task_id: 5, why: 'no' }] }));
out.today = await go('today', 'done', APPLIED());
""")
    assert r == {"review": 0, "drop": 0, "skipped": 0, "today": 1}


def test_the_line_comes_after_the_outcome_question_never_with_it():
    r = _run(TASK + r"""
hangs = true;
const begin = async () => { calls.length = 0; draws.length = 0; staged.clear(); stageDone(5); applyRes = APPLIED(); await applyAll(); await settle(); };
const lines = () => draws.filter(d => d.includes('data-time=')).length;
// after the question is closed with Nothing to add
await begin();
out.first = { say: shown().includes('data-say="5"'), line: shown().includes('data-time'), asks: asks().length };
await press('[data-say="5"]'); await press('[data-say-skip]'); await settle();
out.closed = { asks: asks().length, line: shown().includes('data-time="hour"'), lines: lines() };
await advance(30000);
out.closedLater = lines();
// after an outcome is saved: the line waits for the end of "Saved"
await begin();
await press('[data-say="5"]'); draft.outcome = 'went fine'; await press('[data-say-save]'); await settle();
out.saved = { toast: shown(), asks: asks().length, line: lines() };
await advance(8000);
out.afterSaved = { line: shown().includes('data-time'), lines: lines() };
out.outcomeCalls = calls.filter(c => c[0] !== '/api/stats/time/ask');
// after the plain toast runs out
await advance(30000); await begin();
await advance(19999);
out.before = lines();
await advance(1);
out.ranOut = { line: shown().includes('data-time'), lines: lines(), asks: asks().length };
""")
    assert r["first"] == {"say": True, "line": False, "asks": 0}
    assert r["closed"] == {"asks": 1, "line": True, "lines": 1} and r["closedLater"] == 1
    assert r["saved"]["toast"].startswith("Saved") and r["saved"]["asks"] == 0 and r["saved"]["line"] == 0
    assert r["afterSaved"] == {"line": True, "lines": 1}
    assert r["outcomeCalls"] == [["/api/batches/apply", {"source": "ui", "changes": [{"task_id": 5, "op": "set", "fields": {"outcome": "went fine"}}]}]]
    assert r["before"] == 0 and r["ranOut"] == {"line": True, "lines": 1, "asks": 1}


def test_a_press_saves_at_once_with_undo():
    r = _run(TASK + r"""
stageDone(5); applyRes = APPLIED(); await applyAll(); await settle();
out.inApply = shown().startsWith('1 change applied') && shown().includes('id="undo"') && shown().includes('data-time="few_hours"');
calls.length = 0;
await press('[data-time="few_hours"]'); await settle();
out.calls = calls; out.toast = shown(); out.lastBatch = lastBatch;
await press('#undo'); await settle();
out.undone = undone;
""")
    assert r["inApply"] is True
    assert r["calls"] == [["/api/tasks/5/time", {"bucket": "few_hours", "how": "close"}]]
    assert r["toast"].startswith("Saved") and 'id="undo"' in r["toast"] and "data-time" not in r["toast"]
    assert r["lastBatch"] == 40 and r["undone"] == [77]


def test_skip_and_running_out_send_nothing():
    r = _run(TASK + r"""
stageDone(5); applyRes = APPLIED(); await applyAll(); await settle();
calls.length = 0;
await press('[data-time-skip]'); await settle();
out.skip = { calls: calls.length, on: el.classes.has('on') };
staged.clear(); stageDone(5); await applyAll(); await settle(); calls.length = 0;
await advance(20000);
out.ranOut = { calls: calls.length, on: el.classes.has('on') };
""")
    assert r == {"skip": {"calls": 0, "on": False}, "ranOut": {"calls": 0, "on": False}}


def test_a_refused_answer_says_so_and_offers_nothing_more():
    r = _run(TASK + r"""
const a0 = answer;
answer = (p, b) => { if (p === '/api/tasks/5/time') { const e = new Error('409'); e.status = 409; e.detail = 'Only a finished task takes a time answer.'; throw e; } return a0(p, b); };
stageDone(5); applyRes = APPLIED(); await applyAll(); await settle();
calls.length = 0; draws.length = 0;
await press('[data-time="day"]'); await settle();
out.toast = shown();
await advance(60000);
out.calls = calls.length; out.lines = draws.filter(d => d.includes('data-time=')).length;
""")
    assert r["toast"] == "Not saved: Task-5 is not finished any more."
    assert r["calls"] == 1 and r["lines"] == 0


def test_working_on_it_is_not_an_act_button():
    r = _run(r"""
out.plain = startBtnHtml({ id: 5, status: 'open' }, undefined, TIME_WORD);
const at = '2026-11-20T10:00:00+00:00';
out.since = startBtnHtml({ id: 5, status: 'open' }, { time: { started_at: at } }, TIME_WORD);
out.sinceDay = 'Working on it since ' + monDay(at);
out.closed = startBtnHtml({ id: 5, status: 'done' }, undefined, TIME_WORD);
answer = p => p === '/api/tasks/5/start' ? { batch_id: 81, at, already: false } : {};
detailCache.set(5, { id: 5 });
await startMark(5); await settle();
out.calls = calls.slice(); out.toast = shown(); out.cached = detailCache.get(5).time;
answer = p => ({ batch_id: null, at, already: true });
await startMark(5); await settle();
out.again = shown();
""")
    assert 'data-start="5"' in r["plain"] and "data-act" not in r["plain"] and ">Working on it<" in r["plain"] and "disabled" not in r["plain"]
    assert "disabled" in r["since"] and r["sinceDay"] in r["since"]
    assert r["closed"] == ""
    assert r["calls"] == [["/api/tasks/5/start", {}]]
    assert r["toast"].startswith("Marked as being worked on") and 'id="undo"' in r["toast"]
    assert r["cached"] == {"started_at": "2026-11-20T10:00:00+00:00"}
    assert r["again"] == r["sinceDay"]
    assert "${startBtnHtml(x, detailCache.get(x.id), TIME_WORD)}" in _fn("actionsHtml")
    assert "panel.querySelectorAll('[data-start]').forEach(b => b.addEventListener('click', () => startMark(+b.dataset.start)));" in _fn("wire")


def test_the_log_and_history_say_it_in_words():
    r = _run(r"""
const shapes = [
  { field: 'time', old: { kind: 'took', bucket: 'day', how: 'close' }, new: { kind: 'took', bucket: 'few_hours', how: 'close' } },
  { field: 'time', old: null, new: { kind: 'took', bucket: 'unsure', how: 'close' } },
  { field: 'time', old: null, new: { kind: 'start', at: '2026-11-20T10:00:00+00:00' } },
  { field: 'answer', old: null, new: { kind: 'dropped', answer: 'no_time' } },
];
out.said = shapes.map(c => fieldSaid(Object.assign({ task_id: 5 }, c)));
out.lines = shapes.map(c => batchLine({ source: 'ui', cause: null, changes: [Object.assign({ task_id: 5 }, c)] }));
out.history = [historyWords({ field: 'time', old: null, new: { kind: 'took', bucket: 'few_hours', how: 'close' } }, 5), historyWords(shapes[2], 5)];
""")
    assert r["said"] == ["your time: a few hours (was about a day)", "your time: not sure", "started working on it", "why it went: no time for it"]
    assert r["lines"] == ["Task-5 " + s for s in r["said"]]
    assert r["history"] == ["Your time: a few hours.", "Started working on it."]
    for t in r["said"] + r["lines"] + r["history"]:
        assert "{" not in t and '"kind"' not in t
        assert not (FORBIDDEN & set(re.findall(r"[a-z']+", t.lower()))), t
    names = re.search(r"const RUN_NAMES = \{(.*?)\};", JS, re.S).group(1)
    assert "'stats_snapshot': 'snapshot'" in names and "'followups': 'follow-up questions'" in names


def test_the_words_are_the_servers():
    r = _run("out.w = TIME_WORD; out.keys = TIME_KEYS; out.drop = DROP_WORD;")
    w = r["w"]
    assert r["keys"] == list(D.TIME_BUCKETS) + [D.TIME_UNSURE]
    assert {k: w[k].casefold() for k in r["keys"]} == {k: v.casefold() for k, v in D.TIME_LABELS.items()}
    assert r["drop"] == D.DROP_LABELS
    for k, text in w.items():
        # "Marked as being worked on" is the brief's own word for the start mark, as the server's start route says it
        # (Task 4: "Only an open task is marked as being worked on."); the list is about time worked, never a task being worked on.
        low = text.lower().replace("being worked on", "")
        assert not (FORBIDDEN & set(re.findall(r"[a-z']+", low))), (k, text)
        assert "day off" not in low and "working week" not in low, (k, text)


def test_settings_has_the_switch():
    r = _run(r"""
out.on = statsSettingsHtml({ effective: { 'stats.time.ask': true } }, TIME_WORD);
out.off = statsSettingsHtml({ effective: { 'stats.time.ask': false } }, TIME_WORD);
""")
    assert 'data-key="stats.time.ask"' in r["on"] and "checked" in r["on"] and "checked" not in r["off"]
    assert r["on"].startswith("<h3>Stats</h3>") and "Ask how long finished tasks took" in r["on"]
    rs = _fn("renderSettings")
    assert rs.index("${handoffSettingsHtml(settings, hoff.checks, HANDOFF_WORD)}") < rs.index("${statsSettingsHtml(settings, TIME_WORD)}") < rs.index("<h3>Connections</h3>")
    assert "['passkeys', HANDOFF_WORD.passkeys, HANDOFF_WORD.passkeys], ['stats', 'Stats', 'Stats'], ['connections'," in JS


def test_no_line_after_an_apply_on_review_or_an_undo_of_the_apply():
    r = _run(TASK + r"""
hangs = true;
// a line waiting behind "Say how it went", then an Apply on Review: nothing is asked
stageDone(5); applyRes = APPLIED(); await applyAll(); await settle();
ui.tab = 'review'; staged.clear(); stageDone(6); applyRes = APPLIED({ batch_id: 41 }); await applyAll(); await settle();
await advance(60000);
out.review = asks().length;
// a line waiting, then the Apply's own Undo: nothing is asked for the batch undone
ui.tab = 'today'; staged.clear(); stageDone(5); applyRes = APPLIED({ batch_id: 42 }); await applyAll(); await settle();
await press('#undo'); await settle();
await advance(60000);
out.undo = { asks: asks().length, undone: undone };
""")
    assert r == {"review": 0, "undo": {"asks": 0, "undone": [42]}}
