"""The assistant, stage 4, Task 5: the page for web lookups, findings and his sources. A lookup's card in the stack (asking, with
Edit question on the page that holds the session; looking, with Stop; failed), the edited question sent through the row's
own token; a finding said only at a gap of this page's Assist-mode session, its heard report at its last clip's end or cut
by a press or a pause; the bar's two new question kinds answered by tap through the say route; finding cards drawn as text
(the stack, Today, a card's page, an opened task) and never on Review; Settings → Web lookups and your sources; Log → What
left; Usage's web line.

The controller is cut out of factotum/web/app.js and run in node with `tests/test_aloud_page.py`'s `STUBS` and `_controller`,
`tests/test_assist_page.py`'s `ASSIST_STUBS` and stack harness and `tests/test_assist_cards_page.py`'s cards harness (all
imported, never edited), the pure helpers beside it, and the lookup and card routes answered by script."""
import json
import re
import subprocess

import pytest

from test_aloud_page import CLAUDE, DEFER, DRAWS, JS, LISTEN, NODE, STUBS, _controller, _fn
from test_assist_page import ASSIST_STUBS, REVIEW_START, ROUTES, STACK, STACK_HELPERS, TIMERS
from test_assist_cards_page import CARD_HELPERS, CARDS, GLUE, PRE

HELPERS = ("findingCardHtml", "lookupCardHtml")
BAD = "<img src=x onerror=alert(1)> &quot; ' \" $&"


def _consts():
    return "\n".join(x for x in JS.splitlines() if x.startswith(("  const LOOKUP_WORD = ", "  const LOOKUP_SAY = ")))


# The lookup routes, the next finding, the edit and the confirm, a finding's note, answered by script over the cards'.
LOOKUPS = r"""
const LQ = 'when does the conference registration close';
const LOOK = (id, state, extra) => Object.assign({ id, state, question: LQ, task: null, card_id: null, error: null, at_once: false, said: [], from_others: [] }, extra || {});
let lookupAnswer = (id, after) => LOOK(id, 'done', { card_id: 9 });
const NEXT = (cid) => ({ card: { id: cid, title: LQ, task: null }, say: 'Your lookup is back. One site says it.', clips: [{ id: 'n' + cid + 'a', part: 'reply', text: 'Your lookup is back.', card: cid }, { id: 'n' + cid + 'b', part: 'reply', text: 'One site says it.', card: cid }], from_others: ['title', 'say'] });
let nextAnswer = () => NEXT(9);
let editAnswer = () => ({ token: 'row-tok' });
let confirmAnswer = body => ({ status: 'sent', lookup: LOOK(3, 'queued') });
let noteAnswer = (id, body) => ({ status: 'staged', key: '4:note-f' + id, task: { id: 4, name: 'Draft' }, say: ['Note staged on Draft. Looked up today, from example org.'] });
const aL = answer;
answer = (path, body) => {
  let m = /^\/api\/lookups\/(\d+)(?:\?after=(\w+))?$/.exec(path); if (m) return lookupAnswer(+m[1], m[2] || null);
  m = /^\/api\/lookups\/(\d+)\/(edit|confirm|cancel)$/.exec(path); if (m) return m[2] === 'edit' ? editAnswer(body) : m[2] === 'confirm' ? confirmAnswer(body) : { state: 'failed' };
  if (/^\/api\/cards\/next\?session_id=\d+$/.test(path)) return nextAnswer();
  if (/^\/api\/cards\?state=waiting&task_id=\d+$/.test(path)) return cardsAnswer();
  m = /^\/api\/cards\/(\d+)\/note$/.exec(path); if (m) return noteAnswer(+m[1], body);
  return aL(path, body);
};
const nexts = () => calls.filter(c => c.path.startsWith('/api/cards/next')).length;
const cardHeards = () => calls.filter(c => /^\/api\/cards\/\d+\/heard$/.test(c.path)).map(c => [c.path, c.body]);
const lookupGets = () => calls.filter(c => /^\/api\/lookups\/\d+(\?|$)/.test(c.path)).map(c => c.path);
const FINDING = (id, extra) => Object.assign({ id, kind: 'finding', state: 'waiting', title: LQ, body: { question: LQ, findings: [{ claim: 'Registration closes on the twelfth of January.', host: 'example.org', path: '/register', date: '2027-01-12', confidence: 'low', disagree: true, basis: 'fetched' }], answered: true, dropped: 0 }, made_at: '2026-11-24T10:00:00Z', rev: 2, said: false, just_said: false }, extra || {});
// A say whose answer names the session's lookup; then a gap moment (a turn whose empty reply ends: the owner's turn).
async function lookupBack(id, extra) { await sleep(ALOUD_EAR.echoTailMs + 40); sayAnswer = assistSay(Object.assign({ lookup: { id, state: 'done' } }, extra || {})); await utter(); await settle(); await sleep(5); await settle(); }
async function gapMoment() { sayAnswer = assistSay(); await sleep(ALOUD_EAR.echoTailMs + 40); await utter(); await settle(); await sleep(5); await settle(); }
const lookupBtn = (act, id) => ({ closest: s => s === '[data-lookup-act]' ? { dataset: { lookupAct: act, lookup: String(id) } } : null });
"""


def _run(body, extra=()):
    if NODE is None:
        pytest.skip("node is not installed")
    helpers = "\n".join(_fn(n) for n in STACK_HELPERS + CARD_HELPERS + GLUE + HELPERS + tuple(extra))
    prelude = DEFER + LISTEN + DRAWS + CLAUDE + ROUTES + REVIEW_START + STACK + CARDS + LOOKUPS
    script = (STUBS + TIMERS + ASSIST_STUBS + PRE + _consts() + "\n" + _controller() + "\n" + helpers + "\n(async () => {\nconst out = {};\n"
              + prelude + body + "\nconsole.log(JSON.stringify(out));\n})().then(() => process.exit(0), e => { console.error(e && e.stack || e); process.exit(1); });\n")
    got = subprocess.run([NODE, "-"], input=script, capture_output=True, text=True, timeout=60)
    assert got.returncode == 0, got.stderr[-3000:]
    return json.loads(got.stdout.strip().splitlines()[-1])


def test_a_finding_is_said_only_in_a_gap():
    r = _run(r"""
await talk(); await sleep(ALOUD_EAR.echoTailMs + 40);
await lookupBack(3);
out.afterAnswer = nexts(); out.polled = lookupGets();      // not at once: its gap was the turn's own end, before the lookup was read
const at = (name, set, unset) => { set(); aloudFindingNow(false); out[name] = nexts(); unset(); };
at('question', () => { aloud.question = { seq: 9, ask: 'Look this up?', kind: 'lookup' }; }, () => { aloud.question = null; });
at('reply', () => { aloud.claude = { seq: 4 }; }, () => { aloud.claude = null; });
at('say', () => { aloud.sayReq = {}; }, () => { aloud.sayReq = null; });
at('playing', () => { aloud.state = 'speaking'; }, () => { aloud.state = 'listening'; });
at('hidden', () => { document.hidden = true; }, () => { document.hidden = false; });
await settle();
aloudPause('pause'); aloudFindingNow(false); await settle(); out.paused = nexts();
await aloudResume(); await settle(); await sleep(5); await settle();
out.resumed = nexts(); out.played = blobs().slice(-1)[0]; out.state = aloud.state;
await ends(2); await sleep(ALOUD_EAR.echoTailMs + 40); await settle(); out.oneAGap = nexts();
await aloudStop('stopped');
// a lookup that came back within seconds of the yes, while the page is in a gap: said at once, with no gap moment after it
lookupAnswer = (id) => LOOK(id, 'done', { card_id: 9, at_once: true });
await talk(); const n0 = nexts(); await lookupBack(4);
out.atOnce = nexts() - n0;
await aloudStop('stopped');
// a Review-mode session never asks for a finding, whatever it was told
await reviewAloud(); aloud.lookups = { list: [LOOK(5, 'done', { card_id: 9 })], said: 0 }; const n1 = nexts();
aloudGapSoon(); aloudFindingNow(true); await settle(); await sleep(5); out.review = nexts() - n1; out.reviewGapT = aloud.gapT;
""")
    assert r["polled"] == ["/api/lookups/3"] and r["afterAnswer"] == 0
    for k in ("question", "reply", "say", "playing", "hidden", "paused"):
        assert r[k] == 0, k
    assert r["resumed"] == 1 and r["played"] == "blob:n9a" and r["state"] == "speaking"
    assert r["oneAGap"] == 1      # the finding's own end is not a second gap
    assert r["atOnce"] == 1
    assert r["review"] == 0 and r["reviewGapT"] is None


def test_heard_only_at_the_last_clips_end_and_cut_on_a_press():
    r = _run(r"""
const run = async (name, f) => { await talk(); await lookupBack(3); await gapMoment(); const n0 = cardHeards().length; await f(); await settle(); out[name] = cardHeards().slice(n0); await aloudStop('stopped'); await settle(); };
await run('ended', async () => { await ends(1); out.mid = cardHeards().length; await sleep(60); await settle(); out.timer = cardHeards().length; await ends(1); });
await run('press', async () => { await ends(1); aloudPress({ type: 'pointerdown', target: node(['button']) }); });
await run('counted', async () => { aloudPress({ type: 'pointerdown', target: node(['button', '#panel [data-act]']) }); });
await run('pause', async () => { aloudPause('pause'); });
await run('twice', async () => { await ends(2); aloudFindingCut(); await settle(); });
// a page that does not hold the session (remote) reports nothing and asks for nothing
aloud.info = Object.assign({}, INFO_A); ui.tab = 'today'; aloud.remote = { id: 9, device: 'Phone', mode: 'assist', focus: null, closed: false };
aloud.lookups = { list: [LOOK(3, 'done', { card_id: 9 })], said: 0 }; const n0 = cardHeards().length, x0 = nexts();
aloudFindingNow(true); aloudTagEnded({ id: 'n9b', part: 'reply', text: 'x', card: 9 }); await settle();
out.remote = { heard: cardHeards().length - n0, next: nexts() - x0 };
""")
    whole = [["/api/cards/9/heard", {"session_id": 7, "page_token": "pt-1", "cut": False}]]
    cut = [["/api/cards/9/heard", {"session_id": 7, "page_token": "pt-1", "cut": True}]]
    assert r["mid"] == 0 and r["timer"] == 0 and r["ended"] == whole
    assert r["press"] == cut and r["counted"] == cut and r["pause"] == cut
    assert r["twice"] == whole      # once: a cut after the end changes nothing
    assert r["remote"] == {"heard": 0, "next": 0}


def test_an_edited_question_is_sent_only_from_the_holding_page():
    r = _run(r"""
let lk = 0; lookupAnswer = (id, after) => { lk++; return after ? new Promise(() => {}) : LOOK(id, 'asking', { from_others: ['question'] }); };
await talk(); await sleep(ALOUD_EAR.echoTailMs + 40);
sayAnswer = assistSay({ lookup: { id: 3, state: 'asking' } }); await utter(); await settle();
out.stack = assistEl.innerHTML;
tap(lookupBtn('edit', 3)); await settle();
out.editing = assistEl.innerHTML; out.draft = (draft.lookupEd || {})['3'];
assistEl.oninput({ target: { dataset: { lookupQ: '3' }, value: 'when does registration for the conference close' } });
tap(lookupBtn('send', 3)); await settle();
out.sent = calls.filter(c => /^\/api\/lookups\/3\/(edit|confirm)$/.test(c.path)).map(c => [c.path, c.body]);
out.after = Object.prototype.hasOwnProperty.call(draft.lookupEd, '3');
// a 409 on the confirm: the server's words on the bar, the box closed and the lookup read again
aloudLookupEdit(3); confirmAnswer = () => fail409('stale'); const g0 = lookupGets().length;
tap(lookupBtn('send', 3)); await settle();
out.stale = { note: aloud.note, reread: lookupGets().length - g0, open: Object.prototype.hasOwnProperty.call(draft.lookupEd, '3') };
await aloudStop('stopped');
// another page (no session held here): no Edit drawn, nothing sent
out.remoteCard = lookupCardHtml(LOOK(3, 'asking'), false, false, LOOKUP_WORD);
draft.lookupEd = { '3': 'x' }; const c0 = calls.length;
aloudLookupEdit(3); await aloudLookupSend(3); await aloudLookupStop(3); out.remoteCalls = calls.length - c0;
// a session held here in Review mode (with its page token): no lookup is edited, sent or stopped from it
await reviewAloud(); draft.lookupEd = { '3': 'x' }; const c1 = calls.length;
aloudLookupEdit(3); await aloudLookupSend(3); await aloudLookupStop(3); out.reviewCalls = calls.filter((c, i) => i >= c1 && /^\/api\/lookups\//.test(c.path)).length;
""")
    assert 'data-lookup-act="edit"' in r["stack"] and "Look this up?" in r["stack"] and 'data-others="question"' in r["stack"]
    assert 'id="lookup-q-3"' in r["editing"] and 'data-lookup-act="send"' in r["editing"]
    assert r["draft"] == "when does the conference registration close"
    assert r["sent"] == [["/api/lookups/3/edit", {"session_id": 7, "page_token": "pt-1"}],
                         ["/api/lookups/3/confirm", {"token": "row-tok", "question": "when does registration for the conference close"}]]
    assert r["after"] is False
    assert r["stale"]["reread"] == 1 and r["stale"]["open"] is False and r["stale"]["note"]
    assert 'data-lookup-act' not in r["remoteCard"] and "Look this up?" in r["remoteCard"]
    assert r["remoteCalls"] == 0 and r["reviewCalls"] == 0


def test_a_lookups_older_answer_never_overwrites_a_newer():
    r = _run(r"""
lookupAnswer = (id, after) => later('/lk' + id + (after ? ':' + after : ''));
await talk();
aloudLookupSeen({ id: 3, state: 'asking' }); aloudLookupSeen({ id: 4, state: 'asking' }); await settle();
out.outstanding = aloud.lookupReq && aloud.lookupReq.id;
pending['/lk4'][0](LOOK(4, 'asking')); await settle();
pending['/lk3'][0](LOOK(3, 'done', { card_id: 9, at_once: true })); await settle();
out.ids = aloud.lookups.list.map(l => [l.id, l.state]); out.next = nexts(); out.again = Object.keys(pending).filter(k => k.startsWith('/lk4:'));
await aloudStop('stopped'); pending['/lk4:asking'][0](LOOK(4, 'done', { card_id: 9 })); await settle();
out.after = aloud.lookups;
""")
    assert r["outstanding"] == 4
    assert r["ids"] == [[4, "asking"]] and r["next"] == 0 and r["again"] == ["/lk4:asking"]
    assert r["after"] is None


def test_the_bar_answers_lookup_and_note_questions_by_tap_through_the_say_route():
    r = _run(r"""
out.bars = {}; out.taps = {};
for (const kind of ['lookup', 'note']) {
  await talk(); await sleep(ALOUD_EAR.echoTailMs + 40);
  sayAnswer = assistSay({ question: { seq: 5, ask: 'Look this up on the web? “a question”. Yes or no.', kind, from_others: ['question'] } });
  await utter(); await settle();
  out.bars[kind] = aloudBarHtml();
  sayAnswer = assistSay(); aloudAnswerTap(kind === 'lookup'); await settle();
  out.taps[kind] = says().slice(-1)[0];
  await aloudStop('stopped');
}
""")
    for kind, yes in (("lookup", "yes"), ("note", "no")):
        assert 'data-aloud="yes"' in r["bars"][kind] and 'data-aloud="no"' in r["bars"][kind]
        t = r["taps"][kind]
        assert t["answer"] == yes and t["question"] == 5 and t["session_id"] == 7


def test_hostile_claims_titles_and_egress_rows_are_drawn_as_text():
    r = _run(r"""
const B = %s;
const f = FINDING(9, { title: B, body: { question: B, findings: [{ claim: B, host: B, path: B, date: B, confidence: 'low', disagree: true, basis: B }], answered: true, dropped: 0 } });
out.finding = findingCardHtml(f, 9, LOOKUP_WORD, 4);
out.lookup = lookupCardHtml(LOOK(3, 'asking', { question: B, from_others: ['question'] }), true, false, LOOKUP_WORD);
out.failed = lookupCardHtml(LOOK(3, 'failed', { question: B, said: [B] }), true, false, LOOKUP_WORD);
out.left = whatLeftHtml([{ id: 1, at: '2026-11-24T10:00:00Z', kind: 'lookup', dest: B, what: B, confirmed_by: 'tap', ref: 'l:3', ok: 1 }, { id: 2, at: B, kind: B, dest: B, what: B, confirmed_by: B, ref: B, ok: 0 }], LOOKUP_WORD, LOOKUP_SAY, 7);
out.sources = sourcesSettingsHtml({ effective: { 'assistant.allowed': { s1: { enabled: true, tools: [B], cap: 4000 } } }, assistant_sources: [{ id: 's1', label: B, host: B, read_tools: [B, 'search'], found: [B], refused: [], problem: B }] }, B);
out.strip = stackExchangeHtml({ heard: 'what did I note', said: 'Here it is.', reading: B, not_said: [], chips: [] }, ALOUD_STRIP);
aloud.cards = [f]; aloud.info = Object.assign({}, INFO_A); foldsS['today:cards'] = false; out.today = cardsSection('today'); ui.card = 9; out.page = cardsSection('page');
await talk(); sayAnswer = assistSay({ question: { seq: 5, ask: B, kind: 'lookup', from_others: ['question'] } }); await sleep(ALOUD_EAR.echoTailMs + 40); await utter(); await settle(); out.bar = aloudBarHtml();
""" % json.dumps(BAD), extra=("whatLeftHtml", "sourcesSettingsHtml"))
    for k in ("finding", "lookup", "failed", "left", "sources", "strip", "today", "page", "bar"):
        html = r[k]
        assert "<img" not in html and "&lt;img src=x onerror=alert(1)&gt;" in html, k
        assert "&amp;quot;" in html and '" $&amp;' not in html, k
    f = r["finding"]
    assert "href" not in f and 'data-others="claim"' in f and "“&lt;img" in f and "not sure · other sites disagree" in f
    assert 'data-card-act="note"' in f and 'data-card-act="note-focus"' in f and 'data-task="4"' in f and 'data-rev="2"' in f and "just read" in f
    assert 'data-card-act="accept"' in f and ">Keep<" in f and 'data-card-act="discard"' in f and "Create" not in f
    assert "Create" not in r["today"] and "afinding" in r["today"] and "afinding" in r["page"]
    assert "href" not in r["left"] and 'data-others="what"' in r["left"] and "your tap" in r["left"] and "not sent" in r["left"]


def test_settings_sources_and_log_what_left():
    r = _run(r"""
const ST = { effective: { 'assistant.web.enabled': true, 'assistant.web.fetch': false, 'claude.budgets_usd.lookup': 0.15, 'claude.lookup.model': 'sonnet',
  'assistant.allowed': { notes: { enabled: true, tools: ['search'], cap: 6000 } } },
  assistant_sources: [{ id: 'notes', label: 'My notes', host: 'notes.example.org', read_tools: ['search', 'read'], found: ['search'], refused: [], problem: null },
                      { id: 'wiki', label: 'Wiki', host: 'wiki.example.org', read_tools: ['get'], found: [], refused: [], problem: "The source's token is not set in .env." }] };
out.html = sourcesSettingsHtml(ST, '');
out.none = sourcesSettingsHtml({ effective: {}, assistant_sources: [] }, '');
// a source's controls: assistant.allowed built again from what they show, saved alone; a 400's sentence kept for Settings
const el = (ds, extra) => Object.assign({ dataset: ds, checked: false, value: '' }, extra || {});
const ctl = [el({ src: 'notes', srcOn: '' }, { checked: false }), el({ src: 'notes', srcTool: 'search' }, { checked: true }), el({ src: 'notes', srcTool: 'read' }), el({ src: 'notes', srcCap: '' }, { value: '8000' })];
const root = { querySelectorAll: s => s === '[data-src-on]' ? ctl.slice(0, 1) : s === '[data-src-tool]' ? ctl.slice(1, 3) : s === '[data-src-cap]' ? ctl.slice(3) : [] };
out.next = sourcesAllowedFrom(root, ST, 'notes');
let put = null; answer = (path, body) => { if (path === '/api/settings') { put = body; const e = new Error('400'); e.status = 400; e.detail = 'A cap is from 1,000 to 20,000 characters.'; throw e; } return {}; };
globalThis.settings = ST; ui.tab = 'settings';
globalThis.heldSettingsBox = () => null; globalThis.restoreSettingsBox = () => {};
await sourcesSave(out.next); out.put = put; out.problem = srcProblem; out.shown = sourcesSettingsHtml(ST, srcProblem);
""", extra=("sourcesSettingsHtml", "sourcesAllowedFrom", "sourcesSave"))
    h = r["html"]
    for key in ("assistant.web.enabled", "assistant.web.fetch", "claude.budgets_usd.lookup", "claude.lookup.model"):
        assert f'data-key="{key}"' in h, key
    assert '<select id="s-claude.lookup.model" data-key="claude.lookup.model"' in h and 'value="sonnet" selected' in h
    assert h.index("assistant.web.enabled") < h.index("assistant.web.fetch")      # Read whole pages under Web lookups
    assert 'data-src="notes" data-src-tool="search" checked' in h and 'data-src="notes" data-src-tool="read" disabled' in h
    assert 'data-src="notes" data-src-on checked' in h and 'data-src-cap min="1000" max="20000"' in h and 'value="6000"' in h
    assert "My notes" in h and "notes.example.org" in h and "The source's token is not set in .env." in h
    assert "No sources are declared in the config file." in r["none"]
    assert r["next"] == {"notes": {"enabled": False, "tools": ["search"], "cap": 8000}}
    assert r["put"] == {"values": {"assistant.allowed": {"notes": {"enabled": False, "tools": ["search"], "cap": 8000}}}}
    assert r["problem"] == "A cap is from 1,000 to 20,000 characters." and 'id="src-problem"' in r["shown"] and r["problem"] in r["shown"]
    # Log → What left: the sixth view
    log = _fn("renderLog")
    views = re.findall(r"\['(\w+)', [^\]]*\]", log[log.index("const views"):log.index("\n", log.index("const views"))])
    assert views == ["timeline", "changes", "runs", "all", "usage", "left"] and "LOOKUP_WORD.whatLeft" in log and "whatLeftBody()" in log
    assert "'usage', 'left'].includes(v)" in JS
    from factotum import config as C
    assert C.MINIMA["claude.budgets_usd.lookup"] == 0.05 and "claude.lookup.model" in C.FREE_MODELS
    # Usage: the web lookups' line, and that a search's fee may not be in the figure
    u = _run(r"""
const u = { days: 7, total: { runs: 2, cost_usd: 0.2 }, today: { cost_usd: 0.1 }, by_day: [{ day: '2026-11-24', cost_usd: 0.2, runs: 2 }],
  features: [{ feature: 'Web lookups', runs: 2, failed: 0, cost_usd: 0.2, seconds: 30, input_tokens: 1, output_tokens: 1, cache_read_tokens: 0, cache_write_tokens: 0, searches: 3, fetches: 2, note: 'search_fee_unknown' }], sessions: [] };
out.html = usageHtml(u);
const plain = JSON.parse(JSON.stringify(u)); delete plain.features[0].note; out.plain = usageHtml(plain);
""", extra=("usageMoney", "usageCount", "usageTime", "usageDay", "usageSwitchHtml", "usageCost", "usageSessionsHtml", "usageHtml"))
    assert "Web lookups: 3 searches, 2 pages read. A search's fee may not be in this figure." in u["html"]
    assert "search's fee" not in u["plain"]


def test_findings_never_on_review_and_review_aloud_unchanged():
    r = _run(r"""
await talk(); aloud.cards = [CARD(5, 'Water the plants'), FINDING(9)];
aloud.lookups = { list: [LOOK(3, 'asking')], said: 0 };
ui.tab = 'today'; out.today = aloudStack();
ui.tab = 'review'; out.review = aloudStack();
""")
    assert "afinding" in r["today"] and "alookup" in r["today"] and "Water the plants" in r["today"]
    assert "afinding" not in r["review"] and "alookup" not in r["review"] and "Water the plants" in r["review"]
    for name in ("renderReview", "reviewShown", "navHtml", "taskItemHtml", "cardItemHtml", "listHtml", "rvEditHtml"):
        src = _fn(name)
        for word in ("findingCardHtml", "lookupCardHtml", "taskFindingsHtml", "aloudOutsideHtml", "cardsSection"):
            assert word not in src, (name, word)
    assert "taskFindingsHtml" not in _fn("rvEditHtml")
    # a Review-mode session (token or not) never asks for a finding nor polls a lookup: every new step is gated on Assist mode
    for fn in ("aloudGap", "aloudGapSoon", "aloudLookupSeen", "aloudLookupEdit", "aloudLookupSend", "aloudLookupStop"):
        assert "aloudElsewhere()" in _fn(fn), fn


def test_the_opened_tasks_findings_are_read_once_and_never_on_review():
    js = "\n".join(_fn(n) for n in ("taskFindingsHtml", "taskFindingsGet"))
    r = _run(r"""
globalThis.swapped = []; globalThis.swapDetail = id => swapped.push(id);
const taskFindings = new Map();
""" + js + r"""
aloud.info = Object.assign({}, INFO_A); ui.tab = 'today';
cardsAnswer = () => ({ cards: [FINDING(9), CARD(5, 'x')], from_others: ['title', 'body'] });
out.first = taskFindingsHtml(5); await settle();
out.task = taskFindingsHtml(5); out.gets = calls.filter(c => c.path === '/api/cards?state=waiting&task_id=5').length;
ui.tab = 'review'; out.review = taskFindingsHtml(5);
aloud.info = Object.assign({}, INFO_A, { assist: false }); ui.tab = 'today'; out.off = taskFindingsHtml(6); out.offGets = calls.filter(c => c.path.includes('task_id=6')).length;
""")
    assert r["first"] == "" and r["gets"] == 1 and "afinding" in r["task"] and "Water" not in r["task"]
    assert r["review"] == "" and r["off"] == "" and r["offGets"] == 0


def test_the_outside_words_pass_the_forbidden_words_check():
    word = next(x for x in JS.splitlines() if x.startswith("  const LOOKUP_WORD = "))
    say = next(x for x in JS.splitlines() if x.startswith("  const LOOKUP_SAY = "))
    for line in (word, say):
        for bad in ("blocked", "dependency", "dependencies"):
            assert bad not in line.lower()
    brief = {"looking": "Looking up", "asking": "Look this up?", "edit": "Edit question", "send": "Look up", "cancel": "Stop",
             "failed": "Did not finish", "note": "Add as note", "noteFocus": "Add to the focus", "keep": "Keep", "discard": "Discard",
             "reading": "Reading {label}…", "whatLeft": "What left", "noSources": "No sources are declared in the config file."}
    for k, v in brief.items():
        assert f" {k}: '{v}'" in word, k
    for k in ("own_words", "said", "tap", "own_source", "page_tap"):
        assert f" {k}: '" in say, k
    css = (__import__("pathlib").Path(__file__).resolve().parent.parent / "factotum" / "web" / "app.css").read_text(encoding="utf-8")
    assert ".alookup" in css and ".afind" in css and ".srcrow" in css and ".eleft" in css


# --- the fix pass (2026-11-24) ---------------------------------------------------------------------------------------------

def test_no_finding_starts_while_he_is_speaking():
    """F-PAGE-1 of the whole-stage review: an utterance under way (the detector counted speech, or its start was seen) is no
    gap, so a finding that came back at once never starts over his sentence; once it is over, the gap is there again."""
    r = _run(r"""
await talk(); await sleep(ALOUD_EAR.echoTailMs + 40);
await lookupBack(3);
const n0 = nexts();
aloud.speech = 2; out.speech = aloudGap(); aloudFindingNow(true); await settle(); out.speechNext = nexts() - n0; aloud.speech = 0;
aloud.uttFront = 't:4'; out.front = aloudGap(); aloudFindingNow(true); await settle(); out.frontNext = nexts() - n0; aloud.uttFront = null;
out.quiet = aloudGap(); aloudFindingNow(true); await settle(); out.quietNext = nexts() - n0;
""")
    assert (r["speech"], r["speechNext"], r["front"], r["frontNext"]) == (False, 0, False, 0)
    assert r["quiet"] is True and r["quietNext"] == 1


def test_a_finding_read_in_a_turn_and_cut_by_a_counted_press_is_said_not_heard():
    """PM6 of the whole-stage review (Planner's call 12): a finding read as a turn's reply ("what's waiting") and cut by a press
    the server counts reports `cut: true`, or "add that to the task" would stage at once on a finding he did not hear."""
    r = _run(r"""
await talk(); await sleep(ALOUD_EAR.echoTailMs + 40);
sayAnswer = assistSay({ reply: [{ id: 'w1', part: 'reply', text: 'Your lookup is back.', card: 9 }, { id: 'w2', part: 'reply', text: 'One site says it.', card: 9 }] });
await utter(); await settle(); await sleep(RV_SETTLE_MS + 30);
aloud.cards = [FINDING(9)];
aloudPress({ type: 'pointerdown', target: node(['button', '[data-press]']) }); await settle();
out.heard = cardHeards();
""")
    assert r["heard"] == [["/api/cards/9/heard", {"session_id": 7, "page_token": "pt-1", "cut": True}]]
