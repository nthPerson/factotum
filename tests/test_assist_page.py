"""The assistant, stage 2B, Task 6: Assist mode in the voice's bar (plan Task 6; design §5.3, §5.4, §5.10). Talk starts a session
from a task tab, the focus line says what a spoken change would act on and stays dimmed until its line was heard here, only the
page holding the session reports what was heard (after the line's last clip ended, or a press the server counts cut it), opening
a task brings it into focus, a second device draws the remote bar, Review aloud and "back to review" switch the modes, keys and
earbuds act off Review, and a session holding no page token keeps 8fb301c's behaviour.

The controller is cut out of factotum/web/app.js and run in node with `tests/test_aloud_page.py`'s stubs (imported, never edited)
and `ASSIST_STUBS` here: the header's Talk slot, #panel's rows, the sign-in screen, `ui.open`, `go`, `openTask`, `jumpTo`,
`byId`, `PHONE`, the timers recorded, and the assistant's routes answered by script."""
import json
import re
import subprocess

import pytest

from test_aloud_page import CLAUDE, DEFER, DRAWS, HTML, JS, LISTEN, NODE, STUBS, _controller, _fn

# Every timer the page sets is recorded (its delay and its callback); `fireTimers()` runs every one still pending once, as a
# clock run on by minutes would. Declared before the controller, so the controller's setTimeout is this one.
TIMERS = r"""
const timerLog = [], pendingTimers = new Map(); let timerSeq = 0;
const setTimeout = (f, ms, ...a) => { const id = ++timerSeq; timerLog.push(Number(ms) || 0); pendingTimers.set(id, () => f(...a));
  globalThis.setTimeout(() => { if (pendingTimers.delete(id)) f(...a); }, Number(ms) || 0); return id; };
const clearTimeout = id => { pendingTimers.delete(id); };
const fireTimers = () => { const fs = [...pendingTimers.values()]; pendingTimers.clear(); fs.forEach(f => f()); };
"""

ASSIST_STUBS = r"""
// The page around the controller that Assist mode reaches: the header's Talk slot, #panel's rows, the sign-in screen.
const talkEl = { innerHTML: '', onclick: null };
const signedEl2 = { hidden: true };
const rowEls = [];
const mkRow = id => { const cls = new Set(['row']); return { dataset: { id: String(id) }, cls, classList: { add: c => cls.add(c), remove: c => cls.delete(c), contains: c => cls.has(c) } }; };
const gidA = document.getElementById;
document.getElementById = id => id === 'aloud-talk' ? talkEl : id === 'signedout' ? signedEl2 : gidA(id);
document.querySelectorAll = sel => { if (sel === '#panel .row.infocus') return rowEls.filter(r => r.cls.has('infocus'));
  const m = /^#panel \.row\[data-id="(\d+)"\]$/.exec(sel); return m ? rowEls.filter(r => r.dataset.id === m[1]) : []; };
// ui.open, the sheet, and the page's functions the controller calls in Assist mode, recorded.
ui.open = new Set(); ui.sheet = null;
const goes = [], opened = [], jumps = [];
const go = tab => { goes.push(tab); ui.tab = tab; ui.page = null; render(); };
const openTask = id => { opened.push(id); };
const jumpTo = (id, expand) => { jumps.push([id, !!expand]); return 'row'; };
const TASKS = { 5: { id: 5, name: 'Renew the parking permit' }, 6: { id: 6, name: 'Call the plumber' } };
const byId = id => TASKS[id];
let phoneOn = false; const PHONE = () => phoneOn;
const FOLLOW_MS = 3000;
"""

# The assistant's routes, answered by script (each `let`, so a test changes one), over LISTEN's routes.
ROUTES = r"""
const FOCUS5 = { walk_id: 50, kind: 'one', key: 't:5', task_id: 5, token: '50.1', how: 'opened', heard: false, n: 1, pending: false };
const FOCUS6 = { walk_id: 51, kind: 'one', key: 't:6', task_id: 6, token: '51.1', how: 'opened', heard: false, n: 1, pending: false };
const fclips = (tok, text) => [{ id: 'f' + tok.replace('.', '_'), part: 'reply', text: text || 'Renew the parking permit, due Friday.', focus: tok }];
const INFO_A = { enabled: true, ready: true, why: null, error: null, voice: 'af', live: { id: 7 }, listen: true, listen_why: null, assist: true, assist_why: null };
let startAnswer = body => Object.assign({ session: { id: 7, device: 'Chrome on Linux' }, took_over: null, voice: 'af', page_token: 'pt-1' },
  body.task_id ? { status: 'ok', into: null, focus: body.task_id === 6 ? FOCUS6 : FOCUS5, clips: fclips(body.task_id === 6 ? '51.1' : '50.1') } : {});
let focusAnswer = body => ({ status: 'ok', focus: body.task_id === 6 ? FOCUS6 : FOCUS5, clips: fclips(body.task_id === 6 ? '51.1' : '50.1', 'Task ' + body.task_id + '.') });
let heardAnswer = body => ({ heard: true, focus: true, keys: body.keys || [], why: null });
let reviewAnswer = body => ({ mode: 'review', key: 't:9', clips: [{ id: 'r9a', part: 'say', text: 'One.' }, { id: 'r9b', part: 'say', text: 'Two.' }] });
let nowAnswer = () => ({ live: null, revs: null, claude: null, focus: null });
let focusSpeak = body => ({ say: 'focus', focus: aloud.focus, clips: aloud.focus ? fclips(aloud.focus.token, 'Again.') : [] });
const assistSay = extra => body => Object.assign({ turn: { seq: body.seq, how: 'matched', what: 'x', heard: 'x' }, reply: [], question: null, reread: false,
  pause: false, stop: false, applied: null, tray: { rev: 1, entries: [] }, pass: null, claude: null, mode: 'assist', walk: null, focus: aloud.focus, revs: { strip: 'a', walk: 'b', focus: 'c', cards: 0 } }, extra || {});
answer = (path, body) => path === '/api/aloud/start' ? startAnswer(body) : path === '/api/assistant/focus' ? focusAnswer(body)
  : path === '/api/assistant/heard' ? heardAnswer(body) : path === '/api/assistant/review' ? reviewAnswer(body) : path === '/api/assistant/now' ? nowAnswer()
  : path === '/api/aloud/speak' && body.say === 'focus' ? focusSpeak(body) : path === '/api/aloud' ? INFO_A : routes(path, body);
const post = p => calls.filter(c => c.path === p).map(c => c.body);
const heards = () => post('/api/assistant/heard');
const blobs = () => audio.plays.filter(p => String(p).startsWith('blob:'));
// Talk on a tab (Today unless named), with what is open there.
async function talk(opts) {
  opts = opts || {};
  aloud.info = Object.assign({}, INFO_A);
  ui.tab = opts.tab || 'today'; ui.page = opts.page == null ? null : opts.page; ui.open = new Set(opts.open || []);
  await aloudTalk(); await settle();
}
const ends = async n => { for (let i = 0; i < n; i++) { audio.onended(); await settle(); } };
"""

# Review aloud on the Review tab, started as today's page starts it (a page token: the assistant on), or with none.
REVIEW_START = r"""
async function reviewAloud(token) {
  startAnswer = body => ({ session: { id: 7, device: 'Chrome on Linux' }, took_over: null, voice: 'af', page_token: token === false ? null : 'pt-1' });
  await listening('t:1');
}
"""


def _run(body):
    if NODE is None:
        pytest.skip("node is not installed")
    prelude = DEFER + LISTEN + DRAWS + CLAUDE + ROUTES + REVIEW_START
    script = (STUBS + TIMERS + ASSIST_STUBS + _controller() + "\n(async () => {\nconst out = {};\n" + prelude + body
              + "\nconsole.log(JSON.stringify(out));\n})().then(() => process.exit(0), e => { console.error(e && e.stack || e); process.exit(1); });\n")
    got = subprocess.run([NODE, "-"], input=script, capture_output=True, text=True, timeout=60)
    assert got.returncode == 0, got.stderr[-3000:]
    return json.loads(got.stdout.strip().splitlines()[-1])


def test_talk_starts_assist_mode_with_the_tab_and_the_open_task():
    r = _run(r"""
aloud.info = Object.assign({}, INFO_A); ui.tab = 'today';
const g0 = gumCalls, p0 = audio.plays.length, pending0 = aloudTalk(); out.sync = { gum: gumCalls - g0, unlocked: audio.plays.slice(p0) };
await pending0; await settle(); await aloudStop('stopped');
await talk(); out.plain = post('/api/aloud/start').slice(-1)[0]; out.mode = aloudMode(); await aloudStop('stopped');
await talk({ page: 5 }); out.page = post('/api/aloud/start').slice(-1)[0]; await aloudStop('stopped');
await talk({ open: [6] }); out.one = post('/api/aloud/start').slice(-1)[0]; await aloudStop('stopped');
await talk({ open: [5, 6], tab: 'timeline' }); out.two = post('/api/aloud/start').slice(-1)[0]; await aloudStop('stopped');
""")
    assert r["sync"]["gum"] == 1 and len(r["sync"]["unlocked"]) == 1      # inside the tap: the microphone asked, the audio unlocked
    assert r["plain"] == {"device": "Chrome on Linux", "mode": "assist", "tab": "today"} and r["mode"] == "assist"
    assert r["page"] == {"device": "Chrome on Linux", "mode": "assist", "tab": "today", "task_id": 5}
    assert r["one"] == {"device": "Chrome on Linux", "mode": "assist", "tab": "today", "task_id": 6}
    assert r["two"] == {"device": "Chrome on Linux", "mode": "assist", "tab": "timeline"}
    talk, start = _fn("aloudTalk"), _fn("aloudStart")
    assert "await" not in talk and "aloudStart(opts)" in talk      # the tap reaches aloudStart with nothing awaited first
    assert start.index("aloudUnlock()") < start.index("await") and start.index("aloudMicAsk()") < start.index("await")


def test_talk_with_nothing_open_says_nothing_and_listens():
    r = _run(r"""
await talk();
out.speaks = speaks().length; out.blobs = blobs(); out.state = aloud.state; out.focus = aloud.focus; out.bar = aloudBarHtml(); out.mic = aloud.mic;
""")
    assert r["speaks"] == 0 and r["blobs"] == [] and r["focus"] is None
    assert r["state"] == "listening" and r["mic"] == "open" and "Listening" in r["bar"] and "afocus" not in r["bar"]


def test_talk_is_drawn_only_where_the_design_puts_it():
    r = _run(r"""
aloud.info = Object.assign({}, INFO_A);
out.tabs = {};
for (const t of ['today', 'timeline', 'projects', 'search', 'review', 'chat', 'stats', 'log', 'settings']) { ui.tab = t; out.tabs[t] = aloudTalkHtml(); }
ui.tab = 'today'; aloudBar(); out.drawn = talkEl.innerHTML; out.wired = typeof talkEl.onclick;
aloud.info = Object.assign({}, INFO_A, { assist: false }); out.off = aloudTalkHtml();
aloud.info = Object.assign({}, INFO_A, { ready: false }); out.notReady = aloudTalkHtml();
await talk(); out.live = aloudTalkHtml(); aloudBar(); out.liveDrawn = talkEl.innerHTML;
""")
    for t in ("today", "timeline", "projects", "search", "review", "stats"):      # stats since task stats 1v (Task 5)
        assert 'data-aloud="talk"' in r["tabs"][t] and ">Talk<" in r["tabs"][t], t
    for t in ("chat", "log", "settings"):
        assert r["tabs"][t] == "", t
    assert 'data-aloud="talk"' in r["drawn"] and r["wired"] == "function"
    assert r["off"] == "" and r["notReady"] == "" and r["live"] == "" and r["liveDrawn"] == ""
    head = HTML[HTML.index('<header class="bar">'):HTML.index("</header>")]
    assert head.index('id="aloud-talk"') < head.index('class="spacer"') and head.index("</nav>") < head.index('id="aloud-talk"')


def test_the_focus_line_is_dimmed_until_heard_here():
    r = _run(r"""
await talk({ page: 5 });
out.before = aloudBarHtml();
await ends(1); out.heard = heards(); out.after = aloudBarHtml(); out.focus = aloud.focus;
""")
    assert 'class="afocus unsaid"' in r["before"] and "(not said yet)" in r["before"] and "▸ 1" in r["before"] and "Renew the parking permit" in r["before"]
    assert r["heard"] == [{"session_id": 7, "page_token": "pt-1", "token": "50.1", "keys": []}]
    assert 'class="afocus"' in r["after"] and "unsaid" not in r["after"] and "(not said yet)" not in r["after"] and r["focus"]["heard"] is True


def test_heard_only_after_the_tags_clip_ended_or_a_counted_press_cut_it():
    r = _run(r"""
const LIST = { walk_id: 60, keys_said: ['t:5', 't:6'], next_start: 2, token: '60.2' };
const run = async (name, f) => { await talk({ page: 5 }); const n0 = heards().length; await f(); await settle(); out[name] = heards().slice(n0); await aloudStop('stopped'); await settle(); };
await run('ended', async () => { await ends(1); });
await run('list', async () => {
  await ends(1); const n = heards().length;
  sayAnswer = assistSay({ reply: [{ id: 'l1', part: 'reply', text: 'Two.', row: 1, list: LIST }, { id: 'l2', part: 'reply', text: 'The first.', row: 1, list: LIST }] });
  await sleep(ALOUD_EAR.echoTailMs + 40); await utter(); await ends(1); out.listAfterOne = heards().length - n; await ends(1);
});
await run('counted', async () => { aloudPress({ type: 'pointerdown', target: node(['button', '#panel [data-act]']) }); });
await run('keyOffReview', async () => { aloudPress({ type: 'keydown', key: 'd', target: node(['body']) }); });
await run('rowTap', async () => { aloudPress({ type: 'pointerdown', target: node(['button', '.row']) }); });
await run('listen', async () => { aloudMicPress(); });
await run('typed', async () => { draft.aloudType = 'what is overdue'; sayAnswer = assistSay(); await aloudTypedSend(); });
await run('yesno', async () => { aloud.question = { seq: 3, ask: 'Mark it done?' }; aloudAnswerTap(true); });
await run('tab', async () => { aloudPress({ type: 'pointerdown', target: node(['button', '#tabs']) }); });
await run('pause', async () => { aloudPause('pause'); });
await run('stall', async () => { aloudStalled(); });
await run('timers', async () => { fireTimers(); await settle(); fireTimers(); await settle(); });
clipFails = { 'f50_1': { status: 503, detail: 'not made' } };
await run('failed', async () => {});
clipFails = {};
await run('twice', async () => { await ends(1); aloudHeard({ token: '50.1', keys: [] }); aloudSpeakFocus(); await settle(); await ends(1); });
""")
    one = [{"session_id": 7, "page_token": "pt-1", "token": "50.1", "keys": []}]
    assert r["ended"] == one and r["counted"] == one and r["twice"] == one
    # I1: a key off Review and a plain control are guessed as counted for the turn's answer, never certainly: not heard
    assert r["keyOffReview"] == [] and r["rowTap"] == []
    assert r["listAfterOne"] == 0
    assert r["list"][-1] == {"session_id": 7, "page_token": "pt-1", "token": "60.2", "keys": ["t:5", "t:6"]}
    for name in ("listen", "typed", "yesno", "tab", "pause", "stall", "timers", "failed"):
        assert r[name] == [], name


def test_a_page_without_the_token_never_reports_heard():
    r = _run(r"""
await reviewAloud(false); aloudHeard({ token: '50.1', keys: [] }); aloud.queue = fclips('50.1'); aloudTagEnded(aloud.queue.shift()); await settle(); out.reviewOnly = heards().length;
await aloudStop('stopped');
aloud.info = Object.assign({}, INFO_A); ui.tab = 'today'; nowAnswer = () => ({ live: { id: 9, device: 'iPhone', mode: 'assist' }, revs: { focus: 'x' }, claude: null, focus: null });
await aloudFollow(); aloudHeard({ token: '50.1', keys: [] }); await settle(); out.remote = heards().length;
await talk({ page: 5 }); aloudEnd(); aloudHeard({ token: '50.1', keys: [] }); await settle(); out.ended = heards().length;
await talk({ page: 5 }); aloudLost({ id: 9, device: 'iPad' }, 'taken_over'); aloudHeard({ token: '50.1', keys: [] }); await settle(); out.taken = heards().length;
await talk({ page: 5 }); aloud.pageToken = null; aloud.mode = 'assist'; aloudHeard({ token: '50.2', keys: [] }); await settle(); out.noToken = heards().filter(b => b.token === '50.2').length;
""")
    assert r == {"reviewOnly": 0, "remote": 0, "ended": 0, "taken": 0, "noToken": 0}


def test_the_front_of_an_assist_say_is_the_focus_token():
    r = _run(r"""
sayAnswer = assistSay();
await talk({ page: 5 }); await ends(1); await sleep(ALOUD_EAR.echoTailMs + 40); await utter(); out.focus = says().slice(-1)[0].front; out.key = aloudFrontKey();
await aloudStop('stopped');
await talk(); await sleep(ALOUD_EAR.echoTailMs + 40); await utter(); out.none = says().slice(-1)[0].front;
await aloudStop('stopped');
sayAnswer = noise; await reviewAloud(); await utter(); out.review = says().slice(-1)[0].front;
""" .replace("noise", "body => ({ turn: { seq: body.seq, how: 'noise', what: null, heard: null }, reply: [], question: null, reread: false, pause: false, stop: false, applied: null, tray: null, pass: undefined })"))
    assert r == {"focus": "50.1", "key": "50.1", "none": "none", "review": "t:1"}


def test_an_assist_answer_takes_its_mode_and_never_draws_reviews_pass():
    r = _run(r"""
await talk(); await sleep(ALOUD_EAR.echoTailMs + 40); const p0 = passAnswers.length;
sayAnswer = assistSay({ focus: FOCUS6, reply: fclips('51.1') });
await utter(); out.passes = passAnswers.length - p0; out.mode = aloudMode(); out.focus = aloud.focus.token;
await ends(1); await sleep(ALOUD_EAR.echoTailMs + 40);
const s0 = speaks().length; rp.view = item('t:2'); aloudFront('t:2'); await settle(); out.reviewItemRead = speaks().length - s0;
""")
    assert r == {"passes": 0, "mode": "assist", "focus": "51.1", "reviewItemRead": 0}


def test_back_to_review_reads_the_item_on_the_review_tab():
    r = _run(r"""
await talk({ page: 5 }); await ends(1); await sleep(ALOUD_EAR.echoTailMs + 40);
sayAnswer = body => ({ turn: { seq: body.seq, how: 'matched', what: 'review', heard: 'back to review' }, reply: [{ id: 'rb', part: 'reply', text: 'Back to Review.' }],
  question: null, reread: true, pause: false, stop: false, applied: null, tray: { rev: 1, entries: [] }, pass: item('t:9'), claude: null, mode: 'review', walk: null, focus: null, revs: { strip: 'a', walk: 'b', focus: 'd', cards: 0 } });
await utter(); out.goes = goes.slice(); out.mode = aloudMode(); out.focus = aloud.focus;
await ends(1); out.read = speaks().slice(-1)[0].body;
await aloudStop('stopped'); goes.length = 0;
await talk({ page: 5 }); await ends(1);
ui.tab = 'review'; out.slot = aloudStartHtml();
await aloudToReview(); await settle();
out.review = post('/api/assistant/review'); out.mode2 = aloudMode(); out.key = aloud.key; out.plays = blobs().slice(-1);
await ends(2); out.said = said().slice(-1)[0].body;
""")
    assert r["goes"] == ["review"] and r["mode"] == "review" and r["focus"] is None
    assert r["read"] == {"session_id": 7, "key": "t:9"}
    assert 'data-aloud="review"' in r["slot"] and ">Review aloud<" in r["slot"] and "aloud-slot" not in r["slot"]
    assert r["review"] == [{"session_id": 7}] and r["mode2"] == "review" and r["key"] == "t:9" and r["plays"] == ["blob:r9a"]
    assert r["said"] == {"session_id": 7, "key": "t:9"}


def test_opening_a_task_sets_the_focus_once_and_j_k_never_do():
    r = _run(r"""
await talk(); const n0 = post('/api/assistant/focus').length;
aloudFocusOpen(5); await settle(); out.first = post('/api/assistant/focus').slice(n0);
aloudFocusOpen(5); await settle(); out.again = post('/api/assistant/focus').length - n0;
out.focus = aloud.focus.token; out.plays = blobs().slice(-1);
""")
    assert r["first"] == [{"session_id": 7, "task_id": 5, "by": "open", "page_token": "pt-1"}] and r["again"] == 1
    assert r["focus"] == "50.1" and r["plays"] == ["blob:f50_1"]
    assert "taskOpened(id)" in _fn("openPage") and "aloudFocusOpen(id)" in _fn("taskOpened")
    w = _fn("wire")
    chev = next(line for line in w.splitlines() if "[data-chev]" in line)
    dbl = next(line for line in w.splitlines() if "lastTap.id === id && now - lastTap.at < 400" in line)
    assert "taskOpened(id)" in chev and "taskOpened(id)" in dbl
    keys = JS[JS.index("    const step = n => { ui.focusAt = n;"):JS.index("    else return;\n    e.preventDefault();")]
    jk = [line for line in keys.splitlines() if "e.key === 'j'" in line or "e.key === 'k'" in line]
    assert len(jk) == 2 and not any("taskOpened" in line or "aloud" in line for line in jk)
    assert any("e.key === 'e'" in line and "taskOpened(ui.focus)" in line for line in keys.splitlines())
    rail = JS[JS.index("  function wireRail("):]
    rail = rail[:rail.index("\n  }\n")]
    assert "jumpTo(id, true); taskOpened(id);" in rail
    assert "aloud" not in _fn("jumpTo") and "taskOpened" not in _fn("jumpTo") and "aloud" not in _fn("openTask")


def test_opening_a_task_during_review_aloud_posts_no_focus_and_the_page_pauses_it():
    """Ruling 11 (it reverses the plan's "opening a task during Review aloud brings it into focus"): a session in Review mode,
    with a page token, posts no focus when a task is opened; render pauses it under the task page, as deployed."""
    r = _run(_render_glue() + r"""
await reviewAloud(); out.modeBefore = aloudMode();
ui.page = 5; renderGlue(); await settle(); aloudFocusOpen(5); await settle();
out.focusPost = post('/api/assistant/focus'); out.state = aloud.state; out.mode = aloudMode();
""")
    assert r == {"modeBefore": "review", "focusPost": [], "state": "paused", "mode": "review"}
    rend = _fn("render")
    assert "if (ui.tab !== 'review') { if (aloudOn() && aloudMode() !== 'assist') aloudStop('left'); if (aloud.again !== 'assist') aloud.lost = ''; }" in rend
    assert "else if (ui.page !== null && aloudMode() !== 'assist') aloudPause('page');" in rend


def test_a_review_only_session_keeps_8fb301cs_page_behaviour():
    r = _run(r"""
lsStore['factotum.aloud.earbud'] = '1';
await reviewAloud(false); aloud.info = Object.assign({}, aloud.info, { assist: true });
out.ok = aloudAssistOk();
aloudFocusOpen(5); await settle(); out.focusPosts = post('/api/assistant/focus').length;
ui.tab = 'today'; out.surfaceToday = aloudSurface(); aloudBar(); out.hidden = bar.hidden; out.follow = aloudFollowWant();
const st = aloud.state; navigator.mediaSession.handlers.pause(); await settle(); out.keyToday = aloud.state === st;
ui.tab = 'review'; ui.page = 5; out.surfacePage = aloudSurface(); ui.page = null;
out.timers = timerLog.filter(ms => ms === 3000 || ms === 15000).length;
""")
    assert r == {"ok": False, "focusPosts": 0, "surfaceToday": False, "hidden": True, "follow": 0, "keyToday": True, "surfacePage": False, "timers": 0}
    rend = _fn("render")
    assert "aloudStop('left')" in rend and "aloudPause('page')" in rend


def test_focus_statuses_and_409s_are_said_in_the_pages_words():
    r = _run(r"""
const refuse = (why, live) => () => { const e = new Error('409'); e.status = 409; e.body = { detail: 'no', why, live: live || null }; throw e; };
await talk(); await sleep(ALOUD_EAR.echoTailMs + 40);
for (const [st, into] of [['none', null], ['closed', null], ['merged', 412]]) {
  focusAnswer = () => ({ status: st, into }); aloudFocusOpen(5); await settle(); out[st] = aloud.note;
}
for (const why of ['moved', 'review_only']) { focusAnswer = refuse(why); aloudFocusOpen(6); await settle(); out[why] = aloud.note; }
out.bar = aloudBarHtml();
focusAnswer = refuse('taken_over', { id: 9, device: 'iPhone' }); aloudFocusOpen(6); await settle();
out.taken = { state: aloud.state, lost: aloud.lost, remote: aloud.remote, token: aloud.pageToken };
""")
    assert r["none"] == "That task is not there any more." and r["closed"] == "That task is closed already."
    assert r["merged"] == "That task was merged into Task-412."
    assert r["moved"] == "That row moved before the tap: nothing changed." and r["review_only"] == "This session reads Review only: stop it and tap Talk."
    assert "This session reads Review only" in r["bar"]
    assert r["taken"] == {"state": "off", "lost": "The assistant moved to iPhone", "remote": {"id": 9, "device": "iPhone", "mode": None, "focus": None, "closed": False}, "token": None}


def test_a_choice_question_has_no_yes_or_no_and_marks_its_names_as_data():
    r = _run(r"""
await talk(); await sleep(ALOUD_EAR.echoTailMs + 40);
sayAnswer = assistSay({ question: { seq: 4, ask: 'Which one: Renew the parking permit, or Call the plumber?', kind: 'choice', from_others: ['names'] }, reply: [{ id: 'ch', part: 'reply', text: 'Which one?' }] });
await utter(); await ends(1); await sleep(ALOUD_EAR.echoTailMs + 40);
out.bar = aloudBarHtml(); out.state = aloud.state; const n = says().length; aloudAnswerTap(true); await settle(); out.sent = says().length - n;
""")
    assert 'data-aloud="yes"' not in r["bar"] and 'data-aloud="no"' not in r["bar"]
    assert re.search(r'<span class="aq" id="aloud-q"[^>]* data-others="names">Which one', r["bar"])
    assert r["state"] == "listening" and r["sent"] == 0


def test_a_remote_tap_is_never_claimed_here():
    r = _run(r"""
aloud.info = Object.assign({}, INFO_A); ui.tab = 'today';
nowAnswer = () => ({ live: { id: 9, device: 'iPhone', mode: 'assist' }, revs: { focus: 'x' }, claude: null, focus: { id: 5, name: 'Renew the parking permit', n: 1, said_here: true } });
await aloudFollow();
focusAnswer = body => ({ status: 'ok', remote: true, focus: { id: 6, name: 'Call the plumber', n: 1, said_here: false } });
const p0 = audio.plays.length;
aloudFocusOpen(6); await settle();
out.post = post('/api/assistant/focus'); out.plays = audio.plays.length - p0; out.heard = heards().length; out.remote = aloud.remote; out.bar = aloudBarHtml(); out.state = aloud.state;
""")
    assert r["post"] == [{"session_id": 9, "task_id": 6, "by": "open"}] and r["plays"] == 0 and r["heard"] == 0 and r["state"] == "off"
    assert r["remote"]["focus"] == {"id": 6, "name": "Call the plumber", "n": 1, "said_here": False}
    assert "Talking on iPhone · ▸ 1 · Call the plumber" in r["bar"]


def test_the_remote_bar_offers_take_over_on_every_tab():
    r = _run(r"""
aloud.info = Object.assign({}, INFO_A); ui.tab = 'today';
nowAnswer = () => ({ live: { id: 9, device: 'iPhone', mode: 'assist' }, revs: { focus: 'x' }, claude: null, focus: { id: 5, name: 'Renew the parking permit', n: 2, said_here: true } });
await aloudFollow();
out.tabs = {};
for (const t of ['today', 'chat', 'settings']) { ui.tab = t; aloudBar(); out.tabs[t] = { hidden: bar.hidden, html: bar.innerHTML, cls: bar.className }; }
ui.tab = 'today'; await aloudTakeOver(); await settle(); out.take = post('/api/aloud/start').slice(-1)[0]; out.mode = aloudMode();
await aloudStop('stopped');
nowAnswer = () => ({ live: { id: 10, device: 'iPhone', mode: 'review' }, revs: { focus: null }, claude: null, focus: null });
await aloudFollow(); const f0 = post('/api/assistant/focus').length; aloudFocusOpen(5); await settle(); out.reviewMoved = post('/api/assistant/focus').length - f0;
startAnswer = body => ({ session: { id: 11, device: 'Chrome on Linux' }, took_over: { id: 10 }, voice: 'af', page_token: 'pt-1' }); rp.view = item('t:1'); rp.drawn = 't:1';
await aloudTakeOver(); await settle(); out.takeReview = post('/api/aloud/start').slice(-1)[0]; out.goes = goes.slice();
""")
    for t in ("today", "chat", "settings"):
        x = r["tabs"][t]
        assert x["hidden"] is False and "Talking on iPhone · ▸ 2 · Renew the parking permit" in x["html"] and "aloud st-remote" == x["cls"], t
        assert 'data-aloud="start"' in x["html"] and ">Take over<" in x["html"] and 'data-aloud="dismiss"' in x["html"] and ">Close<" in x["html"], t
    assert r["take"] == {"device": "Chrome on Linux", "mode": "assist", "tab": "today", "task_id": 5} and r["mode"] == "assist"
    assert r["reviewMoved"] == 0
    assert r["takeReview"] == {"device": "Chrome on Linux", "mode": "review"} and r["goes"] == ["review"]


def test_a_tap_elsewhere_is_said_here_once():
    r = _run(r"""
await talk({ page: 5 }); await ends(1); await sleep(ALOUD_EAR.echoTailMs + 40);
const tapped = rev => () => ({ live: { id: 7, device: 'Chrome on Linux', mode: 'assist' }, revs: { strip: 'a', walk: 'b', focus: rev, cards: 0 }, claude: null, focus: { id: 6, name: 'Call the plumber', n: 1, said_here: false } });
focusSpeak = body => ({ say: 'focus', focus: FOCUS6, clips: fclips('51.1', 'Call the plumber.') });
const fs = () => speaks().filter(c => c.body.say === 'focus').length;
nowAnswer = tapped('r1'); out.state = aloud.state; await aloudFollow(); await settle(); out.one = fs(); out.focus = aloud.focus.token;
await aloudFollow(); await settle(); out.same = fs();
nowAnswer = tapped('r2'); out.speaking = aloud.state; await aloudFollow(); await settle(); out.whileSpeaking = fs();
await ends(1); await sleep(ALOUD_EAR.echoTailMs + 40); await aloudFollow(); await settle(); out.atIdle = fs();
""")
    assert r["state"] == "listening" and r["one"] == 1 and r["focus"] == "51.1" and r["same"] == 1
    assert r["speaking"] == "speaking" and r["whileSpeaking"] == 1 and r["atIdle"] == 2


def test_a_stale_now_never_overwrites_a_newer_answer():
    r = _run(r"""
await talk({ page: 5 }); await ends(1); await sleep(ALOUD_EAR.echoTailMs + 40);
nowAnswer = () => later('/api/assistant/now');
const look = aloudFollow(); await settle();
sayAnswer = assistSay({ focus: FOCUS6, revs: { strip: 'a', walk: 'b', focus: 'n6', cards: 0 } }); await utter();
pending['/api/assistant/now'][0]({ live: { id: 7, device: 'Chrome on Linux', mode: 'assist' }, revs: { focus: 'old' }, claude: null, focus: { id: 5, name: 'x', n: 1, said_here: false } });
await look; await settle();
out.focus = aloud.focus.token; out.focusSpeaks = speaks().filter(c => c.body.say === 'focus').length;
const look2 = aloudFollow(); await settle(); await aloudStop('stopped');
pending['/api/assistant/now'][1]({ live: { id: 12, device: 'iPad', mode: 'assist' }, revs: { focus: 'z' }, claude: null, focus: null });
await look2; await settle();
out.after = { state: aloud.state, lost: aloud.lost, remote: aloud.remote };
""")
    assert r["focus"] == "51.1" and r["focusSpeaks"] == 0
    assert r["after"] == {"state": "off", "lost": "", "remote": None}


def test_a_takeover_ends_the_old_page_cleanly():
    r = _run(r"""
await talk({ page: 5 }); await ends(1); await sleep(ALOUD_EAR.echoTailMs + 40);
nowAnswer = () => ({ live: { id: 12, device: 'iPad', mode: 'assist' }, revs: { focus: 'q' }, claude: null, focus: { id: 5, name: 'Renew the parking permit', n: 1, said_here: true } });
out.mic = liveTracks();
await aloudFollow(); await settle();
out.after = { state: aloud.state, token: aloud.pageToken, focus: aloud.focus, lost: aloud.lost, remote: aloud.remote && aloud.remote.id, mic: liveTracks(), vads: vads.map(v => v.destroyed) };
out.bar = aloudBarHtml();
await talk({ page: 5 }); heardAnswer = () => { const e = new Error('409'); e.status = 409; e.body = { detail: 'no', why: 'not_holder', live: { id: 13, device: 'Desk' } }; throw e; };
await ends(1); await settle(); out.byHeard = { state: aloud.state, token: aloud.pageToken, lost: aloud.lost };
""")
    assert r["mic"] == 1
    a = r["after"]
    assert a["state"] == "off" and a["token"] is None and a["focus"] is None and a["lost"] == "The assistant moved to iPad" and a["remote"] == 12
    assert a["mic"] == 0 and all(a["vads"])
    assert "The assistant moved to iPad" in r["bar"] and ">Start again<" in r["bar"]
    assert r["byHeard"] == {"state": "off", "token": None, "lost": "The assistant moved to Desk"}


def test_keys_off_review_stop_the_voice_and_count_as_the_server_does():
    r = _run(r"""
await talk({ page: 5 }); ui.page = null;
aloud.question = { seq: 2, ask: 'Mark it done?' };
const p0 = audio.pauses; aloudPress({ type: 'keydown', key: 'j', target: node(['body']) }); out.j = { state: aloud.state, paused: audio.pauses > p0, q: !!aloud.question };
aloudPress({ type: 'keydown', key: 'd', target: node(['body']) }); out.d = { state: aloud.state, q: aloud.question };
out.counts = { tab: aloudCounts({ type: 'pointerdown', target: node(['button', '#tabs']) }), row: aloudCounts({ type: 'pointerdown', target: node(['button', '.row']) }),
  press: aloudCounts({ type: 'pointerdown', target: node(['[data-press]']) }), chev: aloudCounts({ type: 'pointerdown', target: node(['button', '[data-chev]']) }) };
""")
    assert r["j"] == {"state": "speaking", "paused": False, "q": True}
    assert r["d"]["state"] in ("listening", "waiting") and r["d"]["q"] is None
    assert r["counts"] == {"tab": False, "row": True, "press": True, "chev": False}
    assert "  document.addEventListener('keydown', e => { if (ui.tab === 'review') aloudPress(e); }, true);      // Review's keys stop the reading too (aloudPress)\n" in JS
    assert "  document.addEventListener('keydown', e => { if (ui.tab !== 'review' && aloudMode() === 'assist') aloudKeyElsewhere(e); }, true);" in JS
    assert "aloudPress(e);" in _fn("aloudKeyElsewhere")


def test_media_keys_in_assist_mode():
    r = _run(r"""
lsStore['factotum.aloud.earbud'] = '1';
const h = navigator.mediaSession.handlers;
await talk({ page: 5 }); await ends(1); await sleep(ALOUD_EAR.echoTailMs + 40);
out.meta = navigator.mediaSession.metadata && navigator.mediaSession.metadata.title;
const f0 = speaks().filter(c => c.body.say === 'focus').length;
h.previoustrack(); await settle(); out.previous = speaks().filter(c => c.body.say === 'focus').length - f0; out.speaking = aloud.state;
h.pause(); await settle(); out.paused = aloud.state;
const k0 = keydowns.length; h.nexttrack(); await settle(); out.next = keydowns.length - k0;
aloudPause('pause'); h.play(); await settle(); out.played = aloud.state;
await aloudStop('stopped');
await reviewAloud(false); ui.tab = 'today'; const st = aloud.state; h.pause(); await settle(); out.reviewOnly = aloud.state === st;
""")
    assert r["meta"] == "Factotum" and r["previous"] == 1 and r["speaking"] == "speaking"
    assert r["paused"] in ("listening", "waiting") and r["next"] == 0
    assert r["played"] in ("starting", "speaking", "listening", "waiting") and r["reviewOnly"] is True


def test_nothing_typed_in_the_voice_reaches_chat():
    ctl = _controller()
    assert "/api/chat/" not in ctl
    r = _run(r"""
await talk(); const n = calls.length;
sayAnswer = assistSay(); draft.aloudType = "what's overdue"; await aloudTypedSend(); await settle();
out.paths = calls.slice(n).map(c => c.path); out.body = says().slice(-1)[0];
""")
    # since Task 7 the answer's new revisions make the stack read the walk and the strip again (GETs, no body): nothing else
    assert [p for p in r["paths"] if p not in ("/api/assistant/walk", "/api/assistant/strip")] == ["/api/aloud/say"]
    assert r["body"]["text"] == "what's overdue" and r["body"]["front"] == "none"


def test_the_focus_line_the_remote_bar_and_a_choice_draw_hostile_text_as_text():
    bad = "<img src=x onerror=alert(1)> &quot; ' \" $&"
    r = _run(r"""
const BAD = %s;
TASKS[5].name = BAD;
await talk({ page: 5 }); out.focus = aloudBarHtml();
sayAnswer = assistSay({ question: { seq: 4, ask: 'Which one: ' + BAD + ', or ' + BAD + '?', kind: 'choice', from_others: ['names'] } });
await ends(1); await sleep(ALOUD_EAR.echoTailMs + 40); await utter(); out.choice = aloudBarHtml();
await aloudStop('stopped');
nowAnswer = () => ({ live: { id: 9, device: BAD, mode: 'assist' }, revs: { focus: 'x' }, claude: null, focus: { id: 5, name: BAD, n: BAD, said_here: true } });
await aloudFollow(); out.remote = aloudBarHtml();
""" % json.dumps(bad))
    for k in ("focus", "choice", "remote"):
        html = r[k]
        assert "<img" not in html and "&lt;img src=x onerror=alert(1)&gt;" in html, k
        assert "&amp;quot; ' &quot; $&amp;" in html, k      # the words as written: a replacement pattern ($&) is not one


def test_the_assist_words_pass_the_forbidden_words_check():
    line = next(x for x in JS.splitlines() if x.startswith("  const ALOUD_ASSIST = "))
    for word in ("blocked", "dependency", "dependencies"):
        assert word not in line.lower()
    for name in ("talk", "unsaid", "remote", "takeOver", "close", "review", "typed", "choice", "status", "why", "moved", "stopped", "media"):
        assert f" {name}: " in line, name
    assert "'That task was merged into Task-{into}.'" in line and "'The assistant moved to {device}'" in line and "'(not said yet)'" in line


def test_a_session_talk_started_starts_again_as_talk():
    """A session Talk started and the server ended (a restart, quiet too long) says so, and its Start again starts Talk again
    (aloud.again, set by aloudEnd from the start's options); one Review aloud started starts Review aloud again."""
    r = _run(r"""
await talk({ page: 5 }); await ends(1);
aloudLost(null, 'restart'); out.lost = aloud.lost; out.again = aloud.again; out.bar = aloudBarHtml();
ui.tab = 'today'; aloudBar(); out.shown = !bar.hidden;
await aloudTakeOver(); await settle(); out.start = post('/api/aloud/start').slice(-1)[0];
await aloudStop('stopped'); out.againAfterStop = aloud.again;
await reviewAloud(); ui.tab = 'review'; aloudLost(null, 'restart'); out.reviewLost = aloud.lost; out.reviewAgain = aloud.again;
await aloudTakeOver(); await settle(); out.reviewStart = post('/api/aloud/start').slice(-1)[0];
""")
    assert r["lost"] == "The assistant stopped. Tap Talk to start again." and r["again"] == "assist" and ">Start again<" in r["bar"]
    assert r["shown"] is True and r["start"] == {"device": "Chrome on Linux", "mode": "assist", "tab": "today"}
    assert r["againAfterStop"] == "assist"
    assert r["reviewLost"] == "Review aloud stopped. Tap to start again." and r["reviewAgain"] is None
    assert r["reviewStart"] == {"device": "Chrome on Linux", "mode": "review"}


def test_a_focus_answer_after_the_session_ended_or_a_newer_open_touches_nothing():
    r = _run(r"""
await talk(); await sleep(ALOUD_EAR.echoTailMs + 40);
focusAnswer = body => later('/api/assistant/focus');
aloudFocusOpen(5); await settle(); aloudFocusOpen(6); await settle();
pending['/api/assistant/focus'][0]({ status: 'ok', focus: FOCUS5, clips: fclips('50.1') }); await settle(); out.first = aloud.focus;
pending['/api/assistant/focus'][1]({ status: 'ok', focus: FOCUS6, clips: fclips('51.1') }); await settle(); out.second = aloud.focus && aloud.focus.token;
aloudFocusOpen(5); await settle(); await aloudStop('stopped');
pending['/api/assistant/focus'][2]({ status: 'ok', focus: FOCUS5, clips: fclips('50.1') }); await settle(); out.ended = { focus: aloud.focus, state: aloud.state };
""")
    assert r["first"] is None and r["second"] == "51.1" and r["ended"] == {"focus": None, "state": "off"}


def test_the_rows_of_the_task_in_focus_are_marked():
    r = _run(r"""
rowEls.push(mkRow(5), mkRow(6), mkRow(5));
await talk({ page: 5 }); out.marked = rowEls.map(x => x.cls.has('infocus'));
aloudFocusOpen(6); await settle(); out.moved = rowEls.map(x => x.cls.has('infocus'));
await aloudStop('stopped'); out.ended = rowEls.map(x => x.cls.has('infocus'));
""")
    assert r == {"marked": [True, False, True], "moved": [False, True, False], "ended": [False, False, False]}


def test_the_typed_box_says_assist_modes_hint_only_in_assist_mode():
    r = _run(r"""
typedBox.placeholder = 'Type an answer: keep, done, later friday…';
await reviewAloud(); out.review = typedBox.placeholder; await aloudStop('stopped');
await talk(); out.assist = typedBox.placeholder; await aloudStop('stopped'); aloudBar(); out.after = typedBox.placeholder;
""")
    assert r["review"] == "Type an answer: keep, done, later friday…"
    assert r["assist"] == "Ask or answer: what's overdue, the second one, done…" and r["after"] == "Type an answer: keep, done, later friday…"


def test_the_microphone_lets_every_handler_go_when_it_closes():
    """Ruling 8: aloudMicClose takes off the tracks' ended / mute / unmute handlers and the context's statechange, and closes the
    detector's worklet port (onmessage null) after its destroy, so a reopen keeps nothing of the last microphone alive."""
    r = _run(r"""
aloud.info = { ready: true, listen: true }; rp.view = item('t:1'); rp.drawn = 't:1';
const port = { onmessage: () => {}, closed: false, close() { this.closed = true; } };
const realNew = fakeVad.MicVAD.new; fakeVad.MicVAD.new = async o => { const v = await realNew(o); v.getAudioInstances = () => ({ vadNode: { port } }); return v; };
await aloudStart(); await settle();
const t = tracks[tracks.length - 1], ctx = ctxs[ctxs.length - 1];
out.before = [typeof t.onended, typeof t.onmute, typeof t.onunmute, typeof ctx.onstatechange];
aloudMicClose(); await settle();
out.after = [typeof t.onended, typeof t.onmute, typeof t.onunmute, typeof ctx.onstatechange, t.readyState, ctx.state, typeof port.onmessage, port.closed];
""")
    assert r["before"] == ["function", "function", "function", "function"]
    assert r["after"] == ["object", "object", "object", "object", "ended", "closed", "object", True]      # typeof null


def test_close_on_the_remote_bar_holds_while_that_session_lives():
    r = _run(r"""
aloud.info = Object.assign({}, INFO_A); ui.tab = 'today';
nowAnswer = () => ({ live: { id: 9, device: 'iPhone', mode: 'assist' }, revs: { focus: 'x' }, claude: null, focus: null });
await aloudFollow(); aloudBar(); out.shown = !bar.hidden;
aloudClose(); out.closed = bar.hidden; out.html = aloudBarHtml();
await aloudFollow(); aloudBar(); out.again = bar.hidden;
nowAnswer = () => ({ live: { id: 10, device: 'iPad', mode: 'assist' }, revs: { focus: 'y' }, claude: null, focus: null });
await aloudFollow(); aloudBar(); out.newOne = { hidden: bar.hidden, html: bar.innerHTML.includes('Talking on iPad') };
nowAnswer = () => ({ live: null, revs: null, claude: null, focus: null });
await aloudFollow(); aloudBar(); out.gone = { hidden: bar.hidden, remote: aloud.remote };
""")
    assert r["shown"] is True and r["closed"] is True and r["html"] == "" and r["again"] is True
    assert r["newOne"] == {"hidden": False, "html": True} and r["gone"] == {"hidden": True, "remote": None}


# ---------- fix round 1 (Ruling 11; I1; M-A2; review B's m2, m6, m8, m9, m10, m18; M3, M4, M6) ----------

def _render_glue() -> str:
    """render's end / pause statement as the page has it (two lines), run as `renderGlue()` in node."""
    lines = _fn("render").splitlines()
    i = next(n for n, line in enumerate(lines) if line.startswith("    if (ui.tab !== 'review') { if (aloudOn()"))
    assert lines[i + 1].startswith("    else if (ui.page !== null")
    return "const renderGlue = () => {\n" + lines[i] + "\n" + lines[i + 1] + "\n};\n"


def test_a_review_mode_session_ends_off_review_and_pauses_under_a_task_page_as_deployed():
    """Ruling 11: a session in Review mode, a page token or not, is the deployed page's off Review: Today ends it ('left'), a
    task page pauses it ('page'); before that render its bar is not drawn off Review, the earbuds do nothing there, the second
    keydown does nothing, opening a task posts no focus and the follow does not look."""
    r = _run(_render_glue() + r"""
lsStore['factotum.aloud.earbud'] = '1';
await reviewAloud(); aloud.info = Object.assign({}, aloud.info, { assist: true });
ui.tab = 'today'; out.surface = aloudSurface(); aloudBar(); out.hidden = bar.hidden; out.follow = aloudFollowWant();
const st = aloud.state; navigator.mediaSession.handlers.pause(); await settle(); out.keyed = aloud.state !== st;
aloudKeyElsewhere({ type: 'keydown', key: 'd', target: node(['body']) }); out.dKey = aloud.state !== st;
aloudFocusOpen(5); await settle(); out.focusPosts = post('/api/assistant/focus').length;
renderGlue(); await settle(); out.left = { state: aloud.state, stop: post('/api/aloud/stop').slice(-1)[0] };
ui.tab = 'review'; await reviewAloud(); ui.page = 5; renderGlue(); await settle(); out.page = aloud.state;
""")
    assert r["surface"] is False and r["hidden"] is True and r["follow"] == 0 and r["keyed"] is False and r["dKey"] is False
    assert r["focusPosts"] == 0
    assert r["left"] == {"state": "off", "stop": {"session_id": 7, "why": "left"}} and r["page"] == "paused"


def test_an_assist_mode_session_lives_on_every_tab_and_under_a_task_page():
    r = _run(_render_glue() + r"""
await talk({ page: 5 }); await ends(1);
ui.tab = 'timeline'; ui.page = null; renderGlue(); await settle(); out.timeline = aloud.state; aloudBar(); out.hidden = bar.hidden;
ui.page = 6; renderGlue(); await settle(); out.page = aloud.state;
out.stops = post('/api/aloud/stop').length; out.surface = aloudSurface(); out.follow = aloudFollowWant();
""")
    assert r["timeline"] not in ("off", "paused") and r["page"] not in ("off", "paused") and r["hidden"] is False
    assert r["stops"] == 0 and r["surface"] is True and r["follow"] == 3000


def test_a_half_said_line_is_heard_only_after_a_press_the_server_certainly_counts():
    """I1: a press cutting a focus line marks it heard only when it certainly reaches a counted route (a row's own action
    button in the panel, here Done, which stages through /api/tray/ops; a numbered row of the stack; the tray's Apply): "+ New
    task" (a plain button that posts nothing) leaves the line "(not said yet)"; a line whose last clip ended is heard."""
    r = _run(r"""
const two = tok => [{ id: 'a' + tok.replace('.', '_'), part: 'reply', text: 'One.', focus: tok }, { id: 'b' + tok.replace('.', '_'), part: 'reply', text: 'Two.', focus: tok }];
startAnswer = body => ({ session: { id: 7, device: 'Chrome on Linux' }, took_over: null, voice: 'af', page_token: 'pt-1', status: 'ok', into: null, focus: FOCUS5, clips: two('50.1') });
await talk({ page: 5 }); await sleep(300);
aloudPress({ type: 'pointerdown', target: node(['button']) }); await settle();
out.newTask = { heard: heards().length, focusHeard: aloud.focus.heard, bar: aloudBarHtml().includes('(not said yet)') };
await aloudStop('stopped');
await talk({ page: 5 }); await sleep(300);
aloudPress({ type: 'pointerdown', target: node(['button', '#panel [data-act]']) }); await settle(); out.act = heards().length;
await aloudStop('stopped'); const n = heards().length;
await talk({ page: 5 }); await ends(1); out.firstEnded = heards().length - n; await ends(1); out.lastEnded = heards().length - n;
""")
    assert r["newTask"] == {"heard": 0, "focusHeard": False, "bar": True}
    assert r["act"] == 1 and r["firstEnded"] == 0 and r["lastEnded"] == 1


def test_an_answer_with_no_mode_keeps_the_mode_the_session_has():
    """M-A2: a server before 2B answers no `mode`: a Review aloud session stays in Review mode (its next say names Review's
    item), an Assist session stays in Assist mode (its next say names the focus token)."""
    r = _run(r"""
const bare = body => ({ turn: { seq: body.seq, how: 'matched', what: 'x', heard: 'x' }, reply: [], question: null, reread: false, pause: false, stop: false, applied: null, tray: null, pass: undefined, claude: null, walk: null, focus: null, revs: { strip: 'a', walk: 'b', focus: 'c', cards: 0 } });
sayAnswer = bare;
await reviewAloud(); await utter(); await sleep(ALOUD_EAR.echoTailMs + 40); await utter();
out.review = { mode: aloudMode(), front: says().slice(-1)[0].front };
await aloudStop('stopped');
startAnswer = body => ({ session: { id: 7, device: 'Chrome on Linux' }, took_over: null, voice: 'af', page_token: 'pt-1', status: 'ok', into: null, focus: FOCUS5, clips: fclips('50.1') });
await talk({ page: 5 }); await ends(1); await sleep(ALOUD_EAR.echoTailMs + 40);
await utter(); await sleep(ALOUD_EAR.echoTailMs + 40); await utter();
out.assist = { mode: aloudMode(), front: says().slice(-1)[0].front, focus: aloud.focus && aloud.focus.token };
""")
    assert r["review"] == {"mode": "review", "front": "t:1"}
    assert r["assist"] == {"mode": "assist", "front": "50.1", "focus": "50.1"}


def test_a_look_with_the_same_revision_after_the_line_was_said_says_nothing_more():
    """m2: the tap elsewhere is said once; when the voice is idle again a look with the same revision says nothing."""
    r = _run(r"""
await talk({ page: 5 }); await ends(1); await sleep(ALOUD_EAR.echoTailMs + 40);
focusSpeak = body => ({ say: 'focus', focus: FOCUS6, clips: fclips('51.1', 'Call the plumber.') });
nowAnswer = () => ({ live: { id: 7, device: 'Chrome on Linux', mode: 'assist' }, revs: { strip: 'a', walk: 'b', focus: 'r1', cards: 0 }, claude: null, focus: { id: 6, name: 'Call the plumber', n: 1, said_here: false } });
const fs = () => speaks().filter(c => c.body.say === 'focus').length;
await aloudFollow(); await settle(); await ends(1); await sleep(ALOUD_EAR.echoTailMs + 40); out.state = aloud.state;
await aloudFollow(); await settle(); out.speaks = fs();
""")
    assert r == {"state": "listening", "speaks": 1}


def test_a_heard_answer_for_an_older_token_leaves_the_newer_focus_dimmed():
    """m6 (Review Focus 4): the heard report of 50.1 answered after the focus moved to 51.1 does not undim 51.1."""
    r = _run(r"""
heardAnswer = body => later('/api/assistant/heard');
await talk({ page: 5 }); await ends(1);
focusAnswer = body => ({ status: 'ok', focus: FOCUS6, clips: [] }); aloudFocusOpen(6); await settle();
pending['/api/assistant/heard'][0]({ heard: true, focus: true, keys: [], why: null }); await settle();
out.focus = { token: aloud.focus.token, heard: aloud.focus.heard, bar: aloudBarHtml().includes('afocus unsaid') };
""")
    assert r["focus"] == {"token": "51.1", "heard": False, "bar": True}


def test_a_focus_line_asked_for_and_overtaken_by_a_press_is_never_played():
    """m18 (Review Focus 4): Read again in Assist mode asks speak {say: focus}; a press before its answer comes means its clips
    are never played."""
    r = _run(r"""
await talk({ page: 5 }); await ends(1); await sleep(ALOUD_EAR.echoTailMs + 40);
focusSpeak = body => later('/api/aloud/speak');
aloudReadFront(); await settle(); const p0 = audio.plays.length;
aloudPress({ type: 'pointerdown', target: node(['button', '.row']) }); await settle();
pending['/api/aloud/speak'][0]({ say: 'focus', focus: FOCUS6, clips: fclips('51.1', 'Late.') }); await settle();
out.plays = audio.plays.slice(p0); out.state = aloud.state; out.queue = aloud.queue.length; out.focus = aloud.focus.token;
""")
    assert r["plays"] == [] and r["state"] in ("listening", "waiting") and r["queue"] == 0 and r["focus"] == "50.1"


def test_the_follow_never_looks_on_a_hidden_or_signed_out_page_and_comes_back_when_shown():
    """m8, m9, m10 and M3: no look on a hidden page or behind the sign-in screen; a hidden page clears the follow's timer, and
    the page shown again sets it again (no render needed)."""
    r = _run(r"""
aloud.info = Object.assign({}, INFO_A); ui.tab = 'today';
out.idle = aloudFollowWant();
document.hidden = true; out.hidden = aloudFollowWant(); document.hidden = false;
signedEl2.hidden = false; out.signedOut = aloudFollowWant(); signedEl2.hidden = true;
aloudFollowEnsure(); out.armed = aloud.followT !== null;
document.hidden = true; aloudHidden(true); out.cleared = aloud.followT === null;
const n0 = calls.filter(c => c.path === '/api/assistant/now').length; fireTimers(); await settle();
out.looksWhileHidden = calls.filter(c => c.path === '/api/assistant/now').length - n0;
document.hidden = false; aloudHidden(false); out.rearmed = aloud.followT !== null;
""")
    assert r == {"idle": 15000, "hidden": 0, "signedOut": 0, "armed": True, "cleared": True, "looksWhileHidden": 0, "rearmed": True}


def test_an_assist_sessions_lost_line_stays_off_review_and_a_review_ones_goes_as_deployed():
    """M4: render clears the stopped bar's sentence off Review for a Review aloud session (as deployed), and keeps an Assist
    session's ("The assistant stopped…", with its Start again)."""
    r = _run(_render_glue() + r"""
await talk({ page: 5 }); aloudLost(null, 'restart'); ui.tab = 'timeline'; renderGlue(); out.assist = aloud.lost; aloudBar(); out.shown = !bar.hidden;
aloud.lost = ''; aloud.again = null;
await reviewAloud(); aloudLost(null, 'restart'); ui.tab = 'today'; renderGlue(); out.review = aloud.lost;
""")
    assert r["assist"] == "The assistant stopped. Tap Talk to start again." and r["shown"] is True and r["review"] == ""


def test_talks_failed_start_says_so_in_the_assistants_words():
    """M6: a Talk start that fails is said in ALOUD_ASSIST's words, Review aloud's in its own."""
    r = _run(r"""
startAnswer = () => { const e = new Error('500'); e.status = 500; e.detail = 'database is locked'; throw e; };
await talk(); out.talk = aloud.lost;
aloud.lost = ''; ui.tab = 'review'; rp.view = item('t:1'); rp.drawn = 't:1'; await aloudStart(); await settle(); out.review = aloud.lost;
""")
    assert r["talk"] == "Could not start the assistant: database is locked"
    assert r["review"] == "Could not start Review aloud: database is locked"


# ---------- Task 7: the stack (#assist): the numbered list, the pending list, the strip, row taps ----------

# The stack's pure markup lives outside the controller (stackListHtml and the rest: the controller is passed to `node -e` and the
# argument has a size limit); its scripts add those functions at the top level and are given to node on stdin.
STACK_HELPERS = ("stackListHtml", "stackRowHtml", "stackFact", "stackStripHead", "stackStripHtml", "stackExchangeHtml")

# #assist, the body's classes, the folds, Chat's state, and the walk and strip routes answered by script.
STACK = r"""
const assistEl = { innerHTML: '', hidden: true, onclick: null };
const bodyCls = new Set(); document.body.classList.toggle = (c, on) => { if (on) bodyCls.add(c); else bodyCls.delete(c); };
const gidS = document.getElementById; document.getElementById = id => id === 'assist' ? assistEl : gidS(id);
const foldsS = {}; globalThis.folded = (k, d) => Object.prototype.hasOwnProperty.call(foldsS, k) ? foldsS[k] : !!d; globalThis.setFold = (k, v) => { foldsS[k] = !!v; };
globalThis.chat = { current: null, threads: [] };
const arow = (n, id, name, extra) => Object.assign({ n, task_id: id, key: 't:' + id, name, fact: { due: '2026-11-20', class: 'overdue' }, state: 'waiting', read: false, staged: false, changed: false }, extra || {});
const WORK = { id: 60, kind: 'list', rev: 3, title: 'overdue', rows: [arow(2, 6, 'Call the plumber', { state: 'closed' }), arow(1, 5, 'Renew the parking permit', { read: true }), arow(5, 7, 'Pay rent', { fact: { due: '2026-11-28', class: 'week' }, staged: true })] };
const PEND = { id: 61, kind: 'list', rev: 1, title: 'due', rows: [arow(1, 8, 'Book flights'), arow(2, 5, 'Renew the parking permit')] };
const walkOf = (working, pending) => ({ session_id: 7, id: working ? working.id : null, rev: 3, kind: 'list', title: 'overdue', cursor_n: 1, working: working || null, pending: pending || null, front_options: [], from_others: ['names'] });
const ex = (seq, extra) => Object.assign({ seq, by: 'typed', heard: 'heard ' + seq, said: 'said ' + seq, not_said: [], how: 'matched', about: null, chips: [], staged: false, others: false }, extra || {});
let walkAnswer = () => walkOf(WORK);
let stripAnswer = () => ({ session_id: 7, thread_id: 12, strip: [ex(1)], from_others: [] });
const aS = answer; answer = (path, body) => path === '/api/assistant/walk' ? walkAnswer() : path === '/api/assistant/strip' ? stripAnswer() : aS(path, body);
const gets = p => calls.filter(c => c.path === p).length;
const rowsDrawn = () => [...assistEl.innerHTML.matchAll(/data-aloud-row="(\d+)" data-task="(\d+)"/g)].map(m => [+m[1], +m[2]]);
const rowT = (n, id, pending) => ({ closest: s => s === '[data-aloud-row]' ? { dataset: { aloudRow: String(n), task: String(id), alist: pending ? 'pending' : undefined } } : null });
const tap = t => { const e = { target: t, prevented: false, preventDefault() { this.prevented = true; } }; assistEl.onclick(e); return e; };
const fail409 = why => { const e = new Error('409'); e.status = 409; e.body = { why }; throw e; };
"""


def _run7(body, glue=""):
    if NODE is None:
        pytest.skip("node is not installed")
    from test_aloud_page import _fn as fn
    helpers = "\n".join(fn(n) for n in STACK_HELPERS)
    prelude = DEFER + LISTEN + DRAWS + CLAUDE + ROUTES + REVIEW_START + STACK
    script = (STUBS + TIMERS + ASSIST_STUBS + _controller() + "\n" + helpers + "\n" + glue + "\n(async () => {\nconst out = {};\n" + prelude + body
              + "\nconsole.log(JSON.stringify(out));\n})().then(() => process.exit(0), e => { console.error(e && e.stack || e); process.exit(1); });\n")
    got = subprocess.run([NODE, "-"], input=script, capture_output=True, text=True, timeout=60)
    assert got.returncode == 0, got.stderr[-3000:]
    return json.loads(got.stdout.strip().splitlines()[-1])


def _interpolations(src: str) -> list[str]:
    """Every `${…}` expression of `src` (nested ones too), white space collapsed."""
    out, i = [], 0
    while (i := src.find("${", i)) >= 0:
        depth, j = 1, i + 2
        while depth:
            depth += {"{": 1, "}": -1}.get(src[j], 0)
            j += 1
        out.append(" ".join(src[i + 2:j - 1].split()))
        i += 2
    return out


def test_the_list_is_the_servers_and_numbers_never_move():
    r = _run7(r"""
await talk(); out.rows = rowsDrawn(); out.html = assistEl.innerHTML; out.hidden = assistEl.hidden; out.on = bodyCls.has('assist-on');
out.gets = [gets('/api/assistant/walk'), gets('/api/assistant/strip')];
""")
    assert r["rows"] == [[2, 6], [1, 5], [5, 7]]      # the answer's order and its numbers, a closed row kept in its place
    html = r["html"]
    assert r["hidden"] is False and r["on"] is True and r["gets"] == [1, 1]
    closed = html[html.index('data-aloud-row="2"') - 40:html.index('data-aloud-row="1"')]
    assert 'class="arow struck"' in closed and "closed since" in closed and ">2<" in closed
    assert ">read<" in html and ">staged<" in html and ">overdue<" in html and "List · overdue" in html
    for name in ("stackListHtml", "stackRowHtml"):
        src = _fn(name)
        assert ".sort(" not in src and ".filter(" not in src and ".length" not in src, name      # nothing ranked, filtered or counted


def test_a_pending_list_is_drawn_while_it_plays_and_the_working_one_comes_back_on_failure():
    r = _run7(r"""
const LISTP = { walk_id: 61, keys_said: ['t:8', 't:5'], next_start: 2, token: '61.1' };
walkAnswer = () => walkOf(WORK, PEND);
await talk(); out.before = rowsDrawn();
await sleep(ALOUD_EAR.echoTailMs + 40);
sayAnswer = assistSay({ reply: [{ id: 'p1', part: 'reply', text: 'Two are due.', row: 1, list: LISTP }, { id: 'p2', part: 'reply', text: 'Book flights.', row: 1, list: LISTP }], revs: { strip: 's1', walk: 'w1', focus: 'f1', cards: 0 } });
await utter(); await settle(); out.playing = rowsDrawn(); out.pendingMark = assistEl.innerHTML.includes('data-alist="pending"');
aloudPause('pause'); await settle(); out.paused = rowsDrawn(); out.markAfter = assistEl.innerHTML.includes('data-alist="pending"');
""")
    assert r["before"] == [[2, 6], [1, 5], [5, 7]]
    assert r["playing"] == [[1, 8], [2, 5]] and r["pendingMark"] is True
    assert r["paused"] == [[2, 6], [1, 5], [5, 7]] and r["markAfter"] is False


def test_a_row_tap_sets_the_focus_and_is_held_by_the_settle_guard():
    r = _run7(r"""
await talk(); const f0 = post('/api/assistant/focus').length;
tap(rowT(5, 7)); await settle(); out.held = post('/api/assistant/focus').length - f0;
out.sureHeld = aloudCountsSure({ type: 'pointerdown', target: node(['button', '[data-press]']) });
await sleep(RV_SETTLE_MS + 30);
out.sure = aloudCountsSure({ type: 'pointerdown', target: node(['button', '[data-press]']) });
tap(rowT(5, 7)); await settle(); out.post = post('/api/assistant/focus').slice(f0);
tap(rowT(2, 5, true)); await settle(); out.pending = post('/api/assistant/focus').slice(-1)[0];
const g0 = gets('/api/assistant/walk'); focusAnswer = () => fail409('moved');
tap(rowT(1, 5)); await settle(); out.note = aloud.note; out.reread = gets('/api/assistant/walk') - g0;
""")
    assert r["held"] == 0 and r["sureHeld"] is False and r["sure"] is True
    assert r["post"] == [{"session_id": 7, "task_id": 7, "by": "list", "n": 5, "page_token": "pt-1"}]
    assert r["pending"] == {"session_id": 7, "task_id": 5, "by": "row", "page_token": "pt-1"}      # n names the working list only
    assert r["note"] == "That row moved before the tap: nothing changed." and r["reread"] == 1


def test_the_strip_keeps_four_and_marks_what_was_not_said():
    r = _run7(r"""
stripAnswer = () => ({ session_id: 7, thread_id: 12, from_others: [], strip: [ex(1), ex(2), ex(3, { chips: [{ id: 5, name: 'Renew the parking permit' }], staged: true }),
  ex(4), ex(5), ex(6, { how: 'claude', said: 'Two are overdue.', not_said: ['I also looked at your mail.'] })] });
await talk(); out.html = assistEl.innerHTML;
const e = tap({ closest: s => s === 'a.lb' ? { getAttribute: () => '/t/5' } : null }); await settle();
out.prevented = e.prevented; out.opened = opened.slice(); out.focus = post('/api/assistant/focus').slice(-1)[0];
const e2 = tap({ closest: s => s === '[data-thread]' ? { dataset: { thread: '12' } } : null });
out.thread = { prevented: e2.prevented, current: chat.current, goes: goes.slice(-1) };
""")
    html = r["html"]
    assert "heard 1" not in html and "heard 2" not in html and all(f"heard {n}" in html for n in (3, 4, 5, 6))
    assert '<div class="anotsaid"><span class="alabel">written, not said</span> I also looked at your mail.</div>' in html
    assert '<a class="lb" href="/t/5">Task-5</a> Renew the parking permit' in html and "staged · see the tray" in html
    assert '<a class="athread" href="/chat" data-thread="12">The whole session in Chat</a>' in html and "Take back" not in html
    assert r["prevented"] is True and r["opened"] == [5] and r["focus"] == {"session_id": 7, "task_id": 5, "by": "open", "page_token": "pt-1"}
    assert r["thread"] == {"prevented": True, "current": 12, "goes": ["chat"]}


def test_hostile_text_is_drawn_as_text_everywhere_in_the_stack():
    bad = "<img src=x onerror=alert(1)> &quot; ' \" $&"
    r = _run7(r"""
const BAD = %s;
walkAnswer = () => walkOf(Object.assign({}, WORK, { title: BAD, rows: [arow(1, 5, BAD), arow(2, 6, BAD, { fact: { due: BAD, class: BAD } })] }));
stripAnswer = () => ({ session_id: 7, thread_id: 12, from_others: ['said'], strip: [ex(1, { heard: BAD, said: BAD, not_said: [BAD], chips: [{ id: 5, name: BAD }], others: true })] });
await talk(); out.html = assistEl.innerHTML;
""" % json.dumps(bad))
    html = r["html"]
    assert "<img" not in html and html.count("&lt;img src=x onerror=alert(1)&gt;") == 7
    assert "&amp;quot; ' &quot; $&amp;" in html
    # every interpolation of the stack's markup is esc(…) or one of these, each built from the page's own words or markup
    safe = {"!shut", "cls", "th", "chips", "staged", "chips}${staged", "shut ? ' folded' : ''", "pending ? ' data-alist=\"pending\"' : ''",
            "x.others ? ' data-others=\"said\"' : ''", "rows.map(r => stackRowHtml(r, fid, pending, rowWords, factWords)).join('')",
            "rows.map(x => stackExchangeHtml(x, words)).join('')", "shut ? '' : stackListHtml(w, shown.pending, fid, ALOUD_ROW, ALOUD_FACT)",
            "stackStripHead(st, shut, ALOUD_STRIP)", "shut ? '' : stackStripHtml(st, ALOUD_STRIP)",
            "title ? ' · ' + esc(title) : ''"}
    found = [x for n in STACK_HELPERS + ("aloudStack",) for x in _interpolations(_fn(n))]
    cond = re.compile(r"^[\w.|! ]+ \? `")      # a conditional whose branch is markup: its own interpolations are in `found` too
    loose = [x for x in found if not x.startswith("esc(") and x not in safe and not cond.match(x)]
    assert loose == []
    assert not [x for x in found if cond.match(x) and not re.search(r"` : ''$", x)]      # such a conditional's other branch is ''


def test_an_older_walk_or_strip_answer_is_dropped():
    r = _run7(r"""
walkAnswer = () => later('/api/assistant/walk'); stripAnswer = () => later('/api/assistant/strip');
await talk(); aloudWalkGet(); aloudStripGet(); await settle();
const NEW = Object.assign({}, WORK, { rows: [arow(1, 8, 'Book flights')] });
pending['/api/assistant/walk'][1](walkOf(NEW)); await settle(); pending['/api/assistant/walk'][0](walkOf(WORK)); await settle(); out.walk = rowsDrawn();
pending['/api/assistant/strip'][1]({ session_id: 7, thread_id: 12, strip: [ex(2)] }); await settle();
pending['/api/assistant/strip'][0]({ session_id: 7, thread_id: 12, strip: [ex(1)] }); await settle(); out.strip = [assistEl.innerHTML.includes('heard 2'), assistEl.innerHTML.includes('heard 1')];
aloudWalkGet(); aloudStripGet(); await settle(); await aloudStop('stopped'); await settle();
pending['/api/assistant/walk'][2](walkOf(WORK)); pending['/api/assistant/strip'][2]({ session_id: 7, thread_id: 12, strip: [ex(1)] }); await settle();
out.after = { walk: aloud.walk, strip: aloud.strip, html: assistEl.innerHTML, hidden: assistEl.hidden, on: bodyCls.has('assist-on') };
""")
    assert r["walk"] == [[1, 8]] and r["strip"] == [True, False]
    assert r["after"] == {"walk": None, "strip": None, "html": "", "hidden": True, "on": False}


def test_every_stack_redraw_waits_for_the_press():
    writes = [m.start() for m in re.finditer(r"\.innerHTML = ", JS)]
    draw = _fn("aloudStackDraw")
    assert draw.count(".innerHTML = ") == 1
    body = draw[draw.index("afterPress('assist', () => {"):]
    assert ".innerHTML = " in body
    assert sum(1 for n in re.findall(r"getElementById\('assist'\)", JS)) == 1      # the one place #assist is written
    assert writes      # (the page writes innerHTML elsewhere: only aloudStackDraw names #assist)


def test_the_stack_is_outside_the_panel():
    main = HTML[HTML.index("<main>"):HTML.index("</main>")]
    sec = '<section class="assist" id="assist" aria-label="Assistant" hidden></section>'
    assert main.count(sec) == 1 and main.index(sec) < main.index('id="panel"') and main.index('id="rail"') < main.index(sec)
    panel = main[main.index('<div class="panel" id="panel">'):]
    assert 'id="assist"' not in panel


def test_review_mode_draws_no_stack_and_chat_log_settings_draw_none():
    r = _run7(r"""
const sa0 = startAnswer;
await reviewAloud(); out.review = aloudStack(); aloud.walk = walkOf(WORK); out.reviewWithWalk = aloudStack(); aloudBar();
out.reviewEl = { html: assistEl.innerHTML, hidden: assistEl.hidden, on: bodyCls.has('assist-on') };
out.reviewGets = gets('/api/assistant/walk') + gets('/api/assistant/strip'); await aloudStop('stopped');
await reviewAloud(false); ui.tab = 'today'; out.reviewOnly = aloudStack(); await aloudStop('stopped');
startAnswer = sa0; await talk(); out.tabs = {};
for (const t of ['today', 'timeline', 'projects', 'search', 'review', 'chat', 'stats', 'log', 'settings']) { ui.tab = t; out.tabs[t] = aloudStack() !== ''; }
""")
    assert r["review"] == "" and r["reviewWithWalk"] == "" and r["reviewOnly"] == "" and r["reviewGets"] == 0
    assert r["reviewEl"] == {"html": "", "hidden": True, "on": False}
    assert r["tabs"] == {"today": True, "timeline": True, "projects": True, "search": True, "review": True, "chat": False, "stats": True, "log": False, "settings": False}      # stats: the stack on Stats since task stats 1v (Task 5)


def test_the_strip_and_row_words_pass_the_forbidden_words_check():
    for const, keys in (("ALOUD_ROW", ("closed", "changed", "gone", "read", "decided")), ("ALOUD_FACT", ("overdue", "slipped", "today", "tomorrow")),
                        ("ALOUD_STRIP", ("title", "notSaid", "staged", "heard", "said", "thread", "list"))):
        line = next(x for x in JS.splitlines() if x.startswith(f"  const {const} = "))
        for word in ("blocked", "dependency", "dependencies"):
            assert word not in line.lower(), const
        for k in keys:
            assert f" {k}: " in line, (const, k)
    assert "  const ALOUD_ROW = { closed: 'closed since', changed: 'changed since', gone: 'gone', read: 'read', decided: 'staged' };" in JS.splitlines()


def test_back_to_review_with_a_changed_tray_reaches_review_before_the_tray_renders():
    """Task 6's re-check, item 3: "back to review" said on Today, answered with a tray that changed (its answer renders at once):
    the page is on the Review tab before that render, so the session lives on and the item is read; by a say, and by a reply's final."""
    r = _run7(r"""
trayAnswer = t => { trayAnswers.push(t); renderGlue(); };
const TRAY = { rev: 2, entries: [{ key: '9', entry: { task_id: 9, op: 'set' } }] };
await talk({ page: 5 }); await ends(1); await sleep(ALOUD_EAR.echoTailMs + 40);
sayAnswer = body => ({ turn: { seq: body.seq, how: 'matched', what: 'review', heard: 'back to review' }, reply: [{ id: 'rb', part: 'reply', text: 'Back to Review.' }],
  question: null, reread: true, pause: false, stop: false, applied: null, tray: TRAY, pass: item('t:9'), claude: null, mode: 'review', walk: null, focus: null, revs: { strip: 'a', walk: 'b', focus: 'd', cards: 0 } });
rp.view = item('t:9'); rp.drawn = 't:9';
await utter(); out.say = { goes: goes.slice(), state: aloud.state, stops: post('/api/aloud/stop').length, mode: aloudMode(), trays: trayAnswers.length };
await ends(1); out.sayRead = speaks().slice(-1)[0].body;
await aloudStop('stopped'); goes.length = 0; ui.tab = 'today'; const st0 = post('/api/aloud/stop').length;
const aR = answer; answer = (path, body) => path.startsWith('/api/aloud/reply') ? replyAnswer(path) : aR(path, body);
await talk({ page: 5 }); await ends(1); await sleep(ALOUD_EAR.echoTailMs + 40);
sayAnswer = handed; await utter();
await reply(0, R({ done: true, sentences: [S('r1', 'Back to Review.')], tray: TRAY, pass: item('t:9'), mode: 'review', focus: null, revs: { strip: 'a2', walk: 'b2', focus: 'd2', cards: 0 } }));
out.final = { goes: goes.slice(), state: aloud.state, stops: post('/api/aloud/stop').length - st0, mode: aloudMode() };
const s0 = speaks().length; await ends(1); await settle(); out.finalRead = speaks().slice(s0).map(c => c.body);
""", glue=_render_glue())
    assert r["say"] == {"goes": ["review"], "state": "speaking", "stops": 0, "mode": "review", "trays": 1}
    assert r["sayRead"] == {"session_id": 7, "key": "t:9"}
    assert r["final"]["goes"] == ["review"] and r["final"]["state"] != "off" and r["final"]["stops"] == 0 and r["final"]["mode"] == "review"
    assert r["finalRead"] == [{"session_id": 7, "key": "t:9"}]


# ---------- Task 8: the phone (its CSS, Talk on the task page, the bar under an opened task) ----------
import subprocess as _sp      # noqa: E402
from pathlib import Path      # noqa: E402

CSS = (Path(__file__).resolve().parent.parent / "factotum" / "web" / "app.css").read_text(encoding="utf-8")
PHONE_TALK = r"""
const pageTalkEl = { innerHTML: '', onclick: null };
const gidP = document.getElementById; document.getElementById = id => id === 'aloud-talk-page' ? pageTalkEl : gidP(id);
"""


def _phone_blocks(css: str) -> str:
    """Every `@media (max-width: 700px) { … }` block of `css`, joined (brackets counted)."""
    out, i = [], 0
    while (i := css.find("@media (max-width: 700px) {", i)) >= 0:
        j, depth = css.index("{", i) + 1, 1
        while depth:
            depth += {"{": 1, "}": -1}.get(css[j], 0)
            j += 1
        out.append(css[i:j])
        i = j
    return "\n".join(out)


def _rules(css: str):
    """(selector, declarations) of every innermost rule of `css`, comments taken out."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    return [(s.strip(), d) for s, d in re.findall(r"([^{}]+)\{([^{}]*)\}", css)]


def test_the_task_page_shows_the_bar_and_talk_sits_in_its_top_row():
    """Task 8: on a phone's task page with nothing held here, Talk is drawn into the page's top row (the slot taskPageHtml puts
    in .pbar, filled by aloudTalkDraw as the header's is); a session in Assist mode sets body.aloud-aok, so the bar shows under the
    page; a Review-mode session, a page token or not, never does (Ruling 11); the remote bar of an Assist session elsewhere does,
    one in Review mode does not, and Talk is not drawn beside a remote bar that offers Take over."""
    bar_slot = _fn("taskPageHtml")
    assert '<span class="talkslot pslot" id="aloud-talk-page"></span>' in bar_slot.split('<div class="pbar">', 1)[1].split("</div>", 1)[0]
    r = _run7(PHONE_TALK + r"""
phoneOn = true; aloud.info = Object.assign({}, INFO_A); ui.tab = 'today'; ui.page = 5; aloudBar();
out.idle = { page: pageTalkEl.innerHTML, header: talkEl.innerHTML, aok: bodyCls.has('aloud-aok') };
await talk({ page: 5 }); aloudBar(); out.assist = { page: pageTalkEl.innerHTML, aok: bodyCls.has('aloud-aok'), hidden: bar.hidden };
await aloudStop('stopped'); aloud.lost = ''; aloud.again = null; aloudBar(); out.after = bodyCls.has('aloud-aok');
await reviewAloud(); ui.page = 5; aloudBar(); out.review = { aok: bodyCls.has('aloud-aok'), mode: aloudMode() }; await aloudStop('stopped');
await reviewAloud(false); aloudBar(); out.reviewOnly = bodyCls.has('aloud-aok'); await aloudStop('stopped');
aloud.lost = ''; aloud.again = null; ui.tab = 'today'; ui.page = 5; aloud.info = Object.assign({}, INFO_A); aloud.remote = null; aloudBar(); out.free = talkEl.innerHTML;
aloud.remote = { id: 9, device: 'Desk', mode: 'assist', focus: null, closed: false }; aloudBar();
out.remote = { aok: bodyCls.has('aloud-aok'), page: pageTalkEl.innerHTML, header: talkEl.innerHTML };
aloud.remote = { id: 9, device: 'Desk', mode: 'review', focus: null, closed: false }; aloudBar(); out.remoteReview = bodyCls.has('aloud-aok');
aloud.remote = { id: 9, device: 'Desk', mode: 'assist', focus: null, closed: true }; aloudBar(); out.closed = { aok: bodyCls.has('aloud-aok'), header: talkEl.innerHTML };
""")
    idle = r["idle"]
    assert 'data-aloud="talk"' in idle["page"] and "aloud-talk" in idle["page"] and 'id="aloud-talk-btn"' not in idle["page"]
    assert 'id="aloud-talk-btn"' in idle["header"] and idle["aok"] is False
    assert r["assist"] == {"page": "", "aok": True, "hidden": False}
    assert r["after"] is False
    assert r["review"] == {"aok": False, "mode": "review"} and r["reviewOnly"] is False
    assert 'data-aloud="talk"' in r["free"]
    assert r["remote"]["aok"] is True and r["remote"]["page"] == "" and r["remote"]["header"] == ""
    assert r["remoteReview"] is False
    assert r["closed"]["aok"] is False and 'data-aloud="talk"' in r["closed"]["header"]


def test_talk_on_the_page_carries_the_microphones_line():
    """Talk's title holds the microphone's line where the browser says one; a refused microphone (with listening on) is said beside
    it as text, since an iPhone shows no title."""
    r = _run7(PHONE_TALK + r"""
phoneOn = true; aloud.info = Object.assign({}, INFO_A); ui.tab = 'today'; ui.page = 5;
aloud.perm = 'granted'; aloudBar(); out.granted = pageTalkEl.innerHTML;
aloud.perm = 'denied'; aloudBar(); out.denied = pageTalkEl.innerHTML;
""")
    assert ALOUD_PERM_GRANTED in r["granted"] and "aloud-denied" not in r["granted"]
    assert '<span class="hint warn aloud-denied">' + ALOUD_PERM_DENIED + "</span>" in r["denied"]


ALOUD_PERM_GRANTED = "This device lets Review aloud use the microphone."
ALOUD_PERM_DENIED = "This device refused the microphone. Allow it in the browser or the phone settings, then start again."


def test_nothing_of_the_voice_sits_at_the_bottom_of_a_phone():
    voice = re.compile(r"\.aloud\b|\.assist\b|#assist\b|\.aloud-talk\b|\.afocus\b|\.arow\b|\.talkslot\b|aloud-aok")
    for sel, decl in _rules(CSS):
        if voice.search(sel):
            assert not re.search(r"position:\s*fixed|(^|[;\s])bottom\s*:", decl), sel
    old = _sp.run(["git", "show", "8fb301c:factotum/web/app.css"], capture_output=True, text=True, cwd=Path(__file__).resolve().parent.parent)
    oldjs = _sp.run(["git", "show", "8fb301c:factotum/web/app.js"], capture_output=True, text=True, cwd=Path(__file__).resolve().parent.parent)
    if old.returncode or oldjs.returncode:
        pytest.skip("8fb301c is not in this checkout")
    bottom = re.compile(r"body\.kb-open|body\.kb-note|body\.fab-on|\.rvbar|\.pagebar|\.bulk\b|\.tray\b")
    # the Calendar tab, stage 2 (2026-11-28): its phone bar joins the bottom rules; it is no part of the voice, and no other line may differ
    calbar = lambda x: "{" in x and all(s.strip().endswith(".calbottom") for s in x.split("{")[0].split(","))
    assert [x for x in CSS.splitlines() if bottom.search(x) and not calbar(x)] == [x for x in old.stdout.splitlines() if bottom.search(x)]
    def fn(src, name):
        i = src.index(f"\n  function {name}(")
        return src[i:src.index("\n  }\n", i)]
    assert fn(JS, "bottomRule") == fn(oldjs.stdout, "bottomRule")


def test_every_target_is_44px_on_a_phone():
    phone = _rules(_phone_blocks(CSS))
    for want in (".assist .arow", ".aloud .afocus", ".assist .afold", ".aloud-talk"):
        decls = [d for s, d in phone if want in [x.strip() for x in s.split(",")] or s.endswith(want)]
        assert any(re.search(r"min-height:\s*44px", d) for d in decls), want


def test_the_page_hides_the_bar_for_a_review_only_session_as_before():
    phone = _phone_blocks(CSS)
    assert "body.page-on .aloud { display: none; }" in phone
    assert "body.page-on.aloud-aok .aloud:not([hidden]) { display: block; }" in phone
    assert phone.index("body.page-on .aloud { display: none; }") < phone.index("body.page-on.aloud-aok .aloud:not([hidden]) { display: block; }")
    for rule in ("body.assist-on aside.rail { display: none; }", "body.page-on #assist { display: none; }"):
        assert rule in phone, rule
    assert re.search(r"\.assist \.alist \{ max-height: 40vh; overflow-y: auto;", phone)
    toggle = next(x for x in _fn("aloudBar").splitlines() if "'aloud-aok'" in x)
    assert "aloudMode() === 'assist'" in toggle or "aloudElsewhere()" in toggle
    assert "aloudAssistOk()" not in toggle.replace("aloudElsewhere()", "")


def test_talk_asks_for_the_microphone_inside_its_tap():
    talk, start = _fn("aloudTalk"), _fn("aloudStart")
    assert "await" not in talk and "aloudStart(opts)" in talk
    first = start.index("await")
    assert -1 < start.index("aloudUnlock();") < first and -1 < start.index("aloudMicAsk();") < first
    r = _run7(r"""
gumFail = Object.assign(new Error('no'), { name: 'NotAllowedError' });
await talk(); await sleep(ALOUD_EAR.echoTailMs + 40); await settle(); out.bar = aloudBarHtml(); out.mic = aloud.mic;
""")
    assert "The microphone was refused: answer by tapping or typing." in r["bar"]


def test_the_wake_lock_is_taken_on_any_tab():
    r = _run7(r"""
const wakes = [], released = [];
navigator.wakeLock = { request: async t => { wakes.push(t); return { release() { released.push(1); return Promise.resolve(); } }; } };
await talk(); await settle(); out.today = { wakes: wakes.slice(), held: !!aloud.wake };
aloudPause('pause'); await settle(); out.paused = { released: released.length, held: !!aloud.wake };
""")
    assert r["today"] == {"wakes": ["screen"], "held": True}
    assert r["paused"] == {"released": 1, "held": False}


def test_the_stack_reads_nothing_new_in_review_mode():
    """Task 7's review, a surviving mutant: new revisions handed to aloudStackRevs in Review mode ask for neither the walk nor
    the strip (its `aloudMode() !== 'assist'` guard)."""
    r = _run7(r"""
await reviewAloud(); const n0 = gets('/api/assistant/walk') + gets('/api/assistant/strip');
aloudStackRevs({ walk: 'w9', strip: 's9', focus: 'f9' }); await settle();
out.gets = gets('/api/assistant/walk') + gets('/api/assistant/strip') - n0; out.mode = aloudMode(); out.token = aloudAssistOk();
""")
    assert r == {"gets": 0, "mode": "review", "token": True}


def test_the_rows_beside_the_stack_take_two_lines_up_to_1599px():
    assert "@media (min-width: 1280px) and (max-width: 1599px) {\n  body.assist-on main:not(.rail-min) .row .main {" in CSS
