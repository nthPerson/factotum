"""Task stats stage 2, Task 5: the page's public work record. The address /stats/publish (a fresh load, a reload, a worker's message to an
open window) and /c/<id> through the widened followPath; the preview in each state with its sandboxed frames; Confirm, then Publish or
Download, with the server's words drawn as sent and its refusals in place; highlights with their flags, audiences, Approve, Discard and
Withdraw; the opened task's line; Settings -> Stats' rows; the Log's words. The page's functions are cut out of factotum/web/app.js by name
and run in node on its stdin; the answers they draw are made-up answers of the server's shapes (Task 3's as built, Task 4's from its brief)."""
import json
import re
import subprocess

import pytest

from test_aloud_page import JS, NODE, _fn

BAD = "<img src=x onerror=alert(1)> & \"q\" $&"
FORBIDDEN = ("blocked", "dependency", "worked", "logged", "spent", "weekend", "day off", "working week", "verified", "accurate")
SHA = "a" * 64


def _const(name):
    m = re.search(rf"\n  (?:const|let) {name} = .*", JS)
    assert m, name
    return m.group(0)


CONSTS = ("PUBLIC_WORD", "pub", "stv", "STATS_WORD", "TIME_WORD", "TAG_WORD", "tgs", "LOOKUP_WORD", "LOOKUP_SAY")
NEW = ("publicState", "publicRead", "publicDrawSoft", "publicTyping", "publicDraw", "publicGo", "publicLeave", "publicRefusal", "publicCall",
       "publicPreviewHtml", "publicFramesHtml", "publicListsHtml", "publicNotesHtml", "publicStaleHtml", "publicActsHtml", "publicAnswerHtml",
       "publicHas", "publicFlagsNow", "publicHlReady", "publicHlItem", "publicHlBase", "publicHlFlags", "publicHlAuds", "publicHighlightsHtml",
       "publicHlItemHtml", "publicHlSync", "publicHlDone", "publicHlApprove", "publicHlAct", "publicHlDraft", "publicHlReached", "publicConfirm",
       "publicPublish", "publicDownload", "publicLater", "taskHighlightHtml", "publicSettingsHtml", "publicClick", "publicInput")
FUNCS = NEW + ("addressOf", "parseAddress", "setAddress", "applyAddress", "followPath", "renderStats", "detailAsyncHtml", "statsSettingsHtml",
               "statsCanvasLine", "statsFill", "tagsState", "tagsSettingsHtml", "whatLeftHtml")

HARNESS = r"""
const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const ui = { tab: 'today', page: null, card: null, laterOpen: false };
const draft = { hl: {} };
const detailCache = new Map();
let renders = 0, phone = false;
const render = () => { renders++; };
const PHONE = () => phone;
const TABS = ['today', 'review', 'chat', 'search', 'timeline', 'projects', 'stats', 'log', 'settings'];
const vguide = { open: false };
const voiceGuideOpen = () => {}, voiceGuideClose = () => {}, openNew = () => {}, jumpTo = () => 'row', openTask = () => {};
const cardsOpened = [], opened = [], closes = [];
const openCard = id => { cardsOpened.push(id); }, openPage = id => { opened.push(id); }, closeTask = () => { closes.push(1); ui.page = null; };
const window = { scrollTo() {} };
const location = { pathname: '/', hash: '' };
const hist = [];
const history = { state: null,
  pushState(st, _, p) { hist.push(['push', p, st]); this.state = st; location.pathname = p; },
  replaceState(st, _, p) { hist.push(['replace', p, st]); this.state = st; location.pathname = p; } };
// the Stats tab's own drawing, when the preview is not in front
const loadStats = () => {}, statsBarHtml = () => '<div class="stbar"></div>', statsPlaceHtml = () => '', statsSpanDays = () => null;
const statsPanelsHtml = () => '', statsTimeHtml = () => '', statsNotesHtml = () => '';
// the opened task's other parts
const rewrittenHtml = () => '', tagsHtml = () => '<section class="dsec tags"></section>', tagsStaged = () => ({}), linkedListHtml = () => '', nearbyHtml = () => '', taskHandoffsHtml = () => '';
const tagsRead = () => {};
const calls = [];
let answer = (path, body) => ({});
const api = async (path, opts) => {
  const body = opts && opts.body ? JSON.parse(opts.body) : null;
  calls.push([path, body, (opts && opts.method) || 'GET', opts && opts.headers === undefined ? 'api' : '']);
  return answer(path, body);
};
const settle = async () => { for (let i = 0; i < 20; i++) await new Promise(r => setImmediate(r)); };
const refuse = (status, detail, body) => { const e = new Error(String(status)); e.status = status; e.detail = detail; e.body = Object.assign({ detail }, body || {}); throw e; };
const setTimeout = f => { f(); return 0; };
// Download's network: fetch, the blob, the link clicked in code, the object address revoked
const fetched = [], clicked = [], revoked = [];
let fetchAnswer = () => ({ ok: true, status: 200, blob: async () => ({ size: 3 }), json: async () => ({}) });
const fetch = async (path, opts) => { fetched.push([path, opts.method, opts.headers, JSON.parse(opts.body)]); return fetchAnswer(path); };
const noteBuild = () => {}, expired = () => false, signedOut = () => {};
const URL = { createObjectURL: b => 'blob:1', revokeObjectURL: u => { revoked.push(u); } };
const document = { activeElement: null, getElementById: () => null, querySelectorAll: () => [],
  createElement: tag => ({ tag, style: {}, click() { clicked.push({ href: this.href, download: this.download }); }, remove() {} }),
  body: { appendChild() {} } };
// a tap on an element drawn with data-pub="act" (and its data-* attributes), as the document listener gets it
const tap = (act, more) => publicClick({ target: { closest: sel => (sel === '[data-pub]' ? { disabled: false, dataset: Object.assign({ pub: act }, more || {}) } : null) }, preventDefault() {} });
const P = () => publicPreviewHtml(pub.view, PUBLIC_WORD, publicState());
// the worker's messages: the page's one listener line (cut with followPath, the line after it) registers here
let workerMsg = null;
const navigator = { serviceWorker: { addEventListener: (t, f) => { if (t === 'message') workerMsg = f; } } };
"""


def _run(body, data=None, extra=""):
    if NODE is None:
        pytest.skip("node is not installed")
    code = "\n".join(_const(c) for c in CONSTS) + "\n" + "\n".join(_fn(f) for f in FUNCS) + "\n" + extra
    script = (HARNESS + code + f"\nconst DATA = {json.dumps(data or {})};\n(async () => {{\nconst out = {{}};\n" + body
              + "\nrequire('fs').writeSync(1, JSON.stringify(out) + '\\n');\n})().then(() => process.exit(0), e => { console.error(e && e.stack || e); process.exit(1); });\n")
    got = subprocess.run([NODE, "-"], input=script, capture_output=True, text=True, timeout=30)
    assert got.returncode == 0, got.stderr[-3000:]
    return json.loads(got.stdout.strip().splitlines()[-1])


OK = {"state": "ok", "sha": SHA, "sizes": {"index.html": 20480, "card.html": 3000, "stats.json": 9000}, "withheld": ["effort_answers"],
      "new": {"named": ["Garden Lab"], "tag_names": ["Pottery"], "highlights_added": 1, "highlights_withdrawn": 0, "panels": ["months"]},
      "changed": [{"project": BAD, "from": "aggregate", "to": "detail"}, {"project": "Quiet Desk", "from": "detail", "to": "aggregate"}],
      "private": {"named": [{"project": BAD, "label": "Garden Lab"}], "unnamed": ["Quiet Desk", BAD], "not_counted": ["Hidden Shed"]},
      "data_file": False, "folder": {"set": True, "label": "site stats", "problem": None}, "title_set": True, "highlights": None}
LISTING = {"enabled": True, "detail": ["public"], "resting": None, "reached_waiting": 2,
           "queued": [{"id": 7, "task_id": 41, "task": "Plant the herb spiral", "state": "queued", "rev": 1, "audiences": ["public"]}],
           "drafts": [{"id": 6, "task_id": 40, "task": BAD, "state": "draft", "rev": 2, "audiences": ["public", "resume"],
                       "draft": "Rebuilt the beds with Whitcombe before the frost", "flags": [{"code": "person", "word": "Whitcombe"}],
                       "drafted_at": "2026-11-27T18:40:00+00:00"}],
           "approved": [{"id": 5, "task_id": 38, "task": "Map the garden", "state": "approved", "rev": 3, "audiences": ["public", "resume"],
                         "text": "Mapped the garden for the season", "public_at": "2026-11-26T20:00:00+00:00", "resume_at": "2026-11-26T20:00:00+00:00"}],
           "needs_public": [], "withdrawn": [],
           "failed": [{"id": 2, "task_id": 22, "task": "Dig the pond", "state": "discarded", "rev": 2, "audiences": ["public"], "error": "shape"}]}


def test_the_reminders_path_opens_the_preview():
    r = _run(r"""
answer = path => (path === '/api/stats/public/preview' ? { state: 'nothing_visible' } : path === '/api/stats/highlights' ? null : {});
location.pathname = '/stats/publish';
applyAddress();
out.fresh = { tab: ui.tab, publish: stv.publish, hist: hist.slice(), path: location.pathname, renders };
out.drawn = renderStats();
await settle();
out.gets = calls.map(c => c[0]);
// a reload: the entry is marked, nothing is put beneath it again
hist.length = 0; ui.tab = 'today'; stv.publish = false; history.state = { pub: true }; location.pathname = '/stats/publish';
applyAddress();
out.reload = { tab: ui.tab, publish: stv.publish, hist: hist.slice() };
// a worker's message to an open window on Today
hist.length = 0; ui.tab = 'today'; stv.publish = false; history.state = null; location.pathname = '/';
workerMsg({ data: { type: 'open', path: '/stats/publish' } });
out.worker = { tab: ui.tab, publish: stv.publish, path: location.pathname, hist: hist.slice() };
out.after = renderStats();
// /c/7 opens the card's page; /stats/x and /c/x are ignored
location.pathname = '/'; hist.length = 0;
workerMsg({ data: { type: 'open', path: '/c/7' } });
out.card = { cards: cardsOpened.slice(), path: location.pathname };
location.pathname = '/'; hist.length = 0; ui.tab = 'today';
workerMsg({ data: { type: 'open', path: '/stats/x' } });
workerMsg({ data: { type: 'open', path: '/c/x' } });
out.ignored = { path: location.pathname, hist: hist.slice(), cards: cardsOpened.slice(), tab: ui.tab };
// leaving: the tab's address draws the Stats tab, not the preview
location.pathname = '/stats'; stv.publish = true;
out.left = renderStats(); out.leftFlag = stv.publish;
""")
    f = r["fresh"]
    assert f["tab"] == "stats" and f["publish"] is True and f["path"] == "/stats/publish" and f["renders"] == 1
    assert f["hist"] == [["replace", "/stats", None], ["push", "/stats/publish", {"pub": True}]]
    assert 'id="pub-view"' in r["drawn"] and 'data-pub-state="loading"' in r["drawn"]
    assert sorted(set(r["gets"])) == ["/api/stats/highlights", "/api/stats/public", "/api/stats/public/preview"]
    assert r["reload"] == {"tab": "stats", "publish": True, "hist": []}
    w = r["worker"]
    assert w["tab"] == "stats" and w["publish"] is True and w["path"] == "/stats/publish" and w["hist"] == [["push", "/stats/publish", None]]
    assert 'data-pub-state="nothing_visible"' in r["after"]
    assert r["card"]["cards"] == [7] and r["card"]["path"] == "/c/7"
    assert r["ignored"] == {"path": "/", "hist": [], "cards": [7], "tab": "today"}
    assert "pub-view" not in r["left"] and r["leftFlag"] is False and 'class="stbar"' in r["left"]
    assert "/^\\/(t\\/\\d+|c\\/\\d+|stats\\/publish|[a-z]+)?$/" in _fn("followPath") and "navigator.serviceWorker.addEventListener('message'" in _fn("followPath")


def test_each_preview_state():
    r = _run(r"""
const W = PUBLIC_WORD;
out.nothing = publicPreviewHtml({ state: 'nothing_visible' }, W, {});
out.refused = publicPreviewHtml({ state: 'refused', reasons: [DATA.bad, 'A second reason.'] }, W, {});
out.ok = publicPreviewHtml(DATA.ok, W, {});
out.badSha = publicPreviewHtml(Object.assign({}, DATA.ok, { sha: '../../x" onload="y' }), W, {});
out.failed = publicPreviewHtml(null, W, { readErr: 'no answer' });
out.loading = publicPreviewHtml(null, W, {});
out.stale = publicPreviewHtml(DATA.ok, W, { over: { stale: { days: 34, why: 'changed' } } });
""", {"bad": BAD, "ok": OK})
    nothing = "No project is visible yet. To show one, give it public: detail and a public_name (or public: aggregate to count it without a name) in taxonomy.projects in your config file, then restart Factotum."
    assert nothing in r["nothing"] and 'data-pub-state="nothing_visible"' in r["nothing"] and "<iframe" not in r["nothing"]
    assert 'data-pub-state="refused"' in r["refused"] and "<img" not in r["refused"] and "&lt;img src=x onerror=alert(1)&gt; &amp; &quot;q&quot; $&amp;" in r["refused"]
    assert "A second reason." in r["refused"] and "<iframe" not in r["refused"]
    ok = r["ok"]
    assert 'data-pub-state="ok"' in ok
    frames = re.findall(r"<iframe[^>]*>", ok)
    assert len(frames) == 3
    for f in frames:
        assert re.search(r"<iframe sandbox ", f) and "allow" not in f and "srcdoc" not in f, f
    srcs = [re.search(r'src="([^"]*)"', f).group(1) for f in frames]
    assert srcs == [f"/stats/preview/{SHA}/index.html", f"/stats/preview/{SHA}/index.html", f"/stats/preview/{SHA}/card.html"]
    assert 'id="pub-frame-wide"' in ok and 'id="pub-frame-phone"' in ok and 'id="pub-frame-card"' in ok
    assert "<img" not in ok and "&lt;img src=x onerror=alert(1)&gt;" in ok
    assert "To keep a project out of every figure, set it to none." in ok and ok.count("To keep a project out of every figure, set it to none.") == 2
    assert 'data-pub-list="named"' in ok and 'data-pub-list="unnamed"' in ok and 'data-pub-list="not_counted"' in ok and "Hidden Shed" in ok
    assert "The data file is left out because the page is not to be indexed. Download holds it." in ok
    assert "The share of estimated effort is held back until enough of your estimates are answered." in ok
    assert "Quiet Desk: no longer shown by name. The old version names it; the new one still counts its work." in ok
    assert "Shown by name for the first time: Garden Lab." in ok and "Panels switched: Finished tasks by month." in ok
    assert 'id="pub-confirm-folder"' in ok and "Publish to site stats" in ok and 'id="pub-confirm-download"' in ok
    assert "<iframe" not in r["badSha"] and "onload" not in r["badSha"]
    assert 'data-pub-state="failed"' in r["failed"] and "The preview could not be read: no answer" in r["failed"]
    assert 'data-pub-state="loading"' in r["loading"]
    assert "Your public work record is 34 days old and its numbers have changed." in r["stale"] and 'id="pub-later"' in r["stale"]


def test_confirm_then_publish_and_the_answers():
    snippet = '<iframe src="stats/card.html" title="Work record at a glance" loading="lazy"\n        style="width:100%;height:260px;border:0"></iframe>\n<p><a href="stats/">The full work record</a></p>'
    r = _run(r"""
pub.view = DATA.ok; pub.readAt = Date.now(); ui.tab = 'stats'; stv.publish = true; location.pathname = '/stats/publish';
const TOKEN = 'tok-' + 'x'.repeat(40);
answer = (path, body) => {
  if (path === '/api/stats/public/confirm') return { token: TOKEN, words: ['Writes index.html and card.html into site stats.', DATA.bad, 'Counted without a name: 2 projects.'] };
  if (path === '/api/stats/public/publish') return { words: ['Nothing changed in two panels.'], written: ['index.html', 'card.html'], removed: [], unchanged: ['.factotum-publish.json'], next: 'Look at the changes in your repository, then add, commit and push. Your host may take some minutes.', snippet: DATA.snippet };
  if (path === '/api/stats/public/preview') return DATA.ok;
  return {};
};
tap('confirm', { pubHow: 'folder' }); await settle();
out.confirmCalls = calls.filter(c => c[0] === '/api/stats/public/confirm');
out.confirmed = P();
out.held = pub.confirm && pub.confirm.token === TOKEN;
tap('publish'); await settle();
out.publishCalls = calls.filter(c => c[0] === '/api/stats/public/publish');
out.answered = P(); out.after = pub.confirm;
// busy and stale, in place, the token dropped
answer = (path, body) => {
  if (path === '/api/stats/public/confirm') return { token: TOKEN, words: ['w'] };
  if (path === '/api/stats/public/publish') refuse(409, 'Another Publish is being written; try again in a moment.', { code: 'busy' });
  return DATA.ok;
};
pub.answer = null; tap('confirm', { pubHow: 'folder' }); await settle(); tap('publish'); await settle();
out.busy = P(); out.busyConfirm = pub.confirm;
answer = (path, body) => {
  if (path === '/api/stats/public/confirm') refuse(409, 'The numbers changed since your preview.', { code: 'stale' });
  return DATA.ok;
};
tap('confirm', { pubHow: 'folder' }); await settle();
out.stale = P();
// Download: the same two taps, the zip through fetch and a link clicked in code
answer = (path, body) => (path === '/api/stats/public/confirm' ? { token: TOKEN, words: ['a zip to this browser'] } : DATA.ok);
pub.msg = {}; tap('confirm', { pubHow: 'download' }); await settle();
out.dlConfirmed = P();
tap('download'); await settle();
out.fetched = fetched; out.clicked = clicked; out.revoked = revoked; out.dl = P(); out.dlAfter = pub.confirm;
""", {"ok": OK, "bad": BAD, "snippet": snippet})
    assert [c[:3] for c in r["confirmCalls"]] == [["/api/stats/public/confirm", {"sha": SHA, "how": "folder"}, "POST"]]
    c = r["confirmed"]
    assert r["held"] is True and "tok-" not in c
    assert "Writes index.html and card.html into site stats." in c and "Counted without a name: 2 projects." in c
    assert "<img" not in c and "&lt;img src=x onerror=alert(1)&gt;" in c and 'id="pub-publish"' in c and 'id="pub-cancel"' in c
    assert [c[:3] for c in r["publishCalls"]] == [["/api/stats/public/publish", {"token": "tok-" + "x" * 40}, "POST"]]
    a = r["answered"]
    assert r["after"] is None and 'id="pub-answer"' in a and "Written: index.html, card.html." in a and "Unchanged: .factotum-publish.json." in a
    assert "Look at the changes in your repository, then add, commit and push. Your host may take some minutes." in a
    pre = re.search(r'<pre class="pubsnippet" id="pub-snippet">(.*?)</pre>', a, re.S).group(1)
    assert "<iframe" not in pre and pre.startswith("&lt;iframe src=&quot;stats/card.html&quot;") and "&lt;/iframe&gt;" in pre
    assert r["busyConfirm"] is None and "Another Publish is being written; try again in a moment." in r["busy"] and "Preview again" not in r["busy"]
    assert 'id="pub-publish"' not in r["busy"] and 'id="pub-confirm-folder"' in r["busy"]
    assert "The numbers changed since your preview." in r["stale"] and "Preview again" in r["stale"]
    assert "a zip to this browser" in r["dlConfirmed"] and 'id="pub-download"' in r["dlConfirmed"]
    assert r["fetched"] == [["/api/stats/public/download", "POST", {"Content-Type": "application/json"}, {"token": "tok-" + "x" * 40}]]
    assert r["clicked"] == [{"href": "blob:1", "download": "stats.zip"}] and r["revoked"] == ["blob:1"] and r["dlAfter"] is None
    assert "stats.zip was handed to your browser." in r["dl"]


def test_highlights_flags_and_audiences():
    r = _run(r"""
pub.view = Object.assign({}, DATA.ok, { highlights: null }); pub.readAt = Date.now(); pub.hl = DATA.listing;
answer = (path, body) => (path === '/api/stats/highlights' ? DATA.listing : path === '/api/stats/public/preview' ? DATA.ok : {});
out.first = P();
// tick the flag: Approve enabled
publicInput({ type: 'change', target: { dataset: { hlFlag: '6' }, value: 'Whitcombe', checked: true } });
out.ticked = P();
// untick, then edit the word away: the flag goes, Approve enabled; the edit survives a render (it lives in draft.hl)
publicInput({ type: 'change', target: { dataset: { hlFlag: '6' }, value: 'Whitcombe', checked: false } });
publicInput({ type: 'input', target: { dataset: { hlText: '6' }, value: 'Rebuilt the beds with Okonkwo before the frost' } });
out.draft = draft.hl[6]; render(); out.edited = P();
// audiences: unticking both disables Approve
publicInput({ type: 'change', target: { dataset: { hlAud: '6' }, value: 'resume', checked: false } });
out.aud = pub.aud[6].slice();
// Approve: the server finds another flagged word (409 flagged) and its flags are drawn
answer = (path, body) => {
  if (path === '/api/stats/highlights/6/approve') refuse(409, 'Some words are flagged: edit them out, or tick each one to keep it.', { flags: [{ code: 'name_like', word: 'Okonkwo' }] });
  if (path === '/api/stats/highlights') return DATA.listing;
  return DATA.ok;
};
tap('hl-approve', { hlId: '6' }); await settle();
out.approveCall = calls.filter(c => c[0] === '/api/stats/highlights/6/approve').map(c => c[1]);
out.flagged = P();
// withdraw per audience on an approved highlight
answer = (path, body) => (path.endsWith('/withdraw') ? { row: { id: 5, state: 'approved', rev: 4 }, highlights: DATA.listing } : path === '/api/stats/highlights' ? DATA.listing : DATA.ok);
tap('hl-withdraw', { hlId: '5', hlAud: 'public' }); await settle();
out.withdraw = calls.filter(c => c[0] === '/api/stats/highlights/5/withdraw').map(c => c[1]);
// discard a draft
answer = (path, body) => (path.endsWith('/discard') ? { row: { id: 6, state: 'discarded', rev: 3 }, highlights: DATA.listing } : path === '/api/stats/highlights' ? DATA.listing : DATA.ok);
draft.hl[6] = 'x'; tap('hl-discard', { hlId: '6' }); await settle();
out.discard = calls.filter(c => c[0] === '/api/stats/highlights/6/discard').map(c => c[1]); out.draftAfter = draft.hl[6] === undefined;
// Draft highlights for reached goals: the count the answer queued, said
answer = (path, body) => (path.endsWith('/reached') ? { asked: true, queued: 4, highlights: DATA.listing } : path === '/api/stats/highlights' ? DATA.listing : DATA.ok);
tap('hl-reached'); await settle();
out.reached = calls.filter(c => c[0] === '/api/stats/highlights/reached').map(c => c[1]); out.reachedHtml = P();
// a failed draft's Draft again
answer = (path, body) => (path.endsWith('/draft') ? { asked: true, row: { id: 2, state: 'queued', rev: 3 }, highlights: DATA.listing } : path === '/api/stats/highlights' ? DATA.listing : DATA.ok);
tap('hl-again', { pubTask: '22' }); await settle();
out.again = calls.filter(c => c[0] === '/api/stats/highlights/draft').map(c => c[1]);
out.methods = [...new Set(calls.filter(c => c[2] === 'POST').map(c => c[3]))];
""", {"ok": OK, "listing": LISTING})
    first = r["first"]
    card = first[first.index('data-hl-card="6"'):]
    assert "needs your approval for the public page" in card and "<img" not in first and "&lt;img src=x onerror=alert(1)&gt;" in first
    assert 'id="hl-6"' in card and "Rebuilt the beds with Whitcombe before the frost</textarea>" in card
    assert 'data-hl-flag="6" value="Whitcombe">' in card and 'id="hl-approve-6" data-pub="hl-approve" data-hl-id="6" disabled' in card
    assert 'data-hl-aud="6" value="public" checked' in card and 'data-hl-aud="6" value="resume" checked' in card and 'id="hl-discard-6"' in card
    assert "Waiting to be drafted." in first and 'id="hl-again-2"' in first and "The draft did not finish." in first
    assert "2 reached goals wait for a highlight." in first and 'id="pub-hl-reached"' in first
    t = r["ticked"]
    assert 'data-hl-flag="6" value="Whitcombe" checked' in t and 'id="hl-approve-6" data-pub="hl-approve" data-hl-id="6">' in t
    e = r["edited"]
    assert r["draft"] == "Rebuilt the beds with Okonkwo before the frost" and "Rebuilt the beds with Okonkwo before the frost</textarea>" in e
    assert 'data-hl-flag="6"' not in e and 'id="hl-approve-6" data-pub="hl-approve" data-hl-id="6">' in e
    assert r["aud"] == ["public"]
    assert r["approveCall"] == [{"text": "Rebuilt the beds with Okonkwo before the frost", "rev": 2, "ticked": [], "audiences": ["public"]}]
    f = r["flagged"]
    assert 'data-hl-flag="6" value="Okonkwo">' in f and 'id="hl-approve-6" data-pub="hl-approve" data-hl-id="6" disabled' in f
    assert "Some words are flagged: edit them out, or tick each one to keep it." in f
    assert 'id="hl-withdraw-public-5"' in first and 'id="hl-withdraw-resume-5"' in first
    assert r["withdraw"] == [{"audiences": ["public"], "rev": 3}]
    assert r["discard"] == [{"rev": 2}] and r["draftAfter"] is True
    assert r["reached"] == [{}] and "Queued 4 drafts. They are drafted one at a time within the day's limit, so some may wait until a later day." in r["reachedHtml"]
    assert r["again"] == [{"task_id": 22}] and r["methods"] == ["api"]      # every write through api(), which sends Content-Type: application/json


def test_the_opened_task_offers_a_draft_only_when_the_server_says():
    r = _run(r"""
const T = (id, h) => Object.assign({ id, status: 'done', tags: {} }, h === undefined ? {} : { highlight: h });
detailCache.set(1, T(1, { can: true, audiences: ['public'], row: null }));
detailCache.set(2, T(2, { can: false, audiences: ['public'], row: { id: 6, state: 'draft', rev: 2 } }));
detailCache.set(3, T(3, { can: true, audiences: ['public'], row: { id: 4, state: 'discarded', rev: 4 } }));
detailCache.set(4, T(4, { can: false, audiences: [], row: null }));
detailCache.set(5, T(5));
out.can = detailAsyncHtml(1); out.drafted = detailAsyncHtml(2); out.again = detailAsyncHtml(3); out.cannot = detailAsyncHtml(4);
out.none = detailAsyncHtml(5); out.review = detailAsyncHtml(1, true);
answer = (path, body) => (path === '/api/stats/highlights/draft' ? { asked: true, row: { id: 9, state: 'queued', rev: 1 }, highlights: {} } : {});
tap('task-draft', { pubTask: '1' }); await settle();
out.calls = calls.map(c => c.slice(0, 3)); out.afterTap = detailAsyncHtml(1);
answer = () => refuse(409, 'Only finished work gets a highlight.');
detailCache.set(8, T(8, { can: true, audiences: ['public'], row: null }));
tap('task-draft', { pubTask: '8' }); await settle(); out.refused = detailAsyncHtml(8);
""")
    assert 'id="hl-task-1" data-pub="task-draft" data-pub-task="1">Draft a highlight</button>' in r["can"]
    assert "A highlight for this task is drafted and needs your approval." in r["drafted"] and "data-pub-task" not in r["drafted"] and 'data-pub="open"' in r["drafted"]
    assert "last highlight was discarded" in r["again"] and ">Draft again</button>" in r["again"]
    assert "dhl" not in r["cannot"] and "dhl" not in r["none"] and "dhl" not in r["review"]
    assert r["calls"] == [["/api/stats/highlights/draft", {"task_id": 1}, "POST"]]
    assert "A highlight for this task waits to be drafted." in r["afterTap"] and "data-pub-task" not in r["afterTap"]
    assert "Asked. The scheduler drafts it within a few minutes." in r["afterTap"]
    assert "Only finished work gets a highlight." in r["refused"]


def test_settings_stats_shows_visibility_read_only_and_the_switches():
    r = _run(r"""
const eff = { 'stats.time.ask': true, 'claude.tagging.enabled': true, 'claude.highlights.enabled': true, 'stats.publish.remind': true, 'stats.publish.stale_days': 30 };
const sp = { projects: [{ project: DATA.bad, public: 'detail', resume: 'none' }, { project: 'Quiet Desk', public: 'aggregate', resume: 'aggregate' }],
  title_set: false, folder: { set: false, label: null, problem: null }, last: null, stale: null, remind: true, stale_days: 30 };
out.html = statsSettingsHtml({ effective: eff, stats_public: sp, stats_tags: null }, TIME_WORD);
out.older = statsSettingsHtml({ effective: { 'stats.time.ask': true }, stats_tags: null }, TIME_WORD);
out.noView = statsSettingsHtml({ effective: eff, stats_tags: null }, TIME_WORD);
tap('open'); out.open = { tab: ui.tab, publish: stv.publish, path: location.pathname };
""", {"bad": BAD})
    h = r["html"]
    assert 'id="s-claude.highlights.enabled" data-key="claude.highlights.enabled" checked' in h
    sub = "One small Claude run with no tools writes one sentence about a multi-step task you finish in a project you show by name, or a task you ask for. Nothing is shown until you approve it. About 4 cents a draft (an estimate); at most 60 cents a day."
    assert "Draft highlights" in h and sub in h
    assert 'id="s-stats.publish.remind" data-key="stats.publish.remind" checked' in h and "Remind me when my public page is stale" in h
    assert 'type="number" id="s-stats.publish.stale_days" data-key="stats.publish.stale_days" value="30" min="7"' in h
    vis = h[h.index('id="pub-vis"'):h.index("</table>")]
    assert "<img" not in h and "&lt;img src=x onerror=alert(1)&gt;" in vis and "by name" in vis and "counted without a name" in vis and "not counted" in vis
    assert "<input" not in vis and "<select" not in vis and "data-key" not in vis
    assert "Set in your config file (taxonomy.projects: public and resume); read only here." in h
    assert "Set stats.public.title in your config file before publishing or downloading." in h
    assert 'href="/stats/publish" class="btn small" id="pub-open" data-pub="open"' in h
    assert "claude.highlights.enabled" not in r["older"] and "pub-vis" not in r["older"]
    assert "claude.highlights.enabled" in r["noView"] and "No project is set to show yet." in r["noView"]
    assert r["open"] == {"tab": "stats", "publish": True, "path": "/stats/publish"}


def test_what_left_says_publish_and_handoff_in_words():
    r = _run(r"""
const rows = [{ at: '2026-11-27T10:00:00+00:00', kind: 'publish', dest: 'site stats', what: 'stats bundle aaaaaaaaaaaa, 4 files, panels: glance', confirmed_by: 'page_tap', ok: 1 },
  { at: '2026-11-27T11:00:00+00:00', kind: 'handoff', dest: 'laptop', what: DATA.bad, confirmed_by: 'page_tap', ok: 0 }];
out.html = whatLeftHtml(rows, LOOKUP_WORD, LOOKUP_SAY, 7);
""", {"bad": BAD})
    cells = re.findall(r"<tr><td>[^<]*</td><td>([^<]*)</td>", r["html"])
    assert cells == ["Public work record", "Hand-off"] and "<img" not in r["html"]
    m = re.search(r"\n  const RUN_NAMES = (\{.*?\});", JS, re.S)
    names = json.loads(subprocess.run([NODE, "-"], input=f"console.log(JSON.stringify({m.group(1)}));", capture_output=True, text=True, timeout=30).stdout)
    assert names["highlight"] == "highlight" and names["highlights"] == "highlights" and names["stats_stale"] == "public page reminder"


def _strings(x):
    if isinstance(x, str):
        yield x
    elif isinstance(x, dict):
        for v in x.values():
            yield from _strings(v)
    elif isinstance(x, list):
        for v in x:
            yield from _strings(v)


def test_every_fixed_word_passes_the_forbidden_list():
    if NODE is None:
        pytest.skip("node is not installed")
    got = subprocess.run([NODE, "-"], input=_const("PUBLIC_WORD") + _const("LOOKUP_WORD") + "\nconsole.log(JSON.stringify([PUBLIC_WORD, LOOKUP_WORD.publish, LOOKUP_WORD.handoff]));\n",
                         capture_output=True, text=True, timeout=30)
    assert got.returncode == 0, got.stderr
    words = list(_strings(json.loads(got.stdout)))
    assert len(words) > 100
    for s in words:
        low = s.lower()
        for f in FORBIDDEN:
            assert not re.search(rf"\b{re.escape(f)}\b", low), (f, s)
    # the new page code: each top-level function under its own `// ` line, naming nothing of the voice's controller
    lines = JS.split("\n")
    for name in NEW:
        body = _fn(name)
        assert not re.search(r"\baloud\w*\s*\(|\baloud\.|ALOUD_", body), name
        i = next(n for n, x in enumerate(lines) if re.match(rf"  (async )?function {name}\(", x))
        assert lines[i - 1].startswith("  // "), name
    for c in ("PUBLIC_WORD", "pub"):
        assert "aloud" not in _const(c), c
