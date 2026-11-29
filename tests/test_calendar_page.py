"""The Calendar tab, stage 2, Task 3: the tab on the page (design 2026-11-28 §6.1, §6.2, §6.3 Month and Year; D7, D10, D14, C4, C15).
A tenth tab after Timeline at /calendar; the bar (the arrows, Today, the span in words, the zooms, the five pills and the legend); Month's
five weeks with each kind named or counted by its pill; the Year view's shades, red dots and totals; the state kept in this browser under
`factotum.calendar`; the page's own staged plan and Done laid over the answer at once; the answer asked again after an Apply or a new tray
revision; the tab's keys. The page's functions are cut out of factotum/web/app.js by name and run in node on its stdin; the answers they
draw are GET /api/calendar's own answers on a made-up world (names and event titles made up), so the page reads the real shape."""
import copy
import json
import os
import re
import subprocess
from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient

import test_screen_lists as SL
from factotum import api, batches, reminders
from factotum.db import set_setting
from factotum.gcal import KEPT_KEY
from test_aloud_page import HTML, JS, NODE, _fn

D = date(2026, 11, 28)
BAD = "<img src=x onerror=alert(1)>"
FORBIDDEN = ("blocked", "dependency", "overdue", "slipped", "late", "worked", "logged", "spent")
CONTROLLER = re.compile(r"\baloud|\bALOUD_|\brvSettles\b|\bRV_SETTLE_MS\b|\bRV_FREE\b|\bSILENT_WAV\b")
DAY_KEYS = {"due", "hard", "planned", "created", "finished", "events"}


def _const(name):
    m = re.search(rf"\n  (?:const|let) {name} = .*", JS)
    assert m, name
    return m.group(0)


TRY = re.search(r"\n  try \{ Object\.assign\(cal, calClean\(.*", JS).group(0)
CONSTS = ("CAL_WORD", "cal", "dayWords", "TABS")
FUNCS = ("calClean", "calSave", "calDate", "calIso", "calAdd", "calFill", "calLongDay", "calSpan", "calMove", "calSpanWords", "calQuery",
         "calNeeds", "calLoad", "calRedraw", "calLay", "calLines", "calCountsHtml", "calLineHtml", "calBarHtml", "calCellHtml",
         "calMonthHtml", "calInterimHtml", "calShade", "calYearCount", "calMonthTotal", "calYearHtml", "renderCalendar", "wireCalendar",
         "calKey", "parseAddress", "load")

HARNESS = r"""
const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const calls = [];
let answer = path => (/detail=counts/.test(path) ? DATA.year : DATA.month);
const api = (path, opts) => { calls.push({ path, body: opts && opts.body ? opts.body : null, method: (opts && opts.method) || 'GET' });
  return Promise.resolve().then(() => answer(path)).then(a => { if (a instanceof Error) throw a; return JSON.parse(JSON.stringify(a)); }); };
let renders = 0, typing = false, phone = false, touch = false;
const PHONE = () => phone, TOUCH = () => touch, typingNow = () => typing;
const afterPress = (k, f) => f();
const toasts = [];
const toast = (...a) => { toasts.push(a); };
const tray = { rev: 0, booted: true, carryFailed: '' };
let staged = new Map();
const data = { today: '2026-11-28' };
const ui = { tab: 'calendar', page: null, card: null, sheet: null };
const store = new Map();
let storeThrows = false;
const localStorage = { getItem: k => { if (storeThrows) throw new Error('no storage'); return store.has(k) ? store.get(k) : null; },
  setItem: (k, v) => { if (storeThrows) throw new Error('no storage'); store.set(k, String(v)); } };
const signedout = { hidden: true };
const location = { pathname: '/', hash: '' };
function attrsOf(s) { const a = {}; for (const m of s.matchAll(/([\w-]+)(?:="([^"]*)")?/g)) a[m[1]] = m[2] === undefined ? '' : m[2]; return a; }
const camel = k => k.replace(/-(\w)/g, (_, c) => c.toUpperCase());
function panelOf(html) {
  const els = [];
  for (const t of html.matchAll(/<(\w+)([^>]*)>/g)) { const a = attrsOf(t[2]), ds = {}; for (const k of Object.keys(a)) if (k.startsWith('data-')) ds[camel(k.slice(5))] = a[k]; els.push({ attrs: a, dataset: ds, onclick: null }); }
  return { els, querySelectorAll(sel) { const m = /^\[([\w-]+)\]$/.exec(sel); return els.filter(e => m && m[1] in e.attrs); },
    click(attr, val) { const e = els.find(x => attr in x.attrs && (val === undefined || x.attrs[attr] === val)); if (!e) throw new Error('no ' + attr + '=' + val); if (!e.onclick) throw new Error('not wired ' + attr); e.onclick(); } };
}
let html = '', panel = panelOf('');
const document = { getElementById: id => (id === 'signedout' ? signedout : id === 'today-label' ? { textContent: '' } : null), querySelector: () => null };
const render = () => { renders++; if (ui.tab === 'calendar' && ui.page === null) { html = renderCalendar(); panel = panelOf(html); wireCalendar(panel); } };
const settle = async () => { for (let i = 0; i < 20; i++) await new Promise(r => setImmediate(r)); };
const key = (k, more) => { const e = Object.assign({ key: k, target: { matches: () => false }, ctrlKey: false, metaKey: false, altKey: false, prevented: false }, more || {}); e.preventDefault = () => { e.prevented = true; }; calKey(e); return e.prevented; };
// load()'s neighbours
let pending = [], summary = null, detailGen = 0;
const find = { cache: new Map(), done: null, found: null }, srch = { stale: false }, stv = { at: 5 }, detailCache = new Map();
const sumBusy = () => false, loadTasks = async () => {}, trayBoot = async () => {}, carryOldTray = async () => {}, loadCount = async () => {};
const cardsReload = () => {}, watchSummary = () => {}, refreshEnded = () => {}, TODAY = () => new Date('2026-11-28T12:00:00');
"""


def _run(body, data=None, env=None):
    if NODE is None:
        pytest.skip("node is not installed")
    code = "\n".join(_const(c) for c in CONSTS) + TRY + "\n" + "\n".join(_fn(f) for f in FUNCS)
    script = (f"const DATA = {json.dumps(data or {})};\n" + HARNESS + code + "\n(async () => {\nconst out = {};\n" + body
              + "\nrequire('fs').writeSync(1, JSON.stringify(out) + '\\n');\n})().then(() => process.exit(0), e => { console.error(e && e.stack || e); process.exit(1); });\n")
    got = subprocess.run([NODE, "-"], input=script, capture_output=True, text=True, timeout=30,
                         env=dict(os.environ, **(env or {})))
    assert got.returncode == 0, got.stderr[-3000:]
    return json.loads(got.stdout.strip().splitlines()[-1])


def _plan(conn, tid, day, on=D):
    r = batches.apply(conn, [{"op": "plan", "task_id": tid, "fields": {"day": day}}], "ui", on)
    assert r["applied"] == 1, r
    conn.commit()


def _ev(conn, eid, start, end, title, all_day=0):
    conn.execute("INSERT INTO calendar_events (id, summary, start_at, end_at, all_day, self_status, link, seen_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                 (eid, title, start, end, all_day, None, f"https://calendar.example.invalid/{eid}", "2026-11-28T00:00:00+00:00"))


@pytest.fixture
def world(conn, cfg, monkeypatch):
    """A made-up month around Saturday 2026-11-28: today holds 2 events, 1 hard due at 23:59, 2 planned (M, S), 3 finished and 44 made;
    a soft due on 12-03, a stranger's name due on 12-04, a plan passed on 11-25, an open and three closed tasks made on 11-20, an all-day
    event on 12-01. Returns the ids and GET /api/calendar's answers: Month (events on and off) and the Year's counts."""
    monkeypatch.setattr(reminders, "local_now", lambda c: datetime(2026, 11, 28, 9, 0))
    ids = {}
    ids["hard"] = SL.mk(conn, "Made-up quiz on scheduling and deadlock before the cutoff tonight at midnight", due="2026-11-28T23:59", hard=1)
    ids["p1"] = SL.mk(conn, "Made-up slides for the reading group talk on drift correction", effort="M")
    ids["p2"] = SL.mk(conn, "Made-up chapter six of the controls book with the exercises", effort="S")
    ids["soft"] = SL.mk(conn, "Made-up note to the lab about the dataset and its labels", due="2026-12-03")
    ids["bad"] = SL.mk(conn, BAD, due="2026-12-04")
    ids["passed"] = SL.mk(conn, "Made-up parking permit renewal that was planned earlier", effort="XS")
    ids["open20"] = SL.mk(conn, "Made-up open task made on the twentieth", created_at="2026-11-20T20:00:00+00:00")
    ids["fin"] = [SL.mk(conn, f"Made-up finished thing {i}", status="done", completed_at="2026-11-28", closed_by="ui",
                        created_at="2026-11-20T20:00:00+00:00") for i in range(3)]
    ids["made"] = [SL.mk(conn, f"Made-up arrival number {i} that came in today", created_at="2026-11-28T18:00:00+00:00") for i in range(44)]
    conn.commit()
    _plan(conn, ids["p1"], "2026-11-28")
    _plan(conn, ids["p2"], "2026-11-28")
    _plan(conn, ids["passed"], "2026-11-25", on=date(2026, 11, 25))
    _ev(conn, "e1", "2026-11-28T09:00", "2026-11-28T10:00", "Made-up seminar")
    _ev(conn, "e2", "2026-11-28T14:00", "2026-11-28T15:00", 'Made-up "lab" <b>meeting</b> & more')
    _ev(conn, "e3", "2026-12-01", "2026-12-01", "Made-up retreat", all_day=1)
    set_setting(conn, KEPT_KEY, {"from": "2026-08-30", "to": "2027-12-03"})
    conn.commit()
    db = conn.execute("PRAGMA database_list").fetchone()[2]
    on = copy.deepcopy(cfg)
    on["sources"]["calendar"]["enabled"] = True
    client = TestClient(api.create_app(on, db_path=db))
    off = TestClient(api.create_app(cfg, db_path=db))
    get = lambda c, f, t, d: c.get("/api/calendar", params={"from": f, "to": t, "detail": d}).json()
    out = {"ids": ids, "month": get(client, "2026-11-16", "2026-12-20", "days"), "off": get(off, "2026-11-16", "2026-12-20", "days"),
           "year": get(client, "2026-01-01", "2026-12-31", "counts")}
    assert out["month"]["days"]["2026-11-28"]["created"] and len(out["month"]["days"]["2026-11-28"]["created"]) == 44
    return out


def test_the_tab_is_after_timeline_and_has_an_address(cfg, tmp_path):
    order = ["today", "review", "chat", "search", "timeline", "calendar", "projects", "stats", "log", "settings"]
    assert re.findall(r"'(\w+)'", re.search(r"\n  const TABS = \[(.*?)\];", JS).group(1)) == order
    assert list(api.PAGE_TABS) == order
    assert re.findall(r'<button role="tab" data-tab="(\w+)"', HTML) == order
    assert '<button role="tab" data-tab="calendar" aria-selected="false">Calendar</button>' in HTML
    r = _run("location.pathname = '/calendar'; out.tab = parseAddress().tab;")
    assert r["tab"] == "calendar"
    page = TestClient(api.create_app(cfg, db_path=str(tmp_path / "t.db"))).get("/calendar")
    assert page.status_code == 200 and 'data-tab="calendar"' in page.text
    assert _const("ALOUD_TALK_TABS") == "\n  const ALOUD_TALK_TABS = ['today', 'timeline', 'projects', 'search', 'review', 'stats'];"
    assert "calendar: renderCalendar" in _fn("render") and "wireCalendar(panel);" in _fn("wire")


SPANS = r"""
out.s = {};
for (const z of ['day', 'three', 'week', 'month', 'year']) out.s[z] = calSpan(z, '2026-11-28', 0);
out.s.week6 = calSpan('week', '2026-11-28', 6); out.s.month6 = calSpan('month', '2026-11-28', 6);
out.m = [calMove('month', '2026-11-28', 1), calMove('month', '2026-11-28', -1), calMove('week', '2026-11-28', 1), calMove('week', '2026-11-28', -1),
  calMove('three', '2026-11-28', 1), calMove('three', '2026-11-28', -1), calMove('day', '2026-11-28', 1), calMove('day', '2026-11-28', -1),
  calMove('year', '2026-11-28', 1), calMove('year', '2028-02-29', 1), calMove('year', '2028-02-29', -1), calMove('day', '2026-11-01', 1), calMove('day', '2026-03-08', 1)];
"""


def test_the_span_of_each_zoom():
    want_s = {"day": {"from": "2026-11-28", "to": "2026-11-28"}, "three": {"from": "2026-11-28", "to": "2026-11-30"},
              "week": {"from": "2026-11-23", "to": "2026-11-29"}, "month": {"from": "2026-11-16", "to": "2026-12-20"},
              "year": {"from": "2026-01-01", "to": "2026-12-31"}, "week6": {"from": "2026-11-22", "to": "2026-11-28"},
              "month6": {"from": "2026-11-15", "to": "2026-12-19"}}
    want_m = ["2026-12-26", "2026-10-31", "2026-12-05", "2026-11-21", "2026-12-01", "2026-11-25", "2026-11-29", "2026-11-27",
              "2027-11-28", "2029-02-28", "2027-02-28", "2026-11-02", "2026-03-09"]
    for tz in ("Pacific/Kiritimati", "America/Los_Angeles", "UTC"):
        r = _run(SPANS, env={"TZ": tz})
        assert r["s"] == want_s, tz
        assert r["m"] == want_m, tz


def test_the_span_words():
    r = _run("out.w = [calSpanWords('month', '2026-11-16', '2026-12-20'), calSpanWords('month', '2026-12-28', '2027-01-31'), "
             "calSpanWords('day', '2026-11-28', '2026-11-28'), calSpanWords('year', '2026-01-01', '2026-12-31'), calSpanWords('week', '2026-11-23', '2026-11-29')];",
             env={"LANG": "en_US.UTF-8", "TZ": "America/Los_Angeles"})
    assert r["w"] == ["Nov 16 – Dec 20, 2026", "Dec 28, 2026 – Jan 31, 2027", "Sat Nov 28, 2026", "2026", "Nov 23 – Nov 29, 2026"]


def test_the_state_kept_in_this_browser():
    r = _run(r"""
out.first = { zoom: cal.zoom, pills: Object.assign({}, cal.pills), yearPills: Object.assign({}, cal.yearPills), fold: cal.fold, ws: cal.ws, anchor: cal.anchor };
out.cleanYear = [calClean({ yearPills: { due: false, events: 'yes', created: 0 } }), calClean({ yearPills: 'corrupt' }), calClean({ yearPills: null })];
out.clean = calClean({ zoom: 'decade', pills: { due: 'yes', created: true, events: false, extra: true }, fold: 1, ws: 7, anchor: '2026-01-01' });
out.clean2 = calClean({ zoom: 'year', fold: true, ws: 6 });
out.junk = [calClean(null), calClean('x'), calClean({ ws: 2.5 })];
store.set('factotum.calendar', JSON.stringify({ zoom: 'week', pills: { due: false, planned: true, created: true, finished: false, events: true }, yearPills: 'corrupt', fold: true, ws: 6, anchor: '2026-01-01' }));
""" + TRY + r"""
out.loaded = { zoom: cal.zoom, pills: Object.assign({}, cal.pills), yearPills: Object.assign({}, cal.yearPills), fold: cal.fold, ws: cal.ws, anchor: cal.anchor };
cal.yearPills.events = true;
store.clear(); cal.anchor = '2026-12-01'; cal.zoom = 'year'; calSave();
out.keys = [...store.keys()]; out.saved = JSON.parse(store.get('factotum.calendar'));
store.set('factotum.calendar', '{not json'); cal.zoom = 'day';
""" + TRY + r"""
out.corrupt = cal.zoom;
storeThrows = true; cal.zoom = 'three';
""" + TRY + r"""
calSave(); out.thrown = cal.zoom;
""")
    assert r["first"] == {"zoom": "month", "pills": {"due": True, "planned": True, "events": True, "created": False, "finished": False},
                          "yearPills": {"due": True, "planned": True, "created": True, "finished": True, "events": False}, "fold": False, "ws": 0, "anchor": ""}
    assert r["cleanYear"] == [{"yearPills": {"due": False, "planned": True, "created": True, "finished": True, "events": False}}, {}, {}]
    assert r["clean"] == {"pills": {"due": True, "planned": True, "events": False, "created": True, "finished": False}}
    assert r["clean2"] == {"zoom": "year", "fold": True, "ws": 6}
    assert r["junk"] == [{}, {}, {}]
    assert r["loaded"] == {"zoom": "week", "pills": {"due": False, "planned": True, "events": True, "created": True, "finished": False},
                           "yearPills": {"due": True, "planned": True, "created": True, "finished": True, "events": False}, "fold": True, "ws": 6, "anchor": ""}
    assert r["keys"] == ["factotum.calendar"]
    assert r["saved"] == {"zoom": "year", "pills": {"due": False, "planned": True, "events": True, "created": True, "finished": False},
                          "yearPills": {"due": True, "planned": True, "created": True, "finished": True, "events": True}, "fold": True, "ws": 6}
    assert r["corrupt"] == "day" and r["thrown"] == "three"


def test_a_busy_day_draws_five_lines_and_the_rest_as_more(world):
    r = _run(r"""
const day = calLay(DATA.month, new Map(), '2026-11-28')['2026-11-28'];
const show = l => ({ named: l.named.map(x => x.kind + ':' + (x.item.id)), more: l.more, counts: l.counts });
out.def = show(calLines(day, cal.pills, 5));
out.defFoot = calCountsHtml(calLines(day, cal.pills, 5).counts, CAL_WORD, '2026-11-28');
out.made = show(calLines(day, Object.assign({}, cal.pills, { created: true }), 5));
out.off = show(calLines(day, { due: false, planned: false, created: false, finished: false, events: false }, 5));
out.all = show(calLines(day, { due: true, planned: true, created: true, finished: true, events: true }, null));
out.empty = calLines(calLay(DATA.month, new Map(), '2026-11-28')['2026-12-03'], { due: false, planned: false, created: false, finished: false, events: false }, 5).counts;
""", world)
    ids = world["ids"]
    assert r["def"]["named"] == ["event:e1", "event:e2", f"due:{ids['hard']}", f"planned:{ids['p1']}", f"planned:{ids['p2']}"] or \
        r["def"]["named"] == ["event:e1", "event:e2", f"due:{ids['hard']}", f"planned:{ids['p2']}", f"planned:{ids['p1']}"]
    assert r["def"]["more"] == 0
    assert r["def"]["counts"] == [{"kind": "finished", "n": 3, "hard": False}, {"kind": "created", "n": 44, "hard": False}]
    assert "✓ 3 finished" in r["defFoot"] and "＋44 made" in r["defFoot"]
    assert [x.split(":")[0] for x in r["made"]["named"]] == ["event", "event", "due", "planned", "planned"]
    assert r["made"]["more"] == 44 and r["made"]["counts"] == [{"kind": "finished", "n": 3, "hard": False}]
    assert r["off"]["named"] == [] and r["off"]["more"] == 0
    assert [(c["kind"], c["n"], c["hard"]) for c in r["off"]["counts"]] == [("events", 2, False), ("due", 1, True), ("planned", 2, False),
                                                                            ("finished", 3, False), ("created", 44, False)]
    kinds = [x.split(":")[0] for x in r["all"]["named"]]
    assert kinds == ["event"] * 2 + ["due"] + ["planned"] * 2 + ["finished"] * 3 + ["created"] * 44
    assert r["empty"] == [{"kind": "due", "n": 1, "hard": False}]


def test_the_counts_words():
    r = _run(r"""
const W = CAL_WORD;
out.dh = calCountsHtml([{ kind: 'due', n: 2, hard: true }], W, '2026-12-01');
out.ds = calCountsHtml([{ kind: 'due', n: 1, hard: false }], W, '2026-12-01');
const lines = calLines({ planned: [{ id: 1, earlier: true }, { id: 2, earlier: false }], due: [{ id: 3, hard: true }, { id: 4, hard: false }] }, { planned: false, due: false }, 5);
out.pl = calCountsHtml(lines.counts, W, '2026-11-25');
out.rest = calCountsHtml([{ kind: 'created', n: 7 }, { kind: 'finished', n: 5 }, { kind: 'events', n: 2 }, { kind: 'events', n: 1 }], W, '2026-11-20');
out.none = calCountsHtml([], W, '2026-11-20');
""")
    assert '<span class="calcount c-dh" data-cal-count="due:2026-12-01">⚑ 2 due</span>' in r["dh"]
    assert '<span class="calcount c-ds" data-cal-count="due:2026-12-01">⚐ 1 due</span>' in r["ds"]
    assert "<button" not in r["dh"] + r["ds"] + r["pl"] + r["rest"]
    assert 'class="calcount c-pl" data-cal-count="planned:2026-11-25">▸ 2 planned<' in r["pl"] and "⚑ 2 due" in r["pl"]
    for cls, words in (("c-cr", "＋7 made"), ("c-fi", "✓ 5 finished"), ("c-ev", "2 events"), ("c-ev", "1 event")):
        assert f'class="calcount {cls}"' in r["rest"] and f">{words}</span>" in r["rest"]
    assert r["rest"].startswith('<div class="calfoot">') and r["none"] == ""


def _cell(html, iso):
    m = re.search(rf'<div class="calcell[^"]*" data-cal-day="{iso}">(.*?)(?=<div class="calcell|</div></div>$)', html, re.S)
    assert m, iso
    return m.group(0)


def test_the_month_grid(world):
    month = world["month"]
    ids = world["ids"]
    r = _run(r"""
cal.res = DATA.month; cal.key = calQuery('month', '2026-11-28', 0).key; tray.rev = DATA.month.rev; cal.anchor = '2026-11-28';
out.def = renderCalendar();
cal.pills = { due: true, planned: true, created: true, finished: true, events: true };
out.all = renderCalendar();
cal.pills = { due: false, planned: false, created: false, finished: true, events: false };
out.fin = renderCalendar();
cal.pills = { due: true, planned: true, events: true, created: false, finished: false };
const res6 = Object.assign({}, DATA.month, { from: '2026-11-15', to: '2026-12-19' });
out.ws6 = calMonthHtml(res6, calLay(res6, new Map(), '2026-11-28'), CAL_WORD, { today: '2026-11-28', pills: cal.pills, ws: 6 });
const kept = Object.assign({}, DATA.month, { kept: { from: '2026-11-20', to: '2027-11-30' } });
out.keptBar = calBarHtml(kept, CAL_WORD, calQuery('month', '2026-11-28', 0));
out.keptIn = calBarHtml(DATA.month, CAL_WORD, calQuery('month', '2026-11-28', 0));
out.keptNull = calBarHtml(Object.assign({}, kept, { kept: null }), CAL_WORD, calQuery('month', '2026-11-28', 0));
out.offBar = calBarHtml(DATA.off, CAL_WORD, calQuery('month', '2026-11-28', 0));
out.timed = calLineHtml({ kind: 'due', item: DATA.month.days['2026-11-28'].due[0] }, DATA.month, CAL_WORD, { day: '2026-11-28', times: true });
""", {"month": month, "off": world["off"]}, env={"LANG": "en_US.UTF-8"})
    d = r["def"]
    assert d.count('<div class="calcell') == 35 and d.count('class="calwd"') == 7
    assert re.findall(r'class="calwd">(\w+)<', d)[0] == "Mon" and re.findall(r'class="calwd">(\w+)<', r["ws6"])[0] == "Sun"
    assert r["ws6"].count('<div class="calcell') == 35
    assert '<button type="button" class="caldn today" data-cal-goday="2026-11-28">28</button>' in d
    assert '<button type="button" class="caldn" data-cal-goday="2026-11-16">Nov 16</button>' in d
    assert 'data-cal-goday="2026-12-01">Dec 1</button>' in d
    assert '<div class="calcell past" data-cal-day="2026-11-27">' in d and '<div class="calcell" data-cal-day="2026-11-28">' in d
    today = _cell(d, "2026-11-28")
    assert today.count('class="calln') == 5 and "calmore" not in today
    assert f'class="calln k-dh" data-cal-id="{ids["hard"]}" data-cal-kind="due" data-cal-day="2026-11-28"' in today
    assert f'data-cal-day="2026-11-28" title="23:59"><span class="calnm">⚑ ' in today and "23:59</small>" not in d and 'class="calt">23' not in d
    assert re.search(rf'class="calln k-pl" data-cal-id="{ids["p1"]}"[^>]*><span class="calnm">▸ [^<]*</span><small>M</small></div>', today)
    assert '<b class="calt">09:00</b><span class="calnm">Made-up seminar</span>' in today
    assert "Made-up &quot;lab&quot; &lt;b&gt;meeting&lt;/b&gt; &amp; more" in today and "<b>meeting" not in d
    assert "✓ 3 finished" in today and "＋44 made" in today
    assert r["timed"].endswith('title="23:59"><span class="calnm">⚑ Made-up quiz on scheduling and deadlock before the cutoff tonight at midnight</span><small class="calt">23:59</small></div>')
    assert f'class="calln k-pe" data-cal-id="{ids["passed"]}"' in _cell(d, "2026-11-25")
    assert f'class="calln k-ds" data-cal-id="{ids["soft"]}"' in _cell(d, "2026-12-03")
    assert "&lt;img src=x onerror=alert(1)&gt;" in _cell(d, "2026-12-04") and BAD not in d and BAD not in r["all"]
    a = r["all"]
    t28 = _cell(a, "2026-11-28")
    assert t28.count('class="calln') == 5 and '>+49 more</button>' not in t28 and 'data-cal-more="2026-11-28">+47 more</button>' in t28
    assert "calfoot" not in t28
    t20 = _cell(a, "2026-11-20")
    assert f'class="calln k-cr" data-cal-id="{ids["open20"]}"' in t20 and t20.count('class="calln k-cr closed"') == 3
    fin = _cell(r["fin"], "2026-11-28")
    assert all(f'class="calln k-fi" data-cal-id="{i}" data-cal-kind="finished"' in fin for i in ids["fin"]) and "✓ Made-up finished thing" in fin
    assert "calfoot" in fin and "⚑ 1 due" in fin and "2 events" in fin
    assert 'class="calln k-ev" data-cal-id="e3" data-cal-kind="event" data-cal-day="2026-12-01"><span class="calnm">Made-up retreat</span>' in a
    assert 'data-cal-pill="events"' in d and 'data-cal-pill="events"' not in r["offBar"]
    for b in (d, r["offBar"]):
        assert re.findall(r'data-cal-pill="(\w+)" aria-pressed="(\w+)"><span aria-hidden="true">(.)</span>', b)[:4] == [
            ("due", "true", "✓"), ("planned", "true", "✓"), ("created", "false", "#"), ("finished", "false", "#")]
    assert "✓ named · # counted" in d and 'data-cal-zoom="month" aria-pressed="true"' in d and "Nov 16 – Dec 20, 2026" in d
    assert r["keptBar"].count('class="calnote"') == 1 and "Events are kept from Nov 20, 2026 to Nov 30, 2027." in r["keptBar"]
    assert "calnote" not in r["keptIn"] and "calnote" not in r["keptNull"] and "calnote" not in r["offBar"]


def test_staged_rows_are_laid_over_at_once(world):
    ids = world["ids"]
    p1, hard = ids["p1"], ids["hard"]
    r = _run(rf"""
const res = DATA.month, before = JSON.stringify(res), at = (m, d) => (m[d] ? m[d].planned : []);
const lay = entry => calLay(res, new Map([['{p1}:plan', entry]]), '2026-11-28');
const plan = d => ({{ task_id: {p1}, op: 'plan', fields: {{ day: d }}, label: 'plan' }});
let m = lay(plan('2026-12-03'));
out.moved = [at(m, '2026-11-28').map(x => x.id), at(m, '2026-12-03')];
m = lay(plan(null)); out.cleared = Object.values(m).some(o => o.planned.some(x => x.id === {p1}));
m = lay(plan('2027-01-15')); out.outside = [Object.values(m).some(o => o.planned.some(x => x.id === {p1})), '2027-01-15' in m];
const plain = JSON.stringify(calLay(res, new Map(), '2026-11-28'));
out.same = [JSON.stringify(lay({{ task_id: {p1}, op: 'set', fields: {{ day: '2026-12-03' }} }})) === plain,
  JSON.stringify(lay(plan('fri'))) === plain, JSON.stringify(lay(plan(5))) === plain, JSON.stringify(lay(plan('2026-12-3'))) === plain];
m = calLay(res, new Map([[{hard}, {{ task_id: {hard}, op: 'done', fields: {{}} }}]]), '2026-11-28');
out.gone = m['2026-11-28'].due;
m = calLay(res, new Map([[{hard}, {{ task_id: {hard}, op: 'keep', fields: {{}} }}]]), '2026-11-28');
out.kept = m['2026-11-28'].due;
out.unchanged = JSON.stringify(res) === before;
staged = new Map([['{p1}:plan', plan('2026-12-03')], [{hard}, {{ task_id: {hard}, op: 'done', fields: {{}} }}]]);
cal.res = res; cal.key = calQuery('month', '2026-11-28', 0).key; tray.rev = res.rev; cal.anchor = '2026-11-28';
out.html = renderCalendar();
""", {"month": world["month"]})
    assert r["moved"][0] == [ids["p2"]] and r["moved"][1] == [{"id": p1, "earlier": False, "staged": True, "gone": False}]
    assert r["cleared"] is False and r["outside"] == [False, False]
    assert r["same"] == [True, True, True, True]
    assert r["gone"] == [{"id": hard, "time": "23:59", "hard": True, "staged": False, "gone": True}]
    assert r["kept"][0]["gone"] is False and r["unchanged"] is True
    assert f'class="calln k-pl staged" data-cal-id="{p1}" data-cal-kind="planned" data-cal-day="2026-12-03"' in _cell(r["html"], "2026-12-03")
    assert f'data-cal-id="{p1}"' not in _cell(r["html"], "2026-11-28")
    assert f'class="calln k-dh staged gone" data-cal-id="{hard}"' in _cell(r["html"], "2026-11-28")


def _counts(**kw):
    return dict({k: 0 for k in DAY_KEYS}, **kw)


def test_the_year(world):
    real = world["year"]
    assert "days" not in real and "tasks" not in real and "unplanned" not in real and real["detail"] == "counts"
    assert real["counts"] and all(set(c) == DAY_KEYS for c in real["counts"].values())
    year = dict(real, counts={"2026-09-01": _counts(due=30, created=31, finished=9, events=40), "2026-11-10": _counts(due=50, finished=2),
                              "2026-11-27": _counts(events=7), "2026-11-29": _counts(planned=3), "2026-12-05": _counts(planned=19, events=5),
                              "2026-12-10": _counts(due=1, hard=1), "2026-12-11": _counts(created=5)})
    r = _run(r"""
out.shade = [0, 1, 2, 3, 4, 6, 7, 30].map(calShade);
cal.zoom = 'year'; cal.anchor = '2026-11-28'; tray.rev = DATA.year.rev;
render(); await settle();
out.def = html;
const month0 = JSON.stringify(cal.pills);
panel.click('data-cal-pill', 'events'); out.ev = html;
out.monthAfterYear = JSON.stringify(cal.pills) === month0;
panel.click('data-cal-pill', 'events');
cal.yearPills = { due: false, planned: false, created: false, finished: false, events: false }; render(); out.off = html;
cal.yearPills = { due: true, planned: true, created: true, finished: true, events: false };
out.total = calMonthTotal(DATA.year.counts, cal.yearPills, 2026, 11, '2026-11-28');
const n = calls.length;
render();
panel.click('data-cal-goday', '2026-12-05');
out.day = [cal.zoom, cal.anchor, calls.slice(n).map(c => c.path)];
await settle();
const year0 = JSON.stringify(cal.yearPills);
panel.click('data-cal-pill', 'planned');
out.yearAfterOther = [JSON.stringify(cal.yearPills) === year0, cal.pills.planned];
panel.click('data-cal-pill', 'planned');
cal.zoom = 'year'; render(); await settle();
panel.click('data-cal-month', '2026-12');
out.month = [cal.zoom, cal.anchor];
""", {"year": year, "month": world["month"]}, env={"LANG": "en_US.UTF-8"})
    assert r["shade"] == [0, 1, 2, 2, 3, 3, 4, 4]
    d = r["def"]
    assert d.count('class="calmon"') == 12 and d.count("data-cal-goday=") == 365
    assert '<span class="callegend">✓ shaded · # left out</span>' in d and "✓ named" not in d
    assert re.findall(r'data-cal-pill="(\w+)" aria-pressed="(\w+)"', d) == [("due", "true"), ("planned", "true"), ("created", "true"),
                                                                             ("finished", "true"), ("events", "false")]
    assert re.search(r'class="calyd s0 past" data-cal-goday="2026-11-27"', d)
    assert re.search(r'class="calyd s0 today" data-cal-goday="2026-11-28"', d)
    assert re.search(r'class="calyd s4 past" data-cal-goday="2026-09-01"', d)
    assert re.search(r'class="calyd s2" data-cal-goday="2026-11-29"', d)
    assert re.search(r'class="calyd s1" data-cal-goday="2026-12-10" aria-label="Thu Dec 10: 1, hard due date" title="Thu Dec 10: 1, hard due date"><span class="calhard"></span>', d)
    assert re.search(r'class="calyd s4" data-cal-goday="2026-12-05" aria-label="Sat Dec 5: 19" title="Sat Dec 5: 19">', d)
    assert re.search(r'class="calyd s0" data-cal-goday="2026-12-10"[^>]*><span class="calhard"></span>', r["off"])
    assert re.search(r'class="calyd s3" data-cal-goday="2026-12-11"', d) and re.search(r'class="calyd s0" data-cal-goday="2026-12-11"', r["off"])
    assert re.search(r'class="calyd s4 past" data-cal-goday="2026-11-27"', r["ev"]) and r["monthAfterYear"] is True
    assert '<button type="button" data-cal-month="2026-09">September</button><small>70 behind</small>' in d
    assert '<button type="button" data-cal-month="2026-11">November</button><small>52 behind · 3 ahead</small>' in d
    assert '<button type="button" data-cal-month="2026-12">December</button><small>25 ahead</small>' in d
    assert '<button type="button" data-cal-month="2026-10">October</button></div>' in d
    assert r["total"] == {"behind": 52, "ahead": 3}
    assert r["day"][0:2] == ["day", "2026-12-05"] and r["day"][2] == ["/api/calendar?from=2026-12-05&to=2026-12-05&detail=days"]
    assert r["yearAfterOther"] == [True, False]
    assert r["month"] == ["month", "2026-12-01"]


def test_the_interim_views_name_every_line_and_more_opens_the_day(world):
    r = _run(r"""
const days = calLay(DATA.month, new Map(), '2026-11-28'), all = { due: true, planned: true, created: true, finished: true, events: true };
out.capped = calCellHtml('2026-11-28', days['2026-11-28'], CAL_WORD, { today: '2026-11-28', pills: all, res: DATA.month });
out.whole = calCellHtml('2026-11-28', days['2026-11-28'], CAL_WORD, { today: '2026-11-28', pills: all, res: DATA.month, cap: null });
out.row = calInterimHtml(Object.assign({}, DATA.month, { from: '2026-11-28', to: '2026-11-28' }), days, CAL_WORD, { today: '2026-11-28', pills: all });
cal.zoom = 'month'; cal.anchor = '2026-11-28'; cal.pills = all; tray.rev = DATA.month.rev; render(); await settle();
const n = calls.length;
panel.click('data-cal-more', '2026-11-28');
out.more = [cal.zoom, cal.anchor, calls.slice(n).map(c => c.path), JSON.parse(store.get('factotum.calendar')).zoom];
out.counts = panel.els.filter(e => 'data-cal-count' in e.attrs).map(e => e.onclick);
""", {"month": world["month"]})
    assert r["capped"].count('class="calln') == 5 and "+47 more" in r["capped"]
    assert r["whole"].count('class="calln') == 52 and "calmore" not in r["whole"]
    assert r["row"].count('class="calln') == 52 and "calmore" not in r["row"]
    assert r["more"] == ["day", "2026-11-28", ["/api/calendar?from=2026-11-28&to=2026-11-28&detail=days"], "day"]
    assert r["counts"] == [None] * len(r["counts"])


def test_the_top_rail_is_not_drawn_on_the_calendar_tab():
    """CSS a node run cannot see: the rule exists, is keyed on the calendar's own container in #panel, covers the folded rail too, and sits
    inside a :has support check so a browser without it keeps the page as before. The lead sees it in a browser: Calendar has no Top list
    and the grid spans the width; Today (folded or not) has it back."""
    css = (os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "factotum", "web", "app.css"))
    with open(css, encoding="utf-8") as f:
        text = f.read()
    block = re.search(r"@supports selector\(main:has\(#panel \.cal\)\) \{\n(.*?)\n\}", text, re.S)
    assert block, "the @supports block"
    body = block.group(1)
    assert "main:has(#panel .cal) aside.rail { display: none; }" in body
    assert "main:has(#panel .cal), main.rail-min:has(#panel .cal) { grid-template-columns: minmax(0, 1fr); }" in body
    assert text.count(":has(#panel .cal)") == 4
    assert "renderRail" not in _fn("renderCalendar") and "rail" not in _fn("wireCalendar")


def test_a_new_tray_revision_or_an_apply_asks_again(world):
    r = _run(r"""
const q = calQuery('month', '2026-11-28', 0), rev = DATA.month.rev;
tray.rev = rev;
out.none = calNeeds(q);
cal.res = DATA.month; cal.key = q.key;
out.same = calNeeds(q);
tray.rev = rev + 1; out.newRev = calNeeds(q); tray.rev = rev;
cal.gen++; out.stale = calNeeds(q); cal.resGen = cal.gen;
out.otherKey = calNeeds(calQuery('week', '2026-11-28', 0));
cal.loading = true; tray.rev = rev + 1; out.loading = calNeeds(q); cal.loading = false; tray.rev = rev;
cal.failed = q.key; cal.gen++; out.failedSame = calNeeds(q); out.failedOther = calNeeds(calQuery('week', '2026-11-28', 0)); cal.failed = ''; cal.resGen = cal.gen;
ui.tab = 'log'; await load(); ui.tab = 'calendar';
out.loadStale = calNeeds(q);
cal.resGen = cal.gen;
// a load() (an Apply or an Undo) between an ask and its answer: the answer is drawn and asked again
let hold;
answer = path => (/^\/api\/calendar\?/.test(path) ? new Promise(res => { hold = () => res(DATA.month); }) : {});
cal.gen++; ui.tab = 'log';
const pRace = calLoad(q); ui.tab = 'log'; await load(); hold(); await pRace; await settle();
out.race = [cal.key === q.key, calNeeds(q)];
answer = () => DATA.month; await calLoad(q); out.raceAfter = calNeeds(q); ui.tab = 'calendar';
// an older ask's answer is dropped
let release;
answer = path => (/from=2026-11-16/.test(path) ? new Promise(res => { release = () => res(DATA.month); }) : Object.assign({}, DATA.month, { from: '2026-11-23', to: '2026-11-29' }));
cal.res = null; cal.key = ''; ui.tab = 'log';
const p1 = calLoad(q), q2 = calQuery('week', '2026-11-28', 0), p2 = calLoad(q2);
await p2; release(); await p1; await settle();
out.seq = [cal.key === q2.key, cal.res.from]; ui.tab = 'calendar';
// a week start that differs is kept and asked once more, never twice
calls.length = 0; cal.res = null; cal.key = ''; cal.ws = 0; cal.zoom = 'month'; cal.anchor = '2026-11-28';
answer = path => Object.assign({}, DATA.month, { week_start: 6 });
render(); await settle();
out.ws = [cal.ws, JSON.parse(store.get('factotum.calendar')).ws, calls.map(c => c.path)];
render(); await settle();
out.wsAfter = calls.length;
// a failed ask: said with Try again, not asked again by a redraw, asked by Try again
calls.length = 0; cal.res = null; cal.key = '';
answer = () => { const e = new Error('500'); e.detail = 'Made-up failure <b>'; return e; };
render(); await settle(); render(); render();
out.failed = [calls.length, html.includes('The calendar could not be read: Made-up failure &lt;b&gt;'), html.includes('data-cal-retry')];
answer = () => Object.assign({}, DATA.month, { week_start: 6 });
panel.click('data-cal-retry'); await settle();
out.retried = [calls.length, cal.error, html.includes('data-cal-retry'), html.includes('class="calcell')];
// typing elsewhere: the answer is drawn in the tab's own box, never through render()
let swapped = '';
document.querySelector = sel => (sel === '#panel .cal' ? { set outerHTML(v) { swapped = v; } } : null);
document.getElementById = id => (id === 'panel' ? panelOf('') : id === 'signedout' ? signedout : null);
typing = true; const r0 = renders; cal.gen++; calLoad(calQuery('month', '2026-11-28', 6)); await settle();
out.typing = [renders === r0, swapped.startsWith('<div class="cal" ')];
""", {"month": world["month"]})
    assert r["none"] is True and r["same"] is False and r["newRev"] is True and r["stale"] is True and r["otherKey"] is True
    assert r["loading"] is False and r["failedSame"] is False and r["failedOther"] is True
    assert r["loadStale"] is True
    assert r["race"] == [True, True] and r["raceAfter"] is False
    assert r["seq"] == [True, "2026-11-23"]
    assert r["ws"][0] == 6 and r["ws"][1] == 6
    assert r["ws"][2] == ["/api/calendar?from=2026-11-16&to=2026-12-20&detail=days", "/api/calendar?from=2026-11-15&to=2026-12-19&detail=days"]
    assert r["wsAfter"] == 2
    assert r["failed"] == [1, True, True]
    assert r["retried"] == [2, "", False, True]
    assert r["typing"] == [True, True]


def test_a_look_sends_nothing_but_the_calendar_read(world):
    r = _run(r"""
cal.anchor = ''; render(); await settle();
for (const z of ['day', 'three', 'week', 'month', 'year']) { panel.click('data-cal-zoom', z); await settle(); }
panel.click('data-cal-zoom', 'month'); await settle();
for (const p of ['due', 'planned', 'created', 'finished', 'events']) { panel.click('data-cal-pill', p); await settle(); panel.click('data-cal-pill', p); await settle(); }
panel.click('data-cal-nav', 'prev'); await settle(); out.prev = cal.anchor;
panel.click('data-cal-nav', 'next'); await settle(); panel.click('data-cal-nav', 'next'); await settle(); out.next = cal.anchor;
panel.click('data-cal-nav', 'today'); await settle(); out.today = cal.anchor;
out.calls = calls; out.toasts = toasts.length; out.staged = staged.size;
out.saved = JSON.parse(store.get('factotum.calendar'));
""", {"month": world["month"], "year": world["year"]})
    assert r["prev"] == "2026-10-31" and r["next"] == "2026-12-26" and r["today"] == "2026-11-28"
    assert r["calls"] and all(c["path"].startswith("/api/calendar?") and c["method"] == "GET" and c["body"] is None for c in r["calls"])
    details = {re.search(r"detail=(\w+)", c["path"]).group(1) for c in r["calls"]}
    assert details == {"days", "counts"}
    assert any("detail=counts" in c["path"] and "from=2026-01-01&to=2026-12-31" in c["path"] for c in r["calls"])
    assert r["toasts"] == 0 and r["staged"] == 0
    assert r["saved"]["zoom"] == "month" and r["saved"]["pills"] == {"due": True, "planned": True, "events": True, "created": False, "finished": False}


def test_the_keys():
    r = _run(r"""
cal.zoom = 'month'; cal.anchor = '2026-11-28';
out.left = [key('ArrowLeft'), cal.anchor]; out.right = [key('ArrowRight'), key('ArrowRight'), cal.anchor];
out.home = [key('Home'), cal.anchor];
out.zooms = ['1', '2', '3', '4', '5'].map(k => { key(k); return cal.zoom; });
cal.zoom = 'month'; const r0 = renders;
out.none = [key('ArrowLeft', { target: { matches: s => s.includes('input') } }), key('ArrowLeft', { ctrlKey: true }), key('ArrowLeft', { metaKey: true }),
  key('ArrowLeft', { altKey: true }), key('x'), key('6'), key('Escape')];
ui.tab = 'today'; out.none.push(key('ArrowLeft')); ui.tab = 'calendar';
ui.page = 5; out.none.push(key('ArrowLeft')); ui.page = null;
ui.sheet = {}; out.none.push(key('ArrowLeft')); ui.sheet = null;
signedout.hidden = false; out.none.push(key('ArrowLeft')); signedout.hidden = true;
out.still = [cal.anchor, cal.zoom, renders === r0];
""")
    assert r["left"] == [True, "2026-10-31"] and r["right"] == [True, True, "2026-12-26"]
    assert r["home"] == [True, "2026-11-28"]
    assert r["zooms"] == ["day", "three", "week", "month", "year"]
    assert r["none"] == [False] * 11
    assert r["still"] == ["2026-11-28", "month", True]


def test_every_calendar_word_passes_the_forbidden_words():
    words = _const("CAL_WORD").lower()
    assert not [w for w in FORBIDDEN if re.search(rf"\b{w}\b", words)]


def test_the_calendar_code_names_nothing_of_the_voice_controller_and_sits_where_it_loads():
    lines = JS.split("\n")
    i = next(n for n, l in enumerate(lines) if l.startswith("  const RESUME_WORD = "))
    rest = [l for l in lines[i + 1:i + 12] if not l.startswith("  // ")]
    assert rest[0].startswith("  const CAL_WORD = ") and rest[1].startswith("  const cal = ") and rest[2].startswith("  try { Object.assign(cal, calClean(")
    start, end = JS.index("\n  function wireStats("), JS.index("\n  async function statsAnswer(")
    block = JS[start:end]
    for f in FUNCS[:-2]:
        assert f"\n  function {f}(" in block or f"\n  async function {f}(" in block, f
        assert not CONTROLLER.search(_fn(f)), f
    assert "\n  document.addEventListener('keydown', calKey);" in block
    assert not CONTROLLER.search(_const("CAL_WORD")) and not CONTROLLER.search(_const("cal"))
    clean = _fn("calClean")
    assert not re.search(r"\b(cal|CAL_WORD|data|ui|tray|staged)\b\.", clean)
    assert "cal.gen++;" in _fn("load")


def test_the_page_passes_node_check():
    if NODE is None:
        pytest.skip("node is not installed")
    page = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "factotum", "web", "app.js")
    got = subprocess.run([NODE, "--check", page], capture_output=True, text=True, timeout=30)
    assert got.returncode == 0, got.stderr
