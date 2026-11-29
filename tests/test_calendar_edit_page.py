"""The calendar pop-up's Edit menu, its due and reminder forms opened in place, and its clickable Due and Reminder rows (design
2026-11-28 calendar edit and Talk §4.3; O1 to O3, L1 to L5). The page's functions are cut out of factotum/web/app.js and run in node by
test_calendar_page's own harness, on its made-up Month answer (POP); every name and label here is made up."""
import re

from test_aloud_page import JS
from test_calendar_page import CONTROLLER, EN, FORBIDDEN, POP, _const, _fn, _run, _text

# The page's view() lays staged rows over a task; the harness holds the tasks as the page does (data.tasks) and reads them as they are.
SETUP = POP + r"""
globalThis.view = t => t;
const W = CAL_WORD;
const elOf = (attr, val, more) => popHost.p.els.find(e => attr in e.attrs && (val === undefined || e.attrs[attr] === val)
  && Object.entries(more || {}).every(([k, v]) => e.attrs[k] === v));
const press = (attr, val, more) => { const e = elOf(attr, val, more); if (!e) throw new Error('no ' + attr + '=' + val); if (!e.onclick) throw new Error('not wired ' + attr); e.onclick(); };
const openTask = (id, day, pinned) => { cal.zoom = 'month'; cal.anchor = '2026-11-28'; cal.res = RES; cal.key = calQuery('month', '2026-11-28', 0).key; render();
  calPopOpen({ kind: 'task', id, day: day || '' }, pinned !== false); };
"""


def _order(h):
    return re.findall(r"data-cal-(done|edit|plan|open)=", h)


def test_an_open_tasks_buttons_are_done_edit_plan_open():
    r = _run(SETUP + r"""
out.pop = calPopHtml({ kind: 'task', id: 212, more: new Set() }, RES, W, { staged: new Map() });
out.bare = calPopHtml({ kind: 'task', id: 9, more: new Set() }, RES, W, { staged: new Map() });
show(); chip(212, 'planned').onclick();
popHost.p.click('data-cal-done'); out.done = [acts.slice(), cal.pop, popHost.hidden];
""", env=EN)
    assert _order(r["pop"]) == ["done", "edit", "plan", "open"] and _order(r["bare"]) == ["done", "edit", "plan", "open"]
    assert '<button type="button" class="btn small" data-cal-edit="212" aria-expanded="false">Edit ▾</button>' in r["pop"]
    assert "data-cal-m=" not in r["pop"] and ">Plan for…</button>" in r["bare"]
    assert r["done"] == [[[212, "done"]], None, True]


def test_edit_opens_the_five_item_menu_and_unpin_when_pinned():
    r = _run(SETUP + r"""
openTask(212, '2026-12-01', false);
out.before = cal.pop.pinned;
press('data-cal-edit', '212'); out.menu = [cal.pop.menu, cal.pop.pinned, popHost.innerHTML];
data.tasks.find(t => t.id === 212).top_rank = 2; calPopSync(); out.pinned = popHost.innerHTML;
press('data-cal-edit', '212'); out.closed = [cal.pop.menu, popHost.innerHTML.includes('data-cal-m=')];
out.acts = acts.length;
""", env=EN)
    assert r["before"] is False
    menu, h = r["menu"][2], r["menu"][2]
    assert r["menu"][:2] == [True, True] and 'data-cal-edit="212" aria-expanded="true"' in h
    assert re.findall(r'data-cal-m="(\w+)" data-id="212"', menu) == ["due", "rem", "top", "snooze", "drop"]
    words = [_text(x) for x in re.findall(r'<button type="button" class="calpmi" data-cal-m="\w+" data-id="212">(.*?)</button>', menu)]
    assert words == ["Due date…", "Reminder…", "Pin to Top", "Snooze to tomorrow", "Drop"]
    assert h.index("data-cal-open=") < h.index('data-cal-m="due"')
    assert ">Unpin</button>" in r["pinned"] and ">Pin to Top</button>" not in r["pinned"]
    assert r["closed"] == [False, False] and r["acts"] == 0


def test_due_and_reminder_rows_are_buttons_and_an_undated_task_offers_to_add():
    r = _run(SETUP + r"""
out.full = calPopHtml({ kind: 'task', id: 212, more: new Set() }, RES, W, { staged: new Map() });
out.bare = rows(calPopRows(BARE, W, new Set()));
out.popBare = calPopHtml({ kind: 'task', id: 9, more: new Set() }, RES, W, { staged: new Map() });
const st = new Map([['212:due', { task_id: 212, op: 'set', fields: { due: '2026-12-10', hard: 1 } }],
  ['212:r', { task_id: 212, op: 'add_reminder', fields: { fire_at: '2026-12-02T08:30', label: 'Made-up nudge', repeat: null } }]]);
out.staged = calPopHtml({ kind: 'task', id: 212, more: new Set(['reminder']) }, RES, W, { staged: st });
out.removed = rows(calPopRows(calTaskNow(FULL, new Map([['212:due', { op: 'set', fields: { due: null } }]])), W, new Set()));
openTask(212, '2026-12-01');
press('data-cal-due', '212'); out.dueOpen = [ui.dueOpen, popHost.innerHTML.includes('data-due-form="212"'), cal.pop.pinned];
press('data-cal-rem', '212'); out.remOpen = [ui.remOpen, ui.dueOpen, popHost.innerHTML.includes('data-rem-form="212"')];
""", env=EN)
    f = r["full"]
    assert '<button type="button" class="calvbtn" data-cal-due="212" title="Change the due date"><span class="s">⚐ Tue Dec 8</span>, soft date</button>' in f
    assert re.search(r'<button type="button" class="calvbtn" data-cal-rem="212" title="Add a reminder"><span class="ln">🔔 Tue Dec 1, 09:00 · Start the slides</span>', f)
    assert f.count('data-cal-rowmore="reminder"') == 1 and f.index("</button></div><div class=\"rowfoot\">") > 0
    assert [x["k"] for x in r["bare"]] == ["due", "created", "planned", "reminder"]
    bare = {x["k"]: x for x in r["bare"]}
    assert bare["due"]["h"] == '<button type="button" class="calvbtn add" data-cal-due="9" title="Add a due date">Add a due date</button>'
    assert bare["reminder"]["h"] == '<button type="button" class="calvbtn add" data-cal-rem="9" title="Add a reminder">Add a reminder</button>'
    assert not bare["due"]["cut"] and not bare["reminder"]["cut"] and "data-cal-rowmore" not in r["popBare"]
    s = r["staged"]
    assert '<span class="h staged">⚑ Thu Dec 10</span>, hard date' in s
    assert '<span class="ln staged">staged: 🔔 Wed Dec 2, 08:30 · Made-up nudge</span>' in s
    assert s.index("staged: 🔔 Wed Dec 2") < s.index("🔔 Tue Dec 1, 09:00")
    removed = {x["k"]: x for x in r["removed"]}
    assert _text(removed["due"]["h"]) == "due date removed" and 'class="staged"' in removed["due"]["h"]
    assert r["dueOpen"] == [212, True, True]
    assert r["remOpen"] == [212, None, True]


def test_the_due_form_sends_only_a_pressed_soft_or_hard():
    r = _run(SETUP + r"""
openTask(231, '2026-12-01');
press('data-cal-due', '231');
out.form = popHost.innerHTML;
const box = { value: '2026-12-09' }, q0 = popHost.querySelector;
popHost.querySelector = s => (s === '[data-due-form="231"] input' ? box : q0(s));
press('data-due-set', '231'); out.plain = [stages.slice(-1), ui.dueOpen, popHost.innerHTML.includes('data-due-form')];
out.afterSet = popHost.innerHTML;
press('data-cal-due', '231'); out.again = elOf('data-due-box', '231').attrs.value;
press('data-due-hard', '231', { 'data-v': '1' }); out.pressed = [ui.dueHard, elOf('data-due-hard', '231', { 'data-v': '1' }).attrs['aria-pressed']];
box.value = '2026-12-11'; press('data-due-set', '231'); out.hard = stages.slice(-1);
press('data-cal-due', '231'); press('data-due-cancel', '231'); out.cancel = [ui.dueOpen, stages.length];
openTask(9, '2026-12-01'); press('data-cal-due', '9'); out.bareForm = popHost.innerHTML;
openTask(231, '2026-12-01'); press('data-cal-due', '231'); press('data-due-none', '231'); out.none = stages.slice(-1);
""", env=EN)
    f = r["form"]
    assert 'data-due-form="231"' in f and '<input type="date" data-due-box="231" value="2026-12-01" aria-label="Due date">' in f
    assert 'data-due-hard="231" data-v="1" aria-pressed="true"' in f and 'data-due-hard="231" data-v="0" aria-pressed="false"' in f
    assert all(a in f for a in ('data-due-set="231"', 'data-due-none="231"', 'data-due-cancel="231"'))
    assert r["plain"] == [[["231:due", "set", {"due": "2026-12-09"}]], None, False]
    assert '<span class="h staged">⚑ Wed Dec 9</span>' in r["afterSet"]
    assert r["again"] == "2026-12-09"
    assert r["pressed"] == [1, "true"]
    assert r["hard"] == [["231:due", "set", {"due": "2026-12-11", "hard": 1}]]
    assert r["cancel"][0] is None
    assert 'data-due-form="9"' in r["bareForm"] and "data-due-none" not in r["bareForm"] and 'data-v="0" aria-pressed="true"' in r["bareForm"]
    assert r["none"] == [["231:due", "set", {"due": None}]]


def test_the_reminder_form_starts_on_the_pop_ups_day():
    r = _run(SETUP + FORMS + r"""
const at = () => (elOf('data-f', 'fire_at') || { attrs: {} }).attrs.value;
openTask(9, '2026-12-01'); press('data-cal-edit', '9'); press('data-cal-m', 'rem'); out.future = [at(), ui.remOpen, cal.pop.menu];
openTask(9, '2026-11-28'); press('data-cal-rem', '9'); out.today = at();
openTask(9, '2026-11-20'); press('data-cal-rem', '9'); out.past = at();
openTask(9, ''); press('data-cal-rem', '9'); out.none = at();
out.tomorrow = defaultFireAt();
out.form = popHost.innerHTML;
// moved on purpose (calendar edit and Talk, 2026-11-28, P2 fix round): Add reads the form it was pressed in (the pop-up's host), not the page's first
formOf(popHost.p, 9, { fire_at: '2026-12-01T09:00', repeat: 'weekly', label: '  Made-up call  ' });
press('data-rem-add', '9');
out.staged = staged.get('9:r'); out.after = [ui.remOpen, popHost.innerHTML];
press('data-cal-rem', '9'); out.prefill = popHost.innerHTML;
""", env=EN)
    assert r["future"] == ["2026-12-01T09:00", 9, False]
    assert r["today"] == r["tomorrow"] and r["past"] == r["tomorrow"] and r["none"] == r["tomorrow"] and r["tomorrow"].endswith("T09:00")
    f = r["form"]
    assert all(a in f for a in ('data-rem-form="9"', 'data-f="fire_at"', 'data-f="repeat"', 'data-f="label"', 'data-rem-add="9"', 'data-rem-cancel="9"'))
    s = r["staged"]
    assert s["op"] == "add_reminder" and s["task_id"] == 9 and s["fields"] == {"fire_at": "2026-12-01T09:00", "label": "Made-up call", "repeat": "weekly"}
    assert r["after"][0] is None and "staged: 🔔 Tue Dec 1, 09:00 · Made-up call" in r["after"][1]
    p = r["prefill"]
    assert 'data-f="fire_at" value="2026-12-01T09:00"' in p and 'value="Made-up call"' in p and '<option value="weekly" selected>' in p


def test_one_form_at_a_time_and_it_pins():
    r = _run(SETUP + r"""
const forms = () => ['data-plan-pick', 'data-due-form', 'data-rem-form'].filter(a => popHost.innerHTML.includes(a));
openTask(212, '2026-12-01', false); out.start = cal.pop.pinned;
press('data-cal-plan', '212'); out.plan = [ui.planOpen, ui.dueOpen, ui.remOpen, forms(), cal.pop.pinned];
press('data-cal-edit', '212'); press('data-cal-m', 'due'); out.due = [ui.planOpen, ui.dueOpen, ui.remOpen, forms(), cal.pop.menu];
press('data-cal-rem', '212'); out.rem = [ui.planOpen, ui.dueOpen, ui.remOpen, forms()];
press('data-cal-plan', '212'); out.back = [ui.planOpen, ui.dueOpen, ui.remOpen, forms()];
press('data-cal-due', '212'); calPopClose(); out.closed = [ui.planOpen, ui.dueOpen, ui.remOpen, popHost.hidden];
openTask(212, '2026-12-01'); press('data-cal-rem', '212'); calPopOpen({ kind: 'task', id: 231, day: '2026-12-01' }, true);
out.other = [ui.remOpen, popHost.innerHTML.includes('data-rem-form')];
press('data-cal-due', '231'); ui.tab = 'today'; calPopSync(); out.offTab = [ui.dueOpen, cal.pop];
""", env=EN)
    assert r["start"] is False
    assert r["plan"] == [212, None, None, ["data-plan-pick"], True]
    assert r["due"] == [None, 212, None, ["data-due-form"], False]
    assert r["rem"] == [None, None, 212, ["data-rem-form"]]
    assert r["back"] == [212, None, None, ["data-plan-pick"]]
    assert r["closed"] == [None, None, None, True]
    assert r["other"] == [None, False]
    assert r["offTab"] == [None, None]


def test_drop_goes_like_done_pin_and_snooze_stay():
    r = _run(SETUP + r"""
show(); calPopOpen({ kind: 'list', id: '', listKind: 'planned', day: '2026-12-01' }, true);
popHost.p.click('data-cal-id', '212'); out.from = [cal.pop.kind, cal.pop.back && cal.pop.back.kind];
press('data-cal-edit', '212'); press('data-cal-m', 'drop'); out.drop = [acts.slice(), cal.pop && cal.pop.kind];
staged.clear(); acts.length = 0;
openTask(212, '2026-12-01'); press('data-cal-edit', '212'); press('data-cal-m', 'top');
out.top = [acts.slice(), cal.pop && cal.pop.kind, cal.pop.menu, cal.pop.pinned, popHost.hidden];
press('data-cal-edit', '212'); press('data-cal-m', 'snooze'); out.snooze = [acts.slice(-1), cal.pop && cal.pop.kind, popHost.hidden];
staged.clear(); staged.set('212:top', { task_id: 212, op: 'pin_top', fields: {} }); staged.set(212, { task_id: 212, op: 'set', fields: { snoozed_until: '2026-11-29' } });
calPopSync(); out.said = popHost.innerHTML;
staged.set('212:top', { task_id: 212, op: 'unpin', fields: {} }); staged.delete(212); calPopSync(); out.unpin = popHost.innerHTML;
""", env=EN)
    assert r["from"] == ["task", "list"]
    assert r["drop"] == [[[212, "drop"]], "list"]
    assert r["top"] == [[[212, "top"]], "task", False, True, False]
    assert r["snooze"] == [[[212, "snooze"]], "task", False]
    assert '<p class="calpst"><span class="staged">Pin to Top · staged</span> <span class="staged">Snoozed until Sun Nov 29 · staged</span></p>' in r["said"]
    assert "Unpin · staged" in r["unpin"] and "Snoozed" not in r["unpin"]


def test_a_closed_or_gone_task_has_no_edit():
    r = _run(SETUP + r"""
out.fin = calPopHtml({ kind: 'task', id: 198 }, RES, W, { staged: new Map() });
out.gone = calPopHtml({ kind: 'task', id: 212, more: new Set() }, RES, W, { staged: new Map([[212, { task_id: 212, op: 'done', fields: {} }]]) });
out.dropped = calPopHtml({ kind: 'task', id: 9, more: new Set() }, RES, W, { staged: new Map([[9, { task_id: 9, op: 'drop', fields: {} }]]) });
""", env=EN)
    assert _order(r["fin"]) == ["open"] and "calvbtn" not in r["fin"]
    for h in (r["gone"], r["dropped"]):
        assert _order(h) == ["plan", "open"] and "calvbtn" not in h and "data-cal-m" not in h
    assert "Add a due date" not in r["dropped"] and "Add a reminder" not in r["dropped"]


def test_a_day_card_gains_edit():
    r = _run(SETUP + r"""
show(Object.assign({}, RES, { from: '2026-12-01', to: '2026-12-01' }), 'day', '2026-12-01');
out.cards = html;
panel.click('data-cal-edit', '231'); out.menu = [cal.cardMenu, html];
panel.click('data-cal-m', 'due'); out.due = [ui.dueOpen, cal.cardMenu, html.includes('data-due-form="231"'), popHost ? popHost.hidden : true];
// moved on purpose (calendar edit and Talk, 2026-11-28, P2 fix round): the page draws no render() after calPopOpen, and a card's form stays the card's
calPopOpen({ kind: 'task', id: 231, day: '2026-12-01' }, true);
out.moved = [html.includes('data-due-form="231"'), popHost.innerHTML.includes('data-due-form="231"')];
calPopClose(); render(); out.afterClose = [ui.dueOpen, html.includes('data-due-form="231"')];
panel.click('data-cal-done', '231'); out.done = [acts.slice(), ui.dueOpen, html.includes('data-due-form')];
staged.clear(); acts.length = 0; render();
panel.click('data-cal-edit', '212'); panel.click('data-cal-m', 'drop'); out.drop = [acts.slice(), cal.cardMenu];
""", env=EN)
    assert re.findall(r'data-cal-edit="(\d+)"', r["cards"]) == ["231", "212"]
    assert r["menu"][0] == 231 and re.findall(r'data-cal-m="(\w+)" data-id="231"', r["menu"][1]) == ["due", "rem", "top", "snooze", "drop"]
    assert "data-cal-m" not in r["cards"]
    assert r["due"] == [231, None, True, True]
    # moved on purpose (calendar edit and Talk, 2026-11-28, P2 fix round): the form stays on the card, the pop-up draws none, its closing shuts nothing
    assert r["moved"] == [True, False] and r["afterClose"] == [231, True]
    assert r["done"] == [[[231, "done"]], None, False]
    assert r["drop"] == [[[212, "drop"]], None]


def test_every_task_string_is_escaped():
    x = '<img src=x onerror=alert(1)> & "q" $&'
    shown = "&lt;img src=x onerror=alert(1)&gt; &amp; &quot;q&quot; $&amp;"
    r = _run(SETUP + r"""
const X = DATA.x;
const H = T(212, { name: X, project: X, due_day: '2026-12-08', reminders: [{ id: 3, at: '2026-12-01T09:00', label: X }] });
const res = Object.assign({}, RES, { tasks: Object.assign({}, RES.tasks, { 212: H }) });
const st = new Map([['212:r', { task_id: 212, op: 'add_reminder', fields: { fire_at: '2026-12-02T10:00', label: X, repeat: 'daily' } }]]);
out.pop = calPopHtml({ kind: 'task', id: 212, more: new Set(['reminder']), menu: true }, res, W, { staged: st });
staged = st; ui.remOpen = 212; cal.formIn = { kind: 'rem', id: 212, inPop: true };      // as calFormOpen leaves it for a form opened in the pop-up
out.form = calPopHtml({ kind: 'task', id: 212, more: new Set(), day: '2026-12-01' }, res, W, { staged: st });
ui.remOpen = null; ui.dueOpen = 212; cal.formIn = { kind: 'due', id: 212, inPop: true };
out.due = calPopHtml({ kind: 'task', id: 212, more: new Set() }, res, W, { staged: st });
""", {"x": x}, env=EN)
    for k in ("pop", "form", "due"):
        assert "<img" not in r[k] and '"q"' not in r[k], k
    assert f"staged: 🔔 Wed Dec 2, 10:00 · {shown}" in r["pop"] and f"🔔 Tue Dec 1, 09:00 · {shown}" in r["pop"]
    assert f'value="{shown}"' in r["form"]
    assert 'data-cal-m="due"' in r["pop"]


def test_what_is_typed_survives_an_answer():
    r = _run(SETUP + r"""
openTask(212, '2026-12-01'); press('data-cal-due', '212');
const sets = popSets;
calPopSync(); render(); calPopSync(); out.same = popSets - sets;
elOf('data-due-box', '212').value = '2026-12-24';
press('data-due-hard', '212', { 'data-v': '1' }); out.pressSets = popSets - sets;
calPopSync(); out.afterPress = [popSets - sets, elOf('data-due-box', '212').value, elOf('data-due-hard', '212', { 'data-v': '1' }).attrs['aria-pressed']];
const t2 = Object.assign({}, RES.tasks[212], { project: 'Made-up other group' });
cal.res = Object.assign({}, RES, { tasks: Object.assign({}, RES.tasks, { 212: t2 }) }); render();
out.answer = [popSets - sets, elOf('data-due-box', '212').value, ui.dueOpen];
press('data-cal-rem', '212');
elOf('data-f', 'label').value = 'Made-up half typed'; elOf('data-f', 'fire_at').value = '2026-12-05T14:15'; elOf('data-f', 'repeat').value = 'daily';
cal.res = RES; render();
out.rem = [elOf('data-f', 'label').value, elOf('data-f', 'fire_at').value, elOf('data-f', 'repeat').value];
calPopClose(); out.closed = [ui.dueOpen, ui.remOpen];
""", env=EN)
    assert r["same"] == 0
    assert r["pressSets"] == 0
    assert r["afterPress"] == [1, "2026-12-24", "true"]
    assert r["answer"][1:] == ["2026-12-24", 212] and r["answer"][0] == 2
    assert r["rem"] == ["Made-up half typed", "2026-12-05T14:15", "daily"]
    assert r["closed"] == [None, None]


def test_the_new_words_and_code_pass_the_forbidden_words():
    words = _const("CAL_WORD")
    for k in ("edit: 'Edit ▾'", "mDue: 'Due date…'", "mRem: 'Reminder…'", "mPin: 'Pin to Top'", "mUnpin: 'Unpin'", "mSnooze: 'Snooze to tomorrow'",
              "mDrop: 'Drop'", "addDue: 'Add a due date'", "addRem: 'Add a reminder'", "changeDue: 'Change the due date'", "remStaged: 'staged: {label}'"):
        assert k in words, k
    for f in ("calMenuHtml", "calDueFormHtml", "calRemFormHtml", "calFormOpen", "calMenuDo", "calFormKeep", "calFormPut", "calButtonsHtml", "calPopRows"):
        body = _fn(f)
        assert not [w for w in FORBIDDEN if re.search(rf"\b{w}\b", body.lower())], f
        assert not CONTROLLER.search(body), f
        assert "innerhtml" not in body.lower() or f in ("calFormKeep", "calFormPut"), f
    assert "taskOpened" not in JS[JS.index("\n  function calMenuHtml("):JS.index("\n  function calMenuHtml(") + 4000]


# ---- P2's fix round (the review, 2026-11-29): a form stays where it was opened; the span moved; a gone card; the keyboard ----

# A reminder form of the fake page answering stageReminder's querySelector for its own fields (the fake's tree is flat: one form is drawn).
FORMS = r"""
const formOf = (pnl, id, vals) => {
  const f = pnl.find('data-rem-form', String(id)); if (!f) throw new Error('no form ' + id);
  pnl.els.filter(e => 'data-f' in e.attrs).forEach(e => { e.value = vals[e.attrs['data-f']]; });
  f.querySelector = q => pnl.els.find(e => e.attrs['data-f'] === /data-f=(\w+)/.exec(q)[1]) || null;
  return f;
};
const count = s => (s.match(/data-rem-form="231"/g) || []).length;
const dayView = () => { show(Object.assign({}, RES, { from: '2026-12-01', to: '2026-12-01' }), 'day', '2026-12-01'); wireReminders(panel); wireDue(panel); };
"""


def test_a_cards_form_stays_the_cards_when_its_pop_up_opens_and_add_reads_its_own_form():
    r = _run(SETUP + FORMS + r"""
dayView(); panel.click('data-cal-edit', '231'); panel.click('data-cal-m', 'rem'); wireReminders(panel);
formOf(panel, 231, { fire_at: '2026-12-01T15:30', repeat: '', label: ' Made-up card note ' });
calPopOpen({ kind: 'task', id: 231, day: '2026-12-01' }, true);
out.forms = [count(html), count(popHost.innerHTML)];
panel.click('data-rem-add', '231'); out.card = [staged.get('231:r') && staged.get('231:r').fields, ui.remOpen];
staged.clear(); calPopClose(); dayView();
calPopOpen({ kind: 'task', id: 212, day: '2026-12-01' }, true); press('data-cal-rem', '212');
formOf(popHost.p, 212, { fire_at: '2026-12-02T08:00', repeat: 'daily', label: 'Made-up pop note' });
out.popForms = [html.includes('data-rem-form'), popHost.innerHTML.includes('data-rem-form="212"')];
press('data-rem-add', '212'); out.pop = staged.get('212:r') && staged.get('212:r').fields;
""", env=EN)
    assert r["forms"] == [1, 0]
    assert r["card"] == [{"fire_at": "2026-12-01T15:30", "label": "Made-up card note", "repeat": None}, None]
    assert r["popForms"] == [False, True]
    assert r["pop"] == {"fire_at": "2026-12-02T08:00", "label": "Made-up pop note", "repeat": "daily"}


def test_a_hover_pop_ups_close_leaves_the_cards_form_and_its_hold():
    r = _run(SETUP + FORMS + r"""
dayView(); panel.click('data-cal-edit', '231'); panel.click('data-cal-m', 'rem');
calPopOpen({ kind: 'task', id: 231, day: '2026-12-01' }, false); out.hover = [cal.pop.pinned, popHost.innerHTML.includes('data-rem-form')];
calPopClose(); out.after = [ui.remOpen, cal.formIn && cal.formIn.id, cal.formIn && cal.formIn.inPop];
render(); out.drawn = count(html);
calPopOpen({ kind: 'task', id: 212, day: '2026-12-01' }, false); calPopOpen({ kind: 'task', id: 231, day: '2026-12-01' }, false); calPopClose();
out.switched = ui.remOpen;
""", env=EN)
    assert r["hover"] == [False, False]
    assert r["after"] == [231, 231, False]
    assert r["drawn"] == 1 and r["switched"] == 231


def test_moving_the_span_shuts_a_cards_form_and_menu():
    r = _run(SETUP + FORMS + r"""
dayView(); panel.click('data-cal-edit', '231'); panel.click('data-cal-m', 'due'); panel.click('data-cal-edit', '212');
out.before = [ui.dueOpen, cal.cardMenu];
panel.click('data-cal-nav', 'next'); out.next = [ui.dueOpen, ui.dueHard, cal.cardMenu, cal.formIn];
dayView(); panel.click('data-cal-edit', '231'); panel.click('data-cal-m', 'rem'); panel.click('data-cal-zoom', 'month'); out.zoom = [ui.remOpen, cal.formIn];
dayView(); panel.click('data-cal-edit', '212'); panel.click('data-cal-pill', 'due'); out.pill = cal.cardMenu;
""", env=EN)
    assert r["before"] == [231, 212]
    assert r["next"] == [None, None, None, None]
    assert r["zoom"] == [None, None]
    assert r["pill"] is None


def test_a_gone_task_draws_no_form_under_its_card():
    r = _run(SETUP + FORMS + r"""
const G = Object.assign({}, FULL, { gone: true });
out.html = [calButtonsHtml(G, W, true, {}), calButtonsHtml(G, W, false, { due: true }), calButtonsHtml(G, W, false, { rem: true, day: '2026-12-01' }), calButtonsHtml(G, W, false, { menu: true })];
dayView(); panel.click('data-cal-edit', '231'); panel.click('data-cal-m', 'rem'); panel.click('data-cal-edit', '231'); panel.click('data-cal-m', 'drop');
out.drop = [acts.slice(), ui.remOpen, html.includes('data-rem-form')];
staged.clear(); acts.length = 0; dayView(); panel.click('data-cal-edit', '231'); panel.click('data-cal-m', 'due'); staged.set(231, { task_id: 231, op: 'done', fields: {} }); render();
out.stagedElsewhere = html.includes('data-due-form');
""", env=EN)
    for h in r["html"]:
        assert not any(a in h for a in ("data-plan-pick", "data-due-form", "data-rem-form", "data-cal-m=")), h
    assert r["drop"] == [[[231, "drop"]], None, False]
    assert r["stagedElsewhere"] is False


def test_a_keyed_menu_item_takes_the_focus_into_its_form_and_escape_closes_the_menu_first():
    r = _run(SETUP + r"""
let focused = null;
const mk0 = mkEl; mkEl = (t, a) => { const e = mk0(t, a); e.focus = () => { focused = e; }; return e; };
const esc1 = () => { const e = { key: 'Escape', prevented: false, preventDefault() { this.prevented = true; } }; popHost.fire('keydown', e); return e.prevented; };
openTask(212, '2026-12-01'); press('data-cal-edit', '212'); elOf('data-cal-m', 'due').onclick({ detail: 0 }); out.due = focused && focused.attrs['data-due-box'];
press('data-cal-edit', '212'); focused = null; elOf('data-cal-m', 'rem').onclick({ detail: 0 }); out.rem = focused && focused.attrs['data-f'];
press('data-cal-edit', '212'); focused = null; elOf('data-cal-m', 'top').onclick({ detail: 0 }); out.top = focused && focused.attrs['data-cal-edit'];
press('data-cal-edit', '212'); focused = null; elOf('data-cal-m', 'due').onclick({ detail: 1 }); out.mouse = focused;
press('data-cal-edit', '212'); focused = null;
out.first = [esc1(), cal.pop && cal.pop.menu, !!cal.pop, focused && focused.attrs['data-cal-edit']];
out.second = [esc1(), cal.pop, ui.dueOpen];
openTask(212, '2026-12-01'); press('data-cal-edit', '212'); out.keyFirst = [key('Escape'), cal.pop && cal.pop.menu, !!cal.pop]; key('Escape'); out.keySecond = cal.pop;
""", env=EN)
    assert r["due"] == "212" and r["rem"] == "fire_at" and r["top"] == "212" and r["mouse"] is None
    assert r["first"] == [True, False, True, "212"]
    assert r["second"] == [True, None, None]
    assert r["keyFirst"] == [True, False, True] and r["keySecond"] is None


def test_a_key_that_moves_the_view_shuts_a_cards_open_form():
    """The whole-stage review, 2026-11-29: the arrow keys, Home and 1 to 5 dropped the pop-up but left a Day card's open form set (`ui.dueOpen`,
    `cal.formIn`) with its card gone, so the page held its redraws until the tab was left. The key path now shuts it as the click path does."""
    key = _fn("calKey")
    assert key.index("calPopDrop();") < key.index("calCardShut();") < key.index("render();")
    shut = _fn("calCardShut")
    assert "calFormShut(f.id); cal.formIn = null;" in shut and "cal.cardMenu = null;" in shut
