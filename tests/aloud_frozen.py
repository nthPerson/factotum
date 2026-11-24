"""Review aloud's page controller frozen as it was deployed at 8fb301c (the assistant, stage 2B, Task 5), and the node
runner the differential (`tests/test_aloud_page_parity.py`) holds today's controller to it with.

`tests/js/aloud_8fb301c.js` is the controller cut from `git show 8fb301c:factotum/web/app.js` by the rule
`tests/test_aloud_page.py::_controller` cuts today's with (`cut_controller` is that rule on a given source): the line
`const aloud = …`, every one-line `const ALOUD_…`, `SILENT_WAV`, `RV_SETTLE_MS`, `RV_FREE` and `rvSettles`, then every
top-level `aloud…` function, each from its `function` line to the next top-level `function`, `async function`, `window.`
or `// ` line. It is never edited: it is the only record of what a Review aloud session on the Review tab did before the
page grew Assist mode.

`trace(controller_js, body)` runs a script against `tests/test_aloud_page.py`'s stubs (imported, never edited) with one
controller and answers what the script recorded with `snap(label)` after each of its steps: every api call with its body,
every fetch, every clip played, the audio, microphone and detector ops in order, the bar as drawn and as `aloudBarHtml()`
gives it, its class and hidden, the state fields Review aloud keeps, the Media Session's and the Audio Session's calls,
browser storage, toasts and console lines. `cover` lists the `aloud…` functions the script reached (each wrapped once,
after the controller is loaded, to record its name)."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

JS_DIR = Path(__file__).parent / "js"
FROZEN_ALOUD = JS_DIR / "aloud_8fb301c.js"
FROZEN_COMMIT = "8fb301c"
FROZEN_SOURCE = "factotum/web/app.js"
NODE = shutil.which("node")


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


def frozen_controller() -> str:
    """The frozen file's code: everything after its header (the comment lines before the first blank line), less the one
    newline the file ends with."""
    text = FROZEN_ALOUD.read_text(encoding="utf-8")
    assert text.endswith("\n")
    return text.split("\n\n", 1)[1][:-1]


def functions_of(controller_js: str) -> list[str]:
    """The `aloud…` functions a cut controller declares, by name."""
    return sorted(set(re.findall(r"\n  (?:async )?function (aloud\w*)\(", "\n" + controller_js)))


# What the runner adds after the stubs and before the controller: storage the stubs do not fake, the console recorded, and
# `snap`, which records what changed since the last snapshot.
RECORD = r"""
const sessionStore = {};
const sessionStorage = { getItem(k) { return Object.prototype.hasOwnProperty.call(sessionStore, k) ? sessionStore[k] : null; },
  setItem(k, v) { sessionStore[k] = String(v); }, removeItem(k) { delete sessionStore[k]; } };
const consoleLines = [];
const realLog = console.log.bind(console);
for (const k of ['log', 'info', 'warn', 'error', 'debug']) console[k] = (...a) => { consoleLines.push([k, a.map(x => { try { return typeof x === 'string' ? x : JSON.stringify(x); } catch (_) { return String(x); } }).join(' ')]); };
const cover = new Set();
// Every draw of the bar, not only the one a step ends on: aloudBar writes the class on each call, so each write records the
// class, hidden and the markup as they then stand (a state drawn for a moment between two steps is seen too).
const barLog = [];
{ let cls = bar.className; Object.defineProperty(bar, 'className', { get() { return cls; }, set(v) { cls = v; barLog.push([v, bar.hidden, bar.innerHTML]); } }); }
// Every timer set, by its delay, in order (the harness's own sleeps included, which are the same in both runs): the idle
// pause, the microphone's minute, the say's and the reply's bounds are timers that a step's end never shows.
const timerLog = [];
{ const st = setTimeout; globalThis.setTimeout = (f, ms, ...a) => { timerLog.push(ms == null ? 0 : ms); return st(f, ms, ...a); }; }
const snaps = [];
const seen = { bars: 0, timers: 0, calls: 0, fetches: 0, plays: 0, ops: 0, toasts: 0, ms: 0, msState: 0, as: 0, console: 0, keys: 0, trays: 0, passes: 0, polls: 0, rereads: 0, renders: 0 };
const since = (arr, k) => { const out = arr.slice(seen[k]); seen[k] = arr.length; return out; };
const plain = x => JSON.parse(JSON.stringify(x === undefined ? null : x));
// A say's `after_ms` is measured on the clock (performance.now()), so only that it was sent is compared.
const timeless = b => { if (b && typeof b === 'object' && 'after_ms' in b) b.after_ms = typeof b.after_ms; return b; };
const FIELDS = ['state', 'lost', 'note', 'question', 'then', 'hold', 'turn', 'mic', 'key', 'saidKey', 'released', 'endSaid', 'last', 'heard', 'typeOpen', 'earbud', 'stype', 'keys'];
function snap(label) {
  const a = {};
  for (const f of FIELDS) a[f] = plain(aloud[f]);
  a.session = aloud.session ? plain(aloud.session) : null;
  a.claude = aloud.claude ? { seq: aloud.claude.seq, front: aloud.claude.front, done: aloud.claude.done } : null;
  snaps.push({ label,
    calls: since(calls, 'calls').map(c => ({ path: c.path, body: timeless(plain(c.body)) })),
    fetches: since(fetches, 'fetches').map(f => ({ path: f.path, opts: plain(f.opts) })),
    plays: since(audio.plays, 'plays'), ops: since(ops, 'ops'),
    barHtml: aloudBarHtml(), startHtml: aloudStartHtml(), drawn: bar.innerHTML, cls: bar.className, hidden: bar.hidden,
    aloud: a, typed: typedForm.hidden, box: typedBox.value, audio: { src: audio.src, paused: audio.paused, pauses: audio.pauses },
    ms: since(msCalls, 'ms'), msState: since(msState, 'msState'), as: since(asWrites, 'as'),
    ls: Object.assign({}, lsStore), ss: Object.assign({}, sessionStore), toasts: since(toasts, 'toasts'), console: since(consoleLines, 'console'),
    bars: since(barLog, 'bars'), timers: since(timerLog, 'timers').sort((x, y) => x - y),      // a 0 ms timer and setImmediate run in either order: the step's timers as a set
    keys: since(keydowns, 'keys'), trays: since(trayAnswers, 'trays').length, passes: since(passAnswers, 'passes').length,
    polls: since(polls, 'polls').length, rereads: since(rereads, 'rereads').length, renders: since(renders, 'renders').length,
    drawnKey: rp.drawn, tab: ui.tab, page: ui.page, mics: tracks.filter(t => t.readyState === 'live').length, vads: vads.length });
}
"""


def _wrap(names: list[str]) -> str:
    """Each `aloud…` function replaced by one that records its name, then calls it (calls inside the controller go through the
    binding, so they are recorded too)."""
    return "\n".join(f"{{ const f = {n}; {n} = function (...a) {{ cover.add('{n}'); return f.apply(this, a); }}; }}" for n in names)


def trace(controller_js: str, body: str, *, stubs: str | None = None) -> dict:
    """Run `body` (which calls `snap(label)` after each step) against the page tests' stubs with `controller_js`:
    {"snaps": [...], "cover": [names reached], "out": what the body put in `out`}."""
    if NODE is None:
        pytest.skip("node is not installed")
    if stubs is None:
        from test_aloud_page import STUBS as stubs
    names = functions_of(controller_js)
    script = (stubs + RECORD + controller_js + "\n" + _wrap(names) + "\nconst out = {};\n(async () => {\n" + body
              + "\n})().then(() => { process.stdout.write('\\n' + JSON.stringify({ snaps, cover: [...cover].sort(), out }) + '\\n', () => process.exit(0)); },"
              + " e => { process.stderr.write(String(e && e.stack || e)); process.exit(1); });\n")
    got = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=60)
    assert got.returncode == 0, got.stderr[-3000:]
    return json.loads(got.stdout.strip().splitlines()[-1])
