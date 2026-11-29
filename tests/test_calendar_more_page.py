"""The Calendar's tab order, the header, the lines' order and the typed overflow (design 2026-11-28 §4.1, §4.2; O4, O5, O11, L6).
The page's functions are cut out of factotum/web/app.js and run in node by test_calendar_page's own harness; the day here is made up."""
import re

from factotum import api
from test_aloud_page import HTML, JS
from test_calendar_page import _run

ALL = "{ due: true, planned: true, events: true, finished: true, created: true }"

# A day of 3 events, 4 due (the second hard), 2 planned, 2 finished and 1 created, and the tasks the lines name.
SETUP = r"""
const day = { events: [{ id: 'e1', title: 'Made-up one', start: '2026-12-02T09:00', end: '2026-12-02T10:00' }, { id: 'e2', title: 'Made-up two', start: '2026-12-02T11:00', end: '2026-12-02T12:00' },
    { id: 'e3', title: 'Made-up three', start: '2026-12-02T13:00', end: '2026-12-02T14:00' }],
  due: [{ id: 1, hard: false }, { id: 2, hard: true }, { id: 3, hard: false }, { id: 4, hard: false }],
  planned: [{ id: 5 }, { id: 6 }], finished: [{ id: 7, gone: false }, { id: 8, gone: false }], created: [{ id: 9, gone: false }], reminders: [] };
const tasks = {}; for (let i = 1; i <= 12; i++) tasks[i] = { id: i, name: 'Made-up task ' + i, status: 'open' };
const all = """ + ALL + ";\n"


def test_lines_name_due_and_plans_before_events():
    r = _run(SETUP + r"""
out.named = calLines(day, all, null).named.map(x => x.kind);
out.counts = calLines(day, { due: false, planned: false, events: false, finished: false, created: false }, 5).counts.map(c => c.kind);
""")
    assert r["named"] == ["due"] * 4 + ["planned"] * 2 + ["event"] * 3 + ["finished"] * 2 + ["created"]
    assert r["counts"] == ["events", "due", "planned", "finished", "created"]


def test_the_cap_reports_what_it_hid_by_kind():
    r = _run(SETUP + r"""
const l = calLines(day, all, 5);
out.named = l.named.map(x => x.kind); out.more = l.more; out.hidden = l.hidden; out.hard = l.hiddenHard; out.keys = Object.keys(l).sort();
const m = calLines(Object.assign({}, day, { due: [{ id: 1, hard: false }, { id: 2, hard: true }] }), all, 1);
out.hidden2 = m.hidden; out.hard2 = m.hiddenHard;
const z = calLines(day, all, null); out.zero = z.hidden; out.zeroHard = z.hiddenHard;
""")
    assert r["named"] == ["due"] * 4 + ["planned"] and r["more"] == 7
    assert r["hidden"] == {"due": 0, "planned": 1, "events": 3, "rest": 3} and r["hard"] is False
    assert {"named", "more", "counts", "hidden", "hiddenHard"} <= set(r["keys"])
    assert r["hidden2"]["due"] == 1 and r["hard2"] is True
    assert r["zero"] == {"due": 0, "planned": 0, "events": 0, "rest": 0} and r["zeroHard"] is False


def test_a_cell_draws_a_typed_overflow_each_with_its_click():
    r = _run(SETUP + r"""
const res = { tasks };
out.cap5 = calCellHtml('2026-12-02', day, CAL_WORD, { pills: all, res, today: '2026-11-28' });
out.cap1 = calCellHtml('2026-12-02', day, CAL_WORD, { pills: all, res, today: '2026-11-28', cap: 1 });
out.one = calCellHtml('2026-12-02', Object.assign({}, day, { events: day.events.slice(0, 1), due: [{ id: 1 }, { id: 3 }] }), CAL_WORD, { pills: all, res, today: '2026-11-28', cap: 2 });
out.none = calCellHtml('2026-12-02', day, CAL_WORD, { pills: all, res, today: '2026-11-28', cap: null });
out.hardOnly = calCellHtml('2026-12-02', { due: [{ id: 1 }, { id: 2, hard: true }] }, CAL_WORD, { pills: all, res, today: '2026-11-28', cap: 1 });
out.softOnly = calCellHtml('2026-12-02', { due: [{ id: 2, hard: true }, { id: 1 }] }, CAL_WORD, { pills: all, res, today: '2026-11-28', cap: 1 });
""")
    c = r["cap5"]
    pos = [c.index(x) for x in ('>+1 planned<', '>+3 events<', '>+3 more<')]
    assert pos == sorted(pos) and ">+0 " not in c and "+0" not in c
    assert 'class="calmore t-planned" data-cal-count="planned:2026-12-02">+1 planned</button>' in c
    assert 'class="calmore t-events" data-cal-count="events:2026-12-02">+3 events</button>' in c
    assert 'class="calmore" data-cal-more="2026-12-02">+3 more</button>' in c and "t-due" not in c
    c1 = r["cap1"]
    order = [c1.index(x) for x in ('>+3 due<', '>+2 planned<', '>+3 events<', '>+3 more<')]
    assert order == sorted(order) and 'data-cal-count="due:2026-12-02"' in c1 and 'class="calmore t-due hard"' in c1
    assert ">+1 event</button>" in r["one"] and "+1 events" not in r["one"] and "t-events" in r["one"]
    assert "calmore" not in r["none"]
    assert 'class="calmore t-due hard"' in r["hardOnly"] and 'class="calmore t-due"' not in r["hardOnly"]
    assert 'class="calmore t-due"' in r["softOnly"] and "hard" not in re.search(r'<button[^>]*t-due[^>]*>', r["softOnly"]).group(0)


def test_the_strip_orders_and_counts_the_same():
    r = _run(SETUP + r"""
const d = Object.assign({}, day, { reminders: [{ id: 10, time: '22:00' }] });
const kinds = h => [...h.matchAll(/data-cal-kind="(\w+)"/g)].map(m => m[1]);
out.full = calStripHtml(d, { tasks }, CAL_WORD, { day: '2026-12-02', pills: all, hours: { h0: 7, h1: 21 }, cap: null });
out.fullKinds = kinds(out.full);
out.cut = calStripHtml(d, { tasks }, CAL_WORD, { day: '2026-12-02', pills: all, hours: { h0: 7, h1: 21 }, cap: 6 });
out.cutReminder = calStripHtml({ due: [{ id: 1 }], planned: [], events: [], finished: [], created: [], reminders: [{ id: 10, time: '22:00' }, { id: 11, time: '22:30' }] },
  { tasks }, CAL_WORD, { day: '2026-12-02', pills: all, hours: { h0: 7, h1: 21 }, cap: 2 });
""")
    k = r["fullKinds"]
    assert k.index("reminder") == k.index("due") + 4 or k[:4] == ["due"] * 4 and k[4] == "reminder"
    assert k.index("planned") > k.index("reminder") and k.index("event") > k.index("planned")
    assert k.index("finished") > k.index("event") and k.index("created") > k.index("finished")
    assert "calmore" not in r["full"]
    # six lines named: 4 due, the reminder, 1 planned; cut: 1 planned, 3 events, and 3 finished or created in "more"
    assert 'data-cal-count="planned:2026-12-02">+1 planned' in r["cut"] and 'data-cal-count="events:2026-12-02">+3 events' in r["cut"]
    assert 'data-cal-more="2026-12-02">+3 more' in r["cut"]
    # a cut reminder counts in "+N more" (L6)
    assert 'data-cal-more="2026-12-02">+1 more' in r["cutReminder"] and "data-cal-count=\"due" not in r["cutReminder"]


def test_day_views_strip_is_as_before():
    r = _run(SETUP + r"""
out.dv = calStripHtml(day, { tasks }, CAL_WORD, { day: '2026-12-02', pills: all, dayView: true, hours: { h0: 7, h1: 21 } });
out.dvNone = calStripHtml({ due: [{ id: 1 }], planned: [{ id: 5 }], events: [], finished: [], created: [], reminders: [] }, { tasks }, CAL_WORD, { day: '2026-12-02', pills: all, dayView: true, hours: { h0: 7, h1: 21 } });
""")
    assert r["dvNone"] == ""
    assert 'data-cal-id="1"' not in r["dv"] and 'data-cal-id="5"' not in r["dv"] and "calmore" not in r["dv"]
    assert r["dv"].count('data-cal-kind="event"') == 3


def test_the_tabs_are_today_calendar_review():
    order = re.findall(r'<button role="tab" data-tab="(\w+)"', HTML)
    assert order == list(api.PAGE_TABS) and order[:3] == ["today", "calendar", "review"]
    assert re.findall(r"'(\w+)'", re.search(r"\n  const TABS = \[(.*?)\];", JS).group(1)) == order


def test_the_header_has_no_date():
    assert "today-label" not in HTML and "today-label" not in JS
    assert re.search(r'<div class="brand"><span class="dot"></span>Factotum</div>', HTML)
