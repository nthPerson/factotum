"""Task stats stage 2, Task 5: the page's public work record. The address /stats/publish (a fresh load, a reload, a worker's message to an
open window) and /c/<id> through the widened followPath; the preview in each state with its sandboxed frames; Confirm, then Publish or
Download, with the server's words drawn as sent and its refusals in place; highlights with their flags, audiences, Approve, Discard and
Withdraw; the opened task's line; Settings -> Stats' rows; the Log's words. The page's functions are cut out of factotum/web/app.js by name
and run in node on its stdin; the answers they draw are made-up answers of the server's shapes (Task 3's as built, Task 4's from its brief)."""
import json
import re
import subprocess

import pytest

from test_aloud_page import JS, NODE, WEB, _fn

BAD = "<img src=x onerror=alert(1)> & \"q\" $&"
FORBIDDEN = ("blocked", "dependency", "worked", "logged", "spent", "weekend", "day off", "working week", "verified", "accurate")
SHA = "a" * 64


def _const(name):
    m = re.search(rf"\n  (?:const|let) {name} = .*", JS)
    assert m, name
    return m.group(0)


CONSTS = ("RESUME_WORD", "PUBLIC_WORD", "pub", "stv", "STATS_WORD", "TIME_WORD", "TAG_WORD", "tgs", "LOOKUP_WORD", "LOOKUP_SAY")
NEW = ("publicState", "publicRead", "publicDrawSoft", "publicTyping", "publicDraw", "publicGo", "publicLeave", "publicRefusal", "publicCall",
       "publicPreviewHtml", "publicHeadHtml", "publicSha", "publicFramesHtml", "publicHostHtml", "publicHostSync", "publicRefused", "publicListsHtml", "publicNotesHtml", "publicStaleHtml", "publicActsHtml", "publicAnswerHtml",
       "publicHas", "publicFlagsNow", "publicHlReady", "publicHlItem", "publicHlBase", "publicHlFlags", "publicHlAuds", "publicHighlightsHtml",
       "publicHlItemHtml", "publicHlSync", "publicHlDone", "publicHlApprove", "publicHlAct", "publicHlDraft", "publicHlReached", "publicConfirm",
       "publicPublish", "publicDownload", "publicLater", "taskHighlightHtml", "publicSettingsHtml", "publicClick", "publicInput",
       "publicConflictsHtml", "publicSwitchCost")                       # the fix pass's two
FUNCS = NEW + ("resumeQuery", "resumeFields", "resumeHtml", "resumeSync", "resumeRead", "addressOf", "parseAddress", "setAddress", "applyAddress", "followPath", "renderStats", "detailAsyncHtml", "statsSettingsHtml",
               "statsCanvasLine", "statsFill", "tagsState", "tagsSettingsHtml", "whatLeftHtml")

HARNESS = r"""
const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const ui = { tab: 'today', page: null, card: null, laterOpen: false };
const draft = { hl: {} };
const detailCache = new Map();
let renders = 0, phone = false;
const render = () => { renders++; };
const PHONE = () => phone;
const TABS = ['today', 'calendar', 'review', 'chat', 'search', 'timeline', 'projects', 'stats', 'log', 'settings'];      // moved on purpose (calendar edit and Talk, 2026-11-28): Calendar is the second tab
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
let settings = null;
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
// the page's elements: #panel in main, and what the page makes (#pub-host, the download link); a host's markup set is counted
const els = {}, hostSets = [];
const main = { inserted: [], insertBefore(el, ref) { this.inserted.push([el.id, ref && ref.id]); els[el.id] = el; } };
els.panel = { id: 'panel', parentNode: main };
const bodyClasses = new Set();
const document = { activeElement: null, getElementById: id => els[id] || null, querySelectorAll: () => [],
  createElement: tag => {
    const el = { tag, style: {}, dataset: {}, hidden: false, id: '', className: '', _html: '', click() { clicked.push({ href: this.href, download: this.download }); }, remove() {} };
    Object.defineProperty(el, 'innerHTML', { get() { return this._html; }, set(v) { hostSets.push(v); this._html = v; } });
    return el;
  },
  body: { appendChild() {}, classList: { toggle: (c, on) => { if (on) bodyClasses.add(c); else bodyClasses.delete(c); } } } };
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


COUNTS = {"enabled": True, "detail": ["public"], "resting": None, "reached_waiting": 1, "queued": 0, "drafts": 1, "approved": 2,
          "needs_public": 0, "withdrawn": 0, "failed": 0}
# GET /api/stats/public/preview as Task 4 built it (task-4-report.md, "For Task 5"), with hostile names where his own names go
OK = {"state": "ok", "sha": SHA, "sizes": {".factotum-publish.json": 323, "card.html": 1677, "index.html": 6840, "stats.json": 2237}, "withheld": ["effort_answers"],
      "new": {"named": ["Garden Lab"], "tag_names": ["Pottery"], "highlights_added": 1, "highlights_withdrawn": 0, "panels": ["months"]},
      "changed": [{"project": BAD, "from": "aggregate", "to": "detail"}, {"project": "Quiet Desk", "from": "detail", "to": "aggregate"}],
      "private": {"named": [{"project": BAD, "label": "Garden Lab"}], "unnamed": ["Quiet Desk", BAD], "not_counted": ["Hidden Shed"]},
      "data_file": False, "folder": {"set": True, "label": "site stats", "problem": None}, "title_set": True, "highlights": COUNTS}
# GET /api/stats/public (and GET /api/settings' stats_public) as built
OVER = {"visibility": [{"project": BAD, "public": "detail", "resume": "none"}, {"project": "Quiet Desk", "public": "aggregate", "resume": "aggregate"}],
        "title_set": False, "folder": {"set": False, "label": "publish folder", "problem": None}, "last": None, "stale": None,
        "remind": True, "stale_days": 30, "highlights": COUNTS}
SNIPPET = '<iframe src="stats/card.html" title="Work record at a glance" loading="lazy"\n        style="width:100%;height:260px;border:0"></iframe>\n<p><a href="stats/">The full work record</a></p>'
# POST /api/stats/public/publish's answer on a first Publish, as built
PUBLISHED = {"published": True, "sha": SHA,
             "panels": {"glance": "new", "effort": "same", "kinds": "same", "skills": "added", "follow_through": "same", "goals": "same",
                        "signals": "gone", "months": "changed", "projects": "same"},
             "written": ["index.html", "card.html", ".factotum-publish.json"], "removed": ["stats.json"], "unchanged": ["notes.txt"],
             "words": ["Written: index.html, card.html and .factotum-publish.json.", "Removed: stats.json.",
                       "Look at the changes in your repository, then add, commit and push. Your host may take some minutes.",
                       "Paste this once into your own page:"],
             "snippet": SNIPPET}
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
out.refused = publicPreviewHtml({ state: 'refused', reasons: [DATA.bad, 'Project A is set to detail and has no public name.'] }, W, {});
out.ok = publicPreviewHtml(DATA.ok, W, {});
out.host = publicHostHtml(DATA.ok, W);
out.badSha = publicPreviewHtml(Object.assign({}, DATA.ok, { sha: '../../x" onload="y' }), W, {});
out.badHost = publicHostHtml(Object.assign({}, DATA.ok, { sha: 'A'.repeat(64) }), W);
out.failed = publicPreviewHtml(null, W, { readErr: 'no answer' });
out.loading = publicPreviewHtml(null, W, {});
out.stale = publicPreviewHtml(DATA.ok, W, { over: Object.assign({}, DATA.over, { stale: { days: 34, why: 'changed' } }) });
""", {"bad": BAD, "ok": OK, "over": OVER})
    nothing = "No project is visible yet. To show one, give it public: detail and a public_name (or public: aggregate to count it without a name) in taxonomy.projects in your config file, then restart Factotum."
    assert nothing in r["nothing"] and 'data-pub-state="nothing_visible"' in r["nothing"] and "<iframe" not in r["nothing"] and "pubback" in r["nothing"]
    assert 'data-pub-state="refused"' in r["refused"] and "<img" not in r["refused"] and "&lt;img src=x onerror=alert(1)&gt; &amp; &quot;q&quot; $&amp;" in r["refused"]
    assert "Project A is set to detail and has no public name." in r["refused"] and "<iframe" not in r["refused"]
    ok, host = r["ok"], r["host"]
    # the ok state in #panel holds no frame and no head: both stand in #pub-host, set once per build
    assert 'data-pub-state="ok"' in ok and "<iframe" not in ok and "pubback" not in ok
    assert "pubback" in host and "Public work record" in host
    frames = re.findall(r"<iframe[^>]*>", host)
    assert len(frames) == 3
    for f in frames:
        assert re.search(r"<iframe sandbox ", f) and "allow" not in f and "srcdoc" not in f, f
    srcs = [re.search(r'src="([^"]*)"', f).group(1) for f in frames]
    assert srcs == [f"/stats/preview/{SHA}/index.html", f"/stats/preview/{SHA}/index.html", f"/stats/preview/{SHA}/card.html"]
    assert 'id="pub-frame-wide"' in host and 'id="pub-frame-phone"' in host and 'id="pub-frame-card"' in host
    assert "<img" not in ok and "&lt;img src=x onerror=alert(1)&gt;" in ok
    assert "To keep a project out of every figure, set it to none." in ok and ok.count("To keep a project out of every figure, set it to none.") == 2
    assert 'data-pub-list="named"' in ok and 'data-pub-list="unnamed"' in ok and 'data-pub-list="not_counted"' in ok and "Hidden Shed" in ok
    assert "The data file is left out because the page is not to be indexed. Download holds it." in ok
    assert "The share of estimated effort is held back until enough of your estimates are answered." in ok
    assert "Quiet Desk: no longer shown by name. The old version names it; the new one still counts its work." in ok
    assert "Shown by name for the first time: Garden Lab." in ok and "Panels switched: Finished tasks by month." in ok
    assert 'id="pub-confirm-folder"' in ok and "Publish to site stats" in ok and 'id="pub-confirm-download"' in ok
    assert 'id="pub-hl"' not in ok                      # the preview's `highlights` are counts: no rows are drawn from them
    assert "<iframe" not in r["badSha"] and "onload" not in r["badSha"] and "data-pub-noframes" in r["badSha"] and "pubback" in r["badSha"]
    assert "<iframe" not in r["badHost"]
    assert 'data-pub-state="failed"' in r["failed"] and "The preview could not be read: no answer" in r["failed"]
    assert 'data-pub-state="loading"' in r["loading"]
    assert "Your public work record is 34 days old and its numbers have changed." in r["stale"] and 'id="pub-later"' in r["stale"]


def test_the_frames_load_once_per_build():
    """A draw of #panel never draws the frames again: #pub-host (before #panel) takes the frames' markup once per hash."""
    r = _run(r"""
ui.tab = 'stats'; stv.publish = true; location.pathname = '/stats/publish'; pub.view = DATA.ok; pub.readAt = Date.now();
publicHostSync(); publicHostSync();
out.afterTwo = { sets: hostSets.length, inserted: main.inserted.slice(), hidden: els['pub-host'].hidden, on: bodyClasses.has('pub-on') };
out.src = (hostSets[0].match(/src="[^"]*"/g) || []);
pub.view = Object.assign({}, DATA.ok, { sha: 'b'.repeat(64) }); publicHostSync(); publicHostSync();
out.newBuild = hostSets.length;
ui.tab = 'log'; publicHostSync();
out.left = { hidden: els['pub-host'].hidden, on: bodyClasses.has('pub-on'), sets: hostSets.length };
ui.tab = 'stats'; publicHostSync();
out.back = { hidden: els['pub-host'].hidden, sets: hostSets.length };
pub.view = { state: 'refused', reasons: ['x'] }; publicHostSync();
out.refused = { hidden: els['pub-host'].hidden, on: bodyClasses.has('pub-on') };
""", {"ok": OK})
    assert r["afterTwo"] == {"sets": 1, "inserted": [["pub-host", "panel"]], "hidden": False, "on": True}
    assert r["src"] == [f'src="/stats/preview/{SHA}/index.html"', f'src="/stats/preview/{SHA}/index.html"', f'src="/stats/preview/{SHA}/card.html"']
    assert r["newBuild"] == 2
    assert r["left"] == {"hidden": True, "on": False, "sets": 2}
    assert r["back"] == {"hidden": False, "sets": 2}                 # hidden, its frames were kept: shown again, nothing loads
    assert r["refused"] == {"hidden": True, "on": False}
    assert "if (stv.publish || document.getElementById('pub-host')) publicHostSync();" in _fn("wireStats")


def test_confirm_then_publish_and_the_answers():
    r = _run(r"""
pub.view = DATA.ok; pub.readAt = Date.now(); ui.tab = 'stats'; stv.publish = true; location.pathname = '/stats/publish';
const TOKEN = 'Zx' + 'x'.repeat(41);
const CONFIRMED = { token: TOKEN, words: ['Publish writes index.html, card.html and .factotum-publish.json into /home/you/site/stats.', DATA.bad, 'Counted without a name: 1 project.'], expires_at: '2026-11-27T19:05:00+00:00', how: 'folder' };
answer = (path, body) => {
  if (path === '/api/stats/public/confirm') return CONFIRMED;
  if (path === '/api/stats/public/publish') return DATA.published;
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
// busy, in place, the token dropped, no Confirm again
answer = (path, body) => {
  if (path === '/api/stats/public/confirm') return CONFIRMED;
  if (path === '/api/stats/public/publish') refuse(409, 'Another Publish or Download is under way; try again in a moment.', { why: 'busy' });
  return DATA.ok;
};
pub.answer = null; tap('confirm', { pubHow: 'folder' }); await settle(); tap('publish'); await settle();
out.busy = P(); out.busyConfirm = pub.confirm;
// lapsed: Confirm again
answer = (path, body) => {
  if (path === '/api/stats/public/confirm') return CONFIRMED;
  if (path === '/api/stats/public/publish') refuse(409, 'That confirmation is more than five minutes old; confirm again.', { why: 'lapsed' });
  return DATA.ok;
};
tap('confirm', { pubHow: 'folder' }); await settle(); tap('publish'); await settle();
out.lapsed = P(); out.lapsedConfirm = pub.confirm;
// stale at Confirm: the preview is read again and Confirm again confirms the build now drawn
const NEW = Object.assign({}, DATA.ok, { sha: 'c'.repeat(64) });
answer = (path, body) => {
  if (path === '/api/stats/public/confirm' && body.sha === DATA.ok.sha) refuse(409, 'The numbers changed since your preview.', { why: 'stale' });
  if (path === '/api/stats/public/confirm') return CONFIRMED;
  if (path === '/api/stats/public/preview') return NEW;
  return {};
};
const before = calls.length;
tap('confirm', { pubHow: 'folder' }); await settle();
out.stale = P(); out.staleReads = calls.slice(before).filter(c => c[0] === '/api/stats/public/preview').length;
tap('confirm', { pubHow: 'folder' }); await settle();
out.again = calls.filter(c => c[0] === '/api/stats/public/confirm').slice(-1)[0][1];
// a refusal of another kind: said, no Confirm again
pub.confirm = null; pub.view = DATA.ok;
answer = (path, body) => { if (path === '/api/stats/public/confirm') refuse(409, 'Set stats.public.title in your config file before publishing.', { why: 'no_title' }); return DATA.ok; };
tap('confirm', { pubHow: 'folder' }); await settle(); out.noTitle = P();
// Download: the same two taps, the zip through fetch and a link clicked in code
answer = (path, body) => (path === '/api/stats/public/confirm' ? Object.assign({}, CONFIRMED, { words: ['Download hands a zip to this browser holding .factotum-publish.json, card.html, index.html and stats.json.'], how: 'download' }) : DATA.ok);
pub.msg = {}; tap('confirm', { pubHow: 'download' }); await settle();
out.dlConfirmed = P();
tap('download'); await settle();
out.fetched = fetched; out.clicked = clicked; out.revoked = revoked; out.dl = P(); out.dlAfter = pub.confirm;
// Remind me later: the overview its answer carries is held, nothing read again
pub.over = Object.assign({}, DATA.over, { stale: { days: 34, why: 'changed' } }); settings = { stats_public: pub.over };
answer = (path, body) => (path === '/api/stats/public/later' ? { later: true, public: DATA.over } : DATA.ok);
const n0 = calls.length; tap('later'); await settle();
out.later = { calls: calls.slice(n0).map(c => c[0]), over: pub.over === null ? null : pub.over.stale, set: settings.stats_public.stale, html: P() };
""", {"ok": OK, "bad": BAD, "published": PUBLISHED, "over": OVER})
    assert [c[:3] for c in r["confirmCalls"]] == [["/api/stats/public/confirm", {"sha": SHA, "how": "folder"}, "POST"]]
    c = r["confirmed"]
    assert r["held"] is True and "Zxxx" not in c
    assert "Publish writes index.html, card.html and .factotum-publish.json into /home/you/site/stats." in c and "Counted without a name: 1 project." in c
    assert "<img" not in c and "&lt;img src=x onerror=alert(1)&gt;" in c and 'id="pub-publish"' in c and 'id="pub-cancel"' in c
    assert [c[:3] for c in r["publishCalls"]] == [["/api/stats/public/publish", {"token": "Zx" + "x" * 41}, "POST"]]
    a = r["answered"]
    assert r["after"] is None and 'id="pub-answer"' in a
    assert "At a glance: new." in a and "Skills: now shown." in a and "Signals: no longer shown." in a and "Finished tasks by month: changed." in a
    assert "Share of estimated effort" not in a                        # a panel left as it was is not listed
    assert "Written: index.html, card.html and .factotum-publish.json." in a and "Removed: stats.json." in a and "Unchanged: notes.txt." in a
    assert "Look at the changes in your repository, then add, commit and push. Your host may take some minutes." in a and a.count("Paste this once into your own page:") == 1
    pre = re.search(r'<pre class="pubsnippet" id="pub-snippet">(.*?)</pre>', a, re.S).group(1)
    assert "<iframe" not in pre and pre.startswith("&lt;iframe src=&quot;stats/card.html&quot;") and "&lt;/iframe&gt;" in pre
    assert r["busyConfirm"] is None and "Another Publish or Download is under way; try again in a moment." in r["busy"] and "Confirm again" not in r["busy"]
    assert 'id="pub-publish"' not in r["busy"] and 'id="pub-confirm-folder"' in r["busy"]
    assert r["lapsedConfirm"] is None and "That confirmation is more than five minutes old; confirm again." in r["lapsed"] and 'id="pub-again-folder"' in r["lapsed"]
    assert "The numbers changed since your preview." in r["stale"] and 'id="pub-again-folder"' in r["stale"] and r["staleReads"] == 1
    assert r["again"] == {"sha": "c" * 64, "how": "folder"}
    assert "Set stats.public.title in your config file before publishing." in r["noTitle"] and "Confirm again" not in r["noTitle"]
    assert "Download hands a zip to this browser" in r["dlConfirmed"] and 'id="pub-download"' in r["dlConfirmed"]
    assert r["fetched"] == [["/api/stats/public/download", "POST", {"Content-Type": "application/json"}, {"token": "Zx" + "x" * 41}]]
    assert r["clicked"] == [{"href": "blob:1", "download": "work-record.zip"}] and r["revoked"] == ["blob:1"] and r["dlAfter"] is None
    assert "work-record.zip was handed to your browser." in r["dl"]
    lt = r["later"]
    assert lt["calls"] == ["/api/stats/public/later"] and lt["over"] is None and lt["set"] is None
    assert "The reminder is put off." in lt["html"] and 'id="pub-later"' not in lt["html"]


def test_highlights_flags_and_audiences():
    r = _run(r"""
// the listing route failing: the preview's counts are never drawn as rows
pub.view = DATA.ok; pub.hl = null;
answer = path => { if (path === '/api/stats/highlights') refuse(409, 'x'); return path === '/api/stats/public/preview' ? DATA.ok : {}; };
await publicRead(); out.countsOnly = { hl: pub.hl, html: P() };
pub.view = DATA.ok; pub.readAt = Date.now(); pub.hl = DATA.listing;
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
    assert r["countsOnly"]["hl"] is None and 'id="pub-hl"' not in r["countsOnly"]["html"]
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
const sp = Object.assign({}, DATA.over, { highlights: Object.assign({}, DATA.over.highlights, { run_cents: [3, 4], day_usd: 0.6 }) });
out.html = statsSettingsHtml({ effective: eff, stats_public: sp, stats_tags: null }, TIME_WORD);
out.older = statsSettingsHtml({ effective: { 'stats.time.ask': true }, stats_tags: null }, TIME_WORD);
out.noView = statsSettingsHtml({ effective: eff, stats_tags: null }, TIME_WORD);
tap('open'); out.open = { tab: ui.tab, publish: stv.publish, path: location.pathname };
""", {"bad": BAD, "over": OVER})
    h = r["html"]
    assert 'id="s-claude.highlights.enabled" data-key="claude.highlights.enabled" checked' in h
    sub = "One small Claude run with no tools writes one sentence about a multi-step task you finish in a project you show by name, or a task you ask for. Nothing is shown until you approve it. About 3 to 4 cents a draft at API prices; at most 60 cents a day, taps included."
    assert "Draft highlights" in h and sub in h
    assert 'id="s-stats.publish.remind" data-key="stats.publish.remind" checked' in h and "Remind me when my public page is stale" in h
    assert 'type="number" id="s-stats.publish.stale_days" data-key="stats.publish.stale_days" value="30" min="7" max="365"' in h
    assert "num('stats.publish.stale_days', 7, 365)" in _fn("publicSettingsHtml")      # the form tests/test_review_fixes_c.py reads against config.MINIMA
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


# ---- the fix pass (2026-11-27) ------------------------------------------------------------------------------------------------------

def test_the_highlights_switch_says_the_servers_figures():
    """Item 7: the switch's cost clause is built from the overview's `highlights.run_cents` and `day_usd`; the page holds no figure."""
    r = _run(r"""
const eff = { 'claude.highlights.enabled': true };
const with_ = h => statsSettingsHtml({ effective: eff, stats_public: Object.assign({}, DATA.over, { highlights: Object.assign({}, DATA.over.highlights, h) }), stats_tags: null }, TIME_WORD);
out.a = with_({ run_cents: [3, 4], day_usd: 0.6 });
out.b = with_({ run_cents: [5, 9], day_usd: 1.25 });
out.none = with_({});
out.runOnly = with_({ run_cents: [2, 3] });
""", {"over": OVER})
    base = "One small Claude run with no tools writes one sentence about a multi-step task you finish in a project you show by name, or a task you ask for. Nothing is shown until you approve it."
    assert base + " About 3 to 4 cents a draft at API prices; at most 60 cents a day, taps included.<" in r["a"]
    assert base + " About 5 to 9 cents a draft at API prices; at most $1.25 a day, taps included.<" in r["b"]
    assert base + "<" in r["none"] and "cents" not in r["none"].split(base)[1][:40]
    assert base + " About 2 to 3 cents a draft at API prices.<" in r["runOnly"]
    assert not re.search(r"\d\s*cents|\$\d", _const("PUBLIC_WORD") + _fn("publicSwitchCost") + _fn("publicSettingsHtml"))


def test_the_refused_preview_draws_his_conflicts():
    """Items 1 and 9: the refused state draws `private.conflicts` under the fixed line, each name through esc with its slot."""
    r = _run(r"""
const W = PUBLIC_WORD;
out.with_ = publicPreviewHtml({ state: 'refused', reasons: ['A kind, skill or signal name holds the name of a project that is not shown by name.'],
  private: { conflicts: [{ slot: 'skill', name: DATA.bad }, { slot: 'project', name: 'Garden Lab with Quiet Desk' }] } }, W, {});
out.empty = publicPreviewHtml({ state: 'refused', reasons: ['x'], private: { conflicts: [] } }, W, {});
out.bare = publicPreviewHtml({ state: 'refused', reasons: ['x'] }, W, {});
""", {"bad": BAD})
    line = "These names would have named a project you do not show: give the entry a public_name in your tag lists, or retire it."
    h = r["with_"]
    assert line in h and "data-pub-conflicts" in h and "<img" not in h and "<b>&lt;img src=x onerror=alert(1)&gt; &amp; &quot;q&quot; $&amp;</b>" in h
    assert "<span class=\"sub\">a skill</span>" in h and "<b>Garden Lab with Quiet Desk</b> <span class=\"sub\">a project's public name</span>" in h
    assert h.index("pubreasons") < h.index("data-pub-conflicts")
    assert line not in r["empty"] and line not in r["bare"]


def test_a_hidden_refusal_is_said_in_place():
    """Item 2: Approve answered 409 `hidden`: the server's sentence under the highlight, the preview not read again."""
    r = _run(r"""
pub.view = DATA.ok; pub.readAt = Date.now(); pub.hl = DATA.listing;
answer = (path, body) => { if (path === '/api/stats/highlights/6/approve') refuse(409, 'That sentence holds a name that cannot go on the public page: edit it out.', { why: 'hidden' }); return DATA.ok; };
publicInput({ type: 'change', target: { dataset: { hlFlag: '6' }, value: 'Whitcombe', checked: true } });
const n0 = calls.length; tap('hl-approve', { hlId: '6' }); await settle();
out.html = P(); out.after = calls.slice(n0).map(c => c[0]);
""", {"ok": OK, "listing": LISTING})
    card = r["html"][r["html"].index('data-hl-card="6"'):]
    assert 'data-pub-msg="hl:6">That sentence holds a name that cannot go on the public page: edit it out.</p>' in card
    assert r["after"] == ["/api/stats/highlights/6/approve"]


def test_the_wide_frame_has_a_row_of_its_own():
    """Item 9: the page at full width on a row of its own; the phone (390 px) and the card (320 x 260) side by side below it;
    under 700 px they stack."""
    r = _run("out.host = publicHostHtml(DATA.ok, PUBLIC_WORD);", {"ok": OK})
    h = r["host"]
    wide, small, phone, card = (h.index(x) for x in ('class="pubfig pubwidefig"', 'class="pubsmall"', 'class="pubfig pubphonefig"', 'class="pubfig pubcardfig"'))
    assert wide < small < phone < card and h.index("</figure>", wide) < small
    css = (WEB / "app.css").read_text(encoding="utf-8")
    assert re.search(r"\n\.pubframes \{[^}]*flex-direction: column", css) and re.search(r"\n\.pubsmall \{ display: flex;", css)
    assert re.search(r"\n\.pubwidefig \{ width: 100%; \}", css) and ".pubphonefig { flex: 0 0 390px; }" in css
    narrow = css[css.index("@media (max-width: 700px)", css.index(".pubvis")):]
    assert ".pubsmall { flex-direction: column; }" in narrow[:narrow.index("}\n}")]
