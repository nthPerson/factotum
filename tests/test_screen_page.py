"""The page draws Today and Timeline from the server's lists (stage 0 of the assistant, Task 7): `views.screen_lists`, sent
as `lists` with GET /api/tasks and asked again from GET /api/lists after every tray acknowledgement. The page's functions
(`listsGroups`, `todayGroups`, `timelineGroups`, `todayEmptyHtml`, `linkBarHtml`, `listsAsk`, `openNow`, `takeData`,
`jumpTo`) are cut out of factotum/web/app.js and run in node: once against stubs (what each does with an answer, a staged
close, an older answer, a word typed), and once with the page's real overlay (`view`, `overlayRel`) over the fixture
worlds, compared with the page's own grouping frozen at db5dfbc (tests/js/screen_db5dfbc.js). The only differences
allowed are S1 and S2 (tests/test_screen_parity.py says them), with the tray empty and with the world's tray laid over
once the lists for that revision have arrived; before they arrive a staged change keeps its row where it was (S3)."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from factotum import api, definitions
from screen_helpers import cut, page_input, run_old, world, world_client, world_zone  # noqa: F401  (pytest fixtures)
from test_screen_parity import LVS, OLD_BODY, S1, URGENT, _ids, _old_groups, _under, edge_client  # noqa: F401  (a fixture)

JS = (Path(api.__file__).parent / "web" / "app.js").read_text(encoding="utf-8")
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="node is not installed")

TODAY_KEYS = [g["key"] for g in definitions.GROUPS if g["tab"] == "today"]
TIMELINE_KEYS = [g["key"] for g in definitions.GROUPS if g["tab"] == "timeline"]
TITLES = {g["key"]: g["title"] for g in definitions.GROUPS}

# What the stub harness cuts out of the page, in the page's order (each must exist once).
UNIT = ("under", "LISTS_NONE", "openNow", "listsReq", "takeData", "listsAsk", "listsGroups", "todayGroups", "todayEmptyHtml",
        "timelineGroups", "linkBarHtml")


def _in_order(names):
    return "\n".join(p for _, p in sorted((JS.index(cut(JS, n)), cut(JS, n)) for n in names))


def lists(rev=5, today=None, timeline=None, later=None, ready=None, ready_lists=None):
    """A `lists` answer: `today` / `timeline` map a group key to its ids (a key ending in "^" lists the ids drawn under the
    row above); every group is there, empty or not, for both filters; `ready_lists` gives the Ready-now groups (else the
    same as All)."""
    def groups(keys, spec):
        out = []
        for k in keys:
            ids = list((spec or {}).get(k, []))
            out.append({"key": k, "title": TITLES[k], "cls": "", "ids": ids, "under": list((spec or {}).get(k + "^", [])), "pulled": {}})
        return out
    rl = ready_lists or {}
    return {"day": "2026-11-22", "rev": rev,
            "today": {"all": groups(TODAY_KEYS, today), "ready": groups(TODAY_KEYS, rl.get("today", today)),
                      "later_only": {"all": list((later or {}).get("all", [])), "ready": list((later or {}).get("ready", []))}},
            "timeline": {"all": groups(TIMELINE_KEYS, timeline), "ready": groups(TIMELINE_KEYS, rl.get("timeline", timeline))},
            "top": [], "ready": list(ready or []), "open": 0}


def tasks(*ids):
    return [{"id": i, "name": f"Task {i}", "status": "open", "due": None, "created_at": "2026-11-20T08:00:00+00:00"} for i in ids]


def _unit(data, scenario, extra=""):
    """The stub harness: `data` as GET /api/tasks answered; `overlay[id]` is what the page's tray lays over a task (its
    view()); `lv` the link filter shown; GET /api/lists answers through `asked` (resolve with `answerAt(i, v)`)."""
    script = f"""
let data = {json.dumps(data)};
let lv = 'all', typing = false, linkView = 'all';
const ui = {{ tab: 'today', page: null }};
const tray = {{ rev: 0 }};
const overlay = {{}};
const view = t => overlay[t.id] ? Object.assign({{}}, t, overlay[t.id]) : t;
const byId = id => data.tasks.find(t => t.id === id);
const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({{ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }}[c]));
const effectiveLinkView = () => lv, hasLinks = () => true, linkedGroups = () => [];
const openOnes = () => data.tasks.map(view).filter(t => t.status === 'open');
const renders = [], presses = [], warns = [], asked = [];
const render = () => {{ renders.push(groupsNow()); }};
const afterPress = (k, f) => {{ presses.push(k); f(); }};
const typingNow = () => typing;
console.warn = (...a) => {{ warns.push(a.join(' ')); }};
const api = path => new Promise((ok, no) => {{ asked.push({{ path, ok, no }}); }});
const answerAt = async (i, v) => {{ asked[i].ok(v); await tick(); }};
const failAt = async (i, status) => {{ asked[i].no(Object.assign(new Error(String(status)), {{ status }})); await tick(); }};
const tick = () => new Promise(r => setTimeout(r, 0));
const ids = gs => gs.map(g => [g.key, g.rows.map(x => x.under ? x.id + '^' : x.id)]);
const groupsNow = () => ({{ today: ids(todayGroups().groups), timeline: ids(timelineGroups()) }});
{extra}
{_in_order(UNIT)}
(async () => {{
{scenario}
}})().catch(e => {{ console.error(e && e.stack || e); process.exit(1); }});
"""
    out = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])


def _rows(gs, key):
    return dict(gs)[key]


def test_groups_come_from_the_servers_lists_in_its_order():
    # The page holds 3, 5, 9 in its own order (GET /api/tasks'); the server orders 5, 3, 9 and names 77, which the page does
    # not hold. 9 is drawn under 3; 4 under 77, which is not drawn, so 4 is drawn flat.
    data = {"tasks": tasks(3, 5, 9, 4), "lists": lists(today={"today:today": [5, 3, 9, 77, 4], "today:today^": [9, 4]},
                                                        timeline={"timeline:backlog": [9, 5, 3, 4]})}
    r = _unit(data, "console.log(JSON.stringify(groupsNow()));")
    assert [k for k, _ in r["today"]] == TODAY_KEYS and [k for k, _ in r["timeline"]] == TIMELINE_KEYS
    assert _rows(r["today"], "today:today") == [5, 3, "9^", 4]
    assert _rows(r["timeline"], "timeline:backlog") == [9, 5, 3, 4]
    assert _rows(r["today"], "today:overdue") == []


def test_a_group_carries_the_servers_title_and_class_and_recent_its_chip():
    data = {"tasks": tasks(3), "lists": lists(timeline={"timeline:recent": [3], "timeline:slipped": [3]})}
    data["lists"]["timeline"]["all"][0]["cls"] = "crit"
    r = _unit(data, """const t = timelineGroups();
console.log(JSON.stringify(t.map(g => [g.key, g.title, g.cls || '', g.tag ? g.tag(data.tasks[0]) : null])));""")
    assert r[0] == ["timeline:overdue", "Overdue", "crit", None]
    assert r[1] == ["timeline:slipped", "Soft dates passed", "", None]
    assert r[-1][0] == "timeline:recent" and r[-1][3].startswith('<span class="chip" title="Created 2026-11-20T08:00:00+00:00">added ')


def test_a_row_closed_in_the_tray_leaves_at_once():
    data = {"tasks": tasks(5, 3, 9), "lists": lists(today={"today:today": [5, 3, 9]}, timeline={"timeline:today": [5, 3, 9]})}
    r = _unit(data, """overlay[3] = { status: 'done' }; overlay[9] = { status: 'dropped' }; overlay[5] = { due: '2026-12-01' };
console.log(JSON.stringify(Object.assign(groupsNow(), { open: [3, 5, 9, 404].map(openNow) })));""")
    assert _rows(r["today"], "today:today") == [5] and _rows(r["timeline"], "timeline:today") == [5]
    assert r["open"] == [False, True, False, False]


def test_a_staged_date_moves_its_row_one_answer_later():
    """S3: the chip changes at once (the row is the page's view()), the group when the lists for the new revision arrive."""
    data = {"tasks": tasks(5, 3, 9), "lists": lists(rev=7, today={"today:today": [5], "today:week": [3, 9]})}
    after = lists(rev=8, today={"today:today": [5], "today:tomorrow": [9], "today:week": [3]})
    r = _unit(data, f"""overlay[9] = {{ due: '2026-11-23' }};
const before = groupsNow(), chip = todayGroups().groups.find(g => g.key === 'today:week').rows.find(x => x.id === 9).due;
listsAsk(); await tick();
const waiting = groupsNow();
await answerAt(0, {json.dumps(after)});
console.log(JSON.stringify({{ before, chip, waiting, after: groupsNow(), renders, presses, path: asked[0].path }}));""")
    assert _rows(r["before"]["today"], "today:week") == [3, 9] and r["chip"] == "2026-11-23"
    assert r["waiting"] == r["before"]                                 # between the tap and the answer nothing moves or empties
    assert _rows(r["after"]["today"], "today:tomorrow") == [9] and _rows(r["after"]["today"], "today:week") == [3]
    assert r["path"] == "/api/lists" and r["presses"] == ["lists"]
    assert len(r["renders"]) == 1 and _rows(r["renders"][0]["today"], "today:tomorrow") == [9]


def test_an_older_lists_answer_is_dropped():
    data = {"tasks": tasks(5, 3), "lists": lists(rev=7, today={"today:today": [5, 3]})}
    old = lists(rev=6, today={"today:week": [5, 3]})
    same = lists(rev=7, today={"today:tomorrow": [3, 5]})
    r = _unit(data, f"""listsAsk(); await answerAt(0, {json.dumps(old)});
const kept = {{ g: groupsNow(), rev: data.lists.rev, renders: renders.length }};
listsAsk(); await answerAt(1, {json.dumps(same)});
console.log(JSON.stringify({{ kept, now: groupsNow(), renders: renders.length }}));""")
    assert r["kept"]["rev"] == 7 and r["kept"]["renders"] == 0 and _rows(r["kept"]["g"]["today"], "today:today") == [5, 3]
    assert _rows(r["now"]["today"], "today:tomorrow") == [3, 5] and r["renders"] == 1      # an answer of the same revision is newer


def test_one_ask_in_flight_and_once_more_after_it():
    data = {"tasks": tasks(5), "lists": lists(rev=1, today={"today:today": [5]})}
    r = _unit(data, f"""listsAsk(); listsAsk(); listsAsk(); await tick();
const during = asked.length;
await answerAt(0, {json.dumps(lists(rev=2, today={"today:week": [5]}))});
const second = asked.length;
await answerAt(1, {json.dumps(lists(rev=3, today={"today:tomorrow": [5]}))});
console.log(JSON.stringify({{ during, second, total: asked.length, now: groupsNow() }}));""")
    assert r == {"during": 1, "second": 2, "total": 2,
                 "now": r["now"]} and _rows(r["now"]["today"], "today:tomorrow") == [5]


def test_an_answer_while_something_is_typed_draws_nothing_until_the_next_render():
    data = {"tasks": tasks(5), "lists": lists(rev=1, today={"today:today": [5]})}
    r = _unit(data, f"""typing = true; listsAsk(); await answerAt(0, {json.dumps(lists(rev=2, today={"today:week": [5]}))});
console.log(JSON.stringify({{ renders: renders.length, presses, now: groupsNow() }}));""")
    assert r["renders"] == 0 and r["presses"] == [] and _rows(r["now"]["today"], "today:week") == [5]


def test_an_answer_off_today_and_timeline_draws_nothing():
    data = {"tasks": tasks(5), "lists": lists(rev=1, today={"today:today": [5]})}
    for tab, page in (("review", "null"), ("projects", "null"), ("today", "5")):
        r = _unit(data, f"""ui.tab = '{tab}'; ui.page = {page}; listsAsk(); await answerAt(0, {json.dumps(lists(rev=2, today={"today:week": [5]}))});
console.log(JSON.stringify({{ renders: renders.length, rev: data.lists.rev }}));""")
        assert r == {"renders": 0, "rev": 2}, tab


def test_the_ready_now_filter_draws_the_ready_lists():
    data = {"tasks": tasks(5, 6, 7), "lists": lists(today={"today:today": [5, 6]}, timeline={"timeline:today": [5, 6], "timeline:backlog": [7]},
                                                     ready_lists={"today": {"today:today": [6]}, "timeline": {"timeline:backlog": [7]}})}
    r = _unit(data, """const all = groupsNow(); lv = 'ready'; const ready = groupsNow();
const explicit = { all: ids(todayGroups('all').groups), ready: ids(todayGroups('ready').groups) };
lv = 'linked'; const linked = groupsNow();
console.log(JSON.stringify({ all, ready, explicit, linked }));""")
    assert _rows(r["all"]["today"], "today:today") == [5, 6] and _rows(r["ready"]["today"], "today:today") == [6]
    assert _rows(r["ready"]["timeline"], "timeline:today") == [] and _rows(r["ready"]["timeline"], "timeline:backlog") == [7]
    assert _rows(r["explicit"]["all"], "today:today") == [5, 6] and _rows(r["explicit"]["ready"], "today:today") == [6]
    assert r["linked"] == r["all"]                     # Linked draws linkedGroups; anything asking these groups then reads All


def test_no_rows_draws_the_empty_sentence_with_the_later_count():
    data = {"tasks": tasks(4, 6, 8), "lists": lists(timeline={"timeline:backlog": [4, 6, 8]}, later={"all": [4, 6], "ready": [6]})}
    r = _unit(data, """const a = todayEmptyHtml(); overlay[6] = { status: 'done' }; const b = todayEmptyHtml(); overlay[4] = { status: 'done' };
const c = todayEmptyHtml(); delete overlay[6]; delete overlay[4]; lv = 'ready'; const d = todayEmptyHtml();
console.log(JSON.stringify({ a, b, c, d }));""")
    assert "except 2 tasks you set for later" in r["a"]
    assert "except one task you set for later" in r["b"]                       # a staged close leaves the count at once
    assert r["c"] == '<div class="empty">Nothing is due today or this week. Every open task is on Timeline.</div>'
    assert "except one task you set for later" in r["d"]                       # under Ready now, its own Later list


def test_the_empty_sentence_under_ready_now_names_the_tasks_it_hides():
    data = {"tasks": tasks(4, 6), "lists": lists(today={"today:week": [4, 6]}, ready_lists={"today": {}}, later={"all": [9], "ready": [9]})}
    r = _unit(data, "lv = 'ready'; console.log(JSON.stringify(todayEmptyHtml()));")
    assert "Nothing here is ready now: all 2 tasks due today or this week wait on another task." in r


def test_the_link_bars_ready_count_is_the_servers_less_what_the_tray_closes():
    data = {"tasks": tasks(4, 6, 8), "lists": lists(ready=[4, 6, 8, 77])}
    r = _unit(data, "overlay[6] = { status: 'done' }; linkView = 'ready'; console.log(JSON.stringify(linkBarHtml()));")
    assert re.search(r'data-linkview="ready" aria-selected="true">Ready now<span class="n">2</span>', r)
    assert re.search(r'data-linkview="all" aria-selected="false">All<span class="n">2</span>', r)


def test_without_lists_the_page_asks_and_draws_every_open_row_plain():
    """A server older than the page (a rollback) sends no lists and has no /api/lists: every open row is drawn in one plain
    group, in GET /api/tasks' order, and a console note says why; when an answer comes, the groups are the server's."""
    data = {"tasks": tasks(9, 3, 5)}
    r = _unit(data, f"""overlay[5] = {{ status: 'done' }};
takeData(data); await tick();
const plain = groupsNow(), asks = asked.length, empty = todayEmptyHtml();
await failAt(0, 404);
const failed = {{ g: groupsNow(), warns: warns.slice() }};
listsAsk(); await failAt(1, 404);
listsAsk(); await answerAt(2, {json.dumps(lists(rev=0, today={"today:week": [3, 9]}))});
console.log(JSON.stringify({{ plain, asks, empty, failed, warns, after: groupsNow() }}));""")
    assert r["asks"] == 1
    assert r["plain"]["today"] == [["today:open", [9, 3]]] and r["plain"]["timeline"] == [["timeline:open", [9, 3]]]
    assert r["failed"]["g"] == r["plain"] and len(r["failed"]["warns"]) == 1 and len(r["warns"]) == 1    # one note, not one per ask
    assert _rows(r["after"]["today"], "today:week") == [3, 9]


def test_a_load_keeps_newer_lists_and_asks_again():
    """GET /api/tasks answered after the lists of a later tray revision arrived: those stay drawn (a staged row does not jump
    back), and the server is asked again so the load's new rows are placed. Lists older than the tray are asked again too."""
    held = lists(rev=8, today={"today:tomorrow": [9]})
    r = _unit({"tasks": tasks(9), "lists": held}, f"""tray.rev = 8;
takeData({{ tasks: data.tasks, lists: {json.dumps(lists(rev=7, today={"today:week": [9]}))} }});
const kept = {{ rev: data.lists.rev, asks: asked.length, g: groupsNow() }};
await answerAt(0, {json.dumps(held)});
takeData({{ tasks: data.tasks, lists: {json.dumps(lists(rev=8, today={"today:today": [9]}))} }});
const same = {{ rev: data.lists.rev, asks: asked.length }};
tray.rev = 9; takeData({{ tasks: data.tasks, lists: {json.dumps(lists(rev=8, today={"today:today": [9]}))} }}); await tick();
console.log(JSON.stringify({{ kept, same, asks: asked.length }}));""")
    assert r["kept"]["rev"] == 8 and r["kept"]["asks"] == 1 and _rows(r["kept"]["g"]["today"], "today:tomorrow") == [9]
    assert r["same"] == {"rev": 8, "asks": 1}
    assert r["asks"] == 2


def test_the_page_groups_nothing_itself():
    assert all(s not in JS for s in ("function arrangeToday(", "function nestWaiting(", "const readyRow", "const dueDays", "dueDays(x) < 0"))
    assert "const RECENT_CAP" not in JS


def test_load_and_the_refresh_take_their_data_through_take_data():
    assert JS.count("data = await api('/api/tasks?status=open')") == 0
    assert JS.count("takeData(await api('/api/tasks?status=open'))") == 2


# --- the tray's acknowledgement asks for the lists ----------------------------------------------------------------

def _fn(name):
    m = re.search(rf"\n  (async )?function {name}\(", JS)
    assert m, name
    i = m.start() + 1
    ends = [x for x in (JS.find("\n  function ", i + 1), JS.find("\n  async function ", i + 1), JS.find("\n  window.", i + 1)) if x > 0]
    return JS[i:min(ends)]


def test_lists_are_asked_after_each_tray_acknowledgement():
    state = re.search(r"\n  const tray = \{.*?\};\n", JS).group(0)
    block = JS[JS.index("  const TRAY_FIELDS"):JS.index("  function syncTray()")]
    script = f"""
let staged = new Map();
{state}
const localStorage = {{ getItem: () => null, setItem: () => {{}} }};
const afterPress = (k, f) => f(), render = () => {{}}, renderTray = () => {{}}, bottomRule = () => {{}}, placePageBar = () => {{}};
const placeReviewBar = () => {{}}, typingNow = () => false, trayBar = () => {{}};
let asks = 0; const listsAsk = () => {{ asks += 1; }};
{block}
{_fn("trayAnswer")}
{_fn("trayRedraw")}
tray.booted = true;
const e = {{ task_id: 9, op: 'set', fields: {{ due: '2026-11-23' }}, label: 'due' }};
const out = [];
trayAnswer({{ rev: 1, entries: [['9:due', e, {{}}]] }}, null); out.push(asks);
trayAnswer({{ rev: 1, entries: [['9:due', e, {{}}]] }}, null); out.push(asks);
trayAnswer({{ rev: 2, entries: [] }}, null, {{ quiet: true }}); out.push(asks);
trayAnswer({{ rev: 1, entries: [] }}, null); out.push(asks);
trayAnswer({{ rev: 3, same: true }}, null); out.push(asks);
console.log(JSON.stringify(out));
"""
    out = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    # a new revision asks once, quiet or not; the same revision, an older one and an unchanged answer do not
    assert json.loads(out.stdout.strip().splitlines()[-1]) == [1, 1, 2, 2, 2]
    body = _fn("trayAnswer")
    assert body.index("trayCache();") < body.index("listsAsk()") < body.index("trayRedraw(was, wasMeta)")


# --- jumpTo still finds a row in a folded or filtered group -------------------------------------------------------

def _jump(data, scenario):
    names = ("under", "LISTS_NONE", "openNow", "listsGroups", "todayGroups", "timelineGroups")
    script = f"""
let data = {json.dumps(data)};
let linkView = 'all';
const ui = {{ tab: 'today', page: null, focus: null, open: new Set() }};
const view = t => t, byId = id => data.tasks.find(t => t.id === id);
const esc = s => String(s), hasLinks = () => true, effectiveLinkView = () => hasLinks() ? linkView : 'all', linkedGroups = () => [];
const folds = {{}}; const folded = (k, d) => (k in folds ? folds[k] : !!d), setFold = (k, s) => {{ folds[k] = s; }};
const log = []; const render = () => log.push('render'), openPage = id => log.push('page ' + id), openTask = id => log.push('task ' + id);
const setAddress = p => log.push('address ' + p), addressOf = t => '/' + t, toast = m => log.push('toast');
const projectGroups = () => [], PHONE = () => false, setLinkView = v => {{ linkView = v; log.push('view ' + v); }};
const window = {{ matchMedia: () => ({{ matches: true }}) }};
const document = {{ querySelector: () => null }};
{_in_order(names)}
{_fn("groupsOf")}
{_fn("findRow")}
{_fn("jumpTo")}
{scenario}
"""
    out = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])


def test_jump_to_unfolds_the_group_that_holds_the_row():
    data = {"tasks": tasks(5, 6), "lists": lists(today={"today:week": [5]}, timeline={"timeline:backlog": [6]})}
    r = _jump(data, """folds['today:week'] = true; folds['timeline:backlog'] = true;
const a = jumpTo(5); const fa = Object.assign({}, folds), tab = ui.tab;
const b = jumpTo(6);
console.log(JSON.stringify({ a, fa, tab, b, folds, now: ui.tab, log }));""")
    assert r["a"] == "row" and r["fa"]["today:week"] is False and r["tab"] == "today"
    assert r["b"] == "row" and r["folds"]["timeline:backlog"] is False and r["now"] == "timeline"


def test_jump_to_clears_the_ready_filter_and_opens_the_page_when_no_list_holds_the_task():
    data = {"tasks": tasks(5, 6), "lists": lists(today={"today:week": [5]}, timeline={"timeline:backlog": [5]},
                                                 ready_lists={"today": {}, "timeline": {}})}
    r = _jump(data, """linkView = 'ready';
const a = jumpTo(5), lv = linkView;
const b = jumpTo(6);
console.log(JSON.stringify({ a, lv, b, log }));""")
    assert r["a"] == "row" and r["lv"] == "all" and "view all" in r["log"]
    assert r["b"] == "page" and "page 6" in r["log"]


# --- the page's real overlay over the fixture worlds, against the page frozen at db5dfbc ---------------------------

REAL = ("TODAY", "esc", "byId", "BESIDE", "view", "openOnes", "fmtDue", "startOfDay", "daysTo", "suggestionStaged", "nameOf",
        "isOpenTask", "REL_OPS", "emptyRel", "overlayRel", "isWaiting", "hasLinks", "effectiveLinkView", "under", "group",
        "LISTS_NONE", "openNow", "listsGroups", "todayGroups", "timelineGroups", "EDIT_FIELDS", "editKey")

# For each link view: what the page draws on Today and Timeline, each group's rows as [id, under] read back from the markup
# group() makes (a row is <r id u>), with its title and class; and the chip every staged row shows (its due as view() has it).
NEW_BODY = f"""
const LVS = {json.dumps(LVS)}, out = {{lv: {{}}, due: {{}}}};
const drawn = gs => gs.map(g => ({{key: g.key, title: g.title, cls: g.cls || '',
  rows: [...group(g).matchAll(/<r (\\d+)( u)?>/g)].map(m => [+m[1], !!m[2]])}}));
for (const lv of LVS) {{
  linkView = lv;
  out.lv[lv] = {{today: drawn(todayGroups().groups), timeline: drawn(timelineGroups())}};
}}
linkView = 'all';
for (const t of data.tasks) out.due[t.id] = view(t).due || null;
console.log(JSON.stringify(out));
"""


def run_new(data, entries, body=NEW_BODY):
    """The page as it is now, its real overlay and its lists functions, over `data` and the tray's `entries`."""
    pairs = [[int(k) if re.fullmatch(r"\d+", str(k)) else str(k), e] for k, e, *_ in entries]
    script = (f"let data = {json.dumps(data)};\nlet staged = new Map({json.dumps(pairs)});\nlet linkView = 'all';\n"
              "const ui = { tab: 'today', page: null, open: new Set(), sel: new Set() };\n"
              "const folded = () => false, row = (x, chip) => `<r ${x.id}${x.under ? ' u' : ''}>`;\n"
              + _in_order(REAL) + "\n" + body + "\n")
    out = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=30, env={"PATH": "", "TZ": world_zone()})
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])


def _drawn_equals_lists(new, data):
    """The page draws exactly the lists' rows, in their order, with their nesting (empty groups draw nothing)."""
    for lv in LVS:
        drawn = {g["key"]: g for g in new["lv"][lv]["today"] + new["lv"][lv]["timeline"]}
        for g in data["lists"]["today"][lv] + data["lists"]["timeline"][lv]:
            assert [i for i, _ in drawn[g["key"]]["rows"]] == g["ids"], (lv, g["key"])
            assert {i for i, u in drawn[g["key"]]["rows"] if u} == set(g["under"]), (lv, g["key"])
            assert drawn[g["key"]]["title"] == g["title"] and drawn[g["key"]]["cls"] == g["cls"], (lv, g["key"])


def _page_parity(new, old, data, s2):
    """What the page draws against what the frozen page drew: S1 and S2 and nothing else."""
    hard = lambda i: bool(old["rows"][str(i)]["hard"])                       # noqa: E731
    for lv in LVS:
        og = _old_groups(old, lv)
        ng = {g["key"]: g for g in new["lv"][lv]["today"] + new["lv"][lv]["timeline"]}
        assert set(ng) - set(S1) == set(og) - set(S1) and "timeline:slipped" in ng, lv
        for k in og:
            if k in S1:
                continue
            assert ng[k]["title"] == og[k]["title"] and ng[k]["cls"] == og[k]["cls"], (lv, k)
            if s2 and k in URGENT:
                assert sorted(i for i, _ in ng[k]["rows"]) == sorted(_ids(og[k])), (lv, k)
                assert {i for i, u in ng[k]["rows"] if u} == _under(og[k]), (lv, k)
            else:
                assert ng[k]["rows"] == og[k]["rows"], (lv, k)
        firm = [i for i in _ids(og["timeline:overdue"]) if hard(i)]
        soft = [i for i in _ids(og["timeline:overdue"]) if not hard(i)]
        got = [i for i, _ in ng["timeline:overdue"]["rows"]]
        assert (sorted(got) == sorted(firm)) if s2 else (got == firm), lv
        assert sorted(i for i, _ in ng["timeline:slipped"]["rows"]) == sorted(soft), lv
        assert ng["timeline:slipped"]["title"] == "Soft dates passed" and ng["timeline:slipped"]["cls"] == "", lv


def _empty_tray(client):
    keys = [e[0] for e in client.get("/api/tray").json()["entries"]]
    r = client.post("/api/tray/ops", json={"ops": [{"del": k} for k in keys], "device": "test"})
    assert r.status_code == 200 and r.json()["entries"] == []


@pytest.mark.parametrize("s2", [False, True])
@pytest.mark.parametrize("tray_state", ["empty", "laid over"])
def test_the_page_draws_what_the_old_page_drew_but_s1_and_s2(world_client, monkeypatch, s2, tray_state):
    client, w = world_client
    if not s2:
        monkeypatch.setattr(definitions, "URGENT_ORDER", "due")
    if tray_state == "empty":
        _empty_tray(client)
    data, entries = page_input(client)
    assert bool(entries) == (tray_state == "laid over")
    new, old = run_new(data, entries), run_old(data, entries, OLD_BODY)
    _drawn_equals_lists(new, data)
    _page_parity(new, old, data, s2)
    drawn = {i for g in new["lv"]["all"]["today"] + new["lv"]["all"]["timeline"] for i, _ in g["rows"]}
    gone = {w[c] for c in ("staged_done", "staged_drop", "staged_merge")}
    assert (gone & drawn == set()) if tray_state == "laid over" else gone <= drawn


@pytest.mark.parametrize("s2", [False, True])
def test_the_page_draws_the_edge_world_as_the_old_page_but_s1_and_s2(edge_client, monkeypatch, s2):
    client, w = edge_client
    if not s2:
        monkeypatch.setattr(definitions, "URGENT_ORDER", "due")
    data, entries = page_input(client)
    new, old = run_new(data, entries), run_old(data, entries, OLD_BODY)
    _drawn_equals_lists(new, data)
    _page_parity(new, old, data, s2)


def test_before_the_lists_arrive_a_staged_row_stays_where_it_was_with_its_new_chip(world_client):
    """S3 on the world: the lists of the empty tray, then the world's tray staged on the page. Until the next lists arrive a
    staged close is gone and every other row is where the empty tray's lists put it, its chip already the staged one; once
    the lists of the tray's revision arrive the page draws them (the test above)."""
    client, w = world_client
    full, entries = page_input(client)
    _empty_tray(client)
    data, none = page_input(client)
    assert none == [] and data["lists"]["rev"] > full["lists"]["rev"]
    new = run_new(data, entries)
    gone = {w[c] for c in ("staged_done", "staged_drop", "staged_merge")}
    for lv in LVS:
        drawn = {g["key"]: g for g in new["lv"][lv]["today"] + new["lv"][lv]["timeline"]}
        for g in data["lists"]["today"][lv] + data["lists"]["timeline"][lv]:
            assert [i for i, _ in drawn[g["key"]]["rows"]] == [i for i in g["ids"] if i not in gone], (lv, g["key"])
    backlog = [i for i, _ in {g["key"]: g for g in new["lv"]["all"]["timeline"]}["timeline:backlog"]["rows"]]
    assert w["staged_date"] in backlog and new["due"][str(w["staged_date"])] is not None      # its chip shows the staged date
    today = {g["key"]: g for g in new["lv"]["all"]["today"]}
    assert w["staged_later"] in [i for i, _ in today["today:today"]["rows"]]                   # a staged Later leaves with the answer
    after = {g["key"]: g for g in run_new(full, entries)["lv"]["all"]["today"]}
    assert w["staged_later"] not in [i for i, _ in after["today:today"]["rows"]]
