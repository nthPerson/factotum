"""Review aloud on the Review tab is what it was at 8fb301c (the assistant, stage 2B, Task 5; plan Review Focus 1 and 5).

The page's controller as deployed at 8fb301c is frozen in `tests/js/aloud_8fb301c.js` (`tests/aloud_frozen.py`). Seven scripts
drive a whole Review aloud session against `tests/test_aloud_page.py`'s stubs (imported, never edited) once with the frozen
controller and once with today's, under two server shapes (the assistant switched off: the start answers `page_token: null`;
on: a token, and every say and final reply carries the keys a stage-2 server adds), and everything the page did is compared
after every step. The one difference allowed is the start's `mode`, which must be exactly `review`. With the assistant off the
page is held everywhere; with it on, on the Review tab only (a session holding a token may live off Review from Task 6 on,
a told change). Beside them: the frozen file checked
against git, the page token kept only in memory, the four helpers answering exactly today's tests, no `aloud…` function
testing the tab by itself, and the server half: Review aloud's recorded script said the same with a start that names its mode."""
import json
import re
import shutil
import subprocess

import pytest

from aloud_frozen import FROZEN_ALOUD, FROZEN_COMMIT, FROZEN_SOURCE, NODE, cut_controller, frozen_controller, functions_of, trace
from test_aloud_page import ASKED, CLAUDE, DEFER, DRAWS, JS, LISTEN, NOISE_SAY, REAL_START, REVIEW_KEYS, _controller, _fn, _review_keys

needs_node = pytest.mark.skipif(NODE is None, reason="node is not installed")

# ---------- the frozen controller ----------


def test_the_frozen_controller_is_8fb301cs():
    """tests/js/aloud_8fb301c.js is `cut_controller` of 8fb301c's app.js and nothing else; its header is comments only, naming
    8fb301c and "never edit"."""
    git = shutil.which("git")
    if git is None:
        pytest.skip("git is not installed, so the frozen controller cannot be checked against 8fb301c")
    got = subprocess.run([git, "show", f"{FROZEN_COMMIT}:{FROZEN_SOURCE}"], capture_output=True, text=True, cwd=FROZEN_ALOUD.parent)
    if got.returncode != 0:
        pytest.skip(f"commit {FROZEN_COMMIT} is not in this checkout, so the frozen controller cannot be checked against it")
    src = got.stdout
    assert frozen_controller() == cut_controller(src)
    assert functions_of(frozen_controller()) == sorted(set(re.findall(r"^  (?:async )?function (aloud\w*)\(", src, re.M)))
    head = FROZEN_ALOUD.read_text(encoding="utf-8").split("\n\n", 1)[0]
    assert head and all(line.startswith("// ") for line in head.splitlines())
    assert "8fb301c" in head and "never edit" in head.lower()


def test_cut_controller_is_the_harness_rule():
    """`cut_controller` cuts exactly what tests/test_aloud_page.py's `_controller` cuts, on today's app.js."""
    assert cut_controller(JS) == _controller()


# ---------- the differential ----------

# The stubbed server and the helpers the scripts use: test_aloud_page.py's blocks as they are, the shape laid over every
# answer (`shaped`), and the bar's buttons as index.html's click listener maps them (app.js, the `#aloud` listener).
BASE = DEFER + LISTEN + DRAWS + CLAUDE + ASKED + NOISE_SAY + REAL_START + REVIEW_KEYS + r"""
const SHAPED_REVS = { strip: 'a', walk: 'b', focus: 'c', cards: 0 };
const shapeOf = (path, x) => {
  if (!x || typeof x !== 'object') return x;
  if (path === '/api/aloud/start' && x.session) return Object.assign({ took_over: null, voice: 'af_heart' }, x, { page_token: SHAPE === 'token' ? 'pt-1' : null });
  if (SHAPE !== 'token') return x;
  if (path === '/api/aloud/say' && x.turn) return Object.assign({ mode: 'review', walk: null, focus: null, revs: SHAPED_REVS }, x);
  if (path.startsWith('/api/aloud/reply') && x.done) return Object.assign({ mode: 'review', focus: null, walk: null, revs: SHAPED_REVS }, x);
  return x;
};
const shaped = f => (path, body) => { const r = f(path, body); return r && typeof r.then === 'function' ? r.then(x => shapeOf(path, x)) : shapeOf(path, r); };
// What CLAUDE's `answer` routes: a reply poll to `replyAnswer`, the rest to LISTEN's `routes`. A script that answers one route
// otherwise falls back to it.
const serve = (path, body) => path.startsWith('/api/aloud/reply') ? replyAnswer(path) : routes(path, body);
answer = shaped(serve);
const tapBar = k => {
  if (k === 'start') return aloudStart();
  if (k === 'pause') return aloudPause('pause');
  if (k === 'resume') return aloudResume();
  if (k === 'again') return aloudReadFront();
  if (k === 'stop') { const p = aloudStop('stopped'); aloudRedraw(); return p; }
  if (k === 'dismiss') { aloud.lost = ''; aloudBar(); return; }
  if (k === 'mic') return aloudMicPress();
  if (k === 'type') return aloudType();
  if (k === 'yes' || k === 'no') return aloudAnswerTap(k === 'yes');
};
const ends = async n => { for (let i = 0; i < n; i++) { audio.onended(); await settle(); } };
const tail = () => sleep(ALOUD_EAR.echoTailMs + 40);
// Settled, and a timer of 0 ms run too: node runs setImmediate and a 0 ms timeout in either order, so a step ends after both.
const calm = async () => { await settle(); await sleep(5); await settle(); };
const fail = (status, extra) => () => { const e = new Error(String(status)); e.status = status; Object.assign(e, extra || {}); throw e; };
const replyNext = async r => { await settle(); const p = pending['/api/aloud/reply'] || []; if (p.length) p[p.length - 1](r); await settle(); };      // the one poll outstanding: the newest
// Off Review (another tab, a task page) only where the page must be 8fb301c's everywhere: with the assistant off. A session
// holding a page token may live off Review from Task 6 on, so the token shape holds the Review tab only.
const offTab = async () => {
  if (SHAPE !== 'switch_off') return;
  ui.tab = 'today'; aloudBar(); snap('on Today'); aloudRedraw(); snap('redraw on Today');
  ui.tab = 'review'; ui.page = 5; aloudBar(); snap('under a task page'); aloudRedraw(); snap('redraw under a task page');
  ui.page = null; aloudBar(); snap('back on Review'); aloudRedraw(); snap('redraw on Review');
};
"""

SCRIPTS = {
    # The start, the item read clip by clip, listening, a spoken answer that moves on, Read again, a press, other tabs, Pause,
    # Resume that opens a new session on the server, the typed box, Stop, and Start again.
    "whole_session": r"""
aloud.info = { ready: true, listen: true }; rp.view = item('t:1'); rp.drawn = 't:1';
snap('before'); out.startHtml0 = aloudStartHtml();
sayAnswer = moved();
const p0 = tapBar('start'); snap('start tapped'); await p0; await calm(); snap('started');
for (let i = 0; i < 3; i++) { audio.onended(); await calm(); snap('clip ended ' + i); }
await tail(); snap('listening');
vads[vads.length - 1].pending = new Float32Array([0.1, -0.1]); vadOpts.onSpeechStart(); snap('speech starts'); for (let i = 0; i < 30; i++) aloudFrame({ isSpeech: i < 6 ? 0.9 : 0.05 }); await calm(); snap('frames: a short answer ends');
await calm(); snap('said: moved on');
for (let i = 0; i < 4; i++) { audio.onended(); await calm(); snap('next clip ended ' + i); }
await tail(); snap('listening again');
tapBar('again'); await calm(); snap('read again');
audio.onended(); await calm(); snap('one clip of it');
aloudPress({ type: 'pointerdown', target: optEl('keep') }); await calm(); snap('a press cuts it');
rp.view = item('t:3'); rp.drawn = 't:3'; aloudFront('t:3'); await calm(); snap('t:3 in front');
aloudPress({ type: 'pointerdown', target: node(['.card', '.review .card']) }); snap('a scroll');
aloudPress({ type: 'keydown', key: 'k', target: node(['body']) }); await calm(); snap('a Review key');
await tail(); snap('listening on t:3');
vadOpts.onSpeechStart(); vadOpts.onVADMisfire(); await calm(); snap('a misfire');
await offTab();
tapBar('mic'); await calm(); snap('Listen ends nothing under way');
tapBar('pause'); await calm(); snap('paused');
const r0 = tapBar('resume'); snap('resume tapped'); await r0; await calm(); snap('resumed: a new session');
await ends(3); await tail(); snap('listening after resume');
tapBar('type'); snap('typed row open'); aloudTypeFocus(); snap('box focused'); aloudTypeInput(); aloudTypeBlur(); await calm(); snap('box let go');
tapBar('type'); snap('typed row closed');
aloudHidden(true); await calm(); snap('hidden');
document.hidden = false;
const r1 = tapBar('resume'); await r1; await calm(); snap('resumed after hidden');
await ends(3); await tail(); snap('listening after hidden');
await tapBar('stop'); await calm(); snap('stopped'); out.startHtml1 = aloudStartHtml();
const p1 = tapBar('start'); await p1; await calm(); snap('started again');
await ends(3); await tail(); snap('listening in the second session');
rp.view = { id: 1, state: 'end', cursor_key: 'end', current: null, ahead: null }; rp.drawn = 'end'; aloudFront('end'); await calm(); snap('the end read');
await ends(1); await calm(); snap('the end said'); aloudFront('end'); await calm(); snap('the end again: said once');
rp.finished = { why: 'applied' }; rp.view = null; rp.drawn = 'finished'; aloudFront('finished'); await calm(); snap('finished by an Apply');
await ends(1); await calm(); snap('everything applied: stopped');
await aloudStop('left'); await calm(); snap('left Review');
""",
    # A question asked by voice, answered by a tap; asked again and answered by voice; one cut by a card press; "Which day?";
    # a tap that does not reach Factotum puts its question back; with no microphone, Yes and No still answer.
    "question_and_tap": r"""
await listening('t:1'); snap('listening');
sayAnswer = turnWith({ question: asked });
await utter(); snap('asked: its clip'); audio.onended(); await calm(); snap('asking');
sayAnswer = body => ({ turn: { seq: body.seq, how: 'answered', what: 'no', heard: null }, reply: [], question: null, reread: false, pause: false, stop: false, applied: null, tray: null, pass: undefined });
tapBar('yes'); snap('yes tapped'); tapBar('yes'); snap('a second tap sends nothing'); await calm(); snap('answered');
await tail(); snap('listening again');
sayAnswer = turnWith({ question: Object.assign({}, asked, { seq: 4 }) });
await utter(); await ends(1); snap('asked again');
sayAnswer = body => ({ turn: { seq: body.seq, how: 'answered', what: 'yes', heard: 'yes' }, reply: [{ id: 'y' + body.seq, part: 'reply', text: 'Done.' }], question: null, reread: false, pause: false, stop: false, applied: null, tray: { rev: 3, entries: [] }, pass: item('t:2') });
await tail(); await utter(); snap('yes by voice'); await ends(4); await tail(); snap('the next item read');
sayAnswer = turnWith({ question: Object.assign({}, asked, { seq: 6 }) });
await utter(); snap('asked while reading');
aloudPress({ type: 'pointerdown', target: optEl('keep') }); await calm(); snap('a counted press lets it go');
await tail();
sayAnswer = turnWith({ question: { seq: 7, ask: 'Which day?', kind: 'day' }, reply: [{ id: 'd1', part: 'reply', text: 'Which day?' }] });
await utter(); await ends(1); snap('which day');
tapBar('yes'); await calm(); snap('no yes for a day');
sayAnswer = body => ({ turn: { seq: body.seq, how: 'matched', what: 'later', heard: 'friday' }, reply: [{ id: 'f' + body.seq, part: 'reply', text: 'Later, until Friday.' }], question: null, reread: false, pause: false, stop: false, applied: null, tray: null, pass: undefined });
await tail(); await utter(); await ends(1); snap('a day said');
sayAnswer = turnWith({ question: Object.assign({}, asked, { seq: 8 }) });
await tail(); await utter(); await ends(1); snap('asked a fourth time');
sayAnswer = fail(500);
tapBar('no'); await settle(); await calm(); snap('a tap that did not reach: put back');
sayAnswer = fail(422, { detail: 'That question has gone.' });
tapBar('no'); await calm(); snap('a refused tap');
await aloudStop('stopped'); await calm(); snap('stopped');
aloud.info = { ready: true, listen: false }; rp.view = item('t:1'); rp.drawn = 't:1';
sayAnswer = turnWith({ question: Object.assign({}, asked, { seq: 9 }) });
await aloudStart(); await settle(); await ends(3); snap('no microphone: waiting');
draft.aloudType = 'apply'; await aloudTypedSend(); await calm(); snap('typed apply: asked');
sayAnswer = body => ({ turn: { seq: body.seq, how: 'answered', what: 'no' }, reply: [], question: null, reread: false, pause: false, stop: false, applied: null, tray: null, pass: undefined });
tapBar('no'); await calm(); snap('no while it is read');
await aloudStop('stopped'); await calm(); snap('end');
""",
    # The typed box: opened, focused, a refusal, a failure, a line that matches, an Apply by Enter that ends the pass, Escape,
    # a line held while paused, the 25 s bound.
    "typed_line": r"""
await listening('t:1'); snap('listening');
out.open = [aloudTypedOpen()];
tapBar('type'); snap('typed row'); out.open.push(aloudTypedOpen()); aloudTypeFocus(); await calm(); snap('focused: your turn');
await utter(); snap('heard while the box has focus: nothing sent');
typedBox.value = draft.aloudType = '  later fri ';
sayAnswer = fail(503, { detail: 'The listening model did not answer.' });
await aloudTypeKey({ key: 'Enter', preventDefault() {}, isComposing: false }); await calm(); snap('503');
sayAnswer = fail(400, { detail: 'Listening is off.' });
answer = shaped((path, body) => path === '/api/aloud' ? { ready: true, listen: true } : serve(path, body));
await aloudTypedSend(); await calm(); snap('400');
sayAnswer = body => { const e = new Error('Failed to fetch'); e.network = true; throw e; };
await aloudTypedSend(); await calm(); snap('no network');
await aloudTypeKey({ key: 'Enter', preventDefault() {}, isComposing: true }); snap('composing: nothing');
sayAnswer = body => ({ turn: { seq: body.seq, how: 'matched', what: 'later', heard: 'later fri' }, reply: [{ id: 'k' + body.seq, part: 'reply', text: 'Later, on Friday.' }], question: null, reread: false, pause: false, stop: false, applied: null, tray: { rev: 4, entries: [{ key: '1' }] }, pass: undefined });
await aloudTypedSend(); await calm(); snap('matched'); await ends(1); snap('its reply said');
sayAnswer = body => ({ turn: { seq: body.seq, how: 'not_understood', what: null, heard: 'zebra' }, reply: [{ id: 'n' + body.seq, part: 'reply', text: 'I heard zebra.' }], question: null, reread: false, pause: false, stop: false, applied: null, tray: null, pass: undefined });
rp.view = item('t:5');      // the View's cursor ran ahead of the item drawn (a box had the focus): a say names the drawn one
typedBox.value = draft.aloudType = 'zebra'; await aloudTypedSend(); await settle(); await ends(1); snap('not understood');
clipFails = { zz6: { status: 503, detail: 'The reading voice did not make this sentence.' } };
sayAnswer = body => ({ turn: { seq: body.seq, how: 'matched', what: 'keep', heard: 'keep' }, reply: [{ id: 'zz' + body.seq, part: 'reply', text: 'Kept.' }], question: null, reread: false, pause: false, stop: false, applied: null, tray: null, pass: undefined });
typedBox.value = draft.aloudType = 'keep'; await aloudTypedSend(); await calm(); snap('a reply clip that failed'); out.open.push(aloudTypedOpen());
sayAnswer = body => ({ turn: { seq: body.seq, how: 'answered', what: 'apply' }, reply: [{ id: null, part: 'reply', text: 'Applied three.' }, { id: null, part: 'reply', text: 'Nothing left.' }], question: null, reread: false, pause: false, stop: false, applied: { batch_id: 77 }, tray: { rev: 5, entries: [] }, pass: null });
typedBox.value = draft.aloudType = 'apply'; await aloudTypeKey({ key: 'Enter', preventDefault() {}, isComposing: false }); await calm(); snap('applied by Enter');
aloudTypeKey({ key: 'Escape', stopPropagation() {} }); aloudTypeBlur(); await calm(); snap('Escape'); out.open.push(aloudTypedOpen());
tapBar('pause'); typedBox.value = draft.aloudType = 'done'; await aloudTypedSend(); snap('paused: the line waits');
answer = shaped((path, body) => path === '/api/aloud' ? { ready: true, listen: true, live: { id: 7 } } : serve(path, body));
await tapBar('resume'); await settle(); await ends(3); await tail(); snap('resumed');
ALOUD_EAR.sayTimeoutMs = 60;
answer = shaped((path, body) => path === '/api/aloud/say' ? later(path) : serve(path, body));
const sent = aloudTypedSend(); await sleep(150); snap('the bound passed');
pending['/api/aloud/say'][0]({ turn: { seq: 99, how: 'matched' }, reply: [], question: null }); await sent; await calm(); snap('its late answer');
await aloudStop('stopped'); await calm(); snap('end');
""",
    # A sentence handed to Claude: thinking, sentences arriving, the tool's name, the final with its tray, pass and question;
    # an uncounted press lets the next one go (and the say after carries `released`); a passed reply; a failed poll; a reply
    # that moved the front; a counted press; a pause while thinking.
    "claude_reply": r"""
await listening('t:1'); snap('listening');
sayAnswer = handed;
await utter(); snap('thinking');
await replyNext(R({ sentences: [S('r1', 'Her mail says Friday.'), S('r2', 'She asks for the slides.')] })); snap('two sentences');
audio.onended(); await calm(); snap('one said');
audio.onended(); await calm(); snap('both said');
await replyNext(R({ status: 'Searching mail' })); snap('a tool at work');
await replyNext(R({ done: true, tray: { rev: 5, entries: [] }, pass: item('t:1'), question: { seq: 3, ask: 'Keep it?' } })); snap('the final');
await tail(); snap('asking after the reply');
sayAnswer = handed;
draft.aloudType = 'what did she say'; typedBox.value = draft.aloudType; await aloudTypedSend(); snap('a typed sentence');
await replyNext(R({ sentences: [S('r3', 'Three.'), S('r4', 'Four.')] })); snap('speaking');
await offTab();
aloudPress({ type: 'pointerdown', target: node(['button']) }); await calm(); snap('an uncounted press lets it go');
await tail(); sayAnswer = noise; await utter(); snap('the next say carries released');
await tail(); sayAnswer = handed; await utter(); snap('thinking again');
await replyNext(R({ passed: true })); snap('passed elsewhere');
await tail(); await utter(); snap('thinking a third time');
replyAnswer = path => { const e = new Error(500); e.status = 500; throw e; };
await replyNext(R({ sentences: [S('r5', 'Five.')] })); await calm(); snap('the next poll fails');
await ends(1); await tail(); snap('after the failure');
replyAnswer = path => later('/api/aloud/reply');
sayAnswer = handed; await utter(); snap('thinking a fourth time');
await replyNext(R({ sentences: [S('r6', 'Moved it.')], done: true, tray: { rev: 6, entries: [] }, pass: item('t:2') })); snap('a final that moved the front');
await ends(1); await calm(); snap('the new front read');
await ends(3); await tail(); snap('listening on t:2');
sayAnswer = handed; await utter(); await replyNext(R({ sentences: [S('r7', 'Seven.'), S('r8', 'Eight.')] })); snap('speaking again');
aloudPress({ type: 'pointerdown', target: optEl('next') }); await calm(); snap('a counted press lets it go');
rp.view = item('t:3'); rp.drawn = 't:3'; aloudFront('t:3'); await calm(); snap('the press brought t:3');
await ends(3); await tail(); sayAnswer = handed; await utter(); snap('thinking a sixth time');
tapBar('pause'); await calm(); snap('paused while thinking');
await aloudStop('stopped'); await calm(); snap('end');
""",
    # The quiet pause said aloud, the watchdog of a clip that stops, a hidden page, a lost microphone, the minute that lets
    # the microphone go, Resume asking for it inside the tap.
    "idle_pause": r"""
audioEvents = true; ALOUD_EAR.stallMs = 120;
aloud.info = { ready: true, listen: true }; rp.view = item('t:1'); rp.drawn = 't:1';
await aloudStart(); await calm(); snap('started');
for (let i = 0; i < 3; i++) { clipEnd(); await calm(); snap('clip ended ' + i); }
await tail(); snap('listening');
aloudPause('idle'); await calm(); snap('idle: paused, said'); clipEnd(); await calm(); snap('the pause said');
answer = shaped((path, body) => path === '/api/aloud' ? { ready: true, listen: true, live: { id: 7 } } : serve(path, body));
await tapBar('resume'); await calm(); snap('resumed');
await sleep(300); snap('the clip stood still: stalled');
await tapBar('resume'); await calm(); snap('resumed after the stall');
audio.paused = true; audio.onpause(); await calm(); snap('a pause the page did not cause');
await tapBar('resume'); await calm(); snap('resumed again');
for (let i = 0; i < 4; i++) { await sleep(40); advance(); } snap('the clock moves');
for (let i = 0; i < 3; i++) { clipEnd(); await settle(); } await tail(); snap('listening again');
document.hidden = true; aloudHidden(true); await calm(); snap('hidden');
document.hidden = false; await tapBar('resume'); await settle(); await ends(3); await tail(); snap('back');
const t = tracks[tracks.length - 1]; t.readyState = 'ended'; t.onended(); await calm(); snap('the microphone lost');
const g0 = gumCalls; const rp1 = tapBar('resume'); out.askedInTap = gumCalls - g0; await rp1; await calm(); snap('resume asks again');
await ends(3); await tail(); snap('listening with the new microphone');
ALOUD_EAR.hiddenCloseMs = 100;
tapBar('pause'); await calm(); snap('paused'); await sleep(200); snap('the minute: the microphone let go');
await tapBar('resume'); await settle(); await ends(3); await tail(); snap('resumed with the microphone asked again');
await aloudStop('stopped'); await calm(); snap('end');
""",
    # Another device takes the session over (a say's, a speak's and a said's 409), Close, Start again; a start that fails; Stop
    # while starting and the late answer stopped; the server ended it meanwhile and Resume opens a new one; the page closed.
    "takeover_409": r"""
await listening('t:1'); snap('listening');
sayAnswer = body => { const e = new Error(409); e.status = 409; e.body = { detail: 'not live', why: 'taken_over', live: { id: 9, device: 'iPhone' } }; throw e; };
await utter(); await calm(); snap('a say: taken over');
tapBar('dismiss'); snap('closed');
sayAnswer = noise;
await tapBar('start'); await calm(); snap('started again');
answer = shaped((path, body) => { if (path === '/api/aloud/speak') { const e = new Error(409); e.status = 409; e.body = { detail: 'not live', why: 'restart', live: null }; throw e; } return serve(path, body); });
rp.view = item('t:2'); rp.drawn = 't:2'; aloudFront('t:2'); await calm(); snap('a speak: restarted');
answer = shaped(serve);
await tapBar('start'); await calm(); snap('started a third time');
answer = shaped((path, body) => { if (path === '/api/aloud/said') { const e = new Error(409); e.status = 409; e.body = { detail: 'not live', why: 'taken_over', live: { id: 11, device: 'iPad' } }; throw e; } return serve(path, body); });
await ends(2); await calm(); snap('a said: taken over');
answer = shaped((path, body) => { if (path === '/api/aloud/start') { const e = new Error(500); e.status = 500; e.detail = 'database is locked'; throw e; } return path === '/api/aloud' ? { ready: true, listen: true } : serve(path, body); });
await tapBar('start'); await calm(); snap('a start that failed');
answer = shaped((path, body) => path === '/api/aloud/start' ? later(path) : serve(path, body));
const s1 = tapBar('start'); snap('starting'); await tapBar('stop'); snap('stopped while starting');
pending['/api/aloud/start'][0](SESSION); await s1; await calm(); snap('the late answer stopped');
answer = shaped(serve);
await tapBar('start'); await settle(); await ends(3); await tail(); snap('listening again');
tapBar('pause'); await calm(); snap('paused');
answer = shaped((path, body) => path === '/api/aloud' ? { ready: true, listen: true, live: null } : serve(path, body));
await tapBar('resume'); await calm(); snap('the server had ended it: a new session');
answer = shaped((path, body) => path === '/api/aloud' ? { ready: true, listen: true, live: { id: 12, device: 'iPhone' } } : serve(path, body));
tapBar('pause'); await settle(); await tapBar('resume'); await calm(); snap('another device had it: taken over by the tap');
answer = shaped(serve);
await ends(3); await tail();
sayAnswer = handed; await utter(); snap('thinking');
replyAnswer = path => { const e = new Error(409); e.status = 409; e.body = { detail: 'not live', why: 'taken_over', live: { id: 13, device: 'Desk' } }; throw e; };
await replyNext(R({ sentences: [S('r1', 'One.')] })); await calm(); snap('a poll: taken over');
replyAnswer = path => later('/api/aloud/reply');
gumFail = Object.assign(new Error('no'), { name: 'NotAllowedError' });
sayAnswer = noise; await tapBar('start'); await calm(); snap('started a last time: the microphone refused');
await ends(3); await calm(); snap('read, then waiting');
await aloudStop('closed'); await calm(); snap('the page closed');
""",
    # Earbud mode with the session type: the media keys while listening, speaking, on Review's ] key, Previous, a Claude
    # reply, off Review and under a task page, paused, a key on a hidden page, the end; then the switches let go.
    "earbud_media_keys": r"""
lsStore['factotum.aloud.earbud'] = '1'; lsStore['factotum.aloud.sessiontype'] = '1';
const h = navigator.mediaSession.handlers;
await listening('t:1'); snap('listening');
h.pause(); h.play(); await calm(); snap('keys while listening');
rp.view = item('t:2'); rp.drawn = 't:2'; aloudSpeak('t:2'); await calm(); snap('speaking');
h.pause(); await calm(); snap('pause cuts it'); await tail(); snap('listening after the cut');
""" + _review_keys() + r"""
aloud.question = { seq: 1, ask: 'Keep it?' };
h.nexttrack(); await calm(); snap('next: Review ]');
await ends(3); await tail(); snap('the next item read');
ui.sheet = 'new'; h.nexttrack(); h.previoustrack(); await settle(); ui.sheet = null; snap('the sheet open: nothing');
reviewKeys = null; rp.view = item('t:2'); rp.drawn = 't:2';
aloudSpeak('t:2'); await settle(); h.nexttrack(); await calm(); snap('next while speaking'); await tail();
h.previoustrack(); await calm(); snap('previous reads again');
aloud.claude = { seq: 5, front: 't:2', done: false }; aloud.turn = 5; aloud.state = 'speaking';
h.pause(); await calm(); snap('a reply let go by a key'); await tail();
aloudSpeak('t:2'); await settle();
if (SHAPE === 'switch_off') {      // the media keys off Review: the token shape holds the Review tab only (offTab)
  ui.tab = 'search'; h.pause(); h.nexttrack(); h.previoustrack(); await calm(); snap('off Review: nothing');
  ui.tab = 'review'; ui.page = 5; h.pause(); h.nexttrack(); await calm(); snap('under a task page: nothing'); ui.page = null;
}
document.hidden = true; h.pause(); await calm(); snap('hidden: nothing'); document.hidden = false;
aloudPause('pause'); await calm(); snap('paused');
answer = shaped((path, body) => path === '/api/aloud' ? { ready: true, listen: true, live: { id: 7 } } : serve(path, body));
h.play(); await calm(); snap('play resumes');
await ends(3); await tail(); snap('listening after the key');
rp.view = item('t:2'); rp.drawn = 't:2'; aloudSpeak('t:2'); await calm(); snap('speaking: the microphone let go');
gumFail = Object.assign(new Error('no'), { name: 'NotAllowedError' });
await ends(3); await tail(); await calm(); snap('the reopen refused: paused');
gumFail = null; const g1 = gumCalls; const rr = tapBar('resume'); out.reasked = gumCalls - g1; await rr; await calm(); snap('resume asks in the tap');
await ends(3); await tail(); await calm(); snap('listening again');
const stale = h.pause, staleNext = h.nexttrack;
aloudDeviceSet('session', false); snap('session type switched off');
aloudDeviceSet('earbud', false); snap('earbud switched off');
await aloudStop('stopped'); await calm(); snap('stopped');
stale(); staleNext(); await calm(); snap('stale handlers');
""",
}

SHAPES = ("switch_off", "token")


def _program(shape: str, script: str) -> str:
    return f"const SHAPE = {json.dumps(shape)};\n" + BASE + script


def _runs(script: str, shape: str):
    old = trace(frozen_controller(), _program(shape, SCRIPTS[script]))
    new = trace(_controller(), _program(shape, SCRIPTS[script]))
    return old, new


def _starts(t: dict) -> list:
    return [c["body"] for s in t["snaps"] for c in s["calls"] if c["path"] == "/api/aloud/start"]


def _without_mode(t: dict) -> dict:
    """The trace with the `mode` of every start's body set aside (the one difference allowed)."""
    t = json.loads(json.dumps(t))
    for s in t["snaps"]:
        for c in s["calls"]:
            if c["path"] == "/api/aloud/start" and isinstance(c["body"], dict):
                c["body"].pop("mode", None)
    return t


def _first_difference(old: dict, new: dict) -> str:
    for i, (a, b) in enumerate(zip(old["snaps"], new["snaps"])):
        if a != b:
            keys = [k for k in a if a.get(k) != b.get(k)]
            return f"after step {i} {a['label']!r}: " + "; ".join(f"{k}: 8fb301c {json.dumps(a.get(k))[:400]} now {json.dumps(b.get(k))[:400]}" for k in keys)
    return f"{len(old['snaps'])} steps at 8fb301c, {len(new['snaps'])} now"


@needs_node
@pytest.mark.parametrize("shape", SHAPES)
@pytest.mark.parametrize("script", list(SCRIPTS))
def test_a_review_aloud_session_is_8fb301cs_but_for_the_starts_mode(script, shape):
    old, new = _runs(script, shape)
    assert old["snaps"] and len(old["snaps"]) == len(new["snaps"])
    starts = _starts(new)
    assert starts and all(b == {"device": "Chrome on Linux", "mode": "review"} for b in starts), starts
    assert all(b == {"device": "Chrome on Linux"} for b in _starts(old))
    a, b = _without_mode(old), _without_mode(new)
    assert a["snaps"] == b["snaps"], _first_difference(a, b)
    assert a["out"] == b["out"]
    for t in (old, new):
        assert not [c for s in t["snaps"] for c in s["calls"] if c["path"].startswith("/api/assistant/")]
    # The page token went nowhere: no call, fetch, storage, bar, toast or console line holds it.
    assert "pt-1" not in json.dumps(new["snaps"])


@needs_node
def test_the_scripts_reach_every_function_a_live_session_runs():
    """Between them the seven scripts call every `aloud…` function of the frozen controller that a live session on the Review
    tab runs (recorded by wrapping each one, not guessed). The rest are Settings', the start button's and the microphone
    permission line's, each drawn or run with no session, and are named here."""
    reached = set()
    for script in SCRIPTS:
        for shape in SHAPES:
            reached |= set(trace(frozen_controller(), _program(shape, SCRIPTS[script]))["cover"])
    not_live = {"aloudDeniedHtml", "aloudDeniedText",      # the refused-microphone line beside the start button: drawn with no session
                "aloudDeviceHtml", "aloudFieldHtml", "aloudListenError", "aloudListenWhy", "aloudSentencesWhy",
                "aloudSettingsDrawn", "aloudSettingsError", "aloudSettingsWhy", "aloudVoices",      # Settings → Review
                "aloudSample", "aloudSampleFailed", "aloudSampleReady", "aloudSampleStop"}      # Settings' Play, which has no session
    every = set(functions_of(frozen_controller()))
    assert every - reached == not_live


# ---------- the page token, the helpers, the tab ----------

def _aloud_functions(src: str) -> dict:
    """Every top-level `aloud…` function of today's app.js, cut as the page tests cut it."""
    assert src is JS
    return {n: _fn(n) for n in sorted(set(re.findall(r"\n  (?:async )?function (aloud\w*)\(", src)))}


def test_the_page_token_lives_only_in_memory():
    """`pageToken` appears on the one `const aloud` line and in aloudOpen (kept from the start's answer), aloudEnd (cleared),
    aloudAssistOk (read), and, from Task 6, aloudHeard / aloudFocusPost (sent to the two routes that take it); never beside
    storage, an address, the console, a toast, the DOM or a `data-` attribute. `page_token` is read in aloudOpen only."""
    allowed = {"aloudOpen", "aloudEnd", "aloudAssistOk", "aloudHeard", "aloudFocusPost"}
    fns = _aloud_functions(JS)
    holders = {n for n, body in fns.items() if "pageToken" in body}
    assert {"aloudOpen", "aloudEnd", "aloudAssistOk"} <= holders <= allowed, holders
    lines = [line for line in JS.splitlines() if "pageToken" in line and not line.lstrip().startswith("//")]      # code, not comments
    outside = [line for line in lines if not line.startswith("  const aloud = {") and not any(line in fns[n] for n in holders)]
    assert outside == []
    bad = re.compile(r"localStorage|sessionStorage|setAddress|history|console|toast|dataset|data-|innerHTML|textContent|URL|location")
    assert [line for line in lines if bad.search(line)] == []
    assert {n for n, body in fns.items() if "page_token" in body} == {"aloudOpen"}
    assert re.search(r"\n  const aloud = \{.*, pageToken: null, mode: 'review', startOpts: null \};", JS)


@needs_node
def test_the_four_helpers_answer_todays_tests():
    from test_aloud_page import STUBS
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
// A start given up (Stop inside its round trip): its late answer's token is never this page's.
let give; answer = (path, body) => path === '/api/aloud/start' ? new Promise(res => { give = res; }) : {};
const late = aloudStart(); await settle(); await aloudStop('stopped');
give({ session: { id: 11 }, page_token: 'pt-3' }); await late; await settle();
out.givenUp = { ok: aloudAssistOk(), token: aloud.pageToken, state: aloud.state, stopped: calls.filter(c => c.path === '/api/aloud/stop').slice(-1)[0].body };
out.bodies = calls.filter(c => c.path === '/api/aloud/start').map(c => c.body);
"""
    t = trace(_controller(), body, stubs=STUBS)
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


def test_no_aloud_function_tests_the_tab_by_itself():
    """Only aloudSurface asks whether the bar is drawn here (Review, no task page), and only aloudFrontKey names `rp.drawn` as
    a say's front: Tasks 6 to 9 change what each answers in Assist mode in one place."""
    fns = _aloud_functions(JS)
    tab = re.compile(r"ui\.tab\s*[!=]==\s*'review'\s*(?:&&|\|\|)\s*ui\.page\s*[!=]==\s*null")
    assert [n for n, body in fns.items() if tab.search(body)] == ["aloudSurface"]
    assert "return ui.tab === 'review' && ui.page === null;" in fns["aloudSurface"]
    front = re.compile(r"[Ff]ront\w*\s*(?::|=(?!=))[^;,]*rp\.drawn")
    assert [n for n, body in fns.items() if front.search(body)] == []
    assert "return rp.drawn;" in fns["aloudFrontKey"]
    for n in ("aloudSend", "aloudSpeechStart", "aloudThink"):
        assert "aloudFrontKey()" in fns[n] and "rp.drawn" not in fns[n], n
    for n in ("aloudBar", "aloudMediaAction", "aloudRedraw", "aloudPassOf", "aloudTurnFailed", "aloudReread"):
        assert "aloudSurface()" in fns[n], n
    # The test's own patterns: the literal as it stood at 8fb301c, and its negation in aloudMediaAction, are both found.
    assert tab.search("if (ui.tab === 'review' && ui.page === null && !typingNow())") and tab.search("ui.tab !== 'review' || ui.page !== null")
    assert front.search("const front = String(body.front || rp.drawn || 'none')") and front.search("aloud.uttFront = String(rp.drawn || 'none')")
    assert not front.search("if (p && front !== rp.drawn && aloud.then === 'listen')")


@needs_node
def test_an_assist_mode_answer_on_the_review_tab_breaks_nothing():
    """With the assistant on, the server may answer a Review-tab ask with a list and switch the session to Assist mode (Ruling
    1). This commit's page draws nothing for it: the reply is still said, the bar keeps working, nothing throws."""
    body = r"""
await listening('t:1'); snap('listening');
sayAnswer = body => ({ turn: { seq: body.seq, how: 'assist', what: 'view', heard: "what's overdue" }, reply: [{ id: 'v1', part: 'reply', text: 'Two are overdue.' }, { id: 'v2', part: 'reply', text: 'The first is the report.' }],
  question: null, reread: false, pause: false, stop: false, applied: null, tray: null, pass: undefined,
  mode: 'assist', walk: { id: 40, kind: 'list', cursor: 0, rows: [{ id: 5, name: '<b>x</b>' }] }, focus: { task_id: 5, token: 'f-1', name: '<i>y</i>' }, revs: { strip: 'd', walk: 'e', focus: 'f', cards: 1 } });
await utter(); snap('assist answer'); await ends(2); await tail(); snap('said, listening');
sayAnswer = noise; await utter(); await tail(); snap('a later say');
tapBar('pause'); await calm(); snap('paused');
await aloudStop('stopped'); await calm(); snap('stopped');
"""
    t = trace(_controller(), _program("token", body))
    s = {x["label"]: x for x in t["snaps"]}
    assert s["assist answer"]["plays"] == ["blob:v1"] and s["said, listening"]["plays"] == ["blob:v2"]
    assert s["said, listening"]["aloud"]["state"] == "listening" and "Listening" in s["said, listening"]["barHtml"]
    assert s["paused"]["aloud"]["state"] == "paused" and "Resume" in s["paused"]["barHtml"]
    assert s["stopped"]["aloud"]["state"] == "off" and s["stopped"]["calls"][-1]["path"] == "/api/aloud/stop"
    assert "<b>" not in json.dumps([x["drawn"] for x in t["snaps"]]) and "pt-1" not in json.dumps(t["snaps"])
    assert not [c for x in t["snaps"] for c in x["calls"] if c["path"].startswith("/api/assistant/")]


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
