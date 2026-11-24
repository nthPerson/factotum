"""Review aloud, part 2, task 8: the page reads each item that comes in front (design 2026-11-20-review-aloud §6.1, 6.2, 6.4,
7.1). The controller (`const aloud` and the `aloud*` functions) is cut out of factotum/web/app.js and run in node with stubs
for `api`, `fetch`, the `<audio>` element, `rp`, `ui` and the redraws, so the order of what is played, what is posted and
what a press does are checked as behaviour; the two hooks into the page's one path are pinned in the source."""
import base64
import json
import re
import struct
import shutil
import subprocess
from pathlib import Path

import pytest

from factotum import api

WEB = Path(api.__file__).parent / "web"
JS = (WEB / "app.js").read_text(encoding="utf-8")
HTML = (WEB / "index.html").read_text(encoding="utf-8")
NODE = shutil.which("node")
ALOUD_EAR_ECHO_MS = int(re.search(r"echoTailMs: (\d+)", JS).group(1))


def _fn(name):
    m = re.search(rf"\n  (async )?function {name}\(", JS)
    assert m, name
    i = m.start() + 1
    ends = [x for x in (JS.find("\n  function ", i + 1), JS.find("\n  async function ", i + 1), JS.find("\n  window.", i + 1),
                        JS.find("\n  // ", i + 1)) if x > 0]
    return JS[i:min(ends)]


def _controller():
    """`const aloud`, the ALOUD_* constants and every top-level `aloud…` function."""
    consts = [m.group(0) for m in re.finditer(r"\n  const (?:aloud|ALOUD_\w+|SILENT_WAV|RV_SETTLE_MS|RV_FREE|rvSettles) = .*", JS)]
    assert any(c.startswith("\n  const aloud = ") for c in consts), "const aloud"
    names = sorted(set(re.findall(r"\n  (?:async )?function (aloud\w*)\(", JS)))
    return "\n".join(consts) + "\n" + "\n".join(_fn(n) for n in names)


STUBS = r"""
const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const calls = [], fetches = [], revoked = [], renders = [], toasts = [];
const ops = [];      // the order of what the audio, the microphone, the detector and the routes were asked to do
let answer = (path, body) => ({});
const api = async (path, opts) => {
  const body = opts && opts.body ? JSON.parse(opts.body) : null;
  calls.push({ path, body, signal: opts && opts.signal }); ops.push(path);
  return answer(path, body);
};
let clipFails = {};
const fetch = async (path, opts) => {
  fetches.push({ path, opts });
  const id = path.split('/').pop();
  if (clipFails[id]) return { ok: false, status: clipFails[id].status, type: 'basic', headers: { get: () => '' }, json: async () => ({ detail: clipFails[id].detail }) };
  return { ok: true, status: 200, type: 'basic', headers: { get: () => '' }, blob: async () => id };
};
const URL = { createObjectURL: b => 'blob:' + b, revokeObjectURL: u => revoked.push(u) };
// The element's own events are opt-in (`audioEvents`, part 5's fix pass, R6): with it play() fires `playing` and pause() of a
// playing element fires `pause`, each a task later, as a browser queues them; clipEnd() ends a clip as the spec does (paused,
// `pause`, then `ended`) and advance() moves the playback clock with a `timeupdate`. Off, nothing fires by itself (as before).
let audioEvents = false;
const audio = { src: '', paused: true, ended: false, currentTime: 0, plays: [], pauses: 0, onended: null, onerror: null, onplaying: null, onpause: null, ontimeupdate: null,
  play() { this.paused = false; this.ended = false; this.plays.push(this.src); ops.push('play'); if (audioEvents) setImmediate(() => { if (this.onplaying) this.onplaying(); }); return Promise.resolve(); },
  pause() { const was = this.paused; this.paused = true; this.pauses++; if (audioEvents && !was) setImmediate(() => { if (this.onpause) this.onpause(); }); },
  removeAttribute(n) { if (n === 'src') this.src = ''; }, load() { ops.push('load'); } };
const clipEnd = () => { audio.currentTime += 1; audio.paused = true; audio.ended = true; if (audio.onpause) audio.onpause(); if (audio.onended) audio.onended(); };
const advance = () => { audio.currentTime += 0.25; if (audio.ontimeupdate) audio.ontimeupdate(); };
const bar = { innerHTML: '', hidden: true, className: '' };
// The microphone, the audio context, the detector's script and the detector itself, faked: each records what it was asked.
const window = {};
const tracks = [], ctxs = [], vads = [], scripts = [];
let gumFail = null, gumCalls = 0, gumArgs = null, scriptFail = false, vadFail = null, vadOpts = null, gumHold = null, gumGive = null, vadStart = null;
const mkStream = () => { const t = { readyState: 'live', stop() { this.readyState = 'ended'; } }; tracks.push(t); return { getTracks: () => [t], getAudioTracks: () => [t] }; };
const navigator = { userAgent: 'node', mediaDevices: { getUserMedia(c) { gumCalls++; gumArgs = c; ops.push('gum'); return gumFail ? Promise.reject(gumFail) : gumHold ? new Promise(res => { gumGive = () => res(mkStream()); }) : Promise.resolve(mkStream()); } } };
// Part 5, task 6: browser storage, the Media Session and WebKit's Audio Session, faked and recorded (with both switches off
// nothing may touch the last two). `lsThrow` makes every storage call throw, as a private window or site data turned off can.
const lsStore = {}; let lsThrow = false;
const localStorage = { getItem(k) { if (lsThrow) throw new Error('SecurityError'); return Object.prototype.hasOwnProperty.call(lsStore, k) ? lsStore[k] : null; },
  setItem(k, v) { if (lsThrow) throw new Error('QuotaExceededError'); lsStore[k] = String(v); },
  removeItem(k) { if (lsThrow) throw new Error('SecurityError'); delete lsStore[k]; } };
const msCalls = [], msState = [], asWrites = [];
navigator.mediaSession = { handlers: {}, meta: null, pbs: 'none',
  setActionHandler(a, h) { msCalls.push([a, typeof h === 'function' ? 'fn' : h]); this.handlers[a] = h; },
  get metadata() { return this.meta; }, set metadata(m) { msState.push(['metadata', m && m.title || null]); this.meta = m; },
  get playbackState() { return this.pbs; }, set playbackState(v) { msState.push(['state', v]); this.pbs = v; } };
navigator.audioSession = { t: 'auto', get type() { return this.t; }, set type(v) { asWrites.push(v); ops.push('type:' + v); this.t = v; } };
class MediaMetadata { constructor(o) { Object.assign(this, o || {}); } }
class KeyboardEvent { constructor(type, o) { Object.assign(this, { type, ctrlKey: false, metaKey: false, altKey: false }, o || {}); } preventDefault() {} }
const keydowns = [];      // keys dispatched on the body: the capture listener (aloudPress, on Review) runs on each, as app.js wires it
let reviewKeys = null;      // Review's bubbling key handler (app.js), when a test cuts it out: it runs after the capture listener
class AudioContext { constructor() { this.state = 'running'; ctxs.push(this); } close() { this.state = 'closed'; return Promise.resolve(); } resume() { this.state = 'running'; return Promise.resolve(); } }
// The fake detector: start / pause / destroy recorded; a pause with `pending` audio submits it (submitUserSpeechOnPause).
const fakeVad = { MicVAD: { new: async o => {
  if (vadFail) throw vadFail;
  vadOpts = o;
  const v = { listening: false, destroyed: false, pending: null,
    start: async () => { ops.push('start'); if (vadStart) return vadStart(v); v.listening = true; },
    pause: async () => { ops.push('pause'); const was = v.listening; v.listening = false; if (was && v.pending) { const a = v.pending; v.pending = null; o.onSpeechEnd(a); } },
    destroy: async () => { ops.push('destroy'); v.destroyed = true; v.listening = false; } };
  vads.push(v); return v; } } };
// The typed row (index.html's #aloud-typed form and its #aloud-type box), outside #aloud-row: the bar never redraws it.
const typedForm = { hidden: true };
const typedBox = { id: 'aloud-type', value: '', focus() { document.activeElement = this; }, blur() { if (document.activeElement === this) document.activeElement = null; } };
const draft = { aloudType: '' };
const document = { hidden: false, activeElement: null, getElementById: id => id === 'aloud-audio' ? audio : id === 'aloud' || id === 'aloud-row' ? bar : id === 'aloud-typed' ? typedForm : id === 'aloud-type' ? typedBox : null,
  body: { classList: { toggle() {} }, closest: () => null, matches: () => false,
    dispatchEvent(e) { e.target = document.body; keydowns.push(e.key); if (ui.tab === 'review') aloudPress(e); if (reviewKeys) reviewKeys(e); return true; } },
  createElement: tag => ({ tag, remove() {} }),
  head: { appendChild(el) { scripts.push(el.src); setImmediate(() => { if (scriptFail) el.onerror(); else { window.vad = fakeVad; el.onload(); } }); } } };
// The page's own functions an answer of POST /api/aloud/say is drawn through (app.js), recorded.
const trayAnswers = [], passAnswers = [], polls = [], rereads = [], spokenApplies = [];
let trayAnswer = (t, sent) => trayAnswers.push(t);
let passAnswer = p => passAnswers.push(p);
const trayPoll = o => { polls.push(o); return Promise.resolve(); };
const passReread = a => { rereads.push(a); return Promise.resolve(); };
const afterSpokenApply = () => { spokenApplies.push(1); return Promise.resolve(); };
let lastBatch = null;
const netFail = e => { if (e && typeof e === 'object') e.network = true; throw e; };
const noteBuild = () => {}, expired = r => r.type === 'opaqueredirect' || r.status === 401 || r.status === 403;
let signed = 0; const signedOut = () => { signed++; };
const deviceLabel = () => 'Chrome on Linux';
const typingNow = () => false;
const toastCalls = [];
const toast = (m, undo, opts) => { toasts.push(m); toastCalls.push({ m, undo: !!undo, batch: opts && opts.batch != null ? opts.batch : null }); }, render = () => { renders.push(1); aloudBar(); }, afterPress = (k, f) => f();      // the page's render() draws the bar too
let rp = { view: null, drawn: null };
let ui = { tab: 'review', page: null };
// An element a press lands on: `inside` is every selector it sits inside (itself included).
const node = inside => ({ closest: sel => sel.split(',').map(s => s.trim()).some(s => inside.includes(s)) ? {} : null });
// A press on a Review option ([data-opt]) inside the panel, or outside it.
const optEl = (o, inPanel) => { const b = { dataset: { opt: o }, closest: s => s === '#panel' && inPanel !== false ? {} : null };
  return { closest: s => s === '[data-opt]' ? b : s === '#aloud' ? null : s.split(',').map(x => x.trim()).some(x => x === 'button' || x === '[data-opt]') ? {} : null }; };
const settle = async () => { for (let i = 0; i < 30; i++) await new Promise(r => setImmediate(r)); };
const said = () => calls.filter(c => c.path === '/api/aloud/said');
const speaks = () => calls.filter(c => c.path === '/api/aloud/speak');
const item = (key, ahead) => ({ id: 1, state: 'item', cursor_key: key, current: { key, kind: 'task', spoken: { say: 'x', question: 'Keep it?' } }, ahead: ahead || null });
const CLIPS = [{ id: 'a', part: 'say', text: 'One.' }, { id: 'b', part: 'say', text: 'Two.' }, { id: 'c', part: 'question', text: 'Keep it?' }];
answer = (path, body) => path === '/api/aloud/speak' ? { key: body.key || null, clips: CLIPS } : path === '/api/aloud/said' ? { said: true } : {};
function live() { aloud.state = 'waiting'; aloud.session = { id: 7, device: 'Chrome on Linux' }; }
"""


def _run(body):
    if NODE is None:
        pytest.skip("node is not installed")
    # The quiet timer (two minutes) would keep node alive: the script ends itself once it has printed.
    script = STUBS + _controller() + "\n(async () => {\n" + body + "\n})().then(() => process.exit(0), e => { console.error(e && e.stack || e); process.exit(1); });\n"
    out = subprocess.run([NODE, "-"], input=script, capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])


def test_an_item_in_front_is_read_in_order_and_said_once():
    r = _run("""
live(); rp.view = item('t:1');
aloudFront('t:1'); await settle();
const out = { speak: speaks().map(c => c.body), plays1: audio.plays.slice(), state1: aloud.state };
audio.onended(); await settle();
out.plays2 = audio.plays.slice(); out.said2 = said().length;
audio.onended(); await settle();
out.plays3 = audio.plays.slice(); out.said3 = said().map(c => c.body);
audio.onended(); await settle();
out.state = aloud.state; out.saidEnd = said().length; out.plays = audio.plays.length; out.bar = aloudBarHtml();
console.log(JSON.stringify(out));""")
    assert r["speak"] == [{"session_id": 7, "key": "t:1"}]
    assert r["plays1"] == ["blob:a"] and r["state1"] == "speaking"
    assert r["plays2"] == ["blob:a", "blob:b"] and r["said2"] == 0
    assert r["plays3"] == ["blob:a", "blob:b", "blob:c"] and r["said3"] == [{"session_id": 7, "key": "t:1"}]
    assert r["state"] == "waiting" and r["saidEnd"] == 1 and r["plays"] == 3
    assert "Your turn" in r["bar"] and "Keep it?" in r["bar"]


def test_a_press_on_a_control_hushes_at_once_and_a_scroll_does_not():
    r = _run("""
live(); rp.view = item('t:1');
aloudFront('t:1'); await settle();
const out = {};
let p = audio.pauses;
aloudPress({ type: 'pointerdown', target: node(['button', '.card', '.review .card']) });
out.button = { paused: audio.pauses > p, state: aloud.state };
const keep = [['div', { type: 'pointerdown', target: node(['.card', '.review .card']) }],
              ['bar', { type: 'pointerdown', target: node(['button', '#aloud']) }],
              ['input', { type: 'keydown', key: 'k', target: node(['input']) }],
              ['shift', { type: 'keydown', key: 'Shift', target: node(['body']) }]];
for (const [name, ev] of keep) {
  rp.view = item('t:' + name); aloudFront('t:' + name); await settle();
  p = audio.pauses; aloudPress(ev);
  out[name] = { paused: audio.pauses > p, state: aloud.state };
}
rp.view = item('t:key'); aloudFront('t:key'); await settle();
aloudPress({ type: 'keydown', key: 'k', target: node(['body']) });
out.key = aloud.state;
console.log(JSON.stringify(out));""")
    assert r["button"] == {"paused": True, "state": "waiting"}
    for name in ("div", "bar", "input", "shift"):
        assert r[name] == {"paused": False, "state": "speaking"}, name
    assert r["key"] == "waiting"      # Review's own key, on no text box, is a press


def test_a_late_ended_of_a_hushed_clip_plays_nothing():
    r = _run("""
live(); rp.view = item('t:1');
aloudFront('t:1'); await settle();
const old = audio.onended;
aloudPress({ type: 'pointerdown', target: node(['button', '.card']) });
await settle();
const saidAfterHush = said().map(c => c.body);
old(); await settle();
console.log(JSON.stringify({ saidAfterHush, said: said().length, plays: audio.plays.length, state: aloud.state }));""")
    assert r["saidAfterHush"] == [{"session_id": 7, "key": "t:1"}]
    assert r == dict(r, said=1, plays=1, state="waiting")


def test_a_409_means_another_page_has_it():
    r = _run("""
const out = {};
for (const [why, live_] of [['taken_over', { id: 9, device: 'iPhone' }], ['restart', null]]) {
  live(); rp.view = item('t:1');
  answer = path => { const e = new Error(409); e.status = 409; e.body = { detail: 'not live', why, live: live_ }; throw e; };
  aloudFront('t:1'); await settle();
  out[why] = { state: aloud.state, lost: aloud.lost, session: aloud.session, bar: aloudBarHtml(), plays: audio.plays.length };
}
console.log(JSON.stringify(out));""")
    assert r["taken_over"]["state"] == "off" and r["taken_over"]["lost"] == "Review aloud moved to iPhone"
    assert r["restart"]["lost"] == "Review aloud stopped. Tap to start again."
    assert r["taken_over"]["session"] is None and r["restart"]["plays"] == 0
    assert "Review aloud moved to iPhone" in r["taken_over"]["bar"]


def test_a_clip_that_could_not_be_made_says_so_and_waits():
    r = _run("""
live(); rp.view = item('t:1'); clipFails = { a: { status: 503, detail: 'The reading voice did not make this sentence in 30 s.' } };
aloudFront('t:1'); await settle();
console.log(JSON.stringify({ state: aloud.state, bar: aloudBarHtml(), plays: audio.plays.length }));""")
    assert r["state"] == "waiting" and r["plays"] == 0
    assert "Could not read this item: The reading voice did not make this sentence in 30 s." in r["bar"]


def test_an_expired_sign_in_on_a_clip_is_the_pages_signed_out():
    r = _run("""
live(); rp.view = item('t:1'); clipFails = { a: { status: 401 } };
aloudFront('t:1'); await settle();
const f = fetches[0];
console.log(JSON.stringify({ signed, redirect: f.opts.redirect, plays: audio.plays.length }));""")
    assert r == {"signed": 1, "redirect": "manual", "plays": 0}


def test_the_ahead_item_is_made_and_fetched_and_old_blobs_are_revoked():
    r = _run("""
live(); rp.view = item('t:1', { key: 't:2', spoken: { say: 'y' } });
answer = (path, body) => path === '/api/aloud/speak' ? { key: body.key, clips: [1, 2, 3, 4, 5].map(i => ({ id: body.key.slice(2) + 'c' + i, part: i < 4 ? 'say' : 'question', text: 'S' + i })) } : { said: true };
aloudFront('t:1'); await settle();
const keys = speaks().map(c => c.body.key);
const got = fetches.map(f => f.path.split('/').pop());
for (const k of ['t:3', 't:4', 't:5']) { rp.view = item(k); aloudFront(k); await settle(); }
console.log(JSON.stringify({ keys, got, blobs: aloud.blobs.size, revoked: revoked.length }));""")
    assert r["keys"] == ["t:1", "t:2"]
    assert {"2c1", "2c2", "2c3", "2c4", "2c5"} <= set(r["got"])
    assert r["blobs"] <= 12 and r["revoked"] >= 1


def test_idle_waiting_pauses_and_says_so_once():
    r = _run("""
live(); rp.view = item('t:1');
aloudPause('idle'); await settle();
const one = { state: aloud.state, say: speaks().map(c => c.body), plays: audio.plays.slice() };
audio.onended(); await settle();
aloudPause('idle'); await settle();
console.log(JSON.stringify(Object.assign(one, { after: aloud.state, speaks: speaks().length, bar: aloudBarHtml() })));""")
    assert r["state"] == "paused" and r["say"] == [{"session_id": 7, "say": "paused"}] and r["plays"] == ["blob:a"]
    assert r["after"] == "paused" and r["speaks"] == 1 and "Resume" in r["bar"]


def test_a_tab_or_a_page_hide_hush_without_a_word():
    r = _run("""
live(); rp.view = item('t:1');
aloudFront('t:1'); await settle();
aloudPause('hidden'); await settle();
const one = { state: aloud.state, speaks: speaks().length };
await aloudStop('left'); await settle();
console.log(JSON.stringify(Object.assign(one, { off: aloud.state, stop: calls.filter(c => c.path === '/api/aloud/stop').map(c => c.body), bar: aloudBarHtml() })));""")
    assert r["state"] == "paused" and r["speaks"] == 1
    assert r["off"] == "off" and r["stop"] == [{"session_id": 7, "why": "left"}] and r["bar"] == ""


def test_the_hooks_sit_in_the_one_path():
    wire_line = next(line for line in JS.splitlines() if "rp.drawnAt = Date.now();" in line)
    assert "aloudFront(rp.drawn)" in wire_line
    assert "document.addEventListener('pointerdown', e => { pressing = true; aloudPress(e); }, true);" in JS
    assert "document.addEventListener('pointerdown', () => { pressing = true; }, true);" not in JS
    assert re.search(r"document\.addEventListener\('keydown', e => \{ if \(ui\.tab === 'review'\) aloudPress\(e\); \}, true\);", JS)
    assert "rvSettles" not in _fn("aloudPress")
    # The session never makes typingNow() true; the typed box's text counts only while its row is shown (task 10).
    assert "aloud" not in _fn("typingNow").replace("aloudTypedOpen() ? draft.aloudType : ''", "")
    assert "if (typingNow() || trayUnsent() || aloudOn())" in _fn("onReturn")
    rend = _fn("render")
    assert "aloudStop('left')" in rend and "aloudBar();" in rend and "aloudPause('page')" in rend
    chk = _fn("followCheck")
    assert chk.index("aloudLost(") < chk.index("if (!(n.pass_id !== v.id")      # before the follow's early return
    assert "aloudInfo()" in _fn("loadSettings") and "aloud.info === null" in _fn("renderReview")
    assert "${aloudStartHtml()}" in _fn("navHtml")
    # The checkpoint holds the next item's key; Keep going must still be a new item in front (it was read silently before).
    assert "rp.drawing = c.state === 'checkpoint' ? 'checkpoint:' + c.key : c.key || c.state;" in _fn("renderReview")
    assert "[data-aloud=\"start\"]" in _fn("wire")
    assert "window.addEventListener('pagehide', () => aloudStop('closed'));" in JS
    assert "keepalive: true" in _fn("aloudStop")


def test_the_start_unlocks_the_audio_before_anything_is_awaited():
    start = _fn("aloudStart")
    assert start.index("aloudUnlock()") < start.index("await")
    resume = _fn("aloudResume")
    assert resume.index("aloudUnlock()") < resume.index("await")
    assert "a.play()" in _fn("aloudUnlock") and "SILENT_WAV" in _fn("aloudUnlock")
    assert "navigator.wakeLock.request('screen')" in JS


def test_the_bar_and_the_audio_live_outside_the_panel():
    main = HTML.index("<main>")
    for tag in ('id="aloud"', '<audio id="aloud-audio"'):
        assert HTML.index(tag) < HTML.index('id="panel"') and HTML.index(tag) < main, tag
    assert HTML.index("</header>") < HTML.index('id="aloud"')
    r = _run("""
const out = {};
live(); aloud.last = 'Send Caltrans simulator scenery.';
for (const st of ['speaking', 'waiting', 'paused', 'starting']) { aloud.state = st; out[st] = aloudBarHtml(); }
console.log(JSON.stringify(out));""")
    assert "Reading" in r["speaking"] and "Your turn" in r["waiting"] and "Resume" in r["paused"] and "Starting" in r["starting"]
    assert "Read again" in r["waiting"] and "Read again" not in r["speaking"] and "Pause" in r["speaking"]
    for h in r.values():
        assert "undefined" not in h and 'data-aloud="stop"' in h
    assert "Send Caltrans simulator scenery." in r["speaking"]
    css = (WEB / "app.css").read_text(encoding="utf-8")
    assert ".aloud .atext" in css and "text-overflow: ellipsis" in css[css.index(".aloud .atext"):]


def test_the_start_button_is_drawn_only_when_ready():
    r = _run("""
const out = {};
aloud.info = { ready: false }; out.notReady = aloudStartHtml();
aloud.info = { ready: true }; aloud.state = 'speaking'; out.speaking = aloudStartHtml();
aloud.state = 'off'; out.ready = aloudStartHtml();
aloud.info = null; out.unknown = aloudStartHtml();
console.log(JSON.stringify(out));""")
    assert r["notReady"] == "" and r["unknown"] == ""
    # While reading, the button's slot stays, unseen and inert (fix pass 2026-11-21, item 14: the phone's position line re-wrapped).
    assert 'data-aloud' not in r["speaking"] and 'aloud-slot' in r["speaking"] and 'aria-hidden="true"' in r["speaking"] and "<button" not in r["speaking"]
    assert 'data-aloud="start"' in r["ready"] and "Review aloud" in r["ready"]
    css = (WEB / "app.css").read_text(encoding="utf-8")
    assert re.search(r"\.review \.rvtop \.aloud-slot \{ visibility: hidden; pointer-events: none; \}", css)


# ---------- Task 9: Settings: the switch, the reading voice, Play ----------

def _node(script):
    if NODE is None:
        pytest.skip("node is not installed")
    out = subprocess.run([NODE, "-"], input=script, capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])


def test_voice_options_group_by_language_and_keep_the_current():
    esc = "const esc = s => String(s == null ? '' : s).replace(/[&<>\"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '\"': '&quot;' }[c]));\n"
    r = _node(esc + _fn("voiceOptionsHtml") + """
const list = ["bf_emma", "af_heart", "jf_alpha", "am_adam"];
console.log(JSON.stringify({ heart: voiceOptionsHtml(list, 'af_heart'), old: voiceOptionsHtml(list, 'zz_old'),
  none: voiceOptionsHtml(null, 'af_heart'), empty: voiceOptionsHtml([], 'af_heart') }));""")
    h = r["heart"]
    groups = re.findall(r'<optgroup label="([^"]+)">(.*?)</optgroup>', h)
    assert [g for g, _ in groups] == ["American English", "British English", "Other languages"]
    assert [re.findall(r'value="([^"]+)"', body) for _, body in groups] == [["af_heart", "am_adam"], ["bf_emma"], ["jf_alpha"]]
    assert re.findall(r'<option value="([^"]+)" selected', h) == ["af_heart"] and h.count("selected") == 1
    o = r["old"]
    assert o.startswith('<option value="zz_old" selected>zz_old</option><optgroup') and o.count("selected") == 1
    # While the list loads, or when speech is not ready, the select holds only the current value.
    assert r["none"] == r["empty"] == '<option value="af_heart" selected>af_heart</option>'


def test_settings_has_the_switch_and_the_voice():
    s = _fn("renderSettings")
    assert ("f('review.aloud.enabled', 'Review aloud', 'Factotum reads each Review item aloud. You answer by tapping, typing or, with listening on, "
            "speaking. Needs the speech extra (docs/SETUP.md §23).', bool('review.aloud.enabled')") in s
    assert "f('speech.voice', 'Reading voice', " in s
    assert '<select id="s-speech.voice" data-key="speech.voice"' in s and "voiceOptionsHtml(" in s
    assert 'data-aloud="sample"' in s and ">Play</button>" in s
    assert s.index("f('review.aloud.enabled'") < s.index("<h3>Notifications</h3>")      # under "Review and lifecycle"
    assert s.index("<h3>Review and lifecycle</h3>") < s.index("f('review.aloud.enabled'")
    assert "aloud.voices === null" in s and "aloudVoices()" in s      # asked for when Settings opens
    # Play posts the sample with the select's value; the audio is unlocked inside the tap, before anything is awaited.
    assert "aloudSample((document.getElementById('s-speech.voice') || {}).value)" in _fn("wire")
    smp = _fn("aloudSample")
    assert "'/api/aloud/sample'" in smp and "JSON.stringify({ voice })" in smp
    assert smp.index("aloudUnlock()") < smp.index("await")
    # Off Settings the list is asked again next time and a sample still playing stops; a save of the switch reads GET /api/aloud again.
    rend = _fn("render")
    assert "aloudSampleStop()" in rend and "aloud.voices = null" in rend
    assert "aloudInfo().then(aloudSettingsDrawn)" in _fn("saveSettings")


def test_play_plays_the_sample_in_the_chosen_voice_with_no_session():
    r = _run("""
answer = (path, body) => path === '/api/aloud/sample' ? { clips: [{ id: 's' + body.voice, part: 'sample', text: 'This is how.' }] } : {};
const out = {};
const p = aloudSample('bf_emma');
out.unlocked = audio.plays.slice();      // synchronously, inside the tap
await p; await settle();
out.posted = calls.filter(c => c.path === '/api/aloud/sample').map(c => c.body);
out.plays = audio.plays.slice(); out.state = aloud.state;
const first = audio.onended;
aloudSample('am_michael'); await settle();
first(); await settle();      // the first voice's late end plays nothing
out.second = audio.plays.slice(-1)[0]; out.n = audio.plays.length;
audio.onended(); await settle();
out.after = { n: audio.plays.length, state: aloud.state, msg: aloud.sampleMsg, speaks: speaks().length, said: said().length };
console.log(JSON.stringify(out));""")
    assert r["unlocked"] and r["unlocked"][0].startswith("data:audio/wav")
    assert r["posted"] == [{"voice": "bf_emma"}]
    assert r["plays"][-1] == "blob:sbf_emma" and r["state"] == "off"
    assert r["second"] == "blob:sam_michael"
    assert r["after"] == {"n": r["n"], "state": "off", "msg": "", "speaks": 0, "said": 0}


def test_play_says_the_servers_sentence_when_it_fails_and_leaves_a_live_session_alone():
    r = _run("""
const out = {};
answer = path => { const e = new Error(400); e.status = 400; e.detail = 'Speech is not installed: there is no Python at /nonexistent/python (docs/SETUP.md §23).'; throw e; };
await aloudSample('af_heart'); await settle();
out.msg = aloud.sampleMsg; out.state = aloud.state; out.lost = aloud.lost;
answer = (path, body) => ({ clips: [{ id: 'x', part: 'sample', text: 'T' }] }); clipFails = { x: { status: 503, detail: 'The reading voice did not make this sentence in 30 s.' } };
await aloudSample('af_heart'); await settle();
out.clip = aloud.sampleMsg; out.state2 = aloud.state;
live(); const n = calls.length, plays = audio.plays.length, seq = aloud.seq;
await aloudSample('bf_emma'); await settle();
out.live = { calls: calls.length - n, plays: audio.plays.length - plays, seq: aloud.seq - seq, state: aloud.state };
console.log(JSON.stringify(out));""")
    assert r["msg"] == "Speech is not installed: there is no Python at /nonexistent/python (docs/SETUP.md §23)."
    assert r["state"] == "off" and r["lost"] == ""
    assert r["clip"] == "The reading voice did not make this sentence in 30 s." and r["state2"] == "off"
    assert r["live"] == {"calls": 0, "plays": 0, "seq": 0, "state": "waiting"}


def test_the_voices_are_asked_for_and_the_sentence_under_the_switch_is_the_servers():
    r = _run("""
const out = {};
answer = path => path === '/api/aloud/voices' ? { voices: ['bf_emma', 'af_heart'], voice: 'af_heart', why: null } : {};
const p = aloudVoices(); out.loading = { v: aloud.voices, ready: aloudSampleReady() };
await p; out.ready = { v: aloud.voices, ready: aloudSampleReady() };
answer = path => ({ voices: [], voice: 'af_heart', why: 'Speech is not installed.' });
await aloudVoices(); out.missing = { ready: aloudSampleReady() };
aloud.info = { enabled: false, why: 'Review aloud is off: switch it on in Settings → Review.' }; out.offMissing = aloudSettingsWhy();
aloud.info = { enabled: true, why: 'The reading voice stopped.' }; out.on = aloudSettingsWhy();
aloud.voices = { list: ['af_heart'], why: null }; aloud.info = { enabled: false, why: 'Review aloud is off: switch it on in Settings → Review.' }; out.off = aloudSettingsWhy();
answer = path => { const e = new Error('500'); e.status = 500; throw e; };
await aloudVoices(); out.failed = { v: aloud.voices, ready: aloudSampleReady() };
console.log(JSON.stringify(out));""")
    assert r["loading"] == {"v": {"list": None, "why": None}, "ready": False}
    assert r["ready"] == {"v": {"list": ["bf_emma", "af_heart"], "why": None}, "ready": True}
    assert r["missing"] == {"ready": False}
    assert r["offMissing"] == "Speech is not installed."      # off: what keeps speech from running, not "it is off" beside the switch
    assert r["on"] == "The reading voice stopped." and r["off"] == ""
    assert r["failed"]["ready"] is False and r["failed"]["v"]["list"] == [] and r["failed"]["v"]["why"]


# ---------- the fix pass after the whole-stage review (2026-11-21) ----------

DEFER = """
const pending = {};      // path -> [resolve, …] for the answers a test hands back by hand
const later = path => new Promise(res => (pending[path] = pending[path] || []).push(res));
"""


def test_a_late_answer_of_a_start_given_up_is_not_the_session():
    """Item 9: Start, Stop, Start inside one start round trip: the first start's late answer is ignored and the session
    it opened on the server is stopped; the second start's answer is the session."""
    r = _run(DEFER + """
answer = (path, body) => path === '/api/aloud/start' ? later(path) : path === '/api/aloud/speak' ? { key: body.key, clips: CLIPS } : {};
rp.view = item('t:1'); rp.drawn = 't:1';
aloudStart(); await settle();
await aloudStop('stopped'); await settle();
aloudStart(); await settle();
pending['/api/aloud/start'][0]({ session: { id: 1, device: 'Chrome on Linux' } }); await settle();
const out = { first: { state: aloud.state, session: aloud.session, speaks: speaks().length } };
pending['/api/aloud/start'][1]({ session: { id: 2, device: 'Chrome on Linux' } }); await settle();
out.second = { state: aloud.state, session: aloud.session && aloud.session.id, speaks: speaks().map(c => c.body) };
out.stops = calls.filter(c => c.path === '/api/aloud/stop').map(c => c.body);
console.log(JSON.stringify(out));""")
    assert r["first"] == {"state": "starting", "session": None, "speaks": 0}
    assert r["second"] == {"state": "speaking", "session": 2, "speaks": [{"session_id": 2, "key": "t:1"}]}
    assert r["stops"] == [{"session_id": 1, "why": "stopped"}]


def test_stop_while_starting_stops_the_session_its_answer_brings():
    """Item 11: Stop during `starting`: nothing is read, and the session the start opened is stopped when its answer comes."""
    r = _run(DEFER + """
answer = (path, body) => path === '/api/aloud/start' ? later(path) : {};
rp.view = item('t:1'); rp.drawn = 't:1';
aloudStart(); await settle();
const during = aloud.state;
await aloudStop('stopped'); await settle();
const stopsBefore = calls.filter(c => c.path === '/api/aloud/stop').length;
pending['/api/aloud/start'][0]({ session: { id: 5, device: 'Chrome on Linux' } }); await settle();
console.log(JSON.stringify({ during, stopsBefore, state: aloud.state, session: aloud.session, speaks: speaks().length,
  stops: calls.filter(c => c.path === '/api/aloud/stop').map(c => c.body), bar: aloudBarHtml() }));""")
    assert r["during"] == "starting" and r["stopsBefore"] == 0
    assert r["state"] == "off" and r["session"] is None and r["speaks"] == 0 and r["bar"] == ""
    assert r["stops"] == [{"session_id": 5, "why": "stopped"}]


def test_a_page_hidden_while_starting_pauses_instead_of_reading():
    """Item 10: the page went to the background while the start (or Resume's) was on its way: paused, nothing read."""
    r = _run(DEFER + """
answer = (path, body) => path === '/api/aloud/start' ? later(path) : path === '/api/aloud' ? later(path) : path === '/api/aloud/speak' ? { key: body.key, clips: CLIPS } : {};
rp.view = item('t:1'); rp.drawn = 't:1';
aloudStart(); await settle();
document.hidden = true; aloudPause('hidden');      // what visibilitychange does; nothing yet while starting
pending['/api/aloud/start'][0]({ session: { id: 3, device: 'Chrome on Linux' } }); await settle();
const out = { start: { state: aloud.state, session: aloud.session && aloud.session.id, speaks: speaks().length, plays: audio.plays.length } };
document.hidden = false;
aloudResume(); await settle();
document.hidden = true;
pending['/api/aloud'][0]({ enabled: true, ready: true, why: null, error: null, live: { id: 3, device: 'Chrome on Linux' } }); await settle();
out.resume = { state: aloud.state, session: aloud.session && aloud.session.id, speaks: speaks().length };
document.hidden = false;
aloudResume(); await settle();
pending['/api/aloud'][1]({ enabled: true, ready: true, why: null, error: null, live: { id: 3, device: 'Chrome on Linux' } }); await settle();
out.visible = { state: aloud.state, speaks: speaks().map(c => c.body) };
console.log(JSON.stringify(out));""")
    assert r["start"] == {"state": "paused", "session": 3, "speaks": 0, "plays": 1}      # the one play is the unlock's silence
    assert r["resume"] == {"state": "paused", "session": 3, "speaks": 0}
    assert r["visible"] == {"state": "speaking", "speaks": [{"session_id": 3, "key": "t:1"}]}


def test_a_speak_in_flight_when_the_next_item_comes_in_front_plays_only_the_newer():
    """Item 11: the older item's late answer plays nothing and is never reported read out."""
    r = _run(DEFER + """
const own = key => ({ key, clips: [{ id: key.slice(2) + 'a', part: 'say', text: key + ' says.' }, { id: key.slice(2) + 'q', part: 'question', text: 'Keep it?' }] });
const waits = {};
answer = (path, body) => path === '/api/aloud/speak' ? new Promise(res => { waits[body.key] = () => res(own(body.key)); }) : path === '/api/aloud/said' ? { said: true } : {};
live(); rp.view = item('t:1');
aloudFront('t:1'); await settle();
rp.view = item('t:2'); aloudFront('t:2'); await settle();
waits['t:2'](); await settle();
waits['t:1'](); await settle();
const out = { plays: audio.plays.slice(), key: aloud.key };
audio.onended(); await settle();
audio.onended(); await settle();
out.after = audio.plays.slice(); out.said = said().map(c => c.body.key); out.state = aloud.state;
console.log(JSON.stringify(out));""")
    assert r["plays"] == ["blob:2a"] and r["key"] == "t:2"
    assert r["after"] == ["blob:2a", "blob:2q"] and r["said"] == ["t:2"] and r["state"] == "waiting"


def test_read_again_reads_the_item_drawn_not_the_cursor_ahead():
    """Item 12: while a box has focus the View's cursor can be ahead of the screen; Read again reads what is drawn."""
    r = _run("""
live(); rp.view = item('t:2'); rp.drawn = 't:1';
aloudReadFront(); await settle();
const out = { ahead: speaks().map(c => c.body.key) };
rp.view = item('t:3'); rp.drawn = 't:3'; aloudReadFront(); await settle();
out.same = speaks().map(c => c.body.key);
for (const d of ['checkpoint:t:4', 'finished', null]) { rp.drawn = d; aloudReadFront(); await settle(); }
out.silent = speaks().length; out.state = aloud.state;
rp.drawn = 'end'; aloudReadFront(); await settle();      // the end is the ending's sentence (stage 4, task 10)
out.end = speaks().slice(2).map(c => c.body); aloud.state = 'waiting';
const settled = item('t:5'); delete settled.current.spoken; rp.view = settled; rp.drawn = 't:5'; aloudReadFront(); await settle();
out.unspoken = speaks().length;
console.log(JSON.stringify(out));""")
    assert r["ahead"] == ["t:1"] and r["same"] == ["t:1", "t:3"]
    assert r["silent"] == 2 and r["state"] == "waiting" and r["unspoken"] == 3
    assert r["end"] == [{"session_id": 7, "say": "end"}]


def test_the_start_button_stays_when_the_worker_failed_last_time_and_settings_says_why():
    """Item 2: `ready` is static; the worker's newest failure is `error`, shown under the switch, and the button stays."""
    r = _run("""
const out = {};
aloud.info = { enabled: true, ready: true, why: null, error: 'the reading voice could not start: no python' };
out.button = aloudStartHtml(); out.error = aloudSettingsError(); out.why = aloudSettingsWhy();
aloud.info = { enabled: true, ready: true, why: null, error: null }; out.none = aloudSettingsError();
console.log(JSON.stringify(out));""")
    assert 'data-aloud="start"' in r["button"]
    assert r["error"] == "The reading voice failed last time: the reading voice could not start: no python"
    assert r["why"] == "" and r["none"] == ""
    s = _fn("renderSettings")
    assert '<div class="hint warn aloud-why" id="aloud-error">${esc(aloudSettingsError())}</div>' in s
    assert "document.getElementById('aloud-error')" in _fn("aloudSettingsDrawn") and "aloudSettingsError()" in _fn("aloudSettingsDrawn")


def test_a_503_reads_get_aloud_again():
    r = _run("""
live(); rp.view = item('t:1'); clipFails = { a: { status: 503, detail: 'the reading voice took longer than 30 s' } };
answer = (path, body) => path === '/api/aloud/speak' ? { key: body.key, clips: CLIPS } : path === '/api/aloud' ? { enabled: true, ready: true, why: null, error: 'the reading voice took longer than 30 s' } : {};
aloudFront('t:1'); await settle();
console.log(JSON.stringify({ gets: calls.filter(c => c.path === '/api/aloud').length, error: aloud.info && aloud.info.error }));""")
    assert r == {"gets": 1, "error": "the reading voice took longer than 30 s"}


def test_the_clip_text_is_not_announced_and_the_silence_is_ten_milliseconds():
    """Item 13: the bar is the live region for the state word; the clip text the voice is saying is aria-hidden."""
    import base64
    import io
    import wave
    # C7: on the state word, not the bar; the one static live region is the page's own "Wait for the reply." under the box (B9)
    hint = '<div class="ahint" id="aloud-hint" role="status" hidden></div>'
    assert '<div class="aloud" id="aloud" hidden>' in HTML and hint in HTML and not re.search(r'<[^>!]*role="status"', HTML.replace(hint, ''))
    r = _run("""
live(); aloud.state = 'speaking'; aloud.last = 'Send the files.';
console.log(JSON.stringify({ bar: aloudBarHtml() }));""")
    assert '<span class="atext" aria-hidden="true">Send the files.</span>' in r["bar"]
    assert '<b class="aword" role="status">Reading</b>' in r["bar"] and r["bar"].count('role="status"') == 1
    m = re.search(r"\n  // (.*)\n  const SILENT_WAV = 'data:audio/wav;base64,([^']+)'", JS)
    with wave.open(io.BytesIO(base64.b64decode(m.group(2)))) as w:
        ms = 1000 * w.getnframes() / w.getframerate()
    assert ms == 10 and m.group(1).startswith("Ten milliseconds of silence")


# ---------- Review aloud, part 3, task 9: the page listens ----------
# With `listen` on, the start tap asks for the microphone; once the detector is loaded the page listens whenever it is
# not speaking (half-duplex), sends a finished utterance up as PCM16, plays the server's reply before the next item and
# lets a tap win over a clip in flight. The detector, the microphone and the audio context are the fakes in STUBS.

LISTEN = """
const sleep = ms => new Promise(r => setTimeout(r, ms));
const SESSION = { session: { id: 7, device: 'Chrome on Linux' } };
let sayAnswer = body => ({ turn: { seq: body.seq, how: 'noise', what: null, heard: null }, reply: [], question: null, reread: false, pause: false, stop: false, applied: null, tray: null, pass: undefined });
const routes = (path, body) => path === '/api/aloud/start' ? SESSION : path === '/api/aloud/speak' ? { key: body.key || null, clips: body.key ? CLIPS.map(c => Object.assign({}, c, { id: body.key.slice(2) + c.id })) : [{ id: 'p', part: 'said', text: 'Paused.' }] }
  : path === '/api/aloud/said' ? { said: true } : path === '/api/aloud/say' ? sayAnswer(body) : path === '/api/aloud/stop' ? { stopped: true } : {};
answer = routes;
// Started with the microphone, the item read to its end and the echo's tail passed: listening.
async function listening(key) {
  aloud.info = { ready: true, listen: true };
  rp.view = item(key || 't:1'); rp.drawn = key || 't:1';
  await aloudStart(); await settle();
  for (let i = 0; i < 3; i++) { audio.onended(); await settle(); }
  await sleep(ALOUD_EAR.echoTailMs + 40);
}
// One utterance as the detector hands it over: speech starts, speech ends.
async function utter(f32) { vadOpts.onSpeechStart(); vadOpts.onSpeechEnd(f32 || new Float32Array([0.1, -0.1])); await settle(); }
const says = () => calls.filter(c => c.path === '/api/aloud/say').map(c => c.body);
"""


def test_the_microphone_is_asked_inside_the_start_tap():
    start = _fn("aloudStart")
    assert start.index("aloudMicAsk()") < start.index("await")
    resume = _fn("aloudResume")
    assert resume.index("aloudMicAsk()") < resume.index("await")
    ask = _fn("aloudMicAsk")
    assert "getUserMedia(" in ask and "new AudioContext()" in ask and "aloud.info.listen" in ask
    assert "await" not in ask
    r = _run(DEFER + LISTEN + """
answer = (path, body) => path === '/api/aloud/start' ? later(path) : routes(path, body);
aloud.info = { ready: true, listen: true }; rp.view = item('t:1'); rp.drawn = 't:1';
const p = aloudStart();
const sync = { gum: gumCalls, ctx: ctxs.length, args: gumArgs };      // before anything the start awaits has come back
pending['/api/aloud/start'][0](SESSION); await p; await settle();
const out = { sync, mic: aloud.mic, scripts: scripts.slice() };
await aloudStop('stopped'); await settle();
aloud.info = { ready: true, listen: false }; answer = routes;
const n = gumCalls;
await aloudStart(); await settle();
out.off = { gum: gumCalls - n, mic: aloud.mic, state: aloud.state };
console.log(JSON.stringify(out));""")
    assert r["sync"]["gum"] == 1 and r["sync"]["ctx"] == 1
    assert r["sync"]["args"] == {"audio": {"echoCancellation": True, "noiseSuppression": True, "autoGainControl": True, "channelCount": 1}}
    assert r["mic"] == "open" and r["scripts"] == ["/vendor/vad/0.0.31/bundle.min.js"]
    # Listening off (GET /api/aloud's `listen` false): exactly stage 2, no microphone asked for.
    assert r["off"] == {"gum": 0, "mic": "", "state": "speaking"}


def test_it_listens_only_when_it_is_not_speaking():
    r = _run(LISTEN + """
aloud.info = { ready: true, listen: true }; rp.view = item('t:1'); rp.drawn = 't:1';
await aloudStart(); await settle();
ops.length = 0;
for (let i = 0; i < 3; i++) { audio.onended(); await settle(); }
const out = { atEnd: aloud.state, startedAtEnd: ops.includes('start') };
await sleep(ALOUD_EAR.echoTailMs + 40);
out.after = { state: aloud.state, ops: ops.slice(), bar: aloudBarHtml() };
ops.length = 0;
rp.view = item('t:2'); rp.drawn = 't:2';
aloudSpeak('t:2'); await settle();
out.speak = ops.slice(); out.state2 = aloud.state;
await sleep(ALOUD_EAR.echoTailMs + 40);
out.whileReading = ops.filter(o => o === 'start').length;
console.log(JSON.stringify(out));""")
    assert r["atEnd"] == "listening" and r["startedAtEnd"] is False      # the echo's tail first
    a = r["after"]
    assert a["state"] == "listening" and "Listening…" in a["bar"]
    # The item was reported read out before the detector started (a spoken decision needs it), then the detector ran.
    assert a["ops"].index("/api/aloud/said") < a["ops"].index("start")
    assert r["speak"].index("pause") < r["speak"].index("play") and r["state2"] == "speaking"
    assert r["whileReading"] == 0


def test_a_microphone_granted_while_a_clip_plays_starts_nothing_until_the_owners_turn():
    r = _run(LISTEN + """
gumHold = true;
aloud.info = { ready: true, listen: true }; rp.view = item('t:1'); rp.drawn = 't:1';
await aloudStart(); await settle();
const playing = !audio.paused;
gumGive(); await settle(); await sleep(ALOUD_EAR.echoTailMs + 40);
const out = { playing, mic: aloud.mic, whilePlaying: ops.filter(o => o === 'start').length, state: aloud.state };
for (let i = 0; i < 3; i++) { audio.onended(); await settle(); }
await sleep(ALOUD_EAR.echoTailMs + 40);
out.after = { starts: ops.filter(o => o === 'start').length, state: aloud.state };
console.log(JSON.stringify(out));""")
    assert r == {"playing": True, "mic": "open", "whilePlaying": 0, "state": "speaking", "after": {"starts": 1, "state": "listening"}}


def test_an_utterance_goes_up_as_pcm16():
    r = _run(LISTEN + """
const b64 = aloudPcm16(new Float32Array([0, 0.5, -1, 1, 2]));
const buf = Buffer.from(b64, 'base64');
const ints = Array.from(new Int16Array(buf.buffer, buf.byteOffset, buf.length / 2));
await listening('t:1');
const before = ops.length;
await utter(new Float32Array([0, 0.5, -1, 1, 2]));
const out = { ints, says: says(), state: aloud.state, word: aloudBarHtml(), after: ops.slice(before) };
console.log(JSON.stringify(out));""")
    assert r["ints"] == [0, 16384, -32768, 32767, 32767]
    said = r["says"][0]
    assert ALOUD_EAR_ECHO_MS <= said.pop("after_ms") < 5000 and said.pop("tail") == "Keep it?"      # B1: the app's last words and how long since
    assert r["says"] == [{"session_id": 7, "seq": 1, "front": "t:1", "pcm": base64.b64encode(struct.pack("<5h", 0, 16384, -32768, 32767, 32767)).decode()}]
    # The detector paused while the turn is on its way (the answer then says where to go).
    assert "/api/aloud/say" in r["after"] and "pause" in r["after"] and "start" not in r["after"][:r["after"].index("pause")]


def test_short_answers_end_after_half_a_second():
    r = _run(LISTEN + """
await listening('t:1');
const real = aloudEndNow;
let ends = 0;
aloudEndNow = () => { ends++; aloud.ending = true; };      // as the real one: once per utterance
for (let i = 0; i < 10; i++) aloudFrame({ isSpeech: 0.9 });
for (let i = 0; i < 16; i++) aloudFrame({ isSpeech: 0.05 });
const out = { short: ends };
aloud.speech = aloud.quiet = aloud.frames = 0; aloud.ending = false;
for (let i = 0; i < 60; i++) aloudFrame({ isSpeech: 0.9 });
for (let i = 0; i < 16; i++) aloudFrame({ isSpeech: 0.05 });
out.long = ends;
aloud.speech = aloud.quiet = aloud.frames = 0; aloud.ending = false;
for (let i = 0; i < Math.ceil(ALOUD_EAR.maxUtteranceMs / 32); i++) aloudFrame({ isSpeech: 0.9 });
out.max = ends;
// The real one: the open utterance is submitted by the pause and goes up.
aloudEndNow = real; aloud.speech = aloud.quiet = aloud.frames = 0; aloud.ending = false;
vadOpts.onSpeechStart(); vads[0].pending = new Float32Array(3200);
for (let i = 0; i < 10; i++) aloudFrame({ isSpeech: 0.9 });
for (let i = 0; i < 16; i++) aloudFrame({ isSpeech: 0.05 });
await settle();
out.sent = says().map(b => b.seq); out.state = aloud.state;
console.log(JSON.stringify(out));""")
    assert r["short"] == 1 and r["long"] == 1 and r["max"] == 2
    assert r["sent"] == [1]


def test_a_press_while_hearing_wins():
    r = _run(DEFER + LISTEN + """
await listening('t:1');
sayAnswer = body => later('/api/aloud/say');
await utter();
const out = { hearing: aloud.state, bar: aloudBarHtml() };
const plays = audio.plays.length;
aloudPress({ type: 'pointerdown', target: optEl('done') });      // a press the server counts (a Review option in the panel; B5)
out.afterPress = aloud.state; out.aborted = calls.filter(c => c.path === '/api/aloud/say')[0].signal.aborted;
pending['/api/aloud/say'][0]({ turn: { seq: 1, how: 'matched', what: 'keep', heard: 'keep' }, reply: [{ id: 'k', part: 'reply', text: 'Kept.' }],
  question: null, reread: false, pause: false, stop: false, applied: null, tray: { rev: 3, entries: [] }, pass: item('t:2') });
await settle();
out.plays = audio.plays.length - plays; out.passAnswers = passAnswers.length; out.trayAnswers = trayAnswers.length; out.state = aloud.state;
console.log(JSON.stringify(out));""")
    assert r["hearing"] == "hearing" and "One moment" in r["bar"]
    assert r["afterPress"] == "listening" and r["aborted"] is True
    assert r == dict(r, plays=0, passAnswers=0, trayAnswers=0)


@pytest.mark.parametrize("press", ["{ type: 'pointerdown', target: node(['button', '.card']) }",
                                   "{ type: 'pointerdown', target: optEl('list') }",
                                   "{ type: 'keydown', key: ' ', target: node(['body']) }"])
def test_a_press_the_server_does_not_count_leaves_the_answer_to_be_drawn(press):
    """B5: while hearing, only a press the server counts drops the turn's answer on the page; any other press leaves it to
    be drawn and said, as the server takes the turn."""
    r = _run(DEFER + LISTEN + f"""
await listening('t:1');
sayAnswer = body => later('/api/aloud/say');
await utter();
aloudPress({press});
const out = {{ afterPress: aloud.state, turn: aloud.turn, aborted: calls.filter(c => c.path === '/api/aloud/say')[0].signal.aborted }};
pending['/api/aloud/say'][0]({{ turn: {{ seq: 1, how: 'matched', what: 'done', heard: 'done' }}, reply: [{{ id: 'd', part: 'reply', text: 'Done.' }}],
  question: null, reread: false, pause: false, stop: false, applied: null, tray: {{ rev: 3, entries: [] }}, pass: undefined }});
await settle();
out.plays = audio.plays.slice(-1); out.trayAnswers = trayAnswers.length;
console.log(JSON.stringify(out));""")
    assert r["afterPress"] == "hearing" and r["turn"] == 1 and r["aborted"] is False
    assert r["plays"] == ["blob:d"] and r["trayAnswers"] == 1


def test_a_reply_is_said_before_the_next_item():
    r = _run(LISTEN + """
await listening('t:1');
// The page draws the answer's pass as it does (passAnswer → render → wire → aloudFront when a new item came in front).
passAnswer = p => { passAnswers.push(p); rp.view = p; if (p.cursor_key !== rp.drawn) { rp.drawn = p.cursor_key; aloudFront(p.cursor_key); } };
sayAnswer = body => ({ turn: { seq: body.seq, how: 'matched', what: 'keep', heard: 'keep' }, reply: [{ id: 'k', part: 'reply', text: 'Kept.' }],
  question: null, reread: false, pause: false, stop: false, applied: null, tray: { rev: 3, entries: [] }, pass: item('t:2') });
const plays = audio.plays.length;
await utter();
const out = { first: audio.plays.slice(plays), state: aloud.state, key: aloud.key, tray: trayAnswers.length };
audio.onended(); await settle();
out.second = audio.plays.slice(plays);
out.speaks = speaks().map(c => c.body.key);
console.log(JSON.stringify(out));""")
    assert r["first"] == ["blob:k"] and r["state"] == "speaking" and r["key"] == "t:2" and r["tray"] == 1
    assert r["second"] == ["blob:k", "blob:2a"]
    assert r["speaks"][-1] == "t:2"


def test_a_reply_without_a_move_is_played_and_then_it_listens():
    r = _run(LISTEN + """
await listening('t:1');
const out = {};
const turn = (how, extra) => body => Object.assign({ turn: { seq: body.seq, how, what: null, heard: 'buy <milk>' }, reply: [], question: null, reread: false, pause: false, stop: false, applied: null, tray: null, pass: item('t:1') }, extra || {});
// noise: nothing said, back to listening
let plays = audio.plays.length; sayAnswer = turn('noise');
await utter(); await sleep(ALOUD_EAR.echoTailMs + 40);
out.noise = { plays: audio.plays.length - plays, state: aloud.state };
// not understood: the reply is played, then the bar says what was heard (escaped)
plays = audio.plays.length; sayAnswer = turn('not_understood', { reply: [{ id: 'nu', part: 'reply', text: 'I heard it.' }] });
await utter();
out.nu1 = { plays: audio.plays.slice(plays), state: aloud.state, bar: aloudBarHtml() };
audio.onended(); await settle(); await sleep(ALOUD_EAR.echoTailMs + 40);
out.nu2 = { state: aloud.state, bar: aloudBarHtml() };
// asked: the question kept, the state asking
sayAnswer = turn('asked', { reply: [{ id: 'q', part: 'reply', text: 'Did you say done?' }], question: { seq: 3, ask: 'Did you say done?' } });
await utter(); audio.onended(); await settle();
out.asked = { state: aloud.state, question: aloud.question, bar: aloudBarHtml() };
await sleep(ALOUD_EAR.echoTailMs + 40);
// noise and dropped leave the question asked as it stands (the server keeps it), and say nothing
plays = audio.plays.length; sayAnswer = turn('noise');
await utter(); await sleep(ALOUD_EAR.echoTailMs + 40);
out.noiseAsked = { plays: audio.plays.length - plays, state: aloud.state };
sayAnswer = turn('dropped');
await utter(); await sleep(ALOUD_EAR.echoTailMs + 40);
out.dropped = { plays: audio.plays.length - plays, state: aloud.state };
// a lapsed question (a tapped answer, task 10): its sentence is said and the question is gone
sayAnswer = body => Object.assign(turn('dropped')(body), { turn: { seq: body.seq, how: 'dropped', what: 'lapsed', heard: null }, reply: [{ id: 'lp', part: 'reply', text: 'That question has lapsed.' }] });
await utter(); audio.onended(); await settle();
out.lapsed = { plays: audio.plays.slice(-1), state: aloud.state, question: aloud.question };
console.log(JSON.stringify(out));""")
    assert r["noise"] == {"plays": 0, "state": "listening"}
    assert r["nu1"]["plays"] == ["blob:nu"] and r["nu1"]["state"] == "speaking" and "I heard it." in r["nu1"]["bar"]
    assert r["nu2"]["state"] == "listening" and "Heard “buy &lt;milk&gt;”" in r["nu2"]["bar"]
    assert r["asked"]["state"] == "asking" and r["asked"]["question"] == {"seq": 3, "ask": "Did you say done?"} and "Yes or no?" in r["asked"]["bar"]
    assert r["noiseAsked"] == {"plays": 0, "state": "asking"} and r["dropped"] == {"plays": 0, "state": "asking"}
    assert r["lapsed"] == {"plays": ["blob:lp"], "state": "listening", "question": None}


def test_a_failed_turn_says_so_and_listens_again():
    r = _run(LISTEN + """
await listening('t:1');
const out = {};
const fail = (status, detail, extra) => body => { const e = new Error(status ? String(status) : 'Failed to fetch'); if (status) e.status = status; else e.network = true; if (detail) e.detail = detail; e.body = Object.assign({ detail }, extra || {}); throw e; };
sayAnswer = fail(503, 'The listening model did not answer.');
await utter(); await sleep(ALOUD_EAR.echoTailMs + 40);
out.ear = { state: aloud.state, bar: aloudBarHtml(), gets: calls.filter(c => c.path === '/api/aloud').length };
sayAnswer = fail(0);
await utter(); await sleep(ALOUD_EAR.echoTailMs + 40);
out.net = { state: aloud.state, bar: aloudBarHtml() };
sayAnswer = fail(500, 'Review aloud could not finish that; something may have been staged or moved, so look at Review before going on.');
await utter(); await settle(); await sleep(20);
out.server = { state: aloud.state, polls: polls.length, rereads: rereads.length, bar: aloudBarHtml() };
sayAnswer = fail(409, 'not live', { why: 'taken_over', live: { id: 9, device: 'iPhone' } });
await utter(); await settle();
out.lost = { state: aloud.state, lost: aloud.lost, live: tracks.filter(t => t.readyState === 'live').length };
console.log(JSON.stringify(out));""")
    assert r["ear"]["state"] == "listening" and "Could not hear that: The listening model did not answer." in r["ear"]["bar"] and r["ear"]["gets"] == 1
    assert r["net"]["state"] == "listening" and "Could not hear that: no network" in r["net"]["bar"]
    assert r["server"]["polls"] == 1 and r["server"]["rereads"] == 1 and "Could not hear that: Review aloud could not finish that" in r["server"]["bar"]
    assert r["lost"] == {"state": "off", "lost": "Review aloud moved to iPhone", "live": 0}


def test_stop_pause_and_read_again_come_after_the_reply():
    r = _run(LISTEN + """
const out = {};
const turn = extra => body => Object.assign({ turn: { seq: body.seq, how: 'matched', what: 'x', heard: 'x' }, reply: [{ id: 'r' + body.seq, part: 'reply', text: 'Fine.' }], question: null, reread: false, pause: false, stop: false, applied: null, tray: null, pass: item('t:1') }, extra);
await listening('t:1');
sayAnswer = turn({ reread: true });
await utter(); const n = speaks().length; audio.onended(); await settle();
out.reread = { speaks: speaks().length - n, key: speaks().slice(-1)[0].body.key, state: aloud.state };
for (let i = 0; i < 3; i++) { audio.onended(); await settle(); } await sleep(ALOUD_EAR.echoTailMs + 40);
sayAnswer = turn({ pause: true });
await utter(); out.pauseBefore = aloud.state; audio.onended(); await settle();
out.pause = { state: aloud.state, live: tracks.filter(t => t.readyState === 'live').length, last: ops.filter(o => o === 'start' || o === 'pause').slice(-1)[0] };
await aloudResume(); await settle();
for (let i = 0; i < 3; i++) { audio.onended(); await settle(); } await sleep(ALOUD_EAR.echoTailMs + 40);
out.resumed = { state: aloud.state, gum: gumCalls };
sayAnswer = turn({ stop: true });
await utter(); audio.onended(); await settle();
out.stop = { state: aloud.state, stops: calls.filter(c => c.path === '/api/aloud/stop').map(c => c.body.why), live: tracks.filter(t => t.readyState === 'live').length };
console.log(JSON.stringify(out));""")
    assert r["reread"] == {"speaks": 1, "key": "t:1", "state": "speaking"}
    assert r["pauseBefore"] == "speaking"
    assert r["pause"] == {"state": "paused", "live": 1, "last": "pause"}      # the stream kept, the detector paused
    assert r["resumed"] == {"state": "listening", "gum": 1}                    # a live stream is not asked for again
    assert r["stop"] == {"state": "off", "stops": ["stopped"], "live": 0}


def test_a_spoken_apply_is_read_in_as_the_pages_own():
    r = _run(LISTEN + """
await listening('t:1');
rp.lastApply = 5;
sayAnswer = body => ({ turn: { seq: body.seq, how: 'answered', what: 'yes', heard: 'yes' }, reply: [{ id: 'ap', part: 'reply', text: 'Applied.' }], question: null,
  reread: false, pause: false, stop: false, applied: { batch_id: 42 }, tray: { rev: 9, entries: [] }, pass: null });
await utter();
console.log(JSON.stringify({ lastBatch, lastApply: rp.lastApply, applies: spokenApplies.length, tray: trayAnswers.length, pass: passAnswers, rereads }));""")
    assert r == {"lastBatch": 42, "lastApply": 42, "applies": 1, "tray": 1, "pass": [], "rereads": [True]}      # B4: read with GET, never begun


def test_a_refused_microphone_keeps_reading():
    out = {}
    for kind, setup, sentence in (
            ("refused", "gumFail = Object.assign(new Error('no'), { name: 'NotAllowedError' });", "The microphone was refused: answer by tapping or typing."),
            ("missing", "navigator.mediaDevices = undefined;", "No microphone here: answer by tapping or typing."),
            ("failed", "scriptFail = true;", "Listening could not start: the detector did not load.")):
        # The start's answer comes after the microphone's (as in Chromium): the start's own draw must not use the sentence up.
        r = _run(DEFER + LISTEN + setup + """
answer = (path, body) => path === '/api/aloud/start' ? later(path) : routes(path, body);
aloud.info = { ready: true, listen: true }; rp.view = item('t:1'); rp.drawn = 't:1';
const started = aloudStart(); await settle();
pending['/api/aloud/start'][0](SESSION); await started; await settle();
for (let i = 0; i < 3; i++) { audio.onended(); await settle(); }
await sleep(ALOUD_EAR.echoTailMs + 40);
const out = { state: aloud.state, mic: aloud.mic, bar: aloudBarHtml(), plays: audio.plays.length, live: tracks.filter(t => t.readyState === 'live').length, ctx: ctxs.map(c => c.state) };
rp.view = item('t:2'); rp.drawn = 't:2'; aloudFront('t:2'); await settle();
for (let i = 0; i < 3; i++) { audio.onended(); await settle(); }
out.next = { state: aloud.state, bar: aloudBarHtml(), says: says().length };
console.log(JSON.stringify(out));""")
        assert r["state"] == "waiting" and r["mic"] == kind and r["plays"] == 4, kind      # the silence and the item's three clips
        assert r["bar"].count(sentence) == 1 and "Your turn" in r["bar"], kind
        assert r["live"] == 0 and all(c == "closed" for c in r["ctx"]), kind
        assert r["next"]["state"] == "waiting" and sentence not in r["next"]["bar"] and r["next"]["says"] == 0, kind
        out[kind] = r
    assert out["missing"]["ctx"] == [] or out["missing"]["ctx"] == ["closed"]


def test_the_microphone_closes_whenever_review_aloud_ends():
    r = _run(DEFER + LISTEN + """
const out = {};
const closed = () => ({ live: tracks.filter(t => t.readyState === 'live').length, destroyed: vads.every(v => v.destroyed), ctx: ctxs.every(c => c.state === 'closed'), mic: aloud.mic });
await listening('t:1'); await aloudStop('stopped'); await settle(); out.stop = closed();
await listening('t:1'); aloudLost({ id: 9, device: 'iPhone' }, 'elsewhere'); await settle(); out.lost = closed();
await listening('t:1'); await aloudStop('closed'); await settle(); out.pagehide = closed();
await listening('t:1'); await aloudStop('left'); await settle(); out.left = closed();
// A start that fails: the microphone asked for in the tap is let go when its stream arrives.
answer = (path, body) => { if (path === '/api/aloud/start') { const e = new Error('400'); e.status = 400; e.detail = 'Review aloud is off.'; throw e; } return routes(path, body); };
aloud.info = { ready: true, listen: true };
await aloudStart(); await settle(); await sleep(20);
out.failed = closed(); out.failedState = aloud.state;
console.log(JSON.stringify(out));""")
    for k in ("stop", "lost", "pagehide", "left", "failed"):
        assert r[k] == {"live": 0, "destroyed": True, "ctx": True, "mic": ""}, k
    assert r["failedState"] == "off"
    for name in ("aloudEnd",):
        assert "aloudMicClose()" in _fn(name)
    close = _fn("aloudMicClose")
    assert ".destroy()" in close and ".stop()" in close and ".close()" in close


def test_the_detector_loads_only_from_the_vendor_folder_once():
    assert JS.count("/vendor/vad/") == 1 and "const ALOUD_VAD = '/vendor/vad/0.0.31/';" in JS
    users = {n for n in re.findall(r"\n  (?:async )?function (\w+)\(", JS) if "ALOUD_VAD" in _fn(n)}
    assert users == {"aloudMicOpen", "aloudVadScript"}
    assert "vendor" not in HTML and "vendor/vad" not in (WEB / "sw.js").read_text(encoding="utf-8")
    assert "vendor" not in " ".join(api.STAMPED)
    r = _run(LISTEN + """
await listening('t:1'); await aloudStop('stopped'); await settle();
await listening('t:1');
const o = vadOpts;
console.log(JSON.stringify({ scripts, opts: { model: o.model, base: o.baseAssetPath, wasm: o.onnxWASMBasePath, startOnLoad: o.startOnLoad, submit: o.submitUserSpeechOnPause,
  minSpeechMs: o.minSpeechMs, preSpeechPadMs: o.preSpeechPadMs, redemptionMs: o.redemptionMs, pos: o.positiveSpeechThreshold, neg: o.negativeSpeechThreshold,
  ctx: o.audioContext === ctxs[ctxs.length - 1], same: (await o.getStream()) === (await o.resumeStream()), fns: ['onSpeechStart', 'onSpeechEnd', 'onVADMisfire', 'onFrameProcessed'].every(k => typeof o[k] === 'function') },
  pauseKeeps: (await o.pauseStream(await o.getStream()), tracks[tracks.length - 1].readyState) }));""")
    assert r["scripts"] == ["/vendor/vad/0.0.31/bundle.min.js"]      # added once, however many starts
    assert r["opts"] == {"model": "v5", "base": "/vendor/vad/0.0.31/", "wasm": "/vendor/vad/0.0.31/", "startOnLoad": False, "submit": True,
                         "minSpeechMs": 128, "preSpeechPadMs": 320, "redemptionMs": 1100, "pos": 0.3, "neg": 0.25, "ctx": True, "same": True, "fns": True}
    assert r["pauseKeeps"] == "live"


def test_the_hooks_are_still_the_two():
    # Stage 2's pins (test_the_hooks_sit_in_the_one_path) hold; listening adds no third way in.
    outside = re.sub(r"\n  (?:async )?function aloud\w*\([^\n]*\n(?:    [^\n]*\n|\n)*?  \}", "", JS)
    assert outside.count("aloudPress(") == 2      # the capture-phase pointerdown and Review's keydown
    assert outside.count("aloudFront(") == 1 and "aloudFront(rp.drawn)" in outside      # wire()'s new item in front
    # The session never makes typingNow() true; the typed box's text counts only while its row is shown (task 10).
    assert "aloud" not in _fn("typingNow").replace("aloudTypedOpen() ? draft.aloudType : ''", "")
    assert "aloud.turn" in _fn("followTick")      # no follow read while a turn's own answer is awaited
    press = _fn("aloudPress")
    assert "aloud.turn = 0" in press and "aloud.discard = true" in press and "aloud.question = null" in press


def test_the_typed_box_waits_outside_the_redrawn_bar():
    assert '<div class="aloud" id="aloud" hidden><div id="aloud-row"></div><form id="aloud-typed" hidden>' in HTML
    assert ('<input id="aloud-type" autocomplete="off" enterkeyhint="send" maxlength="300" placeholder="Type an answer: keep, done, later friday…" '
            'aria-label="Type an answer"></form><div class="ahint" id="aloud-hint" role="status" hidden></div></div>') in HTML
    b = _fn("aloudBar")
    assert "getElementById('aloud-row')" in b and "row.innerHTML = html" in b
    assert "aloud-type" in _fn("aloudUtterance")      # an utterance while the typed box has focus is not sent
    r = _run(LISTEN + """
await listening('t:1');
document.activeElement = { id: 'aloud-type' };
await utter();
console.log(JSON.stringify({ says: says().length, state: aloud.state }));""")
    assert r == {"says": 0, "state": "listening"}


def test_the_listening_words_and_buttons():
    r = _run("""
const out = {};
live(); aloud.last = 'Keep it?';
for (const st of ['listening', 'hearing', 'asking']) { aloud.state = st; out[st] = aloudBarHtml(); }
aloud.state = 'listening'; aloud.heard = 'mumble'; out.heard = aloudBarHtml();
aloud.note = 'Could not hear that: no network'; out.note = aloudBarHtml();
console.log(JSON.stringify(out));""")
    assert "Listening…" in r["listening"] and "One moment" in r["hearing"] and "Yes or no?" in r["asking"]
    for st in ("listening", "asking"):
        assert "Read again" in r[st] and 'data-aloud="pause"' in r[st] and 'data-aloud="stop"' in r[st]
    assert 'data-aloud="pause"' in r["hearing"] and "Read again" not in r["hearing"]
    assert "Heard “mumble”" in r["heard"] and "Heard" not in r["note"]
    # The page's own sentence is not said by the voice: announced (not aria-hidden) and wrapped, never cut.
    assert '<span class="atext anote" role="status">Could not hear that: no network</span>' in r["note"]
    assert ".aloud .atext.anote { white-space: normal;" in (WEB / "app.css").read_text(encoding="utf-8")
    css = (WEB / "app.css").read_text(encoding="utf-8")
    for st in ("listening", "hearing", "asking"):
        assert f".aloud.st-{st} .adot" in css, st


# ---------- Task 9, fix round 1 (the task review and the lead's rulings 14 and 15) ----------

# The page draws an answer's pass as it does: passAnswer → render → wire → aloudFront when a new item came in front.
DRAWS = """
passAnswer = p => { passAnswers.push(p); rp.view = p; if (p && p.cursor_key !== rp.drawn) { rp.drawn = p.cursor_key; aloudFront(p.cursor_key); } };
const moved = extra => body => Object.assign({ turn: { seq: body.seq, how: 'matched', what: 'x', heard: 'x' }, reply: [{ id: 'r' + body.seq, part: 'reply', text: 'Fine.' }],
  question: null, reread: false, pause: false, stop: false, applied: null, tray: null, pass: item('t:2') }, extra || {});
const liveTracks = () => tracks.filter(t => t.readyState === 'live').length;
const spoke = key => speaks().filter(c => c.body.key === key).length;
"""


def test_a_spoken_stop_after_a_move_is_not_lost():
    """A (review, Important): `stop` on an answer whose pass moved: the reply is said, the new item is not read, and it stops."""
    r = _run(LISTEN + DRAWS + """
await listening('t:1');
sayAnswer = moved({ stop: true, reply: [{ id: 'st', part: 'reply', text: 'Review aloud stopped.' }] });
await utter();
const out = { during: { state: aloud.state, last: audio.plays.slice(-1)[0], t2: spoke('t:2') } };
audio.onended(); await settle(); await sleep(ALOUD_EAR.echoTailMs + 40);
out.after = { state: aloud.state, t2: spoke('t:2'), live: liveTracks(), stops: calls.filter(c => c.path === '/api/aloud/stop').map(c => c.body.why), drawn: rp.drawn };
console.log(JSON.stringify(out));""")
    assert r["during"] == {"state": "speaking", "last": "blob:st", "t2": 0}
    assert r["after"] == {"state": "off", "t2": 0, "live": 0, "stops": ["stopped"], "drawn": "t:2"}


def test_a_spoken_pause_after_a_move_is_not_lost():
    r = _run(LISTEN + DRAWS + """
await listening('t:1');
sayAnswer = moved({ pause: true });
await utter();
const out = { during: { state: aloud.state, t2: spoke('t:2') } };
audio.onended(); await settle(); await sleep(ALOUD_EAR.echoTailMs + 40);
out.after = { state: aloud.state, t2: spoke('t:2'), live: liveTracks(), last: ops.filter(o => o === 'start' || o === 'pause').slice(-1)[0] };
console.log(JSON.stringify(out));""")
    assert r["during"] == {"state": "speaking", "t2": 0}
    assert r["after"] == {"state": "paused", "t2": 0, "live": 1, "last": "pause"}


def test_read_again_after_a_move_reads_the_new_front_after_the_reply():
    r = _run(LISTEN + DRAWS + """
await listening('t:1');
sayAnswer = moved({ reread: true });
await utter();
const out = { during: { state: aloud.state, t2: spoke('t:2'), last: audio.plays.slice(-1)[0] } };
audio.onended(); await settle();
out.after = { state: aloud.state, t2: spoke('t:2'), key: aloud.key, last: audio.plays.slice(-1)[0] };
console.log(JSON.stringify(out));""")
    assert r["during"] == {"state": "speaking", "t2": 0, "last": "blob:r1"}
    assert r["after"] == {"state": "speaking", "t2": 1, "key": "t:2", "last": "blob:2a"}


def test_a_page_hidden_a_minute_lets_the_microphone_go_and_resume_asks_again_in_the_tap():
    """B (ruling 14): hidden for hiddenCloseMs closes the microphone while Review aloud stays paused; back before that keeps it;
    Resume after the close asks for the microphone inside its tap."""
    assert "hiddenCloseMs: 60000" in JS and "sayTimeoutMs: 25000" in JS
    assert "document.addEventListener('visibilitychange', () => aloudHidden(document.hidden));" in JS
    r = _run(LISTEN + DRAWS + """
ALOUD_EAR.hiddenCloseMs = 60;
await listening('t:1');
const out = {};
document.hidden = true; aloudHidden(true); await settle();
out.hidden = { state: aloud.state, live: liveTracks(), mic: aloud.mic };
await sleep(120);
out.closed = { state: aloud.state, live: liveTracks(), mic: aloud.mic, destroyed: vads.every(v => v.destroyed), ctx: ctxs.every(c => c.state === 'closed') };
document.hidden = false; aloudHidden(false);
const n = gumCalls;
const p = aloudResume();
out.inTap = gumCalls - n;
await p; await settle();
for (let i = 0; i < 3; i++) { audio.onended(); await settle(); }
await sleep(ALOUD_EAR.echoTailMs + 40);
out.resumed = { state: aloud.state, mic: aloud.mic, live: liveTracks() };
// Back before the minute: still paused, so the microphone is let go at the minute all the same (C6: any pause).
document.hidden = true; aloudHidden(true); await sleep(20);
document.hidden = false; aloudHidden(false); await sleep(120);
out.back = { state: aloud.state, live: liveTracks(), mic: aloud.mic };
console.log(JSON.stringify(out));""")
    assert r["hidden"] == {"state": "paused", "live": 1, "mic": "open"}
    assert r["closed"] == {"state": "paused", "live": 0, "mic": "", "destroyed": True, "ctx": True}
    assert r["inTap"] == 1
    assert r["resumed"] == {"state": "listening", "mic": "open", "live": 1}
    assert r["back"] == {"state": "paused", "live": 0, "mic": ""}
    resume = _fn("aloudResume")
    assert resume.index("aloudMicAsk()") < resume.index("await")


def test_a_say_with_no_answer_is_given_up():
    """C (ruling 15): past sayTimeoutMs the turn is failed, said on the bar, the tray and the pass read again, listening again;
    the fetch is aborted and a late answer changes nothing."""
    r = _run(DEFER + LISTEN + DRAWS + """
ALOUD_EAR.sayTimeoutMs = 60;
await listening('t:1');
sayAnswer = body => later('/api/aloud/say');
await utter();
const out = { hearing: aloud.state };
await sleep(120);
const sig = calls.find(c => c.path === '/api/aloud/say').signal;
out.gaveUp = { state: aloud.state, bar: aloudBarHtml(), polls: polls.length, rereads: rereads.length, turn: aloud.turn, aborted: !!(sig && sig.aborted) };
const plays = audio.plays.length;
pending['/api/aloud/say'][0](moved()({ seq: 1 })); await settle();
out.late = { state: aloud.state, plays: audio.plays.length - plays, passAnswers: passAnswers.length, t2: spoke('t:2') };
console.log(JSON.stringify(out));""")
    assert r["hearing"] == "hearing"
    g = r["gaveUp"]
    assert g["state"] == "listening" and "Could not hear that: no answer from Factotum." in g["bar"]
    assert g["polls"] == 1 and g["rereads"] == 1 and g["turn"] == 0 and g["aborted"] is True
    assert r["late"] == {"state": "listening", "plays": 0, "passAnswers": 0, "t2": 0}


def test_listening_switched_off_after_a_failed_turn_never_draws_your_turn_over_a_reading():
    """D (review, Minor 1): the 400 / 503 follow-up closes the microphone, and changes the state only from listening or asking."""
    r = _run(DEFER + LISTEN + DRAWS + """
await listening('t:1');
const fail = body => { const e = new Error('503'); e.status = 503; e.detail = 'The listening model failed.'; throw e; };
answer = (path, body) => path === '/api/aloud' ? later(path) : routes(path, body);
sayAnswer = fail;
await utter(); await settle();
rp.view = item('t:2'); rp.drawn = 't:2'; aloudFront('t:2'); await settle();      // an item is being read when the answer comes
pending['/api/aloud'][0]({ enabled: true, ready: true, listen: false, listen_why: 'Listening is off.' }); await settle();
const out = { reading: { state: aloud.state, mic: aloud.mic, live: liveTracks(), bar: aloudBarHtml() } };
for (let i = 0; i < 3; i++) { audio.onended(); await settle(); }
out.end = aloud.state;
console.log(JSON.stringify(out));""")
    assert r["reading"]["state"] == "speaking" and r["reading"]["mic"] == "" and r["reading"]["live"] == 0
    assert "Reading" in r["reading"]["bar"] and "Your turn" not in r["reading"]["bar"]
    assert r["end"] == "waiting"
    r = _run(DEFER + LISTEN + """
await listening('t:1');
answer = (path, body) => path === '/api/aloud' ? later(path) : routes(path, body);
sayAnswer = body => { const e = new Error('400'); e.status = 400; e.detail = 'Listening is off.'; throw e; };
await utter(); await settle();
const before = aloud.state;
pending['/api/aloud'][0]({ enabled: true, ready: true, listen: false }); await settle();
console.log(JSON.stringify({ before, after: aloud.state, mic: aloud.mic }));""")
    assert r == {"before": "listening", "after": "waiting", "mic": ""}
    assert "aloud.state === 'listening' || aloud.state === 'asking'" in _fn("aloudTurnFailed")


def test_a_press_during_the_reply_does_not_report_the_next_item_read():
    """E (review, Minor 2): a press that cuts the reply clips before the new item's own reading began posts no `said` for it;
    once one of its own clips has started, a press counts it read out (stage 2's rule)."""
    r = _run(LISTEN + DRAWS + """
await listening('t:1');
sayAnswer = moved();
await utter();
const out = { playing: audio.plays.slice(-1)[0], key: aloud.key };
aloudPress({ type: 'pointerdown', target: node(['button', '.card']) }); await settle();
out.saidReply = said().map(c => c.body.key);
console.log(JSON.stringify(out));""")
    assert r["playing"] == "blob:r1" and r["key"] == "t:2" and "t:2" not in r["saidReply"]
    r = _run(LISTEN + DRAWS + """
await listening('t:1');
sayAnswer = moved();
await utter();
audio.onended(); await settle();      // the reply ended: the new item's first own clip plays
const out = { playing: audio.plays.slice(-1)[0] };
aloudPress({ type: 'pointerdown', target: node(['button', '.card']) }); await settle();
out.said = said().map(c => c.body.key);
console.log(JSON.stringify(out));""")
    assert r["playing"] == "blob:2a" and r["said"].count("t:2") == 1


def test_a_detector_call_that_never_settles_is_a_detector_failure():
    """F (review, Minor 4): one detector call is bounded; past it the sentence is said once and stage 2 goes on; the queue is
    new for every session, so a stuck call never blocks the next one."""
    assert "vadCallMs" in JS and "aloud.vadQ = Promise.resolve()" in _fn("aloudEnd")
    r = _run(LISTEN + DRAWS + """
ALOUD_EAR.vadCallMs = 60;
await listening('t:1');
vadStart = () => new Promise(() => {});      // the next start never settles
sayAnswer = body => ({ turn: { seq: body.seq, how: 'noise' }, reply: [], question: null, reread: false, pause: false, stop: false, applied: null, tray: null, pass: undefined });
await utter(); await sleep(ALOUD_EAR.echoTailMs + 200);
const s = 'Listening could not start: the detector did not load.';
const out = { state: aloud.state, mic: aloud.mic, live: liveTracks(), once: aloudBarHtml().split(s).length - 1 };
await sleep(200); out.still = aloudBarHtml().split(s).length - 1;
console.log(JSON.stringify(out));""")
    assert r == {"state": "waiting", "mic": "failed", "live": 0, "once": 1, "still": 1}
    r = _run(LISTEN + DRAWS + """
ALOUD_EAR.vadCallMs = 100000;
await listening('t:1');
vadStart = () => new Promise(() => {});
sayAnswer = body => ({ turn: { seq: body.seq, how: 'noise' }, reply: [], question: null, reread: false, pause: false, stop: false, applied: null, tray: null, pass: undefined });
await utter(); await sleep(ALOUD_EAR.echoTailMs + 40);      // a start stuck in the first session's queue
await aloudStop('stopped'); await settle();
vadStart = null;
await listening('t:1');
console.log(JSON.stringify({ state: aloud.state, second: vads[1] && vads[1].listening }));""")
    assert r == {"state": "listening", "second": True}


def test_a_detector_made_after_a_close_is_destroyed():
    """G (review, Minor 5): the warm-up throws after the session closed: the detector it made is destroyed, nothing is said."""
    r = _run(LISTEN + """
audio.play = function () { this.plays.push(this.src); return Promise.resolve(); };      // the element stays paused: the warm-up runs
vadStart = async v => { await aloudStop('stopped'); throw new Error('the worklet did not load'); };
aloud.info = { ready: true, listen: true }; rp.view = item('t:1'); rp.drawn = 't:1';
await aloudStart(); await settle(); await settle();
console.log(JSON.stringify({ made: vads.length, destroyed: vads.every(v => v.destroyed), state: aloud.state, note: aloud.note, live: tracks.filter(t => t.readyState === 'live').length }));""")
    assert r == {"made": 1, "destroyed": True, "state": "off", "note": "", "live": 0}


def test_the_detectors_script_is_loaded_only_by_the_microphones_open():
    """H (review, Minor 8)."""
    names = re.findall(r"\n  (?:async )?function (\w+)\(", JS)
    callers = {n for n in names if n != "aloudVadScript" and "aloudVadScript(" in _fn(n)}
    assert callers == {"aloudMicOpen"}
    assert JS.count("aloudVadScript(") == 2      # its definition and the one call


# ---------- Task 10: Yes / No, the typed box, Listen, Settings' switch ----------

ASKED = """
const asked = { seq: 3, ask: 'Mark it done? Its firm date is tomorrow.' };
const turnWith = extra => body => Object.assign({ turn: { seq: body.seq, how: 'asked', what: 'risky', heard: 'done' }, reply: [{ id: 'q' + body.seq, part: 'reply', text: 'Mark it done?' }],
  question: null, reread: false, pause: false, stop: false, applied: null, tray: null, pass: undefined }, extra || {});
"""


def test_a_question_shows_yes_and_no():
    r = _run(LISTEN + ASKED + """
await listening('t:1');
sayAnswer = turnWith({ question: asked });
await utter(); audio.onended(); await settle();
const out = { state: aloud.state, bar: aloudBarHtml() };
sayAnswer = body => ({ turn: { seq: body.seq, how: 'answered', what: 'no', heard: null }, reply: [], question: null, reread: false, pause: false, stop: false, applied: null, tray: null, pass: undefined });
const n = says().length;
aloudAnswerTap(true); aloudAnswerTap(true);      // a second tap while the first is on its way sends nothing
out.cleared = aloud.question; out.hearing = aloudBarHtml();
await settle();
out.posted = says().slice(n).map(b => ({ answer: b.answer, question: b.question, text: b.text, pcm: b.pcm }));
out.after = aloud.state;
aloud.question = asked; aloud.turn = 9; aloud.state = 'hearing'; out.disabled = aloudBarHtml(); aloud.turn = 0;
console.log(JSON.stringify(out));""")
    assert r["state"] == "asking"
    assert "Mark it done? Its firm date is tomorrow." in r["bar"] and 'data-aloud="yes"' in r["bar"] and 'data-aloud="no"' in r["bar"]
    assert ">Yes</button>" in r["bar"] and ">No</button>" in r["bar"]
    assert r["cleared"] is None and 'data-aloud="yes"' not in r["hearing"]
    assert r["posted"] == [{"answer": "yes", "question": 3}]
    assert r["after"] == "listening"
    assert r["disabled"].count(" disabled") >= 2 and 'data-aloud="yes"' in r["disabled"]
    # The ask is escaped, kept whole in the title, and cut to three lines by CSS on a line of its own.
    r = _run("""
live(); aloud.question = { seq: 4, ask: 'Apply <three> & go?' }; aloud.state = 'waiting';
console.log(JSON.stringify({ bar: aloudBarHtml() }));""")
    assert "Apply &lt;three&gt; &amp; go?" in r["bar"] and "<three>" not in r["bar"] and 'title="Apply &lt;three&gt; &amp; go?"' in r["bar"]
    css = (WEB / "app.css").read_text(encoding="utf-8")
    assert "-webkit-line-clamp: 3" in css and ".aloud .aq" in css


def test_yes_and_no_with_no_microphone_and_a_tap_while_the_question_is_read():
    r = _run(LISTEN + ASKED + """
aloud.info = { ready: true, listen: false }; rp.view = item('t:1'); rp.drawn = 't:1';
await aloudStart(); await settle();
for (let i = 0; i < 3; i++) { audio.onended(); await settle(); }
const out = { state0: aloud.state, mic: aloud.mic };
// A typed apply: the server reads back and asks; the question's own clip is being read when No is tapped.
sayAnswer = turnWith({ question: asked });
draft.aloudType = 'apply'; await aloudTypedSend(); await settle();
out.reading = { state: aloud.state, yes: aloudBarHtml().includes('data-aloud="yes"') };
const p = audio.pauses;
sayAnswer = body => ({ turn: { seq: body.seq, how: 'answered', what: 'no' }, reply: [], question: null, reread: false, pause: false, stop: false, applied: null, tray: null, pass: undefined });
aloudAnswerTap(false); await settle();
out.no = { hushed: audio.pauses > p, posted: says().slice(-1)[0].answer, state: aloud.state, yes: aloudBarHtml().includes('data-aloud="yes"') };
console.log(JSON.stringify(out));""")
    assert r["state0"] == "waiting" and r["mic"] == ""
    assert r["reading"] == {"state": "speaking", "yes": True}
    assert r["no"] == {"hushed": True, "posted": "no", "state": "waiting", "yes": False}
    # A press on the card while the question is being read lets it go: no Yes or No left for a question the server dropped.
    r = _run(LISTEN + ASKED + """
await listening('t:1');
sayAnswer = turnWith({ question: asked });
await utter();
const out = { reading: aloud.state, yes: aloudBarHtml().includes('data-aloud="yes"') };
aloudPress({ type: 'pointerdown', target: optEl('keep') }); await settle();
out.after = { state: aloud.state, question: aloud.question, yes: aloudBarHtml().includes('data-aloud="yes"') };
console.log(JSON.stringify(out));""")
    assert r == {"reading": "speaking", "yes": True, "after": {"state": "listening", "question": None, "yes": False}}


def test_the_typed_box_survives_redraws():
    r = _run("""
const out = { html: [] };
live();
for (const st of ['speaking', 'waiting', 'listening', 'hearing', 'asking', 'paused', 'starting']) { aloud.state = st; aloud.question = st === 'asking' ? { seq: 1, ask: 'Sure?' } : null; out.html.push(aloudBarHtml()); }
aloud.state = 'listening'; aloud.question = null;
aloudType(true);
out.opened = { hidden: typedForm.hidden, focus: document.activeElement === typedBox };
typedBox.value = 'later fri'; draft.aloudType = 'later fri'; typedBox.selectionStart = 5;
aloud.state = 'asking'; aloudBar(); aloud.state = 'hearing'; aloudBar(); render();
out.kept = { value: typedBox.value, focus: document.activeElement === typedBox, caret: typedBox.selectionStart, hidden: typedForm.hidden, draft: draft.aloudType };
// Something did rebuild the box: its text comes back from draft.
typedBox.value = ''; document.activeElement = null; aloudBar(); out.restored = typedBox.value;
console.log(JSON.stringify(out));""")
    for h in r["html"]:
        assert "aloud-type" not in h and "<input" not in h and "<form" not in h
    assert any('data-aloud="type"' in h for h in r["html"])
    assert r["opened"] == {"hidden": False, "focus": True}
    assert r["kept"] == {"value": "later fri", "focus": True, "caret": 5, "hidden": False, "draft": "later fri"}
    assert r["restored"] == "later fri"
    # A text box of the page's: in DRAFT_BOXES, with its draft entry, counted by typingNow only while its row is shown.
    assert "'aloud-type'" in re.search(r"\n  const DRAFT_BOXES = \[.*\];", JS).group(0)
    assert "aloudType: ''" in re.search(r"\n  const draft = \{.*?\};", JS, re.S).group(0)
    m = re.search(r"\n  const DRAFT_BOXES = .*", JS).group(0)
    real = _fn("typingNow").replace("function typingNow(", "function realTypingNow(")      # the harness's typingNow is a stub
    r = _run(m + "\n" + _fn("isDraftBox") + "\n" + real + "\n" + """
const drawn = () => false, rvNoteNow = () => '', edTyped = () => false; const chat = { busy: false };
ui.remOpen = null; ui.dueOpen = null; ui.findOpen = false;
Object.assign(draft, { cmd: '', ask: '', pick: '', outcome: '', askToday: '', askSearch: '', askSg: '', newLine: '', newName: '', askTask: '', findQ: '', picks: {}, edit: {}, step: {} });
const out = { box: isDraftBox('aloud-type') };
live(); draft.aloudType = 'later fri';
aloud.typeOpen = true; aloudBar(); out.shown = realTypingNow();
aloud.typeOpen = false; aloudBar(); out.hidden = realTypingNow();
aloud.typeOpen = true; aloudEnd(); aloudBar(); out.ended = { typing: realTypingNow(), text: draft.aloudType };
console.log(JSON.stringify(out));""")
    assert r == {"box": True, "shown": True, "hidden": False, "ended": {"typing": False, "text": "later fri"}}


def test_a_typed_line_is_sent_and_kept_on_a_failure():
    r = _run(LISTEN + """
await listening('t:1');
const out = {};
const fail = status => body => { const e = new Error(String(status)); e.status = status; e.detail = 'The listening model did not answer.'; throw e; };
aloudType(true); typedBox.value = draft.aloudType = '  later fri ';
sayAnswer = fail(503);
await aloudTypedSend(); await settle();
out.posted = says().slice(-1)[0];
out.failed = { text: draft.aloudType, box: typedBox.value, state: aloud.state }; out.note = aloud.note;
sayAnswer = fail(500); await aloudTypedSend(); await settle(); out.f500 = draft.aloudType;
sayAnswer = body => { const e = new Error('Failed to fetch'); e.network = true; throw e; }; await aloudTypedSend(); await settle(); out.net = draft.aloudType;
sayAnswer = body => ({ turn: { seq: body.seq, how: 'matched', what: 'later', heard: 'later fri' }, reply: [{ id: 'k' + body.seq, part: 'reply', text: 'Later, on Friday.' }], question: null, reread: false, pause: false, stop: false, applied: null, tray: null, pass: undefined });
await aloudTypedSend(); await settle();
out.ok = { text: draft.aloudType, box: typedBox.value, says: says().length };
await aloudTypedSend(); out.empty = says().length;      // nothing to send
console.log(JSON.stringify(out));""")
    p = r["posted"]
    assert p["text"] == "later fri" and p["front"] == "t:1" and p["session_id"] == 7 and "pcm" not in p and "answer" not in p
    assert r["failed"] == {"text": "  later fri ", "box": "  later fri ", "state": "listening"}
    assert r["note"] == "That did not reach Factotum: The listening model did not answer."      # not "Could not hear that" (fix round 1)
    assert r["f500"] == r["net"] == "  later fri "
    assert r["ok"] == {"text": "", "box": "", "says": 4} and r["empty"] == 4
    # The 25-second bound: the line stays.
    r = _run(LISTEN + DEFER + """
await listening('t:1');
ALOUD_EAR.sayTimeoutMs = 50;
answer = (path, body) => path === '/api/aloud/say' ? later(path) : routes(path, body);
draft.aloudType = 'keep';
const p = aloudTypedSend(); await sleep(120);
pending['/api/aloud/say'][0]({ turn: { seq: 1, how: 'matched' }, reply: [], question: null }); await p; await settle();
console.log(JSON.stringify({ text: draft.aloudType, note: aloud.note }));""")
    assert r == {"text": "keep", "note": "That did not reach Factotum: no answer from Factotum."}      # a typed line's sentence (fix round 1)


def test_a_typed_line_hushes_the_reading_first_and_works_with_no_microphone():
    r = _run(LISTEN + """
aloud.info = { ready: true, listen: false }; rp.view = item('t:1'); rp.drawn = 't:1';
await aloudStart(); await settle();
audio.onended(); await settle();      // the item's first own clip heard: a cut counts it read out
const out = { state: aloud.state, mic: aloud.mic };
sayAnswer = body => ({ turn: { seq: body.seq, how: 'matched', what: 'keep', heard: 'keep' }, reply: [], question: null, reread: false, pause: false, stop: false, applied: null, tray: null, pass: undefined });
draft.aloudType = 'keep';
const p = audio.pauses, sent = aloudTypedSend();
out.cut = { hushed: audio.pauses > p, said: said().map(c => c.body.key), state: aloud.state };
await sent; await settle();
out.sent = says().map(b => b.text); out.after = aloud.state;
// Paused: nothing is sent, the text stays, and the bar says why.
aloudPause('pause'); draft.aloudType = 'done';
await aloudTypedSend();
out.paused = { says: says().length, text: draft.aloudType, bar: aloudBarHtml() };
console.log(JSON.stringify(out));""")
    assert r["state"] == "speaking" and r["mic"] == ""
    assert r["cut"] == {"hushed": True, "said": ["t:1"], "state": "hearing"}
    assert r["sent"] == ["keep"] and r["after"] == "waiting"
    assert r["paused"]["says"] == 1 and r["paused"]["text"] == "done"
    assert "Paused: tap Resume, then send your answer." in r["paused"]["bar"]


def test_while_the_typed_box_has_focus_nothing_heard_is_sent():
    r = _run(LISTEN + """
await listening('t:1');
const out = { before: vads[0].listening };
typedBox.focus(); aloudTypeFocus(); await settle();
out.focused = { listening: vads[0].listening, state: aloud.state };
aloudListen(true); await sleep(20);
out.relisten = vads[0].listening;      // a listen while the box has focus starts nothing
vadOpts.onSpeechStart(); vadOpts.onSpeechEnd(new Float32Array([0.1])); await settle();
out.says = says().length;
typedBox.blur(); aloudTypeBlur(); await sleep(20);
out.blurred = { listening: vads[0].listening, state: aloud.state };
console.log(JSON.stringify(out));""")
    assert r == {"before": True, "focused": {"listening": False, "state": "listening"}, "relisten": False, "says": 0,
                 "blurred": {"listening": True, "state": "listening"}}


def test_listen_cuts_the_reading_or_ends_the_utterance():
    r = _run(LISTEN + """
await listening('t:1');
const out = { listening: aloudBarHtml().includes('data-aloud="mic"') };
rp.view = item('t:2'); rp.drawn = 't:2'; aloudFront('t:2'); await settle();
out.speaking = { state: aloud.state, mic: aloudBarHtml().includes('data-aloud="mic"') };
const p = audio.pauses;
aloudMicPress(); await sleep(ALOUD_EAR.echoTailMs + 40);
out.cut = { hushed: audio.pauses > p, said: said().map(c => c.body.key), state: aloud.state, ears: vads[0].listening };
vadOpts.onSpeechStart(); vads[0].pending = new Float32Array([0.2, -0.2]);
aloudMicPress(); await settle();
out.ended = says().length;
console.log(JSON.stringify(out));""")
    assert r["listening"] is True and r["speaking"] == {"state": "speaking", "mic": True}
    assert r["cut"] == {"hushed": True, "said": ["t:1", "t:2"], "state": "listening", "ears": True}
    assert r["ended"] == 1
    r = _run("""
live(); const out = {};
for (const st of ['speaking', 'waiting', 'listening']) { aloud.state = st; out[st] = aloudBarHtml().includes('data-aloud="mic"'); }
console.log(JSON.stringify(out));""")
    assert r == {"speaking": False, "waiting": False, "listening": False}      # no microphone open: no Listen


def test_the_typed_row_and_the_question_on_a_phone():
    css = (WEB / "app.css").read_text(encoding="utf-8")
    assert re.search(r"\.aloud #aloud-typed\[hidden\] \{ display: none; \}", css)
    assert "font-size: 16px" in css[css.index(".aloud #aloud-type"):]      # no zoom on an iPhone
    # One cap for a typed line: the box's maxlength, the page's trim and the server's refusal.
    assert f"const ALOUD_TYPED_CAP = {api.SAY_TEXT_CAP};" in JS and f'maxlength="{api.SAY_TEXT_CAP}"' in HTML
    # The typed box joins the phone's kb-open rule (the bottom bars hide), and is never scrolled into view (the bar is sticky).
    assert "#panel, #sheet, #aloud" in JS
    fi = JS[JS.index("document.addEventListener('focusin'"):]
    fi = fi[:fi.index("});")]
    assert "closest('#aloud')" in fi and fi.index("kb-open") < fi.index("closest('#aloud')")
    # The form never submits the page; Escape closes the row; focus and blur reach the controller.
    for s in ("addEventListener('submit'", "aloudTypedSend()", "aloudTypeFocus", "aloudTypeBlur", "draft.aloudType = "):
        assert s in JS, s


def test_settings_has_the_listen_switch():
    s = _fn("renderSettings")
    assert ("f('review.aloud.listen', 'Listen for answers', 'While Review aloud is on, the app listens between its sentences and takes short "
            "answers (keep, done, later Friday, next, undo, apply). Off: it only reads; you answer by tapping or typing.', bool('review.aloud.listen')") in s
    assert s.index("f('review.aloud.enabled'") < s.index("f('review.aloud.listen'") < s.index("f('speech.voice'")
    assert 'id="aloud-listen-why"' in s and 'id="aloud-listen-error"' in s
    assert "snap.has('review.aloud.listen')" in _fn("saveSettings")
    d = _fn("aloudSettingsDrawn")
    assert "aloud-listen-why" in d and "aloud-listen-error" in d
    r = _run("""
const out = {};
aloud.info = { enabled: true, why: null, listen: false, listen_why: 'The listening model is not installed <here>.', ear_error: null };
out.on = [aloudListenWhy(true), aloudListenError(true)];
out.off = [aloudListenWhy(false), aloudListenError(false)];
aloud.info = { enabled: false, why: 'Review aloud is off.', listen: false, listen_why: 'Review aloud is off.', ear_error: 'x' };
out.aloudOff = [aloudListenWhy(true), aloudListenError(true)];
aloud.info = { enabled: true, why: 'Speech is not installed.', listen: false, listen_why: 'Speech is not installed.', ear_error: null };
out.same = aloudListenWhy(true);
aloud.info = { enabled: true, why: null, listen: true, listen_why: null, ear_error: 'The listening model stopped.' };
out.err = aloudListenError(true);
console.log(JSON.stringify(out));""")
    assert r["on"] == ["The listening model is not installed <here>.", ""] and r["off"] == ["", ""]
    assert r["aloudOff"] == ["", ""] and r["same"] == ""      # not said twice: the switch above says it
    assert r["err"] == "Listening failed last time: The listening model stopped."


def test_an_apply_by_yes_offers_its_undo_as_the_pages_own():
    r = _run(LISTEN + ASKED + """
await listening('t:1');
sayAnswer = turnWith({ question: { seq: 5, ask: 'Apply one decision: one kept?' } });
await utter(); audio.onended(); await settle();
sayAnswer = body => ({ turn: { seq: body.seq, how: 'answered', what: 'yes' }, reply: [], question: null, reread: false, pause: false, stop: false, applied: { batch_id: 77 }, tray: { rev: 3, entries: [] }, pass: null });
aloudAnswerTap(true); await settle();
lastBatch = 999;      // a later Apply on the page meanwhile: the toast still names this one's batch
await settle();
console.log(JSON.stringify({ posted: says().slice(-1)[0].answer, applies: spokenApplies.length, toasts: toastCalls }));""")
    assert r == {"posted": "yes", "applies": 1, "toasts": [{"m": "Applied", "undo": True, "batch": 77}]}


# ---------- Task 9, fix round 2 (the scoped re-review and the lead's rulings 16a and 16b) ----------

HOLDS = """
const held = [];      // say requests answered by hand: {res, rej}
const holdSay = body => new Promise((res, rej) => held.push({ res, rej }));
"""


def test_a_failed_reply_clip_after_a_stop_still_stops():
    """1: a reply clip that fails (its fetch, or the element's error) does what the reply was to do next; the hold goes."""
    for how in ("fetch", "onerror"):
        r = _run(LISTEN + DRAWS + """
await listening('t:1');
sayAnswer = moved({ stop: true, reply: [{ id: 'st', part: 'reply', text: 'Review aloud stopped.' }, { id: 'st2', part: 'reply', text: 'Two staged.' }] });
""" + ("clipFails = { st: { status: 503, detail: 'The reading voice did not make this sentence.' } };\nawait utter();"
       if how == "fetch" else "await utter(); audio.onerror(); await settle();") + """
await settle(); await sleep(ALOUD_EAR.echoTailMs + 40);
console.log(JSON.stringify({ state: aloud.state, hold: aloud.hold, t2: spoke('t:2'), live: liveTracks(), lost: aloud.lost,
  stops: calls.filter(c => c.path === '/api/aloud/stop').map(c => c.body.why), st2: audio.plays.includes('blob:st2') }));""")
        assert r == {"state": "off", "hold": False, "t2": 0, "live": 0, "lost": r["lost"], "stops": ["stopped"], "st2": False}, how
        assert r["lost"].startswith("Could not play the reply: "), how


def test_a_failed_reply_clip_after_a_pause_still_pauses():
    r = _run(LISTEN + DRAWS + """
await listening('t:1');
sayAnswer = moved({ pause: true });
clipFails = { r1: { status: 503, detail: 'The reading voice did not make this sentence.' } };
await utter(); await sleep(ALOUD_EAR.echoTailMs + 40);
console.log(JSON.stringify({ state: aloud.state, hold: aloud.hold, t2: spoke('t:2'), live: liveTracks(), bar: aloudBarHtml() }));""")
    assert r["state"] == "paused" and r["hold"] is False and r["t2"] == 0 and r["live"] == 1
    assert r["bar"].count("Could not play the reply: The reading voice did not make this sentence.") == 1


def test_a_failed_reply_clip_after_read_again_reads_the_front():
    r = _run(LISTEN + DRAWS + """
await listening('t:1');
sayAnswer = moved({ reread: true });
clipFails = { r1: { status: 503, detail: 'no clip' } };
await utter(); await settle();
const out = { state: aloud.state, hold: aloud.hold, t2: spoke('t:2'), last: audio.plays.slice(-1)[0] };
for (let i = 0; i < 3; i++) { audio.onended(); await settle(); }
await sleep(ALOUD_EAR.echoTailMs + 40);
out.after = { state: aloud.state, bar: aloudBarHtml() };
// After that, a new item brought in front is read (the hold did not stay).
rp.view = item('t:3'); rp.drawn = 't:3'; aloudFront('t:3'); await settle();
out.t3 = spoke('t:3');
console.log(JSON.stringify(out));""")
    assert r["state"] == "speaking" and r["hold"] is False and r["t2"] == 1 and r["last"] == "blob:2a"
    assert r["after"]["state"] == "listening" and "Could not play the reply: no clip" in r["after"]["bar"]
    assert r["t3"] == 1


def test_a_failed_reply_clip_before_a_new_item_goes_on_to_its_reading():
    r = _run(LISTEN + DRAWS + """
await listening('t:1');
sayAnswer = moved();
clipFails = { r1: { status: 503, detail: 'no clip' } };
await utter(); await settle();
const out = { state: aloud.state, key: aloud.key, hold: aloud.hold, last: audio.plays.slice(-1)[0] };
for (let i = 0; i < 3; i++) { audio.onended(); await settle(); }
await sleep(ALOUD_EAR.echoTailMs + 40);
out.after = { state: aloud.state, bar: aloudBarHtml(), said: said().map(c => c.body.key) };
// A 409 on a reply clip mid-reply: lost, and nothing held.
sayAnswer = moved({ stop: true, reply: [{ id: 'gone', part: 'reply', text: 'x' }] });
clipFails = { gone: { status: 409, detail: 'not live' } };
await utter(); await settle();
out.lost = { state: aloud.state, hold: aloud.hold };
console.log(JSON.stringify(out));""")
    assert r["state"] == "speaking" and r["key"] == "t:2" and r["hold"] is False and r["last"] == "blob:2a"
    assert r["after"]["state"] == "listening" and r["after"]["bar"].count("Could not play the reply: no clip") == 1 and "t:2" in r["after"]["said"]
    assert r["lost"] == {"state": "off", "hold": False}


def test_an_old_sessions_late_answer_never_touches_the_new_one():
    """2 (ruling 16a): a stop aborts the say in flight; the turn counter keeps counting across sessions; the old request's
    late 409 or 200 is ignored by its own identity."""
    assert "aloud.turnSeq = 0" not in JS
    for late in ("409", "200"):
        r = _run(LISTEN + DRAWS + HOLDS + """
await listening('t:1');
sayAnswer = holdSay;
await utter();
await aloudStop('stopped'); await settle();
const old = calls.filter(c => c.path === '/api/aloud/say')[0];
await listening('t:1');
await utter();
const now = { seq: says().map(b => b.seq), turn: aloud.turn, state: aloud.state, timer: aloud.sayT !== null };
const plays = audio.plays.length, draws = passAnswers.length, trays = trayAnswers.length;
""" + ("const e = new Error('409'); e.status = 409; e.body = { detail: 'not live', why: 'stopped', live: null }; held[0].rej(e);"
       if late == "409" else "held[0].res(moved()({ seq: 1 }));") + """
await settle();
console.log(JSON.stringify({ aborted: !!(old.signal && old.signal.aborted), now, after: { turn: aloud.turn, state: aloud.state, timer: aloud.sayT !== null,
  lost: aloud.lost, plays: audio.plays.length - plays, draws: passAnswers.length - draws, trays: trayAnswers.length - trays } }));""")
        assert r["aborted"] is True, late
        assert r["now"] == {"seq": [1, 2], "turn": 2, "state": "hearing", "timer": True}, late
        assert r["after"] == {"turn": 2, "state": "hearing", "timer": True, "lost": "", "plays": 0, "draws": 0, "trays": 0}, late


def test_a_pause_while_hearing_draws_the_answer_and_says_nothing():
    """3 (ruling 16b): paused while a turn is on its way, its answer is drawn (the tray and the pass), its reply not played."""
    r = _run(LISTEN + DRAWS + HOLDS + """
await listening('t:1');
sayAnswer = holdSay;
await utter();
aloudPause('pause');
const plays = audio.plays.length;
held[0].res(moved()({ seq: 1 })); await settle();
console.log(JSON.stringify({ state: aloud.state, plays: audio.plays.length - plays, draws: passAnswers.length, trays: trayAnswers.length, t2: spoke('t:2'), drawn: rp.drawn, turn: aloud.turn }));""")
    assert r == {"state": "paused", "plays": 0, "draws": 1, "trays": 0, "t2": 0, "drawn": "t:2", "turn": 0}


def test_a_turn_given_up_while_paused_still_reads_the_tray_and_the_pass_again():
    r = _run(LISTEN + DRAWS + HOLDS + """
ALOUD_EAR.sayTimeoutMs = 60;
await listening('t:1');
sayAnswer = holdSay;
await utter();
aloudPause('hidden');
await sleep(120);
const sig = calls.find(c => c.path === '/api/aloud/say').signal;
console.log(JSON.stringify({ state: aloud.state, polls: polls.length, rereads: rereads.length, turn: aloud.turn, aborted: !!(sig && sig.aborted), bar: aloudBarHtml() }));""")
    assert r["state"] == "paused" and r["polls"] == 1 and r["rereads"] == 1 and r["turn"] == 0 and r["aborted"] is True
    assert "Could not hear that" not in r["bar"]


# ---------- Task 10, fix round 1 (the task review, rulings 17 and 18, the minors, and aloudEnd from task 9's re-review) ----------

def test_a_taps_reply_is_shown_on_the_bar_and_never_played():
    """Ruling 17: a tapped answer's reply comes as words (`id` null): never fetched or played, shown on the bar as its note
    (the last sentence, escaped; every sentence in the title), and then the owner's turn."""
    r = _run(LISTEN + ASKED + """
await listening('t:1');
sayAnswer = turnWith({ question: asked });
await utter(); audio.onended(); await settle();
const f = fetches.length, plays = audio.plays.length;
sayAnswer = body => ({ turn: { seq: body.seq, how: 'answered', what: 'no' }, reply: [{ id: null, part: 'reply', text: 'Not <done>.' }, { id: null, part: 'reply', text: 'Nothing was applied; everything staged stays in the tray.' }],
  question: null, reread: false, pause: false, stop: false, applied: null, tray: null, pass: undefined });
aloudAnswerTap(false); await settle();
const bar = aloudBarHtml();
console.log(JSON.stringify({ fetched: fetches.length - f, played: audio.plays.length - plays, state: aloud.state, note: aloud.note, bar }));""")
    assert r["fetched"] == 0 and r["played"] == 0 and r["state"] == "listening"
    assert r["note"] == "Nothing was applied; everything staged stays in the tray."
    assert '<span class="atext anote" role="status" title="Not &lt;done&gt;. Nothing was applied; everything staged stays in the tray.">Nothing was applied; everything staged stays in the tray.</span>' in r["bar"]
    r = _run(LISTEN + ASKED + """
await listening('t:1');
sayAnswer = turnWith({ question: asked });
await utter(); audio.onended(); await settle();
sayAnswer = body => ({ turn: { seq: body.seq, how: 'answered', what: 'no' }, reply: [{ id: null, part: 'reply', text: 'Nothing was applied.' }], question: null, reread: false, pause: false, stop: false, applied: null, tray: null, pass: undefined });
aloudAnswerTap(false); await settle();
console.log(JSON.stringify({ bar: aloudBarHtml() }));""")
    assert '<span class="atext anote" role="status">Nothing was applied.</span>' in r["bar"]      # one sentence: no title repeating it
    # A lapsed tap: the server's sentence on the bar, no question left.
    r = _run(LISTEN + ASKED + """
await listening('t:1');
sayAnswer = turnWith({ question: asked });
await utter(); audio.onended(); await settle();
sayAnswer = body => ({ turn: { seq: body.seq, how: 'dropped', what: 'lapsed' }, reply: [{ id: null, part: 'reply', text: 'That question has lapsed.' }],
  question: null, reread: false, pause: false, stop: false, applied: null, tray: null, pass: undefined });
aloudAnswerTap(true); await settle();
console.log(JSON.stringify({ q: aloud.question, bar: aloudBarHtml(), plays: audio.plays.length }));""")
    assert r["q"] is None and "That question has lapsed." in r["bar"] and 'data-aloud="yes"' not in r["bar"]


def test_a_tap_that_does_not_reach_factotum_puts_the_question_back():
    """Ruling 18 (a): a tap whose request fails (a 5xx, the network, the say bound) puts the question back as it was, with
    Yes and No enabled, and says so; a 409 still ends the session."""
    out = {}
    for name, fail in (("s500", "body => { const e = new Error('500'); e.status = 500; e.detail = 'Review aloud could not take that; nothing was staged.'; throw e; }"),
                       ("net", "body => { const e = new Error('Failed to fetch'); e.network = true; throw e; }"),
                       ("late", "body => new Promise(() => {})")):
        out[name] = _run(LISTEN + ASKED + """
await listening('t:1');
ALOUD_EAR.sayTimeoutMs = 60;
sayAnswer = turnWith({ question: asked });
await utter(); audio.onended(); await settle();
sayAnswer = """ + fail + """;
aloudAnswerTap(true); await settle(); await sleep(120);
const bar = aloudBarHtml();
console.log(JSON.stringify({ q: aloud.question, state: aloud.state, note: aloud.note, yes: bar.includes('data-aloud="yes"'), disabled: bar.includes('disabled'), turn: aloud.turn }));""")
    for name, r in out.items():
        assert r["q"] == {"seq": 3, "ask": "Mark it done? Its firm date is tomorrow."}, name
        assert r["state"] == "asking" and r["yes"] and not r["disabled"] and r["turn"] == 0, name
        assert r["note"] == "That did not reach Factotum. Tap again.", name
    r = _run(LISTEN + ASKED + """
await listening('t:1');
sayAnswer = turnWith({ question: asked });
await utter(); audio.onended(); await settle();
sayAnswer = body => { const e = new Error('409'); e.status = 409; e.body = { why: 'taken_over', live: { id: 9, device: 'iPhone' } }; throw e; };
aloudAnswerTap(true); await settle();
console.log(JSON.stringify({ state: aloud.state, q: aloud.question }));""")
    assert r == {"state": "off", "q": None}


def test_only_a_press_the_server_counts_lets_a_question_go():
    """Ruling 18 (b): a decision, a move, a group's answer or the tray's Apply lets the question go (the server drops it on
    those four routes); a tab, the tray's toggle, the list, a link or "Show how it would be read" leave it, with Yes and No."""
    r = _run(LISTEN + ASKED + """
await listening('t:1');
sayAnswer = turnWith({ question: asked });
await utter(); audio.onended(); await settle();
const out = {};
const keeps = { tab: node(['button', '#tabs']), trayToggle: node(['button', '#tray']), list: optEl('list'), say: optEl('say'), link: node(['a']),
  laterMenu: optEl('later'), outside: optEl('keep', false), keyS: null };
for (const [name, t] of Object.entries(keeps)) {
  aloud.question = asked; aloud.state = 'asking';
  aloudPress(name === 'keyS' ? { type: 'keydown', key: 's', target: node(['body']) } : { type: 'pointerdown', target: t });
  out[name] = { q: !!aloud.question, state: aloud.state, yes: aloudBarHtml().includes('data-aloud="yes"') };
}
const drops = { keep: optEl('keep'), next: optEl('next'), back: optEl('back'), goto: optEl('goto:t:4'), member: optEl('member:t:5:done'), keepAll: optEl('keep_all'),
  oneByOne: optEl('one_by_one'), rec: optEl('rec'), apply: node(['button', '#tray-apply']), applySel: node(['button', '#tray-apply-sel']), keyK: null, keyArrow: null };
for (const [name, t] of Object.entries(drops)) {
  aloud.question = asked; aloud.state = 'asking';
  aloudPress(name === 'keyK' ? { type: 'keydown', key: 'k', target: node(['body']) } : name === 'keyArrow' ? { type: 'keydown', key: 'ArrowRight', target: node(['body']) } : { type: 'pointerdown', target: t });
  out[name] = { q: !!aloud.question, state: aloud.state };
}
console.log(JSON.stringify(out));""")
    for name in ("tab", "trayToggle", "list", "say", "link", "laterMenu", "outside", "keyS"):
        assert r[name] == {"q": True, "state": "asking", "yes": True}, name
    for name in ("keep", "next", "back", "goto", "member", "keepAll", "oneByOne", "rec", "apply", "applySel", "keyK", "keyArrow"):
        assert r[name] == {"q": False, "state": "listening"}, name
    # While the question is being read, a tab press stops the voice and keeps the question.
    r = _run(LISTEN + ASKED + """
await listening('t:1');
sayAnswer = turnWith({ question: asked });
await utter();
const was = aloud.state, p = audio.pauses;
aloudPress({ type: 'pointerdown', target: node(['button', '#tabs']) });
console.log(JSON.stringify({ was, hushed: audio.pauses > p, q: !!aloud.question, state: aloud.state }));""")
    assert r == {"was": "speaking", "hushed": True, "q": True, "state": "asking"}


def test_enter_waits_while_a_turn_is_on_its_way_and_while_composing():
    """Minor 2 and the IME: a typed line is not sent while a spoken turn is on its way (the text stays, nothing new is said),
    nor by an Enter that commits a composition."""
    r = _run(DEFER + LISTEN + """
await listening('t:1');
sayAnswer = body => later('/api/aloud/say');
await utter();
const n = says().length;
draft.aloudType = 'keep'; await aloudTypedSend();
const out = { held: says().length - n, text: draft.aloudType, state: aloud.state, note: aloud.note };
pending['/api/aloud/say'][0]({ turn: { seq: 1, how: 'noise' }, reply: [], question: null, reread: false, pause: false, stop: false, applied: null, tray: null, pass: undefined });
await settle();
const ev = extra => Object.assign({ key: 'Enter', isComposing: false, keyCode: 13, prevented: 0, stopped: 0, preventDefault() { this.prevented++; }, stopPropagation() { this.stopped++; } }, extra);
const m = says().length;
const a = ev({ isComposing: true }), b = ev({ keyCode: 229 });
aloudTypeKey(a); aloudTypeKey(b); await settle();
out.composing = { says: says().length - m, prevented: a.prevented + b.prevented };
const c = ev({}); aloudTypeKey(c); await settle();
out.enter = { says: says().length - m, prevented: c.prevented, text: says().slice(-1)[0].text };
const esc = ev({ key: 'Escape' }); aloud.typeOpen = true; aloudTypeKey(esc);
out.escape = { open: aloud.typeOpen, stopped: esc.stopped };
console.log(JSON.stringify(out));""")
    assert r["held"] == 0 and r["text"] == "keep" and r["state"] == "hearing" and r["note"] == ""
    assert r["composing"] == {"says": 0, "prevented": 2}
    assert r["enter"] == {"says": 1, "prevented": 1, "text": "keep"}
    assert r["escape"] == {"open": False, "stopped": 1}
    assert "aloudTypeKey" in JS[JS.index("const aloudBox = "):]


def test_the_word_is_your_turn_while_the_typed_box_has_focus():
    """Minor 3: the detector is paused while the box has focus, so the bar says Your turn, not Listening…"""
    r = _run(LISTEN + """
await listening('t:1');
const out = { before: [aloudBarHtml().includes('Listening…'), bar.className] };
typedBox.focus(); aloudTypeFocus(); await settle();
out.focused = [aloudBarHtml().includes('Your turn'), aloudBarHtml().includes('Listening…'), bar.className, aloud.state];
typedBox.blur(); aloudTypeBlur(); await sleep(20);
out.blurred = [aloudBarHtml().includes('Listening…'), bar.className];
console.log(JSON.stringify(out));""")
    assert r["before"] == [True, "aloud st-listening"]
    assert r["focused"] == [True, False, "aloud st-waiting", "listening"]
    assert r["blurred"] == [True, "aloud st-listening"]


def test_a_sessions_end_lets_everything_of_it_go():
    """From task 9's re-review: a comment in the middle of aloudEnd's line had turned six resets into comment text."""
    r = _run(LISTEN + ASKED + """
const out = {};
for (const how of ['stop', 'lost']) {
  await listening('t:1');
  const seq = aloud.turnSeq = 41;
  Object.assign(aloud, { note: 'Could not hear that: x', noteSeen: true, question: asked, lead: [{ id: 'r', part: 'reply', text: 'x' }], then: 'stop', fetching: 9 });
  if (how === 'stop') await aloudStop('stopped'); else aloudLost(null, 'restart');
  out[how] = { note: aloud.note, noteSeen: aloud.noteSeen, question: aloud.question, lead: aloud.lead, then: aloud.then, fetching: aloud.fetching, turnSeq: aloud.turnSeq === seq };
}
console.log(JSON.stringify(out));""")
    for how in ("stop", "lost"):
        assert r[how] == {"note": "", "noteSeen": False, "question": None, "lead": None, "then": "listen", "fetching": 0, "turnSeq": True}, how
    # Stop while a question is asked, start again: no old question, no Yes or No.
    r = _run(LISTEN + ASKED + """
await listening('t:1');
sayAnswer = turnWith({ question: asked });
await utter(); audio.onended(); await settle();
const was = aloud.state;
await aloudStop('stopped'); await settle();
await listening('t:1');
console.log(JSON.stringify({ was, state: aloud.state, q: aloud.question, yes: aloudBarHtml().includes('data-aloud="yes"') }));""")
    assert r == {"was": "asking", "state": "listening", "q": None, "yes": False}
    # No line of the controller carries code after a // comment that looks like assignments.
    block = JS[JS.index("// ---------- Review aloud (design"):JS.index("  // Above the card: Back, where the review stands")]
    assert not [line for line in block.splitlines() if re.search(r"//.*;\s*aloud\.\w+\s*=", line)]
    assert re.search(r"//.*;\s*aloud\.\w+\s*=", "  aloud.mic = '';      // a comment aloud.note = '';") is None      # the pin's own shape:
    assert re.search(r"//.*;\s*aloud\.\w+\s*=", "  aloud.mic = '';      // a comment; aloud.note = '';")


# ---------- The fix pass after the whole-stage review (2026-11-21) ----------

def test_a_say_names_the_question_the_bar_shows():
    """A1: a spoken or typed turn carries `showing` (the seq of the question drawn) while one is drawn, and not after a press
    the server counts let it go; a tapped answer names it by `question` only."""
    r = _run(LISTEN + ASKED + """
await listening('t:1');
sayAnswer = turnWith({ question: asked });
await utter(); audio.onended(); await settle();
const n = says().length;
sayAnswer = turnWith({ question: asked });
await sleep(ALOUD_EAR.echoTailMs + 40); await utter(); audio.onended(); await settle();
const out = { spoken: says()[n].showing };
draft.aloudType = 'yes'; await aloudTypedSend(); await settle(); audio.onended(); await settle();
out.typed = says()[n + 1].showing;
await sleep(ALOUD_EAR.echoTailMs + 40);
aloudPress({ type: 'pointerdown', target: optEl('keep') }); await settle();      // a counted press lets the question go
out.q = aloud.question;
sayAnswer = turnWith({ question: null });
await sleep(ALOUD_EAR.echoTailMs + 40); await utter(); await settle();
out.after = 'showing' in says()[n + 2];
aloud.question = asked; aloud.state = 'asking'; aloudAnswerTap(true); await settle();
const tap = says()[n + 3];
out.tap = { showing: 'showing' in tap, question: tap.question };
console.log(JSON.stringify(out));""")
    assert r["spoken"] == 3 and r["typed"] == 3 and r["q"] is None and r["after"] is False
    assert r["tap"] == {"showing": False, "question": 3}


def test_a_question_that_arrives_while_paused_is_kept():
    r = _run(DEFER + LISTEN + ASKED + """
await listening('t:1');
sayAnswer = body => later('/api/aloud/say');
await utter();
aloudPause('page');
pending['/api/aloud/say'][0](turnWith({ question: asked })({ seq: 1 }));
await settle();
console.log(JSON.stringify({ q: aloud.question, state: aloud.state, plays: audio.plays.filter(p => p === 'blob:q1').length }));""")
    assert r == {"q": {"seq": 3, "ask": "Mark it done? Its firm date is tomorrow."}, "state": "paused", "plays": 0}


def test_a_tap_that_fails_while_paused_puts_its_question_back():
    r = _run(DEFER + LISTEN + ASKED + """
await listening('t:1');
sayAnswer = turnWith({ question: asked });
await utter(); audio.onended(); await settle();
sayAnswer = body => later('/api/aloud/say');
aloudAnswerTap(true); await settle();
aloudPause('hidden');
const e = new Error('500'); e.status = 500;
calls.length; pending['/api/aloud/say'][0](Promise.reject(e));
await settle();
console.log(JSON.stringify({ q: aloud.question, state: aloud.state }));""")
    assert r == {"q": {"seq": 3, "ask": "Mark it done? Its firm date is tomorrow."}, "state": "paused"}


def test_a_refusal_says_the_servers_sentence_alone():
    """C4 and C12: a typed line or a tap refused with a 4xx reached Factotum: the bar shows the server's sentence alone, and a
    refused tap does not put its question back; a 5xx typed line says it did not reach Factotum, with its text kept."""
    out = {}
    for name, send in (("typed", "draft.aloudType = 'keep'; await aloudTypedSend();"), ("tap", "aloudAnswerTap(true);")):
        for code in (400, 500):
            out[f"{name}{code}"] = _run(LISTEN + ASKED + f"""
await listening('t:1');
sayAnswer = turnWith({{ question: asked }});
await utter(); audio.onended(); await settle();
sayAnswer = body => {{ const e = new Error('{code}'); e.status = {code}; e.detail = 'The server says no.'; throw e; }};
{send} await settle();
console.log(JSON.stringify({{ note: aloud.note, q: aloud.question, box: draft.aloudType }}));""")
    assert out["typed400"]["note"] == "The server says no." and out["typed400"]["box"] == "keep"
    assert out["typed500"]["note"] == "That did not reach Factotum: The server says no." and out["typed500"]["box"] == "keep"
    assert out["tap400"]["note"] == "The server says no." and out["tap400"]["q"] is None
    assert out["tap500"]["note"] == "That did not reach Factotum. Tap again." and out["tap500"]["q"]["seq"] == 3


def test_a_typed_line_waits_while_a_turn_is_on_its_way():
    """C12: Enter while a turn is on its way sends nothing and keeps the text."""
    r = _run(DEFER + LISTEN + """
await listening('t:1');
sayAnswer = body => later('/api/aloud/say');
await utter();
draft.aloudType = 'keep'; await aloudTypedSend(); await settle();
console.log(JSON.stringify({ says: says().length, box: draft.aloudType }));""")
    assert r == {"says": 1, "box": "keep"}


def test_which_day_has_no_yes_or_no():
    """B3: a `day` question stands on its line with no Yes / No; it is answered by voice or typing (listening, not asking);
    a tap on Yes sends nothing."""
    r = _run(LISTEN + """
await listening('t:1');
const day = { seq: 4, ask: 'Which day: tomorrow, Friday, or next week?', kind: 'day' };
sayAnswer = body => ({ turn: { seq: body.seq, how: 'asked', what: 'later', heard: 'later' }, reply: [{ id: 'w' + body.seq, part: 'reply', text: day.ask }],
  question: day, reread: false, pause: false, stop: false, applied: null, tray: null, pass: undefined });
await utter(); audio.onended(); await settle(); await sleep(ALOUD_EAR.echoTailMs + 40);
const bar = aloudBarHtml(), n = says().length;
aloudAnswerTap(true); await settle();
draft.aloudType = 'friday'; sayAnswer = body => ({ turn: { seq: body.seq, how: 'answered', what: 'later', heard: 'friday' }, reply: [], question: null, reread: false, pause: false, stop: false, applied: null, tray: null, pass: undefined });
await aloudTypedSend(); await settle();
console.log(JSON.stringify({ state: aloud.state, ask: bar.includes(day.ask), yes: bar.includes('data-aloud="yes"'), tapped: says().length - n - 1, typed: says()[n] }));""")
    assert r["ask"] and not r["yes"] and r["tapped"] == 0
    assert r["typed"]["text"] == "friday" and r["typed"]["showing"] == 4


def test_the_echo_fields_come_from_the_last_clip_that_ended():
    """B1: after_ms counts from the end of the app's last clip to the start of the speech; a clip cut short leaves no tail;
    before any clip has ended nothing is sent."""
    r = _run(LISTEN + """
await listening('t:1');
await utter();
const first = says()[0];
aloudReadFront(); await settle();
aloudPress({ type: 'pointerdown', target: node(['button', '.card']) }); await settle();      // cut short: no tail
await sleep(ALOUD_EAR.echoTailMs + 40); await utter();
console.log(JSON.stringify({ first: { after: first.after_ms, tail: first.tail }, cut: 'after_ms' in says()[1], endAt: aloud.endAt }));""")
    assert r["first"]["tail"] == "Keep it?" and r["first"]["after"] >= 400
    assert r["cut"] is False and r["endAt"] is None


def test_a_lost_microphone_is_said_and_resume_asks_again():
    """B7: a track that ends while listening closes the microphone, says so once, pauses; Resume asks for it again inside
    its tap and wakes a context that is not running (WebKit's interrupted too)."""
    r = _run(LISTEN + DRAWS + """
await listening('t:1');
const t = tracks[tracks.length - 1];
t.readyState = 'ended'; t.onended(); await settle();
const out = { state: aloud.state, mic: aloud.mic, note: aloud.note, live: liveTracks(), bar: aloudBarHtml().includes('Resume') };
const n = gumCalls;
const p = aloudResume(); out.inTap = gumCalls - n;
await p; await settle();
for (let i = 0; i < 3; i++) { audio.onended(); await settle(); }
await sleep(ALOUD_EAR.echoTailMs + 40);
out.resumed = { state: aloud.state, mic: aloud.mic };
const c = ctxs[ctxs.length - 1]; let woke = 0; c.resume = () => { woke++; c.state = 'running'; return Promise.resolve(); };
c.state = 'interrupted'; aloudDeaf(); aloudListen(true); await sleep(20);
out.wokeListening = woke;
aloudPause('page'); c.state = 'interrupted'; await aloudResume(); await settle();
out.wokeResume = woke;
console.log(JSON.stringify(out));""")
    assert r["state"] == "paused" and r["mic"] == "" and r["live"] == 0 and r["bar"]
    assert r["note"] == "The microphone stopped: tap Resume to listen again."
    assert r["inTap"] == 1 and r["resumed"] == {"state": "listening", "mic": "open"}
    assert r["wokeListening"] == 1 and r["wokeResume"] == 2


def test_a_microphone_muted_two_seconds_is_lost_and_one_unmuted_is_kept():
    r = _run(LISTEN + DRAWS + """
await listening('t:1');
const t = tracks[tracks.length - 1];
t.onmute(); await sleep(300); t.onunmute(); await sleep(ALOUD_MUTE_MS);
const out = { kept: aloud.mic };
t.onmute(); await sleep(ALOUD_MUTE_MS + 200);
out.lost = { mic: aloud.mic, state: aloud.state, muteT: aloud.muteT };
console.log(JSON.stringify(out));""")
    assert r == {"kept": "open", "lost": {"mic": "", "state": "paused", "muteT": None}}


def test_any_pause_lets_the_microphone_go_after_the_minute():
    """C6: the quiet pause, a task page over Review or a pause by word, visible: the microphone goes after hiddenCloseMs;
    Resume asks again; a sign-out ends the session on the page."""
    r = _run(LISTEN + DRAWS + """
ALOUD_EAR.hiddenCloseMs = 60;
await listening('t:1');
aloudPause('page'); await sleep(20);
const out = { early: liveTracks() };
await sleep(100);
out.closed = { live: liveTracks(), mic: aloud.mic, state: aloud.state, hideT: aloud.hideT };
console.log(JSON.stringify(out));""")
    assert r == {"early": 1, "closed": {"live": 0, "mic": "", "state": "paused", "hideT": None}}
    assert "if (aloudOn()) { aloudEnd(); aloudBar(); }" in _fn("signedOut")


def test_the_follow_notices_a_takeover_while_the_typed_row_holds_text():
    """B6: with text in the open typed row the follow still reads /api/review/pass/now, and another device taking the
    session over ends this one (microphone closed, the text kept in draft); nothing else is read or redrawn."""
    assert "followCheck(typingNow())" in _fn("followTick") and "typingNow() ||" not in _fn("followTick")
    follow = _fn("followCheck")
    r = _run(LISTEN + DRAWS + """
const reads = [];
let spokenApply = () => { reads.push('spokenApply'); return false; };
""" + follow + """
await listening('t:1');
rp.view = Object.assign(item('t:1'), { id: 1, rev: 1, tray_rev: 1 });
aloudType(true); draft.aloudType = 'later fri';
answer = (path, body) => { reads.push(path); return path === '/api/review/pass/now' ? { pass_id: 1, rev: 2, aloud: { id: 9, device: 'iPhone' } } : routes(path, body); };
await followCheck(true); await settle();
console.log(JSON.stringify({ state: aloud.state, lost: aloud.lost, live: liveTracks(), box: draft.aloudType, reads }));""")
    assert r["state"] == "off" and r["lost"] == "Review aloud moved to iPhone" and r["live"] == 0
    assert r["box"] == "later fri" and r["reads"] == ["/api/review/pass/now"]


def test_a_turn_dropped_because_the_item_moved_says_so_before_the_new_item():
    """C3: the server's sentence for a spoken turn whose item moved is said, then the item now in front is read."""
    r = _run(LISTEN + DRAWS + """
await listening('t:1');
sayAnswer = body => ({ turn: { seq: body.seq, how: 'dropped', what: 'moved', heard: null },
  reply: [{ id: 'mv', part: 'reply', text: 'That item moved before I took your answer; nothing was staged.' }],
  question: null, reread: false, pause: false, stop: false, applied: null, tray: null, pass: item('t:2') });
const plays = audio.plays.length;
await utter(); audio.onended(); await settle();
console.log(JSON.stringify({ plays: audio.plays.slice(plays), key: aloud.key }));""")
    assert r["plays"][:2] == ["blob:mv", "blob:2a"] and r["key"] == "t:2"


# --- stage 4, task 1: stage 3's leftovers ----------------------------------------------------------------------------

def test_a_counted_press_clears_the_question_while_paused():
    """Ruling 28, item 3: a press the server counts drops its question there in any session state, so a question kept
    while paused is not drawn after Resume; a press it does not count, or a key typed in a box, keeps it."""
    r = _run("""
live(); aloud.state = 'paused';
const asked = { seq: 3, ask: 'Apply one decision?', kind: 'apply' };
const out = {};
aloud.question = asked;
aloudPress({ type: 'pointerdown', target: optEl('list') });
out.list = aloud.question;
aloudPress({ type: 'keydown', key: 'd', target: node(['textarea']) });
out.typed = aloud.question;
aloudPress({ type: 'pointerdown', target: optEl('done') });
out.done = aloud.question; out.state = aloud.state;
aloud.question = asked;
aloudPress({ type: 'keydown', key: 'k', target: node(['body']) });
out.key = aloud.question;
for (const st of ['waiting', 'starting']) { aloud.state = st; aloud.question = asked; aloudPress({ type: 'pointerdown', target: optEl('keep') }); out[st] = aloud.question; }
console.log(JSON.stringify(out));""")
    assert r["list"] == r["typed"] == {"seq": 3, "ask": "Apply one decision?", "kind": "apply"}
    assert r["done"] is None and r["state"] == "paused" and r["key"] is None
    assert r["waiting"] is None and r["starting"] is None


CARD_OPT = """
// A press on a Review option inside the card in front (the settle guard holds these, rvSettles).
const cardOpt = o => { const b = { dataset: { opt: o }, closest: s => s === '#panel' || s === '.review .card' ? {} : null };
  return { closest: s => s === '[data-opt]' ? b : s === '#aloud' ? null : s.split(',').map(x => x.trim()).some(x => x === 'button' || x === '[data-opt]') ? {} : null }; };
"""


def test_a_press_the_settle_guard_drops_is_not_counted():
    """Ruling 28, item 7: a press on the card that the settle guard drops (RV_SETTLE_MS after a new item came in front,
    measured as the guard measures it) is not one the server counts, so the turn's answer and the question stay."""
    r = _run(CARD_OPT + """
const out = {};
rp.drawnAt = Date.now();
out.heldKeep = aloudCounts({ type: 'pointerdown', target: cardOpt('keep') });
out.heldFree = aloudCounts({ type: 'pointerdown', target: cardOpt('next') });
out.panelOnly = aloudCounts({ type: 'pointerdown', target: optEl('keep') });
live(); aloud.state = 'asking'; aloud.question = { seq: 2, ask: 'Did you say done?', kind: 'heard' };
aloudPress({ type: 'pointerdown', target: cardOpt('drop') });
out.asking = { state: aloud.state, question: aloud.question };
rp.drawnAt = Date.now() - RV_SETTLE_MS - 50;
out.settled = aloudCounts({ type: 'pointerdown', target: cardOpt('keep') });
aloudPress({ type: 'pointerdown', target: cardOpt('drop') });
out.after = { state: aloud.state, question: aloud.question };
console.log(JSON.stringify(out));""")
    assert r["heldKeep"] is False and r["heldFree"] is True and r["panelOnly"] is True
    assert r["asking"] == {"state": "asking", "question": {"seq": 2, "ask": "Did you say done?", "kind": "heard"}}
    assert r["settled"] is True and r["after"] == {"state": "listening", "question": None}


def test_the_count_mirrors_the_settle_guard():
    # The same clock, constant and test as the guard on the card's options (wire()).
    assert "rvSettles(b.dataset.opt, !!b.closest('.review .card')) && Date.now() - rp.drawnAt < RV_SETTLE_MS" in JS
    counts = _fn("aloudCounts")
    assert "rvSettles(" in counts and "Date.now() - rp.drawnAt < RV_SETTLE_MS" in counts and "'.review .card'" in counts


# --- stage 4, task 10: the page's part of a sentence (thinking, the reply as it comes, the ending) ---------------------

CLAUDE = """
// GET /api/aloud/reply, answered by hand (DEFER's `later`): each poll waits until the test resolves it.
const replyCalls = () => calls.filter(c => c.path.startsWith('/api/aloud/reply'));
const query = c => Object.fromEntries(new URLSearchParams(c.path.split('?')[1]));
const handed = body => ({ turn: { seq: body.seq, how: 'claude', what: null, heard: body.text || 'what did her <mail> say' }, reply: [], question: null,
  reread: false, pause: false, stop: false, applied: null, tray: null, pass: undefined, claude: { seq: body.seq } });
const S = (id, text) => ({ id, part: 'reply', text });
const R = extra => Object.assign({ seq: 1, sentences: [], status: null, done: false, passed: false, question: null, tray: null, pass: null }, extra || {});
let replyAnswer = path => later('/api/aloud/reply');
answer = (path, body) => path.startsWith('/api/aloud/reply') ? replyAnswer(path) : routes(path, body);
const reply = async (i, r) => { pending['/api/aloud/reply'][i](r); await settle(); };
// The card's conversation (app.js placeOf / loadPlace), recorded.
const reloaded = [];
globalThis.placeOf = (origin, id) => ({ key: origin + ':' + id, origin, id });      // the controller's functions are top level
globalThis.loadPlace = pl => { reloaded.push(pl.key); return Promise.resolve(); };
// The blip, on the microphone's audio context.
const blips = [];
AudioContext.prototype.createOscillator = function () { const o = { frequency: { value: 0 }, connect: n => n, start: t => { o.at = t; }, stop: t => { blips.push({ hz: o.frequency.value, s: t - o.at, gain: o.g && o.g.gain.value }); } }; this.osc = o; return o; };
AudioContext.prototype.createGain = function () { const g = { gain: { value: 1 }, connect: n => n }; if (this.osc) this.osc.g = g; return g; };
AudioContext.prototype.currentTime = 0; AudioContext.prototype.destination = {};
"""


def test_a_sentence_thinks_then_speaks():
    r = _run(DEFER + LISTEN + CLAUDE + """
await listening('t:1');
sayAnswer = handed;
const plays = audio.plays.length;
await utter();
const out = { state1: aloud.state, poll1: query(replyCalls()[0]), bar1: aloudBarHtml(), blips: blips.slice(), turn: aloud.turn, ears: aloud.ears };
await reply(0, R({ sentences: [S('r1', 'Her mail says Friday.'), S('r2', 'She asks for the slides.')] }));
out.plays1 = audio.plays.slice(plays); out.state2 = aloud.state; out.bar2 = aloudBarHtml(); out.poll2 = query(replyCalls()[1]);
audio.onended(); await settle();
out.plays2 = audio.plays.slice(plays);
audio.onended(); await settle();
out.state3 = aloud.state;
await reply(1, R({ status: 'Searching mail' }));
out.bar3 = aloudBarHtml(); out.poll3 = query(replyCalls()[2]);
await reply(2, R({ done: true, tray: { rev: 5, entries: [] }, pass: item('t:1') }));
await sleep(ALOUD_EAR.echoTailMs + 40);
out.state = aloud.state; out.tray = trayAnswers.slice(-1); out.pass = passAnswers.length; out.reloaded = reloaded; out.turnEnd = aloud.turn; out.claude = aloud.claude;
out.polls = replyCalls().length; out.vad = vads[0].listening;
console.log(JSON.stringify(out));""")
    assert r["state1"] == "thinking" and r["turn"] == 1 and r["ears"] is False
    assert r["poll1"] == {"session_id": "7", "seq": "1", "after": "0"}
    assert "One moment…" in r["bar1"] and "Heard “what did her &lt;mail&gt; say”" in r["bar1"]
    assert r["blips"] == [{"hz": 660, "s": 0.12, "gain": 0.08}]
    assert r["plays1"] == ["blob:r1"] and r["state2"] == "speaking" and "Her mail says Friday." in r["bar2"]
    assert r["poll2"]["after"] == "2"
    # B9: between two sentences of one reply the bar stays Answering (no flip to One moment…); the tool at work is shown
    assert r["plays2"] == ["blob:r1", "blob:r2"] and r["state3"] == "speaking"
    assert "Searching mail" in r["bar3"] and "Answering" in r["bar3"] and "One moment…" not in r["bar3"] and r["poll3"]["after"] == "2"
    assert r["state"] == "listening" and r["tray"] == [{"rev": 5, "entries": []}] and r["pass"] >= 1
    assert r["reloaded"] == ["review:1"] and r["turnEnd"] == 0 and r["claude"] is None
    assert r["polls"] == 3 and r["vad"] is True


def test_it_is_deaf_while_thinking():
    r = _run(DEFER + LISTEN + CLAUDE + """
await listening('t:1');
sayAnswer = handed;
await utter();
const out = { says: says().length };
await utter();
out.thinking = { says: says().length, state: aloud.state, ears: aloud.ears, vad: vads[0].listening };
draft.aloudType = 'move it to friday'; typedBox.value = draft.aloudType;
await aloudTypedSend();
out.typed = { says: says().length, draft: draft.aloudType, box: typedBox.value };
out.yes = aloudBarHtml().includes('data-aloud="mic"') ? aloudBarHtml().includes('aria-label="Listen" title="Listen" disabled') : null;
await reply(0, R({ sentences: [S('r1', 'One.'), S('r2', 'Two.')] }));
await utter(); await aloudTypedSend();
out.speaking = { says: says().length, state: aloud.state, vad: vads[0].listening, draft: draft.aloudType };
console.log(JSON.stringify(out));""")
    assert r["says"] == 1
    assert r["thinking"] == {"says": 1, "state": "thinking", "ears": False, "vad": False}
    assert r["typed"] == {"says": 1, "draft": "move it to friday", "box": "move it to friday"}
    assert r["yes"] is True
    assert r["speaking"] == {"says": 1, "state": "speaking", "vad": False, "draft": "move it to friday"}


def test_a_typed_sentence_goes_to_claude_and_its_box_is_cleared():
    r = _run(DEFER + LISTEN + CLAUDE + """
await listening('t:1');
sayAnswer = handed;
draft.aloudType = 'What does the latest mail on this say?'; typedBox.value = draft.aloudType;
await aloudTypedSend();
const out = { state: aloud.state, sent: says().slice(-1)[0].text, draft: draft.aloudType, bar: aloudBarHtml() };
console.log(JSON.stringify(out));""")
    assert r["state"] == "thinking" and r["sent"] == "What does the latest mail on this say?" and r["draft"] == ""
    assert "Heard “What does the latest mail on this say?”" in r["bar"]


def test_a_counted_press_lets_the_reply_go():
    r = _run(DEFER + LISTEN + CLAUDE + DRAWS + """
await listening('t:1');
sayAnswer = handed;
await utter();
await reply(0, R({ sentences: [S('r1', 'One.'), S('r2', 'Two.')] }));
audio.onended(); await settle();
const out = { playing: audio.plays.slice(-1), state: aloud.state };
const p = audio.pauses;
aloudPress({ type: 'pointerdown', target: optEl('next') });
out.paused = audio.pauses > p; out.after = aloud.state; out.aborted = replyCalls()[1].signal.aborted; out.claude = aloud.claude; out.turn = aloud.turn;
const plays = audio.plays.length;
await reply(1, R({ sentences: [S('r3', 'Three.')], done: true, tray: { rev: 9, entries: [{ key: '1:due' }] }, pass: item('t:1') }));
out.late = { plays: audio.plays.length - plays, trays: trayAnswers.length, reloaded: reloaded.length, polls: replyCalls().length };
// The press's own answer brings the next item in front: it is read, as after any press.
rp.view = item('t:2'); rp.drawn = 't:2'; aloudFront('t:2'); await settle();
out.next = { speak: speaks().slice(-1)[0].body.key, plays: audio.plays.slice(-1) };
console.log(JSON.stringify(out));""")
    assert r["playing"] == ["blob:r2"] and r["state"] == "speaking"
    assert r["paused"] is True and r["after"] == "listening" and r["aborted"] is True and r["claude"] is None and r["turn"] == 0
    assert r["late"] == {"plays": 0, "trays": 0, "reloaded": 0, "polls": 2}
    assert r["next"] == {"speak": "t:2", "plays": ["blob:2a"]}


def test_a_press_the_server_does_not_count_lets_the_reply_go_and_reads_again():
    """Fix round 1, Ruling 22: any press on a Review control while a reply is said (or made) stops the voice at once and lets
    the reply go: the poll aborted, a late answer ignored, the tray and the pass read again (the server's turn was not
    passed), no item read by itself, listening after the echo's tail."""
    r = _run(DEFER + LISTEN + CLAUDE + """
await listening('t:1');
sayAnswer = handed;
await utter();
await reply(0, R({ sentences: [S('r1', 'One.'), S('r2', 'Two.')] }));
const p = audio.pauses, re = rereads.length, tp = polls.length, sp = speaks().length;
aloudPress({ type: 'pointerdown', target: optEl('list') });
const out = { paused: audio.pauses > p, aborted: replyCalls()[1].signal.aborted, claude: aloud.claude, turn: aloud.turn, now: aloud.state };
await settle();
out.rereads = rereads.length - re; out.trayPolls = polls.length - tp;
const plays = audio.plays.length;
await reply(1, R({ sentences: [S('r3', 'Late.')], done: true, tray: { rev: 9, entries: [{ key: '1:due' }] }, pass: item('t:1') }));
await sleep(ALOUD_EAR.echoTailMs + 40);
out.late = { plays: audio.plays.length - plays, trays: trayAnswers.length, reloaded: reloaded.length, polls: replyCalls().length };
out.state = aloud.state; out.speaks = speaks().length - sp; out.vad = vads[0].listening;
console.log(JSON.stringify(out));""")
    assert r == {"paused": True, "aborted": True, "claude": None, "turn": 0, "now": "listening", "rereads": 1, "trayPolls": 1,
                 "late": {"plays": 0, "trays": 0, "reloaded": 0, "polls": 2}, "state": "listening", "speaks": 0, "vad": True}


def test_a_press_the_server_does_not_count_while_thinking_lets_the_reply_go():
    r = _run(DEFER + LISTEN + CLAUDE + """
await listening('t:1');
sayAnswer = handed;
await utter();
const re = rereads.length, plays = audio.plays.length;
aloudPress({ type: 'pointerdown', target: node(['a']) });      // a badge, a link on the card
const out = { aborted: replyCalls()[0].signal.aborted, claude: aloud.claude, state: aloud.state };
await settle();
out.rereads = rereads.length - re;
await reply(0, R({ sentences: [S('r1', 'Late.')], done: true, tray: { rev: 3, entries: [] }, pass: item('t:1') }));
out.late = { plays: audio.plays.length - plays, trays: trayAnswers.length };
// A counted press while thinking: as before (no read again of its own; its answer brings the next item).
sayAnswer = handed;
await sleep(ALOUD_EAR.echoTailMs + 40); await utter();
const re2 = rereads.length;
aloudPress({ type: 'pointerdown', target: optEl('next') });
await settle();
out.counted = { aborted: replyCalls().slice(-1)[0].signal.aborted, claude: aloud.claude, state: aloud.state, rereads: rereads.length - re2 };
console.log(JSON.stringify(out));""")
    assert r == {"aborted": True, "claude": None, "state": "listening", "rereads": 1, "late": {"plays": 0, "trays": 0},
                 "counted": {"aborted": True, "claude": None, "state": "listening", "rereads": 0}}


def test_the_bars_own_buttons_leave_a_reply_to_the_bar():
    """The bar's own buttons are no press on the card: Type leaves the reply going; Pause and Stop do what they always did."""
    r = _run(DEFER + LISTEN + CLAUDE + """
await listening('t:1');
sayAnswer = handed;
await utter();
await reply(0, R({ sentences: [S('r1', 'One.')] }));
const p = audio.pauses;
aloudPress({ type: 'pointerdown', target: node(['button', '#aloud']) });
const out = { type: { paused: audio.pauses > p, state: aloud.state, claude: !!aloud.claude, aborted: replyCalls()[1].signal.aborted } };
const re = rereads.length;
aloudPause('pause'); await settle();
out.pause = { state: aloud.state, claude: aloud.claude, aborted: replyCalls()[1].signal.aborted, rereads: rereads.length - re };
await aloudResume(); await settle();
console.log(JSON.stringify(out));""")
    assert r["type"] == {"paused": False, "state": "speaking", "claude": True, "aborted": False}
    assert r["pause"] == {"state": "paused", "claude": None, "aborted": True, "rereads": 1}


def test_a_poll_that_fails_listens_again():
    r = _run(DEFER + LISTEN + CLAUDE + """
const out = {};
await listening('t:1');
sayAnswer = handed;
// A poll that fails (a 500): said, the tray and the pass read again, listening.
replyAnswer = path => { const e = new Error(500); e.status = 500; e.detail = 'boom'; throw e; };
await utter(); await sleep(ALOUD_EAR.echoTailMs + 40);
out.failed = { state: aloud.state, bar: aloudBarHtml(), polls: polls.length, rereads: rereads.length, claude: aloud.claude, turn: aloud.turn };
// A poll with no answer in pollMs: given up, aborted, and its late answer ignored.
ALOUD_EAR.pollMs = 60;
replyAnswer = path => later('/api/aloud/reply');
await utter(); await sleep(120);
out.slow = { state: aloud.state, aborted: replyCalls().slice(-1)[0].signal.aborted, polls: polls.length };
const plays = audio.plays.length;
await reply(0, R({ sentences: [S('x', 'Late.')], done: true }));
out.slowLate = audio.plays.length - plays;
// A turn past claudeMs, its polls coming back empty: given up.
ALOUD_EAR.pollMs = 25000; ALOUD_EAR.claudeMs = 150;
replyAnswer = path => new Promise(res => setTimeout(() => res(R()), 20));
await sleep(ALOUD_EAR.echoTailMs + 40); await utter(); await sleep(250);
out.long = { state: aloud.state, bar: aloudBarHtml(), claude: aloud.claude };
// A typed sentence that gets no answer: the page's own sentence about the request (B9).
ALOUD_EAR.claudeMs = 95000;
replyAnswer = path => { const e = new Error('Failed to fetch'); e.network = true; throw e; };
draft.aloudType = 'can you look something up'; await aloudTypedSend(); await settle();
out.typed = { state: aloud.state, bar: aloudBarHtml() };
// A 409: the session is not this page's any more.
replyAnswer = path => { const e = new Error(409); e.status = 409; e.body = { detail: 'not live', why: 'taken_over', live: { id: 9, device: 'iPhone' } }; throw e; };
await sleep(ALOUD_EAR.echoTailMs + 40); await utter();
out.lost = { state: aloud.state, lost: aloud.lost };
console.log(JSON.stringify(out));""")
    f = r["failed"]
    assert f["state"] == "listening" and "No reply came in time." in f["bar"] and "Could not hear" not in f["bar"]      # B9
    assert f["polls"] >= 1 and f["rereads"] >= 1 and f["claude"] is None and f["turn"] == 0
    assert r["slow"]["state"] == "listening" and r["slow"]["aborted"] is True and r["slow"]["polls"] >= 2
    assert r["slowLate"] == 0
    assert r["long"]["state"] == "listening" and "No reply came in time." in r["long"]["bar"] and r["long"]["claude"] is None
    assert "No reply came in time." in r["typed"]["bar"] and "did not reach" not in r["typed"]["bar"]
    assert r["lost"] == {"state": "off", "lost": "Review aloud moved to iPhone"}


def test_a_final_without_a_tray_or_a_pass_reads_them_again_and_passed_lets_go():
    r = _run(DEFER + LISTEN + CLAUDE + """
const out = {};
await listening('t:1');
sayAnswer = handed;
await utter();
await reply(0, R({ done: true }));
out.none = { trays: trayAnswers.length, polls: polls.length, rereads: rereads.length, state: aloud.state };
await sleep(ALOUD_EAR.echoTailMs + 40);
await utter();
await reply(1, R({ sentences: [S('r1', 'One.')] }));
const p = audio.pauses;
await reply(2, R({ passed: true, done: true }));
out.passed = { paused: audio.pauses > p, state: aloud.state, claude: aloud.claude, turn: aloud.turn, polls: replyCalls().length };
console.log(JSON.stringify(out));""")
    assert r["none"]["trays"] == 0 and r["none"]["polls"] >= 1 and r["none"]["rereads"] >= 1 and r["none"]["state"] == "listening"
    assert r["passed"] == {"paused": True, "state": "listening", "claude": None, "turn": 0, "polls": 3}


def test_a_question_in_the_final_is_drawn_not_spoken_again():
    """Fix round 1: the final's question is drawn only once the reply's clips have ended; until then the bar shows the sentence
    being said, and no say names it."""
    r = _run(DEFER + LISTEN + CLAUDE + """
await listening('t:1');
sayAnswer = handed;
await utter();
const q = { seq: 1, ask: 'Mark it done? Its firm date is tomorrow.', kind: 'risky' };
await reply(0, R({ sentences: [S('r1', 'It looks finished.'), S('q1', 'Mark it done? Its firm date is tomorrow.')], done: true, question: q, tray: { rev: 2, entries: [] }, pass: item('t:1') }));
const out = { question: aloud.question, bar1: aloudBarHtml() };
audio.onended(); await settle();
out.question2 = aloud.question; out.bar2 = aloudBarHtml();
audio.onended(); await settle();
out.question3 = aloud.question;
out.state = aloud.state; out.plays = audio.plays.filter(p => /blob:(r1|q1)/.test(p)); out.speaks = speaks().filter(c => c.body.say).length;
out.yes = aloudBarHtml().includes('data-aloud="yes"') && !aloudBarHtml().includes('data-aloud="yes" aria-describedby="aloud-q" disabled');
await sleep(ALOUD_EAR.echoTailMs + 40); sayAnswer = body => ({ turn: { seq: body.seq, how: 'noise', what: null, heard: null }, reply: [], question: null, reread: false, pause: false, stop: false, applied: null, tray: null, pass: undefined, claude: null });
await utter();
out.showing = says().slice(-1)[0].showing;
console.log(JSON.stringify(out));""")
    assert r["question"] is None and "It looks finished." in r["bar1"] and 'data-aloud="yes"' not in r["bar1"]
    assert r["question2"] is None and 'data-aloud="yes"' not in r["bar2"]
    assert r["question3"] == {"seq": 1, "ask": "Mark it done? Its firm date is tomorrow.", "kind": "risky"}
    assert r["state"] == "asking" and r["plays"] == ["blob:r1", "blob:q1"] and r["speaks"] == 0 and r["yes"] is True
    assert r["showing"] == 1


def test_a_question_in_the_final_is_never_drawn_after_a_press_before_it_was_said():
    r = _run(DEFER + LISTEN + CLAUDE + """
await listening('t:1');
sayAnswer = handed;
await utter();
const q = { seq: 1, ask: 'Mark it done?', kind: 'risky' };
await reply(0, R({ sentences: [S('r1', 'It looks finished.'), S('q1', 'Mark it done?')], done: true, question: q, tray: { rev: 2, entries: [] }, pass: item('t:1') }));
aloudPress({ type: 'pointerdown', target: optEl('list') });
await settle(); await sleep(ALOUD_EAR.echoTailMs + 40);
const out = { question: aloud.question, yes: aloudBarHtml().includes('data-aloud="yes"'), state: aloud.state };
sayAnswer = body => ({ turn: { seq: body.seq, how: 'noise', what: null, heard: null }, reply: [], question: null, reread: false, pause: false, stop: false, applied: null, tray: null, pass: undefined, claude: null });
await utter();
out.showing = 'showing' in says().slice(-1)[0];
console.log(JSON.stringify(out));""")
    assert r == {"question": None, "yes": False, "state": "listening", "showing": False}


def test_a_reply_that_moved_the_front_reads_the_new_item_after_it():
    r = _run(DEFER + LISTEN + CLAUDE + DRAWS + """
await listening('t:1');
sayAnswer = handed;
await utter();
await reply(0, R({ sentences: [S('r1', 'Moved on.')], done: true, tray: { rev: 2, entries: [] }, pass: item('t:2') }));
const out = { during: aloud.key, playing: audio.plays.slice(-1) };
audio.onended(); await settle();
out.after = { key: aloud.key, speak: speaks().slice(-1)[0].body.key, plays: audio.plays.slice(-1) };
console.log(JSON.stringify(out));""")
    assert r["during"] == "t:1" and r["playing"] == ["blob:r1"]
    assert r["after"] == {"key": "t:2", "speak": "t:2", "plays": ["blob:2a"]}


def test_a_stage_three_answer_takes_the_stage_three_path():
    """C4: with `claude` null (sentences off, Claude unavailable, a short answer) the page is exactly stage 3: no poll."""
    r = _run(DEFER + LISTEN + CLAUDE + """
await listening('t:1');
sayAnswer = body => ({ turn: { seq: body.seq, how: 'not_understood', what: null, heard: 'look it up' }, reply: [{ id: 'nu', part: 'reply', text: 'I heard it.' }],
  question: null, reread: false, pause: false, stop: false, applied: null, tray: null, pass: undefined, claude: null });
await utter();
const out = { state: aloud.state, polls: replyCalls().length, plays: audio.plays.slice(-1), blips: blips.length };
audio.onended(); await settle(); await sleep(ALOUD_EAR.echoTailMs + 40);
out.after = aloud.state; out.bar = aloudBarHtml(); out.claude = aloud.claude;
console.log(JSON.stringify(out));""")
    assert r == {"state": "speaking", "polls": 0, "plays": ["blob:nu"], "blips": 0, "after": "listening",
                 "bar": r["bar"], "claude": None}
    assert "Heard “look it up”" in r["bar"]
    a = _fn("aloudAnswer")
    assert a.index("if (!r || aloud.turn !== seq) return;") < a.index("r.claude") < a.index("aloud.turn = 0;")


def test_the_ending_is_said_once_and_finished_stops():
    r = _run(DEFER + LISTEN + CLAUDE + """
await listening('t:1');
const out = {};
answer = (path, body) => path === '/api/aloud/speak' && body.say === 'end' ? { key: null, clips: [{ id: 'e1', part: 'said', text: "That's everything. Nothing is staged." }] }
  : path === '/api/aloud/speak' && body.say === 'finished' ? { key: null, clips: [{ id: 'f1', part: 'said', text: 'Everything is applied. Review aloud has stopped.' }] }
  : routes(path, body);
rp.view = { id: 5, state: 'end', list: [] }; rp.drawn = 'end'; aloudFront('end'); await settle();
out.end = { speak: speaks().filter(c => c.body.say).map(c => c.body), plays: audio.plays.slice(-1), state: aloud.state, question: aloud.question };
audio.onended(); await settle();
out.endAfter = aloud.state;
rp.view = item('t:3'); rp.drawn = 't:3'; aloudFront('t:3'); await settle(); aloudPress({ type: 'pointerdown', target: optEl('back') });
rp.view = { id: 5, state: 'end', list: [] }; rp.drawn = 'end'; aloudFront('end'); await settle();
out.again = speaks().filter(c => c.body.say === 'end').length;
rp.view = { id: 6, state: 'empty', list: [] }; rp.drawn = 'empty'; aloudFront('empty'); await settle();
out.otherPass = speaks().filter(c => c.body.say === 'end').length;
audio.onended(); await settle();
rp.view = null; rp.finished = { why: 'applied', left: 0 }; rp.drawn = 'finished'; aloudFront('finished'); await settle();
out.fin = { speak: speaks().filter(c => c.body.say === 'finished').length, plays: audio.plays.slice(-1), state: aloud.state };
audio.onended(); await settle();
out.stopped = { state: aloud.state, lost: aloud.lost, stop: calls.filter(c => c.path === '/api/aloud/stop').map(c => c.body), mic: tracks.filter(t => t.readyState === 'live').length, bar: aloudBarHtml() };
console.log(JSON.stringify(out));""")
    assert r["end"] == {"speak": [{"session_id": 7, "say": "end"}], "plays": ["blob:e1"], "state": "speaking", "question": None}
    assert r["endAfter"] == "listening" and r["again"] == 1 and r["otherPass"] == 2
    assert r["fin"] == {"speak": 1, "plays": ["blob:f1"], "state": "speaking"}
    s = r["stopped"]
    assert s["state"] == "off" and s["lost"] == "Everything is applied. Review aloud has stopped." and s["stop"] == [{"session_id": 7, "why": "stopped"}]
    assert s["mic"] == 0 and "Everything is applied." in s["bar"]


def test_finished_waits_for_the_reply_being_said():
    """A spoken Apply that ends the pass: its reply is said to the end, then the finished sentence, then it stops."""
    r = _run(DEFER + LISTEN + CLAUDE + """
await listening('t:1');
answer = (path, body) => path === '/api/aloud/speak' && body.say === 'finished' ? { key: null, clips: [{ id: 'f1', part: 'said', text: 'Everything is applied. Review aloud has stopped.' }] } : routes(path, body);
aloudReply([{ id: 'ap', part: 'reply', text: 'Applied three changes.' }]); await settle();
rp.view = null; rp.finished = { why: 'applied', left: 0 }; rp.drawn = 'finished'; aloudFront('finished'); await settle();
const out = { playing: audio.plays.slice(-1), speaks: speaks().filter(c => c.body.say === 'finished').length };
audio.onended(); await settle();
out.then = audio.plays.slice(-1);
audio.onended(); await settle();
out.state = aloud.state;
console.log(JSON.stringify(out));""")
    assert r == {"playing": ["blob:ap"], "speaks": 0, "then": ["blob:f1"], "state": "off"}


def test_a_sessions_end_lets_the_reply_go():
    r = _run(DEFER + LISTEN + CLAUDE + """
await listening('t:1');
sayAnswer = handed;
await utter();
await aloudStop('stopped');
const out = { aborted: replyCalls()[0].signal.aborted, claude: aloud.claude, replyReq: aloud.replyReq, replyT: aloud.replyT, claudeT: aloud.claudeT, endSaid: aloud.endSaid };
const plays = audio.plays.length;
await reply(0, R({ sentences: [S('r1', 'Late.')], done: true, tray: { rev: 1, entries: [] }, pass: item('t:1') }));
out.late = { plays: audio.plays.length - plays, trays: trayAnswers.length };
console.log(JSON.stringify(out));""")
    assert r == {"aborted": True, "claude": None, "replyReq": None, "replyT": None, "claudeT": None, "endSaid": None,
                 "late": {"plays": 0, "trays": 0}}
    ear = re.search(r"\n  const ALOUD_EAR = \{.*\};", JS).group(0)
    assert "pollMs: 25000" in ear and "claudeMs: 95000" in ear              # A8: a 30 s start plus a 60 s turn
    assert "thinking: 'One moment…'" in re.search(r"\n  const ALOUD_WORD = \{.*\};", JS).group(0)


def test_the_sentences_switch_in_settings():
    s = _fn("renderSettings")
    assert ("f('review.aloud.sentences', 'Answer sentences with Claude', 'While Review aloud listens, anything longer than a short answer "
            "(“what did her mail say”, “move it to Friday”) goes to one Claude process kept open for the session. A change it makes is staged "
            "and read back; only you apply. About a cent a sentence at API prices, five cents for a session\\'s first; see Log → Usage.', "
            "bool('review.aloud.sentences')") in s
    assert s.index("f('review.aloud.listen'") < s.index("f('review.aloud.sentences'") < s.index("f('speech.voice'")
    assert 'id="aloud-sentences-why"' in s and "aloudSentencesWhy(" in s
    assert "rippleModels(e['claude.aloud.model'])" in s and 'data-key="claude.aloud.model"' in s
    save = _fn("saveSettings")
    assert "snap.has('review.aloud.sentences')" in save and "snap.has('claude.aloud.model')" in save
    assert "aloud-sentences-why" in _fn("aloudSettingsDrawn")
    r = _run("""
const out = {};
aloud.info = { enabled: true, sentences: true, sentences_why: 'Claude is not signed in on this machine, so Review aloud takes only short answers.' };
out.on = aloudSentencesWhy(true); out.off = aloudSentencesWhy(false);
aloud.info = { enabled: true, sentences: true, sentences_why: null };
out.none = aloudSentencesWhy(true);
console.log(JSON.stringify(out));""")
    assert r == {"on": "Claude is not signed in on this machine, so Review aloud takes only short answers.", "off": "", "none": ""}
    from factotum.aloud import session as S
    from factotum import review_mcp
    assert S.SAID["finished"] == "Everything is applied. Review aloud has stopped."
    assert review_mcp.speakable(S.SAID["finished"]) == S.SAID["finished"]


def test_said_aloud_chip(conn):
    from factotum import chat
    th = chat.new_thread(conn, "x", origin="review", task_id=1)
    conn.execute("INSERT INTO chat_messages (thread_id, role, text, created_at, via) VALUES (?, 'user', 'what did her mail say', '2026-11-21T10:00:00', 'aloud')", (th,))
    conn.execute("INSERT INTO chat_messages (thread_id, role, text, created_at) VALUES (?, 'user', 'typed in the box', '2026-11-21T10:01:00')", (th,))
    conn.commit()
    assert [m["via"] for m in chat.messages(conn, th)] == ["aloud", None]
    r = _node("""
const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const md = s => '<p>' + esc(s) + '</p>', andList = a => a.join(', '), tref = n => 'Task-' + n, PHONE = () => false;
""" + _fn("placeMsgHtml") + """
const pl = { key: 'review:1', opts: {} };
console.log(JSON.stringify({
  user: placeMsgHtml(pl, { role: 'user', text: 'what did her <mail> say', via: 'aloud' }),
  ai: placeMsgHtml(pl, { id: 3, role: 'assistant', text: 'Friday.', via: 'aloud', proposals: [] }),
  typed: placeMsgHtml(pl, { role: 'user', text: 'typed' }) }));""")
    assert '<span class="chip aloud-via">Said aloud</span>' in r["user"] and "what did her &lt;mail&gt; say" in r["user"]
    assert '<span class="chip aloud-via">Said aloud</span>' in r["ai"]
    assert "Said aloud" not in r["typed"]


# --- the whole-stage fix pass (2026-11-21): released (A8), the clips at once (B6), the bar's words (B9), the card again (B10) --

NOISE_SAY = """
const noise = body => ({ turn: { seq: body.seq, how: 'noise', what: null, heard: null }, reply: [], question: null, reread: false, pause: false,
  stop: false, applied: null, tray: null, pass: undefined, claude: null });
"""


def test_a_reply_let_go_rides_on_the_next_say_as_released():
    """A8 (Ruling 29): after an uncounted press, a pause, a failed poll or the page's own bound the next say names the reply
    (`released`) so the server lets it go; after a counted press it does not (the server passed it already)."""
    r = _run(DEFER + LISTEN + CLAUDE + NOISE_SAY + """
await listening('t:1');
const out = {};
const next = async () => { await sleep(ALOUD_EAR.echoTailMs + 40); sayAnswer = noise; await utter(); return says().slice(-1)[0]; };
// an uncounted press (the list)
sayAnswer = handed; await utter();
const s1 = says().slice(-1)[0].seq;
aloudPress({ type: 'pointerdown', target: optEl('list') }); await settle();
out.held = aloud.released === s1;
let b = await next(); out.uncounted = b.released === s1; out.cleared = aloud.released;
// a failed poll
replyAnswer = path => { const e = new Error(500); e.status = 500; throw e; };
await sleep(ALOUD_EAR.echoTailMs + 40); sayAnswer = handed; await utter();
const s2 = says().slice(-1)[0].seq;
b = await next(); out.failed = b.released === s2;
// the page's own bound on the whole turn
replyAnswer = path => new Promise(res => setTimeout(() => res(R()), 20)); ALOUD_EAR.claudeMs = 120;
await sleep(ALOUD_EAR.echoTailMs + 40); sayAnswer = handed; await utter(); await sleep(200);
const s3 = says().filter(x => x.text == null).slice(-1)[0].seq;
b = await next(); out.bound = b.released === s3;
// a counted press: nothing rides on the next say
ALOUD_EAR.claudeMs = 95000; replyAnswer = path => later('/api/aloud/reply');
await sleep(ALOUD_EAR.echoTailMs + 40); sayAnswer = handed; await utter();
aloudPress({ type: 'pointerdown', target: optEl('next') }); await settle();
b = await next(); out.counted = 'released' in b;
// a pause
await sleep(ALOUD_EAR.echoTailMs + 40); sayAnswer = handed; await utter();
const s5 = says().slice(-1)[0].seq;
aloudPause('pause'); out.paused = aloud.released === s5;
aloudEnd(); out.ended = aloud.released;
console.log(JSON.stringify(out));""")
    assert r == {"held": True, "uncounted": True, "cleared": None, "failed": True, "bound": True, "counted": False, "paused": True, "ended": None}


def test_released_rides_on_a_typed_say_and_a_tapped_answer_and_is_set_by_a_hidden_page():
    """F5 (final round): `released` rides on every kind of say (a typed line, a tapped Yes / No, not only a voice clip), and the
    pause that comes from the page being hidden sets it as Pause does."""
    r = _run(DEFER + LISTEN + CLAUDE + NOISE_SAY + ASKED + """
await listening('t:1');
const out = {};
const gap = () => sleep(ALOUD_EAR.echoTailMs + 40);
// a reply let go by an uncounted press; the next say is a typed line
sayAnswer = handed; await utter();
const s1 = says().slice(-1)[0].seq;
aloudPress({ type: 'pointerdown', target: optEl('list') }); await settle();
sayAnswer = noise;
aloud.typeOpen = true; draft.aloudType = 'and the other one'; typedBox.value = draft.aloudType;
await aloudTypedSend(); await settle();
let b = says().slice(-1)[0];
out.typed = { text: b.text, released: b.released === s1 }; out.cleared1 = aloud.released;
// a reply let go by an uncounted press; the next say is a tapped No on the question the bar shows
await gap(); sayAnswer = handed; await utter();
const s2 = says().slice(-1)[0].seq;
aloudPress({ type: 'pointerdown', target: optEl('list') }); await settle();
aloud.question = asked;
sayAnswer = body => ({ turn: { seq: body.seq, how: 'answered', what: 'no', heard: null }, reply: [], question: null, reread: false, pause: false, stop: false, applied: null, tray: null, pass: undefined });
aloudAnswerTap(false); await settle();
b = says().slice(-1)[0];
out.tapped = { answer: b.answer, released: b.released === s2 }; out.cleared2 = aloud.released;
// a reply running when the page is hidden
await gap(); sayAnswer = handed; await utter();
const s3 = says().slice(-1)[0].seq;
document.hidden = true; aloudHidden(true);
out.hidden = { state: aloud.state, released: aloud.released === s3 };
console.log(JSON.stringify(out));""")
    assert r == {"typed": {"text": "and the other one", "released": True}, "cleared1": None,
                 "tapped": {"answer": "no", "released": True}, "cleared2": None, "hidden": {"state": "paused", "released": True}}


def test_the_wait_hint_is_set_only_while_the_typed_row_is_open():
    """F5 (final round): a typed Enter held while the row is closed sets no hint, so opening the row later in the same reply
    shows none; one held while it is open shows "Wait for the reply."."""
    r = _run(DEFER + LISTEN + CLAUDE + """
await listening('t:1');
const hint = { hidden: true, textContent: '' };
const get = document.getElementById; document.getElementById = id => id === 'aloud-hint' ? hint : get(id);
sayAnswer = handed; await utter();
aloud.typeOpen = false; draft.aloudType = 'and the other one';
await aloudTypedSend(); aloudBar();
const out = { closed: aloud.waitHint };
aloudType(true);
out.opened = { hidden: hint.hidden, wait: aloud.waitHint };
await aloudTypedSend(); aloudBar();
out.open = { hidden: hint.hidden, text: hint.textContent, wait: aloud.waitHint };
console.log(JSON.stringify(out));""")
    assert r == {"closed": False, "opened": {"hidden": True, "wait": False}, "open": {"hidden": False, "text": "Wait for the reply.", "wait": True}}


def test_each_reply_sentences_clip_is_fetched_as_soon_as_it_comes():
    """B6: the third sentence's clip is fetched when the poll brings it, not when the one before it ends."""
    r = _run(DEFER + LISTEN + CLAUDE + """
await listening('t:1');
sayAnswer = handed; await utter();
const f0 = fetches.length;
await reply(0, R({ sentences: [S('r1', 'One.'), S('r2', 'Two.'), S('r3', 'Three.')] }));
console.log(JSON.stringify({ fetched: fetches.slice(f0).map(f => f.path.split('/').pop()), plays: audio.plays.slice(-1) }));""")
    assert set(r["fetched"]) >= {"r1", "r2", "r3"} and r["plays"] == ["blob:r1"]


def test_the_bars_words_during_a_reply():
    """B9: Claude's reply said is Answering (the item's own reading stays Reading); a typed Enter held meanwhile says "Wait for
    the reply." under the box, once; on a phone what was heard comes first in the thinking line."""
    r = _run(DEFER + LISTEN + CLAUDE + """
await listening('t:1');
const reading = aloudBarHtml();
const hint = { hidden: true, textContent: '' };
const get = document.getElementById; document.getElementById = id => id === 'aloud-hint' ? hint : get(id);
globalThis.PHONE = () => true;
sayAnswer = handed; await utter();
await reply(0, R({ status: 'Searching mail' }));
const out = { phone: aloudThinkingText() };
globalThis.PHONE = () => false;
out.desk = aloudThinkingText();
aloud.typeOpen = true; draft.aloudType = 'and the other one'; typedBox.value = draft.aloudType;
await aloudTypedSend(); aloudBar();
out.hint = { hidden: hint.hidden, text: hint.textContent, sent: says().length };
await reply(1, R({ sentences: [S('r1', 'One.')] }));
out.answering = aloudBarHtml().includes('>Answering<') && !aloudBarHtml().includes('>Reading<');
await reply(2, R({ done: true, tray: { rev: 2, entries: [] }, pass: item('t:1') }));
audio.onended(); await settle(); aloudBar();
out.after = { hint: hint.hidden, wait: aloud.waitHint };
out.reading = reading.includes('>Reading<') || reading.includes('>Listening…<');
console.log(JSON.stringify(out));""")
    assert r["phone"] == "Heard “what did her <mail> say” · Searching mail" and r["desk"] == "Searching mail · Heard “what did her <mail> say”"
    assert r["hint"] == {"hidden": False, "text": "Wait for the reply.", "sent": 1}
    assert r["answering"] is True and r["after"] == {"hint": True, "wait": False} and r["reading"] is True
    assert "answering: 'Answering'" in re.search(r"\n  const ALOUD_WORD = \{.*\};", JS).group(0)
    assert "wait: 'Wait for the reply.'" in re.search(r"\n  const ALOUD_TYPED = \{.*\};", JS).group(0)
    assert re.search(r"\n  const ALOUD_REPLY = \{ late: 'No reply came in time.' \};", JS)


def test_a_pass_another_device_applied_while_a_reply_is_said_is_finished_here():
    """B9 (page M8): the follow draws the finished screen while the reply is said; when the reply ends the finished sentence is
    said and the session stops, as after this page's own Apply."""
    r = _run(DEFER + LISTEN + CLAUDE + """
await listening('t:1');
answer = (path, body) => path.startsWith('/api/aloud/reply') ? replyAnswer(path) : path === '/api/aloud/speak' && body.say === 'finished'
  ? { key: null, clips: [{ id: 'f1', part: 'said', text: 'Everything is applied. Review aloud has stopped.' }] } : routes(path, body);
sayAnswer = handed; await utter();
await reply(0, R({ sentences: [S('r1', 'One.')], done: true, tray: { rev: 2, entries: [] }, pass: item('t:1') }));
rp.view = null; rp.finished = { why: 'applied', left: 0 }; rp.drawn = 'finished'; aloudFront('finished'); await settle();
const out = { during: audio.plays.slice(-1) };
audio.onended(); await settle();
out.fin = { speaks: speaks().filter(c => c.body.say === 'finished').length, plays: audio.plays.slice(-1) };
audio.onended(); await settle();
out.state = aloud.state;
console.log(JSON.stringify(out));""")
    assert r == {"during": ["blob:r1"], "fin": {"speaks": 1, "plays": ["blob:f1"]}, "state": "off"}


def test_a_sessions_end_clears_every_field_of_a_reply():
    r = _run("""
live(); aloud.discard = true; aloud.chain = null; aloud.released = 4; aloud.waitHint = true; aloud.placeAfter = { seq: 4, front: 't:1', left: 2 };
aloudEnd();
console.log(JSON.stringify({ discard: aloud.discard, chain: aloud.chain instanceof Promise, released: aloud.released, wait: aloud.waitHint, place: aloud.placeAfter }));""")
    assert r == {"discard": False, "chain": True, "released": None, "wait": False, "place": None}


def test_the_cards_conversation_is_read_again_after_an_uncounted_press():
    """B10: a reply let go by an uncounted press: the card's conversation is read again once the server's turn has ended, on the
    next say's answer (here) or the follow (`/api/review/pass/now`'s `aloud_claude`)."""
    r = _run(DEFER + LISTEN + CLAUDE + NOISE_SAY + """
await listening('t:1');
sayAnswer = handed; await utter();
aloudPress({ type: 'pointerdown', target: optEl('list') }); await settle();
const before = reloaded.slice();
await sleep(ALOUD_EAR.echoTailMs + 40); sayAnswer = noise; await utter();
console.log(JSON.stringify({ before, after: reloaded.slice(), place: aloud.placeAfter && aloud.placeAfter.left }));""")
    assert r["before"] == [] and r["after"] == ["review:1"] and r["place"] == 1
    f = _fn("followCheck")
    assert "aloud.placeAfter" in f and "n.aloud_claude" in f and "aloudPlaceReload(pa.front)" in f


# ---------- Review aloud, part 5, task 6: the earbud option and the audio session (per device, off by default) ----------
# Two switches kept in this browser's storage, never Settings keys. Earbud mode lets the microphone go while a clip plays (so
# an earbud press reaches the page as a media key) and asks for it again when the owner's turn comes; the session type tells
# WebKit when the app speaks and when it listens. With both off a session makes exactly the calls it made before.

# One whole session: the start, the first item read, listening, a spoken answer that moves to the next item, its reading,
# listening, a pause, a resume, the end.
WHOLE_SESSION = """
aloud.info = { ready: true, listen: true }; rp.view = item('t:1'); rp.drawn = 't:1';
sayAnswer = moved();
await aloudStart(); await settle();
for (let i = 0; i < 3; i++) { audio.onended(); await settle(); }
await sleep(ALOUD_EAR.echoTailMs + 40);
await utter(); await settle();
for (let i = 0; i < 4; i++) { audio.onended(); await settle(); }
await sleep(ALOUD_EAR.echoTailMs + 40);
const listened = aloud.state;
aloudPause('pause'); await settle();
const paused = aloud.state;
await aloudResume(); await settle();
for (let i = 0; i < 3; i++) { audio.onended(); await settle(); }
await sleep(ALOUD_EAR.echoTailMs + 40);
const resumed = aloud.state;
await aloudStop('stopped'); await settle();
"""
# The trace the code made before task 6 (fc1a7f6), captured by running WHOLE_SESSION against it in this harness.
SILENT = re.search(r"const SILENT_WAV = '([^']+)'", JS).group(1)
BEFORE_OPS = ["play", "gum", "/api/aloud/start", "/api/aloud/speak", "play", "play", "/api/aloud/said", "play", "start", "/api/aloud/say",
              "/api/aloud/speak", "pause", "play", "play", "play", "/api/aloud/said", "play", "start", "pause", "play", "/api/aloud",
              "/api/aloud/start", "/api/aloud/speak", "play", "play", "play", "start", "destroy", "/api/aloud/stop"]
BEFORE_PLAYS = [SILENT, "blob:1a", "blob:1b", "blob:1c", "blob:r1", "blob:2a", "blob:2b", "blob:2c", SILENT, "blob:2a", "blob:2b", "blob:2c"]
# The detector's own start / resume as MicVAD does them (detector.md §4): the first start takes getStream, every later one
# resumeStream, and a stream that cannot be had fails the start.
REAL_START = """
// The detector processes frames once started (one is enough for the page's check after an earbud reopen); `vadFrames = false`: none come.
let vadFrames = true;
vadStart = async v => { v.starts = (v.starts || 0) + 1; await (v.starts === 1 ? vadOpts.getStream() : vadOpts.resumeStream()); v.listening = true; if (vadFrames) setImmediate(() => vadOpts.onFrameProcessed({ isSpeech: 0 })); };
const atPlay = []; const realPlay = audio.play; audio.play = function () { atPlay.push(liveTracks()); return realPlay.call(this); };
"""


@pytest.mark.parametrize("stored", ["absent", "zero", "throws"])
def test_both_switches_off_change_nothing(stored):
    """With both per-device switches off (never set, set to anything but '1', or storage that throws) a whole session makes
    exactly the calls it made before task 6: one getUserMedia, no Media Session handler or state, no Audio Session type."""
    setup = {"absent": "", "zero": "lsStore['factotum.aloud.earbud'] = '0'; lsStore['factotum.aloud.sessiontype'] = 'true';",
             "throws": "lsThrow = true;"}[stored]
    # Part 5's fix pass (R6): the element fires its own events here (`playing` after play(), `pause` after the page's own
    # pause() of a playing clip) and the watchdog's bound is short, so the always-on watchdog is armed on every clip of this
    # session. It adds no call to the trace: it sets three handlers on the element and one timer, and acts only on a clip that
    # stands still or pauses by itself, which never happens here.
    watch = """
audioEvents = true; ALOUD_EAR.stallMs = 300;
const armedAt = []; const playW = audio.play; audio.play = function () { const r = playW.call(this); setImmediate(() => setImmediate(() => armedAt.push(aloud.stallT !== null))); return r; };
"""
    r = _run(LISTEN + DRAWS + REAL_START + setup + watch + WHOLE_SESSION + """
console.log(JSON.stringify({ ops, gum: gumCalls, plays: audio.plays, live: liveTracks(), ms: msCalls, msState, as: asWrites, listened, paused, resumed,
  end: aloud.state, keep: vadOpts.resumeStream !== aloudStreamNow && vadOpts.getStream !== aloudStreamNow, atPlay: atPlay.filter(n => n === 0).length,
  armed: armedAt.filter(Boolean).length, stallT: aloud.stallT, note: aloud.note, handlers: [audio.onplaying, audio.onpause, audio.ontimeupdate] }));""")
    assert r["ops"] == BEFORE_OPS and r["plays"] == BEFORE_PLAYS
    assert r["gum"] == 1 and r["ms"] == [] and r["msState"] == [] and r["as"] == []
    assert (r["listened"], r["paused"], r["resumed"], r["end"], r["live"]) == ("listening", "paused", "listening", "off", 0)
    assert r["keep"] is True      # the detector keeps the one stream: getStream / resumeStream as before
    assert r["atPlay"] == 1       # only the silent unlock plays before the microphone is open; every clip plays with it open
    # The watchdog: armed while the session's clips played (never for the two silent unlocks), inert, and gone at the end.
    assert r["armed"] >= 9 and r["stallT"] is None and r["note"] == "" and r["handlers"] == [None, None, None]


def test_earbud_lets_the_microphone_go_while_speaking():
    r = _run(LISTEN + DRAWS + REAL_START + """
lsStore['factotum.aloud.earbud'] = '1';
await listening('t:1');
const out = { first: { gum: gumCalls, state: aloud.state, mic: aloud.mic, live: liveTracks(), vads: vads.length },
  fns: vadOpts.getStream === aloudStreamNow && vadOpts.resumeStream === aloudStreamNow };
// A mute under way when the voice starts: letting go on purpose is never read as a lost microphone.
const t1 = tracks[tracks.length - 1]; t1.onmute();
atPlay.length = 0; ops.length = 0;
rp.view = item('t:2'); rp.drawn = 't:2';
aloudSpeak('t:2'); await settle();
out.speaking = { atPlay: atPlay.slice(), live: liveTracks(), mic: aloud.mic, state: aloud.state, handlers: [t1.onended, t1.onmute, t1.onunmute], gum: gumCalls };
await sleep(ALOUD_MUTE_MS + 100);
out.afterMute = { mic: aloud.mic, state: aloud.state, note: aloud.note };
for (let i = 0; i < 3; i++) { audio.onended(); await settle(); }
const gumAtEnd = gumCalls;
await sleep(ALOUD_EAR.echoTailMs + 40);
out.again = { gumAtEnd, gum: gumCalls, state: aloud.state, mic: aloud.mic, live: liveTracks(), vads: vads.length, destroyed: vads[0].destroyed,
  order: ops.filter(o => o === 'gum' || o === 'start' || o === 'play') };
// The new stream is watched with the session's token: its end is a lost microphone.
const t2 = tracks[tracks.length - 1]; t2.readyState = 'ended'; t2.onended(); await settle();
out.lost = { state: aloud.state, note: aloud.note };
console.log(JSON.stringify(out));""")
    assert r["first"] == {"gum": 2, "state": "listening", "mic": "open", "live": 1, "vads": 1}      # the tap's stream, let go under the first clip, then asked again
    assert r["fns"] is True
    s = r["speaking"]
    assert s["atPlay"] == [0] and s["live"] == 0 and s["mic"] == "open" and s["state"] == "speaking" and s["gum"] == 2
    assert s["handlers"] == [None, None, None]
    assert r["afterMute"] == {"mic": "open", "state": "speaking", "note": ""}
    a = r["again"]
    assert a["gumAtEnd"] == 2 and a["gum"] == 3 and a["state"] == "listening" and a["mic"] == "open" and a["live"] == 1
    assert a["vads"] == 1 and a["destroyed"] is False      # the detector object kept: only the stream went
    assert a["order"][-2:] == ["start", "gum"]      # the detector's start asks for the stream (resumeStream), after the echo's tail
    assert r["lost"] == {"state": "paused", "note": "The microphone stopped: tap Resume to listen again."}


@pytest.mark.parametrize("how", ["refused", "security", "hung"])
def test_a_refused_reopen_pauses_with_the_sentence(how):
    """A reopen refused (NotAllowedError, SecurityError) or never answered (the detector's call bound): the microphone let go,
    paused with the sentence that names Resume; Resume asks again inside its tap. A stream that comes after is stopped."""
    fail = {"refused": "gumFail = Object.assign(new Error('no'), { name: 'NotAllowedError' });",
            "security": "gumFail = Object.assign(new Error('no'), { name: 'SecurityError' });",
            "hung": "gumHold = true; ALOUD_EAR.vadCallMs = 150;"}[how]
    r = _run(LISTEN + DRAWS + REAL_START + """
lsStore['factotum.aloud.earbud'] = '1';
await listening('t:1');
rp.view = item('t:2'); rp.drawn = 't:2';
aloudSpeak('t:2'); await settle();
""" + fail + """
for (let i = 0; i < 3; i++) { audio.onended(); await settle(); }
await sleep(ALOUD_EAR.echoTailMs + 40 + (gumHold ? 250 : 0));
const out = { state: aloud.state, mic: aloud.mic, note: aloud.note, live: liveTracks(), destroyed: vads.every(v => v.destroyed), resume: aloudBarHtml().includes('Resume'),
  noted: aloudBarHtml().includes('The microphone did not open again: tap Resume to listen.') };
if (gumHold) { gumHold = null; gumGive(); await settle(); out.lateLive = liveTracks(); }
gumFail = null;
const n = gumCalls; const p = aloudResume(); out.inTap = gumCalls - n;
await p; await settle();
for (let i = 0; i < 3; i++) { audio.onended(); await settle(); }
await sleep(ALOUD_EAR.echoTailMs + 40);
out.resumed = { state: aloud.state, mic: aloud.mic };
console.log(JSON.stringify(out));""")
    assert r["state"] == "paused" and r["mic"] == "" and r["live"] == 0 and r["destroyed"] is True
    assert r["note"] == "The microphone did not open again: tap Resume to listen." and r["resume"] and r["noted"]
    if how == "hung":
        assert r["lateLive"] == 0      # the stream that came after the bound is stopped at once
    assert r["inTap"] == 1 and r["resumed"]["state"] == "listening" and r["resumed"]["mic"] == "open"


def test_storage_that_throws_is_off():
    r = _run(LISTEN + DRAWS + """
const out = {};
lsStore['factotum.aloud.earbud'] = '1'; lsStore['factotum.aloud.sessiontype'] = '1';
out.on = [aloudDevice('earbud'), aloudDevice('session')];
lsStore['factotum.aloud.earbud'] = 'true'; lsStore['factotum.aloud.sessiontype'] = 'yes';
out.notOne = [aloudDevice('earbud'), aloudDevice('session')];
lsThrow = true;
out.throws = [aloudDevice('earbud'), aloudDevice('session'), aloudDevice('nothing')];
let threw = false; try { aloudDeviceSet('earbud', true); aloudDeviceSet('session', false); } catch (_) { threw = true; }
out.setThrew = threw;
await listening('t:1');
out.session = { gum: gumCalls, ms: msCalls.length, as: asWrites.length, earbud: aloud.earbud, stype: aloud.stype, state: aloud.state };
lsThrow = false;
aloudDeviceSet('earbud', true); aloudDeviceSet('session', true);
out.set = Object.assign({}, lsStore);
aloudDeviceSet('earbud', false);
out.unset = Object.assign({}, lsStore);
console.log(JSON.stringify(out));""")
    assert r["on"] == [True, True] and r["notOne"] == [False, False] and r["throws"] == [False, False, False]
    assert r["setThrew"] is False
    assert r["session"] == {"gum": 1, "ms": 0, "as": 0, "earbud": False, "stype": False, "state": "listening"}
    assert r["set"] == {"factotum.aloud.earbud": "1", "factotum.aloud.sessiontype": "1"}
    assert r["unset"] == {"factotum.aloud.sessiontype": "1"}
    assert re.search(r"const ALOUD_DEVICE = \{ earbud: 'factotum\.aloud\.earbud', session: 'factotum\.aloud\.sessiontype' \};", JS)


def _review_keys():
    """Review's own bubbling key handler, cut out of app.js (the document's keydown listener after Settings' saver)."""
    start = JS.index("  document.addEventListener('keydown', e => {\n    if (!document.getElementById('signedout').hidden) return;")
    body = JS[JS.index("{", JS.index("e => ", start)):JS.index("\n  });", start) + 4]
    return "reviewKeys = e => " + body.rstrip(");") + ";\n"


# Review's key handler as it runs in the page: its stubs record the option and move the pass (DRAWS' passAnswer draws it).
REVIEW_KEYS = """
const signedEl = { hidden: true };
const gidK = document.getElementById; document.getElementById = id => id === 'signedout' ? signedEl : gidK(id);
const runs = [], LIST_TABS = ['today', 'timeline', 'projects', 'search'];
let nextKey = 't:3';
const reviewCurrent = () => ({ state: 'item', kind: 'task', entry: { settled: false } });
const reviewRun = o => { runs.push(o); if (o === 'next') passAnswer(item(nextKey)); };
const openNew = () => runs.push('new'), openFind = () => runs.push('find'), closeSheet = () => runs.push('closeSheet');
"""


def test_media_keys():
    r = _run(LISTEN + DRAWS + REAL_START + REVIEW_KEYS + """
lsStore['factotum.aloud.earbud'] = '1';
const h = navigator.mediaSession.handlers;
await listening('t:1');
const out = { set: msCalls.slice(), meta: navigator.mediaSession.metadata && [navigator.mediaSession.metadata.title, navigator.mediaSession.metadata.artist], pbs: navigator.mediaSession.playbackState };
// Listening: play / pause do nothing (the microphone is open: on the phone no press arrives then anyway).
const p0 = audio.pauses, s0 = speaks().length; h.pause(); h.play(); await settle();
out.listening = { state: aloud.state, paused: audio.pauses - p0, speaks: speaks().length - s0 };
// Speaking: pause stops the voice, the item counts as read (its own clip was heard), then listening.
rp.view = item('t:2'); rp.drawn = 't:2';
aloudSpeak('t:2'); await settle();
out.speakingPbs = navigator.mediaSession.playbackState;
const saidBefore = said().length;
h.pause(); await settle();
out.cut = { state: aloud.state, saidT2: said().length - saidBefore, saidKey: said().slice(-1)[0].body.key, audioPaused: audio.paused, pbs: navigator.mediaSession.playbackState };
await sleep(ALOUD_EAR.echoTailMs + 40);
out.afterCut = aloud.state;
// nexttrack: Review's ] key, dispatched so that the capture listener (aloudPress) and Review's key handler see it as the key.
// Part 5's fix pass (P2): Review's own handler runs after the capture listener, so Next reaches reviewRun and the pass moves.
""" + _review_keys() + """
aloud.question = { seq: 1, ask: 'Keep it?' };
h.nexttrack(); await settle();
out.next = { keys: keydowns.slice(), question: aloud.question, runs: runs.slice(), drawn: rp.drawn, read: spoke('t:3') };
// M1: where a real ] would do nothing (the New task sheet open, a box with the focus, the sign-in screen), the key does
// nothing either: nothing is dispatched, so nothing is counted, and a question or a Claude reply stays.
const k1 = keydowns.length;
aloud.question = { seq: 2, ask: 'Keep it?' };
ui.sheet = 'new'; h.nexttrack(); h.previoustrack(); await settle(); ui.sheet = null;
document.activeElement = { id: 'cmd', matches: sel => sel.split(',').map(x => x.trim()).includes('textarea') }; h.nexttrack(); await settle(); document.activeElement = null;
signedEl.hidden = false; h.nexttrack(); await settle(); signedEl.hidden = true;
out.inert = { keys: keydowns.length - k1, question: aloud.question, runs: runs.length };
reviewKeys = null; rp.view = item('t:2'); rp.drawn = 't:2';
// nexttrack while speaking: the key stops the voice as the key does.
aloudSpeak('t:2'); await settle();
h.nexttrack(); await settle();
out.nextSpeaking = { keys: keydowns.length, state: aloud.state };
await sleep(ALOUD_EAR.echoTailMs + 40);
// previoustrack: the item read again.
const sp = speaks().filter(c => c.body.key === 't:2').length;
h.previoustrack(); await settle();
out.prev = { again: speaks().filter(c => c.body.key === 't:2').length - sp, state: aloud.state };
// A Claude reply being said: the press lets it go as an uncounted press does.
aloud.claude = { seq: 5, front: 't:2', done: false }; aloud.turn = 5; aloud.state = 'speaking';
h.pause(); await settle();
out.claude = { claude: aloud.claude, released: aloud.released, turn: aloud.turn };
await sleep(ALOUD_EAR.echoTailMs + 40);
// Off Review, or under a task page: nothing.
aloudSpeak('t:2'); await settle();
ui.tab = 'search'; h.pause(); h.nexttrack(); await settle();
out.offReview = { state: aloud.state, keys: keydowns.length };
ui.tab = 'review'; ui.page = 5; h.pause(); await settle();
out.page = aloud.state; ui.page = null;
// Paused: play resumes (the server's live session is this page's: a key never takes one over, M2).
aloudPause('pause'); await settle();
const starts = calls.filter(c => c.path === '/api/aloud').length;
answer = (path, body) => path === '/api/aloud' ? { ready: true, listen: true, live: { id: 7 } } : routes(path, body);
h.play(); await settle();
out.resume = { asked: calls.filter(c => c.path === '/api/aloud').length - starts, state: aloud.state };
// The end: every handler set back to null; a handler kept from before does nothing.
const stale = h.pause, staleNext = h.nexttrack;
const n0 = msCalls.length;
await aloudStop('stopped'); await settle();
out.cleared = msCalls.slice(n0);
const k0 = keydowns.length; stale(); staleNext(); await settle();
out.stale = { state: aloud.state, keys: keydowns.length - k0, meta: navigator.mediaSession.metadata, pbs: navigator.mediaSession.playbackState };
console.log(JSON.stringify(out));""")
    acts = ["play", "pause", "stop", "nexttrack", "previoustrack"]
    assert r["set"] == [[a, "fn"] for a in acts]
    assert r["meta"] == ["Review aloud", "Factotum"] and r["pbs"] == "paused"
    assert r["listening"] == {"state": "listening", "paused": 0, "speaks": 0}
    assert r["speakingPbs"] == "playing"
    assert r["cut"] == {"state": "listening", "saidT2": 1, "saidKey": "t:2", "audioPaused": True, "pbs": "paused"}
    assert r["afterCut"] == "listening"
    assert r["next"] == {"keys": ["]"], "question": None, "runs": ["next"], "drawn": "t:3", "read": 1}      # a counted press: the question goes, the pass moves
    assert r["inert"] == {"keys": 0, "question": {"seq": 2, "ask": "Keep it?"}, "runs": 1}
    assert r["nextSpeaking"] == {"keys": 2, "state": "listening"}
    assert r["prev"]["again"] == 1 and r["prev"]["state"] == "speaking"
    assert r["claude"] == {"claude": None, "released": 5, "turn": 0}
    assert r["offReview"] == {"state": "speaking", "keys": 2} and r["page"] == "speaking"
    assert r["resume"]["asked"] == 1
    assert r["cleared"] == [[a, None] for a in acts]
    assert r["stale"] == {"state": "off", "keys": 0, "meta": None, "pbs": "none"}
    # Next is dispatched on the body, where aloudPress (target.closest) and Review's key handler (target.matches) can read it.
    assert "document.body.dispatchEvent(new KeyboardEvent('keydown', { key: ']', bubbles: true }))" in _fn("aloudMediaAction")
    assert "document.addEventListener('keydown', e => { if (ui.tab === 'review') aloudPress(e); }, true);" in JS


def test_earbud_switched_off_clears_the_handlers():
    r = _run(LISTEN + DRAWS + REAL_START + """
lsStore['factotum.aloud.earbud'] = '1';
await listening('t:1');
const n0 = msCalls.length;
aloudDeviceSet('earbud', false);
const out = { cleared: msCalls.slice(n0), earbud: aloud.earbud, keys: aloud.keys };
const g = gumCalls;
rp.view = item('t:2'); rp.drawn = 't:2'; aloudSpeak('t:2'); await settle();
out.live = liveTracks();      // off: the microphone stays open under the voice, as before
for (let i = 0; i < 3; i++) { audio.onended(); await settle(); }
await sleep(ALOUD_EAR.echoTailMs + 40);
out.after = { gum: gumCalls - g, state: aloud.state };
console.log(JSON.stringify(out));""")
    assert r["cleared"] == [[a, None] for a in ["play", "pause", "stop", "nexttrack", "previoustrack"]]
    assert r["earbud"] is False and r["keys"] is False and r["live"] == 1 and r["after"] == {"gum": 0, "state": "listening"}


def test_session_type_follows_speaking_and_listening():
    r = _run(LISTEN + DRAWS + REAL_START + """
lsStore['factotum.aloud.sessiontype'] = '1';
await listening('t:1');
const out = { first: ops.filter(o => o.startsWith('type:') || o === 'play' || o === 'start') };
ops.length = 0;
rp.view = item('t:2'); rp.drawn = 't:2'; aloudSpeak('t:2'); await settle();
for (let i = 0; i < 3; i++) { audio.onended(); await settle(); }
await sleep(ALOUD_EAR.echoTailMs + 40);
out.second = ops.filter(o => o.startsWith('type:') || o === 'play' || o === 'start');
out.live = liveTracks();      // the session type alone never lets the microphone go
await aloudStop('stopped'); await settle();
out.end = asWrites.slice(-1)[0]; out.ms = msCalls.length;
// Switched off: never written. The API absent with the switch on: never written, nothing thrown, no checkbox drawn.
const w = asWrites.length;
lsStore['factotum.aloud.sessiontype'] = '0';
await aloudStart(); await settle(); for (let i = 0; i < 3; i++) { audio.onended(); await settle(); } await sleep(ALOUD_EAR.echoTailMs + 40);
await aloudStop('stopped'); await settle();
out.off = asWrites.length - w;
lsStore['factotum.aloud.sessiontype'] = '1';
const as = navigator.audioSession; delete navigator.audioSession;
await aloudStart(); await settle(); for (let i = 0; i < 3; i++) { audio.onended(); await settle(); } await sleep(ALOUD_EAR.echoTailMs + 40);
out.absent = { state: aloud.state, stype: aloud.stype, checkbox: aloudDeviceHtml().includes('aloud-dev-session') };
await aloudStop('stopped'); await settle();
out.absentWrites = asWrites.length - w;
navigator.audioSession = as;
console.log(JSON.stringify(out));""")
    # The first clip plays before listening ever starts; each clip is preceded by playback, each detector start by play-and-record.
    f = r["first"]
    assert f[0] == "play" and f[1] == "type:playback" and f[2] == "play"      # the silent unlock, then the first clip
    assert f[-2:] == ["type:play-and-record", "start"]
    s = r["second"]
    assert s[:2] == ["type:playback", "play"] and s[-2:] == ["type:play-and-record", "start"]
    assert s.count("type:playback") == 1      # written when it changes, not before every clip
    assert r["live"] == 1 and r["end"] == "auto" and r["ms"] == 0
    assert r["off"] == 0
    assert r["absent"] == {"state": "listening", "stype": False, "checkbox": False} and r["absentWrites"] == 0


def test_device_checkboxes_are_not_settings():
    r = _run("""
const settingsDirty = new Map();
const html = aloudDeviceHtml();
lsStore['factotum.aloud.earbud'] = '1';
const checked = aloudDeviceHtml();
aloudDeviceSet('session', true);
const as = navigator.audioSession; delete navigator.audioSession;
const noApi = aloudDeviceHtml();
navigator.audioSession = as;
console.log(JSON.stringify({ html, checked, noApi, dirty: settingsDirty.size, store: Object.assign({}, lsStore) }));""")
    h = r["html"]
    assert 'id="aloud-dev-earbud"' in h and 'id="aloud-dev-session"' in h
    assert 'id="s-' not in h and "data-key" not in h and "checked" not in h
    assert ("Earbud press interrupts (this device)<span class=\"sub\">The microphone closes while Review aloud speaks, so an earbud press "
            "can stop the voice, and the phone plays at full loudness. Listening starts a moment later.</span>") in h
    assert "Tell the phone when it speaks and when it listens (this device)<span class=\"sub\">Try this if the voice is quiet while listening is on.</span>" in h
    assert 'id="aloud-dev-earbud" data-aloud-dev="earbud" checked' in r["checked"]
    assert "aloud-dev-session" not in r["noApi"] and "aloud-dev-earbud" in r["noApi"]
    assert r["dirty"] == 0 and r["store"] == {"factotum.aloud.earbud": "1", "factotum.aloud.sessiontype": "1"}
    s = _fn("renderSettings")
    assert s.index("f('speech.voice'") < s.index("aloudDeviceHtml()") < s.index("f('links.suggestions_per_review'")
    w = _fn("wire")
    assert "panel.querySelectorAll('[data-aloud-dev]').forEach(el => el.addEventListener('change', () => aloudDeviceSet(el.dataset.aloudDev, el.checked)));" in w
    assert "aloud-dev" not in _fn("saveSettings") and "aloud-dev" not in _fn("controlValue")


def test_a_restart_mid_reply_says_stopped():
    """Part 5, task 7: the service restarts while a Claude reply is being said. The reply's poll fails with a network error
    (the server is gone), then the follow's /api/review/pass/now (the new server) has no live session: the bar says the
    session stopped, with Start again, never "No reply came in time." left over; a clip's late end plays nothing."""
    follow = _fn("followCheck")
    r = _run(DEFER + LISTEN + CLAUDE + """
let spokenApply = () => false;
""" + follow + """
const out = {};
await listening('t:1');
rp.view = Object.assign(item('t:1'), { id: 1, rev: 1, tray_rev: 1 });
sayAnswer = handed;
let failPoll = null;
await utter();
replyAnswer = path => new Promise((res, rej) => { failPoll = rej; });
await reply(0, R({ sentences: [S('r1', 'That item comes from your course reading.')] }));
out.answering = { state: aloud.state, bar: aloudBarHtml() };
const e = new TypeError('Failed to fetch'); e.network = true;
failPoll(e); await settle();
out.failed = { state: aloud.state, claude: aloud.claude, turn: aloud.turn };
answer = (path, body) => path === '/api/review/pass/now' ? { pass_id: 1, rev: 1, tray_rev: 1, aloud: null } : routes(path, body);
await followCheck(false); await settle();
const plays = audio.plays.length;
if (audio.onended) audio.onended();
await settle();
out.lost = { state: aloud.state, lost: aloud.lost, bar: aloudBarHtml(), plays: audio.plays.length - plays, live: tracks.filter(t => t.readyState === 'live').length };
console.log(JSON.stringify(out));""")
    assert r["answering"]["state"] == "speaking" and "Answering" in r["answering"]["bar"]
    assert r["failed"]["claude"] is None and r["failed"]["turn"] == 0
    lost = r["lost"]
    assert lost["state"] == "off" and lost["lost"] == "Review aloud stopped. Tap to start again."
    assert "Review aloud stopped. Tap to start again." in lost["bar"] and "No reply came in time." not in lost["bar"]
    assert 'data-aloud="start"' in lost["bar"] and lost["plays"] == 0 and lost["live"] == 0


# ---------- Part 5, task 8: the phone layout and the microphone's permission ----------

PERM = """
const permEl = { textContent: '', className: '' }, startEl = { title: '' }, listenBox = { checked: true };      // Settings' Listen for answers, ticked
const gid0 = document.getElementById;
let listenShown = true;      // Settings' checkbox is in the DOM (on Review it is not: then GET /api/aloud's listen counts)
document.getElementById = id => id === 'aloud-perm' ? permEl : id === 'aloud-start' ? startEl : id === 's-review.aloud.listen' ? (listenShown ? listenBox : null) : gid0(id);
let permState = 'granted', permThrow = null, permQueries = 0;
const statuses = [];
navigator.permissions = { query: async d => {
  permQueries++; ops.push('perm:' + d.name);
  if (permThrow) throw permThrow;
  const s = { state: permState, onchange: null }; statuses.push(s); return s; } };
"""


def test_permission_line():
    """Part 5, task 8: before the first tap the page says whether this device will let Review aloud use the microphone
    (navigator.permissions.query, asked from aloudInfo): one of the three sentences, or nothing where the browser cannot
    say; a change of the permission redraws the Settings line and the start button's title. The query never runs inside
    the start tap before getUserMedia (an await before it makes iOS refuse the microphone)."""
    assert "const ALOUD_PERM = { granted: 'This device lets Review aloud use the microphone.', prompt: 'This device will ask for the microphone when Review aloud starts.', denied: 'This device refused the microphone. Allow it in the browser or the phone settings, then start again.' };" in JS
    for name in ("aloudStart", "aloudResume", "aloudMicAsk", "aloudMicOpen", "aloudUnlock"):
        assert "aloudPermission" not in _fn(name) and "permissions" not in _fn(name), name
    assert "aloudPermission()" in _fn("aloudInfo")
    s = _fn("renderSettings")
    assert 'id="aloud-perm"' in s and s.index("f('review.aloud.listen'") < s.index('id="aloud-perm"') < s.index("f('review.aloud.sentences'")
    assert "aloud-perm" in _fn("aloudSettingsDrawn") or "aloudPermDrawn()" in _fn("aloudSettingsDrawn")
    r = _run(PERM + LISTEN + """
const out = {};
aloud.info = { ready: true, listen: true };
for (const st of ['granted', 'prompt', 'denied']) {
  permState = st; await aloudPermission();
  out[st] = { perm: aloud.perm, line: aloudPermText(true), el: permEl.textContent, title: startEl.title, start: aloudStartHtml() };
}
out.offLine = aloudPermText(false);
listenBox.checked = false; aloudPermDrawn(); out.boxOff = permEl.textContent; listenBox.checked = true; aloudPermDrawn();
// The permission changes while the page is open (allowed in the browser's settings): the line and the title follow.
const s = statuses[statuses.length - 1]; s.state = 'granted'; s.onchange();
out.changed = { perm: aloud.perm, el: permEl.textContent, title: startEl.title };
out.oldCleared = statuses.slice(0, -1).every(x => x.onchange === null);
// A browser that cannot say: a query that throws, one that answers a state it does not know, no Permissions API.
permThrow = new TypeError("'microphone' is not a valid value"); await aloudPermission();
out.thrown = { perm: aloud.perm, line: aloudPermText(true), el: permEl.textContent, title: startEl.title };
permThrow = null; permState = 'weird'; await aloudPermission();
out.weird = aloud.perm;
const p = navigator.permissions; delete navigator.permissions; await aloudPermission();
out.none = aloud.perm; navigator.permissions = p;
// Listening off: the start button's title says nothing of the microphone (it is never asked for).
permState = 'prompt'; await aloudPermission(); aloud.info = { ready: true, listen: false }; listenShown = false;
out.listenOff = aloudStartHtml(); listenShown = true;
// GET /api/aloud asks it; the start tap never does before getUserMedia.
const q0 = permQueries; answer = (path, body) => path === '/api/aloud' ? { ready: true, listen: true } : routes(path, body);
await aloudInfo(); await settle();
out.infoAsked = permQueries - q0;
answer = routes; ops.length = 0;
await listening('t:1');
out.startOps = ops.slice(0, ops.indexOf('gum') + 1);
out.startPerm = ops.filter(o => o.startsWith('perm')).length;
console.log(JSON.stringify(out));""")
    G = "This device lets Review aloud use the microphone."
    P = "This device will ask for the microphone when Review aloud starts."
    D = "This device refused the microphone. Allow it in the browser or the phone settings, then start again."
    for st, want in (("granted", G), ("prompt", P), ("denied", D)):
        o = r[st]
        assert o["perm"] == st and o["line"] == want and o["el"] == want, st
        assert want in o["title"] and o["title"].startswith("Read each item aloud; answer by tapping as ever"), st
        assert want in o["start"], st
    assert r["offLine"] == "" and r["boxOff"] == ""      # Listen for answers unticked: the microphone is never asked for
    assert r["changed"] == {"perm": "granted", "el": G, "title": r["changed"]["title"]} and G in r["changed"]["title"]
    assert r["oldCleared"]
    assert r["thrown"]["perm"] is None and r["thrown"]["line"] == "" and r["thrown"]["el"] == ""
    assert r["thrown"]["title"] == "Read each item aloud; answer by tapping as ever"
    assert r["weird"] is None and r["none"] is None
    assert P not in r["listenOff"] and "Read each item aloud; answer by tapping as ever" in r["listenOff"]
    assert r["infoAsked"] == 1
    assert r["startOps"][-1] == "gum" and r["startPerm"] == 0


def _phone_aloud_block(css):
    """The phone media block that holds the bar's rules (`.aloud #aloud-row` inside `@media (max-width: 700px)`)."""
    for m in re.finditer(r"@media \(max-width: 700px\) \{", css):
        depth, i = 1, m.end()
        while depth:
            depth += {"{": 1, "}": -1}.get(css[i], 0)
            i += 1
        block = css[m.end():i - 1]
        if ".aloud #aloud-row" in block:
            return block
    raise AssertionError("no phone block for .aloud")


def _rules(block):
    return [(sel.strip(), body) for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", re.sub(r"/\*.*?\*/", "", block, flags=re.S))]


def test_phone_rules():
    """Part 5, task 8: at phone width Yes and No are at least 44 px high and 64 px wide, every button of the bar 44 px high,
    the question at most three lines (R5; its whole text in the title, and the voice says it), nothing of the bar at the bottom of
    the screen, and the sticky bar counts the safe area at the top once (the header's height, then the inset)."""
    css = (WEB / "app.css").read_text(encoding="utf-8")
    rules = _rules(_phone_aloud_block(css))
    def body_of(*sels):
        got = [b for s, b in rules if all(x in [p.strip() for p in s.split(",")] for x in sels)]
        assert got, sels
        return " ".join(got)
    yn = body_of(".aloud .ayes", ".aloud .ano")
    assert "min-height: 44px" in yn and "min-width: 64px" in yn
    ab = body_of(".aloud .ab")
    assert "height: 44px" in ab and "width: 44px" in ab
    assert "-webkit-line-clamp: 3" in body_of(".aloud .aq")
    # While Claude works: what was heard and the tool at work on a row of their own, two lines at most (at 390 px, beside four
    # 44 px buttons, the line showed 'Heard “…' and never the tool).
    th = body_of(".aloud.st-thinking .atext")
    assert "flex: 1 0 100%" in th and "-webkit-line-clamp: 2" in th and "white-space: normal" in th
    assert "min-height: 44px" in body_of(".aloud #aloud-type")
    for s, b in _rules(css[css.index("/* Review aloud (design"):css.index(".pmsg .chip.aloud-via")] + _phone_aloud_block(css)):
        if ".aloud" in s:
            assert "position: fixed" not in b and not re.search(r"(^|[;\s])bottom:", b), s
    top = re.search(r"\n\.aloud \{ position: sticky; top: ([^;]+);", css).group(1)
    assert top.count("safe-area-inset-top") == 1 and "var(--bar-h" in top


def test_settings_links_the_field_checklist():
    r = _run("console.log(JSON.stringify({ h: aloudFieldHtml() }));")
    assert '<a id="aloud-field-link" href="/static/aloud-field.html">What to try on the phone</a>' in r["h"]
    assert "data-key" not in r["h"] and 'id="s-' not in r["h"]
    # drawn in Settings → Review right after the device switches, and the file is not a stamped page asset
    s = _fn("renderSettings")
    assert re.search(r"\$\{aloudDeviceHtml\(\)\}\s*\$\{aloudFieldHtml\(\)\}", s)
    from factotum import api
    assert "aloud-field.html" not in api.STAMPED


# ---------- Part 5's fix pass, the page half (2026-11-21) ----------
# R6: a watchdog for a clip that stops without ending. While a clip of the session plays, a playback clock that stands still
# ALOUD_EAR.stallMs, or a `pause` the page did not cause, pauses the session as Pause does, with one sentence on the bar.

STALL_SAID = "The voice stopped: tap Resume to go on."
STALL = """
audioEvents = true; ALOUD_EAR.stallMs = 120;
const stallNote = () => aloud.note === 'The voice stopped: tap Resume to go on.';
const watched = () => ({ t: aloud.stallT !== null, h: [audio.onplaying, audio.onpause, audio.ontimeupdate].map(f => typeof f) });
"""


def test_a_clip_whose_clock_stands_still_pauses_once_with_the_sentence():
    r = _run(LISTEN + STALL + """
live(); rp.view = item('t:1'); rp.drawn = 't:1';
aloudFront('t:1'); await settle();
const out = { armed: aloud.stallT !== null, playing: aloud.state };
const s0 = speaks().length, p0 = audio.pauses;
await sleep(300);
out.stalled = { state: aloud.state, note: stallNote(), bar: aloudBarHtml(), speaks: speaks().length - s0, pauses: audio.pauses - p0, timer: aloud.stallT };
await sleep(300);
out.later = { state: aloud.state, speaks: speaks().length - s0, pauses: audio.pauses - p0 };
// Resume is the ordinary one: the item read from its start, the sentence gone.
answer = (path, body) => path === '/api/aloud' ? { ready: true, listen: false, live: { id: 7 } } : routes(path, body);
await aloudResume(); await settle();
out.resumed = { state: aloud.state, key: speaks().slice(-1)[0].body.key, note: aloud.note, armed: aloud.stallT !== null };
console.log(JSON.stringify(out));""")
    assert r["armed"] is True and r["playing"] == "speaking"
    s = r["stalled"]
    assert s["state"] == "paused" and s["note"] is True and STALL_SAID in s["bar"] and "Resume" in s["bar"]
    assert s["speaks"] == 0 and s["pauses"] == 1 and s["timer"] is None      # nothing said aloud: only an idle pause speaks
    assert r["later"] == {"state": "paused", "speaks": 0, "pauses": 1}      # once
    assert r["resumed"] == {"state": "speaking", "key": "t:1", "note": "", "armed": True}


def test_a_pause_the_page_did_not_cause_pauses_with_the_sentence():
    r = _run(LISTEN + STALL + """
live(); rp.view = item('t:1'); rp.drawn = 't:1';
aloudFront('t:1'); await settle();
audio.paused = true; audio.onpause(); await settle();
console.log(JSON.stringify({ state: aloud.state, note: stallNote(), bar: aloudBarHtml() }));""")
    assert r["state"] == "paused" and r["note"] is True and STALL_SAID in r["bar"]


def test_a_natural_end_progress_and_the_gaps_between_clips_never_count():
    r = _run(LISTEN + STALL + """
live(); rp.view = item('t:1'); rp.drawn = 't:1';
aloudFront('t:1'); await settle();
const out = {};
// Progress: the clock moves, the timer is set again each time; well past stallMs in all.
for (let i = 0; i < 8; i++) { await sleep(50); advance(); }
out.progress = aloud.state;
// The natural end: `pause` (with ended) then `ended`; disarmed before the next clip is fetched.
clipEnd();
out.gap = aloud.stallT;
await settle();
out.next = { state: aloud.state, armed: aloud.stallT !== null, plays: audio.plays.length };
clipEnd(); await settle(); clipEnd(); await settle();
out.end = { state: aloud.state, timer: aloud.stallT };
await sleep(300);
out.after = { state: aloud.state, note: aloud.note };
console.log(JSON.stringify(out));""")
    assert r["progress"] == "speaking"
    assert r["gap"] is None and r["next"] == {"state": "speaking", "armed": True, "plays": 2}
    assert r["end"] == {"state": "waiting", "timer": None}
    assert r["after"] == {"state": "waiting", "note": ""}


@pytest.mark.parametrize("how", ["pause", "press", "again", "hidden", "hidden-clock", "stop"])
def test_the_pages_own_pauses_and_a_hidden_page_are_not_a_stall(how):
    act = {"pause": "aloudPause('pause');",
           "press": "aloudPress({ type: 'pointerdown', target: node(['button', '.card']) });",
           "again": "aloudReadFront();",
           "hidden": "document.hidden = true; audio.paused = true; audio.onpause();",
           "hidden-clock": "document.hidden = true;",      # hidden with the clock standing: the timer leaves it to the hidden pause
           "stop": "await aloudStop('stopped');"}[how]
    r = _run(LISTEN + STALL + """
live(); rp.view = item('t:1'); rp.drawn = 't:1';
aloudFront('t:1'); await settle();
""" + act + """
await settle();
for (let i = 0; i < 6; i++) { await sleep(50); if (!document.hidden) advance(); }      // a reading begun again plays on; hidden, the clock stands
console.log(JSON.stringify({ state: aloud.state, note: stallNote(), pauses: audio.pauses }));""")
    assert r["note"] is False, how
    want = {"pause": "paused", "press": "waiting", "again": "speaking", "hidden": "speaking", "hidden-clock": "speaking", "stop": "off"}[how]
    assert r["state"] == want, how      # hidden: the page's own hidden pause (visibilitychange) is not the watchdog's


def test_a_reply_waiting_for_its_next_sentence_never_counts():
    r = _run(DEFER + LISTEN + CLAUDE + STALL + """
await listening('t:1');
sayAnswer = handed;
await utter();
await reply(0, R({ sentences: [S('r1', 'Let me look.')] }));
const out = { speaking: aloud.state, armed: aloud.stallT !== null };
clipEnd(); await settle();
out.idle = { idle: aloud.claude && aloud.claude.idle, timer: aloud.stallT };
await sleep(300);
out.after = { state: aloud.state, note: aloud.note, claude: !!aloud.claude };
console.log(JSON.stringify(out));""")
    assert r["speaking"] == "speaking" and r["armed"] is True
    assert r["idle"] == {"idle": True, "timer": None}
    assert r["after"] == {"state": "speaking", "note": "", "claude": True}


def test_a_failed_reply_clip_pausing_the_element_with_the_same_seq_is_not_a_stall():
    r = _run(LISTEN + STALL + """
live(); rp.view = item('t:1'); rp.drawn = 't:1';
aloud.lead = [{ id: 'r9', part: 'reply', text: 'Kept.' }];
aloudFront('t:1'); await settle();
const playing = audio.plays.slice(-1)[0];
audio.onerror(); await settle(); await settle();
const out = { playing, then: audio.plays.slice(-1)[0], state: aloud.state, note: aloud.note, armed: aloud.stallT !== null };
console.log(JSON.stringify(out));""")
    assert r["playing"] == "blob:r9" and r["then"] == "blob:1a"
    assert r["state"] == "speaking" and r["armed"] is True and r["note"].startswith("Could not play the reply")


def test_earbud_a_pause_while_the_microphone_reopens_is_the_pages_own():
    r = _run(LISTEN + STALL + """
live(); rp.view = item('t:1'); rp.drawn = 't:1';
aloudFront('t:1'); await settle();
aloud.earbud = true; aloud.reopening = aloud.micTok;
const n = audio.plays.length;
audio.paused = true; audio.onpause(); await settle();
const out = { replayed: audio.plays.length - n, state: aloud.state, note: aloud.note };
await sleep(300);      // the replay played but the clock never moved: the stall timer judges
out.judged = { state: aloud.state, note: stallNote() };
console.log(JSON.stringify(out));""")
    assert r["replayed"] == 1 and r["state"] == "speaking" and r["note"] == ""
    assert r["judged"] == {"state": "paused", "note": True}


def test_settings_play_and_the_unlock_are_never_watched_and_the_end_clears_it():
    r = _run(LISTEN + STALL + """
answer = (path, body) => path === '/api/aloud/sample' ? { clips: [{ id: 's1', part: 'sample', text: 'This is how.' }] } : routes(path, body);
const out = {};
await aloudSample('af_heart'); await settle();
out.sample = watched();
await sleep(300);
out.sampleMsg = aloud.sampleMsg;
live(); rp.view = item('t:1'); rp.drawn = 't:1';
aloudFront('t:1'); await settle();
out.session = watched();
aloudEnd();
out.ended = watched();
live(); aloudFront('t:1'); await settle();
aloudUnlock();
out.unlocked = watched();
aloudEnd();
aloudSample('af_heart'); await settle();
aloudSampleStop();
out.stopped = watched();
console.log(JSON.stringify(out));""")
    none = {"t": False, "h": ["object", "object", "object"]}
    assert r["sample"] == none and r["sampleMsg"] == ""
    assert r["session"] == {"t": True, "h": ["function", "function", "function"]}
    assert r["ended"] == none and r["unlocked"] == none and r["stopped"] == none


def test_the_watchdog_is_armed_only_in_play_next_for_a_sessions_clip():
    nxt = _fn("aloudPlayNext")
    assert "fail === aloudFailed && aloud.session" in nxt
    failed = re.search(r"const failed = e => \{(.*?)\};", nxt).group(1)
    assert failed.index("aloudUnwatch(") < failed.index("aloudReplyFailed(") and failed.index("aloudUnwatch(") < failed.index("fail(e)")
    ended = re.search(r"a\.onended = \(\) => \{(.*?)\};", nxt, re.S).group(1)
    assert ended.index("aloudUnwatch(") < ended.index("aloudPlayNext(")
    for name in ("aloudEnd", "aloudUnlock", "aloudSampleStop"):
        assert "aloudUnwatch(" in _fn(name), name
    assert "Date.now" not in _fn("aloudWatch") + _fn("aloudStallArm") + _fn("aloudStalled")
    assert re.search(r"const ALOUD_MIC = \{[^\n]*stalled: 'The voice stopped: tap Resume to go on\.'", JS)


# M2 (Ruling 9): a media key never acts on a hidden page, and never takes a live session over from another device.
def test_a_media_key_never_acts_hidden_nor_takes_a_session_over():
    r = _run(LISTEN + DRAWS + REAL_START + """
lsStore['factotum.aloud.earbud'] = '1';
const h = navigator.mediaSession.handlers;
await listening('t:1');
aloudPause('pause'); await settle();
const out = {};
document.hidden = true; const c0 = calls.length;
h.play(); h.nexttrack(); await settle();
out.hidden = { state: aloud.state, calls: calls.length - c0, keys: keydowns.length };
document.hidden = false;
answer = (path, body) => path === '/api/aloud' ? { ready: true, listen: true, live: { id: 9, device: 'iPad' } } : routes(path, body);
const c1 = calls.length;
h.play(); await settle();
out.byKey = { state: aloud.state, lost: aloud.lost, started: calls.slice(c1).filter(c => c.path === '/api/aloud/start').length };
// A Resume TAP still takes over, as designed.
await listening('t:1'); aloudPause('pause'); await settle();
const c2 = calls.length;
await aloudResume(); await settle();
out.byTap = { state: aloud.state, started: calls.slice(c2).filter(c => c.path === '/api/aloud/start').length };
console.log(JSON.stringify(out));""")
    assert r["hidden"] == {"state": "paused", "calls": 0, "keys": 0}
    assert r["byKey"] == {"state": "off", "lost": "Review aloud moved to iPad", "started": 0}
    assert r["byTap"]["started"] == 1 and r["byTap"]["state"] == "speaking"


# M3: Previous does nothing while a reply that ends in stop, pause or read again is being said (aloud.hold).
def test_previous_never_cancels_a_spoken_stop():
    r = _run(LISTEN + DRAWS + REAL_START + """
lsStore['factotum.aloud.earbud'] = '1';
const h = navigator.mediaSession.handlers;
await listening('t:1');
aloudReply([{ id: 'rs', part: 'reply', text: 'Stopping.' }], 'stop'); aloud.hold = true; await settle();
const s0 = speaks().length;
h.previoustrack(); await settle();
const out = { speaks: speaks().length - s0, then: aloud.then, hold: aloud.hold, state: aloud.state };
audio.onended(); await settle();
out.end = aloud.state;
console.log(JSON.stringify(out));""")
    assert r == {"speaks": 0, "then": "stop", "hold": True, "state": "speaking", "end": "off"}


# M4 and M6: earbud mode says Your turn until the detector's start (the microphone asked for again) has resolved, then
# Listening…; a start after which no frame comes within noFramesMs is a microphone that did not open again.
def test_earbud_says_your_turn_until_the_microphone_is_open_again():
    r = _run(LISTEN + DRAWS + REAL_START + """
lsStore['factotum.aloud.earbud'] = '1';
aloud.info = { ready: true, listen: true }; rp.view = item('t:1'); rp.drawn = 't:1';
await aloudStart(); await settle();
gumHold = true;
for (let i = 0; i < 3; i++) { audio.onended(); await settle(); }
await sleep(ALOUD_EAR.echoTailMs + 40);
const out = { held: { state: aloud.state, turn: aloudBarHtml().includes('Your turn'), listening: aloudBarHtml().includes('Listening…'), cls: bar.className } };
gumHold = null; gumGive(); await settle();
out.open = { state: aloud.state, listening: aloudBarHtml().includes('Listening…'), cls: bar.className };
await sleep(ALOUD_EAR.noFramesMs + 200);
out.frames = { state: aloud.state, note: aloud.note };
console.log(JSON.stringify(out));""")
    assert r["held"] == {"state": "listening", "turn": True, "listening": False, "cls": "aloud st-waiting"}
    assert r["open"] == {"state": "listening", "listening": True, "cls": "aloud st-listening"}
    assert r["frames"] == {"state": "listening", "note": ""}      # a frame came: nothing


@pytest.mark.parametrize("earbud", [True, False])
def test_no_frames_after_an_earbud_reopen_pauses_with_the_sentence(earbud):
    r = _run(LISTEN + DRAWS + REAL_START + ("lsStore['factotum.aloud.earbud'] = '1';" if earbud else "") + """
ALOUD_EAR.noFramesMs = 100;
await listening('t:1');
vadFrames = false;
rp.view = item('t:2'); rp.drawn = 't:2'; aloudSpeak('t:2'); await settle();
for (let i = 0; i < 3; i++) { audio.onended(); await settle(); }
await sleep(ALOUD_EAR.echoTailMs + 40 + 250);
console.log(JSON.stringify({ state: aloud.state, note: aloud.note, mic: aloud.mic, timer: aloud.frameT }));""")
    if earbud:
        assert r == {"state": "paused", "note": "The microphone did not open again: tap Resume to listen.", "mic": "", "timer": None}
    else:
        assert r == {"state": "listening", "note": "", "mic": "open", "timer": None}      # earbud mode off: never checked


# M5: with the session-type switch on, the type goes back to auto where the microphone is closed for a pause, a lost
# microphone or one that did not open again; the next listen writes play-and-record.
@pytest.mark.parametrize("how", ["gone", "again", "minute"])
def test_session_type_goes_back_to_auto_when_the_microphone_closes(how):
    act = {"gone": "aloudMicGone(aloud.micTok);", "again": "aloudMicAgain();",
           "minute": "ALOUD_EAR.hiddenCloseMs = 60; aloudPause('pause'); await sleep(120);"}[how]
    r = _run(LISTEN + DRAWS + REAL_START + """
lsStore['factotum.aloud.sessiontype'] = '1';
await listening('t:1');
const w = asWrites.length;
""" + act + """
await settle();
const out = { closed: asWrites.slice(w), state: aloud.state };
answer = (path, body) => path === '/api/aloud' ? { ready: true, listen: true, live: { id: 7 } } : routes(path, body);
await aloudResume(); await settle();
for (let i = 0; i < 3; i++) { audio.onended(); await settle(); }
await sleep(ALOUD_EAR.echoTailMs + 40);
out.after = asWrites.slice(-1)[0]; out.listening = aloud.state;
console.log(JSON.stringify(out));""")
    assert r["closed"] == ["auto"] and r["state"] == "paused"
    assert r["after"] == "play-and-record" and r["listening"] == "listening"


def test_a_sessions_end_forgets_a_reopen():
    r = _run(LISTEN + """
live(); aloud.reopening = 5; aloud.letGoing = true; aloud.earWait = true; aloud.frameT = setTimeout(() => {}, 10000);
aloudEnd();
console.log(JSON.stringify({ reopening: aloud.reopening, letGoing: aloud.letGoing, earWait: aloud.earWait, frameT: aloud.frameT }));""")
    assert r == {"reopening": None, "letGoing": False, "earWait": False, "frameT": None}


# P5: the bar keeps the thinking row's height from the start of a reply to its end (a class from aloudBar), so the card
# does not move when the first sentence starts.
def test_the_bar_keeps_its_height_through_a_reply():
    r = _run(DEFER + LISTEN + CLAUDE + """
await listening('t:1');
const out = { idle: bar.className };
sayAnswer = handed;
await utter();
out.thinking = bar.className;
await reply(0, R({ sentences: [S('r1', 'Let me look.')] }));
out.speaking = bar.className;
audio.onended(); await settle();
out.between = bar.className;
await reply(1, R({ sentences: [], done: true }));
out.ended = bar.className;
console.log(JSON.stringify(out));""")
    assert r["idle"] == "aloud st-listening"
    assert r["thinking"] == "aloud st-thinking claude" and r["speaking"] == "aloud st-speaking claude" and r["between"] == "aloud st-speaking claude"
    assert r["ended"] == "aloud st-listening"
    rules = _rules(_phone_aloud_block((WEB / "app.css").read_text(encoding="utf-8")))
    row = [b for sel, b in rules if ".aloud.claude .atext" in [x.strip() for x in sel.split(",")]]
    assert row and ".aloud.st-thinking .atext" in [x.strip() for sel, b in rules if b == row[0] for x in sel.split(",")]
    assert "min-height" in row[0] and "-webkit-line-clamp: 2" in row[0]
    assert not [sel for sel, b in rules if "min-height" in b and ".aloud .atext" in [x.strip() for x in sel.split(",")]]      # the idle bar never grows


# R4 and P4: beside the start button, only while nothing is read, a device that refused the microphone is said, where
# listening is on (one helper: Settings' checkbox as drawn, else GET /api/aloud's listen).
def test_the_denied_line_beside_the_start_button():
    r = _run(PERM + LISTEN + """
const deniedEl = { textContent: '' };
let boxShown = false;
const gid1 = document.getElementById;
document.getElementById = id => id === 'aloud-denied' ? deniedEl : id === 's-review.aloud.listen' ? (boxShown ? listenBox : null) : gid1(id);
const out = {};
aloud.info = { ready: true, listen: true };
for (const st of ['granted', 'prompt', 'denied']) { permState = st; await aloudPermission(); out[st] = { html: aloudDeniedHtml(), el: deniedEl.textContent }; }
out.listenOff = (aloud.info = { ready: true, listen: false }, aloudDeniedHtml());
aloud.info = { ready: true, listen: true };
boxShown = true; listenBox.checked = false; out.boxOff = [aloudListenOn(), aloudDeniedHtml(), aloudStartTitle()]; listenBox.checked = true; out.boxOn = aloudListenOn(); boxShown = false;
aloud.state = 'speaking'; out.reading = aloudDeniedHtml(); aloudPermDrawn(); out.readingEl = deniedEl.textContent; aloud.state = 'off';
aloudPermDrawn(); out.offEl = deniedEl.textContent;
// The permission given while the page is open: the line goes, in place.
const s = statuses[statuses.length - 1]; s.state = 'granted'; s.onchange();
out.changed = deniedEl.textContent;
out.notReady = (aloud.info = { ready: false, listen: true }, aloudDeniedHtml());
console.log(JSON.stringify(out));""")
    D = "This device refused the microphone. Allow it in the browser or the phone settings, then start again."
    for st in ("granted", "prompt"):
        assert D not in r[st]["html"] and r[st]["el"] == "" and 'id="aloud-denied"' in r[st]["html"], st
    assert D in r["denied"]["html"] and r["denied"]["el"] == D
    assert D not in r["listenOff"]
    assert r["boxOff"][0] is False and D not in r["boxOff"][1] and D not in r["boxOff"][2] and r["boxOn"] is True
    assert D not in r["reading"] and r["readingEl"] == "" and r["offEl"] == D
    assert r["changed"] == "" and r["notReady"] == ""
    nav = _fn("navHtml")
    assert "${aloudDeniedHtml()}" in nav
    assert "aloudListenOn()" in _fn("aloudStartTitle") and "aloudListenOn()" in _fn("aloudPermDrawn")



# ---------- Part 5's fix pass, the page half, the last small round (2026-11-21) ----------

# N1: in earbud mode the page's own stop of the capture under a clip may make the phone pause the element (a route change);
# that pause is the page's, for ALOUD_EAR.letGoMs after every stop: played once, then the stall timer judges.
@pytest.mark.parametrize("path", ["clip", "first-open", "reopen", "none"])
def test_a_pause_from_the_pages_own_let_go_is_not_a_stall(path):
    setup = {
        "clip": """
await listening('t:1');
rp.view = item('t:2'); rp.drawn = 't:2';
aloudSpeak('t:2'); await settle();      // aloudDeaf(true) stops the capture just before the clip plays
""",
        "first-open": """
aloud.info = { ready: true, listen: true }; rp.view = item('t:1'); rp.drawn = 't:1';
gumHold = true;
await aloudStart(); await settle();      // the clip plays while the tap's stream is still on its way
gumHold = null; gumGive(); await settle(); await settle();      // it comes under the clip: let go at once (aloudMicOpen)
""",
        "reopen": """
await listening('t:1');
rp.view = item('t:2'); rp.drawn = 't:2';
aloudSpeak('t:2'); await settle();
gumHold = true;
for (let i = 0; i < 3; i++) { audio.onended(); await settle(); }
await sleep(ALOUD_EAR.echoTailMs + 40);      // the reopen is asked for and held
rp.view = item('t:3'); rp.drawn = 't:3';
aloudSpeak('t:3'); await settle();      // a clip plays before the stream comes
gumHold = null; gumGive(); await settle(); await settle();      // it comes under the clip: let go once the detector is paused
""",
        "none": """
await listening('t:1');
rp.view = item('t:2'); rp.drawn = 't:2';
aloudSpeak('t:2'); await settle();
for (let i = 0; i < 5; i++) { await sleep(45); advance(); }      // the let-go's effect is long past (the clip plays on): a pause now is not the page's
""",
    }[path]
    r = _run(LISTEN + DRAWS + REAL_START + STALL + "lsStore['factotum.aloud.earbud'] = '1'; ALOUD_EAR.letGoMs = 150;" + setup + """
const before = { state: aloud.state, live: liveTracks(), plays: audio.plays.length };
audio.paused = true; audio.onpause(); await settle();
const out = { before, at: { state: aloud.state, replayed: audio.plays.length - before.plays, note: aloud.note } };
for (let i = 0; i < 6; i++) { await sleep(40); advance(); }      // the clip plays on
out.after = { state: aloud.state, note: aloud.note, letGoing: aloud.letGoing };
console.log(JSON.stringify(out));""")
    assert r["before"]["state"] == "speaking" and r["before"]["live"] == 0, r["before"]      # the capture was stopped under the clip
    if path == "none":
        assert r["at"]["state"] == "paused" and r["at"]["note"] == STALL_SAID      # as today
    else:
        assert r["at"] == {"state": "speaking", "replayed": 1, "note": ""}, path
        assert r["after"] == {"state": "speaking", "note": "", "letGoing": False}, path


# N2: after the watchdog's pause the element holds no clip, so a play the page did not start (a system media key) plays nothing.
def test_a_play_after_the_watchdogs_pause_plays_nothing():
    r = _run(LISTEN + STALL + """
live(); rp.view = item('t:1'); rp.drawn = 't:1';
aloudFront('t:1'); await settle();
await sleep(300);
const out = { stalled: aloud.state, src: audio.src };
audio.play(); await settle();      // the browser's default play, from a headset button
out.played = { src: audio.src, state: aloud.state, bar: aloudBarHtml().includes('Paused'), timer: aloud.stallT };
answer = (path, body) => path === '/api/aloud' ? { ready: true, listen: false, live: { id: 7 } } : routes(path, body);
await aloudResume(); await settle();
out.resumed = { state: aloud.state, key: speaks().slice(-1)[0].body.key, src: audio.src };
console.log(JSON.stringify(out));""")
    assert r["stalled"] == "paused" and r["src"] == ""
    assert r["played"] == {"src": "", "state": "paused", "bar": True, "timer": None}
    assert r["resumed"]["state"] == "speaking" and r["resumed"]["key"] == "t:1" and r["resumed"]["src"].startswith("blob:")


# N3: a listen that comes while an earbud start is still pending (ears already on) leaves the start's end to clear Your turn
# and to arm the no-frames check.
def test_a_listen_during_a_pending_earbud_start_still_clears_your_turn():
    r = _run(LISTEN + DRAWS + REAL_START + """
lsStore['factotum.aloud.earbud'] = '1';
await listening('t:1');
vadFrames = false;
rp.view = item('t:2'); rp.drawn = 't:2';
aloudSpeak('t:2'); await settle();
gumHold = true;
for (let i = 0; i < 3; i++) { audio.onended(); await settle(); }
await sleep(ALOUD_EAR.echoTailMs + 40);      // the start is pending on the held stream, ears on
const pending = { ears: aloud.ears, wait: aloud.earWait };
aloudListen(true); await settle();      // e.g. aloudHush from aloudFront while the reopen is held
gumHold = null; gumGive(); await settle(); await settle();
console.log(JSON.stringify({ pending, wait: aloud.earWait, word: aloudBarHtml().includes('Listening…'), frameT: aloud.frameT !== null, cls: bar.className }));""")
    assert r["pending"] == {"ears": True, "wait": True}
    assert r == dict(r, wait=False, word=True, frameT=True, cls="aloud st-listening")


# N4 (Ruling 11): the sheet and focused-box guard is Next's and Previous's only; play, pause and stop act wherever the page is
# shown and signed in, so the earbuds can stop a reply while the typed box keeps the caret after Enter.
@pytest.mark.parametrize("where", ["typed", "sheet"])
def test_pause_by_key_works_with_the_typed_box_focused_or_the_sheet_open(where):
    r = _run(DEFER + LISTEN + CLAUDE + REVIEW_KEYS + _review_keys() + """
lsStore['factotum.aloud.earbud'] = '1';
const h = navigator.mediaSession.handlers;
await listening('t:1');
sayAnswer = handed;
await utter();
await reply(0, R({ sentences: [S('r1', 'The last mail on it came from the registrar.')] }));
""" + ("typedBox.matches = sel => sel.split(',').map(x => x.trim()).includes('input'); typedBox.focus();" if where == "typed" else "ui.sheet = 'new';") + """
const out = { speaking: aloud.state, claude: !!aloud.claude };
const k0 = keydowns.length, r0 = runs.length;
h.nexttrack(); h.previoustrack(); await settle();
out.next = { keys: keydowns.length - k0, runs: runs.length - r0, claude: !!aloud.claude, state: aloud.state };
h.pause(); await settle();
out.paused = { claude: aloud.claude, released: aloud.released, state: aloud.state, audioPaused: audio.paused };
// Hidden or signed out, still nothing.
aloudSpeak('t:1'); await settle();
document.hidden = true; h.pause(); await settle(); out.hidden = aloud.state; document.hidden = false;
signedEl.hidden = false; h.pause(); await settle(); out.signedOut = aloud.state; signedEl.hidden = true;
console.log(JSON.stringify(out));""")
    assert r["speaking"] == "speaking" and r["claude"] is True
    assert r["next"] == {"keys": 0, "runs": 0, "claude": True, "state": "speaking"}
    p = r["paused"]
    assert p["claude"] is None and p["released"] is not None and p["audioPaused"] is True and p["state"] != "speaking"
    assert r["hidden"] == "speaking" and r["signedOut"] == "speaking"
