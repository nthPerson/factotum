"""Talk on the Calendar tab, the selected day and the screen in a turn (design 2026-11-28 calendar edit and Talk §4.4, §4.5; O6, O7, L7).

A click on a day's own space selects it (`cal.pick`, ringed, `aria-pressed`) in Month, Week and 3 days, a second lets it go, and it is
forgotten when the span no longer holds it; the day's number still opens Day. Talk and the stack are drawn on the tab (`ALOUD_TALK_TABS`
gains 'calendar'), Talk there brings the pinned pop-up's task into focus and never a row left open on another tab, and a turn sent from the
tab carries `screen` ({from, to, day}); from any other tab, and under a task page, the body is byte for byte as before. While a session
talks (`body.assist-on`) "Not on a day yet" is drawn folded unless it was unfolded during that session (`cal.talkFold`), and his own fold
comes back when the session ends. The three controller edits are declared in `tests/test_aloud_page_parity.py`'s `EQUIVALENT` (no Review
aloud script visits the Calendar tab or presses Talk) and run here: the controller is cut by `tests/test_aloud_page.py`'s rule with
`tests/test_assist_page.py`'s stubs, the calendar's page functions by `tests/test_calendar_page.py`'s harness. Every name here is made up."""
import json
import re
import subprocess

import pytest

from test_aloud_page import CLAUDE, DEFER, DRAWS, JS, LISTEN, NODE, STUBS, _controller, _fn
from test_assist_page import ASSIST_STUBS, REVIEW_START, ROUTES, STACK, STACK_HELPERS, TIMERS
from test_calendar_page import CONTROLLER, EN, POP, _const, _run

# The three controller edits, each as today's text and the text it replaced (as `EQUIVALENT` declares them).
EDITS = (
    ("ALOUD_TALK_TABS = ['today', 'calendar', 'timeline',", "ALOUD_TALK_TABS = ['today', 'timeline',"),
    ("    if (task === null && w.tab === 'calendar') task = calTalkTask();\n    else if (task === null && w.tab !== 'stats'",
     "    if (task === null && w.tab !== 'stats'"),
    ("    if (aloudMode() === 'assist' && aloudWhere().tab === 'calendar') body = Object.assign({}, body, { screen: calScreen() });\n", ""),
)


def _before():
    """Today's controller with the three edits taken back: the controller as it was before this task."""
    ctl = _controller()
    for new, old in EDITS:
        assert ctl.count(new) == 1, new
        ctl = ctl.replace(new, old)
    return ctl


# The calendar's page functions the controller calls (calScreen, calTalkTask) and what they read, beside the controller.
GLUE_FUNCS = ("calDate", "calIso", "calAdd", "calSpan", "calQuery", "calScreen", "calTalkTask")


def _glue():
    return (_const("cal") + "\nconst data = { today: '2026-11-28' };\n" + "\n".join(_fn(f) for f in GLUE_FUNCS)
            + "\nconst calAt = (zoom, anchor, from, to) => { cal.zoom = zoom; cal.anchor = anchor; cal.res = { from, to };"
            + " cal.key = calQuery(zoom, anchor, cal.ws).key; };\n")


def _runc(body, controller=None):
    """`tests/test_assist_page.py::_run7` with the calendar's glue, on today's controller or the one given."""
    if NODE is None:
        pytest.skip("node is not installed")
    helpers = "\n".join(_fn(n) for n in STACK_HELPERS)
    prelude = DEFER + LISTEN + DRAWS + CLAUDE + ROUTES + REVIEW_START + STACK
    script = (STUBS + TIMERS + ASSIST_STUBS + (controller or _controller()) + "\n" + helpers + "\n" + _glue()
              + "\n(async () => {\nconst out = {};\n" + prelude + body
              + "\nconsole.log(JSON.stringify(out));\n})().then(() => process.exit(0), e => { console.error(e && e.stack || e); process.exit(1); });\n")
    got = subprocess.run([NODE, "-"], input=script, capture_output=True, text=True, timeout=60)
    assert got.returncode == 0, got.stderr[-3000:]
    return json.loads(got.stdout.strip().splitlines()[-1])


def test_talk_and_the_stack_are_drawn_on_calendar():
    r = _runc(r"""
aloud.info = Object.assign({}, INFO_A); ui.tab = 'calendar'; out.talk = aloudTalkHtml();
await talk({ tab: 'calendar' }); aloudBar(); out.start = post('/api/aloud/start').slice(-1)[0]; out.mode = aloudMode();
out.stack = aloudStack() !== ''; out.html = assistEl.innerHTML; out.hidden = assistEl.hidden; out.on = bodyCls.has('assist-on');
out.liveTalk = aloudTalkHtml(); await aloudStop('stopped'); out.after = bodyCls.has('assist-on');
await reviewAloud(); ui.tab = 'calendar'; aloudBar(); out.review = { talk: aloudTalkHtml(), stack: aloudStack(), mode: aloudMode() };
await aloudStop('stopped'); aloud.info = Object.assign({}, INFO_A); out.offTalk = aloudTalkHtml();
""")
    assert 'data-aloud="talk"' in r["talk"] and ">Talk<" in r["talk"]
    assert r["start"] == {"device": "Chrome on Linux", "mode": "assist", "tab": "calendar"} and r["mode"] == "assist"
    assert r["stack"] is True and r["hidden"] is False and r["on"] is True and r["after"] is False
    assert "List · overdue" in r["html"] and "heard 1" in r["html"] and "said 1" in r["html"]
    assert r["liveTalk"] == ""
    assert r["review"] == {"talk": "", "stack": "", "mode": "review"}
    assert 'data-aloud="talk"' in r["offTalk"]
    tabs = re.search(r"\n  const ALOUD_TALK_TABS = \[([^\]]*)\];", JS).group(1)
    assert re.findall(r"'(\w+)'", tabs) == ["today", "calendar", "timeline", "projects", "search", "review", "stats"]


def test_talk_brings_the_pinned_pop_ups_task_into_focus_and_no_row_left_open_elsewhere():
    r = _runc(r"""
cal.res = Object.assign({}, cal.res || {}, { tasks: { 6: { id: 6, status: 'open' }, 7: { id: 7, status: 'done' } } });
cal.pop = { kind: 'task', id: 7, day: '2026-12-01', pinned: true };
await talk({ tab: 'calendar' }); out.closed = post('/api/aloud/start').slice(-1)[0]; await aloudStop('stopped');
ui.card = 3; cal.pop = { kind: 'task', id: 6, day: '2026-12-01', pinned: true }; out.underCard = calTalkTask(); ui.card = null;
cal.pop = { kind: 'task', id: 6, day: '2026-12-01', pinned: true };
await talk({ tab: 'calendar' }); out.pinned = post('/api/aloud/start').slice(-1)[0]; out.focus = aloud.focus && aloud.focus.task_id; await aloudStop('stopped');
await talk({ open: [5], tab: 'calendar' }); out.both = post('/api/aloud/start').slice(-1)[0]; await aloudStop('stopped');
cal.pop = { kind: 'task', id: 6, day: '2026-12-01', pinned: false };
await talk({ open: [5], tab: 'calendar' }); out.hover = post('/api/aloud/start').slice(-1)[0]; await aloudStop('stopped');
cal.pop = { kind: 'event', id: 's1', day: '2026-12-01', pinned: true };
await talk({ tab: 'calendar' }); out.event = post('/api/aloud/start').slice(-1)[0]; await aloudStop('stopped');
cal.pop = null;
await talk({ open: [5], tab: 'calendar' }); out.none = post('/api/aloud/start').slice(-1)[0]; await aloudStop('stopped');
cal.pop = { kind: 'task', id: 6, day: '2026-12-01', pinned: true };
await talk({ page: 5, tab: 'calendar' }); out.page = post('/api/aloud/start').slice(-1)[0]; await aloudStop('stopped');
await talk({ open: [5] }); out.today = post('/api/aloud/start').slice(-1)[0]; await aloudStop('stopped');
ui.tab = 'today'; out.offTab = calTalkTask();
""")
    a = {"device": "Chrome on Linux", "mode": "assist"}
    assert r["pinned"] == dict(a, tab="calendar", task_id=6) and r["focus"] == 6
    assert r["both"] == dict(a, tab="calendar", task_id=6)                    # the pinned pop-up's task, not the row left open on Today
    assert r["hover"] == r["event"] == r["none"] == dict(a, tab="calendar")     # a pop-up shown by hover, an event, nothing: no task
    assert r["page"] == dict(a, tab="calendar", task_id=5)                    # a task page over the tab still is the task
    assert r["today"] == dict(a, tab="today", task_id=5) and r["offTab"] is None
    assert r["closed"] == dict(a, tab="calendar") and r["underCard"] is None      # a finished task's pop-up, a card's page over the tab: no task (P3's review)


def test_a_turn_from_calendar_carries_the_screen():
    r = _runc(r"""
await talk({ tab: 'calendar' }); sayAnswer = assistSay();
const turn = async () => { draft.aloudType = 'what is due this day'; await aloudTypedSend(); await settle(); return says().slice(-1)[0]; };
out.none = await turn();                                                                         // no answer drawn yet: no screen
calAt('month', '2026-11-28', '2026-11-16', '2026-12-20'); out.month = (await turn()).screen;     // nothing selected: day null
cal.pick = '2026-12-02'; out.pick = (await turn()).screen;
cal.pop = { kind: 'task', id: 6, day: '2026-12-09', pinned: true }; out.pickOverPop = (await turn()).screen.day;
cal.pick = '2027-02-01'; out.popDay = (await turn()).screen.day;                                 // a selected day outside the span gives way
cal.pop.pinned = false; out.hoverDay = (await turn()).screen.day;                                // a pop-up shown by hover is no source
cal.pop = { kind: 'task', id: 6, day: '2026-10-01', pinned: true }; out.popOut = (await turn()).screen.day;
cal.pop = null; cal.pick = null; calAt('day', '2026-12-03', '2026-12-03', '2026-12-03'); out.dayView = (await turn()).screen;
cal.pick = '2026-12-03'; out.dayPick = (await turn()).screen.day;
calAt('week', '2026-12-01', '2026-11-30', '2026-12-06'); cal.pick = '2026-12-04'; out.week = (await turn()).screen;
calAt('year', '2026-12-01', '2026-01-01', '2026-12-31'); cal.pick = '2026-12-04'; out.year = (await turn()).screen;               // Year rings no day
cal.pop = { kind: 'task', id: 6, day: '2026-12-09', pinned: true }; out.yearPop = (await turn()).screen.day; cal.pop = null;
calAt('three', '2026-12-01', '2026-12-01', '2026-12-03'); cal.pick = '2026-12-02'; out.three = (await turn()).screen.day; cal.pick = null;
cal.key = 'another'; out.reading = 'screen' in (await turn());                                   // the answer held is for another span
calAt('week', '2026-12-01', '2026-11-30', '2026-12-06'); ui.page = 5; out.page = 'screen' in (await turn()); ui.page = null;
phoneOn = true; cal.pick = null; cal.sel = '2026-12-05'; out.phone = (await turn()).screen.day;
cal.sel = null; calAt('month', '2026-11-28', '2026-11-16', '2026-12-20'); out.phoneToday = (await turn()).screen.day;
calAt('three', '2026-12-01', '2026-12-01', '2026-12-03'); cal.sel = '2026-12-02'; out.phoneThree = (await turn()).screen.day; phoneOn = false;
out.keys = Object.keys(says().slice(-1)[0]);
""")
    assert "screen" not in r["none"]
    assert r["month"] == {"from": "2026-11-16", "to": "2026-12-20", "day": None}
    assert r["pick"] == {"from": "2026-11-16", "to": "2026-12-20", "day": "2026-12-02"}
    assert r["pickOverPop"] == "2026-12-02" and r["popDay"] == "2026-12-09" and r["hoverDay"] is None and r["popOut"] is None
    assert r["dayView"] == {"from": "2026-12-03", "to": "2026-12-03", "day": "2026-12-03"} and r["dayPick"] == "2026-12-03"
    assert r["week"] == {"from": "2026-11-30", "to": "2026-12-06", "day": "2026-12-04"}
    # the lead's ruling (P2 fix round, 2026-11-29): the selected day counts only in Month, Week and 3 days; in Year day is null, a pinned pop-up's day still counts
    assert r["year"] == {"from": "2026-01-01", "to": "2026-12-31", "day": None} and r["yearPop"] == "2026-12-09" and r["three"] == "2026-12-02"
    assert r["reading"] is False and r["page"] is False
    # the phone's Month and Week draw a selected day always (cal.sel, else today, else the span's first day): that one; elsewhere none
    assert r["phone"] == "2026-12-05" and r["phoneToday"] == "2026-11-28" and r["phoneThree"] is None
    assert r["keys"] == ["text", "screen", "session_id", "seq", "front"]      # the one key more, nothing else


# One script, run on today's controller and on the controller before this task: every say's body, as the page sent it.
OTHER_TABS = r"""
const sa0 = sayAnswer;
const turn = async () => { draft.aloudType = 'what is due'; await aloudTypedSend(); await settle(); };
calAt('month', '2026-11-28', '2026-11-16', '2026-12-20'); cal.pick = '2026-12-02'; cal.pop = { kind: 'task', id: 6, day: '2026-12-01', pinned: true };
for (const tab of ['today', 'timeline', 'projects', 'search', 'review', 'stats']) { await talk({ tab }); sayAnswer = assistSay(); await turn(); await aloudStop('stopped'); }
await talk({ tab: 'calendar', page: 5 }); sayAnswer = assistSay(); await turn(); await aloudStop('stopped');
cal.pop = null;      // (a pinned pop-up's task would be brought into focus here: that is the second edit, run above, not this one)
await talk({ tab: 'calendar' }); sayAnswer = assistSay(); ui.page = 6; await turn(); ui.page = null; await aloudStop('stopped');
sayAnswer = sa0; ui.tab = 'review'; await reviewAloud(); await turn(); await aloudStop('stopped');
ui.tab = 'calendar'; await reviewAloud(); await turn(); await aloudStop('stopped');      // a Review-mode turn, even with the Calendar tab in front
out.bodies = says().map(b => JSON.stringify(b));
"""


def test_a_turn_from_any_other_tab_is_byte_for_byte_as_before():
    now, before = _runc(OTHER_TABS), _runc(OTHER_TABS, controller=_before())
    assert len(now["bodies"]) == 10 and now["bodies"] == before["bodies"]
    assert not [b for b in now["bodies"] if '"screen"' in b]


# The calendar's own harness: the Month answer of test_calendar_page's POP, a body whose classes a test sets, the pick buttons found.
SETUP = POP + r"""
const bodyCls = new Set(); document.body.classList = { contains: c => bodyCls.has(c) };
const pickEl = iso => panel.els.find(e => e.attrs['data-cal-pick'] === iso);
const pick = iso => { const e = pickEl(iso); if (!e) throw new Error('no pick ' + iso); if (!e.onclick) throw new Error('not wired ' + iso); e.onclick(); return e; };
const rung = () => [...html.matchAll(/<div class="(calcell|calstrip)[^"]*\bpicked\b[^"]*" data-cal-day="([\d-]+)">/g)].map(m => m[1] + ':' + m[2])
  .concat([...html.matchAll(/<div class="calwhd[^"]*\bpicked\b[^"]*"><button type="button" class="calpick" data-cal-pick="([\d-]+)"/g)].map(m => 'calwhd:' + m[1]));
const pressed = () => [...html.matchAll(/data-cal-pick="([\d-]+)" aria-pressed="true"/g)].map(m => m[1]);
const WEEK = Object.assign({}, RES, { from: '2026-11-30', to: '2026-12-06' }), THREE = Object.assign({}, RES, { from: '2026-12-01', to: '2026-12-03' });
"""


def test_a_click_selects_a_day_and_a_second_lets_it_go():
    r = _run(SETUP + r"""
show(); out.cell = html.match(/<div class="calcell" data-cal-day="2026-12-02">.*?class="caldn"/)[0];
pick('2026-12-02'); out.one = [cal.pick, rung(), pressed(), renders > 0];
pick('2026-12-03'); out.moved = [cal.pick, rung(), pressed()];
pick('2026-12-03'); out.gone = [cal.pick, rung(), pressed()];
pick('2026-11-20'); out.past = html.includes('<div class="calcell past picked" data-cal-day="2026-11-20">');
show(WEEK, 'week', '2026-12-01'); out.weekKept = cal.pick;
pick('2026-12-04'); out.week = [cal.pick, rung(), pressed()];
out.head = html.match(/<div class="calwhd[^"]*">.*?<\/div>/g).find(h => h.includes('2026-12-01'));
out.stripPick = panel.els.filter(e => e.attrs['data-cal-pick'] === '2026-12-04').length;
pick('2026-12-04'); out.weekGone = cal.pick;
show(THREE, 'three', '2026-12-01'); pick('2026-12-02'); out.three = [cal.pick, rung()];
panel.click('data-cal-goday', '2026-12-02'); out.goday = [cal.zoom, cal.anchor, cal.pick];
out.sends = calls.filter(c => c.method !== 'GET').length + acts.length + stages.length;
""", env=EN)
    assert out_cell_ok(r["cell"])
    assert r["one"] == ["2026-12-02", ["calcell:2026-12-02"], ["2026-12-02"], True]
    assert r["moved"] == ["2026-12-03", ["calcell:2026-12-03"], ["2026-12-03"]]
    assert r["gone"] == [None, [], []] and r["past"] is True
    assert r["weekKept"] is None and r["week"][0] == "2026-12-04"
    assert sorted(r["week"][1]) == ["calstrip:2026-12-04", "calwhd:2026-12-04"] and r["week"][2] == ["2026-12-04", "2026-12-04"]
    # the header: its own select area beside the day's button to Day, which is as it was
    assert ('<button type="button" class="calpick" data-cal-pick="2026-12-01" aria-pressed="false" aria-label="Select Tue Dec 1"></button>'
            '<button type="button" class="calwh" data-cal-goday="2026-12-01">Tue Dec 1 · 1 planned</button>') in r["head"]
    assert r["stripPick"] == 2 and r["weekGone"] is None
    assert r["three"][0] == "2026-12-02" and sorted(r["three"][1]) == ["calstrip:2026-12-02", "calwhd:2026-12-02"]
    assert r["goday"] == ["day", "2026-12-02", "2026-12-02"]       # the day's number still opens Day (the selected day is that day)
    assert r["sends"] == 0                                         # selecting sends nothing


def out_cell_ok(cell):
    return cell.startswith('<div class="calcell" data-cal-day="2026-12-02"><button type="button" class="calpick" data-cal-pick="2026-12-02" '
                           'aria-pressed="false" aria-label="Select Wed Dec 2"></button><button type="button" class="caldn"')


def test_selecting_leaves_the_pop_up_the_hover_and_the_drag_as_they_were():
    r = _run(SETUP + r"""
show(); chip(212, 'planned').onclick(); out.pinned = !!(cal.pop && cal.pop.pinned);
const b = pick('2026-12-02'); out.notPicked = cal.pick; calDocClick({ target: b }); out.closed = cal.pop;   // the click closes the pop-up, nothing more
pick('2026-12-02'); out.picked = cal.pick;
calPopOpen({ kind: 'task', id: 212, day: '2026-12-01' }, false); pick('2026-12-03'); out.hover = [cal.pick, cal.pop];
out.cellChip = [...html.matchAll(/data-cal-pick="[^"]*"[^>]*data-cal-(?:id|day|drop)=/g)].length;     // a pick button is no chip and no drop target
const cell = panel.els.find(e => e.attrs['data-cal-day'] === '2026-12-03' && e.cls.has('calcell'));
cell.fire('drop', { preventDefault() {}, dataTransfer: { getData: () => '212:plan' } }); out.drop = stages.slice(-1)[0];
show(WEEK, 'week', '2026-12-01'); cal.pick = null; render();
const strip = panel.els.find(e => e.attrs['data-cal-day'] === '2026-12-02' && e.cls.has('calstrip'));
strip.fire('drop', { preventDefault() {}, dataTransfer: { getData: () => '212:plan' } }); out.stripDrop = stages.slice(-1)[0];
phone = true; show(); out.phonePicks = panel.els.filter(e => 'data-cal-pick' in e.attrs).length; phone = false;
""", env=EN)
    assert r["pinned"] is True and r["notPicked"] is None and r["closed"] is None and r["picked"] == "2026-12-02"
    assert r["hover"] == ["2026-12-03", None]                     # a pop-up shown by hover goes, and the day is selected
    assert r["cellChip"] == 0
    assert r["drop"] == ["212:plan", "plan", {"day": "2026-12-03"}] and r["stripDrop"] == ["212:plan", "plan", {"day": "2026-12-02"}]
    assert r["phonePicks"] == 0                                   # the phone keeps its own (cal.sel)


def test_the_selected_day_is_forgotten_outside_the_span():
    r = _run(SETUP + r"""
show(); pick('2026-12-02'); out.held = cal.pick;
show(WEEK, 'week', '2026-12-01'); out.week = [cal.pick, rung().length > 0];
show(Object.assign({}, RES, { from: '2026-12-07', to: '2026-12-13' }), 'week', '2026-12-08'); out.next = cal.pick;
show(); out.back = [cal.pick, rung()];
pick('2026-12-02'); cal.zoom = 'week'; cal.anchor = '2026-12-08'; cal.res = null; cal.key = ''; render(); out.reading = cal.pick;     // reading: kept
""", env=EN)
    assert r["held"] == "2026-12-02" and r["week"] == ["2026-12-02", True]
    assert r["next"] is None and r["back"] == [None, []]
    assert r["reading"] == "2026-12-02"


def test_the_panel_folds_while_a_session_talks_and_comes_back():
    r = _run(SETUP + r"""
const folded = () => html.includes('<aside class="calside folded"');
show(); out.plain = folded();
bodyCls.add('assist-on'); const n0 = renders; calTalkSeen(); out.redrawn = renders > n0; out.talking = folded();
panel.click('data-cal-fold'); out.unfolded = [folded(), cal.talkFold, cal.fold, store.has('factotum.calendar')];
panel.click('data-cal-fold'); out.again = [folded(), cal.talkFold, cal.fold];
panel.click('data-cal-fold'); out.open = folded();
bodyCls.delete('assist-on'); const n1 = renders; calTalkSeen(); out.ended = [renders > n1, folded(), cal.talkFold, cal.fold];
const n2 = renders; calTalkSeen(); out.quiet = renders === n2;                                 // a class that changed is not a session that did
panel.click('data-cal-fold'); out.own = [folded(), cal.fold, JSON.parse(store.get('factotum.calendar')).fold];
bodyCls.add('assist-on'); calTalkSeen(); out.ownTalk = [folded(), cal.talkFold];
panel.click('data-cal-fold'); out.ownOpen = folded();
bodyCls.delete('assist-on'); calTalkSeen(); out.ownBack = [folded(), cal.talkFold, cal.fold];
ui.tab = 'today'; bodyCls.add('assist-on'); const n3 = renders; calTalkSeen(); out.elsewhere = renders === n3; ui.tab = 'calendar';
""", env=EN)
    assert r["plain"] is False and r["redrawn"] is True and r["talking"] is True
    assert r["unfolded"] == [False, True, False, False]           # his unfolding during the session: cal.talkFold, nothing kept in this browser
    assert r["again"] == [True, False, False] and r["open"] is False
    assert r["ended"] == [True, False, False, False] and r["quiet"] is True
    assert r["own"] == [True, True, True]
    assert r["ownTalk"] == [True, False] and r["ownOpen"] is False
    assert r["ownBack"] == [True, False, True]                    # his own fold back once the session ended
    assert r["elsewhere"] is True


def test_the_new_page_code_names_nothing_of_the_voice_controller():
    for f in ("calScreen", "calTalkTask", "calPickHtml", "calPickDay", "calTalking", "calTalkSeen"):
        assert not CONTROLLER.search(_fn(f)), f
    lines = JS.split("\n")
    i = lines.index("  document.addEventListener('drop', calDragDone);")
    nxt = [x for x in lines[i + 1:i + 4] if not x.startswith("  // ")]
    assert nxt[0].startswith("  if (typeof MutationObserver === 'function' && document.body) new MutationObserver(calTalkSeen)")
    assert not CONTROLLER.search(nxt[0])
    assert "pickDay: 'Select {day}'" in _const("CAL_WORD")


def test_a_change_staged_while_a_box_elsewhere_holds_the_page_is_drawn_on_the_calendar():
    """The lead's rehearsal, 2026-11-29: a plan the voice staged was in the tray's bar but not on its day while Talk's typed box had the focus
    (trayRedraw draws the tray alone then). It now asks calRedraw, which draws the tab's own box in place and keeps what is typed; the guard is for
    the harnesses that cut trayRedraw without the calendar."""
    body = _fn("trayRedraw")
    assert "if (same || typingNow()) { renderTray(); bottomRule(); placePageBar(); placeReviewBar(); if (!same && typeof calRedraw === 'function') calRedraw(); }" in body
    red = _fn("calRedraw")
    assert red.index("if (ui.tab !== 'calendar' || ui.page !== null) return;") < red.index("if (!typingNow()) { render(); return; }")
