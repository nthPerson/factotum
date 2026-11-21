"""Review aloud, part 2, task 8: the page reads each item that comes in front (design 2026-11-20-review-aloud §6.1, 6.2, 6.4,
7.1). The controller (`const aloud` and the `aloud*` functions) is cut out of factotum/web/app.js and run in node with stubs
for `api`, `fetch`, the `<audio>` element, `rp`, `ui` and the redraws, so the order of what is played, what is posted and
what a press does are checked as behaviour; the two hooks into the page's one path are pinned in the source."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from factotum import api

WEB = Path(api.__file__).parent / "web"
JS = (WEB / "app.js").read_text(encoding="utf-8")
HTML = (WEB / "index.html").read_text(encoding="utf-8")
NODE = shutil.which("node")


def _fn(name):
    m = re.search(rf"\n  (async )?function {name}\(", JS)
    assert m, name
    i = m.start() + 1
    ends = [x for x in (JS.find("\n  function ", i + 1), JS.find("\n  async function ", i + 1), JS.find("\n  window.", i + 1),
                        JS.find("\n  // ", i + 1)) if x > 0]
    return JS[i:min(ends)]


def _controller():
    """`const aloud`, the ALOUD_* constants and every top-level `aloud…` function."""
    consts = [m.group(0) for m in re.finditer(r"\n  const (?:aloud|ALOUD_\w+|SILENT_WAV) = .*", JS)]
    assert any(c.startswith("\n  const aloud = ") for c in consts), "const aloud"
    names = sorted(set(re.findall(r"\n  (?:async )?function (aloud\w*)\(", JS)))
    return "\n".join(consts) + "\n" + "\n".join(_fn(n) for n in names)


STUBS = r"""
const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const calls = [], fetches = [], revoked = [], renders = [], toasts = [];
let answer = (path, body) => ({});
const api = async (path, opts) => {
  const body = opts && opts.body ? JSON.parse(opts.body) : null;
  calls.push({ path, body });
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
const audio = { src: '', paused: true, plays: [], pauses: 0, onended: null, onerror: null,
  play() { this.paused = false; this.plays.push(this.src); return Promise.resolve(); },
  pause() { this.paused = true; this.pauses++; } };
const bar = { innerHTML: '', hidden: true, className: '' };
const document = { hidden: false, getElementById: id => id === 'aloud-audio' ? audio : id === 'aloud' ? bar : null,
  body: { classList: { toggle() {} } } };
const navigator = { userAgent: 'node' };
const netFail = e => { if (e && typeof e === 'object') e.network = true; throw e; };
const noteBuild = () => {}, expired = r => r.type === 'opaqueredirect' || r.status === 401 || r.status === 403;
let signed = 0; const signedOut = () => { signed++; };
const deviceLabel = () => 'Chrome on Linux';
const typingNow = () => false;
const toast = m => toasts.push(m), render = () => renders.push(1), afterPress = (k, f) => f();
let rp = { view: null };
let ui = { tab: 'review', page: null };
// An element a press lands on: `inside` is every selector it sits inside (itself included).
const node = inside => ({ closest: sel => sel.split(',').map(s => s.trim()).some(s => inside.includes(s)) ? {} : null });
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
    out = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=30)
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
    assert "aloud" not in _fn("typingNow")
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
    assert r["notReady"] == "" and r["speaking"] == "" and r["unknown"] == ""
    assert 'data-aloud="start"' in r["ready"] and "Review aloud" in r["ready"]
