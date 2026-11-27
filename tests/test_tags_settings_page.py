"""Task stats 1b, Task 6: the page's second part of tags. Settings -> Stats' tags section (the offers with the server's estimates before
the tap, a running request with Stop, the no-scheduler, off and rest states, suggestion cards with the accept box, re-tag, set-aside
tasks, Check tags), the two panels and the three tag splits on the Stats tab, and the counted signals on the opened task. The page's
functions are cut out of factotum/web/app.js by name and run in node on its stdin; the views they draw are the real routes' answers."""
import json
import re
import subprocess
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import stats_world as W
import tags_world as TW
from factotum import api, spoken, stats, stats_words
from test_aloud_page import JS, NODE, _fn
from test_stats_page import DRAW, _esc, _run as stats_run
from test_stats_surfaces import fixed_day  # noqa: F401  (fixture)
from test_tag_offers import OLD, offered
from test_tagging_run import mk

BAD = "<img src=x onerror=alert(1)> & \"q\""
FORBIDDEN = ("blocked", "dependency", "worked", "logged", "spent", "weekend", "day off", "working week", "percent")


def _const(name):
    m = re.search(rf"\n  (?:const|let) {name} = .*", JS)
    assert m, name
    return m.group(0)


CONSTS = ("TAG_WORD", "TAG_LISTS", "tagSame", "STATS_WORD", "TIME_WORD", "stv", "tgs")
FUNCS = ("tagsN", "tagsEst", "tagsSettingsHtml", "tagsCheckHtml", "tagsState", "tagsRead", "tagsDrawSoft", "tagsTyping", "tagsDraw", "tagsPoll", "tagsPost", "tagsChanged",
         "tagsSettingsClick", "tagsCheckOpen", "tagsCheckSave", "tagsSettingsInput", "statsFill", "statsDay", "statsSettingsHtml",
         "statsCanvasLine", "tagsHtml")

HARNESS = r"""
const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const ui = { tab: 'settings', page: null };
const draft = { tagName: '', tagDesc: '' };
const detailCache = new Map();
let settings = null, logData = {}, renders = 0;
const render = () => { renders++; };
const toasts = [], opened = [];
const toast = (...a) => { toasts.push(a); };
const openPage = id => { opened.push(id); };
const typingNow = () => false;
const setTimeout = () => 0;
let boxes = [];
const document = { getElementById: () => null, querySelectorAll: sel => boxes.filter(b => sel === `[data-tgc-pick="${b.dataset.tgcPick}"]`) };
const calls = [];
let answer = (path, body) => ({});
const api = async (path, opts) => { const body = opts && opts.body ? JSON.parse(opts.body) : null; calls.push([path, body, opts && opts.method || 'GET']); return answer(path, body); };
const settle = async () => { for (let i = 0; i < 10; i++) await new Promise(r => setImmediate(r)); };
const refuse = (status, detail) => { const e = new Error(String(status)); e.status = status; e.detail = detail; throw e; };
// a tap on an element drawn with data-tg="act" (and its data-tg-* attributes), as the document listener gets it
const tap = (act, more) => tagsSettingsClick({ target: { closest: sel => (sel === '[data-tg]' ? { disabled: false, dataset: Object.assign({ tg: act }, more || {}) } : null) }, preventDefault() {} });
const S = () => tagsSettingsHtml(settings.stats_tags, TAG_WORD, tagsState(settings.stats_tags));
// the full view held as GET /api/stats/tags gave it just now (so drawing reads nothing)
const full = v => { tgs.view = v; tgs.readAt = Date.now(); tgs.readErr = ''; };
"""


def _run(body, data=None):
    if NODE is None:
        pytest.skip("node is not installed")
    code = "\n".join(_const(c) for c in CONSTS) + "\n" + "\n".join(_fn(f) for f in FUNCS)
    script = (HARNESS + code + f"\nconst DATA = {json.dumps(data or {})};\n(async () => {{\nconst out = {{}};\n" + body
              + "\nrequire('fs').writeSync(1, JSON.stringify(out) + '\\n');\n})().then(() => process.exit(0), e => { console.error(e && e.stack || e); process.exit(1); });\n")
    got = subprocess.run([NODE, "-"], input=script, capture_output=True, text=True, timeout=30)
    assert got.returncode == 0, got.stderr[-3000:]
    return json.loads(got.stdout.strip().splitlines()[-1])


def _words(name):
    """A word table of the page as data (node evaluates its one line)."""
    got = subprocess.run([NODE, "-"], input=_const(name) + f"\nconsole.log(JSON.stringify({name}));\n", capture_output=True, text=True, timeout=30)
    assert got.returncode == 0, got.stderr
    return json.loads(got.stdout)


@pytest.fixture
def view(cfg, tmp_path):
    """The real full view (GET /api/stats/tags) on a scratch database: three untagged older tasks from two projects, one set aside,
    one offered suggestion whose name is hostile text; a scheduler stand-in so the view says one runs."""
    return _views(cfg, tmp_path)[0]


@pytest.fixture
def both(cfg, tmp_path):
    """The same world's full view and GET /api/settings' cheap part of it."""
    return _views(cfg, tmp_path)


def _views(cfg, tmp_path):
    app = api.create_app(cfg, db_path=str(tmp_path / "a.db"))
    client, conn = TestClient(app), app.state.conn
    mk(conn, 1, created_at=OLD, name="Book the room", project="Field Study")
    mk(conn, 2, created_at=OLD, name=BAD)
    mk(conn, 3, created_at=OLD)
    conn.execute("INSERT INTO tag_attempts (task_id, attempts, set_aside_at, last_error) VALUES (2, 2, '2026-11-01T10:00:00+00:00', 'shape')")
    conn.commit()
    offered(conn, name=BAD, refs=(1, 3))
    app.state.scheduler = SimpleNamespace(wake=lambda: None)
    v = client.get("/api/stats/tags").json()
    assert v["full"] is True and v["scheduler"] is True and v["earlier"]["tasks"] >= 1 and v["suggestions"] and v["aside"]
    cheap = client.get("/api/settings").json()["stats_tags"]
    assert cheap["full"] is False and "earlier" not in cheap and cheap["suggestions_offered"] == 1 and cheap["aside_count"] == 1
    return v, cheap


def test_the_section_in_each_state(view):
    req = {"kind": "backfill", "mixed": False, "list": None, "limit": None, "asked": "2026-11-27T10:08:34", "done": 0, "tagged": 0, "aside": 0,
           "left": 40, "runs_left": 12, "hours_left": 2.0, "resting": True}
    r = _run(r"""
settings = { stats_tags: DATA.v }; full(DATA.v);
out.ready = S();
out.noSched = tagsSettingsHtml(Object.assign({}, DATA.v, { scheduler: false }), TAG_WORD, {});
out.off = tagsSettingsHtml(Object.assign({}, DATA.v, { enabled: false }), TAG_WORD, {});
out.running = tagsSettingsHtml(Object.assign({}, DATA.v, { request: DATA.req, rest: { why: 'failures', n: 3, line: 'Tagging rests until tomorrow: 3 runs failed today.' } }), TAG_WORD, {});
out.none = tagsSettingsHtml(null, TAG_WORD, {});
out.sparse = tagsSettingsHtml({ scheduler: true }, TAG_WORD, {});
out.est = tagsEst({ runs: 20, usd: [0.42, 0.63], hours: 3.3 }, TAG_WORD) + ' | ' + tagsEst({ runs: 1, usd: [0.02, 0.03], hours: 0.2 }, TAG_WORD);
out.whole = statsSettingsHtml({ effective: { 'claude.tagging.enabled': true }, stats_tags: DATA.v }, TIME_WORD);
out.wholeOne = statsSettingsHtml({ effective: {}, stats_tags: Object.assign({}, DATA.v, { day_usd: 1.5, day_failures: 1 }) }, TIME_WORD);
const month = { origins: 65, usd: [1.95, 2.6] };
full(Object.assign({}, DATA.v, { month }));
out.wholeMonth = statsSettingsHtml({ effective: {}, stats_tags: DATA.v }, TIME_WORD);
tgs.view = null; tgs.readErr = 'not yet';
out.wholeCheap = statsSettingsHtml({ effective: {}, stats_tags: Object.assign({}, DATA.v, { full: false, month }) }, TIME_WORD);
out.wholeNone = statsSettingsHtml({ effective: {}, stats_tags: null }, TIME_WORD);
""", {"v": view, "req": req})
    # the switch's sentence: a run's cents (T1 measured, 2026-11-27) and the day's two bounds from the server's view (fix pass F2 / P4);
    # the month at his own last 30 days' rate from the FULL view only, never a literal (the fix pass's follow-up)
    assert (view["day_usd"], view["day_failures"], view["run_cents"]) == (0.5, 3, [3, 6]) and view["month"] == {"origins": 0, "usd": [0, 0]}
    run = "About 3 to 6 cents a run at API prices, one run for each recording, mail thread, course or task you add."
    rest = " At most 50 cents a day; three failed runs rest it until tomorrow. Nothing older is tagged until you tap below."
    assert run + rest in r["whole"] and "a month at" not in r["whole"]                              # 0 origins: no month clause
    assert run + " About $1.95 to $2.60 a month at your last 30 days' rate (65 runs)." + rest in r["wholeMonth"]
    assert run + rest in r["wholeCheap"] and "a month at" not in r["wholeCheap"]                    # before the full view: none
    assert "At most $1.50 a day; one failed run rests it until tomorrow." in r["wholeOne"]
    assert "the Log. Nothing older is tagged until you tap below." in r["wholeNone"] and "cents" not in r["wholeNone"]
    h, v = r["ready"], view
    one, mixed = v["earlier"]["one_origin"], v["earlier"]["mixed"]
    usd = lambda x: f"{x:.2f}"  # noqa: E731
    est = lambda e: (f"About {e['runs']} runs" if e["runs"] != 1 else "About 1 run") + f", ${usd(e['usd'][0])} to ${usd(e['usd'][1])}, about {e['hours']} hours under the hourly cap."  # noqa: E731
    # the offers, each with the server's estimate before the tap, in the design's words
    n = v["earlier"]["tasks"]
    assert ("Tag your 1 earlier task" if n == 1 else f"Tag your {n} earlier tasks") in h
    assert "One recording, thread or course at a time" in h and "Mixed, twenty at a time, by project" in h
    assert est(one) in h and est(mixed) in h
    assert ("Mixed is cheaper. A planted instruction in one task's text could then steer the tags of the other tasks in its run, whoever they "
            "came from. Signals read by the model stay off your public page until you have checked a sample either way.") in h.replace("&#39;", "'")
    assert 'data-tg-way="backfill" value="one" checked' in h and 'data-tg-way="backfill" value="mixed">' in h
    assert '<button class="btn small" data-tg="backfill">Start</button>' in h
    if v["seed"]["finished"]:
        assert f"Suggest skills from your finished tasks, about ${usd(v['seed']['usd'][0])} to ${usd(v['seed']['usd'][1])}" in h
    assert "This instance runs no scheduler" not in h and "data-tg-request" not in h
    assert r["est"] == "About 20 runs, $0.42 to $0.63, about 3.3 hours under the hourly cap. | About 1 run, $0.02 to $0.03, about 0.2 hours under the hourly cap."
    # no scheduler: said, and every Start is offered disabled
    ns = r["noSched"]
    assert "This instance runs no scheduler, so nothing here can start a run." in ns and 'data-tg="backfill" disabled' in ns
    # off: what he asks for still runs (the server as built)
    assert "Tag new tasks is off, so new tasks wait untagged; what you ask for here still runs." in r["off"] and 'data-tg="backfill">' in r["off"]
    # a request running: what is left, that it goes on by itself, Stop; the rest in the server's own sentence; no second offer
    run = r["running"]
    assert "Tagging your earlier tasks: 40 to go." in run and "It goes on by itself: about 12 runs, about 2 hours under the hourly cap." in run
    assert "Tagging rests until tomorrow: 3 runs failed today." in run and 'data-tg="stop">Stop</button>' in run
    assert 'data-tg="backfill"' not in run and 'data-tg="seed"' not in run and 'data-tg="retag"' not in run
    # nothing without a view; a view missing keys draws nothing and throws nothing
    assert r["none"] == "" and r["sparse"] == ""
    # placed after the switch, before the Canvas read
    wh = r["whole"]
    assert wh.index('data-key="claude.tagging.enabled"') < wh.index('id="tg-set"') < wh.index("st-canvas-days")
    # set-aside rows: the task's number and its name as text, Try again
    assert 'data-tg="open" data-tg-id="2">Task-2</a> ' + _esc(BAD) in h and 'data-tg="aside" data-tg-id="2">Try again</button>' in h
    assert "Set aside after two failed runs" in h and "<img" not in h


def test_settings_reads_the_full_view_and_draws_the_cheap_part_until_then(both):
    full, cheap = both
    stopped = "Stopped: its runs came to more than twice the estimate. Tap again to go on."
    r = _run(r"""
settings = { stats_tags: DATA.cheap };
let release; answer = p => new Promise(res => { release = () => res(DATA.full); });
out.before = S(); await settle();
out.asked = calls.map(c => c[0]); out.reading = tgs.reading;
release(); await settle();
out.renders = renders; out.after = S(); out.asked2 = calls.length;
// a failed read: one line and Try again, never an empty section
tgs.view = null; tgs.readAt = 0; calls.length = 0;
answer = () => refuse(500, undefined);
S(); await settle();
out.failed = S(); out.failedCalls = calls.length;
answer = () => DATA.full; calls.length = 0;
tap('reread'); await settle();
out.again = S(); out.againCalls = calls.map(c => c[0]);
// a write that answers stats_tags: null is done: the view is read again
calls.length = 0;
answer = p => (p.startsWith('/api/stats/tags/') ? { dismissed: 1, stats_tags: null } : DATA.full);
tap('dismiss', { tgId: '1' }); await settle();
out.nullCalls = calls.map(c => [c[0], c[2]]); out.nullMsg = tgs.msg['sug:1'] || null;
// a request the server stopped: its sentence where the running request was, through esc
full(Object.assign({}, DATA.full, { request: null, stopped: DATA.stopped }));
out.stopped = S();
out.cheapStopped = tagsSettingsHtml(Object.assign({}, DATA.cheap, { stopped: DATA.stopped + ' <b>' }), TAG_WORD, {});
out.cheapRun = tagsSettingsHtml(Object.assign({}, DATA.cheap, { request: { kind: 'backfill', mixed: false, resting: false } }), TAG_WORD, {});
""", {"full": full, "cheap": cheap, "stopped": stopped})
    b = r["before"]
    # before the full view answers: the counts as plain sentences, a reading line, never an offer, a card or Check tags
    assert "1 suggestion waiting" in b and "1 task set aside" in b and 'data-tg-read="reading"' in b
    assert "data-tg-offer" not in b and "data-tg-sug" not in b and "Start" not in b and "Check tags" not in b and "About " not in b
    assert r["asked"] == ["/api/stats/tags"] and r["reading"] is True
    a = r["after"]
    assert r["renders"] >= 1 and 'data-tg-offer="backfill"' in a and "data-tg-sug=" in a and "data-tg-read" not in a and r["asked2"] == 1
    assert 'data-tg-read="failed"' in r["failed"] and 'data-tg="reread">Try again</button>' in r["failed"] and r["failedCalls"] == 1
    assert "data-tg-offer" not in r["failed"]
    assert r["againCalls"] == ["/api/stats/tags"] and 'data-tg-offer="backfill"' in r["again"] and "data-tg-read" not in r["again"]
    assert r["nullCalls"] == [["/api/stats/tags/suggestions/1/dismiss", "POST"], ["/api/stats/tags", "GET"]] and r["nullMsg"] is None
    assert f"<p class=\"hint warn\" role=\"status\" data-tg-stopped>{stopped}</p>" in r["stopped"]
    assert _esc(stopped + " <b>") in r["cheapStopped"] and "<b>" not in r["cheapStopped"]
    cr = r["cheapRun"]
    assert "Tagging your earlier tasks: it goes on by itself." in cr and 'data-tg="stop">Stop</button>' in cr and "to go" not in cr


def test_a_suggestion_card_and_its_accept_box(view):
    sid = view["suggestions"][0]["id"]
    r = _run(r"""
settings = { stats_tags: DATA.v }; full(DATA.v);
const sid = DATA.v.suggestions[0].id;
out.card = S();
tap('accept', { tgId: String(sid) });
out.name = draft.tagName; out.desc = draft.tagDesc; out.box = S();
tagsSettingsInput({ type: 'input', target: { dataset: { tgText: 'name' }, value: 'Survey design!' } });
tagsSettingsInput({ type: 'input', target: { dataset: { tgText: 'desc' }, value: 'Questionnaires.' } });
answer = (p) => refuse(400, 'A name holds letters, digits, spaces and + # . / - only.');
tap('accept-go', { tgId: String(sid) }); await settle();
out.refused = S(); out.call = calls[calls.length - 1];
answer = (p) => ({ accepted: { id: sid, list: 'skill', key: 'survey_design', name: 'Survey design', batch_id: 4, tagged: 2, skipped: [] }, stats_tags: Object.assign({}, DATA.v, { suggestions: [] }) });
tagsSettingsInput({ type: 'input', target: { dataset: { tgText: 'name' }, value: 'Survey design' } });
tap('accept-go', { tgId: String(sid) }); await settle();
out.after = S(); out.toasts = toasts.slice(); out.cleared = [draft.tagName, draft.tagDesc, tgs.box];
full(DATA.v);
answer = (p) => ({ dismissed: sid, stats_tags: Object.assign({}, DATA.v, { suggestions: [] }) });
tap('dismiss', { tgId: String(sid) }); await settle();
out.dismissed = S(); out.last = calls[calls.length - 1];
out.plain = tagsSettingsHtml(Object.assign({}, DATA.v, { suggestions: [Object.assign({}, DATA.v.suggestions[0], { projects: [], not_shown: false })] }), TAG_WORD, { msg: {} });
""", {"v": view})
    card, s = r["card"], view["suggestions"][0]
    assert "<img" not in card and f'<b class="tgname">{_esc(BAD)}</b>' in card
    projects = ", ".join(s["projects"])
    said = f"Skill: suggested for {s['tasks']} tasks from {s['origins']} places" + (f", in {projects}." if projects else ".")
    assert _esc(said) + " Suggested from work you do not show.</p>" in card            # the fix pass (P3): its own sentence, in capitals
    assert f'data-tg="accept" data-tg-id="{sid}">Accept</button>' in card and f'data-tg="dismiss" data-tg-id="{sid}">Dismiss</button>' in card
    # Accept opens the box: the name prefilled (as text), an EMPTY description, the sentence
    assert r["name"] == BAD and r["desc"] == ""
    box = r["box"]
    assert f'id="tg-name" data-tg-text="name" maxlength="60" autocomplete="off" value="{_esc(BAD)}"' in box
    assert '<textarea id="tg-desc" data-tg-text="desc" rows="2" maxlength="300"></textarea>' in box
    assert "Accepting adds this name to your list. Names in your lists can appear on your public page." in box
    assert "What it means, for the tagging run" in box and f'data-tg="accept-go" data-tg-id="{sid}">Accept</button>' in box
    # a 400's sentence under the box, the box kept with his words
    assert r["call"] == [f"/api/stats/tags/suggestions/{sid}/accept", {"name": "Survey design!", "description": "Questionnaires."}, "POST"]
    assert "A name holds letters, digits, spaces and + # . / - only." in r["refused"] and 'value="Survey design!"' in r["refused"]
    # accepted: the box closed, the card gone with the view the answer carried, a toast with the batch's Undo
    assert 'data-tg-sug=' not in r["after"] and r["cleared"] == ["", "", None]
    assert r["toasts"] == [["Added to your list: 2 tasks tagged.", True, {"batch": 4}]]
    assert r["last"] == [f"/api/stats/tags/suggestions/{sid}/dismiss", {}, "POST"] and "data-tg-sug=" not in r["dismissed"]
    assert "Skill: suggested for" in r["plain"] and ", in " not in r["plain"] and "do not show" not in r["plain"]


def test_the_offers_post_and_a_409_is_shown_in_place(view):
    r = _run(r"""
settings = { stats_tags: DATA.v }; full(DATA.v);
tagsSettingsInput({ type: 'change', target: { dataset: { tgWay: 'backfill' }, value: 'mixed' } });
answer = () => refuse(409, 'This instance runs no scheduler, so nothing here can start a run.');
tap('backfill'); await settle();
out.c1 = calls.slice(); out.h409 = S();
answer = () => ({ asked: true, stats_tags: Object.assign({}, DATA.v, { request: { kind: 'retag', list: 'skill', left: 3, runs_left: 1, hours_left: 0.2, resting: false } }) });
calls.length = 0; tap('retag', { tgList: 'skill' }); await settle();
out.c2 = calls.slice(); out.run = S();
answer = () => ({ stopped: true, line: 'Re-tag of skills: 0 tagged. Stopped by request.', stats_tags: DATA.v });
calls.length = 0; tap('stop'); await settle();
out.c3 = calls.slice(); out.stopped = S();
calls.length = 0; tap('seed'); await settle(); out.c4 = calls.slice();
""", {"v": view})
    assert r["c1"] == [["/api/stats/tags/backfill", {"mixed": True}, "POST"]]
    assert 'data-tg-msg="backfill">This instance runs no scheduler, so nothing here can start a run.</p>' in r["h409"]
    assert r["c2"] == [["/api/stats/tags/retag", {"list": "skill", "mixed": False}, "POST"]]
    assert "Tagging again (skill): 3 to go." in r["run"] and 'data-tg="stop"' in r["run"]
    assert r["c3"] == [["/api/stats/tags/stop", {}, "POST"]] and "Re-tag of skills: 0 tagged. Stopped by request." in r["stopped"]
    assert r["c4"] == [["/api/stats/tags/seed", {}, "POST"]]
    assert "const api = (path, opts) => fetch(path, Object.assign({ headers: { 'Content-Type': 'application/json' }" in JS


def test_check_tags_posts_one_answer_set(view):
    lists = {"type": {"version": "a", "entries": [{"key": "writing", "name": "Writing"}, {"key": "building", "name": "Building <b>"}]},
             "skill": {"version": "b", "entries": [{"key": "python", "name": "Python"}, {"key": "sql", "name": "SQL"}]},
             "signal": {"version": "c", "entries": [{"key": "decided", "name": "Decided"}]}}
    sample = {"tasks": [
        {"task_id": 3, "name": BAD, "project": "Field Study", "lists": {"type": {"keys": ["writing"], "owner": False, "asked": True},
                                                                        "skill": {"keys": ["python"], "owner": False, "asked": True},
                                                                        "signal": {"keys": [], "owner": False, "asked": False}}},
        {"task_id": 4, "name": "Made-up task 4", "project": None, "lists": {"type": {"keys": ["building"], "owner": True, "asked": False},
                                                                           "skill": {"keys": [], "owner": False, "asked": True},
                                                                           "signal": {"keys": ["decided"], "owner": False, "asked": True}}}]}
    v = dict(view, lists=lists, check={"last": None, "unchecked": 2})
    r = _run(r"""
settings = { stats_tags: DATA.v }; full(DATA.v);
out.offer = S();
answer = p => DATA.sample;
tap('check'); await settle();
out.open = S(); out.read = calls.slice();
tap('c-right', { tgId: '3', tgList: 'type' });
boxes = [{ tagName: 'INPUT', checked: true, value: 'python', dataset: { tgcPick: '3|skill' } }, { tagName: 'INPUT', checked: true, value: 'sql', dataset: { tgcPick: '3|skill' } }];
tagsSettingsInput({ type: 'change', target: boxes[0] });
tagsSettingsInput({ type: 'change', target: { tagName: 'SELECT', value: 'writing', dataset: { tgcPick: '4|type' } } });
tap('c-right', { tgId: '4', tgList: 'signal' });
out.judged = S(); out.answers = tgs.check.answers;
calls.length = 0;
answer = p => ({ checked: { batch_id: 5, checked: 2, type_right: 1, skipped: [] }, stats_tags: Object.assign({}, DATA.v, { check: { last: { at: '2026-11-27T10:00:00', n: 2, type_right: 1 }, unchecked: 0 } }) });
tap('c-save'); await settle();
out.posts = calls.slice(); out.after = S(); out.toasts = toasts.slice(); out.stale = stv.at;
""", {"v": v, "sample": sample})
    assert 'data-tg="check">Check tags</button>' in r["offer"]
    assert "Forty tasks, about ten minutes. For each list, tap Right or pick what it should be. Your corrections apply as one change you can undo." in r["offer"]
    assert r["read"] == [["/api/stats/tags/check", None, "GET"]]
    h = r["open"]
    assert "<img" not in h and _esc(BAD) in h and "Field Study" in h and "Building &lt;b&gt;" in h
    # his own list shown, never asked; a list never set says so; an asked list has Right and a picker
    c4 = h[h.index('data-tgc="4"'):]
    assert 'data-tg="c-right" data-tg-id="4" data-tg-list="type"' not in c4 and "set by you" in c4
    c3 = h[h.index('data-tgc="3"'):h.index('data-tgc="4"')]
    assert "Not tagged yet" in c3 and 'data-tg-list="signal"' not in c3 and 'data-tgc-pick="3|type"' in c3 and 'data-tgc-pick="3|skill"' in c3
    assert 'data-tg="c-save" disabled' in h
    # his answers live in the page until saved: Right keeps the keys, a pick gives the keys chosen; only judged lists go
    assert r["answers"] == {"3": {"type": ["writing"], "skill": ["python", "sql"]}, "4": {"signal": ["decided"]}}      # his own list is never judged
    assert 'aria-pressed="true">Right</button>' in r["judged"] and 'data-tg="c-save">Save these answers</button>' in r["judged"]
    # ONE POST of the whole set, then the server's numbers, and an Undo for the batch
    assert len(r["posts"]) == 1 and r["posts"][0][0] == "/api/stats/tags/check" and r["posts"][0][2] == "POST"
    assert r["posts"][0][1] == {"answers": {"3": {"type": ["writing"], "skill": ["python", "sql"]}, "4": {"signal": ["decided"]}}}
    assert "2 tasks checked, as one change you can undo in History." in r["after"] and "kind of work right on 1 of 2." in r["after"]
    assert r["toasts"] == [["2 tasks checked, as one change you can undo in History.", True, {"batch": 5}]] and r["stale"] == 0
    assert 'id="tg-check"' not in r["after"]


@pytest.fixture
def tagged(conn, cfg, tmp_path, fixed_day):  # noqa: F811
    tcfg = TW.tag_cfg(cfg)
    ids = TW.build(conn, tcfg)
    return tcfg, ids


def test_the_two_panels_and_the_tag_splits_draw_pythons_lines(tagged, tmp_path):
    tcfg, ids = tagged
    client = TestClient(api.create_app(tcfg, db_path=str(tmp_path / "t.db")))
    month = client.get("/api/stats/panels", params={"period": "this_month"}).json()
    skill = client.get("/api/stats/panels", params={"period": "this_month", "split": "skill"}).json()
    res_bad = json.loads(json.dumps(month))
    res_bad["tag_names"]["skill"]["python"] = BAD
    r = stats_run(DRAW + r"""
out.h = renderStats();
stv.tables.add('kinds:types'); out.t = renderStats();
phone = true; out.phone = renderStats(); phone = false;
stv.res = DATA.skill; stv.p = Object.assign({}, stv.p, { split: 'skill' }); out.s = renderStats();
stv.res = DATA.bare; stv.p = Object.assign({}, stv.p, { split: 'none' }); out.bare = renderStats();
stv.res = DATA.bareType; stv.p = Object.assign({}, stv.p, { split: 'type' }); out.bareType = renderStats();
""", {"res": res_bad, "skill": skill, "bare": dict(month, tags_set={"type": False, "skill": True, "signal": False}),
      "bareType": dict(month, tags_set={"type": False, "skill": True, "signal": False}, params=dict(month["params"], split="type"))})
    h = r["h"]
    # the two panels after Where it went, each with Python's head and lines, names from tag_names, hostile names as text
    assert h.index('data-panel="where"') < h.index('data-panel="kinds"') < h.index('data-panel="signals"') < h.index('data-panel="multi"')
    assert "Kinds and skills" in h and ">Signals</button>" in h
    for k in ("kinds", "signals"):
        w = month["words"]["panels"][k]
        assert w["head"] and _esc(w["head"]) in h and all(_esc(x) in h for x in w["lines"]), k
    assert "<img" not in h and _esc(BAD) in h and "Building things" in h and "Writing words" in h
    k = month["panels"]["kinds"]
    assert f'<span class="base">{k["named"]} tasks with a kind</span>' in h
    assert "Finished tasks by kind of work" in h and "Finished tasks by skill" in h and "Finished tasks by skill and project" in h
    assert "No kind" in h                                              # the type "(none)" row in Python's word
    assert "Signals read by the model" in h and "Signals from the record" in h and "Your own commitment" in h and "Made a decision" in h
    assert "A task with several counts once under each, so the rows do not add up to the total." in h
    assert 'data-sttable="kinds:types"' in h and 'class="utable"' in r["t"]
    lead = month["panels"]["signals"]["lead_share"]
    if lead is not None:
        assert f"Leading, teaching, presenting and planning: {lead}% of the estimated effort among tasks with a kind." in h
    # the phone folds them to their headline like the later panels
    assert '<section class="stp folded" data-panel="kinds">' in r["phone"] and '<section class="stp folded" data-panel="signals">' in r["phone"]
    # the split by skill: offered, its rows by name, "(none)" and "(untagged)" in Python's words, the several-each note
    s = r["s"]
    assert '<option value="skill" selected>Skill</option>' in s and '<option value="type">Kind of work</option>' in s
    assert "Python" in s and "No skill" in s and "Not tagged yet" in s
    assert s.count("A task with several counts once under each") >= 2              # the Kinds panel's line and a split panel's note
    assert "Share of estimated effort, by skill" in s or not skill["panels"]["where"].get("rows")
    # the picker offers a tag split only for a list some task has set; a tag split asked too early says it waits
    assert '<option value="skill">Skill</option>' in r["bare"] and 'value="type"' not in r["bare"] and 'value="signal"' not in r["bare"]
    assert '<option value="type" selected>Kind of work</option>' in r["bareType"]
    assert "Kinds of work, skills and signals come once your tasks are tagged." in r["bareType"]


def test_a_kind_with_nothing_finished_has_no_bar_and_a_share_under_1_says_so():
    """The stage fix pass, P1 and P2: the kinds' bars hold only kinds with a finished task (the table keeps every row); a share of
    0 on a row with finished tasks reads "under 1% of the estimated effort", in kinds and in signals."""
    res = {"tag_names": {"type": {"writing": "Writing words", "admin": "Admin"}, "skill": {}, "signal": {"decided": "Made a decision"}},
           "panels": {"kinds": {"types": [{"key": "writing", "finished": 4, "dropped": 0, "share_tasks": 100, "share_effort": 0},
                                          {"key": "admin", "finished": 0, "dropped": 2, "share_tasks": 0, "share_effort": None}], "skills": []},
                      "signals": {"rows": [{"key": "decided", "kind": "model", "finished": 3, "share_effort": 0}]}}}
    r = stats_run(r"""
out.bars = statsKindsHtml(DATA.r, STATS_WORD, { lines: [], tables: new Set() });
out.table = statsKindsHtml(DATA.r, STATS_WORD, { lines: [], tables: new Set(['kinds:types']) });
out.sig = statsSignalsHtml(DATA.r, STATS_WORD, { lines: [], tables: new Set() });
""", {"r": res})
    bars = r["bars"].split('class="stbars"')[1].split("</div>")[0]
    assert "Writing words" in bars and "Admin" not in bars
    assert "<td>Admin</td>" in r["table"] and "<td>Writing words</td>" in r["table"]
    assert "under 1% of the estimated effort" in r["bars"] and "0% of the estimated effort" not in r["bars"].replace("under 1%", "")
    assert "under 1% of the estimated effort" in r["sig"]


def test_the_page_panels_are_the_engines():
    order = re.findall(r"'(\w+)'", re.search(r"\n  const STATS_PANELS = \[(.*?)\];", JS).group(1))
    assert order == list(stats.PANELS)                                 # kinds and signals after where (1b moved this pin on purpose)
    splits = re.findall(r"\['(\w+)', '", re.search(r"splits: (\[\[.*?\]\])", JS).group(1))
    assert splits == list(stats.SPLITS)


def test_the_counted_signals_are_muted_and_not_editable(tagged, tmp_path, monkeypatch):
    tcfg, ids = tagged
    client = TestClient(api.create_app(tcfg, db_path=str(tmp_path / "t.db")))
    tid = ids["k3"]
    t = client.get(f"/api/tasks/{tid}").json()
    counted = t["tags"]["counted"]
    assert counted and all(k in stats.COUNTED_SIGNALS for k in counted) and "c_delivered" in counted
    assert "counted" not in client.get(f"/api/tasks/{tid}", params={"peek": "true"}).json()["tags"]      # Review's editor reads none
    monkeypatch.setattr(stats, "read", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x")))
    r2 = client.get(f"/api/tasks/{tid}")
    assert r2.status_code == 200 and "counted" not in r2.json()["tags"] and r2.json()["tags"]["now"]
    r = _run(r"""
const t = DATA.t;
detailCache.set(t.id, t);
out.h = tagsHtml(t, t.tags, {});
out.unknown = tagsHtml(t, Object.assign({}, t.tags, { counted: ['c_own', '<b>x</b>'] }), {});
out.none = tagsHtml(t, Object.assign({}, t.tags, { counted: [] }), {});
""", {"t": t})
    h = r["h"]
    block = h[h.index('data-tag-list="counted"'):]
    assert "from the record" in block and "<select" not in block and "checkbox" not in block and "data-tag-pick" not in block
    assert all(f'data-tag-counted="{k}"' in block for k in counted) and "Delivered" in block
    assert 'class="chip tagchip tagsmall tagrec"' in block
    assert "&lt;b&gt;" not in r["unknown"] and "<b>x</b>" not in r["unknown"] and 'data-tag-counted="c_own"' in r["unknown"]
    assert 'data-tag-list="counted"' not in r["none"]
    assert "detailAsyncHtml(id, noTags)" in JS and "(noTags ? '' : tagsHtml(d, d.tags, tagsStaged(id)))" in JS


def test_every_fixed_word_passes_the_forbidden_list():
    if NODE is None:
        pytest.skip("node is not installed")
    tw, sw = _words("TAG_WORD"), _words("STATS_WORD")
    for name, words in (("TAG_WORD", tw), ("STATS_WORD", sw)):
        text = json.dumps(words).lower()
        assert not [w for w in FORBIDDEN if re.search(rf"\b{w}\b", text)], name
    # held equal to Python's words
    assert tw["counted"] == stats_words.SIGNAL_WORDS
    assert sw["tagNone"] == stats_words.TAG_NONE and sw["untagged"] == stats_words.UNTAGGED
    assert sw["severalEach"] == spoken.TEMPLATES["st_several_each"] and sw["tagsLater"] == spoken.TEMPLATES["st_tags_later"]
    # the design's sentences, verbatim
    assert tw["seed"] == "Suggest skills from your finished tasks, about ${lo} to ${hi}"
    assert tw["backfill"] == "Tag your {n} earlier tasks" and tw["oneOrigin"] == "One recording, thread or course at a time"
    assert tw["mixed"] == "Mixed, twenty at a time, by project" and tw["notShown"] == "Suggested from work you do not show."    # P3: a sentence
    assert tw["acceptSay"] == "Accepting adds this name to your list. Names in your lists can appear on your public page."
    assert tw["older"] == "{n} tasks were tagged with an earlier version of your lists ({list})."
    assert tw["mixedWarn"].startswith("Mixed is cheaper. A planted instruction in one task's text could then steer")
    assert sw["titles"]["kinds"] == "Kinds and skills" and sw["titles"]["signals"] == "Signals"
    assert sw["leadShare"] == "Leading, teaching, presenting and planning: {n}% of the estimated effort among tasks with a kind."
    # the server's sentences the page shows as they come are the server's (no copy of them here)
    assert "Tagging rests until tomorrow" not in _const("TAG_WORD")
