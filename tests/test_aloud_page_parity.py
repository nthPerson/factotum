"""Review aloud on the Review tab is what it was at 8fb301c (the assistant, stage 2B, Task 5; plan Review Focus 1 and 5).

The page as deployed at 8fb301c is frozen in two files (`tests/aloud_frozen.py`): the controller (`tests/js/aloud_8fb301c.js`)
and the glue around it, every place outside the controller that calls it or reads its state (`tests/js/aloud_outside_8fb301c.js`:
render's end and pause lines, wire's gate, signedOut, the follow, the capture listeners, the bar's click listener, the typed
box's listeners). Seven scripts drive whole Review aloud sessions against `tests/test_aloud_page.py`'s stubs (imported, never
edited) through the page's own glue, once with 8fb301c's controller and glue and once with today's, under two server shapes
(the assistant off: the start answers `page_token: null`; on: a token, and every say and final reply carries the keys a stage-2
server adds), and everything the page did is compared after every step (`aloud_frozen.diff_traces`). The one difference allowed
is the start's `mode` (exactly `review`) and today's three new fields (each at its expected value). Off Review a token-shape
difference is allowed only when `TOKEN_OFF_REVIEW_CHANGES` names it (empty today).

The net is proven by a negative control: every drift of `DRIFTS` (a named source rewrite of today's controller or glue) must
make the differential report a difference, every one of `EQUIVALENT` must not, and the comparison itself is tested on
hand-made traces. Beside them: the frozen files checked against git, the page token kept only in memory and the tab read only
by the helpers (both on a real parse), the four helpers answering today's tests, and the server half: Review aloud's recorded
script said the same with a start that names its mode."""
import functools
import json
import re
import shutil
import subprocess

import pytest

import aloud_frozen
from aloud_frozen import (FROZEN_ALOUD, FROZEN_COMMIT, FROZEN_OUTSIDE, FROZEN_SOURCE, NEW_FIELDS, NODE, OUTSIDE, PRESENCE_ONLY,
                          cut_controller, cut_outside, diff_traces, frozen_controller, frozen_outside, functions_of, glue_problems,
                          glue_statements, outside_since_problems, outside_spans, parse_page, program, run_batch, today_controller,
                          today_glue, trace)
from test_aloud_page import (ASKED, CARD_OPT, CLAUDE, DEFER, DRAWS, JS, LISTEN, NOISE_SAY, REAL_START, REVIEW_KEYS, _controller, _fn,
                             _review_keys)

needs_node = pytest.mark.skipif(NODE is None, reason="node is not installed")


def _git_show() -> str:
    git = shutil.which("git")
    if git is None:
        pytest.skip("git is not installed, so the frozen files cannot be checked against 8fb301c")
    got = subprocess.run([git, "show", f"{FROZEN_COMMIT}:{FROZEN_SOURCE}"], capture_output=True, text=True, cwd=FROZEN_ALOUD.parent)
    if got.returncode != 0:
        pytest.skip(f"commit {FROZEN_COMMIT} is not in this checkout, so the frozen files cannot be checked against it")
    return got.stdout


# ---------- the frozen files ----------

def test_the_frozen_controller_is_8fb301cs():
    """tests/js/aloud_8fb301c.js is `cut_controller` of 8fb301c's app.js and nothing else; its header is comments only, naming
    8fb301c and "never edit"."""
    src = _git_show()
    assert frozen_controller() == cut_controller(src)
    assert functions_of(frozen_controller()) == sorted(set(re.findall(r"^  (?:async )?function (aloud\w*)\(", src, re.M)))
    head = FROZEN_ALOUD.read_text(encoding="utf-8").split("\n\n", 1)[0]
    assert head and all(line.startswith("// ") for line in head.splitlines())
    assert "8fb301c" in head and "never edit" in head.lower()


@needs_node
def test_the_frozen_glue_is_8fb301cs():
    """tests/js/aloud_outside_8fb301c.js is `cut_outside` of 8fb301c's app.js, parses, and holds every reference to the
    controller that 8fb301c's page makes outside it (each line of each fragment where `OUTSIDE` says, found by acorn)."""
    src = _git_show()
    assert frozen_outside() == cut_outside(src, since=False)
    head = FROZEN_OUTSIDE.read_text(encoding="utf-8").split("\n\n", 1)[0]
    assert head and all(line.startswith("// ") for line in head.splitlines()) and "8fb301c" in head and "never edit" in head.lower()
    got = subprocess.run([NODE, "--check", str(FROZEN_OUTSIDE)], capture_output=True, text=True)
    assert got.returncode == 0, got.stderr
    _every_reference_is_in_a_fragment(src, since=False)
    for fn in ("glue_render", "glue_wire", "glue_signedOut", "glue_followCheck", "glue_listeners", "glue_typingNow", "glue_navHtml"):
        assert f"function {fn}(" in frozen_outside(), fn


def _every_reference_is_in_a_fragment(src: str, since: bool = True) -> None:
    p = parse_page(src)
    own = {t["i"] for t in p["tops"] if (t["type"] == "FunctionDeclaration" and t["names"][0].startswith("aloud"))
           or (t["type"] == "VariableDeclaration" and t["names"] and all(re.match(r"^(aloud|ALOUD_\w+|SILENT_WAV|RV_SETTLE_MS|RV_FREE|rvSettles)$", n) for n in t["names"]))}
    taken = {n for _, _, _, lines in outside_spans(src, since) for n in lines}
    loose = [r for r in p["refs"] if r["top"] not in own and r["line"] not in taken]
    assert loose == [], "a reference to the controller outside every OUTSIDE fragment (add the fragment): " + json.dumps(loose)


@needs_node
def test_todays_glue_is_cut_by_the_same_rule_and_misses_nothing():
    """Today's page is cut by the same rule, and every reference it makes to the controller outside it is in a fragment: a
    new call site (a Talk button, a new render line) fails here until `OUTSIDE` names it, so it is run and compared."""
    _every_reference_is_in_a_fragment(JS)
    assert "function glue_render(" in today_glue()


def test_cut_controller_is_the_harness_rule():
    """`cut_controller` cuts exactly what tests/test_aloud_page.py's `_controller` cuts, on today's app.js; the differential's
    today side is that cut, the helpers in it."""
    assert cut_controller(JS) == _controller() == today_controller()
    assert "function aloudSurface(" in today_controller() and "function aloudFrontKey(" in today_controller()
    assert today_controller() != frozen_controller()


# ---------- the stubbed server, the page around the controller, and the scripts ----------

# test_aloud_page.py's blocks as they are; the server's shapes laid over every answer (`shaped`: the real say answer always
# carries the pass and the tray, `GET /api/aloud` the tuning values); the bar's buttons, presses, keys and the typed box
# through the page's own listeners (the glue registers them).
TUNE = "{ minSpeechMs: 160, preSpeechPadMs: 288, redemptionMs: 1024, positiveSpeechThreshold: 0.35, negativeSpeechThreshold: 0.2, shortSpeechMs: 1408, shortEndMs: 448, echoTailMs: 416 }"
BASE = DEFER + LISTEN + DRAWS + CLAUDE + ASKED + NOISE_SAY + REAL_START + REVIEW_KEYS + CARD_OPT + r"""
// CLAUDE's two names are global; each run keeps its own.
const placeOf = globalThis.placeOf, loadPlace = globalThis.loadPlace;
const SHAPED_REVS = { strip: 'a', walk: 'b', focus: 'c', cards: 0 };
const INFO = () => ({ enabled: true, ready: true, why: null, error: null, voice: 'af_heart', live: null, listen: true, listen_why: null,
  ear_error: null, sentences: true, sentences_why: null, tune: """ + TUNE + r""", assist: SHAPE === 'token', assist_why: null });
const viewNow = () => rp.view ? JSON.parse(JSON.stringify(rp.view)) : null;
const shapeOf = (path, x) => {
  if (!x || typeof x !== 'object') return x;
  if (path === '/api/aloud/start' && x.session) return Object.assign({ took_over: null, voice: 'af_heart' }, x, { page_token: SHAPE === 'token' ? 'pt-1' : null });
  if (path === '/api/aloud/say' && x.turn) {
    // The server's say answer has every key on every path: the pass (Review's View as it stands), the tray, `claude`.
    x = Object.assign({ claude: null }, x, { pass: x.pass === undefined ? viewNow() : x.pass, tray: x.tray == null ? { rev: 0, entries: [] } : x.tray });
    if (SHAPE === 'token') x = Object.assign({ mode: 'review', walk: null, focus: null, revs: SHAPED_REVS }, x);
    if (x.noMode) { x = Object.assign({}, x); delete x.mode; }      // a server before 2B answers no `mode` (M-A2): the mode must stay
    delete x.noMode;
    return x;
  }
  if (SHAPE === 'token' && path.startsWith('/api/aloud/reply') && x.done) return Object.assign({ mode: 'review', focus: null, walk: null, revs: SHAPED_REVS }, x);
  return x;
};
const shaped = f => (path, body) => { const r = f(path, body); return r && typeof r.then === 'function' ? r.then(x => shapeOf(path, x)) : shapeOf(path, r); };
// What CLAUDE's `answer` routes: a reply poll to `replyAnswer`, GET /api/aloud to the server's whole answer, the rest to
// LISTEN's `routes`. A script that answers one route otherwise falls back to it.
const serve = (path, body) => path.startsWith('/api/aloud/reply') ? replyAnswer(path) : path === '/api/aloud' ? INFO() : routes(path, body);
answer = shaped(serve);
const throwing = (status, extra) => { const e = new Error(String(status)); e.status = status; Object.assign(e, extra || {}); throw e; };
const fail = (status, extra) => () => throwing(status, extra);
const taken = (id, device) => () => throwing(409, { body: { detail: 'not live', why: 'taken_over', live: { id, device } } });
const ends = async n => { for (let i = 0; i < n; i++) { audio.onended(); await settle(); } };
const tail = () => sleep(ALOUD_EAR.echoTailMs + 40);
// Settled, and a timer of 0 ms run too: node runs setImmediate and a 0 ms timeout in either order, so a step ends after both.
const calm = async () => { await settle(); await sleep(5); await settle(); };
// The bar's buttons through the page's own click listener on #aloud; a press and a key through its capture listeners.
const tapBar = k => { fire('aloud', 'click', { target: { closest: s => s === '[data-aloud]' ? { dataset: { aloud: k } } : null } }); return calm(); };
const press = target => fire('document', 'pointerdown', { type: 'pointerdown', target });
const key = (k, target) => fire('document', 'keydown', { type: 'keydown', key: k, target: target || node(['body']), ctrlKey: false, metaKey: false, altKey: false });
const typeIn = text => { typedBox.value = text; fire('aloud-type', 'input', {}); };
const enter = composing => fire('aloud-type', 'keydown', { key: 'Enter', preventDefault() {}, stopPropagation() {}, isComposing: !!composing });
const replyNext = async r => { await settle(); const p = pending['/api/aloud/reply'] || []; if (p.length) p[p.length - 1](r); await settle(); };      // the one poll outstanding: the newest
// Every plain field of `aloud` set to a value of its kind that no session leaves (a handle, the state and the session
// apart), so that what an end does not clear is seen: today's new fields too.
const KEEP_AS_IS = ['state', 'session', 'blobs', 'chain', 'vadQ'];
function setEverything() {
  for (const k of Object.keys(aloud)) {
    if (KEEP_AS_IS.includes(k)) continue;
    const v = aloud[k];
    if (v === null || v === undefined) aloud[k] = '§' + k;
    else if (typeof v === 'boolean') aloud[k] = !v;
    else if (typeof v === 'number') aloud[k] = v + 1000;
    else if (typeof v === 'string') aloud[k] = v + '§';
    else if (Array.isArray(v)) aloud[k] = v.concat(['§']);
    else if (Object.getPrototypeOf(v) === Object.prototype && !Object.values(v).some(x => typeof x === 'function')) aloud[k] = Object.assign({}, v, { '§': 1 });
  }
}
// Leaving Review through the page's own render (the glue's end and pause lines), in both shapes: a task page over Review
// pauses the session; Today ends it. (Ruling 11: a session in Review mode, a page token or not, does exactly that.)
const offTab = async () => {
  ui.page = 5; render(); await calm(); snap('a task page over Review');
  ui.page = null; render(); await calm(); snap('back from the task page');
  await tapBar('resume'); await ends(3); await tail(); snap('resumed after the task page');
  ui.tab = 'today'; render(); await calm(); snap('left for Today');
  ui.tab = 'review'; render(); await calm(); snap('back on Review');
  startBtn.onclick(); await calm(); await ends(3); await tail(); snap('started again after Today');
};
"""

SCRIPTS = {
    # The page drawn with no session (GET /api/aloud and its tuning, the start button), the start through it, the item read
    # clip by clip with the next item asked ahead, an utterance through the detector's frames, a spoken answer that moves on,
    # Read again, a press, a scroll, a key, a misfire, a task page and Today through render, Listen, Pause, Resume, the typed
    # box through its listeners, a hidden page, Stop, Start again, the end and a pass finished by an Apply, every field set and
    # ended, the page closed.
    "whole_session": r"""
rp.view = item('t:1', { key: 't:2', spoken: { say: 'y' } }); rp.drawn = 't:1';
aloud.info = null; render(); await calm(); snap('Review drawn: GET /api/aloud and its tuning');
answer = shaped((path, body) => path === '/api/aloud' ? Object.assign(INFO(), { tune: { negativeSpeechThreshold: 0.5, positiveSpeechThreshold: 0.4 } }) : serve(path, body));
aloud.info = null; render(); await calm(); snap('again: a threshold pair the detector would refuse is put back');
answer = shaped(serve);
aloud.info = null; render(); await calm(); snap('the start button drawn');
sayAnswer = moved();
const p0 = startBtn.onclick(); snap('start tapped'); await p0; await calm(); snap('started: the next item asked ahead');
for (let i = 0; i < 3; i++) { audio.onended(); await calm(); snap('clip ended ' + i); }
await tail(); snap('listening');
vads[vads.length - 1].pending = new Float32Array([0.1, -0.1]); vadOpts.onSpeechStart(); snap('speech starts'); for (let i = 0; i < 30; i++) aloudFrame({ isSpeech: i < 6 ? 0.9 : 0.05 }); await calm(); snap('frames: a short answer ends');
await calm(); snap('said: moved on');
for (let i = 0; i < 4; i++) { audio.onended(); await calm(); snap('next clip ended ' + i); }
await tail(); snap('listening again');
rp.view = item('t:5');      // the View's cursor ran ahead of the item drawn: Read again reads the drawn one
await tapBar('again'); snap('read again'); rp.view = item('t:2');
audio.onended(); await calm(); snap('one clip of it');
press(optEl('keep')); await calm(); snap('a press cuts it');
rp.view = item('t:3'); render(); await calm(); snap('t:3 in front through wire');
ui.tab = 'today'; aloudBar(); aloudRedraw(); key('k'); await calm(); snap('on Today before render: no bar, a key does nothing'); ui.tab = 'review'; aloudBar(); await calm(); snap('back before render');
press(node(['.card', '.review .card'])); snap('a scroll');
key('k'); await calm(); snap('a Review key');
await tail(); snap('listening on t:3');
vadOpts.onSpeechStart(); vadOpts.onVADMisfire(); await calm(); snap('a misfire');
await offTab();
await tapBar('mic'); snap('Listen ends nothing under way');
await tapBar('pause'); snap('paused');
const r0 = tapBar('resume'); snap('resume tapped'); await r0; snap('resumed: a new session');
await ends(3); await tail(); snap('listening after resume');
await tapBar('type'); snap('typed row open'); fire('aloud-type', 'focus', {}); snap('box focused'); typeIn('kee'); fire('aloud-type', 'blur', {}); typedBox.blur(); await calm(); snap('box let go');
await tapBar('type'); snap('typed row closed');
document.hidden = true; fire('document', 'visibilitychange', {}); await calm(); snap('hidden');
document.hidden = false; fire('document', 'visibilitychange', {}); await calm(); snap('shown: still paused');
await tapBar('resume'); snap('resumed after hidden');
await ends(3); await tail(); snap('listening after hidden');
await tapBar('stop'); snap('stopped'); out.startHtml1 = aloudStartHtml();
startBtn.onclick(); await calm(); snap('started again');
await ends(3); await tail(); snap('listening in the second session');
rp.view = { id: 1, state: 'end', cursor_key: 'end', current: null, ahead: null }; render(); await calm(); snap('the end read');
await ends(1); await calm(); snap('the end said'); aloudFront('end'); await calm(); snap('the end again: said once');
rp.finished = { why: 'applied' }; rp.view = { id: 1, state: 'finished', cursor_key: null, current: null }; render(); await calm(); snap('finished by an Apply');
await ends(1); await calm(); snap('everything applied: stopped');
rp.finished = null; rp.view = item('t:4'); render(); await calm();
startBtn.onclick(); await calm(); await ends(3); await tail(); snap('a third session');
setEverything(); await tapBar('stop'); snap('every field set, then stopped: let go');
startBtn.onclick(); await calm(); await ends(1); snap('a fourth session, reading');
fire('window', 'pagehide', {}); await calm(); snap('the page closed');
""",
    # A question asked by voice, answered by a tap; asked again and answered by voice after a long reply (its tail); one cut by a
    # card press; "Which day?"; a tap that does not reach Factotum puts its question back; a refused tap; an item clip that
    # fails and one that never comes; the settle guard on the card; with no microphone, Yes and No still answer.
    "question_and_tap": r"""
await listening('t:1'); snap('listening');
sayAnswer = turnWith({ question: asked });
await utter(); snap('asked: its clip'); audio.onended(); await calm(); snap('asking');
sayAnswer = body => ({ turn: { seq: body.seq, how: 'answered', what: 'no', heard: null }, reply: [], question: null, reread: false, pause: false, stop: false, applied: null, tray: null, pass: undefined });
fire('aloud', 'click', { target: { closest: s => s === '[data-aloud]' ? { dataset: { aloud: 'yes' } } : null } }); snap('yes tapped');
await tapBar('yes'); snap('a second tap sends nothing; answered');
await tail(); snap('listening again');
sayAnswer = moved({ reply: [{ id: 'long1', part: 'reply', text: 'A reply a good deal longer than twenty characters, so its tail is cut where the page cuts it.' }], pass: undefined });
await utter(); await ends(1); await calm(); snap('a long reply said');
await tail();
sayAnswer = turnWith({ question: Object.assign({}, asked, { seq: 4 }) });
await utter(); await ends(1); snap('asked again: its say carried the long tail');
sayAnswer = body => ({ turn: { seq: body.seq, how: 'answered', what: 'yes', heard: 'yes' }, reply: [{ id: 'y' + body.seq, part: 'reply', text: 'Done.' }], question: null, reread: false, pause: false, stop: false, applied: null, tray: { rev: 3, entries: [] }, pass: item('t:2') });
await tail(); await utter(); snap('yes by voice'); await ends(4); await tail(); snap('the next item read');
sayAnswer = turnWith({ question: Object.assign({}, asked, { seq: 6 }) });
await utter(); snap('asked while reading');
press(optEl('keep')); await calm(); snap('a counted press lets it go');
await tail();
sayAnswer = turnWith({ question: { seq: 7, ask: 'Which day?', kind: 'day' }, reply: [{ id: 'd1', part: 'reply', text: 'Which day?' }] });
await utter(); await ends(1); snap('which day');
await tapBar('yes'); snap('no yes for a day');
sayAnswer = body => ({ turn: { seq: body.seq, how: 'matched', what: 'later', heard: 'friday' }, reply: [{ id: 'f' + body.seq, part: 'reply', text: 'Later, until Friday.' }], question: null, reread: false, pause: false, stop: false, applied: null, tray: null, pass: undefined });
await tail(); await utter(); await ends(1); snap('a day said');
sayAnswer = turnWith({ question: Object.assign({}, asked, { seq: 8 }) });
await tail(); await utter(); await ends(1); snap('asked a fourth time');
sayAnswer = fail(500);
await tapBar('no'); await calm(); snap('a tap that did not reach: put back');
sayAnswer = fail(422, { detail: 'That question has gone.' });
await tapBar('no'); snap('a refused tap');
clipFails = { '7a': { status: 503, detail: 'The reading voice did not make this sentence in 30 s.' } };
rp.view = item('t:7'); render(); await calm(); snap('an item clip that failed');
clipFails = { '8a': { get status() { throw new TypeError('Failed to fetch'); } } };
rp.view = item('t:8'); render(); await calm(); snap('an item clip that never came');
clipFails = {};
rp.view = item('t:9'); render(); await calm(); await ends(3); snap('t:9 drawn');
aloud.question = { seq: 20, ask: 'Keep it?' }; press(cardOpt('drop')); await calm(); snap('a card press inside the settle window: not counted');
await sleep(500); aloud.question = { seq: 21, ask: 'Keep it?' }; press(cardOpt('drop')); await calm(); snap('one after it: counted');
rp.view = { id: 1, state: 'checkpoint', cursor_key: 't:10', current: null, ahead: null }; render(); await calm(); snap('the checkpoint: silent');
await tapBar('again'); snap('Read again at the checkpoint: silent');
await tapBar('stop'); snap('stopped');
aloud.info = { ready: true, listen: false }; rp.view = item('t:1'); rp.drawn = 't:1';
sayAnswer = turnWith({ question: Object.assign({}, asked, { seq: 9 }) });
await tapBar('start'); await ends(3); snap('no microphone: waiting');
typeIn('apply'); enter(); await calm(); snap('typed apply: asked');
sayAnswer = body => ({ turn: { seq: body.seq, how: 'answered', what: 'no' }, reply: [], question: null, reread: false, pause: false, stop: false, applied: null, tray: null, pass: undefined });
await tapBar('no'); snap('no while it is read');
await tapBar('stop'); snap('end');
""",
    # The typed box through its own listeners: opened, focused, a refusal, a failure, a line that matches, a View that ran
    # ahead of the item drawn, a reply clip that fails, an Apply by Enter that ends the pass, Escape, a line held while
    # paused, the form's submit, the 25 s bound.
    "typed_line": r"""
await listening('t:1'); snap('listening');
out.open = [aloudTypedOpen()];
await tapBar('type'); snap('typed row'); out.open.push(aloudTypedOpen()); fire('aloud-type', 'focus', {}); await calm(); snap('focused: your turn');
await utter(); snap('heard while the box has focus: nothing sent');
typeIn('  later fri '); snap('typed');
sayAnswer = fail(503, { detail: 'The listening model did not answer.' });
enter(); await calm(); snap('503');
sayAnswer = fail(400, { detail: 'Listening is off.' });
enter(); await calm(); snap('400');
sayAnswer = body => { const e = new Error('Failed to fetch'); e.network = true; throw e; };
enter(); await calm(); snap('no network');
enter(true); snap('composing: nothing');
typedBox.blur(); fire('aloud-type', 'blur', {}); await calm(); snap('the box let go, its text kept');
typedBox.value = ''; aloudBar(); snap('the box rebuilt: its text put back');
sayAnswer = body => ({ turn: { seq: body.seq, how: 'matched', what: 'later', heard: 'later fri' }, reply: [{ id: 'k' + body.seq, part: 'reply', text: 'Later, on Friday.' }], question: null, reread: false, pause: false, stop: false, applied: null, tray: { rev: 4, entries: [{ key: '1' }] }, pass: undefined, noMode: true });
enter(); await calm(); snap('matched'); await ends(1); snap('its reply said');
sayAnswer = body => ({ turn: { seq: body.seq, how: 'not_understood', what: null, heard: 'zebra' }, reply: [{ id: 'n' + body.seq, part: 'reply', text: 'I heard zebra.' }], question: null, reread: false, pause: false, stop: false, applied: null, tray: null, pass: undefined });
rp.view = item('t:5');      // the View's cursor ran ahead of the item drawn (a box had the focus): a say names the drawn one
typeIn('zebra'); enter(); await settle(); snap('not understood: the drawn item named'); await ends(1); snap('its reply said too');
clipFails = { zz6: { status: 503, detail: 'The reading voice did not make this sentence.' } };
sayAnswer = body => ({ turn: { seq: body.seq, how: 'matched', what: 'keep', heard: 'keep' }, reply: [{ id: 'zz' + body.seq, part: 'reply', text: 'Kept.' }], question: null, reread: false, pause: false, stop: false, applied: null, tray: null, pass: undefined });
typeIn('keep'); enter(); await calm(); snap('a reply clip that failed'); out.open.push(aloudTypedOpen());
sayAnswer = body => ({ turn: { seq: body.seq, how: 'answered', what: 'apply' }, reply: [{ id: null, part: 'reply', text: 'Applied three.' }, { id: null, part: 'reply', text: 'Nothing left.' }], question: null, reread: false, pause: false, stop: false, applied: { batch_id: 77 }, tray: { rev: 5, entries: [] }, pass: null });
typeIn('apply'); enter(); await calm(); snap('applied by Enter');
fire('aloud-type', 'keydown', { key: 'Escape', stopPropagation() {}, preventDefault() {} }); fire('aloud-type', 'blur', {}); await calm(); snap('Escape'); out.open.push(aloudTypedOpen());
await tapBar('pause'); typeIn('done'); fire('aloud-typed', 'submit', { preventDefault() {} }); await calm(); snap('paused: the line waits');
answer = shaped((path, body) => path === '/api/aloud' ? Object.assign(INFO(), { live: { id: 7 } }) : serve(path, body));
await tapBar('resume'); await ends(3); await tail(); snap('resumed');
await tapBar('type'); fire('aloud-typed', 'submit', { preventDefault() {} }); await calm(); snap('sent by the form');
ALOUD_EAR.sayTimeoutMs = 60;
answer = shaped((path, body) => path === '/api/aloud/say' ? later(path) : serve(path, body));
typeIn('keep'); enter(); await sleep(150); snap('the bound passed');
pending['/api/aloud/say'][0]({ turn: { seq: 99, how: 'matched' }, reply: [], question: null }); await calm(); snap('its late answer');
typedBox.blur(); fire('aloud-type', 'blur', {}); ALOUD_EAR.sayTimeoutMs = 25000;
typeIn('drop'); enter(); await settle(); snap('a say on its way'); press(optEl('keep')); await calm(); snap('a counted press while hearing: the say let go');
pending['/api/aloud/say'][1]({ turn: { seq: 100, how: 'matched' }, reply: [{ id: 'late', part: 'reply', text: 'Late.' }], question: null }); await calm(); snap('its answer ignored');
await tapBar('stop'); snap('end');
""",
    # A sentence handed to Claude on a phone: thinking, sentences arriving, the tool's name, the final with its tray, pass and
    # question; a final with a question while a sentence still plays; an uncounted press; `released`; a passed reply; a failed
    # poll; a poll past its own bound; a reply that moved the front; a counted press; a pause while thinking.
    "claude_reply": r"""
phoneOn = true;
await listening('t:1'); snap('listening');
sayAnswer = handed;
await utter(); snap('thinking');
await replyNext(R({ sentences: [S('r1', 'Her mail says Friday.'), S('r2', 'She asks for the slides.')] })); snap('two sentences');
audio.onended(); await calm(); snap('one said');
audio.onended(); await calm(); snap('both said');
await replyNext(R({ status: 'Searching mail' })); snap('a tool at work');
await replyNext(R({ done: true, tray: { rev: 5, entries: [] }, pass: item('t:1'), question: { seq: 3, ask: 'Keep it?' } })); snap('the final');
await tail(); snap('asking after the reply');
sayAnswer = handed; await utter(); await replyNext(R({ sentences: [S('q1', 'First.'), S('q2', 'Second.')] })); snap('two sentences, the first playing');
await replyNext(R({ done: true, tray: { rev: 6, entries: [] }, pass: item('t:1'), question: { seq: 30, ask: 'Shall I?' } })); snap('the final with a question while a clip plays: not drawn yet');
audio.onended(); await calm(); snap('the first said: still not drawn'); audio.onended(); await calm(); snap('both said: the question drawn');
await tail();
sayAnswer = handed;
await tapBar('type'); typeIn('what did she say'); enter(); await calm(); snap('a typed sentence');
typedBox.blur(); fire('aloud-type', 'blur', {}); await tapBar('type');
await replyNext(R({ sentences: [S('r3', 'Three.'), S('r4', 'Four.')] })); snap('speaking');
press(node(['button'])); await calm(); snap('an uncounted press lets it go');
await tail(); sayAnswer = noise; await utter(); snap('the next say carries released');
await tail(); sayAnswer = handed; await utter(); snap('thinking again');
await replyNext(R({ passed: true })); snap('passed elsewhere');
await tail(); await utter(); snap('thinking a third time');
replyAnswer = path => throwing(500);
await replyNext(R({ sentences: [S('r5', 'Five.')] })); await calm(); snap('the next poll fails');
await ends(1); await tail(); snap('after the failure');
ALOUD_EAR.pollMs = 100; replyAnswer = path => new Promise(() => {});
sayAnswer = handed; await utter(); await sleep(200); await calm(); snap('a poll past its bound');
ALOUD_EAR.pollMs = 25000; replyAnswer = path => later('/api/aloud/reply');
await tail(); sayAnswer = handed; await utter(); snap('thinking a fourth time');
await replyNext(R({ sentences: [S('r6', 'Moved it.')], done: true, tray: { rev: 6, entries: [] }, pass: item('t:2') })); snap('a final that moved the front');
await ends(1); await calm(); snap('the new front read');
await ends(3); await tail(); snap('listening on t:2');
sayAnswer = handed; await utter(); await replyNext(R({ sentences: [S('r7', 'Seven.'), S('r8', 'Eight.')] })); snap('speaking again');
press(optEl('next')); await calm(); snap('a counted press lets it go');
rp.view = item('t:3'); render(); await calm(); snap('the press brought t:3');
await ends(3); await tail(); sayAnswer = handed; await utter(); snap('thinking a sixth time');
await tapBar('pause'); snap('paused while thinking');
await tapBar('stop'); snap('end');
""",
    # The quiet pause said aloud and its 409, the watchdog of a clip that stops, a hidden page, a lost microphone, the minute
    # that lets the microphone go, Resume asking for it inside the tap, the detector's call past its bound.
    "idle_pause": r"""
audioEvents = true; ALOUD_EAR.stallMs = 120;
aloud.info = INFO(); rp.view = item('t:1'); rp.drawn = 't:1';
await tapBar('start'); snap('started');
for (let i = 0; i < 3; i++) { clipEnd(); await calm(); snap('clip ended ' + i); }
await tail(); snap('listening');
aloudPause('idle'); await calm(); snap('idle: paused, said'); clipEnd(); await calm(); snap('the pause said');
answer = shaped((path, body) => path === '/api/aloud' ? Object.assign(INFO(), { live: { id: 7 } }) : serve(path, body));
await tapBar('resume'); snap('resumed');
await sleep(300); snap('the clip stood still: stalled');
await tapBar('resume'); snap('resumed after the stall');
audio.paused = true; audio.onpause(); await calm(); snap('a pause the page did not cause');
await tapBar('resume'); snap('resumed again');
for (let i = 0; i < 4; i++) { await sleep(40); advance(); } snap('the clock moves');
for (let i = 0; i < 3; i++) { clipEnd(); await settle(); } await tail(); snap('listening again');
document.hidden = true; fire('document', 'visibilitychange', {}); await calm(); snap('hidden');
document.hidden = false; await tapBar('resume'); await ends(3); await tail(); snap('back');
const t = tracks[tracks.length - 1]; t.readyState = 'ended'; t.onended(); await calm(); snap('the microphone lost');
const g0 = gumCalls; const rp1 = tapBar('resume'); out.askedInTap = gumCalls - g0; await rp1; snap('resume asks again');
await ends(3); await tail(); snap('listening with the new microphone');
ALOUD_EAR.hiddenCloseMs = 100;
await tapBar('pause'); snap('paused'); await sleep(200); snap('the minute: the microphone let go');
await tapBar('resume'); await ends(3); await tail(); snap('resumed with the microphone asked again');
answer = shaped((path, body) => path === '/api/aloud/speak' && body.say === 'paused' ? taken(4, 'iPad')() : path === '/api/aloud' ? Object.assign(INFO(), { live: { id: 7 } }) : serve(path, body));
aloudPause('idle'); await calm(); snap('the pause sentence: 409');
answer = shaped(serve);
await tapBar('start'); await ends(3); snap('started again');
vadStart = v => new Promise(() => {}); ALOUD_EAR.vadCallMs = 100;
await tail(); await sleep(200); await calm(); snap('the detector never answered');
await tapBar('stop'); snap('end');
""",
    # The detector that does not load; another device takes the session over (a say's, a speak's, a said's, a poll's and the
    # follow's look); Close, Start again; a start that fails; Stop while starting and the late answer stopped; the server ended
    # it meanwhile and Resume opens a new one; the end sentence failing two ways; a refused microphone; the page closed.
    "takeover_409": r"""
scriptFail = true; aloud.info = INFO(); rp.view = item('t:1'); rp.drawn = 't:1';
await tapBar('start'); await ends(3); snap('the detector did not load'); await tapBar('stop'); scriptFail = false;
await listening('t:1'); snap('listening');
sayAnswer = taken(9, 'iPhone');
await utter(); await calm(); snap('a say: taken over');
await tapBar('dismiss'); snap('closed');
sayAnswer = noise;
await tapBar('start'); snap('started again');
answer = shaped((path, body) => path === '/api/aloud/speak' ? throwing(409, { body: { detail: 'not live', why: 'restart', live: null } }) : serve(path, body));
rp.view = item('t:2'); render(); await calm(); snap('a speak: restarted');
answer = shaped(serve);
await tapBar('start'); snap('started a third time');
answer = shaped((path, body) => path === '/api/aloud/said' ? taken(11, 'iPad')() : serve(path, body));
await ends(2); await calm(); snap('a said: taken over');
answer = shaped((path, body) => path === '/api/aloud/start' ? throwing(500, { detail: 'database is locked' }) : serve(path, body));
await tapBar('start'); snap('a start that failed');
answer = shaped((path, body) => path === '/api/aloud/start' ? later(path) : serve(path, body));
fire('aloud', 'click', { target: { closest: s => s === '[data-aloud]' ? { dataset: { aloud: 'start' } } : null } }); snap('starting');
await tapBar('stop'); snap('stopped while starting');
pending['/api/aloud/start'][0](SESSION); await calm(); snap('the late answer stopped');
answer = shaped(serve);
await tapBar('start'); await ends(3); await tail(); snap('listening again');
await tapBar('pause'); snap('paused');
await tapBar('resume'); snap('the server had ended it: a new session');
answer = shaped((path, body) => path === '/api/aloud' ? Object.assign(INFO(), { live: { id: 12, device: 'iPhone' } }) : serve(path, body));
await tapBar('pause'); await tapBar('resume'); snap('another device had it: taken over by the tap');
answer = shaped(serve);
await ends(3); await tail();
sayAnswer = handed; await utter(); snap('thinking');
replyAnswer = taken(13, 'Desk');
await replyNext(R({ sentences: [S('r1', 'One.')] })); await calm(); snap('a poll: taken over');
replyAnswer = path => later('/api/aloud/reply');
sayAnswer = noise; await tapBar('start'); await ends(3); await tail(); snap('started for the follow');
rp.view = Object.assign(item('t:1'), { id: 3, rev: 4, tray_rev: 0 }); rp.drawn = 't:1'; pressing = false;
answer = shaped((path, body) => path === '/api/review/pass/now' ? { aloud: { id: 21, device: 'Desk' }, pass_id: 3, rev: 4, tray_rev: 0, speaking: false, speaking_at: null, last_apply: null } : serve(path, body));
await glue_followTick(); await calm(); snap('the follow: another device has it');
answer = shaped(serve);
await tapBar('start'); await ends(3); await tail(); snap('started for the end');
answer = shaped((path, body) => path === '/api/aloud/speak' && body.say === 'finished' ? taken(14, 'iPad')() : serve(path, body));
rp.finished = { why: 'applied' }; rp.view = { id: 3, state: 'finished', cursor_key: null, current: null }; render(); await calm(); snap('the end sentence: 409');
rp.finished = null; rp.view = item('t:1'); answer = shaped(serve);
await tapBar('start'); await ends(3); await tail();
answer = shaped((path, body) => path === '/api/aloud/speak' && body.say === 'finished' ? throwing(500) : serve(path, body));
rp.finished = { why: 'applied' }; rp.view = { id: 3, state: 'finished', cursor_key: null, current: null }; render(); await calm(); snap('the end sentence: 500, stopped');
rp.finished = null; rp.view = item('t:1'); answer = shaped(serve);
const gumReal = navigator.mediaDevices.getUserMedia; navigator.mediaDevices.getUserMedia = () => { throw Object.assign(new Error('no'), { name: 'SecurityError' }); };
await tapBar('start'); snap('getUserMedia threw in the tap'); await tapBar('stop'); navigator.mediaDevices.getUserMedia = gumReal;
gumFail = Object.assign(new Error('no'), { name: 'NotAllowedError' });
await tapBar('start'); snap('started a last time: the microphone refused');
await ends(3); await calm(); snap('read, then waiting');
fire('window', 'pagehide', {}); await calm(); snap('the page closed');
""",
    # Earbud mode with the session type: the media keys while listening, speaking, Review's ] key through the page's capture
    # listener, the sheet, Previous, a Claude reply, off Review and under a task page, the sign-in screen, a hidden page,
    # paused, Play; a stop reply that holds Previous; the replay-once of the watchdog; the reopen refused; the switches let go;
    # sign-out through the page's signedOut; stale handlers.
    "earbud_media_keys": r"""
lsStore['factotum.aloud.earbud'] = '1'; lsStore['factotum.aloud.sessiontype'] = '1';
const h = navigator.mediaSession.handlers;
await listening('t:1'); snap('listening');
h.pause(); h.play(); await calm(); snap('keys while listening');
rp.view = item('t:2'); render(); await calm(); snap('speaking');
h.pause(); await calm(); snap('pause cuts it'); await tail(); snap('listening after the cut');
""" + _review_keys() + r"""
aloud.question = { seq: 1, ask: 'Keep it?' };
h.nexttrack(); await calm(); snap('next: Review ]');
await ends(3); await tail(); snap('the next item read');
ui.sheet = 'new'; h.nexttrack(); h.previoustrack(); await settle(); ui.sheet = null; snap('the sheet open: nothing');
reviewKeys = null; rp.view = item('t:2'); render(); await settle();
h.nexttrack(); await calm(); snap('next while speaking'); await tail();
h.previoustrack(); await calm(); snap('previous reads again');
aloud.claude = { seq: 5, front: 't:2', done: false }; aloud.turn = 5; aloud.state = 'speaking';
h.pause(); await calm(); snap('a reply let go by a key'); await tail();
aloudSpeak('t:2'); await settle();
ui.tab = 'search'; h.pause(); h.nexttrack(); h.previoustrack(); await calm(); snap('off Review, before render: nothing');
ui.tab = 'review'; ui.page = 5; h.pause(); h.nexttrack(); await calm(); snap('under a task page, before render: nothing'); ui.page = null;
signedEl.hidden = false; h.pause(); h.nexttrack(); await calm(); snap('the sign-in screen: nothing'); signedEl.hidden = true;
document.hidden = true; h.pause(); await calm(); snap('hidden: nothing'); document.hidden = false;
aloudPause('pause'); await calm(); snap('paused');
answer = shaped((path, body) => path === '/api/aloud' ? Object.assign(INFO(), { live: { id: 7 } }) : serve(path, body));
h.play(); await calm(); snap('play resumes');
await ends(3); await tail(); snap('listening after the key');
sayAnswer = body => ({ turn: { seq: body.seq, how: 'matched', what: 'stop', heard: 'stop' }, reply: [{ id: 'st' + body.seq, part: 'reply', text: 'Stopping.' }], question: null, reread: false, pause: false, stop: true, applied: null, tray: null, pass: undefined });
await utter(); snap('a stop reply holds');
h.previoustrack(); await calm(); snap('previous during the hold: nothing');
await ends(1); await calm(); snap('the reply said: stopped');
answer = shaped(serve); sayAnswer = noise;
await tapBar('start'); await ends(3); await tail(); snap('started again');
ALOUD_EAR.stallMs = 150;
rp.view = item('t:6'); render(); await calm(); snap('t:6 read');
aloud.reopening = aloud.micTok; audio.paused = true; audio.onpause(); await calm(); snap('a pause while reopening: played once more');
await sleep(300); await calm(); snap('the watchdog judged: paused');
aloud.reopening = null; ALOUD_EAR.stallMs = 8000;
answer = shaped((path, body) => path === '/api/aloud' ? Object.assign(INFO(), { live: { id: 7 } }) : serve(path, body));
await tapBar('resume'); await ends(3); await tail(); snap('resumed');
rp.view = item('t:3'); render(); await calm(); snap('speaking: the microphone let go');
gumFail = Object.assign(new Error('no'), { name: 'NotAllowedError' });
await ends(3); await tail(); await calm(); snap('the reopen refused: paused');
gumFail = null; const g1 = gumCalls; const rr = tapBar('resume'); out.reasked = gumCalls - g1; await rr; snap('resume asks in the tap');
await ends(3); await tail(); await calm(); snap('listening again');
rp.view = item('t:7'); render(); await calm(); gumHold = true; ALOUD_EAR.vadCallMs = 150;
await ends(3); await tail(); await sleep(300); await calm(); snap('a reopen that never came: paused');
gumHold = null; gumGive(); await calm(); snap('the stream that came after is let go');
await tapBar('resume'); await ends(3); await tail(); await calm(); snap('resumed after the hang');
ALOUD_EAR.vadCallMs = 5000; rp.view = item('t:8'); render(); await calm(); gumHold = true;
await ends(3); await tail(); await calm(); snap('the stream asked for again, on its way');
rp.view = item('t:9'); render(); await calm(); gumHold = null; gumGive(); await calm(); snap('it came while a clip plays: let go again');
await ends(3); await tail(); await calm(); snap('listening after it');
const stale = h.pause, staleNext = h.nexttrack;
aloudDeviceSet('session', false); snap('session type switched off');
aloudDeviceSet('earbud', false); snap('earbud switched off');
signedOut(); await calm(); snap('signed out: the session ended');
signedEl.hidden = true;
stale(); staleNext(); await calm(); snap('stale handlers');
""",
}

SHAPES = ("switch_off", "token")
# Each script's last step: a run that stops early is a run that did not run.
SCRIPT_END = {"whole_session": "the page closed", "question_and_tap": "end", "typed_line": "end", "claude_reply": "end",
              "idle_pause": "end", "takeover_409": "the page closed", "earbud_media_keys": "stale handlers"}

# Off Review, the token shape's differences declared on purpose: (script, step label) → {"fields": [the snapshot fields that
# differ there, an aloud field as "aloud.<name>"], "why": one sentence}. Only those fields are excused at that step (never the
# start body nor the new fields); an entry whose fields no longer differ, whose step is gone or is on the Review tab fails.
# Tasks 6 and 8 fill it. Since Task 6's fix round (Ruling 11: a session in Review mode, token or not, is the deployed page's off
# Review) one entry: a page with the assistant on and nothing held looks for a session held elsewhere.
TOKEN_OFF_REVIEW_CHANGES: dict[tuple[str, str], dict] = {
    ("whole_session", "left for Today"): {
        "fields": ["timers"],
        "why": "with the assistant on and nothing live here, a page off Review looks every idleMs (15000) for a session held "
               "elsewhere (the remote bar, Planner's call 21); back on Review the look is cleared before it fires, so no later "
               "step on Review differs"},
}

# Deliberate changes of the glue (render, wire, renderReview, signedOut, the follow, the listeners…) since 8fb301c, statement by
# statement: (fragment, "+" for a statement only today | "-" for one only at 8fb301c, its text with white space collapsed) →
# why. A change not named here fails `test_todays_glue_differs_from_8fb301cs_only_where_declared`; an entry that matches no
# changed statement is stale and fails too. Task 6 declares its six.
GLUE_CHANGES: dict[tuple[str, str, str], str] = {
    ("listeners", "+",
     "document.addEventListener('keydown', e => { if (ui.tab !== 'review' && aloudMode() === 'assist') aloudKeyElsewhere(e); }, true); // off Review, a session in Assist mode: the keys that act there do too"):
        "Task 6 (the brief's second capture keydown, beside 8fb301c's line kept byte for byte): off Review, a session in Assist mode stops the voice on the keys that act there (Ruling 11); it does nothing in Review mode, which the differential holds (the drift 'the second keydown acts for a Review-mode token session' shows it would see it)",
    ("listeners", "-",
     "document.getElementById('aloud').addEventListener('click', e => { const b = e.target.closest('[data-aloud]'); if (!b) return; const k = b.dataset.aloud; if (k === 'start') aloudStart(); else if (k === 'pause') aloudPause('pause'); else if (k === 'resume') aloudResume(); else if (k === 'again') aloudReadFront(); else if (k === 'stop') { aloudStop('stopped'); aloudRedraw(); } else if (k === 'dismiss') { aloud.lost = ''; aloudBar(); } else if (k === 'mic') aloudMicPress(); else if (k === 'type') aloudType(); else if (k === 'yes' || k === 'no') aloudAnswerTap(k === 'yes'); });"):
        "Task 6: the bar's click listener of 8fb301c, replaced by the one below (Start again and Take over through aloudTakeOver, Close through aloudClose, and three new keys)",
    ("listeners", "+",
     "document.getElementById('aloud').addEventListener('click', e => { const b = e.target.closest('[data-aloud]'); if (!b) return; const k = b.dataset.aloud; if (k === 'start') aloudTakeOver(); else if (k === 'pause') aloudPause('pause'); else if (k === 'resume') aloudResume(); else if (k === 'again') aloudReadFront(); else if (k === 'stop') { aloudStop('stopped'); aloudRedraw(); } else if (k === 'dismiss') aloudClose(); else if (k === 'mic') aloudMicPress(); else if (k === 'type') aloudType(); else if (k === 'yes' || k === 'no') aloudAnswerTap(k === 'yes'); else if (k === 'focus') aloudGoFocus(); else if (k === 'talk') aloudTalk(); else if (k === 'review') aloudToReview(); });"):
        "Task 6: Start again and the remote bar's Take over go through aloudTakeOver, which is aloudStart() itself unless a remote session or a session Talk started is known (never in a Review aloud script); Close through aloudClose, which also closes the remote bar; the focus line, Talk and Review aloud in Assist mode are new keys no Review aloud bar draws",
    ("render", "-",
     "if (ui.tab !== 'review') { if (aloudOn()) aloudStop('left'); aloud.lost = ''; } else if (ui.page !== null) aloudPause('page');"):
        "Task 6 (Ruling 11): 8fb301c's end and pause lines, kept below for every session in Review mode",
    ("render", "+",
     "if (ui.tab !== 'review') { if (aloudOn() && aloudMode() !== 'assist') aloudStop('left'); if (aloud.again !== 'assist') aloud.lost = ''; } else if (ui.page !== null && aloudMode() !== 'assist') aloudPause('page');"):
        "Task 6's fix round (Ruling 11): a session in Assist mode is neither ended by leaving Review nor paused under a task page, and the sentence of one lost or stopped in Assist mode stays off Review (M4); a session in Review mode, token or not, is ended and paused exactly as at 8fb301c, which both shapes hold",
    ("wire", "+",
     "panel.querySelectorAll('[data-aloud=\"review\"]').forEach(b => b.onclick = () => aloudToReview()); // in Assist mode the slot takes the session back to Review"):
        "Task 6 (the brief): the start button's slot on Review is a visible Review aloud in Assist mode; the panel holds none in a Review aloud script, so nothing is wired there",
}


# Task 9 (Settings' switch for the assistant): two statements changed by these exact edits only, declared as edits of 8fb301c's
# text instead of pasted whole (Settings' return statement is 14 KB). Each `old` must occur exactly once in 8fb301c's statement
# (else the import fails); the "+" entry is that statement with the edits made, so any other change to it is undeclared and fails
# test_todays_glue_differs_from_8fb301cs_only_where_declared, and a statement that no longer changes makes both entries stale.
GLUE_EDITS: dict[tuple[str, str], tuple[tuple[tuple[str, str], ...], str, str]] = {
    ("renderSettings", "return `<div class=\"settings\">"): (
        (("${f('speech.voice', 'Reading voice',", "${f('assistant.enabled', 'Talk on every tab (the assistant)', 'Talk, in the header of Today, Timeline, Projects, Search and Review (on a phone also in a task page\\'s top row), starts the voice there: ask what is overdue or what is most important, go through a list, and change a task by voice or by typing. It uses Review aloud\\'s voice and listening, and its sentences go to Claude only with the switch above on: about a cent a sentence at API prices once warm, seven cents for a session\\'s first, never more than $1.00 a session (Log → Usage). Every change is staged; only you apply. Off: no Talk, and Review aloud is as it was.', bool('assistant.enabled'))}" + " ${f('speech.voice', 'Reading voice',"),
         ("${aloudFieldHtml()}", "${aloudFieldHtml()} ${aloudAssistFieldHtml()}"),
         # stage 4, Task 5: Settings → Web lookups and your sources (sourcesSettingsHtml, pure, outside the controller) before Connections
         ("<h3>Connections</h3>", "${sourcesSettingsHtml(settings, srcProblem)} <h3>Connections</h3>"),
         # stage 5, Task 5: Settings → Hand-off (handoffSettingsHtml, pure, outside the controller) between the sources and Connections
         ("${sourcesSettingsHtml(settings, srcProblem)} <h3>Connections</h3>", "${sourcesSettingsHtml(settings, srcProblem)} ${handoffSettingsHtml(settings, hoff.checks, HANDOFF_WORD)} <h3>Connections</h3>"),
         # stage 5, Task 7: the voice guide's link (voiceGuideLinkHtml, pure, outside the controller) after the two field checklists
         ("${aloudFieldHtml()} ${aloudAssistFieldHtml()}", "${aloudFieldHtml()} ${aloudAssistFieldHtml()} ${voiceGuideLinkHtml(GUIDE_WORD)}"),
         # stats, stage 1a, Task 6: Settings → Stats (statsSettingsHtml, pure, outside the controller) between Hand-off and Connections
         ("${handoffSettingsHtml(settings, hoff.checks, HANDOFF_WORD)} <h3>Connections</h3>", "${handoffSettingsHtml(settings, hoff.checks, HANDOFF_WORD)} ${statsSettingsHtml(settings, TIME_WORD)} <h3>Connections</h3>"),
         # stats, stage 1b, Task 6: Settings → Claude's warning names tagging and fires when only tagging is on
         ("(e['claude.ripple.enabled'] || e['claude.filing.enabled']) ? `<p class=\"hint warn\">Ripples and filing wait: ", "(e['claude.ripple.enabled'] || e['claude.filing.enabled'] || e['claude.tagging.enabled']) ? `<p class=\"hint warn\">Ripples, filing and tagging wait: "),
         # ntfy removed (2026-12-11): Settings → Notifications loses "Send reminders to" and the ntfy switch with its topic
         (r"""${f('notify.provider', 'Send reminders to', 'Reminders and the evening review nudge go here. ntfy needs its app and a topic; The app needs notifications turned on below, on each device.', `<select id="s-notify.provider" data-key="notify.provider">${[['ntfy', 'ntfy'], ['app', 'The app'], ['both', 'Both']].map(([v, l]) => `<option value="${v}" ${e['notify.provider'] === v ? 'selected' : ''}>${l}</option>`).join('')}</select>`)} """, ""),
         (r"""${f('notify.ntfy.enabled', 'ntfy push', 'Reminders and the review nudge through the ntfy app, when "Send reminders to" includes ntfy.', bool('notify.ntfy.enabled') + ' &nbsp; topic ' + text('notify.ntfy.topic', '220px'))} """, "")),
        "Task 9: 8fb301c's Settings markup, replaced by the one below",
        "Task 9 (the brief): the assistant's switch after the sentences' (its hint states the measured costs; the sentences' own hint "
        "stays 8fb301c's, which tests/test_aloud_page.py pins), and the link to Talk's field checklist (aloudAssistFieldHtml, a pure "
        "controller function no Review aloud script reaches) after Review aloud's; no script renders Settings. Stage 4, Task 5: "
        "the web lookups' and his sources' section (sourcesSettingsHtml, which names no part of the controller) before Connections. "
        "Stage 5, Task 5: Settings → Hand-off (handoffSettingsHtml: the handoff.enabled switch saved alone by the page's saver, the "
        "machines read only with Check now), which names no part of the controller, after the sources' section. Stage 5, Task 7: "
        "Settings → Review's link to the voice guide (voiceGuideLinkHtml: a link to /help/voice, which names no part of the "
        "controller and opens an overlay that never reads or calls it), after Talk's field checklist. Stats, stage 1a, Task 6: "
        "Settings → Stats (statsSettingsHtml: the one stats.time.ask switch saved alone by the page's saver, words from TIME_WORD), "
        "which names no part of the controller, between Hand-off and Connections. Stats, stage 1b, Task 6: Settings → Claude's "
        "warning when Claude cannot run says \"Ripples, filing and tagging wait:\" and also shows when only claude.tagging.enabled is "
        "on, since a tagging run waits for Claude as ripples and filing do; it reads only Settings keys, names no part of the "
        "controller, and no Review aloud script renders Settings. ntfy removed (2026-12-11): Settings → Notifications loses the "
        "\"Send reminders to\" select (notify.provider) and the ntfy switch with its topic, since the app's own notifications are "
        "the one way a reminder goes out; both read only Settings keys and name no part of the controller"),
    ("typingNow", "const shown = [drawn('new-line')"): (
        (("drawn('task-ask') ? draft.askTask : '',", "drawn('task-ask') ? draft.askTask : '', drawn('stats-ask') ? draft.askStats : '',"),),
        "Stats, stage 1s: 8fb301c's list of the boxes that count as typed only while drawn",
        "Stats, stage 1s: the Stats tab's question counts as typed while its box is drawn (text left there must not keep another tab's "
        "lists stale), as an opened task's question does; no Review aloud script types there"),
    ("saveSettings", "try { const kept = settings.accounts;"): (
        (("snap.has('claude.aloud.model')) aloudInfo()", "snap.has('claude.aloud.model') || snap.has('assistant.enabled')) aloudInfo()"),),
        "Task 9: 8fb301c's save, which reads GET /api/aloud again only for Review aloud's keys",
        "Task 9: a saved assistant switch reads GET /api/aloud again too, so Talk comes or goes without a reload (Task 6's report); "
        "no Review aloud script saves Settings, and for any other key the statement does what 8fb301c's did"),
}


def _glue_edits() -> dict[tuple[str, str, str], str]:
    """GLUE_EDITS as GLUE_CHANGES entries, from 8fb301c's page (nothing without git, node or that commit: the glue test skips then)."""
    git = shutil.which("git")
    if git is None or NODE is None:
        return {}
    got = subprocess.run([git, "show", f"{FROZEN_COMMIT}:{FROZEN_SOURCE}"], capture_output=True, text=True, cwd=FROZEN_ALOUD.parent)
    if got.returncode != 0:
        return {}
    old = glue_statements(got.stdout, since=False)
    out = {}
    for (frag, start), (edits, why_old, why_new) in GLUE_EDITS.items():
        found = [t for t in old[frag] if t.startswith(start)]
        assert len(found) == 1, (frag, start)
        new = found[0]
        for a, b in edits:
            assert new.count(a) == 1, (frag, a)
            new = new.replace(a, b)
        out[(frag, "-", found[0])], out[(frag, "+", new)] = why_old, why_new
    return out


GLUE_CHANGES.update(_glue_edits())

# ---------- the negative control ----------

# (name, where, old, new, the (script, shape) runs that must report a difference). `where` is "controller" (today's cut
# controller) or "glue" (today's cut glue); `old` must be found exactly once there.
DRIFTS = [
    # the implementer's 21
    ("bar word", "controller", "speaking: 'Reading',", "speaking: 'Reading.',", ["whole_session/switch_off"]),
    ("extra api call in aloudFront", "controller", "    if (aloud.state === 'hearing') aloud.turn = 0;\n    if ((key === 'end'",
     "    api('/api/review/pass/now').catch(() => {});\n    if (aloud.state === 'hearing') aloud.turn = 0;\n    if ((key === 'end'", ["whole_session/token"]),
    ("a clip played twice", "controller", "    a.src = url;\n    try { const p = a.play();", "    a.src = url; a.play();\n    try { const p = a.play();", ["idle_pause/switch_off"]),
    ("aloudSurface true on Today", "controller", "|| (ui.tab === 'review' && ui.page === null); }",
     "|| ((ui.tab === 'review' || ui.tab === 'today') && ui.page === null); }", ["whole_session/token"]),
    ("aloudFrontKey answers t:1", "controller", "|| 'none' : rp.drawn; }", "|| 'none' : 't:1'; }", ["question_and_tap/token"]),
    ("aloudFrontKey answers a constant", "controller", "|| 'none' : rp.drawn; }", "|| 'none' : 'front'; }", ["typed_line/switch_off"]),
    ("the page token in localStorage", "controller", "aloud.mode = 'review';\n    if (aloud.pageToken !== null && o.mode === 'assist')",
     "aloud.mode = 'review';\n    try { localStorage.setItem('factotum.aloud.page', String(aloud.pageToken)); } catch (_) {}\n    if (aloud.pageToken !== null && o.mode === 'assist')", ["idle_pause/token"]),
    ("the start body gains tab", "controller", "    if (o.tab != null) body.tab = o.tab;", "    body.tab = o.tab != null ? o.tab : ui.tab;", ["idle_pause/switch_off"]),
    ("the start says mode assist", "controller", "body = { device: deviceLabel(), mode: o.mode };", "body = { device: deviceLabel(), mode: 'assist' };", ["idle_pause/token"]),
    ("Reading drawn only after the speak answers", "controller", "aloud.then = 'listen'; aloud.hold = false; aloud.state = 'speaking';\n    aloudBar();\n    if (!s) return;",
     "aloud.then = 'listen'; aloud.hold = false;\n    aloudBar();\n    if (!s) return;\n    aloud.state = 'speaking';", ["idle_pause/switch_off"]),
    ("the queue listens before the last clip's said", "controller", "      aloud.queue.shift();\n      if (c.part === 'say'",
     "      aloud.queue.shift(); if (!aloud.queue.length) aloudListen();\n      if (c.part === 'say'", ["idle_pause/switch_off"]),
    ("media keys act off Review", "controller", "if (!aloud.keys || !aloud.session || !aloudSurface() || document.hidden) return;",
     "if (!aloud.keys || !aloud.session || document.hidden) return;", ["earbud_media_keys/token"]),
    ("the page token sent on a say", "controller", "JSON.stringify(Object.assign({}, body, { session_id: s.id, seq, front }))",
     "JSON.stringify(Object.assign({}, body, { session_id: s.id, seq, front }, aloud.pageToken ? { page_token: aloud.pageToken } : {}))", ["typed_line/token"]),
    ("the page token on the bar", "controller", "<b class=\"aword\" role=\"status\">${word}</b>",
     "<b class=\"aword\" role=\"status\" data-t=\"${esc(aloud.pageToken || '')}\">${word}</b>", ["idle_pause/token"]),
    ("a say's front from the View's cursor", "controller", "const front = String(body.front || aloudFrontKey() || 'none')",
     "const front = String(body.front || (rp.view && rp.view.cursor_key) || 'none')", ["typed_line/switch_off"]),
    ("aloudRedraw renders off Review", "controller", "afterPress('aloud', () => { if (aloudSurface() && !typingNow()) render(); else aloudBar(); });",
     "afterPress('aloud', () => { render(); });", ["whole_session/token"]),
    ("the idle timer never set", "controller", "    aloud.idle = setTimeout(() => {", "    if (false) aloud.idle = setTimeout(() => {", ["idle_pause/switch_off"]),
    ("between two sentences of a reply it listens", "controller", "      if (aloud.fetching === seq) {      // the item's own clips",
     "      if (aloud.fetching === seq && !aloud.claude) {      // the item's own clips", ["claude_reply/token"]),
    ("thinking drawn as listening for a moment", "controller", "aloud.then = 'claude'; aloud.hold = true; aloud.state = 'thinking';",
     "aloud.then = 'claude'; aloud.hold = true; aloud.state = 'listening'; aloudBar(); aloud.state = 'thinking';", ["claude_reply/switch_off"]),
    ("the Media Session state not followed", "controller", "    if (aloud.keys) aloudMediaState();\n    const el", "    const el", ["earbud_media_keys/switch_off"]),
    ("the start's token kept from a start given up", "controller", "    if (aloud.state !== 'starting' || tok !== aloud.startTok) {\n      if (r && r.session)",
     "    aloud.pageToken = r && typeof r.page_token === 'string' ? r.page_token : null;\n    if (aloud.state !== 'starting' || tok !== aloud.startTok) {\n      if (r && r.session)", ["takeover_409/token"]),
    # the review's misses
    ("R06 a reply's question drawn while its clips play", "controller", "    c.question = r.question || null;", "    c.question = r.question || null; aloud.question = c.question;", ["claude_reply/switch_off"]),
    ("R13a after_ms off by a second", "controller", "Math.max(0, Math.round(at - aloud.endAt)))", "Math.max(0, Math.round(at - aloud.endAt) + 1000))", ["question_and_tap/switch_off"]),
    ("R13b the tail cut to 20 characters", "controller", "body.tail = aloud.tail.slice(-200);", "body.tail = aloud.tail.slice(-20);", ["question_and_tap/switch_off"]),
    ("R13c endAt from Date.now", "controller", "aloud.endAt = performance.now(); aloud.tail", "aloud.endAt = Date.now(); aloud.tail", ["question_and_tap/switch_off"]),
    ("R11a aloudEnd keeps placeAfter", "controller", "aloud.waitHint = false; aloud.placeAfter = null;\n    aloud.again", "aloud.waitHint = false;\n    aloud.again", ["whole_session/switch_off"]),
    ("R11c aloudEnd keeps lead", "controller", "aloud.question = null; aloud.lead = null; aloud.then = 'listen'; aloud.fetching = 0;\n    aloud.endAt",
     "aloud.question = null; aloud.then = 'listen'; aloud.fetching = 0;\n    aloud.endAt", ["whole_session/switch_off"]),
    ("R11d aloudEnd keeps noteFull", "controller", "aloud.noteSeen = false; aloud.noteFull = null; aloud.question = null; aloud.lead = null; aloud.then = 'listen'; aloud.fetching = 0;",
     "aloud.noteSeen = false; aloud.question = null; aloud.lead = null; aloud.then = 'listen'; aloud.fetching = 0;", ["whole_session/switch_off"]),
    ("R11e aloudEnd keeps endAt and tail", "controller", "    aloud.endAt = null; aloud.tail = ''; aloud.uttAt = null;      // no clip", "    aloud.uttAt = null;      // no clip", ["whole_session/switch_off"]),
    ("R11f aloudEnd keeps keyRead", "controller", "aloud.hold = false; aloud.keyRead = null; aloud.typed = false;", "aloud.hold = false; aloud.typed = false;", ["whole_session/switch_off"]),
    ("R11g aloudEnd keeps fetching", "controller", "aloud.lead = null; aloud.then = 'listen'; aloud.fetching = 0;\n    aloud.endAt", "aloud.lead = null; aloud.then = 'listen';\n    aloud.endAt", ["whole_session/switch_off"]),
    ("R11h aloudEnd restarts turnSeq", "controller", "    // turnSeq keeps counting", "    aloud.turnSeq = 0;\n    // turnSeq keeps counting", ["question_and_tap/switch_off"]),
    ("R07 aloudReplyGo does not abort the poll", "controller", "aloud.claude = null; aloud.waitHint = false;\n    if (req && req.ac) { try { req.ac.abort(); } catch (_) {} }",
     "aloud.claude = null; aloud.waitHint = false;", ["claude_reply/switch_off"]),
    ("R07b aloudLetGo does not abort the say", "controller", "clearTimeout(aloud.sayT); aloud.sayT = null;\n    if (req && req.ac) { try { req.ac.abort(); } catch (_) {} }\n    aloudReplyGo();",
     "clearTimeout(aloud.sayT); aloud.sayT = null;\n    aloudReplyGo();", ["typed_line/switch_off"]),
    ("R14 the bar empties the typed box", "controller", "box.value !== draft.aloudType) box.value = draft.aloudType;", "box.value !== draft.aloudType) box.value = '';", ["typed_line/switch_off"]),
    ("R15 a media key behind the sign-in screen", "controller", "const so = document.getElementById('signedout'); if (so && !so.hidden) return;", "", ["earbud_media_keys/switch_off"]),
    ("R16 a keydown listener added at the start", "controller", "    aloud.startOpts = Object.assign({ mode: 'review' }, opts || {});",
     "    aloud.startOpts = Object.assign({ mode: 'review' }, opts || {});\n    if (document.addEventListener) document.addEventListener('keydown', () => {});", ["idle_pause/switch_off"]),
    ("R18 a phone class on the bar", "controller", "(aloud.claude && aloud.state !== 'off' ? ' claude' : '');",
     "(aloud.claude && aloud.state !== 'off' ? ' claude' : '') + (PHONE() ? ' phone' : '');", ["claude_reply/switch_off"]),
    ("R18b the aloud-on body class always on", "controller", "document.body.classList.toggle('aloud-on', !!html);", "document.body.classList.toggle('aloud-on', true);", ["whole_session/switch_off"]),
    ("Task 8: the bar under a phone's task page for a Review-mode session", "controller", "document.body.classList.toggle('aloud-aok', !!html && (aloudElsewhere() ||",
     "document.body.classList.toggle('aloud-aok', !!html && (aloudAssistOk() ||", ["whole_session/token"]),
    ("R20 the settle window doubled", "controller", "Date.now() - rp.drawnAt < RV_SETTLE_MS);", "Date.now() - rp.drawnAt < 2 * RV_SETTLE_MS);", ["question_and_tap/switch_off"]),
    ("R21 typing does not put off the quiet pause", "controller", "  function aloudTypeInput() {\n    if (aloud.state === 'waiting' || aloud.state === 'listening' || aloud.state === 'asking') aloudIdle();",
     "  function aloudTypeInput() {\n    if (false) aloudIdle();", ["whole_session/switch_off"]),
    ("R22 an uncounted press does not mark the reply released", "controller", "    if (!counted) aloudReleased(c, true);", "", ["claude_reply/switch_off"]),
    ("R24 Previous during a reply's hold", "controller", "if (!aloud.hold && (st === 'waiting'", "if ((st === 'waiting'", ["earbud_media_keys/switch_off"]),
    ("R25 the wake lock never asked", "controller", "    aloudWake();\n    aloudRedraw();\n    aloudReadFront();", "    aloudRedraw();\n    aloudReadFront();", ["idle_pause/switch_off"]),
    ("R27 the next item never asked ahead", "controller", "  function aloudAhead() {\n", "  function aloudAhead() { return;\n", ["whole_session/switch_off"]),
    ("R28 an item clip's failure in other words", "controller", "aloud.last = 'Could not read this item: ' + aloudWhy(e);", "aloud.last = 'Could not read: ' + aloudWhy(e);", ["question_and_tap/switch_off"]),
    ("R29 the tuning ignored", "controller", "aloud.info = await api('/api/aloud'); aloudTune(aloud.info && aloud.info.tune);", "aloud.info = await api('/api/aloud');", ["whole_session/switch_off"]),
    ("P5 the token into history", "controller", "aloud.mode = 'review';\n    if (aloud.pageToken !== null && o.mode === 'assist')",
     "aloud.mode = 'review';\n    const pt = aloud.pageToken; try { history.replaceState({ t: pt }, ''); } catch (_) {}\n    if (aloud.pageToken !== null && o.mode === 'assist')", ["idle_pause/switch_off"]),
    ("the end sentence's 409 not a takeover", "controller", "if (e && e.status === 409) aloudLost((e.body || {}).live, (e.body || {}).why); else { aloudStop('stopped'); aloudRedraw(); }",
     "aloudStop('stopped'); aloudRedraw();", ["takeover_409/switch_off"]),
    ("a fixed sentence's 409 ignored", "controller", "catch (e) { if (seq === aloud.seq && e && e.status === 409) aloudLost((e.body || {}).live, (e.body || {}).why); return; }",
     "catch (e) { return; }", ["idle_pause/switch_off"]),
    ("the detector's bound never fails it", "controller", "if (tok === aloud.micTok && aloud.mic === 'open') { if (aloud.reopening === tok) aloudMicAgain(); else aloudMicFail('failed'); }", "", ["earbud_media_keys/switch_off"]),
    ("R09 the watchdog armed on the unlock's silent clip", "controller", "    a.src = SILENT_WAV;\n", "    a.src = SILENT_WAV; if (aloud.session) aloudWatch(a, aloud.seq);\n", ["whole_session/switch_off"]),
    ("aloudSurface ignores the task page", "controller", "|| (ui.tab === 'review' && ui.page === null); }", "|| (ui.tab === 'review'); }", ["whole_session/switch_off", "whole_session/token"]),
    ("the detector's load failure not said", "controller", "if (tok === aloud.micTok) { console.error('Review aloud: the detector did not load', e); aloudMicFail('failed'); }", "", ["takeover_409/switch_off"]),
    ("a poll past its bound not given up", "controller", "      aloudClaudeFailed({ detail: 'no answer from Factotum.', late: true });\n    }, ALOUD_EAR.pollMs);",
     "    }, ALOUD_EAR.pollMs);", ["claude_reply/switch_off"]),
    ("the watchdog's replay-once dropped", "controller", "if (!aloud.stallReplayed) { aloud.stallReplayed = true; try { const p = a.play(); if (p && p.catch) p.catch(() => {}); } catch (_) {} }",
     "aloud.stallReplayed = true;", ["earbud_media_keys/switch_off"]),
    # the glue
    ("render does not end a session leaving Review", "glue", "if (ui.tab !== 'review') { if (aloudOn() && aloudMode() !== 'assist') aloudStop('left'); if (aloud.again !== 'assist') aloud.lost = ''; }",
     "if (ui.tab !== 'review') { aloud.lost = ''; }", ["whole_session/switch_off", "whole_session/token"]),
    ("render does not pause under a task page", "glue", "    else if (ui.page !== null && aloudMode() !== 'assist') aloudPause('page');", "    else if (false) aloudPause('page');", ["whole_session/switch_off", "whole_session/token"]),
    ("wire's gate does not read the new item", "glue", "rp.drawnAt = Date.now(); aloudFront(rp.drawn);", "rp.drawnAt = Date.now();", ["whole_session/token"]),
    ("the capture keydown acts off Review", "glue", "document.addEventListener('keydown', e => { if (ui.tab === 'review') aloudPress(e); }, true);",
     "document.addEventListener('keydown', e => { aloudPress(e); }, true);", ["whole_session/switch_off"]),
    ("the capture pointerdown does not stop the reading", "glue", "document.addEventListener('pointerdown', e => { pressing = true; aloudPress(e); }, true);",
     "document.addEventListener('pointerdown', e => { pressing = true; }, true);", ["whole_session/switch_off"]),
    ("signedOut does not end the session", "glue", "    if (aloudOn()) { aloudEnd(); aloudBar(); }      // Review aloud ends here", "    // Review aloud ends here", ["earbud_media_keys/token"]),
    ("the follow does not see a takeover", "glue", "aloudLost(n.aloud, 'elsewhere');", "void 0;", ["takeover_409/switch_off"]),
    ("the bar's Read again reads the cursor", "glue", "    else if (k === 'again') aloudReadFront();", "    else if (k === 'again') aloudSpeak(rp.view && rp.view.cursor_key);", ["whole_session/switch_off"]),
    ("the page's close says left", "glue", "window.addEventListener('pagehide', () => aloudStop('closed'));", "window.addEventListener('pagehide', () => aloudStop('left'));", ["whole_session/switch_off"]),
    ("a hidden page does not pause", "glue", "document.addEventListener('visibilitychange', () => aloudHidden(document.hidden));",
     "document.addEventListener('visibilitychange', () => {});", ["idle_pause/switch_off"]),
    ("the typed form's submit does nothing", "glue", "e.preventDefault(); aloudTypedSend(); });", "e.preventDefault(); });", ["typed_line/switch_off"]),
    ("the start button not wired", "glue", "panel.querySelectorAll('[data-aloud=\"start\"]').forEach(b => b.onclick = () => aloudStart());", "", ["whole_session/switch_off"]),
    ("renderReview does not ask GET /api/aloud", "glue", "    if (aloud.info === null) aloudInfo().then(i => { if (i && i.ready) aloudRedraw(); });", "", ["whole_session/switch_off"]),
    ("G5 render's stop wrapped in a guard", "glue", "    if (ui.tab !== 'review') { if (aloudOn() && aloudMode() !== 'assist') aloudStop('left'); if (aloud.again !== 'assist') aloud.lost = ''; }",
     "    const keepVoice = ui.tab === 'today';\n    if (keepVoice) {} else if (ui.tab !== 'review') { if (aloudOn() && aloudMode() !== 'assist') aloudStop('left'); if (aloud.again !== 'assist') aloud.lost = ''; }",
     ["whole_session/switch_off", "whole_session/token"]),
    ("G6 a statement before wire's gate changes what it reads", "glue", "    if (ui.tab === 'review' && ui.page === null && rp.drawing !== rp.drawn) {",
     "    if (ui.tab === 'review' && rp.view && rp.view.state === 'checkpoint') rp.drawing = rp.drawn;\n    if (ui.tab === 'review' && ui.page === null && rp.drawing !== rp.drawn) {",
     ["question_and_tap/switch_off"]),
    ("G7 renderReview leaves early before its line", "glue", "    if (aloud.info === null) aloudInfo().then(",
     "    if (rp.view && rp.view.state === 'item' && rp.view.ahead) return '';\n    if (aloud.info === null) aloudInfo().then(", ["whole_session/switch_off"]),
    ("G8 the keydown listener leaves early for one key", "glue", "document.addEventListener('keydown', e => { if (ui.tab === 'review') aloudPress(e); }, true);",
     "document.addEventListener('keydown', e => {\n    if (e.key === 'k') return;\n    if (ui.tab === 'review') aloudPress(e);\n  }, true);", ["whole_session/switch_off"]),
    ("N5 an interval left running", "controller", "    aloud.startOpts = Object.assign({ mode: 'review' }, opts || {});",
     "    aloud.startOpts = Object.assign({ mode: 'review' }, opts || {});\n    setInterval(() => {}, 1000);", ["typed_line/switch_off"]),
    ("navHtml draws no start button", "glue", "<span class=\"rvpos\">${where}</span>${aloudStartHtml()}`", "<span class=\"rvpos\">${where}</span>`", ["whole_session/switch_off"]),
    # Task 6: what aloudEnd lets go of each new field (the "every field set, then stopped" step sees one it keeps)
    ("aloudEnd forgets again", "controller", "    aloud.again = aloud.startOpts && aloud.startOpts.mode === 'assist' ? 'assist' : null;", "    void 0;", ["whole_session/switch_off"]),
    ("aloudEnd forgets nowReq", "controller", "aloud.followT = null; aloud.nowReq = null; aloud.nowGen = 0;", "aloud.followT = null; aloud.nowGen = 0;", ["whole_session/switch_off"]),
    ("aloudEnd forgets nowGen", "controller", "aloud.nowReq = null; aloud.nowGen = 0; aloud.focusReq = null;", "aloud.nowReq = null; aloud.focusReq = null;", ["whole_session/switch_off"]),
    ("aloudEnd forgets focusReq", "controller", "aloud.nowGen = 0; aloud.focusReq = null; aloud.heardSeq = 0;", "aloud.nowGen = 0; aloud.heardSeq = 0;", ["whole_session/switch_off"]),
    ("aloudEnd forgets heardSeq", "controller", "aloud.focusReq = null; aloud.heardSeq = 0;\n", "aloud.focusReq = null;\n", ["whole_session/switch_off"]),
    ("aloudEnd forgets focus", "controller", "    aloud.focus = null; aloud.revs = null; aloud.remote = null;", "    aloud.revs = null; aloud.remote = null;", ["whole_session/switch_off"]),
    ("aloudEnd forgets revs", "controller", "aloud.focus = null; aloud.revs = null; aloud.remote = null; aloud.tags", "aloud.focus = null; aloud.remote = null; aloud.tags", ["whole_session/switch_off"]),
    ("aloudEnd forgets remote", "controller", "aloud.revs = null; aloud.remote = null; aloud.tags = null;", "aloud.revs = null; aloud.tags = null;", ["whole_session/switch_off"]),
    ("aloudEnd forgets tags", "controller", "aloud.remote = null; aloud.tags = null; aloud.saidFocusRev = null;", "aloud.remote = null; aloud.saidFocusRev = null;", ["whole_session/switch_off"]),
    ("aloudEnd forgets saidFocusRev", "controller", "aloud.tags = null; aloud.saidFocusRev = null;\n", "aloud.tags = null;\n", ["whole_session/switch_off"]),
    # Task 7: what aloudEnd lets go of each of the stack's fields (the "every field set, then stopped" step sees one it keeps)
    ("aloudEnd forgets walk", "controller", "aloud.walk = null; aloud.strip = null; aloud.walkReq = null; aloud.stripReq = null; aloud.walkRev = null; aloud.stripRev = null; aloud.listAt = 0; aloud.playing = null;      // the stack's", "aloud.strip = null; aloud.walkReq = null; aloud.stripReq = null; aloud.walkRev = null; aloud.stripRev = null; aloud.listAt = 0; aloud.playing = null;      // the stack's", ["whole_session/switch_off"]),
    ("aloudEnd forgets strip", "controller", "aloud.walk = null; aloud.strip = null; aloud.walkReq = null; aloud.stripReq = null; aloud.walkRev = null; aloud.stripRev = null; aloud.listAt = 0; aloud.playing = null;      // the stack's", "aloud.walk = null; aloud.walkReq = null; aloud.stripReq = null; aloud.walkRev = null; aloud.stripRev = null; aloud.listAt = 0; aloud.playing = null;      // the stack's", ["whole_session/switch_off"]),
    ("aloudEnd forgets walkReq", "controller", "aloud.walk = null; aloud.strip = null; aloud.walkReq = null; aloud.stripReq = null; aloud.walkRev = null; aloud.stripRev = null; aloud.listAt = 0; aloud.playing = null;      // the stack's", "aloud.walk = null; aloud.strip = null; aloud.stripReq = null; aloud.walkRev = null; aloud.stripRev = null; aloud.listAt = 0; aloud.playing = null;      // the stack's", ["whole_session/switch_off"]),
    ("aloudEnd forgets stripReq", "controller", "aloud.walk = null; aloud.strip = null; aloud.walkReq = null; aloud.stripReq = null; aloud.walkRev = null; aloud.stripRev = null; aloud.listAt = 0; aloud.playing = null;      // the stack's", "aloud.walk = null; aloud.strip = null; aloud.walkReq = null; aloud.walkRev = null; aloud.stripRev = null; aloud.listAt = 0; aloud.playing = null;      // the stack's", ["whole_session/switch_off"]),
    ("aloudEnd forgets walkRev", "controller", "aloud.walk = null; aloud.strip = null; aloud.walkReq = null; aloud.stripReq = null; aloud.walkRev = null; aloud.stripRev = null; aloud.listAt = 0; aloud.playing = null;      // the stack's", "aloud.walk = null; aloud.strip = null; aloud.walkReq = null; aloud.stripReq = null; aloud.stripRev = null; aloud.listAt = 0; aloud.playing = null;      // the stack's", ["whole_session/switch_off"]),
    ("aloudEnd forgets stripRev", "controller", "aloud.walk = null; aloud.strip = null; aloud.walkReq = null; aloud.stripReq = null; aloud.walkRev = null; aloud.stripRev = null; aloud.listAt = 0; aloud.playing = null;      // the stack's", "aloud.walk = null; aloud.strip = null; aloud.walkReq = null; aloud.stripReq = null; aloud.walkRev = null; aloud.listAt = 0; aloud.playing = null;      // the stack's", ["whole_session/switch_off"]),
    ("aloudEnd forgets listAt", "controller", "aloud.walk = null; aloud.strip = null; aloud.walkReq = null; aloud.stripReq = null; aloud.walkRev = null; aloud.stripRev = null; aloud.listAt = 0; aloud.playing = null;      // the stack's", "aloud.walk = null; aloud.strip = null; aloud.walkReq = null; aloud.stripReq = null; aloud.walkRev = null; aloud.stripRev = null; aloud.playing = null;      // the stack's", ["whole_session/switch_off"]),
    ("aloudEnd forgets playing", "controller", "aloud.walk = null; aloud.strip = null; aloud.walkReq = null; aloud.stripReq = null; aloud.walkRev = null; aloud.stripRev = null; aloud.listAt = 0; aloud.playing = null;      // the stack's", "aloud.walk = null; aloud.strip = null; aloud.walkReq = null; aloud.stripReq = null; aloud.walkRev = null; aloud.stripRev = null; aloud.listAt = 0;      // the stack's", ["whole_session/switch_off"]),
    # Task 6: Assist mode's gates, each made too wide, so a Review aloud session on Review would change: each must be seen
    ("aloudModeFrom takes a Review-mode answer's revs", "controller", "    if (r.mode === 'review') {\n      if (aloudMode() !== 'assist') return false;",
     "    if (r.mode === 'review') {\n      aloud.revs = r.revs || null;\n      if (aloudMode() !== 'assist') return false;", ["typed_line/token"]),
    ("aloudModeFrom bumps nowGen in Review mode", "controller", "      if (aloudMode() !== 'assist') return false;", "      if (aloudMode() !== 'assist') { aloud.nowGen++; return false; }", ["typed_line/token"]),
    ("the follow looks for a Review-mode token session", "controller", "    if (aloudOn()) return aloudAssistOk() && aloudMode() === 'assist' ? ALOUD_FOLLOW.liveMs : 0;",
     "    if (aloudOn()) return aloudAssistOk() ? ALOUD_FOLLOW.liveMs : 0;", ["whole_session/token"]),
    ("the follow looks on Review with nothing held here", "controller", "    if (aloudWhere().tab === 'review') return 0;\n", "", ["whole_session/token"]),
    ("the focus line drawn in Review mode", "controller", "    if (!aloudAssistOk() || aloudMode() !== 'assist' || !aloud.focus) return '';",
     "    if (!aloudAssistOk()) return '';\n    if (!aloud.focus) return '<span class=\"afocus\"></span>';", ["question_and_tap/token"]),
    ("elsewhere's counting for a Review-mode token session", "controller", "  function aloudElsewhere() { return aloudAssistOk() && aloudMode() === 'assist'; }",
     "  function aloudElsewhere() { return aloudAssistOk(); }", ["question_and_tap/token"]),
    ("aloudFront skips Review's items for any token session", "controller", "    if (aloudMode() === 'assist') return;      // Assist mode: Review's item",
     "    if (aloudAssistOk()) return;      // Assist mode: Review's item", ["whole_session/token"]),
    ("aloudPassOf drops every null pass of a token session", "controller", "    if (r.pass === null && aloudMode() === 'assist' && !(r.applied && r.applied.batch_id != null)) return;",
     "    if (r.pass === null && aloudAssistOk()) return;", ["typed_line/token"]),
    ("aloudAnswer drops Review's lead for a token session", "controller", "const p = aloudMode() === 'assist' ? null : r.pass,", "const p = aloudAssistOk() ? null : r.pass,", ["whole_session/token"]),
    ("previoustrack says the focus in Review mode", "controller", "    if (aloudMode() === 'assist' && (action === 'nexttrack' || action === 'previoustrack')) {",
     "    if (aloudAssistOk() && (action === 'nexttrack' || action === 'previoustrack')) {", ["earbud_media_keys/token"]),
    ("aloudLost says Assist's words for any token session", "controller", "    const assist = aloudMode() === 'assist';\n    aloudEnd();", "    const assist = aloudAssistOk();\n    aloudEnd();", ["takeover_409/token"]),
    ("aloudSurface follows a Review-mode token session", "controller", "function aloudSurface() { return (aloudAssistOk() && aloudMode() === 'assist') ||",
     "function aloudSurface() { return aloudAssistOk() ||", ["whole_session/token"]),
    ("Start again takes Assist mode for Review aloud", "controller", "    if (!r && aloud.again !== 'assist') return aloudStart();", "    if (!r && aloud.again === 'never') return aloudStart();", ["takeover_409/switch_off"]),
    ("the second keydown acts for a Review-mode token session", "glue", "if (ui.tab !== 'review' && aloudMode() === 'assist') aloudKeyElsewhere(e);", "if (ui.tab !== 'review' && aloudAssistOk()) aloudKeyElsewhere(e);", ["whole_session/token"]),
    ("render keeps a Review-mode token session off Review", "glue", "if (ui.tab !== 'review') { if (aloudOn() && aloudMode() !== 'assist') aloudStop('left');", "if (ui.tab !== 'review') { if (aloudOn() && !aloudAssistOk()) aloudStop('left');", ["whole_session/token"]),
    ("render pauses no Review-mode token session under a task page", "glue", "    else if (ui.page !== null && aloudMode() !== 'assist') aloudPause('page');", "    else if (ui.page !== null && !aloudAssistOk()) aloudPause('page');", ["whole_session/token"]),
    ("A01 an answer with no mode taken as Assist", "controller", "    if (r.mode !== 'assist') return false;\n", "    if (r.mode !== 'assist' && r.mode !== undefined) return false;\n", ["typed_line/token"]),
    ("the bar's Close keeps the stopped bar's sentence", "glue", "else if (k === 'dismiss') aloudClose();", "else if (k === 'dismiss') aloudBar();", ["takeover_409/switch_off"]),
    # Stage 3, Task 5: what aloudEnd lets go of each of the holding place's fields (the "every field set, then stopped" step)
    ("aloudEnd forgets cards", "controller", "aloud.cards = null; aloud.cardsReq = null; aloud.cardsRev = null; aloud.cardSaid = null; aloud.cardBusy = null;", "aloud.cardsReq = null; aloud.cardsRev = null; aloud.cardSaid = null; aloud.cardBusy = null;", ["whole_session/switch_off"]),
    ("aloudEnd forgets cardsReq", "controller", "aloud.cards = null; aloud.cardsReq = null; aloud.cardsRev = null; aloud.cardSaid = null; aloud.cardBusy = null;", "aloud.cards = null; aloud.cardsRev = null; aloud.cardSaid = null; aloud.cardBusy = null;", ["whole_session/switch_off"]),
    ("aloudEnd forgets cardsRev", "controller", "aloud.cards = null; aloud.cardsReq = null; aloud.cardsRev = null; aloud.cardSaid = null; aloud.cardBusy = null;", "aloud.cards = null; aloud.cardsReq = null; aloud.cardSaid = null; aloud.cardBusy = null;", ["whole_session/switch_off"]),
    ("aloudEnd forgets cardSaid", "controller", "aloud.cards = null; aloud.cardsReq = null; aloud.cardsRev = null; aloud.cardSaid = null; aloud.cardBusy = null;", "aloud.cards = null; aloud.cardsReq = null; aloud.cardsRev = null; aloud.cardBusy = null;", ["whole_session/switch_off"]),
    ("aloudEnd forgets cardBusy", "controller", "aloud.cards = null; aloud.cardsReq = null; aloud.cardsRev = null; aloud.cardSaid = null; aloud.cardBusy = null;", "aloud.cards = null; aloud.cardsReq = null; aloud.cardsRev = null; aloud.cardSaid = null;", ["whole_session/switch_off"]),
    # stage 4, Task 5: the session's lookups, the one poll, the gap moment's timer and the finding said at a gap are let go too
    ("aloudEnd forgets gapT", "controller", "clearTimeout(aloud.gapT); aloud.gapT = null; aloud.lookups = null;", "clearTimeout(aloud.gapT); aloud.lookups = null;", ["whole_session/switch_off"]),
    ("aloudEnd forgets lookups", "controller", "aloud.gapT = null; aloud.lookups = null; aloud.lookupReq = null;", "aloud.gapT = null; aloud.lookupReq = null;", ["whole_session/switch_off"]),
    ("aloudEnd forgets lookupReq", "controller", "aloud.lookups = null; aloud.lookupReq = null; aloud.findingSaying = null;      // stage 4's", "aloud.lookups = null; aloud.findingSaying = null;      // stage 4's", ["whole_session/switch_off"]),
    ("aloudEnd forgets findingSaying", "controller", "aloud.lookupReq = null; aloud.findingSaying = null;      // stage 4's", "aloud.lookupReq = null;      // stage 4's", ["whole_session/switch_off"]),
]

# Rewrites that change nothing the page does: each must produce NO difference in the run named (so the classification is
# checked, not assumed).
EQUIVALENT = [
    ("a follow-up key read as an item", "controller", "/^[tsgf]:/.test(key)", "/^[tsg]:/.test(key)",
     "no Review aloud script holds an f: key, so the differential cannot see this line; "
     "tests/test_review_followups_page.py::test_review_aloud_reads_a_followup_in_front runs it", "whole_session/switch_off"),
    # task stats 1v, Task 5: Talk and the stack on the Stats tab, the controller's two edits (design §9.1.8, "Found in the spec" 8)
    ("Talk's tabs without stats", "controller", "'search', 'review', 'stats'];", "'search', 'review'];",
     "no Review aloud script visits the Stats tab, so the differential cannot see this line; "
     "tests/test_stats_talk_page.py::test_talk_and_the_stack_are_drawn_on_stats runs it", "whole_session/switch_off"),
    ("Talk's start takes a row left open on Stats", "controller", "task === null && w.tab !== 'stats' && ui.open", "task === null && ui.open",
     "no Review aloud script presses Talk, so the differential cannot see this line; "
     "tests/test_stats_talk_page.py::test_talk_on_stats_brings_no_row_into_focus runs it", "whole_session/switch_off"),
    # calendar edit and Talk (2026-11-28), Task P3: Talk on the Calendar tab and the screen in a turn, the controller's three edits (design §4.5)
    ("Talk's tabs without calendar", "controller", "ALOUD_TALK_TABS = ['today', 'calendar', 'timeline',", "ALOUD_TALK_TABS = ['today', 'timeline',",
     "no Review aloud script visits the Calendar tab, so the differential cannot see this line; "
     "tests/test_calendar_talk_page.py::test_talk_and_the_stack_are_drawn_on_calendar runs it", "whole_session/switch_off"),
    ("Talk's start on Calendar takes a row left open elsewhere", "controller",
     "    if (task === null && w.tab === 'calendar') task = calTalkTask();\n    else if (task === null && w.tab !== 'stats'", "    if (task === null && w.tab !== 'stats'",
     "no Review aloud script presses Talk, so the differential cannot see this line; "
     "tests/test_calendar_talk_page.py::test_talk_brings_the_pinned_pop_ups_task_into_focus_and_no_row_left_open_elsewhere runs it", "whole_session/switch_off"),
    ("a say sends no screen from Calendar", "controller",
     "    if (aloudMode() === 'assist' && aloudWhere().tab === 'calendar') body = Object.assign({}, body, { screen: calScreen() });\n", "",
     "no Review aloud script sends a turn in Assist mode from the Calendar tab, so the differential cannot see this line; "
     "tests/test_calendar_talk_page.py::test_a_turn_from_calendar_carries_the_screen and ::test_a_turn_from_any_other_tab_is_byte_for_byte_as_before run it",
     "whole_session/switch_off"),
    ("R03b a clip played one microtask later", "controller", "    a.src = url;\n    try { const p = a.play();", "    a.src = url; await null;\n    try { const p = a.play();",
     "aloudPlayNext is already past its last await; one more microtask before play() lets nothing run in between that the page or a "
     "browser could see (no event fires in it)", "whole_session/switch_off"),
    ("R11b aloudEnd keeps waitHint", "controller", "aloud.released = null; aloud.waitHint = false; aloud.placeAfter = null;\n    aloud.again",
     "aloud.released = null; aloud.placeAfter = null;\n    aloud.again",
     "aloudEnd calls aloudLetGo, whose aloudReplyGo clears waitHint itself, a line earlier", "whole_session/switch_off"),
    ("a comment line added", "controller", "  function aloudAhead() {\n", "  // a note\n  function aloudAhead() {\n", "a comment", "whole_session/switch_off"),
    ("aloudEnd keeps followT", "controller", "    clearTimeout(aloud.followT); aloud.followT = null; aloud.nowReq = null;", "    aloud.nowReq = null;",
     "every caller of aloudEnd draws the bar after it, and aloudBar's aloudFollowEnsure clears the follow's timer wherever none is wanted "
     "(a Review aloud script never wants one on Review), so the clear in aloudEnd is a second safeguard these scripts cannot tell apart", "whole_session/switch_off"),
]

DRIFT_NAMES = [d[0] for d in DRIFTS]
EQUIVALENT_NAMES = [d[0] for d in EQUIVALENT]
assert len(set(DRIFT_NAMES)) == len(DRIFT_NAMES) and len(set(EQUIVALENT_NAMES)) == len(EQUIVALENT_NAMES)


def _apply(where: str, old: str, new: str, name: str) -> tuple[str, str]:
    """Today's controller and glue with one rewrite made; the anchor found exactly once, or the drift's name fails."""
    ctl, glue = today_controller(), today_glue()
    text = ctl if where == "controller" else glue
    n = text.count(old)
    if n != 1:
        raise AssertionError(f"drift {name!r}: its anchor is found {n} times in today's {where} (app.js changed: move the anchor)")
    text = text.replace(old, new)
    return (text, glue) if where == "controller" else (ctl, text)


@functools.lru_cache(maxsize=None)
def batch(script: str) -> dict:
    """One node process for a script: 8fb301c's page and today's, in both shapes, and every drift and equivalent this script
    is named for, side by side. Name → result; a drift whose anchor is gone → {"anchor": why}."""
    runs, broken = {}, {}
    body = SCRIPTS[script]
    for shape in SHAPES:
        runs[f"frozen|{shape}"] = program(frozen_controller(), frozen_outside(), body, shape=shape, base=BASE)
        runs[f"today|{shape}"] = program(today_controller(), today_glue(), body, shape=shape, base=BASE)
    for name, where, old, new, *rest in DRIFTS + [(e[0], e[1], e[2], e[3], [e[5]]) for e in EQUIVALENT]:
        for target in rest[-1]:
            s, shape = target.split("/")
            if s != script:
                continue
            try:
                ctl, glue = _apply(where, old, new, name)
            except AssertionError as e:
                broken[f"{name}|{shape}"] = {"anchor": str(e)}
                continue
            runs[f"{name}|{shape}"] = program(ctl, glue, body, shape=shape, base=BASE)
    return {**run_batch(runs, timeout=300), **broken}


def _differences(script: str, shape: str, key: str) -> list[str]:
    res = batch(script)
    new = res[f"{key}|{shape}"]
    if "anchor" in new:
        raise AssertionError(new["anchor"])
    return diff_traces(res[f"frozen|{shape}"], new, shape=shape, script=script, allowed=TOKEN_OFF_REVIEW_CHANGES)


# ---------- the differential ----------

def _outside_memory(t: dict) -> str:
    """Everything a run recorded but the token's own field: calls, fetches, storage, history, the bar, toasts, console."""
    snaps = json.loads(json.dumps(t["snaps"]))
    for x in snaps:
        x["aloud"].pop("pageToken", None)
    return json.dumps(snaps)


@needs_node
@pytest.mark.parametrize("shape", SHAPES)
@pytest.mark.parametrize("script", list(SCRIPTS))
def test_a_review_aloud_session_is_8fb301cs_but_for_the_starts_mode(script, shape):
    res = batch(script)
    old, new = res[f"frozen|{shape}"], res[f"today|{shape}"]
    for t in (old, new):
        assert t.get("end") and t["snaps"] and t["snaps"][-1]["label"] == SCRIPT_END[script], t.get("error")
    assert _differences(script, shape, "today") == []
    starts = [c["body"] for s in new["snaps"] for c in s["calls"] if c["path"] == "/api/aloud/start"]
    assert starts and all(b == {"device": "Chrome on Linux", "mode": "review"} for b in starts)
    for t in (old, new):
        assert not [c for s in t["snaps"] for c in s["calls"] if c["path"].startswith("/api/assistant/")]
    assert "pt-1" not in _outside_memory(new)      # held in aloud.pageToken (compared there) and nowhere else
    # The recorder records: bar draws, timers and the whole state, in every script.
    assert any(s["bars"] for s in new["snaps"]) and any(s["timers"] for s in new["snaps"]) and len(new["snaps"][0]["aloud"]) >= 70


@needs_node
@pytest.mark.parametrize("name", DRIFT_NAMES)
def test_every_drift_is_seen(name):
    """The negative control: each planted drift makes the differential report a difference in every run it is named for."""
    targets = next(d[-1] for d in DRIFTS if d[0] == name)
    for target in targets:
        script, shape = target.split("/")
        assert _differences(script, shape, name), f"drift {name!r} was not seen in {target}"


@needs_node
@pytest.mark.parametrize("name", EQUIVALENT_NAMES)
def test_every_equivalent_rewrite_is_not_seen(name):
    target = next(e[5] for e in EQUIVALENT if e[0] == name)
    script, shape = target.split("/")
    assert _differences(script, shape, name) == []


def test_a_drift_whose_anchor_is_gone_or_doubled_fails_by_name():
    """A later edit of app.js that moves a drift's anchor fails that drift loudly, by its name, never skips it."""
    with pytest.raises(AssertionError, match="'gone'.* found 0 times"):
        _apply("controller", "no such text in the page", "x", "gone")
    with pytest.raises(AssertionError, match="'twice'.* found [0-9]{2,}|'twice'.* found [2-9]"):
        _apply("controller", "aloud.state", "x", "twice")
    with pytest.raises(AssertionError, match="'glue'.* found 0 times in today's glue"):
        _apply("glue", "no such text in the glue", "x", "glue")
    ctl, glue = _apply("controller", "speaking: 'Reading',", "speaking: 'Reading.',", "ok")
    assert ctl != today_controller() and glue == today_glue()


def test_token_off_review_changes_are_well_formed():
    """Tasks 6 and 8 declare a token session's off-Review behaviour here, fields and a sentence each (Task 6's are below the
    table). Every entry names a script of SCRIPTS, at least one field and a sentence; its step and fields are checked by the
    differential itself (a step on Review, a field that no longer differs, a step the script lacks: each fails there)."""
    assert TOKEN_OFF_REVIEW_CHANGES
    for (sc, label), v in TOKEN_OFF_REVIEW_CHANGES.items():
        assert sc in SCRIPTS and set(v) == {"fields", "why"} and v["fields"] and len(str(v["why"]).split()) >= 6, (sc, label)


@needs_node
def test_todays_glue_differs_from_8fb301cs_only_where_declared():
    """Statement for statement (a "whole" function's first line and body, a "lines" fragment's statements, each top-level
    statement), today's glue is 8fb301c's but for what GLUE_CHANGES declares; a declared entry that matches nothing fails.
    And every OUTSIDE_SINCE entry names a function today has and 8fb301c has not, with its reason."""
    src = _git_show()
    assert glue_problems(src, JS, GLUE_CHANGES) == []
    assert outside_since_problems(src, JS) == []


@needs_node
@pytest.mark.parametrize("name", ["G5 render's stop wrapped in a guard", "G6 a statement before wire's gate changes what it reads",
                                  "G7 renderReview leaves early before its line", "G8 the keydown listener leaves early for one key"])
def test_a_glue_drift_made_in_the_source_is_in_the_cut(name):
    """The glue drifts rewrite the cut; made in app.js itself, each statement they add (a guard, an early exit, a statement that
    writes what a taken one reads) is taken by the statement rule, so the differential runs it. At 8d36bb6 the line rule left
    G6's and G7's out (the run saw nothing) and G5's first statement (the run stopped on a ReferenceError)."""
    _, where, old, new, _ = next(d for d in DRIFTS if d[0] == name)
    assert JS.count(old) == 1
    glue = cut_outside(JS.replace(old, new))
    assert all(line.strip() in glue for line in new.split("\n")), name


@needs_node
def test_a_glue_change_must_be_declared_and_a_stale_declaration_fails():
    render = _fn("render")
    planted = JS.replace(render, render.replace("    if (ui.tab !== 'review') { if (aloudOn() && aloudMode() !== 'assist')", "    const keepVoice = ui.tab === 'today';\n    if (keepVoice) {} else if (ui.tab !== 'review') { if (aloudOn() && aloudMode() !== 'assist')", 1))
    assert planted != JS
    found = glue_problems(JS, planted, {})
    assert len(found) == 3 and all("render" in f and "not declared" in f for f in found), found      # the guard, the old statement gone, the new one
    plus = glue_statements(planted)["render"]
    declared = {("render", "+", t): "why" for t in plus if t not in glue_statements(JS)["render"]}
    declared.update({("render", "-", t): "why" for t in glue_statements(JS)["render"] if t not in plus})
    assert glue_problems(JS, planted, declared) == []
    assert any("stale" in f for f in glue_problems(JS, JS, declared))


@needs_node
def test_a_glue_change_with_no_reason_is_refused():
    """N-6: a GLUE_CHANGES entry says why; an empty, blank or missing reason fails whatever it matches (a real change, here
    one of Task 6's own, or nothing at all)."""
    src = _git_show()
    real = next(iter(GLUE_CHANGES))
    for why in ("", "   ", None):
        found = glue_problems(src, JS, {**GLUE_CHANGES, real: why})
        assert any("with no reason" in f and real[0] in f for f in found), why
    assert any("with no reason" in f for f in glue_problems(src, JS, {**GLUE_CHANGES, ("render", "+", "nothing"): ""}))
    assert glue_problems(src, JS, GLUE_CHANGES) == []


def test_a_listener_since_8fb301c_is_taken_out_once_and_goes_stale_loudly():
    """`aloud_frozen.LISTENERS_SINCE` (Task 6's second capture keydown): taken out of today's listeners once before they are
    compared; a third one is a difference, and a today that registers no second one makes the entry a problem."""
    old, new = _pair()
    for x in old["snaps"]:
        x["lis"] = ["aloud:click", "document:keydown"]
    for x in new["snaps"]:
        x["lis"] = ["aloud:click", "document:keydown", "document:keydown"]
    assert diff_traces(old, new, shape="switch_off") == []
    new["snaps"][1]["lis"] = ["aloud:click", "document:keydown", "document:keydown", "document:keydown"]
    assert any(": lis:" in d for d in diff_traces(old, new, shape="switch_off"))
    new["snaps"][1]["lis"] = ["aloud:click", "document:keydown"]
    assert any("stale LISTENERS_SINCE" in d for d in diff_traces(old, new, shape="switch_off"))
    assert set(aloud_frozen.LISTENERS_SINCE) == {"document:keydown"}


@needs_node
def test_an_outside_since_entry_must_be_new_and_present(monkeypatch):
    monkeypatch.setattr(aloud_frozen, "OUTSIDE_SINCE", {"render": ("lines", "why"), "noSuchFunction": ("whole", "why"), "pushOn": ("whole", "")})
    found = outside_since_problems(JS, JS)
    assert any("render: 8fb301c has it too" in f for f in found) and any("noSuchFunction: today's page has no such function" in f for f in found)
    assert any("pushOn: needs a kind" in f for f in found)


# ---------- the comparison itself, on hand-made traces ----------

def _snap(label, **kw):
    s = {"label": label, "aloud": {f"f{i}": 0 for i in range(70)}, "calls": [], "bars": [], "tab": "review", "page": None}
    s["aloud"].update({"state": "off", "session": None})
    t = dict(s)
    t["aloud"] = dict(s["aloud"], pageToken=None, mode="review", startOpts=None, **aloud_frozen.REST)
    for k, v in kw.items():
        t[k] = v
    return s, t


def _pair(n=3, **at_last):
    old, new = [], []
    for i in range(n):
        a, b = _snap(f"s{i}", **(at_last if i == n - 1 else {}))
        old.append(a)
        new.append(b)
    return {"snaps": old, "out": {}, "end": True}, {"snaps": new, "out": {}, "end": True}


def test_the_comparison_sees_one_value_in_equal_length_traces():
    old, new = _pair()
    assert diff_traces(old, new, shape="switch_off") == []
    new["snaps"][1]["aloud"]["f7"] = 1
    assert any("aloud.f7" in d for d in diff_traces(old, new, shape="switch_off"))
    old, new = _pair()
    new["snaps"][2]["calls"] = [{"path": "/api/aloud/say", "body": {"after_ms": 441}}]
    assert any("calls" in d for d in diff_traces(old, new, shape="switch_off"))


def test_the_comparison_sees_a_run_cut_short_and_a_run_that_failed():
    old, new = _pair(4)
    new["snaps"] = new["snaps"][:3]
    assert any("steps" in d for d in diff_traces(old, new, shape="switch_off"))
    old, new = _pair()
    del new["end"]
    assert any("did not run to its end" in d for d in diff_traces(old, new, shape="switch_off"))
    old, new = _pair()
    new["error"] = "TypeError: x"
    assert any("error" in d for d in diff_traces(old, new, shape="switch_off"))


def test_the_comparison_sees_the_bar_log_the_new_fields_and_the_start_body():
    old, new = _pair()
    new["snaps"][0]["bars"] = [["aloud st-speaking", False, "x"]]
    assert any(": bars:" in d for d in diff_traces(old, new, shape="switch_off"))
    old, new = _pair()
    new["snaps"][1]["aloud"]["pageToken"] = "pt-1"
    assert any("pageToken" in d for d in diff_traces(old, new, shape="switch_off"))
    old, new = _pair()
    del new["snaps"][1]["aloud"]["mode"]
    assert any("fields beyond" in d for d in diff_traces(old, new, shape="switch_off"))
    old, new = _pair()
    old["snaps"][0]["calls"] = [{"path": "/api/aloud/start", "body": {"device": "Chrome on Linux"}}]
    new["snaps"][0]["calls"] = [{"path": "/api/aloud/start", "body": {"device": "Chrome on Linux", "mode": "review"}}]
    assert diff_traces(old, new, shape="switch_off") == []
    new["snaps"][0]["calls"][0]["body"]["tab"] = "review"
    assert any("start body" in d for d in diff_traces(old, new, shape="switch_off"))


def _off_pair():
    """A pair whose last step is off Review on both sides, equal until a test changes it."""
    old, new = _pair(**{"tab": "today"})
    old["snaps"][2]["tab"] = "today"
    return old, new


def test_the_token_shape_off_review_allows_only_what_is_declared():
    old, new = _off_pair()
    new["snaps"][2]["aloud"]["f1"] = 9
    ok = {("x", "s2"): {"fields": ["aloud.f1"], "why": "declared"}}
    assert diff_traces(old, new, shape="token", script="x", allowed={}) != []
    assert diff_traces(old, new, shape="token", script="x", allowed=ok) == []
    assert diff_traces(old, new, shape="switch_off", script="x", allowed=ok) != []      # the token shape only


def test_a_declared_step_excuses_only_its_fields():
    old, new = _off_pair()
    new["snaps"][2]["aloud"]["f1"] = 9
    new["snaps"][2]["calls"] = [{"path": "/api/aloud/say", "body": {}}]
    found = diff_traces(old, new, shape="token", script="x", allowed={("x", "s2"): {"fields": ["aloud.f1"], "why": "declared"}})
    assert found and all(": calls:" in f for f in found)
    new["snaps"][2]["aloud"]["pageToken"] = "leaked"      # a new field's value is never excused
    found = diff_traces(old, new, shape="token", script="x", allowed={("x", "s2"): {"fields": ["aloud.f1", "calls", "aloud.pageToken"], "why": "declared"}})
    assert any("pageToken is" in f for f in found)


def test_a_stale_or_review_tab_declaration_fails():
    old, new = _off_pair()
    found = diff_traces(old, new, shape="token", script="x", allowed={("x", "s2"): {"fields": ["aloud.f1"], "why": "declared"}})
    assert any("stale" in f and "aloud.f1 no longer differs" in f for f in found)
    found = diff_traces(old, new, shape="token", script="x", allowed={("x", "no such step"): {"fields": ["aloud.f1"], "why": "x"}})
    assert any("has no step 'no such step'" in f for f in found)
    old, new = _pair()      # on the Review tab
    new["snaps"][2]["aloud"]["f1"] = 9
    found = diff_traces(old, new, shape="token", script="x", allowed={("x", "s2"): {"fields": ["aloud.f1"], "why": "declared"}})
    assert any("on the Review tab" in f for f in found) and any("aloud.f1" in f for f in found)
    old, new = _off_pair()
    new["snaps"][2]["aloud"]["f1"] = 9
    found = diff_traces(old, new, shape="token", script="x", allowed={("x", "s2"): {"fields": [], "why": "declared"}})
    assert any("names no field" in f for f in found)


@needs_node
def test_the_scripts_reach_every_function_a_live_session_runs():
    """Between them the seven scripts call every `aloud…` function of the frozen controller that a live session runs, recorded
    by wrapping each one; the rest are Settings' and Play's, named here."""
    reached = set()
    for script in SCRIPTS:
        for shape in SHAPES:
            reached |= set(batch(script)[f"frozen|{shape}"]["cover"])
    not_live = {"aloudDeviceHtml", "aloudFieldHtml", "aloudListenError", "aloudListenWhy", "aloudSentencesWhy",
                "aloudSettingsDrawn", "aloudSettingsError", "aloudSettingsWhy", "aloudVoices",      # Settings → Review
                "aloudSample", "aloudSampleFailed", "aloudSampleReady"}      # Settings' Play, which has no session
    every = set(functions_of(frozen_controller()))
    assert every - reached == not_live


# ---------- the page token, the helpers, the tab, on a real parse ----------

# Each function that names the page token, and how (Task 6 adds the last two by name):
# aloudOpen writes it from the start's answer and asks whether it is held to set the mode; aloudEnd lets it go; aloudAssistOk
# asks whether it is held; aloudHeard sends it with a heard report (POST /api/assistant/heard), only when held; aloudFocusPost
# sends it with an opened task (POST /api/assistant/focus), only when held (a page that does not hold the session sends none).
# Stage 3 (Task 5): aloudHeard also sends it with a card's heard report (POST /api/cards/{id}/heard, its own route), and
# aloudStepMove with a move of the stepped list (POST /api/assistant/walk/{id}/move), only from a session in Assist mode held here.
TOKEN_USERS = {"aloudOpen": {"write", "null-test"}, "aloudEnd": {"write"}, "aloudAssistOk": {"null-test"},
               "aloudHeard": {"null-test", "sent:/api/assistant/heard", "sent:/api/cards/{}/heard"},
               "aloudFocusPost": {"null-test", "sent:/api/assistant/focus"},
               # stage 3, Task 5: a move of the stepped list, from the bar or the earbuds, sends it so the line comes back here
               "aloudStepMove": {"sent:/api/assistant/walk/{}/move"},
               # stage 4, Task 5: an edited lookup question's own token is minted only for the page that holds the session
               # (POST /api/lookups/{id}/edit); the confirm that follows carries that row token, never the page token
               "aloudLookupSend": {"sent:/api/lookups/{}/edit"}}
DRAWN_READERS = {"aloudFrontKey", "aloudAnswer", "aloudClaudeEnd", "aloudPassKey", "aloudReadFront"}
# The functions that read `ui.tab` / `ui.page`, each exactly those two: aloudSurface (where the bar is drawn) and, since Task 6,
# aloudWhere (where the page is, for Talk's start, the follow and aloudOnReview, which every other function asks).
TAB_READERS = {"aloudSurface", "aloudWhere"}


# Functions allowed a computed member of `aloud` whose key is not a plain string literal (`aloud[k]`), each with its reason: none.
COMPUTED_ALOUD_OK: dict[str, str] = {}


def _token_problems(src: str) -> list:
    p = parse_page(src)
    out = [("a computed member of aloud", c) for c in p["computed"] if c["fn"] not in COMPUTED_ALOUD_OK]
    for fn, s in p["fns"].items():
        for t in s["token"]:
            if fn not in TOKEN_USERS or t["how"] not in TOKEN_USERS[fn]:
                out.append((fn, t))
        if s["aloud_bare"]:
            out.append((fn, "aloud named bare (an alias)", s["aloud_bare"]))
    for t in p["token"]:
        if t["fn"] is None and not (t["kind"] == "Property" and "aloud" in p["tops"][t["top"]]["names"]):
            out.append(("outside the controller", t))
        if t["fn"] is not None and t["kind"] != "MemberExpression":
            out.append((t["fn"], "pageToken not as aloud.pageToken", t))
    missing = set(TOKEN_USERS) - {fn for fn, s in p["fns"].items() if s["token"]}
    if missing:
        out.append(("the allowlist names a function that does not use it", sorted(missing)))
    return out


def _tab_problems(src: str) -> list:
    out = []
    for fn, s in parse_page(src)["fns"].items():
        reads = {u["what"] for u in s["ui"]}
        if fn in TAB_READERS:
            if reads != {"tab", "page"}:
                out.append((fn, sorted(reads)))
        elif reads & {"tab", "page", "<bare>", "[computed]"}:
            out.append((fn, "reads ui", sorted(reads)))
        rp = {u["what"] for u in s["rp"]}
        if rp & {"<bare>", "[computed]"} or ("drawn" in rp and fn not in DRAWN_READERS):
            out.append((fn, "reads rp", sorted(rp)))
    return out


@needs_node
def test_the_page_token_lives_only_in_memory():
    """On a real parse: `pageToken` is used only as `aloud.pageToken`, only in the functions TOKEN_USERS names and only as they
    say (written, compared with null; from Task 6 sent as `page_token` in the body of POST /api/assistant/focus or heard);
    `aloud` is never aliased; outside the controller only its declaration names it. `page_token` is read in aloudOpen only."""
    assert _token_problems(JS) == []
    assert {n for n in functions_of(today_controller()) if "page_token" in _fn(n)} == {"aloudOpen", "aloudHeard", "aloudFocusPost", "aloudStepMove",
                                                                               "aloudLookupSend"}      # stage 4, Task 5 (TOKEN_USERS)
    assert re.search(r"\n  const aloud = \{.*, pageToken: null, mode: 'review', startOpts: null, focus: null, .*\};", JS)


@needs_node
@pytest.mark.parametrize("plant", [
    ("aloudOpen", "aloud.mode = 'review';\n", "aloud.mode = 'review'; try { localStorage.setItem('x', aloud.pageToken); } catch (_) {}\n"),
    ("aloudOpen", "aloud.mode = 'review';\n", "aloud.mode = 'review'; document.body.dataset.t = aloud.pageToken;\n"),
    ("aloudOpen", "aloud.mode = 'review';\n", "aloud.mode = 'review'; try { history.replaceState({ t: aloud.pageToken }, ''); } catch (_) {}\n"),
    ("aloudOpen", "aloud.mode = 'review';\n", "aloud.mode = 'review'; const pt = aloud.pageToken; try { history.replaceState({ t: pt }, ''); } catch (_) {}\n"),
    ("aloudOpen", "aloud.mode = 'review';\n", "aloud.mode = 'review'; const st = aloud; void st;\n"),
    ("aloudBar", "  function aloudBar() {\n", "  function aloudBar() {\n    if (aloud.pageToken) toast('x');\n"),
    ("aloudSend", "const s = aloud.session; if (!s) return null;", "const s = aloud.session; if (!s) return null; body = Object.assign({}, body, { page_token: aloud.pageToken });"),
    ("aloudOpen", "aloud.mode = 'review';\n", "aloud.mode = 'review'; try { localStorage.setItem('x', aloud['page' + 'Token']); } catch (_) {}\n"),
    ("aloudOpen", "aloud.mode = 'review';\n", "aloud.mode = 'review'; try { localStorage.setItem('x', aloud[`pageToken`]); } catch (_) {}\n"),
    ("render", "  function render() {\n", "  function render() {\n    const k = 'pageTok' + 'en'; void aloud[k];\n"),
])
def test_the_token_scan_sees_every_plant(plant):
    fn, old, new = plant
    body = _fn(fn)
    assert body.count(old) >= 1, plant
    planted = JS.replace(body, body.replace(old, new, 1))
    assert planted != JS and _token_problems(planted) != []


@needs_node
@pytest.mark.parametrize("dodge", [
    "if (ui.tab == 'review' && ui.page == null) {}", "if (ui['tab'] === 'review') {}", "const u = ui; if (u.tab) {}",
    "if (ui.page === null && ui.tab === \"review\") {}", "if (ui.tab === 'review') {}", "if (!ui.page) {}",
    "const f = rp.drawn; void f;", "void rp['drawn'];", "const r = rp; void r;",
])
def test_the_tab_scan_sees_every_dodge(dodge):
    body = _fn("aloudBar")
    planted = JS.replace(body, body.replace("  function aloudBar() {\n", "  function aloudBar() {\n    " + dodge + "\n", 1))
    assert _tab_problems(JS) == [] and _tab_problems(planted) != []


@needs_node
def test_no_aloud_function_reads_the_tab_or_a_front_by_itself():
    """On a real parse: only aloudSurface reads `ui.tab` / `ui.page` (no other `aloud…` function names them, in any spelling,
    nor `ui` bare, nor a computed member); `rp.drawn` is read only by aloudFrontKey (a say's front) and the five functions that
    read the item drawn (DRAWN_READERS), never aliased; the three that send a front call aloudFrontKey; the six that ask
    where the bar is call aloudSurface."""
    assert _tab_problems(JS) == []
    for n in ("aloudSend", "aloudSpeechStart", "aloudThink"):
        assert "aloudFrontKey()" in _fn(n), n
    for n in ("aloudBar", "aloudMediaAction", "aloudRedraw", "aloudPassOf", "aloudTurnFailed", "aloudReread"):
        assert "aloudSurface()" in _fn(n), n


@needs_node
def test_the_four_helpers_answer_todays_tests():
    body = r"""
const res = [];
for (const tab of ['review', 'today', 'timeline', 'search']) for (const page of [null, 5]) {
  ui.tab = tab; ui.page = page;
  for (const d of ['t:4', 's:2', 'checkpoint:t:9', null]) { rp.drawn = d; res.push([tab, page, d, aloudSurface() === (ui.tab === 'review' && ui.page === null), aloudFrontKey() === rp.drawn]); }
}
out.res = res; out.mode = aloudMode(); out.ok = aloudAssistOk();
ui.tab = 'review'; ui.page = null; rp.view = item('t:1'); rp.drawn = 't:1'; aloud.info = { ready: true, listen: false };
answer = (path, body) => path === '/api/aloud/start' ? { session: { id: 7, device: 'Chrome on Linux' }, took_over: null, voice: 'af', page_token: 'pt-1' } : path === '/api/aloud/speak' ? { key: body.key, clips: CLIPS } : {};
await aloudStart(); await settle();
out.held = { ok: aloudAssistOk(), mode: aloudMode(), surface: aloudSurface(), front: aloudFrontKey(), opts: aloud.startOpts, token: aloud.pageToken };
await aloudStop('stopped'); await settle();
out.ended = { ok: aloudAssistOk(), token: aloud.pageToken, mode: aloudMode(), opts: aloud.startOpts };
answer = (path, body) => path === '/api/aloud/start' ? { session: { id: 8, device: 'Chrome on Linux' }, took_over: null, voice: 'af', page_token: null } : path === '/api/aloud/speak' ? { key: body.key, clips: CLIPS } : {};
await aloudStart(); await settle(); out.off = { ok: aloudAssistOk(), token: aloud.pageToken };
await aloudStop('stopped');
answer = (path, body) => path === '/api/aloud/start' ? { session: { id: 9, device: 'Chrome on Linux' }, took_over: null, voice: 'af' } : path === '/api/aloud/speak' ? { key: body.key, clips: CLIPS } : {};
await aloudStart(); await settle(); out.absent = { ok: aloudAssistOk(), token: aloud.pageToken };
aloudLost({ id: 3, device: 'iPhone' }); out.lost = { ok: aloudAssistOk(), token: aloud.pageToken, opts: aloud.startOpts };
answer = (path, body) => path === '/api/aloud/start' ? { session: { id: 10 }, page_token: 'pt-2' } : path === '/api/aloud/speak' ? (() => { const e = new Error(400); e.status = 400; e.detail = 'off'; throw e; })() : {};
await aloudStart(); await settle(); out.failed = { ok: aloudAssistOk(), token: aloud.pageToken, state: aloud.state };
answer = () => { const e = new Error(500); e.status = 500; throw e; };
await aloudStart(); await settle(); out.noStart = { ok: aloudAssistOk(), token: aloud.pageToken, opts: aloud.startOpts };
let give; answer = (path, body) => path === '/api/aloud/start' ? new Promise(res => { give = res; }) : {};
const late = aloudStart(); await settle(); await aloudStop('stopped');
give({ session: { id: 11 }, page_token: 'pt-3' }); await late; await settle();
out.givenUp = { ok: aloudAssistOk(), token: aloud.pageToken, state: aloud.state, stopped: calls.filter(c => c.path === '/api/aloud/stop').slice(-1)[0].body };
out.bodies = calls.filter(c => c.path === '/api/aloud/start').map(c => c.body);
"""
    t = trace(today_controller(), body, base=BASE)
    assert t.get("end"), t.get("error")
    o = t["out"]
    assert len(o["res"]) == 32 and all(r[3] and r[4] for r in o["res"]), [r for r in o["res"] if not (r[3] and r[4])]
    assert o["mode"] == "review" and o["ok"] is False
    assert o["held"] == {"ok": True, "mode": "review", "surface": True, "front": "t:1", "opts": {"mode": "review"}, "token": "pt-1"}
    assert o["ended"] == {"ok": False, "token": None, "mode": "review", "opts": None}
    assert o["off"] == {"ok": False, "token": None} and o["absent"] == {"ok": False, "token": None}
    assert o["lost"] == {"ok": False, "token": None, "opts": None}
    assert o["failed"] == {"ok": False, "token": None, "state": "off"}      # a speak refused with 400 ends the session
    assert o["noStart"] == {"ok": False, "token": None, "opts": None}
    assert o["givenUp"] == {"ok": False, "token": None, "state": "off", "stopped": {"session_id": 11, "why": "stopped"}}
    assert o["bodies"] == [{"device": "Chrome on Linux", "mode": "review"}] * 6


# ---------- Assist mode on the Review tab (Ruling 1) ----------

# The server's real answers (factotum/api.py `_say_out` with `_with` and `_tag_reply`; factotum/aloud/core.py): the say that
# switches a Review-tab session to Assist mode is matched as a view ask and still carries Review's View as its pass, with the
# mode, the walk and the focus (its token what a say must name next), and its clips are the list page said, each tagged
# {row, list} as `_tag_reply` writes them; a line said after it under the Review item's key is dropped as "moved" before
# anything matches (core._moved: a Review item's key arriving in Assist mode is said in turns.SAID["moved"]'s words), and in
# Assist mode carries no pass (`pass: null`) and the tray.
ASSIST_ANSWER = r"""
const FOCUS = { walk_id: 40, kind: 'list', key: 't:5', task_id: 5, token: '40.3', how: 'list', heard: false, n: 1, pending: false };
const LIST_TAG = { walk_id: 40, keys_said: ['t:5', 't:6'], next_start: 2, token: '40.3' };
const ASSIST_SAY = body => ({ turn: { seq: body.seq, how: 'matched', what: 'overdue', heard: "what's overdue" },
  reply: [{ id: 'v1', part: 'reply', text: 'Two are overdue.', row: 1, list: LIST_TAG }, { id: 'v2', part: 'reply', text: 'The first is the report.', row: 1, list: LIST_TAG }],
  question: null, reread: false, pause: false, stop: false, applied: null, tray: { rev: 0, entries: [] }, pass: viewNow(), claude: null,
  mode: 'assist', walk: { id: 40, kind: 'list', n: 2, at: 1 }, focus: FOCUS, revs: { strip: 'd', walk: 'e', focus: 'f', cards: 1 } });
const MOVED_SAY = body => ({ turn: { seq: body.seq, how: 'dropped', what: 'moved', heard: body.text || null },
  reply: [{ id: 'm' + body.seq, part: 'reply', text: 'That item moved before I took your answer; nothing was staged.' }],
  question: null, reread: false, pause: false, stop: false, applied: null, tray: { rev: 0, entries: [] }, pass: null, claude: null,
  mode: 'assist', walk: { id: 40, kind: 'list', n: 2, at: 1 }, focus: FOCUS, revs: { strip: 'd', walk: 'e', focus: 'f', cards: 1 } });
"""


@needs_node
def test_an_assist_mode_answer_on_the_review_tab_breaks_nothing():
    """With the assistant on, the server may answer a Review-tab ask with a list and switch the session to Assist mode (Ruling
    1), in the shape it really sends (`pass: null`, the tray, the focus with its token). The reply is said, the bar keeps
    working, nothing throws, and since Task 6 the page's one write to the assistant's routes is the heard report of the list page
    it played to its end (its token and its keys, with the page token: aloudHeard); since Task 7 the stack reads the walk and
    the strip (GET, no body) when the switching answer's revisions are new."""
    body = ASSIST_ANSWER + r"""
await listening('t:1'); snap('listening');
sayAnswer = ASSIST_SAY;
await utter(); snap('assist answer'); await ends(2); await tail(); snap('said, listening');
sayAnswer = MOVED_SAY; await utter(); await ends(1); await tail(); snap('a later say, dropped');
await tapBar('pause'); snap('paused');
await tapBar('stop'); snap('stopped');
"""
    t = trace(today_controller(), body, shape="token", base=BASE)
    assert t.get("end"), t.get("error")
    s = {x["label"]: x for x in t["snaps"]}
    assert s["assist answer"]["plays"] == ["blob:v1"] and s["said, listening"]["plays"] == ["blob:v2"]
    assert s["said, listening"]["aloud"]["state"] == "listening" and "Listening" in s["said, listening"]["barHtml"]
    assert s["paused"]["aloud"]["state"] == "paused" and "Resume" in s["paused"]["barHtml"]
    assert s["stopped"]["aloud"]["state"] == "off" and s["stopped"]["calls"][-1]["path"] == "/api/aloud/stop"
    assistant = [c for x in t["snaps"] for c in x["calls"] if c["path"].startswith("/api/assistant/")]
    assert assistant == [{"path": "/api/assistant/walk", "body": None, "signal": False}, {"path": "/api/assistant/strip", "body": None, "signal": False},
                         {"path": "/api/assistant/heard", "body": {"session_id": 7, "page_token": "pt-1", "token": "40.3", "keys": ["t:5", "t:6"]}, "signal": False}]
    rest = json.loads(json.dumps(t))      # the token in its field and in that one body, nowhere else
    for x in rest["snaps"]:
        x["aloud"].pop("pageToken", None)
        x["calls"] = [c for c in x["calls"] if c["path"] != "/api/assistant/heard"]
    assert "pt-1" not in json.dumps(rest["snaps"])


@needs_node
def test_after_a_switch_to_assist_mode_the_next_say_names_the_focus_token():
    """I-1, fixed in Task 6 (it was a strict xfail): after the say the server answered in Assist mode with a focus, the next say
    names that focus's token as its front (the server drops an item key in Assist mode as 'moved' before matching anything,
    "back to review" included). Everything before that one assertion is checked with pytest.fail, so a harness or stub fault
    is a plain failure."""
    body = ASSIST_ANSWER + r"""
await listening('t:1');
sayAnswer = ASSIST_SAY; await utter(); await ends(2); await tail();
sayAnswer = MOVED_SAY; await utter(); await calm();
const said = calls.filter(c => c.path === '/api/aloud/say');
out.n = said.length; out.first = said[0] && said[0].body.front; out.front = said[said.length - 1] && said[said.length - 1].body.front;
out.plays = audio.plays.slice(-3);
"""
    t = trace(today_controller(), body, shape="token", base=BASE)
    if not t.get("end"):
        pytest.fail(f"the run did not end: {t.get('error')}")
    o = t["out"]
    if not (o["n"] == 2 and o["first"] == "t:1" and o["plays"][:2] == ["blob:v1", "blob:v2"]):
        pytest.fail(f"the set-up is not as the server answers: {o}")
    assert o["front"] == "40.3", "the next say's front is the focus token the server answered"


# ---------- the round trip (today's page only: 8fb301c's cannot leave Review mode) ----------

# "back to review" as the server answers it in Assist mode (factotum/aloud/assist.py `_mode`): the row's mode is review again, the
# item in front is to be read again (`reread`), and the answer carries Review's View as its pass and no focus.
BACK_ANSWER = r"""
const BACK_SAY = body => ({ turn: { seq: body.seq, how: 'matched', what: 'review', heard: body.text || 'back to review' },
  reply: [{ id: 'rb' + body.seq, part: 'reply', text: 'Back to Review.' }], question: null, reread: true, pause: false, stop: false, applied: null,
  tray: { rev: 0, entries: [] }, pass: viewNow(), claude: null, mode: 'review', walk: null, focus: null, revs: { strip: 'g', walk: 'h', focus: 'i', cards: 0 } });
const KEEP_SAY = body => ({ turn: { seq: body.seq, how: 'matched', what: 'keep', heard: 'keep' }, reply: [{ id: 'kp' + body.seq, part: 'reply', text: 'Kept.' }],
  question: null, reread: false, pause: false, stop: false, applied: null, tray: { rev: 1, entries: [] }, pass: item('t:2'), claude: null, mode: 'review', walk: null, focus: null, revs: SHAPED_REVS });
"""


@needs_node
def test_a_review_aloud_session_goes_to_assist_mode_and_back_by_typed_words():
    """I-1's round trip on today's page, through its own glue in the token shape: "what's overdue" typed in Review aloud on the
    Review tab is answered with a list and Assist mode (the list's clips played, its heard report sent, the focus line drawn),
    the next line names the focus token, "back to review" takes the session back (Review's item read again), and Keep then
    works as in Review aloud."""
    body = ASSIST_ANSWER + BACK_ANSWER + r"""
await listening('t:1'); snap('listening');
sayAnswer = ASSIST_SAY;
await tapBar('type'); typeIn("what's overdue"); enter(); await calm(); snap('typed: what is overdue');
out.assist = { mode: aloudMode(), focus: aloud.focus && aloud.focus.token, plays: audio.plays.slice(-1) };
await ends(2); await tail(); snap('the list said');
out.list = { state: aloud.state, bar: aloudBarHtml(), heard: calls.filter(c => c.path === '/api/assistant/heard').map(c => c.body) };
const s0 = calls.filter(c => c.path === '/api/aloud/speak').length;
rp.view = item('t:3'); aloudFront('t:3'); await calm(); out.reviewItemInAssist = calls.filter(c => c.path === '/api/aloud/speak').length - s0; rp.view = item('t:1');
sayAnswer = BACK_SAY; typeIn('back to review'); enter(); await calm(); snap('back to review');
out.backFront = calls.filter(c => c.path === '/api/aloud/say').slice(-1)[0].body.front;
out.back = { mode: aloudMode(), focus: aloud.focus, bar: aloudBarHtml() };
await ends(1); await calm(); snap('its reply said'); out.read = calls.filter(c => c.path === '/api/aloud/speak').slice(-1)[0].body;
await ends(3); await tail(); snap('the item read again');
sayAnswer = KEEP_SAY; typedBox.blur(); fire('aloud-type', 'blur', {}); await tapBar('type'); await tail();
await utter(); await calm(); snap('keep');
out.keepFront = calls.filter(c => c.path === '/api/aloud/say').slice(-1)[0].body.front;
await ends(1); await calm(); out.next = calls.filter(c => c.path === '/api/aloud/speak').slice(-1)[0].body;
await tapBar('stop'); snap('stopped');
"""
    t = trace(today_controller(), body, shape="token", base=BASE)
    assert t.get("end"), t.get("error")
    o = t["out"]
    assert o["assist"] == {"mode": "assist", "focus": "40.3", "plays": ["blob:v1"]}
    assert o["list"]["state"] == "listening" and 'class="afocus unsaid"' in o["list"]["bar"] and "▸ 1" in o["list"]["bar"]
    assert o["list"]["heard"] == [{"session_id": 7, "page_token": "pt-1", "token": "40.3", "keys": ["t:5", "t:6"]}]
    assert o["reviewItemInAssist"] == 0
    assert o["backFront"] == "40.3" and o["back"]["mode"] == "review" and o["back"]["focus"] is None and "afocus" not in o["back"]["bar"]
    assert o["read"] == {"session_id": 7, "key": "t:1"}
    assert o["keepFront"] == "t:1" and o["next"] == {"session_id": 7, "key": "t:2"}
    says = [c["body"] for x in t["snaps"] for c in x["calls"] if c["path"] == "/api/aloud/say"]
    assert [b.get("front") for b in says] == ["t:1", "40.3", "t:1"]


# ---------- the server half ----------

def test_the_server_says_the_said_script_with_mode_review_as_recorded(tmp_path, cfg, monkeypatch):
    """Review aloud's recorded script (tests/review_said.py, unedited) run with the start the new page sends,
    {"device": "Desk", "mode": "review"}: every step equals the recording but for the start's own label, which names its body,
    and the message's `mode`, a key the recording predates (`MESSAGE_NEW`), which is "review" on every Claude turn."""
    from review_said import load_said, said_script, same_said
    steps, _ = said_script(tmp_path, cfg, monkeypatch, start={"device": "Desk", "mode": "review"})
    want = load_said()
    assert len(steps) == want["steps"] == len(want["lines"])
    relabelled = []
    for s in steps:
        s = dict(s)
        m = re.fullmatch(r"start (\{.*\})", s.get("call") or "")
        if m:
            body = json.loads(m.group(1))
            assert body.get("mode") == "review", s["call"]
            body.pop("mode")
            s["call"] = f"start {json.dumps(body, sort_keys=True)}"
        relabelled.append(s)
    assert sum(1 for s in steps if (s.get("call") or "").startswith("start ")) == 5
    assert same_said(relabelled, want["lines"]) == []
    modes = {(s.get("message") or {}).get("mode") for s in steps if s.get("message")}
    assert modes == {"review"}
