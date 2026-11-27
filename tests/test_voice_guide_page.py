"""The assistant, stage 5, Task 7: the voice guide on the page. What can I say? opens the server's guide over the page (an
overlay: the page is never unloaded, so a live voice session goes on), at /help/voice while open; Close, Esc, the browser's
Back and a tap outside close it; one GET per open and an older answer dropped; every word drawn as text; the header's
control shown only with Review aloud or the assistant on, from the settings the page holds; and the guide's code names
nothing of the voice's controller, which a live session's `aloud` shows unchanged across an open and a close.

Run in node on its stdin (Ruling 13): `tests/test_aloud_page.py`'s `STUBS` and controller (imported, never edited), the
guide's functions and the address functions cut out of factotum/web/app.js."""
import json
import re
import subprocess

import pytest

from test_aloud_page import HTML, JS, NODE, STUBS, _controller, _fn

# 2026-11-26 (the navigation round): the guide's menu, secNavHtml (the one menu component) and voiceGuideNavLook (its marks),
# run with the guide and held to the same rule (nothing of the voice's controller).
GUIDE = ("voiceGuideHtml", "voiceGuideDraw", "voiceGuideOpen", "voiceGuideClose", "voiceGuideShown", "voiceGuideControl",
         "voiceGuideLinkHtml", "voiceGuideClick", "voiceGuideCapture", "voiceGuideNavLook", "secNavHtml")
ADDRESS = ("addressOf", "parseAddress", "setAddress", "applyAddress")
BAD = "<img src=x onerror=alert(1)> &quot; ' \" $&"


def _consts():
    keep = ("  const GUIDE_WORD = ", "  const vguide = ")
    return "\n".join(x for x in JS.splitlines() if x.startswith(keep))


# The page around the guide: its two elements, the address and history (Back is a popstate a moment later, as a browser
# does), the page functions applyAddress may call (recorded), the settings the page holds, and the guide's route answered.
PRE = r"""
const guideEl = { hidden: true, innerHTML: '' }, helpEl = { hidden: true };
const closeBtn = { focused: 0, focus() { this.focused++; } };
const gid0 = document.getElementById;
document.getElementById = id => id === 'voice-guide' ? guideEl : id === 'voice-help' ? helpEl : gid0(id);
document.querySelector = sel => sel === '#voice-guide .vgclose' && !guideEl.hidden ? closeBtn : null;
const location = { pathname: '/review', hash: '' };
const pages = [];
const history = { state: null, stack: [{ path: '/review', state: null }], at: 0, backs: 0,
  pushState(st, _, p) { this.stack = this.stack.slice(0, this.at + 1); this.stack.push({ path: p, state: st }); this.at++; this.state = st; location.pathname = p; },
  replaceState(st, _, p) { this.stack[this.at] = { path: p, state: st }; this.state = st; location.pathname = p; },
  back() { this.backs++; if (this.at === 0) return; this.at--; const e = this.stack[this.at]; this.state = e.state; location.pathname = e.path; setImmediate(() => applyAddress({ type: 'popstate' })); } };
const TABS = ['today', 'timeline', 'projects', 'review', 'search', 'chat', 'log', 'settings'];
const PHONE = () => false;
ui.card = null; ui.laterOpen = false; ui.tab = 'review';
const openCard = () => pages.push('card'), openTask = () => pages.push('task'), jumpTo = () => 'row', closeTask = () => pages.push('close'), openNew = () => pages.push('new');
let settings = null;
const G = { mode: 'review', howto: [{ title: 'Start', steps: ['Tap Talk.'] }], costs: 'Fixed commands are free.',
  groups: [{ key: 'review', title: 'On Review', when: 'While an item is read.', entries: [{ say: 'keep', does: 'Keeps it.', via: 'fast', off: null },
    { say: 'look up the venue', does: 'Claude looks.', via: 'model', off: 'Turn on Web lookups in Settings.' }] }] };
let guideAnswer = () => G;
const aG = answer;
answer = (path, body) => path === '/api/voice/guide' ? guideAnswer() : aG(path, body);
const guideGets = () => calls.filter(c => c.path === '/api/voice/guide').length;
const ev = (o) => Object.assign({ button: 0, ctrlKey: false, metaKey: false, shiftKey: false, altKey: false, isTrusted: true, prevented: 0, stopped: 0,
  preventDefault() { this.prevented++; }, stopPropagation() { this.stopped++; } }, o);
// An element a press or a key lands on: `inside` is every selector it sits inside (itself included).
const at = inside => ({ closest: sel => inside.includes(sel) ? {} : null });
const LINK = at(['a[data-vguide]', 'a']), CLOSE = at(['#voice-guide [data-vg="close"]', '#voice-guide', 'button']), BACKDROP = at(['#voice-guide [data-vg="close"]', '#voice-guide']);
const INSIDE = at(['#voice-guide']), PAGE = at(['button']);
"""


def _run(body):
    if NODE is None:
        pytest.skip("node is not installed")
    funcs = "\n".join(_fn(n) for n in GUIDE + ADDRESS)
    script = (STUBS + _controller() + "\n" + _consts() + "\n" + funcs + "\n" + PRE
              + "\n(async () => {\n" + body + "\n})().then(() => process.exit(0), e => { console.error(e && e.stack || e); process.exit(1); });\n")
    out = subprocess.run([NODE, "-"], input=script, capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])


def test_the_guide_opens_over_the_page_and_closes():
    r = _run(r"""
const out = {};
// a tap on the header's link: the guide over the page, its address, one GET, then the answer drawn
const c1 = ev({ target: LINK }); voiceGuideClick(c1);
out.loading = guideEl.innerHTML.includes('Loading'); out.open1 = !guideEl.hidden; out.path1 = location.pathname; out.prevented = c1.prevented;
out.focus = closeBtn.focused;
await settle();
out.drawn = guideEl.innerHTML.includes('“keep”') && guideEl.innerHTML.includes('Claude answers') && guideEl.innerHTML.includes('Switched off.');
out.gets1 = guideGets(); out.renders1 = renders.length; out.tab1 = ui.tab; out.pages1 = pages.length;
// Esc closes it and goes back off /help/voice (Back then closes nothing more)
const k = ev({ type: 'keydown', key: 'Escape', target: at([]) }); voiceGuideCapture(k); await settle();
out.esc = { open: vguide.open, hidden: guideEl.hidden, html: guideEl.innerHTML, path: location.pathname, stopped: k.stopped, backs: history.backs };
// Close, then a tap on the backdrop
voiceGuideClick(ev({ target: LINK })); await settle(); voiceGuideClick(ev({ target: CLOSE })); await settle();
out.close = { open: vguide.open, path: location.pathname };
voiceGuideClick(ev({ target: LINK })); await settle(); voiceGuideClick(ev({ target: BACKDROP })); await settle();
out.backdrop = { open: vguide.open, path: location.pathname };
// the browser's Back: a popstate closes it, and nothing goes back a second time
voiceGuideClick(ev({ target: LINK })); await settle(); const b0 = history.backs; history.back(); await settle();
out.back = { open: vguide.open, path: location.pathname, backs: history.backs - b0, tab: ui.tab };
// Forward to /help/voice opens it again (a GET of its own), over the tab drawn
history.at++; location.pathname = '/help/voice'; history.state = { guide: true }; applyAddress({ type: 'popstate' }); await settle();
out.fwd = { open: vguide.open, tab: ui.tab };
voiceGuideClose(false); await settle();
// a modified click is the browser's own (a new tab): nothing opens here
const mc = ev({ target: LINK, metaKey: true }); voiceGuideClick(mc); out.meta = { open: vguide.open, prevented: mc.prevented };
out.gets = guideGets();
// a straight load at /help/voice: over Today, with / beneath it
history.stack = [{ path: '/help/voice', state: null }]; history.at = 0; history.state = null; location.pathname = '/help/voice';
applyAddress(); await settle();
out.straight = { open: vguide.open, stack: history.stack.map(e => e.path), at: history.at };
voiceGuideClose(false); await settle();
out.straightClose = { open: vguide.open, path: location.pathname };
history.stack = [{ path: '/help', state: null }]; history.at = 0; history.state = null; location.pathname = '/help'; applyAddress(); await settle();
out.helpAlone = { open: vguide.open, stack: history.stack.map(e => e.path) };
voiceGuideClose(false); await settle();
// an older answer is dropped: the first open's answer arrives after a close and a new open
let give = null; guideAnswer = () => new Promise(res => { give = res; });
voiceGuideClick(ev({ target: LINK })); const first = give; voiceGuideClose(false); await settle();
guideAnswer = () => Object.assign({}, G, { costs: 'the newer one' });
voiceGuideClick(ev({ target: LINK })); await settle();
first(Object.assign({}, G, { costs: 'the older one' })); await settle();
out.older = { newer: guideEl.innerHTML.includes('the newer one'), older: guideEl.innerHTML.includes('the older one') };
// a failed GET says so, in the guide
voiceGuideClose(false); await settle(); guideAnswer = () => { throw new Error('500'); };
voiceGuideClick(ev({ target: LINK })); await settle();
out.failed = guideEl.innerHTML.includes('Could not load the guide.');
out.renders = renders.length;
console.log(JSON.stringify(out));""")
    assert r["open1"] and r["loading"] and r["path1"] == "/help/voice" and r["prevented"] == 1 and r["focus"] == 1
    assert r["drawn"] and r["gets1"] == 1 and r["renders1"] == 0 and r["tab1"] == "review" and r["pages1"] == 0
    assert r["esc"] == {"open": False, "hidden": True, "html": "", "path": "/review", "stopped": 1, "backs": 1}
    assert r["close"] == {"open": False, "path": "/review"} and r["backdrop"] == {"open": False, "path": "/review"}
    assert r["back"] == {"open": False, "path": "/review", "backs": 1, "tab": "review"}
    assert r["fwd"] == {"open": True, "tab": "review"}
    assert r["meta"] == {"open": False, "prevented": 0}
    assert r["gets"] == 5                                     # one GET per open: the link four times and Forward once
    assert r["straight"] == {"open": True, "stack": ["/", "/help/voice"], "at": 1}
    assert r["straightClose"] == {"open": False, "path": "/"}
    assert r["helpAlone"] == {"open": True, "stack": ["/", "/help/voice"]}
    assert r["older"] == {"newer": True, "older": False}
    assert r["failed"]


def test_hostile_labels_and_phrases_are_drawn_as_text():
    r = _run(r"""
const B = """ + json.dumps(BAD) + r""";
const g = { mode: B, costs: B, howto: [{ title: B, steps: [B, B] }],
  groups: [{ key: B, title: B, when: B, entries: [{ say: B, does: B, via: B, off: B }, { say: B, does: B, via: 'model', off: null }] }] };
const html = voiceGuideHtml(g, GUIDE_WORD);
const words = Object.fromEntries(Object.keys(GUIDE_WORD).map(k => [k, B]));
const html2 = voiceGuideHtml(g, words) + voiceGuideHtml(null, words) + voiceGuideHtml(false, words) + voiceGuideLinkHtml(words);
// a shape that is not the server's draws nothing of it and never throws
const odd = voiceGuideHtml({ howto: 'x', groups: [null, { entries: [null, 5] }] }, GUIDE_WORD);
console.log(JSON.stringify({ html, html2, odd }));""")
    for h in (r["html"], r["html2"]):
        assert "<img" not in h and "onerror=alert(1)>" not in h and "&lt;img src=x onerror=alert(1)&gt;" in h
        # the menu's attributes (2026-11-26) are held to the same rule: a value is text, with no quote or bracket of its own
        assert '"' not in re.sub(r'(?:class|id|role|aria-modal|aria-labelledby|aria-label|aria-current|type|data-vg|data-vg-group|data-setsec|data-secnav|href)="[^"<>]*"', "",
                                 h.replace('data-vguide', ''))
    # 12 in the body as before, and three more since 2026-11-26: the group's key in its section's data-setsec and in its menu
    # button's data-secnav, and its title as that button's name
    assert r["html"].count("&lt;img") == 15 and "“&lt;img" in r["html"]
    assert "vgdoes" in r["odd"] and "<img" not in r["odd"]


def test_the_control_shows_only_with_a_voice_feature_on_and_asks_nothing_at_load():
    r = _run(r"""
const out = { cases: [] };
for (const e of [null, {}, { 'review.aloud.enabled': false, 'assistant.enabled': false }, { 'review.aloud.enabled': true },
                 { 'assistant.enabled': true }, { 'review.aloud.enabled': 'yes' }]) {
  settings = e === null ? null : { effective: e }; voiceGuideControl(); out.cases.push(helpEl.hidden);
}
out.calls = calls.length;
console.log(JSON.stringify(out));""")
    assert r["cases"] == [True, True, True, False, False, True] and r["calls"] == 0
    # the route is asked only by an open; the control is in the header beside Talk, hidden until shown, a real address
    code = [x for x in JS.splitlines() if "/api/voice/guide" in x and not x.lstrip().startswith("//")]
    assert len(code) == 1 and "api('/api/voice/guide')" in code[0] and JS.count("api('/api/voice/guide')") == 1
    assert re.search(r'<span class="talkslot" id="aloud-talk"></span>\s*<a class="vhelp" id="voice-help" href="/help/voice" data-vguide hidden>What can I say\?</a>', HTML)
    body = _fn("render")
    assert body.rstrip().endswith("voiceGuideControl();      // the header's What can I say? (stage 5, Task 7)\n  }")
    # the overlay's element sits outside #panel and outside the voice's bar
    i = HTML.index('id="voice-guide"')
    assert HTML.index('<div class="panel" id="panel">') < HTML.index("</main>") < i
    assert i > HTML.index('<audio id="aloud-audio"')
    # Settings → Review links the same guide beside the field checklists
    rs = _fn("renderSettings")
    assert re.search(r"\$\{aloudAssistFieldHtml\(\)\}\s*\$\{voiceGuideLinkHtml\(GUIDE_WORD\)\}", rs)


def test_the_guide_never_touches_the_voice_controller():
    unquoted = lambda src: re.sub(r"'(?:[^'\\\n]|\\.)*'", "''", src)      # a Settings key's name ('review.aloud.enabled') is text
    for n in GUIDE:
        body = _fn(n)
        assert not re.search(r"\baloud", unquoted(body), re.I), n          # no `aloud.`, no `aloud…` call
        assert not re.search(r"\bALOUD_|\brp\.|\baloudPress|\bSILENT_WAV", body), n
    assert not re.search(r"\baloud", _consts(), re.I)
    r = _run(r"""
live(); rp.view = item('t:1');
aloudFront('t:1'); await settle();
const snap = () => JSON.stringify(aloud, (k, v) => typeof v === 'function' ? '[fn]' : v instanceof Map ? [...v] : v instanceof Set ? [...v]
  : v && typeof v === 'object' && v.constructor && v.constructor.name === 'Timeout' ? '[timer]' : v);
const before = snap(), plays = audio.plays.length, pauses = audio.pauses, n = calls.length;
const out = {};
// a press on the header's link, inside the guide and on its Close: the guide's alone, stopped at the window
const p1 = ev({ type: 'pointerdown', target: LINK }); voiceGuideCapture(p1);
voiceGuideClick(ev({ target: LINK })); await settle();
const p2 = ev({ type: 'pointerdown', target: INSIDE }); voiceGuideCapture(p2);
const p3 = ev({ type: 'pointerdown', target: CLOSE }); voiceGuideCapture(p3);
const p4 = ev({ type: 'pointerdown', target: PAGE }); voiceGuideCapture(p4);
out.stopped = [p1.stopped, p2.stopped, p3.stopped, p4.stopped];
// while open: a typed key on the page stops at the window, a box keeps its keys, a key the page dispatches (an earbud's) goes on
const k1 = ev({ type: 'keydown', key: 'k', target: at([]) }); voiceGuideCapture(k1);
const k2 = ev({ type: 'keydown', key: 'k', target: at(['input, select, textarea, [contenteditable]']) }); voiceGuideCapture(k2);
const k3 = ev({ type: 'keydown', key: ']', isTrusted: false, target: at([]) }); voiceGuideCapture(k3);
out.keys = [k1.stopped, k2.stopped, k3.stopped];
const mid = snap();
voiceGuideCapture(ev({ type: 'keydown', key: 'Escape', target: at([]) })); await settle();
const k4 = ev({ type: 'keydown', key: 'k', target: at([]) }); voiceGuideCapture(k4);
out.closedKey = k4.stopped;
out.same = before === mid && mid === snap();
out.state = aloud.state; out.plays = audio.plays.length - plays; out.pauses = audio.pauses - pauses;
out.calls = calls.slice(n).map(c => c.path);
console.log(JSON.stringify(out));""")
    assert r["stopped"] == [1, 1, 1, 0]
    assert r["keys"] == [1, 0, 0] and r["closedKey"] == 0
    assert r["same"] and r["state"] == "speaking" and r["plays"] == 0 and r["pauses"] == 0
    assert r["calls"] == ["/api/voice/guide"]                # the guide's own GET, and nothing of the voice's
    # its listeners are registered at the window (capture) and on the document's click, naming nothing of the voice
    for line in ("  window.addEventListener('pointerdown', voiceGuideCapture, true);", "  window.addEventListener('keydown', voiceGuideCapture, true);",
                 "  document.addEventListener('click', voiceGuideClick);"):
        assert line in JS.splitlines(), line
