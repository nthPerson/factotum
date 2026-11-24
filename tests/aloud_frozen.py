"""Review aloud's page frozen as it was deployed at 8fb301c (the assistant, stage 2B, Task 5), and the node runner the
differential (`tests/test_aloud_page_parity.py`) holds today's page to it with.

Two frozen files, each cut from `git show 8fb301c:factotum/web/app.js` by a rule written down here and checked against git:

- `tests/js/aloud_8fb301c.js`, the controller: `cut_controller` is `tests/test_aloud_page.py::_controller`'s rule on a given
  source (the line `const aloud = …`, every one-line `const ALOUD_…`, `SILENT_WAV`, `RV_SETTLE_MS`, `RV_FREE` and `rvSettles`,
  then every top-level `aloud…` function, each from its `function` line to the next top-level `function`, `async function`,
  `window.` or `// ` line).
- `tests/js/aloud_outside_8fb301c.js`, the glue: every place OUTSIDE the controller that calls an `aloud…` function or reads
  `aloud.`, found with a real parse (node's own acorn) and cut by `cut_outside` as `OUTSIDE` says, fragment by fragment.

Neither is ever edited: they are the only record of what a Review aloud session did on the page at 8fb301c.

`run_batch` runs several programs (a controller, its glue, a script) side by side in ONE node process, each in a closure of
its own with its own stubs, its own clock and its own records: the differential's two sides and the planted drifts of one
script cost one process. Each script calls `snap(label)` after each of its steps, which records what changed since the last
one (see `RECORD`); `diff_traces` compares two runs step by step and names every difference."""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

JS_DIR = Path(__file__).parent / "js"
FROZEN_ALOUD = JS_DIR / "aloud_8fb301c.js"
FROZEN_OUTSIDE = JS_DIR / "aloud_outside_8fb301c.js"
FROZEN_COMMIT = "8fb301c"
FROZEN_SOURCE = "factotum/web/app.js"
NODE = shutil.which("node")


# ---------- the controller ----------

def _fn(src: str, name: str) -> str:
    """`tests/test_aloud_page.py::_fn` on `src`: one top-level function, to the next top-level function, `window.` or comment."""
    m = re.search(rf"\n  (async )?function {name}\(", src)
    assert m, name
    i = m.start() + 1
    ends = [x for x in (src.find("\n  function ", i + 1), src.find("\n  async function ", i + 1), src.find("\n  window.", i + 1),
                        src.find("\n  // ", i + 1)) if x > 0]
    return src[i:min(ends)]


def cut_controller(src: str) -> str:
    """`tests/test_aloud_page.py::_controller` on `src`: `const aloud`, the ALOUD_* constants (and the four the settle guard
    needs) in the page's order, then every top-level `aloud…` function by name."""
    consts = [m.group(0) for m in re.finditer(r"\n  const (?:aloud|ALOUD_\w+|SILENT_WAV|RV_SETTLE_MS|RV_FREE|rvSettles) = .*", src)]
    assert any(c.startswith("\n  const aloud = ") for c in consts), "const aloud"
    names = sorted(set(re.findall(r"\n  (?:async )?function (aloud\w*)\(", src)))
    return "\n".join(consts) + "\n" + "\n".join(_fn(src, n) for n in names)


def _frozen(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    assert text.endswith("\n")
    return text.split("\n\n", 1)[1][:-1]


def frozen_controller() -> str:
    """The frozen controller's code: everything after its header (the comment lines before the first blank line), less the
    one newline the file ends with."""
    return _frozen(FROZEN_ALOUD)


def functions_of(controller_js: str) -> list[str]:
    """The `aloud…` functions a cut controller declares, by name."""
    return sorted(set(re.findall(r"\n  (?:async )?function (aloud\w*)\(", "\n" + controller_js)))


# ---------- a real parse of the page (node's own acorn) ----------

PARSE_JS = r"""
const acorn = require('internal/deps/acorn/acorn/dist/acorn');
const src = require('fs').readFileSync(0, 'utf8');
const ast = acorn.parse(src, { ecmaVersion: 'latest', sourceType: 'script', locations: true });
let body = null;
for (const st of ast.body) {
  const e = st.type === 'ExpressionStatement' && st.expression, c = e && e.type === 'CallExpression' ? e.callee : null;
  if (c && /FunctionExpression$/.test(c.type) && c.body.type === 'BlockStatement') { body = c.body.body; break; }
}
if (!body) throw new Error('no IIFE');
const tops = body.map((s, i) => ({ i, type: s.type, l0: s.loc.start.line, l1: s.loc.end.line,
  names: s.type === 'FunctionDeclaration' ? [s.id.name] : s.type === 'VariableDeclaration' ? s.declarations.filter(d => d.id.type === 'Identifier').map(d => d.id.name) : [] }));
function walk(node, anc, visit) {
  visit(node, anc);
  anc.push(node);
  for (const k of Object.keys(node)) {
    if (k === 'loc') continue;
    const v = node[k];
    if (Array.isArray(v)) { for (const x of v) if (x && typeof x.type === 'string') walk(x, anc, visit); }
    else if (v && typeof v.type === 'string') walk(v, anc, visit);
  }
  anc.pop();
}
// An identifier that names something (not a property after a dot, not an object literal's key).
const isRef = (n, p) => n.type === 'Identifier' && !(p && p.type === 'MemberExpression' && p.property === n && !p.computed)
  && !(p && p.type === 'Property' && p.key === n && !p.computed && !p.shorthand) && !(p && p.type === 'MethodDefinition' && p.key === n);
const prop = m => m.computed ? (m.property.type === 'Literal' ? String(m.property.value) : '[computed]') : m.property.name;
const refs = [], fns = {}, token = [];
body.forEach((s, i) => {
  const fn = s.type === 'FunctionDeclaration' && /^aloud/.test(s.id.name) ? s.id.name : null;
  const scan = fn ? (fns[fn] = { ui: [], rp: [], token: [], aloud_bare: [] }) : null;
  walk(s, [], (n, anc) => {
    const p = anc[anc.length - 1];
    if (isRef(n, p) && /^(aloud|ALOUD_)/.test(n.name) && !(p && p.type === 'FunctionDeclaration' && p.id === n))
      refs.push({ name: n.name, line: n.loc.start.line, top: i });
    if (n.type === 'Identifier' && n.name === 'pageToken' || n.type === 'MemberExpression' && prop(n) === 'pageToken' || n.type === 'Property' && !n.computed && n.key.name === 'pageToken')
      if (n.type !== 'Identifier' || isRef(n, p)) token.push({ top: i, fn, line: n.loc.start.line, kind: n.type });
    if (!scan) return;
    if (n.type === 'MemberExpression' && n.object.type === 'Identifier' && (n.object.name === 'ui' || n.object.name === 'rp'))
      scan[n.object.name].push({ line: n.loc.start.line, what: prop(n) });
    if (isRef(n, p) && (n.name === 'ui' || n.name === 'rp') && !(p && p.type === 'MemberExpression' && p.object === n))
      scan[n.name].push({ line: n.loc.start.line, what: '<bare>' });
    if (isRef(n, p) && n.name === 'aloud' && !(p && p.type === 'MemberExpression' && p.object === n))
      scan.aloud_bare.push(n.loc.start.line);
    if (n.type === 'MemberExpression' && prop(n) === 'pageToken') {
      let how = 'other';
      if (p.type === 'AssignmentExpression' && p.left === n && p.operator === '=') how = 'write';
      else if (p.type === 'BinaryExpression' && /^[!=]==?$/.test(p.operator) && [p.left, p.right].some(x => x !== n && x.type === 'Literal' && x.value === null)) how = 'null-test';
      else {
        // {…, page_token: aloud.pageToken} as JSON.stringify's argument, that string the body of api('/api/assistant/…')
        const a = anc.slice().reverse(), q = a[0], o = a[1], st = a[2], bp = a[3], bo = a[4], call = a[5];
        if (q && q.type === 'Property' && q.value === n && o && o.type === 'ObjectExpression' && st && st.type === 'CallExpression'
            && st.callee.type === 'MemberExpression' && st.callee.object.name === 'JSON' && prop(st.callee) === 'stringify'
            && bp && bp.type === 'Property' && bp.key.name === 'body' && bo && bo.type === 'ObjectExpression'
            && call && call.type === 'CallExpression' && call.callee.name === 'api' && call.arguments[0] && call.arguments[0].type === 'Literal'
            && /^\/api\/assistant\/(focus|heard)$/.test(call.arguments[0].value)) how = 'sent:' + call.arguments[0].value;
      }
      scan.token.push({ line: n.loc.start.line, how });
    }
  });
});
process.stdout.write(JSON.stringify({ tops, refs, fns, token }));
"""

_PARSED: dict[str, dict] = {}


def parse_page(src: str) -> dict:
    """The page's top-level statements (the IIFE's body: type, names, first and last line), every reference to an `aloud…` or
    `ALOUD_…` name (with its line and statement), and, per top-level `aloud…` function, its reads of `ui.` / `rp.` (or a bare
    `ui` / `rp`), its bare `aloud`, and every `pageToken` with how it is used. Cached by the source's hash."""
    if NODE is None:
        pytest.skip("node is not installed")
    key = hashlib.sha256(src.encode("utf-8")).hexdigest()
    if key not in _PARSED:
        got = subprocess.run([NODE, "--expose-internals", "-e", PARSE_JS], input=src, capture_output=True, text=True, timeout=60)
        assert got.returncode == 0, "node's own acorn could not parse the page: " + got.stderr[-1500:]
        _PARSED[key] = json.loads(got.stdout)
    return _PARSED[key]


# ---------- the glue: what lies outside the controller ----------

# Each fragment of the page outside the controller that names an `aloud…` function, an `ALOUD_` constant or `aloud.`:
# (name, kind). "whole": the top-level function of that name, from its first line to its last, renamed `glue_<name>` (and so
# is every call of it inside the glue). "lines": the lines of that top-level function that hold such a reference, each line
# whole, in order, inside `function glue_<name>(<PARAMS>) { … }`. "top": every top-level statement of the page that is not
# a function and not one of the controller's own constants and holds such a reference, whole, in order, inside
# `function glue_listeners() { … }`. Run in the harness: render (pageRender), renderReview, wire, signedOut, typingNow,
# followTick, followCheck, navHtml, the listeners. Frozen only (they draw or save Settings, or reload the page; no session):
# onReturn, loadSettings, renderSettings, saveSettings.
OUTSIDE = (("typingNow", "whole"), ("onReturn", "whole"), ("signedOut", "whole"), ("render", "lines"), ("followTick", "whole"),
           ("followCheck", "whole"), ("renderReview", "lines"), ("navHtml", "whole"), ("loadSettings", "whole"),
           ("renderSettings", "whole"), ("wire", "lines"), ("saveSettings", "lines"), ("listeners", "top"))
# Fragments a later task adds (a function 8fb301c's page does not have): cut from today's page only, never from 8fb301c's, so the
# frozen glue stays as it is and has nothing to compare them with (say so in that task's plan). Empty today.
OUTSIDE_SINCE: tuple = ()
PARAMS = {"wire": "panel", "saveSettings": "snap"}
CONTROLLER_CONST = re.compile(r"^(aloud|ALOUD_\w+|SILENT_WAV|RV_SETTLE_MS|RV_FREE|rvSettles)$")


def _top(parsed: dict, name: str) -> dict:
    found = [t for t in parsed["tops"] if t["type"] == "FunctionDeclaration" and t["names"] == [name]]
    assert len(found) == 1, f"{name}: {len(found)} top-level functions"
    return found[0]


def outside_spans(src: str, since: bool = True) -> list[tuple[str, int, int, list[int]]]:
    """(fragment, first line, last line, the lines taken) of every fragment of `OUTSIDE` (and `OUTSIDE_SINCE`, with `since`) in
    `src`, in the page's order."""
    p = parse_page(src)
    by_line = {}
    for r in p["refs"]:
        by_line.setdefault(r["top"], set()).add(r["line"])
    out = []
    for name, kind in OUTSIDE + (OUTSIDE_SINCE if since else ()):
        if kind == "top":
            for t in p["tops"]:
                if t["type"] == "FunctionDeclaration" or t["i"] not in by_line:
                    continue
                if t["type"] == "VariableDeclaration" and all(CONTROLLER_CONST.match(n) for n in t["names"]):
                    continue
                out.append(("listeners", t["l0"], t["l1"], list(range(t["l0"], t["l1"] + 1))))
            continue
        t = _top(p, name)
        lines = list(range(t["l0"], t["l1"] + 1)) if kind == "whole" else sorted(by_line.get(t["i"], ()))
        assert lines, f"{name}: no reference to the controller"
        out.append((name, t["l0"], t["l1"], lines))
    return sorted(out, key=lambda x: x[1])


def cut_outside(src: str, since: bool = True) -> str:
    """The glue of `src` as `OUTSIDE` says (and `OUTSIDE_SINCE`, with `since`: never for 8fb301c's page), runnable beside a
    controller: each fragment under one `// ` line naming it."""
    lines = src.split("\n")
    frags = OUTSIDE + (OUTSIDE_SINCE if since else ())
    renamed = [n for n, k in frags if k == "whole"]
    chunks, tops = [], []
    for name, l0, l1, taken in outside_spans(src, since):
        text = "\n".join(lines[n - 1] for n in taken)
        if name == "listeners":
            tops.append(text)
            continue
        kind = dict(frags)[name]
        if kind == "lines":
            text = f"  function glue_{name}({PARAMS.get(name, '')}) {{\n{text}\n  }}"
        chunks.append(f"  // {name} ({kind})\n{text}")
    chunks.append("  // the page's top-level statements (top)\n  function glue_listeners() {\n" + "\n".join(tops) + "\n  }")
    out = "\n".join(chunks)
    return re.sub(r"\b(" + "|".join(renamed) + r")\b", r"glue_\1", out)


def frozen_outside() -> str:
    return _frozen(FROZEN_OUTSIDE)


# ---------- the runner ----------

# Before the stubs: a clock of the run's own (performance.now and Date.now advance only when a timer of this run fires, to
# that timer's due time), every timer's delay recorded, the console recorded. Deterministic: a say's `after_ms` is a number
# the differential compares.
CLOCK = r"""
let vnow = 1000;
const performance = { now: () => vnow };
const Date = class extends globalThis.Date { static now() { return 1800000000000 + vnow; } };
const timerLog = [];
const setTimeout = (f, ms, ...a) => { const d = Math.max(0, Number(ms) || 0); timerLog.push(d); const due = vnow + d;
  return globalThis.setTimeout(() => { if (vnow < due) vnow = due; f(...a); }, d); };
const consoleLines = [];
const console = {};
for (const k of ['log', 'info', 'warn', 'error', 'debug']) console[k] = (...a) => { consoleLines.push([k, a.map(x => { try { return typeof x === 'string' ? x : JSON.stringify(x); } catch (_) { return String(x); } }).join(' ')]); };
"""

# The stubs' render and signedOut are the page's: render runs `pageRender` (render's own aloud lines, renderReview's line,
# wire's lines, as the glue cut them), signedOut the glue's signedOut.
STUB_EDITS = ((", render = () => { renders.push(1); aloudBar(); },", ", render = () => { renders.push(1); pageRender(); },"),
              ("const signedOut = () => { signed++; };", "const signedOut = () => { signed++; glue_signedOut(); };"))

# After the stubs and the blocks: the page around the controller, as the glue reads it (stand-ins recorded), and `snap`.
HARNESS = r"""
let pressing = false, phoneOn = false;
const PHONE = () => phoneOn;
const listeners = [];
const listen = t => (type, f) => { listeners.push({ t, type, f }); };
document.addEventListener = listen('document'); window.addEventListener = listen('window'); bar.addEventListener = listen('aloud');
typedBox.addEventListener = listen('aloud-type'); typedForm.addEventListener = listen('aloud-typed');
typedBox.matches = () => false; typedBox.closest = () => null;
const fire = (t, type, e) => { let n = 0; for (const l of listeners.slice()) if (l.t === t && l.type === type) { n++; l.f(e); } return n; };
// A key dispatched on the body (Next by media key) reaches the page's own capture listener, then Review's key handler.
document.body.dispatchEvent = e => { e.target = document.body; keydowns.push(e.key); fire('document', 'keydown', e); if (reviewKeys) reviewKeys(e); return true; };
const bodyClasses = new Set();
document.body.classList = { toggle(c, on) { if (on === undefined ? !bodyClasses.has(c) : on) bodyClasses.add(c); else bodyClasses.delete(c); },
  add(c) { bodyClasses.add(c); }, remove(c) { bodyClasses.delete(c); }, contains: c => bodyClasses.has(c) };
const histLog = [];
const history = { state: null, pushState(...a) { histLog.push(['push', ser(a)]); }, replaceState(...a) { histLog.push(['replace', ser(a)]); } };
const location = { pathname: '/review', reload() { histLog.push(['reload']); } };
const wakeLog = [];
navigator.permissions = { query: async d => ({ state: 'prompt', onchange: null }) };      // what the device says of the microphone before a tap
navigator.wakeLock = { request: async t => { wakeLog.push('request:' + t); return { release: async () => { wakeLog.push('release'); } }; } };
const scrolls = []; window.scrollTo = (...a) => scrolls.push(a);
const startBtn = { onclick: null };
const panelStub = { querySelectorAll: sel => sel === '[data-aloud="start"]' ? [startBtn] : [] };
const syncBadge = () => {}, followPass = () => {}, spokenApply = () => false, reviewStale = () => {}, showCount = () => {}, movedWhere = b => String(b || '');
const staged = new Map(), spokenLineHtml = () => '', listHtml = () => '', tray = { rev: 0 };
const appEl = { children: [] }, signinEl = { focus() {} }, updateEl = { hidden: true };
const gidH = document.getElementById; document.getElementById = id => id === 'signin' ? signinEl : id === 'update' ? updateEl : id === 'panel' ? panelStub : gidH(id);
document.querySelector = s => s === '.app' ? appEl : null;
const drawn = () => false, rvNoteNow = () => '', edTyped = () => false, isDraftBox = () => true, chat = { busy: false };
Object.assign(draft, { cmd: '', ask: '', pick: '', outcome: '', askToday: '', askSearch: '', askSg: '', newLine: '', newName: '', askTask: '', findQ: '', picks: {}, edit: {}, step: {} });
ui.remOpen = null; ui.dueOpen = null; ui.findOpen = false;
// The page's render: render's aloud lines; on Review, renderReview's (what it draws in front: rp.view's, as renderReview sets
// rp.drawing) and its line; wire's lines (the new item in front reaches aloudFront through wire's gate).
function pageRender() {
  glue_render();
  if (ui.tab === 'review' && ui.page === null) {
    const v = rp.view;
    rp.drawing = !v ? rp.drawn : v.state === 'checkpoint' ? 'checkpoint:' + v.cursor_key : v.state === 'item' ? v.cursor_key : v.state;
    glue_renderReview();
  }
  glue_wire(panelStub);
}
const sessionStore = {};
const sessionStorage = { getItem(k) { return Object.prototype.hasOwnProperty.call(sessionStore, k) ? sessionStore[k] : null; },
  setItem(k, v) { sessionStore[k] = String(v); }, removeItem(k) { delete sessionStore[k]; } };
"""

# `snap(label)`: what changed since the last snapshot. Every own field of `aloud` (enumerated, never a hand list), through
# `ser`: a handle (a timer, a promise, an AudioContext, an AbortController, any class instance) is its kind, so only whether
# it is there is compared; a Map is its size; a function is "<fn>"; everything else is its value. Every draw of the bar
# (each write of its class), every timer set (as a set per step: a 0 ms timer and setImmediate run in either order), the
# abort of every request (cumulative), listeners, body classes, history, the wake lock, scrolls, the detector's settings,
# the page's own reads of the session (typingNow, navHtml).
RECORD = r"""
const ser = (v, depth = 0) => {
  if (v === undefined) return '<undefined>';
  if (v === null || (typeof v !== 'object' && typeof v !== 'function')) return typeof v === 'number' && !isFinite(v) ? String(v) : v;
  if (typeof v === 'function') return '<fn>';
  if (v instanceof Map) return { '<Map>': v.size };
  if (typeof v.then === 'function') return '<Promise>';
  if (Array.isArray(v)) return v.map(x => ser(x, depth + 1));
  const proto = Object.getPrototypeOf(v);
  if (proto !== Object.prototype && proto !== null) return '<' + ((v.constructor && v.constructor.name) || 'object') + '>';
  if (depth > 5) return '<deep>';
  const o = {}; for (const k of Object.keys(v).sort()) o[k] = ser(v[k], depth + 1); return o;
};
const cover = new Set();
const barLog = [];
{ let cls = bar.className; Object.defineProperty(bar, 'className', { get() { return cls; }, set(v) { cls = v; barLog.push([v, bar.hidden, bar.innerHTML]); } }); }
const snaps = [];
const seen = { bars: 0, timers: 0, calls: 0, fetches: 0, plays: 0, ops: 0, toasts: 0, ms: 0, msState: 0, as: 0, console: 0, keys: 0,
  trays: 0, passes: 0, polls: 0, rereads: 0, renders: 0, hist: 0, wake: 0, scrolls: 0, reloaded: 0 };
const since = (arr, k) => { const out = arr.slice(seen[k]); seen[k] = arr.length; return out; };
const tryOr = f => { try { return ser(f()); } catch (e) { return '<throws ' + (e && e.name) + '>'; } };
function snap(label) {
  const a = {};
  for (const k of Object.keys(aloud)) a[k] = ser(aloud[k]);
  snaps.push({ label, aloud: a,
    calls: since(calls, 'calls').map(c => ({ path: c.path, body: ser(c.body), signal: !!c.signal })),
    aborted: calls.map((c, i) => c.signal && c.signal.aborted ? i : -1).filter(i => i >= 0),
    fetches: since(fetches, 'fetches').map(f => ({ path: f.path, opts: ser(f.opts) })),
    plays: since(audio.plays, 'plays'), ops: since(ops, 'ops'),
    barHtml: tryOr(aloudBarHtml), startHtml: tryOr(aloudStartHtml), drawn: bar.innerHTML, cls: bar.className, hidden: bar.hidden,
    typed: typedForm.hidden, box: typedBox.value, active: document.activeElement ? document.activeElement.id || '<el>' : null,
    audio: { src: audio.src, paused: audio.paused, ended: audio.ended, pauses: audio.pauses, t: audio.currentTime,
      h: ['onended', 'onerror', 'onplaying', 'onpause', 'ontimeupdate'].map(k => !!audio[k]) },
    ms: since(msCalls, 'ms'), msState: since(msState, 'msState'), as: since(asWrites, 'as'),
    meta: ser(navigator.mediaSession.metadata), pbs: navigator.mediaSession.playbackState,
    ls: Object.assign({}, lsStore), ss: Object.assign({}, sessionStore), toasts: since(toasts, 'toasts'), console: since(consoleLines, 'console'),
    bars: since(barLog, 'bars'), timers: since(timerLog, 'timers').sort((x, y) => x - y),
    keys: since(keydowns, 'keys'), trays: since(trayAnswers, 'trays').length, passes: since(passAnswers, 'passes').length,
    polls: since(polls, 'polls').length, rereads: since(rereads, 'rereads').length, renders: since(renders, 'renders').length,
    lis: listeners.map(l => l.t + ':' + l.type).sort(), body: [...bodyClasses].sort(), hist: since(histLog, 'hist'), wake: since(wakeLog, 'wake'),
    scrolls: since(scrolls, 'scrolls').length, reloaded: since(reloaded, 'reloaded'), signed, start: !!startBtn.onclick,
    ear: ser(ALOUD_EAR), view: ser(rp.view), drawnKey: ser(rp.drawn), drawing: ser(rp.drawing), drawnAt: ser(rp.drawnAt),
    finished: ser(rp.finished), lastApply: ser(rp.lastApply), tab: ui.tab, page: ui.page, hiddenPage: document.hidden,
    typing: tryOr(glue_typingNow), nav: rp.view ? tryOr(() => glue_navHtml(rp.view)) : null,
    mics: tracks.filter(t => t.readyState === 'live').length, vads: vads.map(v => [v.listening, v.destroyed]), gum: gumCalls, ctxs: ctxs.map(c => c.state),
    scripts: scripts.length, dq: ser(draft.aloudType), signedEl: typeof signedEl === 'undefined' ? null : signedEl.hidden });
}
"""


def _wrap(names: list[str]) -> str:
    """Each `aloud…` function replaced by one that records its name, then calls it (calls inside the controller go through the
    binding, so they are recorded too)."""
    return "\n".join(f"{{ const f = {n}; {n} = function (...a) {{ cover.add('{n}'); return f.apply(this, a); }}; }}" for n in names)


def stubs_for_run() -> str:
    """`tests/test_aloud_page.py`'s STUBS with `STUB_EDITS` made (each anchor found exactly once)."""
    from test_aloud_page import STUBS
    text = STUBS
    for old, new in STUB_EDITS:
        assert text.count(old) == 1, f"the stubs' anchor moved: {old}"
        text = text.replace(old, new)
    return text


def program(controller: str, glue: str, body: str, *, shape: str, base: str = "") -> str:
    """One run's code: an async function returning {snaps, cover, out, end | error}."""
    return ("(async () => {\n" + CLOCK + stubs_for_run() + f"\nconst SHAPE = {json.dumps(shape)};\n" + base + HARNESS + RECORD
            + controller + "\n" + glue + "\n" + _wrap(functions_of(controller)) + "\nglue_listeners();\nconst out = {};\n"
            + "try {\n" + body + "\n} catch (e) { return { snaps, cover: [...cover].sort(), out, error: String(e && e.stack || e) }; }\n"
            + "return { snaps, cover: [...cover].sort(), out, end: true };\n})")


DRIVER = r"""
const vm = require('vm');
const runs = JSON.parse(require('fs').readFileSync(0, 'utf8'));
(async () => {
  const res = {};
  await Promise.all(runs.map(async ([k, code]) => {
    try { res[k] = await vm.runInThisContext(code, { filename: k })(); }
    catch (e) { res[k] = { snaps: [], cover: [], out: {}, error: String(e && e.stack || e) }; }
  }));
  process.stdout.write(JSON.stringify(res), () => process.exit(0));
})();
"""


def run_batch(runs: dict[str, str], timeout: int = 240) -> dict[str, dict]:
    """Run every program of `runs` (name → `program(...)`) side by side in one node process; name → its result."""
    if NODE is None:
        pytest.skip("node is not installed")
    got = subprocess.run([NODE, "-e", DRIVER], input=json.dumps(list(runs.items())), capture_output=True, text=True, timeout=timeout)
    assert got.returncode == 0, got.stderr[-3000:]
    return json.loads(got.stdout)


def trace(controller_js: str, body: str, *, glue: str | None = None, shape: str = "switch_off", base: str = "") -> dict:
    """One run alone (`run_batch` of one program); `glue` defaults to today's."""
    if glue is None:
        glue = today_glue()
    return run_batch({"one": program(controller_js, glue, body, shape=shape, base=base)})["one"]


def today_source() -> str:
    from test_aloud_page import JS
    return JS


def today_controller() -> str:
    return cut_controller(today_source())


def today_glue() -> str:
    return cut_outside(today_source())


# ---------- the comparison ----------

# The fields today's `aloud` has that 8fb301c's has not, each with what it must be in every snapshot.
NEW_FIELDS = ("pageToken", "mode", "startOpts")
# Fields of `aloud` whose value is a handle: compared by `ser` as its kind (so: there or not), never as a value. Each is a
# timer handle, a promise or a browser object; nothing else is spared.
PRESENCE_ONLY = {
    "idle": "the quiet timer's handle", "earT": "the echo tail's timer", "sayT": "a say's bound", "hideT": "the paused minute's timer",
    "muteT": "a muted track's timer", "replyT": "a poll's bound", "claudeT": "a reply's bound", "stallT": "the watchdog's timer",
    "letGoT": "earbud mode's let-go timer", "frameT": "earbud mode's no-frames check", "wake": "the wake lock object",
    "chain": "the clip prefetch chain (a promise)", "vadQ": "the detector's call queue (a promise)", "micP": "getUserMedia's promise",
    "script": "the detector script's promise", "ctx": "the AudioContext", "permStatus": "the permission status object",
}
NOT_COMPARED: dict[str, str] = {}      # nothing of the snapshot is set aside


def new_field_problems(snap: dict, shape: str) -> list[str]:
    a = snap["aloud"]
    want = {"pageToken": "pt-1" if shape == "token" and a.get("session") is not None else None,
            "mode": "review",
            "startOpts": None if a.get("state") == "off" else {"mode": "review"}}
    return [f"{k} is {json.dumps(a.get(k, '<absent>'))}, expected {json.dumps(want[k])}" for k in NEW_FIELDS if a.get(k, "<absent>") != want[k]]


def _start_bodies(snap: dict, today: bool) -> tuple[dict, list[str]]:
    s = json.loads(json.dumps(snap))
    problems = []
    for c in s.get("calls", []):
        if c["path"] == "/api/aloud/start":
            b = c["body"]
            if today:
                if b != {"device": "Chrome on Linux", "mode": "review"}:
                    problems.append(f"today's start body {json.dumps(b)}")
                if isinstance(b, dict):
                    b.pop("mode", None)
            elif b != {"device": "Chrome on Linux"}:
                problems.append(f"8fb301c's start body {json.dumps(b)}")
    return s, problems


def off_review(snap: dict) -> bool:
    return snap.get("tab") != "review" or snap.get("page") is not None


def diff_traces(old: dict, new: dict, *, shape: str, script: str = "", allowed: dict | None = None) -> list[str]:
    """Every difference between 8fb301c's run (`old`) and today's (`new`), step by step, [] when none. Set aside: the start
    body's `mode` (asserted to be exactly "review" on today's side) and today's `NEW_FIELDS` (asserted to hold their values
    for the shape). `allowed`: (script, label) → why, differences of the token shape off Review declared on purpose."""
    out = []
    for side, t in (("8fb301c", old), ("today", new)):
        if t.get("error"):
            out.append(f"{side} stopped with an error: {t['error'][:800]}")
        elif not t.get("end"):
            out.append(f"{side} did not run to its end")
    if len(old.get("snaps", [])) != len(new.get("snaps", [])):
        out.append(f"{len(old.get('snaps', []))} steps at 8fb301c, {len(new.get('snaps', []))} today")
    for i, (a, b) in enumerate(zip(old.get("snaps", []), new.get("snaps", []))):
        where = f"step {i} {a.get('label')!r}"
        if a.get("label") != b.get("label"):
            out.append(f"{where}: today's step is {b.get('label')!r}")
            continue
        a2, pa = _start_bodies(a, False)
        b2, pb = _start_bodies(b, True)
        here = [f"{where}: {p}" for p in pa + pb + new_field_problems(b, shape)]
        extra = set(b2["aloud"]) - set(a2["aloud"])
        if extra != set(NEW_FIELDS):
            here.append(f"{where}: today's aloud fields beyond 8fb301c's are {sorted(extra)}, expected {sorted(NEW_FIELDS)}")
        missing = set(a2["aloud"]) - set(b2["aloud"])
        if missing:
            here.append(f"{where}: today's aloud lacks {sorted(missing)}")
        for k in NEW_FIELDS:
            b2["aloud"].pop(k, None)
        for k in sorted(set(a2) | set(b2)):
            if k in NOT_COMPARED:
                continue
            if a2.get(k) != b2.get(k):
                if k == "aloud":
                    ks = [f for f in sorted(set(a2[k]) | set(b2[k])) if a2[k].get(f) != b2[k].get(f)]
                    here.append(f"{where}: aloud.{', aloud.'.join(ks)}: 8fb301c {json.dumps({f: a2[k].get(f) for f in ks})[:400]} today {json.dumps({f: b2[k].get(f) for f in ks})[:400]}")
                else:
                    here.append(f"{where}: {k}: 8fb301c {json.dumps(a2.get(k))[:400]} today {json.dumps(b2.get(k))[:400]}")
        if here and shape == "token" and off_review(b) and allowed and (script, a.get("label")) in allowed:
            continue
        out.extend(here)
    if old.get("out") != new.get("out"):
        out.append(f"out: 8fb301c {json.dumps(old.get('out'))[:400]} today {json.dumps(new.get('out'))[:400]}")
    return out
