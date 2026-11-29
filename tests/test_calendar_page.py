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
from screen_helpers import cut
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
CONSTS = ("CAL_WORD", "cal", "CAL_HOUR_PX", "dayWords", "TABS")
# moved on purpose (calendar edit and Talk, 2026-11-28): calCut and calOverflowHtml are new helpers of calLines and the cell and strip
# moved on purpose (calendar edit and Talk, 2026-11-28; the fix round's calFormAt to calPopEsc too): calMenuHtml to calPopEsc are new helpers of calButtonsHtml and calPopHtml (the Edit menu, its forms, the staged line)
# moved on purpose (calendar edit and Talk, 2026-11-28): calPickHtml to calTalkTask select a day, fold the panel while a session talks and give the voice the screen
FUNCS = ("calClean", "calSave", "calDate", "calIso", "calAdd", "calFill", "calLongDay", "calSpan", "calMove", "calSpanWords", "calQuery",
         "calNeeds", "calLoad", "calRedraw", "calLay", "calCut", "calLines", "calOverflowHtml", "calCountsHtml", "calCountWords", "calLineHtml", "calBarHtml", "calCellHtml",
         "calMonthHtml", "calMin", "calTimed", "calInGrid", "calGridItems", "calHours", "calBlock", "calLanes", "calPoints", "calSecond", "calHeadWords", "calStripHtml", "calPointHtml",
         "calGridHtml", "calWeekHtml", "calLinkWords", "calCardHtml", "calDayHtml", "calShade", "calYearCount", "calMonthTotal", "calYearHtml", "renderCalendar", "wireCalendar",
         "calKey", "calQ", "calRect", "calSelOf", "calTaskNow", "calPopLink", "calPopRows", "calButtonsHtml", "calPickFor", "calEventOf", "calPopHtml",
         "calPopSync", "calPopFits", "calPopPlace", "calPopWire", "calPopOpen", "calPopDrop", "calPopClose", "calHover", "calLeave", "calTap", "calOpen",
         "calChipWire", "calDropWire", "calDraggable", "calDrop", "calUnplanned", "calSideLines", "calSideHtml", "calMarks", "calPhoneHtml", "calSelHtml",
         "calBottomHtml", "calDocClick", "calPopLabel", "calDragDone",
         "calMenuHtml", "calDueFormHtml", "calRemFormHtml", "calFormOpen", "calFormShut", "calMenuDo", "calFormKeep", "calFormPut", "calPopStagedHtml",
         "calFormAt", "calPopShut", "calCardShut", "calMenuFocus", "calPopEsc",
         "calPickHtml", "calPickDay", "calTalking", "calTalkSeen", "calScreen", "calTalkTask",
         "parseAddress", "load")
# moved on purpose (calendar edit and Talk, 2026-11-28): the pop-up's due and reminder forms are the row's own, wired by wireDue and wireReminders
ROW_CONSTS = ("REPEATS",)
ROW_FUNCS = ("wireDue", "stageDue", "softHardHtml", "softHardShow", "wireReminders", "stageReminder", "defaultFireAt", "editKey", "fmtWhen")
# Stage 1's plan on the page, which Task 5 consumes as built (cut whole: PLAN_WORD spans two lines).
STAGE1 = ("PLAN_WORD", "PLAN_AHEAD", "PLAN_DAY", "PLAN_TAP_MS", "isoPlus")
STAGE1_FUNCS = ("planRefusal", "stagePlan", "planPickHtml", "wirePlan", "unstage")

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
const data = { today: '2026-11-28', tasks: [] };
const ui = { tab: 'calendar', page: null, card: null, sheet: null, planOpen: null };
const store = new Map();
let storeThrows = false;
const localStorage = { getItem: k => { if (storeThrows) throw new Error('no storage'); return store.has(k) ? store.get(k) : null; },
  setItem: (k, v) => { if (storeThrows) throw new Error('no storage'); store.set(k, String(v)); } };
const signedout = { hidden: true };
const location = { pathname: '/', hash: '' };
const window = { innerWidth: 1440, innerHeight: 900 };
function attrsOf(s) { const a = {}; for (const m of s.matchAll(/([\w-]+)(?:="([^"]*)")?/g)) a[m[1]] = m[2] === undefined ? '' : m[2]; return a; }
const camel = k => k.replace(/-(\w)/g, (_, c) => c.toUpperCase());
// A fake element: its attributes, dataset, onclick, listeners (fire runs them), classes and a box.
function mkEl(tag, a) {
  const ds = {}; for (const k of Object.keys(a)) if (k.startsWith('data-')) ds[camel(k.slice(5))] = a[k];
  const cls = new Set(String(a.class || '').split(/\s+/).filter(Boolean)), on = {};
  const el = { tag, attrs: a, dataset: ds, onclick: null, on, style: {}, isConnected: true, cls,
    addEventListener(t, f) { (on[t] = on[t] || []).push(f); }, fire(t, e) { (on[t] || []).forEach(f => f(e)); },
    hasAttribute(k) { return k in a; }, getAttribute(k) { return a[k]; }, setAttribute(k, v) { a[k] = String(v); },
    classList: { add: c => cls.add(c), remove: c => cls.delete(c), contains: c => cls.has(c), toggle: (c, f) => { if (f === undefined ? !cls.has(c) : f) cls.add(c); else cls.delete(c); } },
    getBoundingClientRect: () => ({ left: 100, right: 220, top: 200, bottom: 216 }), closest: () => null, contains: () => false };
  return el;
}
function matches(e, sel) { const m = /^\[([\w-]+)(?:="([^"]*)")?\]$/.exec(sel); return !!m && m[1] in e.attrs && (m[2] === undefined || e.attrs[m[1]] === m[2]); }
function panelOf(html) {
  const els = [];
  for (const t of html.matchAll(/<(\w+)([^>]*)>/g)) els.push(mkEl(t[1], attrsOf(t[2])));
  return { els, querySelectorAll(sel) { return els.filter(e => matches(e, sel)); }, querySelector(sel) { return els.find(e => matches(e, sel)) || null; },
    find(attr, val) { return els.find(x => attr in x.attrs && (val === undefined || x.attrs[attr] === val)) || null; },
    click(attr, val) { const e = els.find(x => attr in x.attrs && (val === undefined || x.attrs[attr] === val)); if (!e) throw new Error('no ' + attr + '=' + val); if (!e.onclick) throw new Error('not wired ' + attr); e.onclick(); } };
}
let html = '', panel = panelOf('');
// The pop-up's host as calPopSync makes it: its markup parsed into fake elements each time it is set.
let popHost = null, popSets = 0;
function hostEl() {
  const h = mkEl('div', {}); let inner = '';
  h.p = panelOf(''); h.hidden = true; h.offsetWidth = 380; h.offsetHeight = 300;
  Object.defineProperty(h, 'innerHTML', { get() { return inner; }, set(v) { inner = v; popSets++; h.p = panelOf(v); } });
  h.querySelectorAll = s => h.p.querySelectorAll(s); h.querySelector = s => h.p.querySelector(s);
  return h;
}
const document = { activeElement: null, getElementById: id => (id === 'signedout' ? signedout : id === 'today-label' ? { textContent: '' } : id === 'cal-pop' ? popHost : null), querySelector: () => null,
  createElement: () => (popHost = hostEl()), body: { appendChild: () => {} } };
const render = () => { renders++; if (ui.tab === 'calendar' && ui.page === null) { html = renderCalendar(); panel = panelOf(html); wirePlan(panel); wireCalendar(panel); } };
const settle = async () => { for (let i = 0; i < 20; i++) await new Promise(r => setImmediate(r)); };
const key = (k, more) => { const e = Object.assign({ key: k, target: { matches: () => false }, ctrlKey: false, metaKey: false, altKey: false, prevented: false }, more || {}); e.preventDefault = () => { e.prevented = true; }; calKey(e); return e.prevented; };
// What acts, recorded: act (Done), stageExtra (under stagePlan), jumpTo and openTask (Open), taskOpened (never called by the tab).
const acts = [], stages = [], jumps = [], opens = [], opened = [];
const act = (id, kind) => { acts.push([id, kind]); staged.set(id, { task_id: id, op: kind, fields: {}, label: kind }); render(); };
const stageExtra = (k, task_id, op, fields, label, extra, quiet) => { stages.push([k, op, fields]); staged.set(k, { task_id, op, fields, label }); if (!quiet) render(); };
const syncTray = () => {}, jumpTo = (id, expand) => { jumps.push([id, expand]); }, openTask = id => { opens.push(id); }, taskOpened = id => { opened.push(id); };
const byId = id => data.tasks.find(t => t.id === id);
let planOpenedAt = 0;
// Timers by hand (calHover's pause, calLeave's moment): fakeTimers() puts them in place, runTimers() runs every live one.
const timers = [];
const fakeTimers = () => { globalThis.setTimeout = (f, ms) => { timers.push({ f, ms, live: true }); return timers.length; }; globalThis.clearTimeout = id => { if (id && timers[id - 1]) timers[id - 1].live = false; }; };
const runTimers = () => { const due = timers.filter(t => t.live); due.forEach(t => { t.live = false; }); due.forEach(t => t.f()); };
let now = 100000; Date.now = () => now;
// load()'s neighbours
let pending = [], summary = null, detailGen = 0;
const find = { cache: new Map(), done: null, found: null }, srch = { stale: false }, stv = { at: 5 }, detailCache = new Map();
const sumBusy = () => false, loadTasks = async () => {}, trayBoot = async () => {}, carryOldTray = async () => {}, loadCount = async () => {};
const cardsReload = () => {}, watchSummary = () => {}, refreshEnded = () => {}, TODAY = () => new Date('2026-11-28T12:00:00');
"""


def _run(body, data=None, env=None):
    if NODE is None:
        pytest.skip("node is not installed")
    code = ("\n".join(_const(c) for c in CONSTS + ROW_CONSTS) + "\n" + "\n".join(cut(JS, c) for c in STAGE1) + TRY + "\n"
            + "\n".join(_fn(f) for f in FUNCS + STAGE1_FUNCS + ROW_FUNCS))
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
    """A made-up month around Saturday 2026-11-28: today holds 2 events, 1 hard due at 23:59, 2 planned (M from a recording with a why-now,
    where it stands and a reminder at 16:00; S), 3 finished and 44 made;
    a soft due on 12-03, a stranger's name due on 12-04, a plan passed on 11-25, an open and three closed tasks made on 11-20, an all-day
    event on 12-01. Returns the ids and GET /api/calendar's answers: Month (events on and off), the Year's counts and the Day of 11-28."""
    monkeypatch.setattr(reminders, "local_now", lambda c: datetime(2026, 11, 28, 9, 0))
    ids = {}
    ids["hard"] = SL.mk(conn, "Made-up quiz on scheduling and deadlock before the cutoff tonight at midnight", due="2026-11-28T23:59", hard=1)
    ids["p1"] = SL.mk(conn, "Made-up slides for the reading group talk on drift correction", effort="M", source="Plaud",
                      why_now="Made-up reason: the talk moved up a week.", context="Made-up first lines of where it stands.")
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
    conn.execute("INSERT INTO reminders (task_id, fire_at, label, status, created_at) VALUES (?, ?, ?, ?, ?)",
                 (ids["p1"], "2026-11-28T16:00", "Made-up reminder label", "pending", "2026-11-20T20:00:00+00:00"))
    conn.commit()
    db = conn.execute("PRAGMA database_list").fetchone()[2]
    on = copy.deepcopy(cfg)
    on["sources"]["calendar"]["enabled"] = True
    client = TestClient(api.create_app(on, db_path=db))
    off = TestClient(api.create_app(cfg, db_path=db))
    get = lambda c, f, t, d: c.get("/api/calendar", params={"from": f, "to": t, "detail": d}).json()
    out = {"ids": ids, "month": get(client, "2026-11-16", "2026-12-20", "days"), "off": get(off, "2026-11-16", "2026-12-20", "days"),
           "year": get(client, "2026-01-01", "2026-12-31", "counts"), "day": get(client, "2026-11-28", "2026-11-28", "days")}
    assert out["month"]["days"]["2026-11-28"]["created"] and len(out["month"]["days"]["2026-11-28"]["created"]) == 44
    return out


def test_the_tab_is_after_timeline_and_has_an_address(cfg, tmp_path):
    order = ["today", "calendar", "review", "chat", "search", "timeline", "projects", "stats", "log", "settings"]  # moved on purpose (calendar edit and Talk, 2026-11-28): Calendar is the second tab
    assert re.findall(r"'(\w+)'", re.search(r"\n  const TABS = \[(.*?)\];", JS).group(1)) == order
    assert list(api.PAGE_TABS) == order
    assert re.findall(r'<button role="tab" data-tab="(\w+)"', HTML) == order
    assert '<button role="tab" data-tab="calendar" aria-selected="false">Calendar</button>' in HTML
    r = _run("location.pathname = '/calendar'; out.tab = parseAddress().tab;")
    assert r["tab"] == "calendar"
    page = TestClient(api.create_app(cfg, db_path=str(tmp_path / "t.db"))).get("/calendar")
    assert page.status_code == 200 and 'data-tab="calendar"' in page.text
    # moved on purpose (calendar edit and Talk, 2026-11-28): Talk and the stack are drawn on the Calendar tab
    assert _const("ALOUD_TALK_TABS") == "\n  const ALOUD_TALK_TABS = ['today', 'calendar', 'timeline', 'projects', 'search', 'review', 'stats'];"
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
    assert r["def"]["named"] == [f"due:{ids['hard']}", f"planned:{ids['p1']}", f"planned:{ids['p2']}", "event:e1", "event:e2"] or \
        r["def"]["named"] == [f"due:{ids['hard']}", f"planned:{ids['p2']}", f"planned:{ids['p1']}", "event:e1", "event:e2"]  # moved on purpose (calendar edit and Talk, 2026-11-28): lines are due, planned, events, finished, created
    assert r["def"]["more"] == 0
    assert r["def"]["counts"] == [{"kind": "finished", "n": 3, "hard": False}, {"kind": "created", "n": 44, "hard": False}]
    assert "✓ 3 finished" in r["defFoot"] and "＋44 made" in r["defFoot"]
    assert [x.split(":")[0] for x in r["made"]["named"]] == ["due", "planned", "planned", "event", "event"]  # moved on purpose (calendar edit and Talk, 2026-11-28): lines are due, planned, events, finished, created
    assert r["made"]["more"] == 44 and r["made"]["counts"] == [{"kind": "finished", "n": 3, "hard": False}]
    assert r["off"]["named"] == [] and r["off"]["more"] == 0
    assert [(c["kind"], c["n"], c["hard"]) for c in r["off"]["counts"]] == [("events", 2, False), ("due", 1, True), ("planned", 2, False),
                                                                            ("finished", 3, False), ("created", 44, False)]
    kinds = [x.split(":")[0] for x in r["all"]["named"]]
    assert kinds == ["due"] + ["planned"] * 2 + ["event"] * 2 + ["finished"]  * 3 + ["created"] * 44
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
    assert '<button type="button" class="calcount c-dh" data-cal-count="due:2026-12-01">⚑ 2 due</button>' in r["dh"]
    assert '<button type="button" class="calcount c-ds" data-cal-count="due:2026-12-01">⚐ 1 due</button>' in r["ds"]
    assert "<span" not in r["dh"] + r["ds"] + r["pl"] + r["rest"]
    assert 'class="calcount c-pl" data-cal-count="planned:2026-11-25">▸ 2 planned<' in r["pl"] and "⚑ 2 due" in r["pl"]
    for cls, words in (("c-cr", "＋7 made"), ("c-fi", "✓ 5 finished"), ("c-ev", "2 events"), ("c-ev", "1 event")):
        assert f'class="calcount {cls}"' in r["rest"] and f">{words}</button>" in r["rest"]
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


def test_a_cells_cap_and_more_opens_the_day(world):
    r = _run(r"""
const days = calLay(DATA.month, new Map(), '2026-11-28'), all = { due: true, planned: true, created: true, finished: true, events: true };
out.capped = calCellHtml('2026-11-28', days['2026-11-28'], CAL_WORD, { today: '2026-11-28', pills: all, res: DATA.month });
out.whole = calCellHtml('2026-11-28', days['2026-11-28'], CAL_WORD, { today: '2026-11-28', pills: all, res: DATA.month, cap: null });
cal.zoom = 'month'; cal.anchor = '2026-11-28'; cal.pills = all; tray.rev = DATA.month.rev; render(); await settle();
cal.pills = { due: true, planned: true, events: true, created: false, finished: false }; render();
out.counts = panel.els.filter(e => 'data-cal-count' in e.attrs).map(e => typeof e.onclick);
cal.pills = all; render();
const n = calls.length;
panel.click('data-cal-more', '2026-11-28');
out.more = [cal.zoom, cal.anchor, calls.slice(n).map(c => c.path), JSON.parse(store.get('factotum.calendar')).zoom];
""", {"month": world["month"]})
    assert r["capped"].count('class="calln') == 5 and "+47 more" in r["capped"]
    assert r["whole"].count('class="calln') == 52 and "calmore" not in r["whole"]
    assert "calInterimHtml" not in JS and "calrow" not in JS
    assert r["more"] == ["day", "2026-11-28", ["/api/calendar?from=2026-11-28&to=2026-11-28&detail=days"], "day"]
    assert r["counts"] and r["counts"] == ["function"] * len(r["counts"])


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
    assert text.count(":has(#panel .cal)") == 10      # moved on purpose (calendar edit and Talk, 2026-11-28): Talk on the tab gives the stack its column inside the same block, six more uses
    assert "body.assist-on main:has(#panel .cal), body.assist-on main.rail-min:has(#panel .cal) { grid-template-columns: minmax(0, 1fr) 340px; }" in body
    assert "body.assist-on main:has(#panel .cal) .assist { grid-column: 2; grid-row: 1; }" in body and "body.assist-on main:has(#panel .cal) .panel { grid-column: 1; grid-row: 2; }" in body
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
    p1 = world["ids"]["p1"]
    r = _run(r"""
cal.anchor = ''; render(); await settle();
for (const z of ['day', 'three', 'week', 'month', 'year']) { panel.click('data-cal-zoom', z); await settle(); }
panel.click('data-cal-zoom', 'month'); await settle();
for (const p of ['due', 'planned', 'created', 'finished', 'events']) { panel.click('data-cal-pill', p); await settle(); panel.click('data-cal-pill', p); await settle(); }
panel.click('data-cal-nav', 'prev'); await settle(); out.prev = cal.anchor;
panel.click('data-cal-nav', 'next'); await settle(); panel.click('data-cal-nav', 'next'); await settle(); out.next = cal.anchor;
panel.click('data-cal-nav', 'today'); await settle(); out.today = cal.anchor;
// Task 5's looks: hover, pin, More and Less, a count's list and a line in it, an event, the panel's Show more and fold, Esc and a click elsewhere
fakeTimers();
const c = () => panel.els.find(e => e.attrs['data-cal-kind'] === 'planned' && e.attrs['data-cal-id'] === 'P1');
c().fire('pointerenter', { pointerType: 'mouse' }); runTimers(); out.hovered = !!cal.pop;
c().fire('pointerleave', { pointerType: 'mouse' }); runTimers();
c().onclick(); popHost.p.click('data-cal-rowmore', 'whyNow'); out.opened = popHost.innerHTML.includes('Less ▴'); popHost.p.click('data-cal-rowmore', 'whyNow');
key('Escape');
panel.click('data-cal-count', 'finished:2026-11-28'); popHost.p.find('data-cal-id').onclick(); out.line = cal.pop && cal.pop.kind;
calDocClick({ target: { isConnected: true, closest: () => null } });
now += 5000; panel.els.find(e => e.attrs['data-cal-kind'] === 'event').onclick(); out.event = cal.pop && cal.pop.kind; key('Escape');
panel.click('data-cal-showmore'); panel.click('data-cal-fold'); panel.click('data-cal-fold'); await settle();
out.calls = calls; out.toasts = toasts.length; out.staged = staged.size;
out.acts = [acts.length, stages.length, jumps.length, opens.length, opened.length];
out.saved = JSON.parse(store.get('factotum.calendar'));
""".replace("'P1'", f"'{p1}'"), {"month": world["month"], "year": world["year"]})
    assert r["prev"] == "2026-10-31" and r["next"] == "2026-12-26" and r["today"] == "2026-11-28"
    assert r["calls"] and all(c["path"].startswith("/api/calendar?") and c["method"] == "GET" and c["body"] is None for c in r["calls"])
    details = {re.search(r"detail=(\w+)", c["path"]).group(1) for c in r["calls"]}
    assert details == {"days", "counts"}
    assert any("detail=counts" in c["path"] and "from=2026-01-01&to=2026-12-31" in c["path"] for c in r["calls"])
    assert r["toasts"] == 0 and r["staged"] == 0 and r["acts"] == [0, 0, 0, 0, 0]
    assert r["hovered"] is True and r["opened"] is True and r["line"] == "task" and r["event"] == "event"
    assert not [c for c in r["calls"] if "/api/tasks" in c["path"]]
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


# ---- Task 4: Week, 3 days and Day (design §6.3, D8, D9, C10, C14) ----

def _box(html, cls, iso):
    """The whole <div class="<cls>…" data-cal-day="<iso>"> element, found by counting its nested divs."""
    m = re.search(rf'<div class="{cls}(?: [^"]*)?" data-cal-day="{iso}"', html)
    assert m, (cls, iso)
    depth, i = 0, m.start()
    for t in re.finditer(r"<div\b|</div>", html[m.start():]):
        depth += 1 if t.group(0) == "<div" else -1
        if depth == 0:
            return html[m.start():m.start() + t.end()]
    raise AssertionError((cls, iso, "unclosed"))


@pytest.fixture
def wk(conn, cfg, monkeypatch):
    """A made-up week of Mon Nov 30 to Sun Dec 6, 2026 (today Sat Nov 28). Tue Dec 1: a seminar 10:00-11:15 and an advisor meeting
    10:30-11:00 beside it, a hard due at 23:59 with a reminder at 09:00, a date-only soft due, one planned task (M, due Tue Dec 8). Wed Dec 2
    to Fri Dec 4: an all-day retreat; Wed Dec 2 a call from 23:30 into the next day; Thu Dec 3 an event from 06:30 and a plan for a task hard
    due Sat Dec 5. Returns the ids and GET /api/calendar's answer for the week (events on)."""
    monkeypatch.setattr(reminders, "local_now", lambda c: datetime(2026, 11, 28, 9, 0))
    ids = {}
    ids["slides"] = SL.mk(conn, "Made-up slides for the reading group talk on drift correction in the December session",
                          project="Reading group", effort="M", due="2026-12-08")
    ids["quiz"] = SL.mk(conn, "Made-up quiz on scheduling and deadlock before the Tuesday cutoff", project="Systems course",
                        due="2026-12-01T23:59", hard=1)
    ids["soft"] = SL.mk(conn, "Made-up soft date-only thing due on Tuesday", project="Lab", due="2026-12-01")
    ids["hardp"] = SL.mk(conn, "Made-up hard dated thing planned two days before", project="Lab", due="2026-12-05", hard=1, effort="S")
    conn.commit()
    _plan(conn, ids["slides"], "2026-12-01")
    _plan(conn, ids["hardp"], "2026-12-03")
    conn.execute("INSERT INTO reminders (task_id, fire_at, label, status, created_at) VALUES (?, ?, ?, ?, ?)",
                 (ids["quiz"], "2026-12-01T09:00", "Made-up reminder", "pending", "2026-11-20T20:00:00+00:00"))
    _ev(conn, "s1", "2026-12-01T10:00", "2026-12-01T11:15", "Made-up seminar")
    _ev(conn, "a1", "2026-12-01T10:30", "2026-12-01T11:00", "Made-up advisor")
    _ev(conn, "r1", "2026-12-02", "2026-12-04", "Made-up retreat", all_day=1)
    _ev(conn, "n1", "2026-12-02T23:30", "2026-12-03T00:30", "Made-up night call")
    _ev(conn, "m1", "2026-12-03T06:30", "2026-12-03T07:15", "Made-up early run")
    conn.commit()
    db = conn.execute("PRAGMA database_list").fetchone()[2]
    on = copy.deepcopy(cfg)
    on["sources"]["calendar"]["enabled"] = True
    client = TestClient(api.create_app(on, db_path=db))
    week = client.get("/api/calendar", params={"from": "2026-11-30", "to": "2026-12-06", "detail": "days"}).json()
    assert week["days"]["2026-12-01"]["due"] and week["days"]["2026-12-03"]["events"]
    return {"ids": ids, "week": week}


DAY = r"""
const D = o => Object.assign({ events: [], due: [], planned: [], finished: [], created: [], reminders: [] }, o);
const one = (o, pills) => calHours({ '2026-12-01': D(o) }, ['2026-12-01'], pills);
"""


def test_the_hour_grid_spans_seven_to_nine_and_widens():
    r = _run(DAY + r"""
out.none = calHours({}, ['2026-12-01']);
out.early = one({ events: [{ id: 'a', all_day: false, start: '06:30', end: '07:15' }] });
out.rem = one({ reminders: [{ id: 1, task: 5, time: '22:10' }] });
out.due = one({ due: [{ id: 5, time: '23:59', hard: true }] });
out.to24 = one({ events: [{ id: 'b', all_day: false, start: '23:30', end: '24:00' }] });
out.midnight = one({ events: [{ id: 'c', all_day: false, start: '00:00', end: '00:30' }] });
out.allDay = one({ events: [{ id: 'd', all_day: true, start: null, end: null }], due: [{ id: 6, time: null }] });
out.noEnd = one({ events: [{ id: 'e', all_day: false, start: '21:00', end: null }] });
out.other = calHours({ '2026-12-02': D({ events: [{ id: 'f', all_day: false, start: '05:00', end: '06:00' }] }) }, ['2026-12-01']);
out.span = calHours({ '2026-12-01': D({ reminders: [{ id: 1, task: 5, time: '22:10' }] }), '2026-12-03': D({ events: [{ id: 'g', all_day: false, start: '06:00', end: '06:45' }] }) }, ['2026-12-01', '2026-12-02', '2026-12-03']);
out.off = one({ events: [{ id: 'a', all_day: false, start: '06:30', end: '07:15' }], due: [{ id: 5, time: '23:59', hard: true }] }, { events: false, due: false });
out.offRem = one({ reminders: [{ id: 1, task: 5, time: '05:10' }] }, { events: false, due: false });
""")
    assert r["none"] == {"h0": 7, "h1": 21}
    assert r["early"] == {"h0": 6, "h1": 21}
    assert r["rem"] == {"h0": 7, "h1": 21} and r["due"] == {"h0": 7, "h1": 21}
    assert r["to24"] == {"h0": 7, "h1": 24}
    assert r["midnight"] == {"h0": 0, "h1": 21}
    assert r["allDay"] == {"h0": 7, "h1": 21}
    assert r["noEnd"] == {"h0": 7, "h1": 22}
    assert r["other"] == {"h0": 7, "h1": 21}
    assert r["span"] == {"h0": 6, "h1": 21}
    assert r["off"] == {"h0": 7, "h1": 21}
    assert r["offRem"] == {"h0": 7, "h1": 21}


def test_a_block_sits_at_its_time():
    r = _run(r"""
out.px = CAL_HOUR_PX;
out.b = [calBlock('10:00', '11:15', 7), calBlock('10:00', '10:05', 7), calBlock('23:00', '24:00', 7), calBlock('10:00', null, 7),
  calBlock('10:00', '09:00', 7), calBlock('20:00', '23:00', 7, 21), calBlock('23:50', '24:00', 7, 24), calBlock('06:30', '07:15', 6)];
out.lanes = [calLanes([{ top: 120, height: 50 }, { top: 140, height: 20 }, { top: 300, height: 20 }]),
  calLanes([{ top: 0, height: 100 }, { top: 50, height: 100 }, { top: 120, height: 80 }]),
  calLanes([{ top: 40, height: 40 }, { top: 80, height: 40 }]),
  calLanes([{ top: 10, height: 30 }, { top: 10, height: 30 }, { top: 10, height: 30 }])];
out.points = [calPoints([100, 105, 679], 680), calPoints([679, 679], 680), calPoints([0], 560)];
out.min = ['07:00', '24:00', '9:00', '25:00', '', null, '12:60'].map(calMin);
out.nostart = [calBlock(null, '10:00', 7), calBlock(undefined, null, 7, 21), calBlock('all day', '11:00', 7)];
out.inGrid = [calInGrid(420, { h0: 7, h1: 21 }), calInGrid(1259, { h0: 7, h1: 21 }), calInGrid(1260, { h0: 7, h1: 21 }), calInGrid(419, { h0: 7, h1: 21 }),
  calInGrid(1439, { h0: 7, h1: 24 }), calInGrid(null, { h0: 7, h1: 21 }), calInGrid(1439)];
""")
    assert r["px"] == 40
    assert r["b"] == [{"top": 120, "height": 50}, {"top": 120, "height": 18}, {"top": 640, "height": 40}, {"top": 120, "height": 20},
                      {"top": 120, "height": 20}, {"top": 520, "height": 40}, {"top": 662, "height": 18}, {"top": 20, "height": 30}]
    assert r["lanes"][0] == [{"lane": 0, "lanes": 2}, {"lane": 1, "lanes": 2}, {"lane": 0, "lanes": 1}]
    assert r["lanes"][1] == [{"lane": 0, "lanes": 2}, {"lane": 1, "lanes": 2}, {"lane": 0, "lanes": 2}]
    assert r["lanes"][2] == [{"lane": 0, "lanes": 1}, {"lane": 0, "lanes": 1}]
    assert r["lanes"][3] == [{"lane": 0, "lanes": 3}, {"lane": 1, "lanes": 3}, {"lane": 2, "lanes": 3}]
    assert r["points"][0] == [{"top": 100, "up": False, "shift": 0}, {"top": 105, "up": False, "shift": 10}, {"top": 679, "up": True, "shift": 0}]
    assert r["points"][1] == [{"top": 679, "up": True, "shift": 15}, {"top": 679, "up": True, "shift": 0}]
    assert r["points"][2] == [{"top": 0, "up": False, "shift": 0}]
    assert r["min"] == [420, 1440, None, None, None, None, None]
    assert r["nostart"] == [None, None, None]
    assert r["inGrid"] == [True, True, False, False, True, False, True]


def test_the_week_strip_and_grid(wk):
    ids = wk["ids"]
    r = _run(r"""
const all = { due: true, planned: true, created: true, finished: true, events: true };
cal.res = DATA.week; cal.key = calQuery('week', '2026-12-01', 0).key; tray.rev = DATA.week.rev; cal.anchor = '2026-12-01'; cal.zoom = 'week';
render(); out.def = html;
const hb = () => panel.els.filter(e => 'data-cal-hours' in e.attrs);
out.scroll0 = hb().map(e => e.scrollTop);
hb()[0].scrollTop = 120; hb()[0].onscroll();
render(); out.scrollKept = hb().map(e => e.scrollTop);
cal.pills = Object.assign({}, cal.pills, { events: false }); render(); out.evOff = html; out.scrollPill = hb().map(e => e.scrollTop);
cal.pills = Object.assign({}, cal.pills, { events: true, due: false }); render(); out.dueOff = html; out.scrollPillBack = hb().map(e => e.scrollTop);
cal.pills = { due: true, planned: true, events: true, created: false, finished: false };
render(); hb()[0].scrollTop = 200; hb()[0].onscroll();
cal.zoom = 'month'; render(); out.monthHours = cal.hours; cal.zoom = 'week'; render(); out.scrollZoomBack = hb().map(e => e.scrollTop);
const many = { events: [], due: [], planned: [], finished: [{ id: 91, gone: false }], created: Array.from({ length: 8 }, (_, i) => ({ id: 100 + i, gone: false })), reminders: [] };
const tasks = { 91: { id: 91, name: 'Made-up finished thing', status: 'done' } };
for (let i = 0; i < 8; i++) tasks[100 + i] = { id: 100 + i, name: 'Made-up arrival ' + i, status: 'open' };
out.nine = calStripHtml(many, { tasks }, CAL_WORD, { day: '2026-12-02', pills: all });
out.nineOff = calStripHtml(many, { tasks }, CAL_WORD, { day: '2026-12-02', pills: { due: true, planned: true, events: true, created: false, finished: true } });
render();
const n = calls.length;
panel.click('data-cal-goday', '2026-12-02');
out.goday = [cal.zoom, cal.anchor];
cal.zoom = 'week'; cal.anchor = '2026-12-01'; cal.res = DATA.week; cal.key = calQuery('week', '2026-12-01', 0).key;
out.nineMore = (() => { html = calStripHtml(many, { tasks }, CAL_WORD, { day: '2026-12-02', pills: all }); panel = panelOf(html); wireCalendar(panel); panel.click('data-cal-more', '2026-12-02'); return [cal.zoom, cal.anchor]; })();
cal.zoom = 'week'; cal.anchor = '2026-12-08'; cal.res = Object.assign({}, DATA.week, { from: '2026-12-07', to: '2026-12-13', days: {} }); cal.key = calQuery('week', '2026-12-08', 0).key;
render(); out.scrollNew = hb().map(e => e.scrollTop);
hb()[0].scrollTop = 100; hb()[0].onscroll();
cal.anchor = '2026-12-01'; cal.res = DATA.week; cal.key = calQuery('week', '2026-12-01', 0).key;
render(); out.scrollSpanBack = hb().map(e => e.scrollTop);
""", {"week": wk["week"]}, env={"LANG": "en_US.UTF-8"})
    d = r["def"]
    assert 'class="calwk" style="--cal-n: 7"' in d
    assert '<button type="button" class="calwh" data-cal-goday="2026-12-01">Tue Dec 1 · 1 planned</button>' in d
    assert '<button type="button" class="calwh" data-cal-goday="2026-12-02">Wed Dec 2</button>' in d
    assert ">Thu Dec 3 · 1 planned</button>" in d
    assert '<div class="calsg">all day</div>' in d
    assert ">06:00</span>" in d and ">23:00</span>" in d and ">05:00</span>" not in d and ">24:00</span>" not in d
    s1 = _box(d, "calstrip", "2026-12-01")
    assert f'data-cal-id="{ids["soft"]}" data-cal-kind="due"' in s1 and f'data-cal-id="{ids["slides"]}" data-cal-kind="planned"' in s1
    assert re.search(rf'class="calln k-pl two" data-cal-id="{ids["slides"]}"[^>]*><span class="calnm">▸ [^<]*</span><small>M</small></div>', s1)
    assert f'class="calln k-ds two" data-cal-id="{ids["soft"]}"' in s1
    assert f'data-cal-id="{ids["quiz"]}"' not in s1
    c1 = _box(d, "calcol", "2026-12-01")
    assert re.search(rf'<div class="calduel up" data-cal-id="{ids["quiz"]}" data-cal-kind="due" data-cal-day="2026-12-01" style="top: 719px">'
                     r'<span style="bottom: 1px">⚑ <b class="calt">23:59</b> Made-up quiz', c1)
    assert re.search(rf'<div class="calbell" data-cal-id="{ids["quiz"]}" data-cal-kind="reminder" data-cal-rem="\d+" data-cal-day="2026-12-01" style="top: 120px">'
                     r'<span style="top: 1px">🔔 <b class="calt">09:00</b> Made-up quiz', c1)
    assert '<div class="calblk" data-cal-id="s1" data-cal-kind="event" data-cal-day="2026-12-01" style="top: 160px; height: 50px; left: 0%; width: calc(50% - 2px)">' in c1
    assert '<div class="calblk short" data-cal-id="a1" data-cal-kind="event" data-cal-day="2026-12-01" style="top: 180px; height: 20px; left: 50%; width: calc(50% - 2px)">' in c1
    assert '<span class="calt">10:00–11:15</span> <span class="calbt">Made-up seminar</span>' in c1
    for day in ("2026-12-02", "2026-12-03", "2026-12-04"):
        assert 'data-cal-id="r1" data-cal-kind="event"' in _box(d, "calstrip", day), day
        assert 'data-cal-id="r1"' not in _box(d, "calcol", day)
    assert 'data-cal-id="r1"' not in _box(d, "calstrip", "2026-12-05")
    c2, c3 = _box(d, "calcol", "2026-12-02"), _box(d, "calcol", "2026-12-03")
    assert 'data-cal-id="n1" data-cal-kind="event" data-cal-day="2026-12-02" style="top: 700px; height: 20px; left: 0%; width: calc(100% - 2px)"' in c2
    assert "23:30–24:00" in c2 and 'data-cal-id="n1"' not in c3
    assert 'data-cal-id="m1" data-cal-kind="event" data-cal-day="2026-12-03" style="top: 20px; height: 30px;' in c3
    assert 'style="height: 720px"' in c1
    assert r["scroll0"] == [0] and r["scrollKept"] == [120] and r["scrollNew"] == [0]
    assert r["scrollPill"] == [80] and r["scrollPillBack"] == [120]
    assert r["monthHours"] is None and r["scrollZoomBack"] == [0] and r["scrollSpanBack"] == [0]
    assert re.search(r'data-cal-hours="week\|2026-11-30\|7" data-cal-h0="6"', d)
    eo = r["evOff"]
    assert "calblk" not in eo and 'data-cal-id="r1"' not in eo and ">06:00</span>" not in eo and ">07:00</span>" in eo and ">20:00</span>" in eo
    assert ">21:00</span>" not in eo and "calduel" not in eo and 'data-cal-h0="7"' in eo
    assert re.search(rf'class="calln k-dh two" data-cal-id="{ids["quiz"]}" data-cal-kind="due" data-cal-day="2026-12-01" title="23:59">'
                     r'<span class="calnm">⚑ Made-up quiz[^<]*</span><small class="calt">23:59</small></div>', _box(eo, "calstrip", "2026-12-01"))
    assert '<button type="button" class="calcount c-ev" data-cal-count="events:2026-12-01">2 events</button>' in _box(eo, "calstrip", "2026-12-01")
    assert ">2 events</button>" in _box(eo, "calstrip", "2026-12-02") and ">1 event</button>" in _box(eo, "calstrip", "2026-12-04")
    do = r["dueOff"]
    assert "calduel" not in do and ">23:00</span>" in do and "calbell" in do and f'data-cal-id="{ids["quiz"]}" data-cal-kind="due"' not in do
    assert '<button type="button" class="calcount c-dh" data-cal-count="due:2026-12-01">⚑ 2 due</button>' in _box(do, "calstrip", "2026-12-01")
    assert f'data-cal-id="{ids["soft"]}"' not in _box(do, "calstrip", "2026-12-01")
    nine = r["nine"]
    assert nine.count('class="calln') == 8 and 'data-cal-more="2026-12-02">+1 more</button>' in nine
    assert 'class="calln k-fi two" data-cal-id="91" data-cal-kind="finished"' in nine and 'class="calln k-cr two" data-cal-id="100"' in nine
    assert nine.startswith('<div class="calstrip" data-cal-day="2026-12-02">')
    off = r["nineOff"]
    assert off.count('class="calln') == 1 and "calmore" not in off and ">＋8 made</button>" in off
    assert r["goday"] == ["day", "2026-12-02"] and r["nineMore"] == ["day", "2026-12-02"]


def test_three_days_second_line(wk):
    ids = wk["ids"]
    r = _run(rf"""
const res = Object.assign({{}}, DATA.week, {{ from: '2026-12-01', to: '2026-12-03' }});
out.html = calWeekHtml(res, calLay(res, new Map(), '2026-11-28'), CAL_WORD, {{ today: '2026-11-28', pills: cal.pills, ws: 0, wide: true }});
const t = DATA.week.tasks['{ids["slides"]}'];
out.dueLine = calSecond({{ kind: 'due', item: {{ id: t.id, time: null, hard: false }} }}, t, CAL_WORD);
out.none = calSecond({{ kind: 'planned', item: {{ id: 1 }} }}, {{ id: 1, project: null, due_day: null }}, CAL_WORD);
out.event = calSecond({{ kind: 'event', item: {{ id: 'x' }} }}, null, CAL_WORD);
cal.res = res; cal.key = calQuery('three', '2026-12-01', 0).key; cal.zoom = 'three'; cal.anchor = '2026-12-01'; tray.rev = DATA.week.rev;
out.drawn = renderCalendar();
""", {"week": wk["week"]}, env={"LANG": "en_US.UTF-8"})
    h = r["html"]
    assert 'class="calwk wide" style="--cal-n: 3"' in h and len(re.findall(r'class="calwh[" ]', h)) == 3 and not re.search(r'class="calln[^"]* two"', h)
    s1, s3 = _box(h, "calstrip", "2026-12-01"), _box(h, "calstrip", "2026-12-03")
    assert re.search(rf'class="calln k-pl wide" data-cal-id="{ids["slides"]}"[^>]*><span class="calnm">▸ Made-up slides for the reading group talk on drift '
                     r'correction in the December session</span><small>M</small><span class="cal2">Reading group · ⚐ due Tue Dec 8</span></div>', s1)
    assert f'data-cal-id="{ids["soft"]}"' in s1 and '<span class="cal2">Lab · not planned</span>' in s1
    assert re.search(rf'data-cal-id="{ids["hardp"]}"[^>]*>.*?<span class="cal2">Lab · ⚑ due Sat Dec 5</span>', s3)
    assert r["dueLine"] == "Reading group · ▸ planned Tue Dec 1"
    assert r["none"] == "" and r["event"] == ""
    assert "…" not in h and "ellipsis" not in h
    assert 'class="calwk wide" style="--cal-n: 3"' in r["drawn"]


def test_the_day_cards(world):
    ids = world["ids"]
    r = _run(r"""
cal.res = DATA.day; cal.key = calQuery('day', '2026-11-28', 0).key; cal.zoom = 'day'; cal.anchor = '2026-11-28'; tray.rev = DATA.day.rev;
out.def = renderCalendar();
cal.pills = Object.assign({}, cal.pills, { finished: true }); out.fin = renderCalendar();
cal.pills = { due: false, planned: false, events: false, created: false, finished: false }; out.off = renderCalendar();
cal.pills = { due: true, planned: true, events: true, created: false, finished: false };
const res = { from: '2026-12-01', to: '2026-12-01', tasks: { 5: { id: 5, name: 'Made-up both', status: 'open', project: 'Lab', effort: 'S', due_day: '2026-12-01',
  due_time: null, hard: false, created_day: '2026-11-20', origin: 'mail', planned: '2026-12-01', staged_fields: [], links: [], reminders: [] } } };
const days = { '2026-12-01': { events: [], due: [{ id: 5, time: null, hard: false, staged: false, gone: false }], planned: [{ id: 5, earlier: false, staged: true, gone: false }], finished: [], created: [], reminders: [] } };
out.both = calDayHtml(res, days, CAL_WORD, { today: '2026-11-28', pills: cal.pills });
out.empty = calDayHtml(Object.assign({}, res, { tasks: {} }), {}, CAL_WORD, { today: '2026-11-28', pills: cal.pills });
""", {"day": world["day"]}, env={"LANG": "en_US.UTF-8"})
    d = r["def"]
    cards = re.findall(r'<article class="calcard[^"]*" data-cal-card="(\d+)"', d)
    assert cards == [str(ids["hard"]), str(ids["p1"]), str(ids["p2"])] or cards == [str(ids["hard"]), str(ids["p2"]), str(ids["p1"])]
    assert '<div class="calday">' in d and '<div class="calwh today">Sat Nov 28 · 2 planned</div>' in d
    card = lambda h, i: re.search(rf'<article class="calcard[^"]*" data-cal-card="{i}".*?</article>', h, re.S).group(0)
    hard, p1, p2 = card(d, ids["hard"]), card(d, ids["p1"]), card(d, ids["p2"])
    assert '<div class="calch">Hard due date · 23:59</div>' in hard and 'class="calcard e-dh"' in hard
    assert "Made-up quiz on scheduling and deadlock before the cutoff tonight at midnight</div>" in hard
    assert '<div class="calch">Planned today · M</div>' in p1 and 'class="calcard e-pl"' in p1
    assert '<div class="calcn">Made-up slides for the reading group talk on drift correction</div>' in p1
    assert '<span class="calproj">COMPE 510</span>' in p1 and f"<span>Task-{ids['p1']}</span>" in p1 and "<span>from a recording</span>" in p1
    assert "Why now: Made-up reason: the talk moved up a week." in p1 and '<p class="calhd">Made-up first lines of where it stands.</p>' in p1
    assert "🔔 Sat Nov 28, 16:00 · Made-up reminder label" in p1 and "▸ planned Sat Nov 28" in p1 and "made " in p1
    assert '<div class="calch">Planned today · S</div>' in p2
    assert not any(v in p2 for v in ("from a recording", "from Canvas", "from a mail", "by hand", "from Chat", "by Claude", "from the calendar", "by the planner"))
    for c, i in ((hard, ids["hard"]), (p1, ids["p1"]), (p2, ids["p2"])):
        btns = re.search(rf'<div class="calbtns" data-cal-btns="{i}">(.*?)</div></div></article>', c, re.S).group(1)
        assert re.findall(r"data-cal-(done|plan|open)=", btns) == ["done", "plan", "open"] and "Clear" not in btns, i
    assert ">Move plan…</button>" in p1 and ">Plan for…</button>" in hard
    assert "⚑ due Sat Nov 28, 23:59" in hard and "not planned" in hard
    assert ">✓ 3 finished</button>" in d and ">＋44 made</button>" in d and '<div class="calch">Finished</div>' not in d
    assert '<div class="calblk" data-cal-id="e1" data-cal-kind="event" data-cal-day="2026-11-28" style="top: 80px; height: 40px; left: 0%; width: calc(100% - 2px)">' in d
    assert "calduel" not in d and "calbell" in d and 'style="height: 560px"' in d and ">20:00</span>" in d and ">21:00</span>" not in d
    assert f'data-cal-id="{ids["hard"]}" data-cal-kind="due"' not in d
    f = r["fin"]
    fins = [card(f, i) for i in ids["fin"]]
    assert all('<div class="calch">Finished</div>' in c and "✓ finished Sat Nov 28" in c and 'class="calcard e-fi"' in c for c in fins)
    assert "✓ 3 finished</button>" not in f
    o = r["off"]
    assert "<article" not in o and "No task is named on this day." in o
    assert ">⚑ 1 due</button>" in o and ">▸ 2 planned</button>" in o and ">2 events</button>" in o and "calblk" not in o and "calduel" not in o
    b = r["both"]
    assert b.count("<article") == 1 and '<div class="calch">Soft due date · Planned · S</div>' in b and 'class="calcard e-ds staged"' in b
    assert "<span>from a mail</span>" in b and "No task is named on this day." in r["empty"]
    css = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "factotum", "web", "app.css"), encoding="utf-8").read()
    assert re.search(r"\.calch \{[^}]*text-transform: uppercase", css)


def test_a_timed_due_or_reminder_outside_the_hours_is_in_the_strip():
    """The lead's ruling after the look: only an event grows the grid; a timed due date or a reminder outside 07:00 to 21:00 is a strip line with its
    time at the right (cut with the strip's other lines), and a line at its minute when an event has grown the grid over it."""
    r = _run(r"""
const all = { due: true, planned: true, created: true, finished: true, events: true };
const res = (dd, ev, rem) => ({ from: '2026-12-01', to: '2026-12-01', tasks: { 5: { id: 5, name: 'Made-up quiz', status: 'open', project: 'Lab', due_day: '2026-12-01', due_time: dd && dd.time, hard: true, staged_fields: [], links: [], reminders: [] }, 6: { id: 6, name: 'Made-up permit', status: 'open', staged_fields: [], links: [], reminders: [] } },
  days: { '2026-12-01': { events: ev || [], due: dd ? [Object.assign({ id: 5, hard: true, staged: false, gone: false }, dd)] : [], planned: [], finished: [], created: [], reminders: rem || [] } } });
const week = (x, pills) => calWeekHtml(x, calLay(x, new Map(), '2026-11-28'), CAL_WORD, { today: '2026-11-28', pills: pills || all });
out.late = week(res({ time: '23:59' }));
out.grown = week(res({ time: '23:59' }, [{ id: 'e', title: 'Made-up evening', all_day: false, start: '22:00', end: '23:30' }]));
out.early = week(res(null, [], [{ id: 9, task: 6, time: '06:30' }]));
out.r2059 = week(res({ time: '20:59' })); out.r2100 = week(res({ time: '21:00' })); out.r0700 = week(res({ time: '07:00' }));
out.off = week(res({ time: '23:59' }), Object.assign({}, all, { due: false }));
out.wide = calWeekHtml(res({ time: '23:59' }), calLay(res({ time: '23:59' }), new Map(), '2026-11-28'), CAL_WORD, { today: '2026-11-28', pills: all, wide: true });
const x = res({ time: '23:59' }, [], [{ id: 9, task: 6, time: '06:30' }]);
out.day = calDayHtml(x, calLay(x, new Map(), '2026-11-28'), CAL_WORD, { today: '2026-11-28', pills: all });
const many = res(null, [], [{ id: 9, task: 6, time: '22:00' }]);
many.days['2026-12-01'].due = Array.from({ length: 8 }, (_, i) => ({ id: 100 + i, time: null, hard: false, staged: false, gone: false }));
out.capped = calStripHtml(many.days['2026-12-01'], many, CAL_WORD, { day: '2026-12-01', pills: all, hours: { h0: 7, h1: 21 } });
many.days['2026-12-01'].due = many.days['2026-12-01'].due.slice(0, 2);
out.order = calStripHtml(many.days['2026-12-01'], many, CAL_WORD, { day: '2026-12-01', pills: all, hours: { h0: 7, h1: 21 } });
""")
    late = r["late"]
    assert ">07:00</span>" in late and ">20:00</span>" in late and ">21:00</span>" not in late and 'style="height: 560px"' in late
    assert "calduel" not in late
    assert ('<div class="calln k-dh two" data-cal-id="5" data-cal-kind="due" data-cal-day="2026-12-01" title="23:59"><span class="calnm">⚑ Made-up quiz</span>'
            '<small class="calt">23:59</small></div>') in _box(late, "calstrip", "2026-12-01")
    g = r["grown"]
    assert ">23:00</span>" in g and 'style="height: 680px"' in g and 'data-cal-id="5" data-cal-kind="due"' not in _box(g, "calstrip", "2026-12-01")
    assert '<div class="calduel up" data-cal-id="5" data-cal-kind="due" data-cal-day="2026-12-01" style="top: 679px">' in g
    e = r["early"]
    assert ">07:00</span>" in e and ">06:00</span>" not in e and "calbell" not in e
    assert ('<div class="calln k-rm two" data-cal-id="6" data-cal-kind="reminder" data-cal-rem="9" data-cal-day="2026-12-01"><span class="calnm">🔔 Made-up permit</span>'
            '<small class="calt">06:30</small></div>') in _box(e, "calstrip", "2026-12-01")
    assert '<div class="calduel up" data-cal-id="5" data-cal-kind="due" data-cal-day="2026-12-01" style="top: 559px">' in r["r2059"]
    assert 'data-cal-id="5" data-cal-kind="due"' not in _box(r["r2059"], "calstrip", "2026-12-01")
    assert "calduel" not in r["r2100"] and '<small class="calt">21:00</small>' in _box(r["r2100"], "calstrip", "2026-12-01")
    assert '<div class="calduel" data-cal-id="5" data-cal-kind="due" data-cal-day="2026-12-01" style="top: 0px">' in r["r0700"]
    off = r["off"]
    assert "calduel" not in off and 'data-cal-id="5"' not in off and '<button type="button" class="calcount c-dh" data-cal-count="due:2026-12-01">⚑ 1 due</button>' in off
    assert '<small class="calt">23:59</small><span class="cal2">Lab · not planned</span>' in r["wide"]
    day = r["day"]
    assert "calduel" not in day and 'style="height: 560px"' in day and '<div class="calch">Hard due date · 23:59</div>' in day
    assert 'data-cal-kind="reminder" data-cal-rem="9"' in _box(day, "calstrip", "2026-12-01") and 'data-cal-kind="due"' not in _box(day, "calstrip", "2026-12-01")
    assert r["capped"].count('class="calln') == 8 and 'data-cal-more="2026-12-01">+1 more</button>' in r["capped"] and "calln k-rm" not in r["capped"]
    assert re.findall(r'data-cal-kind="(\w+)"', r["order"]) == ["due", "due", "reminder"]


def test_day_draws_twelve_cards_then_more_in_place(world):
    ids = world["ids"]
    r = _run(r"""
cal.res = DATA.day; cal.key = calQuery('day', '2026-11-28', 0).key; cal.zoom = 'day'; cal.anchor = '2026-11-28'; tray.rev = DATA.day.rev;
cal.pills = { due: true, planned: true, events: true, created: true, finished: true };
render(); out.capped = html;
const n = calls.length;
panel.click('data-cal-cards', '2026-11-28');
out.all = html; out.dayMore = cal.dayMore; out.calls = calls.length - n; out.zoom = [cal.zoom, cal.anchor];
const days = calLay(DATA.day, new Map(), '2026-11-28');
out.other = calDayHtml(DATA.day, days, CAL_WORD, { today: '2026-11-28', pills: cal.pills, dayMore: '2026-11-27' });
cal.pills = { due: true, planned: true, events: true, created: false, finished: false }; render(); out.few = html;
""", {"day": world["day"]}, env={"LANG": "en_US.UTF-8"})
    cards = lambda h: re.findall(r'<article class="calcard[^"]*" data-cal-card="(\d+)"', h)
    c = r["capped"]
    assert len(cards(c)) == 12 and cards(c)[0] == str(ids["hard"]) and set(cards(c)[1:3]) == {str(ids["p1"]), str(ids["p2"])}
    assert set(cards(c)[3:6]) == {str(i) for i in ids["fin"]}
    assert '<button type="button" class="calmore calcardsmore" data-cal-cards="2026-11-28">+38 more</button>' in c
    assert len(cards(r["all"])) == 50 and "data-cal-cards" not in r["all"] and cards(r["all"])[:12] == cards(c)
    assert r["dayMore"] == "2026-11-28" and r["calls"] == 0 and r["zoom"] == ["day", "2026-11-28"]
    assert len(cards(r["other"])) == 12 and "+38 more" in r["other"]
    assert len(cards(r["few"])) == 3 and "data-cal-cards" not in r["few"]


def test_others_text_is_drawn_as_text_in_week_and_day():
    x = BAD + ' & "q"'
    shown = "&lt;img src=x onerror=alert(1)&gt; &amp; &quot;q&quot;"
    r = _run(r"""
const X = DATA.x;
const task = (id, o) => Object.assign({ id, name: X, status: 'open', project: X, effort: 'M', due_day: '2026-12-01', due_time: '17:00', hard: true,
  created_day: '2026-11-25', origin: X, why_now: X, planned: '2026-12-01', staged_fields: [], gone: false, finished_day: null, took: null, links: [], reminders: [], head: X }, o);
const res = { from: '2026-12-01', to: '2026-12-01', today: '2026-11-28', rev: 0, events_on: true, days: { '2026-12-01': {
  events: [{ id: 'e<1>', title: X, all_day: true, start: null, end: null, link: null }, { id: 'e2', title: X, all_day: false, start: '10:00', end: '11:00', link: null }],
  due: [{ id: 7, time: '17:00', hard: true, staged: false, gone: false }, { id: 8, time: null, hard: false, staged: false, gone: false }],
  planned: [{ id: 7, earlier: false, staged: false, gone: false }], finished: [9], created: [], reminders: [{ id: 3, task: 7, time: '09:00' }] } },
  tasks: { 7: task(7, { links: [{ kind: 'step_of', other: 2, name: X, n: 2, of: 4 }, { kind: 'step_of', other: 6, name: null, n: null, of: null },
      { kind: 'steps', open: 1, total: 3 }, { kind: 'waits_on', other: 3, name: X, open: true }, { kind: 'frees', other: 4, name: X },
      { kind: 'merged_from', other: 5, name: X }], reminders: [{ id: 3, at: '2026-12-01T09:00', label: X }] }),
    8: task(8, { due_time: null, hard: false, planned: null }), 9: task(9, { status: 'done', finished_day: '2026-12-01', took: 'about an hour', due_day: null, planned: null }) } };
const all = { due: true, planned: true, created: true, finished: true, events: true };
const days = calLay(res, new Map(), '2026-11-28');
out.week = calWeekHtml(res, days, CAL_WORD, { today: '2026-11-28', pills: all });
out.wide = calWeekHtml(res, days, CAL_WORD, { today: '2026-11-28', pills: all, wide: true });
out.day = calDayHtml(res, days, CAL_WORD, { today: '2026-11-28', pills: all });
""", {"x": x}, env={"LANG": "en_US.UTF-8"})
    for k in ("week", "wide", "day"):
        assert "<img" not in r[k] and '"q"' not in r[k], k
    w, wide, day = r["week"], r["wide"], r["day"]
    assert f'<span class="calbt">{shown}</span>' in w and f'<span class="calnm">{shown}</span>' in w
    assert 'data-cal-id="e&lt;1&gt;"' in w
    assert f'<b class="calt">17:00</b> {shown}</span>' in w and f'<b class="calt">09:00</b> {shown}</span>' in w
    assert f'<span class="cal2">{shown} · ⚑ due Tue Dec 1</span>' in wide and f'<span class="cal2">{shown} · not planned</span>' in wide
    assert f'<div class="calcn">{shown}</div>' in day and f'<span class="calproj">{shown}</span>' in day
    assert f"Why now: {shown}" in day and f'<p class="calhd">{shown}</p>' in day
    assert f"step 2 of 4 of “{shown}”" in day and "a step of “Task-6”" in day and "1 of 3 steps open" in day
    assert f"waits on “{shown}”" in day and f"frees “{shown}”" in day and day.count("“") == 4
    assert f"🔔 Tue Dec 1, 09:00 · {shown}" in day
    assert "✓ finished Tue Dec 1 · took about an hour" in day
    assert '<div class="calch">Hard due date · 17:00 · Planned · M</div>' in day


def test_the_week_and_day_words_pass_and_name_no_link_word_the_design_forbids():
    words = _const("CAL_WORD")
    for k in ("allDay: 'all day'", "head: '{day} · {n} planned'", "headNone: '{day}'", "notPlanned: 'not planned'", "dueOn: '⚐ due {day}'",
              "dueHardOn: '⚑ due {day}'", "plannedOn: '▸ planned {day}'", "bell: '🔔'", "plannedToday: 'Planned today'", "recording: 'from a recording'"):
        assert k in words, k
    for f in ("calCardHtml", "calLinkWords", "calDayHtml", "calWeekHtml", "calStripHtml", "calGridHtml", "calPointHtml", "calSecond"):
        body = _fn(f).lower()
        assert not [w for w in FORBIDDEN if re.search(rf"\b{w}\b", body)], f
        assert "innerhtml" not in body, f
    assert "hours total" not in words.lower()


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
    assert ("\n  document.addEventListener('keydown', calKey);\n  document.addEventListener('click', calDocClick);\n"
            "  document.addEventListener('dragend', calDragDone);\n  document.addEventListener('drop', calDragDone);") in block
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


# ---- Task 5: the pop-up, "Not on a day yet", dragging, the phone (design §6.4 to §6.7; D9, D11, D12, D13, D15, C12, C14, C15) ----

EN = {"LANG": "en_US.UTF-8"}

# A made-up answer of GET /api/calendar for Month (Nov 16 to Dec 20, 2026; today Sat Nov 28): an open task with every row (212, planned Tue Dec 1),
# a hard-dated one with no plan (231), a bare one (9), five finished on Thu Nov 26 (198 and 301 to 304), events on Tue Dec 1 (one with a link
# that is not https), and 37 tasks not on a day (35 made-up ones from 1000, then 231 and 9). data.tasks holds the server's own plans.
POP = r"""
const T = (id, o) => Object.assign({ id, name: 'Made-up task ' + id, status: 'open', project: null, effort: null, due_day: null, due_time: null, hard: false,
  created_day: '2026-11-20', origin: 'hand', why_now: null, planned: null, plan_staged: false, staged_fields: [], gone: false, finished_day: null, took: null,
  links: [], reminders: [] }, o);
const FULL = T(212, { name: 'Made-up slides for the reading group talk on drift correction', project: 'Reading group', effort: 'M', due_day: '2026-12-08',
  created_day: '2026-11-25', origin: 'recording', why_now: 'Made-up reason: the reading group moved the talk up a week, so the slides have to be ready by Friday for a check.',
  planned: '2026-12-01', links: [{ kind: 'step_of', other: 200, name: 'Give the talk', n: 2, of: 4 }, { kind: 'waits_on', other: 205, name: 'Made-up figures', open: true }],
  reminders: [{ id: 77, at: '2026-12-01T09:00', label: 'Start the slides' }, { id: 78, at: '2026-12-03T16:00', label: 'Send the draft' }] });
const HARD = T(231, { name: 'Made-up quiz before the cutoff', project: 'Systems course', due_day: '2026-12-01', due_time: '23:59', hard: true, created_day: '2026-11-24', origin: 'canvas' });
const BARE = T(9, { created_day: '2026-11-24', origin: 'canvas' });
const FIN = T(198, { name: 'Made-up probes returned', status: 'done', project: 'Lab work', finished_day: '2026-11-26', took: 'about an hour', created_day: '2026-11-22', origin: 'hand' });
const SIDE = Array.from({ length: 35 }, (_, i) => T(1000 + i, { name: 'Made-up waiting task number ' + i }));
Object.assign(SIDE[0], { due_day: '2026-12-15', hard: true, effort: 'M' });
Object.assign(SIDE[1], { due_day: '2026-12-09', effort: 'XS' });
Object.assign(SIDE[2], { effort: 'S' });
const D0 = () => ({ events: [], due: [], planned: [], finished: [], created: [], reminders: [] });
const day = o => Object.assign(D0(), o);
const RES = { from: '2026-11-16', to: '2026-12-20', today: '2026-11-28', detail: 'days', rev: 0, week_start: 0, events_on: true, kept: null,
  days: { '2026-12-01': day({ events: [{ id: 's1', title: 'Made-up seminar', all_day: false, start: '10:00', end: '11:15', link: 'https://calendar.example.invalid/s1' },
      { id: 'j1', title: 'Made-up odd link', all_day: false, start: '12:00', end: null, link: 'javascript:alert(1)' }],
      due: [{ id: 231, time: '23:59', hard: true, staged: false, gone: false }], planned: [{ id: 212, earlier: false, staged: false, gone: false }], created: [9] }),
    '2026-11-26': day({ finished: [198, 301, 302, 303, 304] }) },
  tasks: { 212: FULL, 231: HARD, 9: BARE, 198: FIN },
  unplanned: { ids: SIDE.map(t => t.id).concat([231, 9]), n: 37 } };
SIDE.forEach(t => { RES.tasks[t.id] = t; });
[301, 302, 303, 304].forEach(id => { RES.tasks[id] = T(id, { status: 'done', finished_day: '2026-11-26' }); });
data.tasks = [{ id: 212, planned: '2026-12-01' }, { id: 231, planned: null }, { id: 9, planned: null }].concat(SIDE.map(t => ({ id: t.id, planned: null })));
const show = (res, zoom, anchor) => { cal.zoom = zoom || 'month'; cal.anchor = anchor || '2026-11-28'; cal.res = res || RES; cal.key = calQuery(cal.zoom, cal.anchor, 0).key; tray.rev = 0; render(); };
const chip = (id, kind) => panel.els.find(e => e.attrs['data-cal-id'] === String(id) && e.attrs['data-cal-kind'] === kind);
const rows = x => x.map(([k, label, h, cut, tail]) => ({ k, label, h, cut, tail }));
"""


def _text(h):
    import html as H
    return H.unescape(re.sub(r"<[^>]+>", "", h))


def test_the_popup_rows_in_order():
    r = _run(POP + r"""
const W = CAL_WORD;
out.full = rows(calPopRows(FULL, W, new Set()));
out.opened = rows(calPopRows(FULL, W, new Set(['whyNow', 'linked', 'reminder'])));
out.hard = rows(calPopRows(HARD, W, new Set()));
out.bare = rows(calPopRows(BARE, W, new Set()));
out.pop = calPopHtml({ kind: 'task', id: 212, more: new Set() }, RES, W, { staged: new Map() });
out.popBare = calPopHtml({ kind: 'task', id: 9, more: new Set() }, RES, W, { staged: new Map() });
out.popOpened = calPopHtml({ kind: 'task', id: 212, more: new Set(['linked']) }, RES, W, { staged: new Map() });
""", env=EN)
    full = {x["k"]: x for x in r["full"]}
    assert [x["k"] for x in r["full"]] == ["project", "due", "created", "whyNow", "planned", "linked", "reminder"]
    assert [x["label"] for x in r["full"]] == ["Project", "Due", "Created", "Why now", "Planned", "Linked", "Reminder"]
    assert {k: x["cut"] for k, x in full.items()} == {"project": False, "due": False, "created": False, "whyNow": True, "planned": False,
                                                     "linked": True, "reminder": True}
    assert _text(full["project"]["h"]) == "Reading group"
    assert _text(full["due"]["h"]) == "⚐ Tue Dec 8, soft date"
    assert _text({x["k"]: x for x in r["hard"]}["due"]["h"]) == "⚑ Tue Dec 1, 23:59, hard date"
    assert _text(full["created"]["h"]) == "Wed Nov 25, from a recording"
    assert _text(full["planned"]["h"]) == "Tue Dec 1 · effort M"
    assert _text(full["linked"]["h"]) == "Step 2 of 4 of “Give the talk”" and full["linked"]["tail"] == "and 1 other link"
    assert _text(full["reminder"]["h"]) == "🔔 Tue Dec 1, 09:00 · Start the slides" and full["reminder"]["tail"] == "and 1 other reminder"
    opened = {x["k"]: x for x in r["opened"]}
    assert not any(x["cut"] for x in r["opened"]) and not any(x["tail"] for x in r["opened"])
    assert re.findall(r'<span class="ln">([^<]*)</span>', opened["linked"]["h"]) == ["Step 2 of 4 of “Give the talk”", "Waits on “Made-up figures”"]
    assert [_text(x) for x in re.findall(r'<span class="ln">(.*?)</span>', opened["reminder"]["h"])] == [
        "🔔 Tue Dec 1, 09:00 · Start the slides", "🔔 Thu Dec 3, 16:00 · Send the draft"]
    # moved on purpose (calendar edit and Talk, 2026-11-28): an open undated task with no reminder gains "Add a due date" and "Add a reminder" rows (O3)
    assert [x["k"] for x in r["bare"]] == ["due", "created", "planned", "reminder"] and _text(r["bare"][2]["h"]) == "Not on a day yet" and not r["bare"][2]["cut"]
    pop = r["pop"]
    assert '<div class="num">Task-212 · open</div><div class="nm">Made-up slides for the reading group talk on drift correction</div>' in pop
    assert re.findall(r'data-cal-row="(\w+)"', pop) == ["project", "due", "created", "whyNow", "planned", "linked", "reminder"]
    assert re.findall(r'data-cal-rowmore="(\w+)"', pop) == ["whyNow", "linked", "reminder"] and pop.count(">More ▾</button>") == 3
    assert '<div class="cut">Made-up reason' in pop and "<span>and 1 other link</span>" in pop and "<span>and 1 other reminder</span>" in pop
    assert re.findall(r"data-cal-(done|plan|open)=", pop) == ["done", "plan", "open"] and ">Move plan…</button>" in pop and ">✓ Done</button>" in pop
    assert ">Plan for…</button>" in r["popBare"] and "Move plan" not in r["popBare"] and "data-cal-rowmore" not in r["popBare"]
    for h in (pop, r["popBare"], r["popOpened"]):
        assert "Clear" not in h and "stands" not in h.lower() and "data-plan-pick" not in h
    assert r["popOpened"].count(">Less ▴</button>") == 1 and r["popOpened"].count(">More ▾</button>") == 2


def test_a_finished_task_an_event_and_a_count():
    r = _run(POP + r"""
const W = CAL_WORD;
out.fin = rows(calPopRows(FIN, W, new Set()));
out.finPop = calPopHtml({ kind: 'task', id: 198 }, RES, W, {});
out.ev = calPopHtml({ kind: 'event', id: 's1', day: '2026-12-01' }, RES, W, {});
out.evJs = calPopHtml({ kind: 'event', id: 'j1', day: '2026-12-01' }, RES, W, {});
show();
panel.click('data-cal-count', 'finished:2026-11-26');
out.list = popHost.innerHTML; out.listPop = [cal.pop.kind, cal.pop.pinned, popHost.hidden];
popHost.p.click('data-cal-id', '198');
out.line = popHost.innerHTML; out.linePop = [cal.pop.kind, cal.pop.id, cal.pop.back && cal.pop.back.kind, cal.pop.pinned];
popHost.p.click('data-cal-back'); out.back = cal.pop.kind;
out.calls = calls.length; out.acts = [acts.length, stages.length, jumps.length, opens.length, opened.length];
""", env=EN)
    assert [x["k"] for x in r["fin"]] == ["project", "finished", "created"]
    assert _text(r["fin"][1]["h"]) == "✓ Thu Nov 26 · took about an hour" and _text(r["fin"][2]["h"]) == "Sun Nov 22, by hand"
    assert "Task-198 · done" in r["finPop"] and re.findall(r"data-cal-(done|plan|open)=", r["finPop"]) == ["open"]
    ev = r["ev"]
    assert '<div class="nm">Made-up seminar</div>' in ev and "Tue Dec 1 · 10:00–11:15" in ev
    assert '<a class="calglink" href="https://calendar.example.invalid/s1" target="_blank" rel="noopener">Open in Google Calendar</a>' in ev
    assert "<button" not in ev and "<button" not in r["evJs"]
    assert "<a" not in r["evJs"] and "javascript" not in r["evJs"] and "Tue Dec 1 · 12:00" in r["evJs"]
    assert '<div class="num">Thu Nov 26 · ✓ 5 finished</div>' in r["list"] and r["listPop"] == ["list", True, False]
    assert re.findall(r'data-cal-id="(\d+)" data-cal-kind="finished"', r["list"]) == ["198", "301", "302", "303", "304"]
    assert "Task-198 · done" in r["line"] and r["linePop"] == ["task", 198, "list", True]
    assert r["back"] == "list" and r["calls"] == 0 and r["acts"] == [0, 0, 0, 0, 0]


def test_done_move_and_open():
    r = _run(POP + r"""
show();
chip(212, 'planned').onclick(); out.pin = [cal.pop.kind, cal.pop.id, cal.pop.pinned, popHost.hidden, popHost.style.left, popHost.style.top];
popHost.p.click('data-cal-done'); out.done = [acts.slice(), cal.pop, popHost.hidden];
staged.clear(); acts.length = 0; render();
now += 5000; chip(212, 'planned').onclick();
popHost.p.click('data-cal-plan'); out.plan = [ui.planOpen, popHost.innerHTML.includes('data-plan-pick="212"'), cal.pop.pinned, html.includes('data-plan-pick')];
popHost.p.click('data-plan-day', '2026-12-03'); out.tooSoon = stages.length;
now += 1000; popHost.p.click('data-plan-day', '2026-12-03');
out.staged1 = stages.slice(); out.afterPlan = [ui.planOpen, cal.pop && cal.pop.kind, popHost.innerHTML.includes('data-plan-pick'), _t(popHost.innerHTML)];
staged.clear(); stages.length = 0; render(); calPopClose();
now += 5000; chip(212, 'planned').onclick(); popHost.p.click('data-cal-open'); out.open = [jumps.slice(), opens.slice(), cal.pop];
phone = true; touch = true; render(); panel.click('data-cal-sel', '2026-12-01');
chip(212, 'planned').onclick(); out.sheet = [popHost.cls.has('calsheet'), popHost.innerHTML.includes('data-cal-close')];
popHost.p.click('data-cal-open'); out.phoneOpen = [jumps.length, opens.slice()];
phone = false; touch = false; render(); jumps.length = 0;
now += 5000; chip(212, 'planned').onclick(); now += 300; chip(212, 'planned').onclick();
out.dbl = [jumps.slice(), cal.pop, acts.length, stages.length];
const j0 = jumps.length; now += 5000; chip(212, 'planned').onclick(); now += 500; chip(212, 'planned').onclick();
out.slow = [jumps.length - j0, cal.pop && cal.pop.pinned];
calPopClose(); panel.click('data-cal-count', 'finished:2026-11-26'); popHost.p.click('data-cal-id', '198'); popHost.p.click('data-cal-open');
out.finOpen = jumps.slice();
show(Object.assign({}, RES, { from: '2026-12-01', to: '2026-12-01' }), 'day', '2026-12-01');
panel.click('data-cal-done', '231'); out.cardDone = acts.slice();
staged.clear(); render(); panel.click('data-cal-plan', '212'); out.cardPlan = [ui.planOpen, html.includes('data-plan-pick="212"')];
now += 1000; panel.click('data-plan-day', '2026-12-04'); out.cardStaged = stages.slice(-1);
panel.click('data-cal-open', '231'); out.cardOpen = jumps.slice(-1);
out.opened = opened.length;
""".replace("_t(", "((h) => h.replace(/<[^>]+>/g, ''))("), env=EN)
    assert r["pin"][:4] == ["task", 212, True, False] and r["pin"][4] == "100px" and r["pin"][5] == "220px"
    assert r["done"] == [[[212, "done"]], None, True]
    assert r["plan"] == [212, True, True, False]
    assert r["tooSoon"] == 0
    assert r["staged1"] == [["212:plan", "plan", {"day": "2026-12-03"}]]
    assert r["afterPlan"][:3] == [None, "task", False] and "Thu Dec 3 · effort M" in r["afterPlan"][3]
    assert r["open"] == [[[212, False]], [], None]
    assert r["sheet"] == [True, True] and r["phoneOpen"] == [1, [212]]
    assert r["dbl"] == [[[212, False]], None, 0, 0]
    assert r["slow"] == [0, True]
    assert r["finOpen"][-1] == [198, False]
    assert r["cardDone"] == [[231, "done"]]
    assert r["cardPlan"] == [212, True] and r["cardStaged"] == [["212:plan", "plan", {"day": "2026-12-04"}]] and r["cardOpen"] == [[231, False]]
    assert r["opened"] == 0


def test_drop_stages_a_plan_and_refuses_a_past_day():
    r = _run(POP + r"""
show();
const dt = () => ({ d: {}, setData(k, v) { this.d[k] = v; }, getData(k) { return this.d[k] || ''; }, effectAllowed: '' });
const ev = t => ({ dataTransfer: t, prevented: false, preventDefault() { this.prevented = true; }, relatedTarget: null });
const line = id => chip(id, 'unplanned');
const cell = iso => panel.els.find(e => e.attrs['data-cal-day'] === iso && !('data-cal-id' in e.attrs) && e.cls.has('calcell'));
const side = () => panel.els.find(e => 'data-cal-drop' in e.attrs);
const drag = (src, dst) => { const t = dt(); src.fire('dragstart', ev(t)); const o = ev(t); dst.fire('dragover', o); const over = o.prevented && dst.cls.has('over'); dst.fire('drop', ev(t)); return [over, t.d['text/plain']]; };
out.d1 = drag(line(1000), cell('2026-12-03')); out.s1 = staged.get('1000:plan').fields;
out.d2 = drag(chip(212, 'planned'), cell('2026-12-05')); out.s2 = staged.get('212:plan').fields;
out.d3 = drag(chip(212, 'planned'), side()); out.s3 = staged.get('212:plan').fields;
const n = stages.length, t0 = toasts.length;
out.d4 = drag(line(1001), cell('2026-11-27')); out.past = [stages.length - n, toasts.slice(t0), staged.has('1001:plan')];
const o = ev(dt()); line(1002).fire('dragstart', ev(o.dataTransfer)); side().fire('dragover', o); out.sideTakesALine = o.prevented;
cal.drag = null; const o2 = ev(dt()); cell('2026-12-03').fire('dragover', o2); out.noDrag = o2.prevented;
staged.clear(); render(); const n2 = stages.length;
drag(chip(212, 'planned'), cell('2026-12-01')); out.sameDay = [stages.length - n2, staged.has('212:plan')];
drag(chip(212, 'planned'), cell('2026-12-05')); drag(chip(212, 'planned'), cell('2026-12-01')); out.backHome = staged.has('212:plan');
cal.pills = { due: true, planned: true, events: true, created: true, finished: true }; staged.clear(); render();
out.dragKinds = [...new Set(panel.els.filter(e => 'draggable' in e.attrs).map(e => e.attrs['data-cal-kind']))].sort();
out.fixedKinds = [...new Set(panel.els.filter(e => 'data-cal-kind' in e.attrs && !('draggable' in e.attrs)).map(e => e.attrs['data-cal-kind']))].sort();
phone = true; render(); out.phoneDrag = html.includes('draggable'); phone = false;
touch = true; render(); out.touchDrag = html.includes('draggable'); touch = false;
out.can = [calDraggable({ kind: 'planned', item: {} }, { zoom: 'year' }), calDraggable({ kind: 'planned', item: {} }, { zoom: 'month' }),
  calDraggable({ kind: 'unplanned', item: {} }, { zoom: 'week' }), calDraggable({ kind: 'due', item: {} }, { zoom: 'month' }),
  calDraggable({ kind: 'planned', item: { gone: true } }, { zoom: 'month' })];
staged.set(1000, { op: 'done' }); staged.set(212, { op: 'done' }); render();
out.gone = ['draggable' in line(1000).attrs, 'draggable' in chip(212, 'planned').attrs];
out.acts = [acts.length, jumps.length, opens.length];
""", env=EN)
    assert r["d1"] == [True, "1000:panel"] and r["s1"] == {"day": "2026-12-03"}
    assert r["d2"] == [True, "212:plan"] and r["s2"] == {"day": "2026-12-05"}
    assert r["d3"] == [True, "212:plan"] and r["s3"] == {"day": None}
    assert r["past"] == [0, [["A plan is for today or a later day."]], False]
    assert r["sideTakesALine"] is False and r["noDrag"] is False
    assert r["sameDay"] == [0, False] and r["backHome"] is False
    assert r["dragKinds"] == ["planned", "unplanned"]
    assert {"due", "created", "finished", "event"} <= set(r["fixedKinds"]) and "planned" not in r["fixedKinds"]
    assert r["phoneDrag"] is False and r["touchDrag"] is False
    assert r["can"] == [False, True, True, False, False]
    assert r["gone"] == [False, False] and r["acts"] == [0, 0, 0]


def test_the_staged_plan_is_drawn_at_once():
    r = _run(POP + r"""
show();
out.ok1 = calDrop(1000, 'panel', '2026-12-03'); out.h1 = html;
out.ok2 = calDrop(212, 'plan', 'panel'); out.h2 = html;
out.u = calUnplanned(RES, staged); out.u.staged = [...out.u.staged];
""", env=EN)
    assert r["ok1"] is True and r["ok2"] is True
    h1, h2 = r["h1"], r["h2"]
    assert 'class="calln k-pl staged" data-cal-id="1000" data-cal-kind="planned" data-cal-day="2026-12-03"' in _cell(h1, "2026-12-03")
    side1 = h1[h1.index('<aside'):]
    assert 'data-cal-id="1000"' not in side1 and "Not on a day yet · 36" in side1
    side2 = h2[h2.index('<aside'):]
    assert re.findall(r'<div class="t([^"]*)" data-cal-id="(\d+)"', side2)[0] == (" staged", "212") and "Not on a day yet · 37" in side2
    assert 'data-cal-id="212" data-cal-kind="planned"' not in h2
    assert r["u"]["ids"][0] == 212 and r["u"]["staged"] == [212] and 1000 not in r["u"]["ids"] and r["u"]["n"] == 37


def test_the_panel():
    r = _run(POP + r"""
show(); out.h = html;
panel.click('data-cal-showmore'); out.all = html; out.more = cal.more;
panel.click('data-cal-fold'); out.folded = html; out.saved = JSON.parse(store.get('factotum.calendar')).fold; out.clean = calClean(JSON.parse(store.get('factotum.calendar')));
panel.click('data-cal-fold'); out.unfolded = [html.includes('calside folded'), cal.fold];
show(Object.assign({}, RES, { from: '2026-11-30', to: '2026-12-06' }), 'week', '2026-12-01'); out.week = html.includes('<aside class="calside"');
show(Object.assign({}, RES, { from: '2026-12-01', to: '2026-12-01' }), 'day', '2026-12-01'); out.day = html.includes('<aside class="calside"');
cal.zoom = 'year'; cal.res = { from: '2026-01-01', to: '2026-12-31', today: '2026-11-28', detail: 'counts', rev: 0, events_on: true, counts: {} }; cal.key = calQuery('year', '2026-11-28', 0).key;
render(); out.year = html.includes('calside') || html.includes('data-cal-drop');
out.calls = calls.length;
""", env=EN)
    h = r["h"]
    side = h[h.index('<aside'):]
    assert '<aside class="calside" data-cal-drop="panel">' in h and "<b>Not on a day yet · 37</b>" in side
    assert "Open tasks with no planned day, most pressing first. Drag one onto a day." in side
    assert side.count('data-cal-kind="unplanned"') == 12 and 'data-cal-showmore>Show more</button>' in side
    assert re.search(r'data-cal-id="1000" data-cal-kind="unplanned" draggable="true"><span class="calsn">Made-up waiting task number 0</span><small><span class="h">⚑ Dec 15</span> · M</small>', side)
    assert '<span class="s">⚐ Dec 9</span> · XS</small>' in side and "<small>no date · S</small>" in side
    assert r["all"].count('data-cal-kind="unplanned"') == 37 and "data-cal-showmore" not in r["all"] and r["more"] is True
    assert '<aside class="calside folded" data-cal-drop="panel"><button type="button" class="calunfold" data-cal-fold aria-expanded="false">Not on a day yet · 37</button></aside>' in r["folded"]
    assert r["saved"] is True and r["clean"]["fold"] is True and r["unfolded"] == [False, False]
    assert r["week"] is True and r["day"] is True and r["year"] is False and r["calls"] == 0
    assert "calmain" in h and h.index('<div class="calview">') < h.index("<aside")


def test_the_phone_month_week_and_bottom_bar():
    r = _run(POP + r"""
out.marks = calMarks({ due: [{ id: 1, hard: true }, { id: 2, hard: false }], planned: [{ id: 3 }], events: [{ id: 'a' }, { id: 'b' }, { id: 'c' }] });
out.gone = calMarks({ due: [{ id: 1, hard: true, gone: true }], planned: [{ id: 2, gone: true }] });
phone = true; touch = true; show(); out.m0 = html;
panel.click('data-cal-sel', '2026-12-01'); out.m1 = html; out.sel = cal.sel;
show(Object.assign({}, RES, { from: '2026-11-30', to: '2026-12-06' }), 'week', '2026-12-01'); out.w = html;
show(); out.bar = html;
staged.set('5:plan', { op: 'plan', fields: { day: '2026-12-02' } }); render(); out.noBar = html.includes('calbottom'); staged.clear(); render();
panel.click('data-cal-sheet'); out.sheet = [cal.pop.kind, popHost.cls.has('calsheet'), popHost.innerHTML];
popHost.p.click('data-cal-id', '1003'); out.linePop = [cal.pop.kind, cal.pop.id, cal.pop.back && cal.pop.back.kind, popHost.innerHTML.includes('Plan for…')];
popHost.p.click('data-cal-plan'); now += 1000; popHost.p.click('data-plan-day', '2026-12-03');
out.planned = [staged.get('1003:plan').fields, cal.pop && cal.pop.kind, popHost.innerHTML.includes('data-cal-id="1003"')];
out.calls = calls.length;
""", env=EN)
    assert re.findall(r'<i class="(m-\w+)">(.)</i>', r["marks"]) == [("m-dh", "●"), ("m-ds", "○"), ("m-pl", "●"), ("m-ev", "▪")]
    assert "<small>+2</small>" in r["marks"] and "<i" not in r["gone"]
    m0 = r["m0"]
    assert m0.count("data-cal-sel=") == 35 and "data-cal-goday" not in m0.split('<section class="calsel">')[0] and "calside" not in m0
    assert '<button type="button" class="calcell calpc" data-cal-sel="2026-12-01" aria-label="Tue Dec 1"><span class="caldn">Dec 1</span>' in m0
    assert '<h3 class="calselh">Sat Nov 28</h3>' in m0
    m1 = r["m1"]
    assert r["sel"] == "2026-12-01" and 'class="calcell calpc sel" data-cal-sel="2026-12-01"' in m1
    sel = m1[m1.index('<section class="calsel">'):]
    assert '<h3 class="calselh">Tue Dec 1 · 1 planned · 1 due</h3>' in sel
    assert re.findall(r'class="calln [^"]*two"[^>]*data-cal-kind="(\w+)"', sel) == ["due", "planned", "event", "event"]  # moved on purpose (calendar edit and Talk, 2026-11-28): lines are due, planned, events, finished, created
    assert '>＋1 made</button>' in sel
    w = r["w"]
    assert w.count("data-cal-sel=") == 7 and 'data-cal-hours="sel|2026-12-01|1"' in w and '<div class="calsg">all day</div>' in w
    assert '<h3 class="calselh">Tue Dec 1 · 1 planned · 1 due</h3>' in w
    bar = r["bar"]
    assert '<div class="calbottom"><span><b>37</b> not on a day yet</span><button type="button" class="btn small" data-cal-sheet>Plan some ›</button></div>' in bar
    assert r["noBar"] is False
    assert r["sheet"][:2] == ["unplanned", True] and "Tap one to plan it." in r["sheet"][2] and "draggable" not in r["sheet"][2]
    assert "data-cal-close" in r["sheet"][2]
    assert r["linePop"] == ["task", 1003, "unplanned", True]
    assert r["planned"] == [{"day": "2026-12-03"}, "unplanned", False]
    assert r["calls"] == 0


def test_esc_and_a_click_elsewhere_close_a_pinned_popup():
    r = _run(POP + r"""
fakeTimers(); show();
const c = () => chip(212, 'planned');
c().onclick(); out.pinned = cal.pop.pinned; out.esc = key('Escape'); out.afterEsc = [cal.pop, popHost.hidden];
out.escNone = key('Escape');
now += 5000; c().onclick(); calDocClick({ target: { isConnected: true, closest: () => ({}) } }); out.inside = !!cal.pop;
calDocClick({ target: { isConnected: false, closest: () => null } }); out.removed = !!cal.pop;
calDocClick({ target: { isConnected: true, closest: () => null } }); out.outside = cal.pop;
c().fire('pointerenter', { pointerType: 'mouse' }); out.beforePause = cal.pop; runTimers(); out.hover = cal.pop && [cal.pop.pinned, popHost.hidden];
c().fire('pointerleave', { pointerType: 'mouse' }); runTimers(); out.left = cal.pop;
c().fire('pointerenter', { pointerType: 'mouse' }); runTimers(); c().fire('pointerleave', { pointerType: 'mouse' });
popHost.fire('pointerenter', { pointerType: 'mouse' }); runTimers(); out.intoIt = !!cal.pop;
popHost.fire('pointerleave', { pointerType: 'mouse' }); runTimers(); out.outOfIt = cal.pop;
now += 5000; c().onclick(); c().fire('pointerleave', { pointerType: 'mouse' }); runTimers(); out.pinnedStays = !!cal.pop;
calPopClose();
c().fire('pointerenter', { pointerType: 'touch' }); runTimers(); out.touchHover = cal.pop;
touch = true; c().fire('pointerenter', { pointerType: 'mouse' }); runTimers(); out.touchScreen = cal.pop; touch = false;
c().fire('pointerenter', { pointerType: 'mouse' }); runTimers(); popHost.p.click('data-cal-rowmore', 'whyNow'); out.morePins = cal.pop.pinned;
c().fire('pointerleave', { pointerType: 'mouse' }); runTimers(); out.moreStays = !!cal.pop;
key('Escape');
const t = { d: {}, setData(k, v) { this.d[k] = v; }, getData(k) { return this.d[k]; } };
c().fire('pointerenter', { pointerType: 'mouse' }); c().fire('dragstart', { dataTransfer: t }); runTimers(); out.dragNoPop = cal.pop;
cal.drag = null;
""", env=EN)
    assert r["pinned"] is True and r["esc"] is True and r["afterEsc"] == [None, True] and r["escNone"] is False
    assert r["inside"] is True and r["removed"] is True and r["outside"] is None
    assert r["beforePause"] is None and r["hover"] == [False, False] and r["left"] is None
    assert r["intoIt"] is True and r["outOfIt"] is None and r["pinnedStays"] is True
    assert r["touchHover"] is None and r["touchScreen"] is None
    assert r["morePins"] is True and r["moreStays"] is True and r["dragNoPop"] is None


def test_hostile_text_in_the_popup():
    x = BAD + ' & "q" $&'
    shown = "&lt;img src=x onerror=alert(1)&gt; &amp; &quot;q&quot; $&amp;"
    r = _run(POP + r"""
const X = DATA.x;
const H = T(212, { name: X, project: X, why_now: X, origin: X, effort: X, due_day: '2026-12-01', due_time: '17:00', hard: true, planned: '2026-12-01',
  links: [{ kind: 'step_of', other: 2, name: X, n: 2, of: 4 }, { kind: 'step_of', other: 6, name: null, n: null, of: null }, { kind: 'steps', open: 1, total: 3 },
    { kind: 'waits_on', other: 3, name: X, open: false }, { kind: 'frees', other: 4, name: X }, { kind: 'merged_into', other: 5, name: X }, { kind: 'merged_from', other: 8, name: X }],
  reminders: [{ id: 3, at: '2026-12-01T09:00', label: X }] });
const res = Object.assign({}, RES, { tasks: Object.assign({}, RES.tasks, { 212: H }), unplanned: { ids: [212], n: 1 },
  days: { '2026-12-01': day({ events: [{ id: 'e"1', title: X, all_day: true, start: null, end: null, link: 'https://x.invalid/"><img src=x onerror=alert(1)>' }],
    planned: [{ id: 212, earlier: false, staged: false, gone: false }] }) } });
out.task = calPopHtml({ kind: 'task', id: 212, more: new Set(['whyNow', 'linked', 'reminder']) }, res, CAL_WORD, { staged: new Map(), sheet: true });
out.ev = calPopHtml({ kind: 'event', id: 'e"1', day: '2026-12-01' }, res, CAL_WORD, {});
out.list = calPopHtml({ kind: 'list', listKind: 'planned', day: '2026-12-01' }, res, CAL_WORD, { staged: new Map() });
out.side = calSideHtml(res, CAL_WORD, { staged: new Map(), drag: true, zoom: 'month' });
out.sheet = calPopHtml({ kind: 'unplanned' }, res, CAL_WORD, { staged: new Map(), sheet: true });
""", {"x": x}, env=EN)
    for k in ("task", "ev", "list", "side", "sheet"):
        assert "<img" not in r[k] and '"q"' not in r[k], k
    t = r["task"]
    assert f'<div class="nm">{shown}</div>' in t and f'<span>{shown}</span>' in t and f'<div class="full">{shown}</div>' in t
    assert f"Step 2 of 4 of “{shown}”" in t and "A step of “Task-6”" in t and "2 of 3 steps done" in t
    assert f"Waited on “{shown}”, now closed" in t and f"Frees “{shown}”" in t and f"Merged into “{shown}”" in t and f"Merged from “{shown}”" in t
    assert f"🔔 Tue Dec 1, 09:00 · {shown}" in t and f"effort {shown}" in t and "Tue Nov 20" not in t
    assert "Fri Nov 20</div>" in t and "Fri Nov 20, " not in t
    ev = r["ev"]
    assert f'<div class="nm">{shown}</div>' in ev and "Tue Dec 1 · All day" in ev
    assert 'href="https://x.invalid/&quot;&gt;&lt;img src=x onerror=alert(1)&gt;"' in ev
    assert shown in r["list"] and shown in r["side"] and shown in r["sheet"]


def test_the_task5_code_says_no_forbidden_word_and_names_nothing_of_the_voice():
    names = ("calPopLink", "calPopRows", "calButtonsHtml", "calPopHtml", "calPopSync", "calPopWire", "calSideLines", "calSideHtml", "calMarks",
             "calPhoneHtml", "calSelHtml", "calBottomHtml", "calDrop", "calDocClick", "calTap", "calOpen", "calChipWire", "calDropWire")
    for f in names:
        body = _fn(f).lower()
        assert not [w for w in FORBIDDEN if re.search(rf"\b{w}\b", body)], f
        assert not CONTROLLER.search(_fn(f)), f
    for f in ("calPopRows", "calPopHtml", "calSideLines", "calSideHtml", "calSelHtml", "calBottomHtml", "calMarks"):
        assert "innerhtml" not in _fn(f).lower(), f
    assert "taskOpened" not in "".join(_fn(f) for f in FUNCS[:-2]) and "/api/tasks" not in "".join(_fn(f) for f in FUNCS[:-2])


# ---- Task 5's fix round (the review and the lead's look) ----

def test_the_popup_stays_above_the_tray():
    r = _run(POP + r"""
show(); chip(212, 'planned').onclick();
const trayEl = { classList: { contains: c => c === 'on' && trayUp }, offsetHeight: 120 }, base = document.getElementById;
let trayUp = false;
document.getElementById = id => (id === 'tray' ? trayEl : base(id));
const at = (rect, up, h) => { trayUp = up; if (h) trayEl.offsetHeight = h; cal.pop.sel = ''; cal.pop.rect = rect; calPopPlace(popHost, false); return [popHost.style.left, popHost.style.top]; };
out.low = at({ left: 100, right: 220, top: 500, bottom: 516 }, false);
out.lowTray = at({ left: 100, right: 220, top: 500, bottom: 516 }, true, 120);
out.high = at({ left: 100, right: 220, top: 100, bottom: 116 }, true, 120);
out.squeezed = at({ left: 100, right: 220, top: 250, bottom: 266 }, true, 400);
out.right = at({ left: 1300, right: 1420, top: 100, bottom: 116 }, false);
trayUp = true; trayEl.offsetHeight = 120; calPopPlace(popHost, true); out.sheet = popHost.style.bottom;
trayUp = false; calPopPlace(popHost, true); out.sheetNoTray = popHost.style.bottom;
""", env=EN)
    assert r["low"] == ["100px", "520px"]
    assert r["lowTray"] == ["100px", "196px"]
    assert r["high"] == ["100px", "120px"]
    assert r["squeezed"] == ["100px", "192px"]
    assert r["right"] == ["1040px", "120px"]
    assert r["sheet"] == "120px" and r["sheetNoTray"] == ""


def test_an_answer_waits_while_a_box_in_the_tab_has_the_focus():
    r = _run(POP + r"""
show(Object.assign({}, RES, { from: '2026-12-01', to: '2026-12-01' }), 'day', '2026-12-01');
let swaps = 0;
const box = mkEl('input', { 'data-plan-box': '212' }); box.value = '2026-12-09';
const calEl = { contains: x => x === box, set outerHTML(v) { swaps++; } };
document.querySelector = sel => (sel === '#panel .cal' ? calEl : null);
const base = document.getElementById; document.getElementById = id => (id === 'panel' ? panelOf('') : base(id));
typing = true; document.activeElement = box;
answer = () => Object.assign({}, RES, { from: '2026-12-01', to: '2026-12-01', rev: 1 });
await calLoad(calQuery('day', '2026-12-01', 0)); await settle();
out.held = [swaps, cal.owed, box.value, cal.res.rev];
await calLoad(calQuery('day', '2026-12-01', 0)); await settle();
out.again = [swaps, (box.on.blur || []).length];
document.activeElement = null; box.fire('blur', {});
out.drawn = [swaps, cal.owed];
document.activeElement = null; await calLoad(calQuery('day', '2026-12-01', 0)); await settle();
out.free = swaps;
""", env=EN)
    assert r["held"] == [0, True, "2026-12-09", 1]
    assert r["again"] == [0, 1]
    assert r["drawn"] == [1, False]
    assert r["free"] == 2


def test_the_double_click_key_the_label_esc_in_the_picker_and_a_lost_dragend():
    r = _run(POP + r"""
fakeTimers(); show();
const el = chip(212, 'planned');
now += 5000; calTap(212, 'planned', '2026-12-01', el); now += 100; calTap(212, 'due', '2026-12-08', el);
out.twoChips = [jumps.length, cal.pop && cal.pop.pinned];
now += 100; calTap(212, 'due', '2026-12-08', el); out.sameChip = [jumps.slice(), cal.pop];
now += 5000; el.onclick(); out.label = popHost.attrs['aria-label'];
popHost.p.click('data-cal-plan'); out.picking = popHost.innerHTML.includes('data-plan-box="212"');
const e = { key: 'Escape', prevented: false, preventDefault() { this.prevented = true; } };
popHost.fire('keydown', e); out.escBox = [cal.pop, e.prevented, ui.planOpen, popHost.hidden];
now += 5000; panel.els.find(x => x.attrs['data-cal-kind'] === 'event').onclick(); out.evLabel = popHost.attrs['aria-label']; calPopClose();
cal.drag = { id: 212, from: 'plan' }; calDragDone(); out.done = cal.drag;
cal.drag = { id: 212, from: 'plan' }; el.fire('pointerenter', { pointerType: 'mouse' }); out.stale = cal.drag; runTimers(); out.hoverAfter = !!cal.pop;
phone = true; touch = true; show(); out.bar = html.startsWith('<div class="cal hasbar" ');
staged.set('5:plan', { op: 'plan', fields: { day: '2026-12-02' } }); render(); out.noBar = html.startsWith('<div class="cal" ');
""", env=EN)
    assert r["twoChips"] == [0, True]
    assert r["sameChip"] == [[[212, False]], None]
    assert r["label"] == "Task-212 Made-up slides for the reading group talk on drift correction" and r["picking"] is True
    assert r["escBox"] == [None, True, None, True]
    assert r["evLabel"] == "Calendar event"
    assert r["done"] is None and r["stale"] is None and r["hoverAfter"] is True
    assert r["bar"] is True and r["noBar"] is True


def test_the_phone_bar_joins_the_bottom_rules_with_plain_selectors():
    css = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "factotum", "web", "app.css"), encoding="utf-8").read()
    assert "  body.kb-open .calbottom, body.tray-on .calbottom, body.sheet-on .calbottom { display: none; }" in css
    assert "  .cal.hasbar { padding-bottom: 64px; }" in css and "  .cal { padding-bottom" not in css


# ---- The fix pass after the whole-stage review (2026-11-28) ------------------------------------------------------------------------------

@pytest.fixture
def trip(conn, cfg, monkeypatch):
    """Made-up events over several days, read through GET /api/calendar: a trip from Mon Nov 30 18:00 to Wed Dec 2 09:00, a night from Fri Dec 4
    22:00 to Sat Dec 5 05:00, a plain meeting on Tue Dec 1 10:00 to 11:00. Returns the Week (Nov 30 to Dec 6), Month (Nov 16 to Dec 20), the Day
    of Tue Dec 1 and the Day of Sat Dec 5."""
    monkeypatch.setattr(reminders, "local_now", lambda c: datetime(2026, 11, 28, 9, 0))
    _ev(conn, "t1", "2026-11-30T18:00", "2026-12-02T09:00", "Made-up trip")
    _ev(conn, "t2", "2026-12-04T22:00", "2026-12-05T05:00", "Made-up night train")
    _ev(conn, "t3", "2026-12-01T10:00", "2026-12-01T11:00", "Made-up meeting")
    conn.commit()
    db = conn.execute("PRAGMA database_list").fetchone()[2]
    on = copy.deepcopy(cfg)
    on["sources"]["calendar"]["enabled"] = True
    client = TestClient(api.create_app(on, db_path=db))
    get = lambda f, t, d="days": client.get("/api/calendar", params={"from": f, "to": t, "detail": d}).json()
    return {"week": get("2026-11-30", "2026-12-06"), "month": get("2026-11-16", "2026-12-20"), "tue": get("2026-12-01", "2026-12-01"),
            "sat": get("2026-12-05", "2026-12-05"), "counts": get("2026-11-16", "2026-12-20", "counts")}


def test_a_timed_event_past_midnight_is_a_block_on_its_start_day_and_a_strip_line_after(trip):
    r = _run(r"""
const show = (res, zoom, anchor) => { cal.zoom = zoom; cal.anchor = anchor; cal.res = res; cal.key = calQuery(zoom, anchor, 0).key; tray.rev = res.rev; render(); return html; };
out.week = show(DATA.week, 'week', '2026-12-01');
out.month = show(DATA.month, 'month', '2026-11-28');
out.sat = show(DATA.sat, 'day', '2026-12-05');
cal.pills = Object.assign({}, cal.pills, { events: false }); out.weekOff = show(DATA.week, 'week', '2026-12-01');
cal.pills = { due: true, planned: true, events: true, created: false, finished: false };
out.popMid = calPopHtml({ kind: 'event', id: 't1', day: '2026-12-01' }, DATA.week, CAL_WORD, {});
out.popStart = calPopHtml({ kind: 'event', id: 't1', day: '2026-11-30' }, DATA.week, CAL_WORD, {});
out.popPlain = calPopHtml({ kind: 'event', id: 't3', day: '2026-12-01' }, DATA.week, CAL_WORD, {});
out.marks = ['2026-11-30', '2026-12-01', '2026-12-02', '2026-12-03'].map(d => calMarks(DATA.week.days[d]));
phone = true; touch = true;
cal.sel = '2026-12-02'; out.phoneMonth = show(DATA.month, 'month', '2026-11-28');
phone = false; touch = false;
const mid = DATA.week.days['2026-12-01'].events.find(e => e.id === 't1');
const many = { events: [mid], due: [], planned: [], finished: [], created: Array.from({ length: 8 }, (_, i) => ({ id: 100 + i, gone: false })), reminders: [] };
const tasks = {}; for (let i = 0; i < 8; i++) tasks[100 + i] = { id: 100 + i, name: 'Made-up arrival ' + i, status: 'open' };
out.cap = calStripHtml(many, { tasks }, CAL_WORD, { day: '2026-12-01', pills: { due: true, planned: true, events: true, created: true, finished: true } });
out.hours = calHours(DATA.sat.days, ['2026-12-05'], cal.pills);
""", {k: trip[k] for k in ("week", "month", "sat")}, env=EN)
    w = r["week"]
    mon, tue, wed = (_box(w, "calcol", d) for d in ("2026-11-30", "2026-12-01", "2026-12-02"))
    assert re.search(r'<div class="calblk" data-cal-id="t1" data-cal-kind="event" data-cal-day="2026-11-30" style="top: \d+px; height: \d+px;', mon)
    assert '<span class="calt">18:00–24:00</span> <span class="calbt">Made-up trip</span>' in mon
    assert 'data-cal-id="t1"' not in tue and 'data-cal-id="t1"' not in wed
    assert 'data-cal-id="t1"' not in _box(w, "calstrip", "2026-11-30")
    assert ('<div class="calln k-ev two" data-cal-id="t1" data-cal-kind="event" data-cal-day="2026-12-01"><span class="calnm">Made-up trip</span></div>'
            in _box(w, "calstrip", "2026-12-01"))
    assert ('<div class="calln k-ev two" data-cal-id="t1" data-cal-kind="event" data-cal-day="2026-12-02"><span class="calnm">Made-up trip</span>'
            '<small class="calt">until 09:00</small></div>' in _box(w, "calstrip", "2026-12-02"))
    assert 'data-cal-id="t1"' not in _box(w, "calstrip", "2026-12-03")
    assert 'data-cal-id="t3" data-cal-kind="event" data-cal-day="2026-12-01" style="top:' in tue
    assert re.search(r'data-cal-hours="week\|2026-11-30\|7" data-cal-h0="7"', w) and ">23:00</span>" in w and ">05:00</span>" not in w
    assert 'data-cal-id="t2" data-cal-kind="event" data-cal-day="2026-12-05"><span class="calnm">Made-up night train</span><small class="calt">until 05:00</small>' in _box(w, "calstrip", "2026-12-05")
    sat = r["sat"]
    assert 'data-cal-h0="7"' in sat and ">07:00</span>" in sat and ">05:00</span>" not in sat and ">00:00</span>" not in sat and "calblk" not in sat
    assert "until 05:00</small>" in sat and r["hours"] == {"h0": 7, "h1": 21}
    m = r["month"]
    assert '<b class="calt">18:00</b><span class="calnm">Made-up trip</span></div>' in _cell(m, "2026-11-30")
    assert 'data-cal-day="2026-12-01"><span class="calnm">Made-up trip</span></div>' in _cell(m, "2026-12-01")
    assert '<span class="calnm">Made-up trip</span><small class="calt">until 09:00</small></div>' in _cell(m, "2026-12-02")
    assert 'data-cal-id="t1"' not in _cell(m, "2026-12-03")
    off = r["weekOff"]
    assert 'data-cal-id="t1"' not in off and "calblk" not in off
    assert '<button type="button" class="calcount c-ev" data-cal-count="events:2026-12-02">1 event</button>' in _box(off, "calstrip", "2026-12-02")
    assert ">2 events</button>" in _box(off, "calstrip", "2026-12-01")
    for p in (r["popMid"], r["popStart"]):
        assert '<div class="nm">Made-up trip</div><div class="when">Mon Nov 30, 18:00 – Wed Dec 2, 09:00</div>' in p
    assert '<div class="when">Tue Dec 1 · 10:00–11:00</div>' in r["popPlain"]
    assert all('<i class="m-ev">▪</i>' in x for x in r["marks"][:3]) and "m-ev" not in r["marks"][3]
    sel = r["phoneMonth"][r["phoneMonth"].index('<section class="calsel">'):]
    assert '<span class="calnm">Made-up trip</span><small class="calt">until 09:00</small></div>' in sel
    cap = r["cap"]
    assert cap.count('class="calln') == 8 and 'data-cal-id="t1"' in cap and 'data-cal-more="2026-12-01">+1 more</button>' in cap


def test_the_counts_count_an_event_on_each_day_it_covers(trip):
    c = trip["counts"]["counts"]
    assert [c.get(d, {}).get("events", 0) for d in ("2026-11-29", "2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03")] == [0, 1, 2, 1, 0]
    for d, v in trip["month"]["days"].items():
        assert c.get(d, {}).get("events", 0) == len(v["events"]), d


def test_a_touch_screen_wider_than_a_phone_says_tap_not_drag():
    r = _run(POP + r"""
show(); out.desk = html;
touch = true; show(); out.touch = html;
out.pure = [calSideHtml(RES, CAL_WORD, { drag: true }), calSideHtml(RES, CAL_WORD, { drag: false })];
""", env=EN)
    side = lambda h: h[h.index("<aside"):]
    assert "Drag one onto a day." in side(r["desk"]) and "Tap one to plan it." not in side(r["desk"]) and 'draggable="true"' in side(r["desk"])
    assert '<p class="calsub">Tap one to plan it.</p>' in side(r["touch"]) and "Drag" not in side(r["touch"]) and "draggable" not in r["touch"]
    assert "Drag one onto a day." in r["pure"][0] and '<p class="calsub">Tap one to plan it.</p>' in r["pure"][1]


def test_a_phone_day_with_nothing_at_a_set_hour_draws_no_grid():
    r = _run(POP + r"""
const later = { id: 'x1', title: 'Made-up trip', all_day: false, start: null, end: null, link: null, part: 'middle', from: '00:00', to: '24:00',
  starts: '2026-11-30T18:00', ends: '2026-12-03T09:00' };
const bare = Object.assign({}, RES, { from: '2026-12-02', to: '2026-12-02', days: { '2026-12-02': day({ events: [later], planned: [{ id: 212, earlier: false, staged: false, gone: false }],
  reminders: [{ id: 77, task: 212, time: '06:00' }] }) } });
const busy = Object.assign({}, RES, { from: '2026-12-01', to: '2026-12-01' });
const atSix = Object.assign({}, RES, { from: '2026-12-02', to: '2026-12-02', days: { '2026-12-02': day({ reminders: [{ id: 77, task: 212, time: '16:00' }] }) } });
phone = true; touch = true;
show(busy, 'day', '2026-12-01'); out.phoneBusy = html;
show(bare, 'day', '2026-12-02'); out.phoneBare = html; out.hoursGone = cal.hours;
show(atSix, 'day', '2026-12-02'); out.phoneRem = html;
const wk = Object.assign({}, RES, { from: '2026-11-30', to: '2026-12-06', days: { '2026-12-01': RES.days['2026-12-01'], '2026-12-02': bare.days['2026-12-02'] } });
cal.sel = '2026-12-02'; show(wk, 'week', '2026-12-01'); out.weekBare = html;
cal.sel = '2026-12-01'; show(wk, 'week', '2026-12-01'); out.weekBusy = html;
phone = false; touch = false;
show(bare, 'day', '2026-12-02'); out.deskBare = html;
cal.sel = null; show(wk, 'week', '2026-12-01'); out.deskWeek = html;
""", env=EN)
    line = '<p class="hint calnohours">Nothing at a set hour.</p>'
    assert "data-cal-hours=" in r["phoneBusy"] and line not in r["phoneBusy"] and 'data-cal-id="s1" data-cal-kind="event"' in r["phoneBusy"]
    b = r["phoneBare"]
    assert line in b and "data-cal-hours=" not in b and "calcol" not in b and r["hoursGone"] is None
    assert 'data-cal-id="x1" data-cal-kind="event"' in b and 'data-cal-kind="reminder"' in b and "<article" in b and 'data-cal-card="212"' in b
    assert "data-cal-hours=" in r["phoneRem"] and line not in r["phoneRem"] and "calbell" in r["phoneRem"]
    wb = r["weekBare"][r["weekBare"].index('<section class="calsel">'):]
    assert line in wb and "data-cal-hours=" not in wb and 'data-cal-id="x1"' in wb
    wy = r["weekBusy"][r["weekBusy"].index('<section class="calsel">'):]
    assert 'data-cal-hours="sel|2026-12-01|1"' in wy and line not in wy
    assert "data-cal-hours=" in r["deskBare"] and line not in r["deskBare"]
    assert "data-cal-hours=" in r["deskWeek"] and line not in r["deskWeek"]
