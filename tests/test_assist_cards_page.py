"""The assistant, stage 3, Task 5: the page. The bar's line while a list steps (Next, Back, Keep going, the earbuds), the
holding place's cards (the stack's Waiting block, Today's "From the assistant", a card's page at /c/<id>), Create / Edit /
Discard and Undo with the card's rev, and a card's heard report, only from the page that holds the session.

The controller is cut out of factotum/web/app.js and run in node with `tests/test_aloud_page.py`'s `STUBS` and
`tests/test_assist_page.py`'s `ASSIST_STUBS` and stack harness (imported, never edited), the cards' pure markup helpers and the
three glue functions beside it, and the card and walk routes answered by script."""
import json
import re
import subprocess
from pathlib import Path

import pytest

from test_aloud_page import CLAUDE, DEFER, DRAWS, JS, LISTEN, NODE, STUBS, _controller, _fn
from test_assist_page import ASSIST_STUBS, REVIEW_START, ROUTES, STACK, STACK_HELPERS, TIMERS, _interpolations

CARD_HELPERS = ("cardsListHtml", "cardHtml", "cardsTodayHtml", "cardPageHtml", "cardDraftOf")
GLUE = ("cardsSection", "wireCards", "cardsReload")

# What the controller and the glue reach outside it for cards: load(), openCard(), the page's projects, the editor's draft,
# the card's page id, history.back(); recorded.
PRE = r"""
const loads = [], cardsOpened = [], backs = [];
function load() { loads.push(1); }
function openCard(id) { cardsOpened.push(id); }
const data = { projects: ['Home', 'Studio'] };
draft.cardEd = {};
ui.card = null;
const history = { back() { backs.push(1); } };
"""

# The holding place's routes and the walk's move, answered by script over the stack's.
CARDS = r"""
const CARD = (id, title, extra) => Object.assign({ id, kind: 'task', state: 'waiting', title, body: { name: title, due: '2026-11-28', project: 'Home' },
  made_at: '2026-11-24T10:00:00Z', rev: 1, said: false, just_said: false }, extra || {});
let cardsAnswer = () => ({ cards: [CARD(5, 'Water the plants'), CARD(6, 'Book the dentist', { rev: 3, just_said: true })], from_others: ['title', 'body'] });
let actAnswer = (id, act, body) => act === 'accept' ? { status: 'made', task_id: 900 + id, batch_id: 77, card: CARD(id, 'x', { state: 'accepted', rev: body.rev + 1 }), reminder_not_set: false }
  : act === 'discard' ? { card: CARD(id, 'x', { state: 'discarded', rev: body.rev + 1 }) } : act === 'undo' ? { status: 'undone', card: CARD(id, 'x', { rev: body.rev + 1 }), undone_batch: null }
  : { heard: true, why: null };
const LFOCUS = n => ({ walk_id: 60, kind: 'list', key: 't:' + (4 + n), task_id: 4 + n, token: '60.' + n, how: 'step', heard: false, n, pending: false });
let moveAnswer = (id, body) => ({ status: 'ok', focus: LFOCUS(4), clips: [{ id: 'm4', part: 'reply', text: 'Fourth.', focus: '60.4' }] });
const throwing = (status, extra) => { const e = new Error(String(status)); e.status = status; Object.assign(e, extra || {}); throw e; };
const aK = answer;
answer = (path, body) => {
  if (path === '/api/cards?state=waiting') return cardsAnswer();
  const c = /^\/api\/cards\/(\d+)\/(accept|discard|undo|heard)$/.exec(path); if (c) return actAnswer(+c[1], c[2], body);
  const m = /^\/api\/assistant\/walk\/(\d+)\/move$/.exec(path); if (m) return moveAnswer(+m[1], body);
  return aK(path, body);
};
const cardGets = () => calls.filter(c => c.path === '/api/cards?state=waiting').length;
const cardPosts = () => calls.filter(c => /^\/api\/cards\/\d+\//.test(c.path)).map(c => [c.path, c.body]);
const moves = () => calls.filter(c => /\/move$/.test(c.path)).map(c => [c.path, c.body]);
const STEP = (extra) => Object.assign(walkOf(WORK), { id: 60, cursor_n: 3, stepping: true, state: 'item', counts: { total: 12, left: 9, looked: 3, cap: 20 } }, extra || {});
const stepBtn = k => ({ closest: s => s === '[data-aloud^="step-"]' ? { dataset: { aloud: k } } : null });
const cardBtn = (act, id) => ({ dataset: { cardAct: act, card: String(id) } });
// Talk, then the revisions of a say move the cards' revision: the cards are read (the Waiting block).
async function talkWithCards() {
  await talk(); await sleep(ALOUD_EAR.echoTailMs + 40);
  sayAnswer = assistSay({ revs: { strip: 'a', walk: 'b', focus: 'c', cards: 'k1' } }); await utter(); await settle();
}
"""


def _run(body):
    if NODE is None:
        pytest.skip("node is not installed")
    helpers = "\n".join(_fn(n) for n in STACK_HELPERS + CARD_HELPERS + GLUE)
    prelude = DEFER + LISTEN + DRAWS + CLAUDE + ROUTES + REVIEW_START + STACK + CARDS
    script = (STUBS + TIMERS + ASSIST_STUBS + PRE + _controller() + "\n" + helpers + "\n(async () => {\nconst out = {};\n" + prelude + body
              + "\nconsole.log(JSON.stringify(out));\n})().then(() => process.exit(0), e => { console.error(e && e.stack || e); process.exit(1); });\n")
    got = subprocess.run([NODE, "-"], input=script, capture_output=True, text=True, timeout=60)
    assert got.returncode == 0, got.stderr[-3000:]
    return json.loads(got.stdout.strip().splitlines()[-1])


def test_the_bar_while_stepping_and_its_buttons():
    r = _run(r"""
walkAnswer = () => STEP({ cursor_n: 4 });
await talk(); await sleep(ALOUD_EAR.echoTailMs + 40);
aloud.walk = STEP({ cursor_n: 9 }); aloud.focus = LFOCUS(3); aloudBar();      // the walk read says the list moved on; the page drew item 3
out.line = aloudBarHtml(); out.wired = typeof bar.onclick;
aloudStepClick({ target: stepBtn('step-next') }); await settle();
out.next = moves().slice(-1)[0]; out.focus = aloud.focus && aloud.focus.key; out.played = blobs().slice(-1)[0];
aloud.walk = STEP({ cursor_n: 4 }); aloudStepClick({ target: stepBtn('step-back') }); await settle(); out.back = moves().slice(-1)[0];
const g0 = gets('/api/assistant/walk'), m0 = moves().length, f0 = aloud.focus;
moveAnswer = () => fail409('moved'); aloudStepClick({ target: stepBtn('step-next') }); await settle();
out.moved = { note: aloud.note, reread: gets('/api/assistant/walk') - g0, sent: moves().length - m0, focus: aloud.focus === f0 };
moveAnswer = (id, body) => ({ status: 'ok', focus: LFOCUS(4), clips: [] });
aloud.walk = STEP({ state: 'checkpoint', cursor_n: null }); aloud.focus = null; out.pause = aloudBarHtml();
aloudStepClick({ target: stepBtn('step-continue') }); await settle(); out.cont = moves().slice(-1)[0];
aloud.walk = STEP({ state: 'end' }); out.end = aloudBarHtml(); const m1 = moves().length; aloudStepClick({ target: stepBtn('step-next') }); await settle(); out.endSent = moves().length - m1;
aloud.walk = STEP({ stepping: false }); aloud.focus = LFOCUS(3); out.notStepping = aloudStepHtml();
aloud.walk = STEP(); aloud.focus = FOCUS5; out.elsewhere = aloudStepHtml();
""")
    line = r["line"]
    assert "Going through overdue: 3 of 12" in line and 'data-aloud="step-next" data-press>Next<' in line and 'data-aloud="step-back" data-press>Back<' in line
    assert r["wired"] == "function"
    assert r["next"] == ["/api/assistant/walk/60/move", {"session_id": 7, "to": "next", "from": "t:7", "page_token": "pt-1"}]
    assert r["focus"] == "t:8" and r["played"] == "blob:m4"
    assert r["back"] == ["/api/assistant/walk/60/move", {"session_id": 7, "to": "back", "from": "t:8", "page_token": "pt-1"}]
    assert r["moved"] == {"note": "That row moved before the tap: nothing changed.", "reread": 1, "sent": 1, "focus": True}
    assert "Keep going" in r["pause"] and "Looked at 3 in overdue" in r["pause"] and "step-next" not in r["pause"]
    assert r["cont"] == ["/api/assistant/walk/60/move", {"session_id": 7, "to": "continue", "page_token": "pt-1"}]
    assert "End of the list" in r["end"] and "step-" not in r["end"] and r["endSent"] == 0
    assert r["notStepping"] == "" and "Going through overdue" in r["elsewhere"] and "step-next" not in r["elsewhere"]


def test_a_walk_answer_whose_step_line_changed_redraws_the_bar_once():
    r = _run(r"""
await talk(); await sleep(ALOUD_EAR.echoTailMs + 40); await settle();
aloud.walk = STEP({ state: 'checkpoint', cursor_n: null }); aloud.focus = null; aloudBar();
out.before = bar.innerHTML;
const realBar = aloudBar; let barN = 0;
aloudBar = function () { barN++; return realBar.apply(this, arguments); };
walkAnswer = () => STEP({ cursor_n: 1 }); aloud.focus = LFOCUS(1);
aloudWalkGet(); await settle();
out.changed = barN; out.after = bar.innerHTML;
barN = 0; aloudWalkGet(); await settle(); out.same = barN;
aloudBar = realBar;
""")
    assert "Keep going" in r["before"] and "Looked at 3 in overdue" in r["before"]
    assert r["changed"] == 1
    assert "Keep going" not in r["after"] and "Going through overdue: 1 of 12" in r["after"]
    assert r["same"] == 0


def test_the_bar_draws_no_step_line_in_review_mode():
    r = _run(r"""
await reviewAloud(); aloud.walk = STEP(); aloud.focus = LFOCUS(3);
out.html = aloudBarHtml(); out.wired = !!bar.onclick; aloudStepClick({ target: stepBtn('step-next') }); await settle(); out.moves = moves().length;
""")
    assert "Going through" not in r["html"] and r["wired"] is False and r["moves"] == 0


def test_earbuds_step_while_stepping():
    r = _run(r"""
lsStore['factotum.aloud.earbud'] = '1';
const h = navigator.mediaSession.handlers;
await talk({ page: 5 }); await ends(1); await sleep(ALOUD_EAR.echoTailMs + 40);
const f0 = speaks().filter(c => c.body.say === 'focus').length, k0 = keydowns.length;
h.nexttrack(); await settle(); out.offNext = { moves: moves().length, keys: keydowns.length - k0 };
h.previoustrack(); await settle(); out.offPrev = { moves: moves().length, focusSaid: speaks().filter(c => c.body.say === 'focus').length - f0 };
await ends(1); await sleep(ALOUD_EAR.echoTailMs + 40);
aloud.walk = STEP(); aloud.focus = LFOCUS(3);
h.nexttrack(); await settle(); out.next = moves().slice(-1)[0];
await ends(1); await sleep(ALOUD_EAR.echoTailMs + 40);
aloud.walk = STEP({ cursor_n: 4 }); h.previoustrack(); await settle(); out.prev = moves().slice(-1)[0];
""")
    assert r["offNext"] == {"moves": 0, "keys": 0} and r["offPrev"] == {"moves": 0, "focusSaid": 1}
    assert r["next"][1] == {"session_id": 7, "to": "next", "from": "t:7", "page_token": "pt-1"}
    assert r["prev"][1] == {"session_id": 7, "to": "back", "from": "t:8", "page_token": "pt-1"}


def test_the_waiting_block_and_its_cards():
    r = _run(r"""
await talkWithCards(); out.html = assistEl.innerHTML; out.gets = cardGets();
const g0 = cardGets(); sayAnswer = assistSay({ revs: { strip: 'a', walk: 'b', focus: 'c', cards: 'k1' } }); await sleep(ALOUD_EAR.echoTailMs + 40); await utter(); await settle(); out.same = cardGets() - g0;
tap(cardBtn('edit', 5) && { closest: s => s === '[data-card-act]' ? cardBtn('edit', 5) : null }); await settle(); out.opened = cardsOpened.slice();
sayAnswer = assistSay({ revs: { strip: 'a', walk: 'b', focus: 'c', cards: 0 } }); await sleep(ALOUD_EAR.echoTailMs + 40); const g1 = cardGets(); await utter(); await settle();
out.none = { gets: cardGets() - g1, html: assistEl.innerHTML.includes('acard') };
await aloudStop('stopped');
await reviewAloud(); aloud.cards = [CARD(5, 'Water the plants')]; out.review = aloudStack(); out.reviewGets = cardGets();
""")
    html = r["html"]
    assert r["gets"] == 1 and "Waiting · 2" in html and html.count('data-card-act="accept"') == 2 and html.count('data-card-act="edit"') == 2
    assert html.count('data-card-act="discard"') == 2 and html.count("just read") == 1
    six = html[html.index('data-card-id="6"'):]
    assert "just read" in six and "just read" not in html[html.index('data-card-id="5"'):html.index('data-card-id="6"')]
    assert "“Water the plants”" in html and "2026-11-28 · Home" in html
    assert r["same"] == 0 and r["opened"] == [5]
    assert r["none"] == {"gets": 0, "html": False}
    assert "acard" not in r["review"] and "Waiting" not in r["review"]


def test_create_edit_and_discard_send_the_rev():
    r = _run(r"""
aloud.info = Object.assign({}, INFO_A); await aloudCardsGet(); await settle();
const draftOf = cardDraftOf(aloud.cards[0], { name: 'Water the plants', due: '2026-11-30', project: 'Home' });
out.draft = draftOf;
const p1 = aloudCardAct(5, 'accept', draftOf), p2 = aloudCardAct(5, 'accept', draftOf); out.ok = [await p1, await p2]; await settle();
out.accept = cardPosts().slice(-1)[0]; out.n1 = cardPosts().length; out.toast = toasts.slice(-1)[0]; out.loads = loads.length;
await aloudCardAct(6, 'discard'); await settle(); out.discard = cardPosts().slice(-1)[0]; out.toast2 = toasts.slice(-1)[0];
await aloudCardUndo(6, 4); await settle(); out.undo = cardPosts().slice(-1)[0];
const g0 = cardGets(); actAnswer = () => throwing(409, { body: { detail: 'That card changed just now, so nothing was done.', why: 'stale' } });
out.refused = await aloudCardAct(5, 'discard'); await settle(); out.stale = { toast: toasts.slice(-1)[0], reread: cardGets() - g0 };
actAnswer = () => throwing(409, { body: { detail: 'That task was changed since it was added, so it was not taken back. Undo it in its History.', why: 'changed' } });
await aloudCardUndo(5, 2); await settle(); out.changed = toasts.slice(-1)[0];
const src = aloudCardAct.toString(); out.undoInToast = /run: \(\) => aloudCardUndo\(id, after\)/.test(src);
""")
    assert r["draft"] == {"due": "2026-11-30"}
    assert r["ok"] == [True, False] and r["n1"] == 1      # a second tap while the first is on its way sends nothing
    assert r["accept"] == ["/api/cards/5/accept", {"rev": 1, "device": "Chrome on Linux", "draft": {"due": "2026-11-30"}}]
    assert r["toast"] == "Created Task-905" and r["loads"] == 1
    assert r["discard"] == ["/api/cards/6/discard", {"rev": 3, "device": "Chrome on Linux"}] and r["toast2"] == "Discarded"
    assert r["undo"] == ["/api/cards/6/undo", {"rev": 4}]
    assert r["refused"] is False and r["stale"] == {"toast": "That card changed just now, so nothing was done.", "reread": 1}
    assert r["changed"].startswith("That task was changed since it was added") and r["undoInToast"] is True


def test_a_card_heard_report_only_from_the_holding_page():
    r = _run(r"""
const cardClips = [{ id: 'c1', part: 'reply', text: 'I have put that on a card.', card: 6 }, { id: 'c2', part: 'reply', text: 'Say accept to add it.', card: 6 }];
const heardCards = () => calls.filter(c => /^\/api\/cards\/\d+\/heard$/.test(c.path)).map(c => [c.path, c.body]);
await talk(); await sleep(ALOUD_EAR.echoTailMs + 40);
sayAnswer = assistSay({ reply: cardClips }); await utter(); await settle();
await ends(1); out.mid = heardCards().length;
await sleep(60); out.timer = heardCards().length;
await ends(1); out.end = heardCards();
await sleep(ALOUD_EAR.echoTailMs + 40); sayAnswer = assistSay({ reply: cardClips }); await utter(); await settle(); await ends(2); out.again = heardCards().length;
await sleep(ALOUD_EAR.echoTailMs + 40); sayAnswer = assistSay({ reply: [{ id: 'c3', part: 'reply', text: 'A card.', card: 7 }] }); await utter(); await settle();
aloudPause('pause'); await settle(); out.paused = heardCards().length;
await aloudStop('stopped');
await reviewAloud(false); aloud.queue = cardClips.slice(); aloudTagEnded(cardClips[1]); out.reviewOnly = heardCards().length; await aloudStop('stopped');
aloud.remote = { id: 9, device: 'Phone', mode: 'assist', focus: null, closed: false }; aloudTagEnded(cardClips[1]); out.remote = heardCards().length;
""")
    assert r["mid"] == 0 and r["timer"] == 0
    assert r["end"] == [["/api/cards/6/heard", {"session_id": 7, "page_token": "pt-1"}]]
    assert r["again"] == 1      # once per card
    assert r["paused"] == 1 and r["reviewOnly"] == 1 and r["remote"] == 1


def test_a_card_cut_by_a_press_the_server_counts_is_heard_and_by_any_other_is_not():
    r = _run(r"""
const heardCards = () => calls.filter(c => /^\/api\/cards\/\d+\/heard$/.test(c.path)).length;
await talk(); await sleep(ALOUD_EAR.echoTailMs + 40);
sayAnswer = assistSay({ reply: [{ id: 'c1', part: 'reply', text: 'A card.', card: 6 }, { id: 'c2', part: 'reply', text: 'Say accept.', card: 6 }] });
await utter(); await settle();
aloudPress({ type: 'pointerdown', target: node(['button']) }); await settle(); out.plain = heardCards();
await sleep(ALOUD_EAR.echoTailMs + 40); sayAnswer = assistSay({ reply: [{ id: 'c4', part: 'reply', text: 'A card.', card: 8 }, { id: 'c5', part: 'reply', text: 'Say accept.', card: 8 }] });
await utter(); await settle(); await sleep(RV_SETTLE_MS + 30);
aloudPress({ type: 'pointerdown', target: node(['button', '[data-press]']) }); await settle(); out.counted = calls.filter(c => c.path === '/api/cards/8/heard').length;
""")
    assert r["plain"] == 0 and r["counted"] == 1


def test_cards_on_today_and_never_on_review():
    r = _run(r"""
out.before = cardsSection('today'); out.beforeGets = cardGets();
aloud.info = Object.assign({}, INFO_A, { assist: false }); out.off = cardsSection('today'); out.offGets = cardGets();
aloud.info = Object.assign({}, INFO_A); out.loading = cardsSection('today'); await settle(); out.gets = cardGets();
out.folded = cardsSection('today'); foldsS['today:cards'] = false; out.open = cardsSection('today'); out.gets2 = cardGets();
cardsAnswer = () => ({ cards: [], from_others: ['title', 'body'] }); aloud.cards = null; cardsSection('today'); await settle(); out.empty = cardsSection('today');
""")
    assert r["before"] == "" and r["beforeGets"] == 0 and r["off"] == "" and r["offGets"] == 0
    assert r["loading"] == "" and r["gets"] == 1 and r["gets2"] == 1
    f = r["folded"]
    assert "From the assistant · 2" in f and 'aria-expanded="false"' in f and "acard" not in f and "data-cards-fold" in f
    assert "From the assistant · 2" in r["open"] and r["open"].count('class="acard"') == 2
    assert r["empty"] == ""      # no waiting card: nothing drawn at all
    today, review = _fn("renderToday"), _fn("renderReview")
    assert "cardsSection('today')" in today
    for name in ("renderReview", "reviewShown", "showCount", "loadCount", "navHtml", "taskItemHtml", "cardItemHtml"):
        assert "cardsSection" not in _fn(name) and "aloudCards" not in _fn(name), name


def test_the_card_page_on_a_phone():
    if NODE is None:
        pytest.skip("node is not installed")
    prog = ("const TABS = ['today', 'timeline', 'projects', 'review', 'search', 'chat', 'log', 'settings'];\n"
            "const location = { pathname: '/c/5', hash: '' }; const pushed = [];\n"
            "const history = { pushState: (s, t, p) => pushed.push([s, p]), replaceState: () => {} };\n"
            + _fn("parseAddress") + _fn("setAddress")
            + "\nconst a = parseAddress(); setAddress('/c/5', false); location.pathname = '/c/x'; const b = parseAddress();\n"
              "console.log(JSON.stringify({ a, pushed, b }));\n")
    got = subprocess.run([NODE, "-"], input=prog, capture_output=True, text=True, timeout=30)
    assert got.returncode == 0, got.stderr
    p = json.loads(got.stdout)
    assert p["a"] == {"tab": "today", "task": None, "card": 5, "legacy": False}
    assert p["pushed"] == [[{"page": True, "from": None}, "/c/5"]] and p["b"]["card"] is None if "card" in p["b"] else True
    r = _run(r"""
aloud.info = Object.assign({}, INFO_A); ui.card = 5;
out.loading = cardsSection('page'); await settle(); out.page = cardsSection('page');
const el = (attrs) => Object.assign({ onclick: null, oninput: null, onchange: null, dataset: {} }, attrs);
const create = el({ dataset: { cardAct: 'accept', card: '5' } }), discard = el({ dataset: { cardAct: 'discard', card: '5' } });
const due = el({ dataset: { cardEd: 'due' }, value: '' }), name = el({ dataset: { cardEd: 'name' }, value: 'Water the plants' }), back = el({});
const root = { querySelectorAll: s => s === '[data-card-act]' ? [create, discard] : s === '[data-card-ed]' ? [due, name] : [], querySelector: s => s === '#card-back' ? back : null };
wireCards(root);
due.value = '2026-12-01'; due.oninput(); name.oninput();
create.onclick(); await settle(); await settle();
out.accept = cardPosts().slice(-1)[0]; out.backs = backs.length; out.ed = draft.cardEd[5] || null;
back.onclick(); out.back = backs.length;
ui.card = 42; out.gone = cardsSection('page');
""")
    page = r["page"]
    assert "Loading the card" in r["loading"]
    assert "“Water the plants”" in page and 'data-card-ed="name" value="Water the plants"' in page and 'data-card-ed="due" value="2026-11-28"' in page
    assert '<option value="Home" selected>Home</option>' in page and '<option value="Studio">Studio</option>' in page and "No project" in page
    assert 'data-card-act="accept"' in page and 'data-card-act="discard"' in page and 'id="card-back"' in page
    assert r["accept"] == ["/api/cards/5/accept", {"rev": 1, "device": "Chrome on Linux", "draft": {"due": "2026-12-01"}}]
    assert r["backs"] == 1 and r["ed"] is None and r["back"] == 2
    assert "This card is not waiting any more." in r["gone"]
    from factotum import api
    assert all(not f.startswith("c/") and "card" not in f for f in api.STAMPED)
    render, apply = _fn("render"), _fn("applyAddress")
    assert "ui.card !== null ? cardsSection('page')" in render and "openCard(a.card, false)" in apply


def test_hostile_card_titles_are_drawn_as_text():
    bad = "<img src=x onerror=alert(1)> &quot; ' \" $&"
    r = _run(r"""
const BAD = %s;
cardsAnswer = () => ({ cards: [CARD(5, BAD, { body: { name: BAD, due: BAD, project: BAD } }), CARD(6, BAD, { just_said: true })], from_others: ['title', 'body'] });
await talkWithCards(); out.stack = assistEl.innerHTML;
foldsS['today:cards'] = false; out.today = cardsSection('today');
ui.card = 5; out.page = cardsSection('page');
""" % json.dumps(bad))
    for k in ("stack", "today", "page"):
        html = r[k]
        assert "<img" not in html and "&lt;img src=x onerror=alert(1)&gt;" in html, k
        assert "&amp;quot; ' &quot; $&amp;" in html, k
    safe = {"shut ? ' folded' : ''", "!shut", "cls", "press ? ' data-press' : ''", "bar", "opts",
            "cards.map(c => cardHtml(c, said, words)).join('')", "shut ? '' : cardsListHtml(cards, said, words)",
            "btn('accept', words.create, ' primary', true)", "btn('edit', words.edit, '', false)", "btn('discard', words.discard, '', true)",
            "shut ? '' : cardsListHtml(cards, aloud.cardSaid, ALOUD_CARD)", "p === val('project') ? ' selected' : ''", "act", "btns", "k"}
    found = [x for n in CARD_HELPERS + ("aloudWaitingHtml", "aloudStepHtml") for x in _interpolations(_fn(n))]
    cond = re.compile(r"^[\w.|!=' ]+ \? [`']")
    loose = [x for x in found if not x.startswith("esc(") and x not in safe and not cond.match(x)]
    assert loose == []


def test_a_stale_cards_answer_never_overwrites_a_newer():
    r = _run(r"""
aloud.info = Object.assign({}, INFO_A);
cardsAnswer = () => later('/api/cards');
aloudCardsGet(); aloudCardsGet(); await settle();
pending['/api/cards'][1]({ cards: [CARD(8, 'Newer')] }); await settle();
pending['/api/cards'][0]({ cards: [CARD(7, 'Older')] }); await settle(); out.ids = aloud.cards.map(c => c.id);
await talk(); aloudCardsGet(); await settle(); await aloudStop('stopped'); pending['/api/cards'][2]({ cards: [CARD(9, 'After the end')] }); await settle();
out.after = aloud.cards;
""")
    assert r["ids"] == [8] and r["after"] is None


def test_the_card_and_step_words_pass_the_forbidden_words_check():
    for const, keys in (("ALOUD_STEP", ("going", "next", "back", "keepGoing", "end")),
                        ("ALOUD_CARD", ("title", "today", "create", "edit", "discard", "undo", "justRead", "made", "discarded", "back", "stale"))):
        line = next(x for x in JS.splitlines() if x.startswith(f"  const {const} = "))
        for word in ("blocked", "dependency", "dependencies"):
            assert word not in line.lower(), const
        for k in keys:
            assert f" {k}: " in line, (const, k)
    assert "  const ALOUD_STEP = { going: 'Going through {title}: {n} of {total}', next: 'Next', back: 'Back', keepGoing: 'Keep going', end: 'End of the list', pause: 'Looked at {n} in {title}' };" in JS.splitlines()
    css = (Path(__file__).resolve().parent.parent / "factotum" / "web" / "app.css").read_text(encoding="utf-8")
    assert ".astep" in css and ".acard" in css
