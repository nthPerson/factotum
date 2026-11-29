"""Task stats 1s, Task 5: the Stats tab on the page. The tab between Projects and Log with its own address; the eleven panels drawn from
GET /api/stats/panels (the engine's numbers, Python's sentences, every name as text); "Not enough records yet" where the record does not
cover the period; the phone's folds; "How long did these take?" with Undo; the box as a chat turn of origin `stats`; an older answer
dropped; Settings → Stats' Canvas read. The page's functions are cut out of factotum/web/app.js by name and run in node on its stdin;
the answers they draw are the real routes' answers on tests/stats_world.py's made-up world."""
import json
import re
import subprocess

import pytest
from fastapi.testclient import TestClient

import stats_world as W
from factotum import api
from test_aloud_page import HTML, JS, NODE, _fn
from test_stats_surfaces import fixed_day, world  # noqa: F401  (fixtures)

BAD = "<img src=x onerror=alert(1)> & \"q\""
FORBIDDEN = ("blocked", "dependency", "worked", "logged", "spent", "weekend", "day off", "working week", "percent")


def _const(name):
    m = re.search(rf"\n  (?:const|let) {name} = .*", JS)
    assert m, name
    return m.group(0)


# "cal": the Calendar tab, stage 2: load() marks its answer stale
CONSTS = ("RESUME_WORD", "STATS_WORD", "STATS_PANELS", "TIME_WORD", "TIME_KEYS", "BOX_PLACE", "DRAFT_BOXES", "folded", "stv", "TAG_WORD", "tgs", "cal")
NEW = ("statsClean", "statsFill", "statsDay", "statsSpanDays", "statsBarHtml", "statsPanelHtml", "statsFigsHtml", "statsColsHtml", "statsBarsHtml",
       "statsShareHtml", "statsRangeRowsHtml", "statsMsHtml", "statsTableHtml", "statsChartHtml", "statsNotesHtml", "statsKey", "statsCap",
       "statsSplitName", "statsFlowHtml", "statsFollowHtml", "statsWhereHtml", "statsMultiHtml", "statsSourcesHtml", "statsDaysHtml",
       "statsRhythmHtml", "statsPeopleHtml", "statsClaudeHtml", "statsEstimatesHtml", "statsCurioHtml", "statsPanelsHtml", "statsTimeHtml",
       "statsQuery", "loadStats", "statsPlaceHtml", "statsFolded", "statsFold", "renderStats", "statsSet", "wireStats", "statsAnswer",
       "statsCanvasLine", "statsCanvasRead", "statsCanvasPoll", "statsSettingsClick", "statsSettingsChange", "statsSettingsHtml",
       "statsTagName", "statsKindsHtml", "statsSignalsHtml", "tagsSettingsHtml", "tagsState")
FUNCS = NEW + ("resumeQuery", "resumeFields", "resumeHtml", "resumeSync", "resumeRead", "statsHeadCount", "statsCount", "placeOf", "placeHtml", "closedBox", "typingNow", "isDraftBox", "sendTurn", "parseAddress", "load")

HARNESS = r"""
const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
let phone = false;
const PHONE = () => phone;
let folds = {};
function setFold(key, shut) { folds[key] = !!shut; }
const ui = { tab: 'stats', page: null, sel: new Set(), findOpen: false, remOpen: null, dueOpen: null };
const draft = { cmd: '', ask: '', pick: '', outcome: '', askToday: '', askSearch: '', askSg: '', askStats: '', aloudType: '', picks: {}, edit: {}, step: {} };
const chat = { busy: false, place: null, threads: null };
const places = new Map();
let renders = 0, logData = {}, settings = { effective: {}, stats_canvas: null };
const render = () => { renders++; };
const toasts = [];
const toast = (...a) => { toasts.push(a); };
const detailCache = new Map(), opened = [];
const openPage = id => { opened.push(id); };
const loadPlace = pl => { pl.loaded = true; };
const md = s => esc(s);
const calls = [];
let answer = (path, body) => ({});
const api = async (path, opts) => { const body = opts && opts.body ? JSON.parse(opts.body) : null; calls.push([path, body]); return answer(path, body); };
const settle = async () => { for (let i = 0; i < 10; i++) await new Promise(r => setImmediate(r)); };
const setTimeout = () => 0;
const drawnIds = new Set();
const drawn = id => drawnIds.has(id), aloudTypedOpen = () => false, edTyped = () => false, rvNoteNow = () => '';
const document = { activeElement: null, getElementById: id => (id === 'today-label' ? { textContent: '' } : null) };
// load()'s neighbours
let pending = [], summary = null, detailGen = 0;
const find = { cache: new Map(), done: null, found: null }, srch = { stale: false }, tray = { booted: true, carryFailed: '' };
const sumBusy = () => false, loadTasks = async () => {}, trayBoot = async () => {}, carryOldTray = async () => {}, loadCount = async () => {};
const cardsReload = () => {}, watchSummary = () => {}, refreshEnded = () => {}, TODAY = () => new Date('2026-11-26T12:00:00');
const location = { pathname: '/', hash: '' };
const TABS = ['today', 'calendar', 'review', 'chat', 'search', 'timeline', 'projects', 'stats', 'log', 'settings'];      // moved on purpose (calendar edit and Talk, 2026-11-28): Calendar is the second tab
// the chat turn's network: what was posted, and a stream that answers at once
const posted = [];
const fetch = async (path, opts) => { posted.push([path, JSON.parse(opts.body)]); return { status: 200, ok: true }; };
const readTurn = async (resp, cb) => { cb({ type: 'meta', thread_id: 9 }); cb({ type: 'done', result: { thread_id: 9, message_id: 3, reply_md: 'ok', cost_usd: 0.03 } }); };
const noteBuild = () => {}, expired = () => false, signedOut = () => {}, attachedIds = () => [77];
const sq = {}, CANNED_SAID = {};
// a panel's fake: its controls as stubs read from the HTML, by attribute
function attrsOf(s) { const a = {}; for (const m of s.matchAll(/([\w-]+)(?:="([^"]*)")?/g)) a[m[1]] = m[2] === undefined ? '' : m[2]; return a; }
const camel = k => k.replace(/-(\w)/g, (_, c) => c.toUpperCase());
function panelOf(html) {
  return { querySelectorAll(sel) {
    const m = /^\[([\w-]+)\]$/.exec(sel), out = [];
    for (const t of html.matchAll(/<(\w+)([^>]*)>/g)) { const a = attrsOf(t[2]); if (m && m[1] in a) { const ds = {}; for (const k of Object.keys(a)) if (k.startsWith('data-')) ds[camel(k.slice(5))] = a[k]; out.push({ dataset: ds, onclick: null }); } }
    return out;
  } };
}
"""


def _run(body, data=None):
    if NODE is None:
        pytest.skip("node is not installed")
    code = "\n".join(_const(c) for c in CONSTS) + "\n" + "\n".join(_fn(f) for f in FUNCS)
    script = (HARNESS + code + f"\nconst DATA = {json.dumps(data or {})};\n(async () => {{\nconst out = {{}};\n" + body
              + "\nrequire('fs').writeSync(1, JSON.stringify(out) + '\\n');\n})().then(() => process.exit(0), e => { console.error(e && e.stack || e); process.exit(1); });\n")
    # written synchronously (1b): with the two tag panels a page is over a pipe's buffer, and process.exit() would cut an asynchronous write
    got = subprocess.run([NODE, "-"], input=script, capture_output=True, text=True, timeout=30)
    assert got.returncode == 0, got.stderr[-3000:]
    return json.loads(got.stdout.strip().splitlines()[-1])


@pytest.fixture
def answers(conn, cfg, world, tmp_path):
    """The real routes' answers on the made-up world: this month, September (before the record), this month compared and split."""
    client = TestClient(api.create_app(cfg, db_path=str(tmp_path / "t.db")))
    out = {}
    for name, p in (("month", {"period": "this_month"}), ("sept", {"period": "custom", "from": "2026-09-01", "to": "2026-09-30"}),
                    ("cmp", {"period": "this_month", "compare": "true", "split": "project"})):
        out[name] = client.get("/api/stats/panels", params=p).json()
    out["list"] = client.get("/api/stats/time/waiting", params={"period": "this_month"}).json()
    return out


def _esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


DRAW = "stv.res = DATA.res; stv.list = DATA.list || null; stv.at = Date.now(); stv.p = Object.assign({}, stv.p, DATA.p || {});\n"


def test_the_tab_is_between_projects_and_log_and_has_an_address(conn, cfg, tmp_path):
    # the Calendar tab, stage 2 (moved on purpose): Calendar after Timeline; Stats is still between Projects and Log
    order = ["today", "calendar", "review", "chat", "search", "timeline", "projects", "stats", "log", "settings"]  # moved on purpose (calendar edit and Talk, 2026-11-28): Calendar is the second tab
    assert re.findall(r"'(\w+)'", re.search(r"\n  const TABS = \[(.*?)\];", JS).group(1)) == order
    assert list(api.PAGE_TABS) == order
    assert re.findall(r'<button role="tab" data-tab="(\w+)"', HTML) == order
    r = _run("location.pathname = '/stats'; out.tab = parseAddress().tab;")
    assert r["tab"] == "stats"
    page = TestClient(api.create_app(cfg, db_path=str(tmp_path / "t.db"))).get("/stats")
    assert page.status_code == 200 and 'data-tab="stats"' in page.text
    words = re.search(r"\n  const STATS_WORD = .*", JS).group(0).lower()
    assert not [w for w in FORBIDDEN if re.search(rf"\b{w}\b", words)]


def test_each_panel_draws_its_numbers_and_pythons_lines(answers):
    res = answers["month"]
    res["panels"]["where"]["rows"][0]["key"] = BAD
    res["panels"]["people"]["rows"][0]["name"] = BAD
    res["panels"]["multi"]["rows"][0]["name"] = BAD
    res["words"]["request"] = BAD + " " + res["words"]["request"]
    res["words"]["panels"]["flow"]["lines"].append(BAD)
    lst = answers["list"]
    lst["waiting"][0]["name"] = BAD
    r = _run(DRAW + "out.h = renderStats();", {"res": res, "list": lst})
    h = r["h"]
    assert "<img" not in h and _esc(BAD) in h
    assert h.count(_esc(BAD)) >= 6
    for k in ("flow", "follow", "where", "multi", "sources", "days", "rhythm", "people", "claude", "estimates", "curio"):
        w = res["words"]["panels"][k]
        assert f'data-panel="{k}"' in h, k
        assert _esc(w["head"]) in h, k
        for line in w["lines"]:
            assert _esc(line) in h, (k, line)
    assert h.index('data-panel="flow"') < h.index('data-panel="follow"') < h.index('data-panel="curio"') < h.index("sttime") < h.index('id="stats-ask"')
    flow = res["panels"]["flow"]["figures"]
    assert f'<span class="n">{flow["came"]}</span><span class="l">came in</span>' in h and '41 came in' in h
    assert "Outside deadlines" in h and "Your own commitments" in h and 'role="img"' in h
    assert "Show the figures as a table" in h and 'class="stcol part"' in h
    assert re.findall(r'data-stans="(\d+)" data-bucket="(\w+)"', h)[:7] == [(str(lst["waiting"][0]["id"]), b) for b in
                                                                         ("under_30", "hour", "few_hours", "day", "few_days", "week_plus", "unsure")]
    assert h.count('class="sttask"') == 3 and "10 more" in h
    assert f'href="/t/{lst["waiting"][0]["id"]}"' in h


def test_compare_and_split_draw_the_period_before_and_the_split_rows(answers):
    res = answers["cmp"]
    r = _run(DRAW + "out.h = renderStats(); stv.tables.add('flow:weeks'); out.t = renderStats();", {"res": res, "p": {"compare": True, "split": "project"}})
    h = r["h"]
    assert 'class="stcol before' in h and 'class="stcol sep"' in h and "against 5" in h
    assert "Project A" in h and "Compare with the month before" in h
    assert 'class="utable"' in r["t"] and "Hide the table" in r["t"]


def test_too_little_data_draws_the_none_sentence(answers):
    res = answers["sept"]
    r = _run(DRAW + "out.h = renderStats();", {"res": res, "p": {"period": "custom", "from": "2026-09-01", "to": "2026-09-30"}})
    h = r["h"]
    for k in ("multi", "rhythm", "claude"):
        none = res["words"]["panels"][k]["none"]
        assert none and f'<p class="stnone">{_esc(none)}</p>' in h, k
    assert "Not enough records yet. Kept since 1 November 2026." in h      # the own commitments' box, before the record
    assert "%" not in re.sub(r"<[^>]*>", "", h)
    assert 'id="st-from"' in h and 'id="st-to"' in h


def test_the_folds_on_a_phone(answers):
    res = answers["month"]
    r = _run(DRAW + r"""
phone = true;
const state = h => Object.fromEntries([...h.matchAll(/<section class="stp( folded)?" data-panel="(\w+)">/g)].map(m => [m[2], !m[1]]));
out.first = state(renderStats());
out.body = renderStats().includes('data-panel="where"><h3>') && /data-panel="where">.*?<div class="fhead">[^<]+<\/div><\/section>/.test(renderStats());
statsFold('where');
out.after = state(renderStats());
out.renders = renders;
phone = false; folds = {};
out.desk = state(renderStats());
""", {"res": res})
    assert r["first"]["flow"] and r["first"]["follow"]
    assert not any(v for k, v in r["first"].items() if k not in ("flow", "follow"))
    assert r["body"] is True
    assert r["after"]["where"] is True and r["after"]["multi"] is False and r["renders"] >= 1
    assert all(r["desk"].values())


def test_a_time_answer_from_the_list_saves_with_undo(answers):
    r = _run(DRAW + r"""
answer = (p, b) => p.startsWith('/api/tasks/') ? { batch_id: 77, applied: 1 } : p.startsWith('/api/stats/panels') ? DATA.res : DATA.list;
const h = statsTimeHtml(DATA.list, STATS_WORD, TIME_WORD, { max: 3 });
wireStats(panelOf(h));
calls.length = 0;
await statsAnswer(218, 'day'); await settle();
out.calls = calls.map(c => [c[0].split('?')[0], c[1]]); out.toasts = toasts.slice();
calls.length = 0; toasts.length = 0;
answer = (p, b) => { if (p.startsWith('/api/tasks/')) { const e = new Error('409'); e.status = 409; throw e; } return p.startsWith('/api/stats/panels') ? DATA.res : DATA.list; };
await statsAnswer(218, 'hour'); await settle();
out.gone = toasts.slice(); out.again = calls.map(c => c[0].split('?')[0]);
phone = true; out.phone = statsTimeHtml(DATA.list, STATS_WORD, TIME_WORD, { max: 2 });
out.answered = statsTimeHtml(DATA.list, STATS_WORD, TIME_WORD, { max: 2, answered: true });
""", {"res": answers["month"], "list": answers["list"]})
    assert r["calls"][0] == ["/api/tasks/218/time", {"bucket": "day", "how": "later"}]
    assert sorted(c[0] for c in r["calls"][1:]) == ["/api/stats/panels", "/api/stats/time/waiting"]
    assert r["toasts"] == [["Saved", True, {"batch": 77}]]
    assert r["gone"] == [["Not saved: Task-218 is not finished any more."]]
    assert sorted(r["again"][1:]) == ["/api/stats/panels", "/api/stats/time/waiting"]
    assert r["phone"].count('class="sttask"') == 2 and "11 more" in r["phone"] and "Answers you gave (8)" in r["phone"]
    assert 'data-bucket="few_days" aria-pressed="true"' in r["answered"] and "Answers you gave can be changed here too." in r["answered"]


def test_the_box_keeps_its_text_and_sends_the_parameters(answers):
    r = _run(DRAW + r"""
draft.askStats = 'which project slipped most?';
out.h = renderStats(); out.h2 = renderStats();
out.hidden = typingNow(); drawnIds.add('stats-ask');
out.typing = typingNow(); draft.askStats = ''; out.empty = typingNow();
out.box = isDraftBox('stats-ask');
stv.p = { period: 'last_month', from: '', to: '', compare: true, split: 'project' };
await sendTurn(placeOf('stats', null), 'which project slipped most?', null, 'askStats');
out.posted = posted;
""", {"res": answers["month"]})
    assert '<textarea id="stats-ask"' in r["h"] and "which project slipped most?</textarea>" in r["h"] and r["h"] == r["h2"]
    assert r["hidden"] is False and r["typing"] is True and r["empty"] is False and r["box"] is True
    path, body = r["posted"][0]
    assert path == "/api/chat/turn" and body["origin"] == "stats" and body["attached"] == []
    assert body["stats"] == {"period": "last_month", "from": "", "to": "", "compare": True, "split": "project"}


def test_an_older_answer_is_dropped(answers):
    r = _run(r"""
const pend = [];
answer = (p) => new Promise(res => pend.push({ p, res }));
stv.p.period = 'last_month'; const a = loadStats();
stv.p.period = 'this_month'; const b = loadStats();
await settle();
const of = (period, kind) => pend.find(x => x.p.includes('period=' + period) && x.p.includes(kind));
of('this_month', 'panels').res({ tag: 'second' }); of('this_month', 'waiting').res({ waiting: [] }); await b;
of('last_month', 'panels').res({ tag: 'first' }); of('last_month', 'waiting').res({ waiting: [] }); await a;
out.tag = stv.res.tag; out.loading = stv.loading;
""")
    assert r == {"tag": "second", "loading": False}


def test_the_canvas_tap_and_its_states():
    r = _run(r"""
const S = (c) => statsCanvasLine(c, STATS_WORD);
out.lines = [S({ scheduler: false, token: true }), S({ scheduler: true, token: false }), S({ scheduler: true, token: true, requested: '2026-11-26T09:00' }),
  S({ scheduler: true, token: true, requested: null, last: { at: '2026-11-26T09:01:00', ok: true, line: 'Canvas states kept for 3 tasks' } }),
  S({ scheduler: true, token: true, requested: null, last: { at: '2026-11-26T09:01:00', ok: false, line: null } })];
settings = { effective: {}, stats_canvas: { scheduler: true, token: true, requested: null, last: null } };
out.html = statsSettingsHtml(settings, TIME_WORD);
out.off = statsSettingsHtml({ effective: {}, stats_canvas: { scheduler: false, token: true } }, TIME_WORD);
statsSettingsChange({ target: { id: 'st-canvas-days', value: '365' } });
answer = () => ({ asked: true });
out.clicked = statsSettingsClick({ closest: sel => sel === '[data-st-canvas]' ? {} : null });
await settle();
out.calls = calls.slice(); out.after = statsSettingsHtml(settings, TIME_WORD);
""")
    assert r["lines"][0] == "This instance runs no scheduler, so nothing here can read Canvas."
    assert r["lines"][1] == "Canvas is not set up here: no Canvas token."
    assert r["lines"][2] == "Asked. The scheduler reads it within a minute."
    assert r["lines"][3].startswith("Last read ") and r["lines"][3].endswith(": Canvas states kept for 3 tasks")
    assert r["lines"][4] == "The last read failed. The Log has the reason."
    assert '<option value="100" selected>the last 100 days</option>' in r["html"] and "Read what Canvas still knows" in r["html"]
    assert "data-st-canvas>" in r["html"] and "data-st-canvas disabled" in r["off"] and 'data-key="st-canvas' not in r["html"]
    assert r["clicked"] is True and r["calls"] == [["/api/stats/canvas/states", {"days_back": 365}]]
    assert "Asked. The scheduler reads it within a minute." in r["after"] and "data-st-canvas disabled" in r["after"]


def test_nothing_of_the_voice_is_named():
    lines = JS.split("\n")
    for name in NEW:
        body = _fn(name)
        assert not re.search(r"\baloud\w*\s*\(|\baloud\.|ALOUD_", body), name
        i = next(n for n, x in enumerate(lines) if re.match(rf"  (async )?function {name}\(", x))
        assert lines[i - 1].startswith("  // "), name
    for c in ("STATS_WORD", "STATS_PANELS", "stv"):
        assert "aloud" not in _const(c), c


def test_an_apply_or_an_undo_marks_the_stats_stale(answers):
    """load() runs after every Apply and Undo (the toast's Undo, History's, the tray's Apply): the Stats tab reads again when drawn."""
    r = _run(DRAW + r"""
answer = p => (p.startsWith('/api/stats/panels') ? DATA.res : p.startsWith('/api/stats/time') ? { waiting: [] } : {});
renderStats(); out.before = calls.filter(c => c[0].startsWith('/api/stats/')).length;
await load(); renderStats(); await settle();
out.after = calls.filter(c => c[0].startsWith('/api/stats/')).map(c => c[0].split('?')[0]).sort();
""", {"res": answers["month"]})
    assert r["before"] == 0 and r["after"] == ["/api/stats/panels", "/api/stats/time/waiting"]


def test_each_heading_says_the_number_its_words_name_and_the_lesser_facts_fold(answers):
    res = answers["month"]
    res["panels"]["flow"]["base"] = 130
    r = _run(DRAW + r"""
const head = (h, k) => { const t = (new RegExp('data-panel="' + k + '"><h3>(.*?)</h3>').exec(h) || [])[1] || ''; return (/<span class="base">([^<]*)<\/span>/.exec(t) || [])[1] || ''; };
const h = renderStats();
out.heads = Object.fromEntries(STATS_PANELS.map(k => [k, head(h, k)]));
out.fold = /<details class="stmore" data-stmore><summary>[^<]*<\/summary><div>(.*?)<\/div><\/details>/.exec(h)[1];
stv.more = true; out.open = renderStats().includes('data-stmore open');
out.one = statsCount(STATS_WORD.bases.sources, 1) + ' | ' + statsCount(STATS_WORD.bases.rhythm, 1) + ' | ' + statsCount(STATS_WORD.bases.sources, 2);
""", {"res": res})
    p = res["panels"]
    assert r["heads"]["flow"] == f'{p["flow"]["figures"]["came"]} came in' and "130" not in r["heads"]["flow"]
    assert r["heads"]["follow"] == ""
    assert r["heads"]["multi"] == f'{p["multi"]["tasks"]} tasks with steps' and r["heads"]["people"] == f'{p["people"]["owed"]["tasks"]} tasks owed'
    assert r["heads"]["sources"] == f'{sum(x["tasks"] for x in p["sources"]["rows"])} tasks' and r["heads"]["rhythm"] == f'{p["rhythm"]["closes"]["n"]} closes'
    assert r["heads"]["claude"] == f'{p["claude"]["offered"]} offered' and r["heads"]["estimates"] == f'{p["estimates"]["answers"]} answers'
    lines, n = res["words"]["panels"]["follow"]["lines"], res["words"]["panels"]["follow"]["lesser"]
    assert n == 4 and all(_esc(x) in r["fold"] for x in lines[-n:]) and _esc(lines[-n - 1]) not in r["fold"]
    assert r["open"] is True and r["one"] == "1 task | 1 close | 2 tasks"


def test_the_phone_default_follows_the_full_list_when_a_panel_is_missing(answers):
    res = answers["month"]
    del res["panels"]["flow"]
    r = _run(DRAW + r"""
phone = true;
const h = renderStats();
out.state = Object.fromEntries([...h.matchAll(/<section class="stp( folded)?" data-panel="(\w+)">/g)].map(m => [m[2], !m[1]]));
statsFold('where'); out.where = /<section class="stp" data-panel="where">/.test(renderStats());
""", {"res": res})
    assert r["state"]["follow"] is True and r["state"]["where"] is False and r["where"] is True


def test_the_where_heading_drops_below_large_when_large_tasks_are_in_the_hours(answers):
    res = answers["month"]
    r = _run(DRAW + r"""
const head = h => ((/data-panel="where"><h3>(.*?)<\/h3>/.exec(h) || [])[1] || '').replace(/^.*<span class="base">([^<]*)<\/span>.*$/, '$1');
const cap = h => (/data-panel="where">[\s\S]*?<p class="stcap">([^<]*)<\/p>/.exec(h) || [])[1] || '';
let h = renderStats(); out.below = head(h); out.capBelow = cap(h);
stv.res.panels.where.large_counted = true;
h = renderStats(); out.all = head(h); out.capAll = cap(h);
""", {"res": res})
    n = res["panels"]["where"]["base"]
    assert res["panels"]["where"]["large_counted"] is False
    assert r["below"] == f"{n} tasks below large" and r["all"] == f"{n} tasks with a size"
    assert "below large" in r["capBelow"] and r["capAll"] and "below large" not in r["capAll"]
