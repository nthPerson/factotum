"""Task stats 1f, Task 4: a follow-up question as an item on Review's page. The page's functions are cut out of
factotum/web/app.js by name and run in node on its stdin."""
import json
import re
import subprocess

import pytest

from test_aloud_page import JS, NODE, STUBS, _controller, _fn

FORBIDDEN = {"blocked", "dependency", "worked", "logged", "spent", "weekend", "day off", "working week"}
BAD = "<b>bold</b> & \"q\""


def _const(name):
    m = re.search(rf"\n  const {name} = .*", JS)
    assert m, name
    return m.group(0)


CONSTS = ("TIME_WORD", "TIME_KEYS", "DROP_WORD", "FOLLOW_WORD", "dayWords", "RV_FREE", "rvSettles")
FUNCS = ("followItemHtml", "followRun", "takeBack", "reviewRun", "reviewCurrent", "passAhead", "decideOn", "timeSaid", "sayHtml",
         "followTaskOpen", "followTaskToggleHtml", "followTaskHtml", "followTaskToggle", "whereHtml")      # the last five: 2026-11-27, the task in the card

HARNESS = r"""
const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const calls = [], moves = [];
let answer = () => ({});
const api = async (path, opts) => { const body = opts && opts.body ? JSON.parse(opts.body) : null; calls.push([path, body]); return answer(path, body); };
const settle = async () => { for (let i = 0; i < 10; i++) await new Promise(r => setImmediate(r)); };
const staged = new Map(), tray = { busy: Promise.resolve(), meta: new Map(), base: new Map() };
const ui = { rvSay: false, rvNotes: {}, laterOpen: false, datePick: false, rvList: false, tab: 'review' };
let rp = { view: null, back: null, inflight: 0, said: '' };
const navHtml = () => '<nav></nav>', rvnavHtml = () => '<rvnav></rvnav>';
const trayKey = k => k, cardProv = () => [], deviceLabel = () => 'dev', toast = () => {}, render = () => {};
const passAnswer = () => {}, trayAnswer = () => {}, traySig = () => '', trayMetaSig = () => '', trayRedraw = () => {}, syncTray = () => {}, trayPoll = () => {};
const passMove = (id) => { moves.push(id); }, takeOnly = null;
const data = { today: '2026-11-26' };
const view = (k, e) => ({ staged: e, key: k });
function entryOf(kind, id, extra) {
  const took = kind === 'took';
  return Object.assign({ key: 'f:' + kind + ':' + id, kind: 'followup', state: 'waiting', staged: { decision: null },
    item: { key: 'f:' + kind + ':' + id, followup: kind, about: { id, name: 'Write the report', status: took ? 'done' : 'dropped', closed_on: '2026-11-24' } },
    options: (took ? ['under_30', 'hour', 'few_hours', 'day', 'few_days', 'week_plus', 'unsure'] : ['not_needed', 'someone_else', 'no_time', 'decided_against', 'not_real', 'unsure'])
      .map(o => ({ id: o, label: o.toUpperCase(), kind: 'answer_f' })), recommendation: null }, extra || {});
}
// the opened task's parts (2026-11-27): the payload's cache and its loader, and the three drawers whereHtml sits beside, as markers;
// History in the drawer's own markup, Undo and Earlier included, so that leaving them out is seen
const detailCache = new Map(), detailBusy = new Set(), loaded = [];
const loadDetail = (id, before, peek) => { loaded.push([id, before === undefined ? null : before, !!peek]); };
const detailAsyncHtml = id => `<div class="dlinks-marker">linked of ${id}</div>`;
const factsHtml = d => `<dl class="facts-marker"><dt>Score</dt><dd>${d.score}</dd></dl>`;
const historyHtml = id => `<div class="hhead"><h4>History</h4></div><div class="hitem"><div class="hh"><span class="when">Nov 24 10:00</span><button class="btn small" data-hist-undo="5">Undo</button></div><div class="hl">Created.</div></div><button class="btn small" data-hist-more="${id}">Earlier</button>`;
function pass(cur, ahead) { return { id: 1, state: 'item', cursor_key: cur.key, current: cur, ahead: ahead || null, list: [], counts: { items: 2, left: 2, position: 1 } }; }
"""


def _run(body):
    if NODE is None:
        pytest.skip("node is not installed")
    code = "\n".join(_const(c) for c in CONSTS) + "\n" + "\n".join(_fn(f) for f in FUNCS)
    script = (HARNESS + code + "\n(async () => {\nconst out = {};\n" + body
              + "\nconsole.log(JSON.stringify(out));\n})().then(() => process.exit(0), e => { console.error(e && e.stack || e); process.exit(1); });\n")
    got = subprocess.run([NODE, "-"], input=script, capture_output=True, text=True, timeout=30)
    assert got.returncode == 0, got.stderr[-3000:]
    return json.loads(got.stdout.strip().splitlines()[-1])


def test_each_kind_draws_its_card():
    r = _run(f"""
const bad = entryOf('took', 7); bad.item.about.name = {json.dumps(BAD)};
out.took = followItemHtml(entryOf('took', 7), pass(entryOf('took', 7)));
out.dropped = followItemHtml(entryOf('dropped', 8), pass(entryOf('dropped', 8)));
out.bad = followItemHtml(bad, pass(bad));
""")
    t, d = r["took"], r["dropped"]
    assert "A question about finished work" in t and "About how much of your own time did it take?" in t
    assert '<a href="/t/7" data-open-task="7">Write the report</a>' in t and "Done " in t and "Tue" in t
    assert re.findall(r'data-opt="(\w+)"', t) == ["under_30", "hour", "few_hours", "day", "few_days", "week_plus", "unsure", "next"]
    assert "Skip for now" in t and "Not sure" in t and 'class="card fcard" data-key="f:took:7"' in t
    assert "A question about a dropped task" in d and "Why did it go?" in d and "Dropped " in d
    assert re.findall(r'data-opt="(\w+)"', d) == ["not_needed", "someone_else", "no_time", "decided_against", "not_real", "unsure", "next"]
    assert "<b>bold</b>" not in r["bad"] and "&lt;b&gt;bold&lt;/b&gt;" in r["bad"]
    assert "undecide" not in t


def test_an_answer_goes_through_the_rule_and_moves_on():
    r = _run("""
const e1 = entryOf('took', 7), e2 = entryOf('took', 9);
answer = (p, b) => ({ keys: [b.key], tray: null, pass: pass(e2) });
rp.view = pass(e1, e2); rp.drawnAt = 0;
const pr = reviewRun('few_hours'); out.row = staged.get('f:took:7') || null; out.front = rp.view.cursor_key; await pr; await settle();
out.posts = calls.filter(c => c[0] === '/api/review/decide');
calls.length = 0; rp.view = pass(e2, null);
await reviewRun('unsure'); await settle();
out.unsure = calls.filter(c => c[0] === '/api/review/decide').map(c => c[1].option);
calls.length = 0; rp.view = pass(entryOf('dropped', 4));
await reviewRun('no_time'); await settle();
out.dropped = staged.get('f:dropped:4') || null; out.dropPost = calls.filter(c => c[0] === '/api/review/decide').map(c => [c[1].key, c[1].option]);
await reviewRun('keep'); await reviewRun('done'); await reviewRun('under_30');
out.refused = calls.filter(c => c[0] === '/api/review/decide').length;
rp.view = pass(e1, e2); await reviewRun('next'); out.moves = moves.slice();
""")
    assert len(r["posts"]) == 1 and r["posts"][0][1] == {"key": "f:took:7", "option": "few_hours", "args": {}, "device": "dev"}
    assert r["row"]["label"] == "your time: a few hours" and r["row"]["op"] == "time_answer"
    assert r["front"] == "f:took:9"
    assert r["unsure"] == ["unsure"]
    assert r["dropPost"] == [["f:dropped:4", "no_time"]]
    assert r["refused"] == 1      # a dropped follow-up offers no keep, done or a took answer: only the one earlier post
    assert r["moves"] == ["next"]


def test_take_back_on_a_followup():
    r = _run("""
const e1 = entryOf('took', 7);
staged.set('f:took:7', { task_id: 7, op: 'time_answer', fields: { bucket: 'hour' }, label: 'your time: about an hour' });
out.html = followItemHtml(e1, pass(e1));
answer = () => ({ keys: ['f:took:7'], tray: null, pass: pass(e1) });
rp.view = pass(e1);
await reviewRun('undecide'); await settle();
out.post = calls.filter(c => c[0] === '/api/review/decide').map(c => c[1]);
out.gone = staged.has('f:took:7');
""")
    assert "Staged: your time: about an hour" in r["html"] and 'data-opt="undecide"' in r["html"] and "Take back" in r["html"]
    assert len(r["post"]) == 1 and r["post"][0]["key"] == "f:took:7" and r["post"][0]["option"] == "undecide"
    assert r["gone"] is False


def test_the_settle_guard_holds_the_answers():
    r = _run("""
const e1 = entryOf('took', 7);
const html = followItemHtml(e1, pass(e1));
out.opts = [...html.matchAll(/data-opt="(\\w+)"/g)].map(m => [m[1], rvSettles(m[1], true)]);
""")
    got = dict(map(tuple, r["opts"]))
    assert got["next"] is False and all(v for k, v in got.items() if k != "next")
    assert "const RV_FREE = /^(?:say|list|next|back|first|continue|end|goto:)/" in JS


def test_no_key_answers_a_followup():
    keys = JS[JS.index("if (ui.tab === 'review') {", JS.index("document.addEventListener('keydown'")):]
    keys = keys[:keys.index("return; }") + 9]
    r = _run("""
const e1 = entryOf('took', 7); rp.view = pass(e1); const ran = [];
const reviewRun2 = id => ran.push(id);
""" + "function h(e, reviewRun) {" + keys.replace("reviewRun(", "reviewRun(") + "}\n" + """
for (const k of ['d', 'k', 's', 'x', 'a', 't', 'l']) h({ key: k, ctrlKey: false, metaKey: false, altKey: false, preventDefault() {} }, reviewRun2);
out.ran = ran;
""")
    assert r["ran"] == []


def test_review_aloud_reads_a_followup_in_front():
    if NODE is None:
        pytest.skip("node is not installed")
    body = """
live();
const cur = { key: 'f:took:7', kind: 'followup', spoken: { say: 'x', question: 'How long?' } };
rp.view = { id: 1, state: 'item', cursor_key: 'f:took:7', current: cur, ahead: null }; rp.drawn = 'f:took:7';
aloudReadFront(); await settle();
console.log(JSON.stringify({ speaks: speaks().map(c => c.body.key) }));"""
    script = STUBS + _controller() + "\n(async () => {\n" + body + "\n})().then(() => process.exit(0), e => { console.error(e && e.stack || e); process.exit(1); });\n"
    out = subprocess.run([NODE, "-"], input=script, capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout.strip().splitlines()[-1])["speaks"] == ["f:took:7"]


def test_the_words_pass_the_forbidden_lists():
    r = _run("out.f = FOLLOW_WORD; out.sub = TIME_WORD.askSub;")
    assert r["sub"].startswith("After some tasks you finish") and "waits on Review for finished tasks it did not ask about" in r["sub"]
    assert r["sub"].endswith("Off: the time question is not asked, here or on Review.")
    for v in list(r["f"].values()) + [r["sub"]]:
        low = v.lower()
        assert not any(w in low for w in FORBIDDEN), v
    assert r["f"]["skip"] == "Skip for now" and r["f"]["took"] == "A question about finished work"


def test_the_row_keys_and_words_in_the_trays_mirror():
    r = _run("""
out.k = [stageKey({ task_id: 7, op: 'time_answer', fields: { bucket: 'hour' } }), stageKey({ task_id: 8, op: 'followup_answer', fields: { kind: 'dropped', answer: 'no_time' } })];
out.w = [changeWords({ op: 'time_answer', fields: { bucket: 'few_days' } }), changeWords({ op: 'followup_answer', fields: { answer: 'no_time' } })];
""".replace("out.k", "out.k").replace("calls", "calls")) if False else None
    # stageKey and changeWords need the link helpers; run them with the two small ones they call
    script = "\n".join(_const(c) for c in ("TIME_WORD", "TIME_KEYS", "DROP_WORD")) + "\n" + "\n".join(_fn(f) for f in ("stageKey", "changeWords", "timeSaid")) + """
const relKey = () => '', cut60 = s => s, linkPredicate = () => '';
console.log(JSON.stringify({ k: [stageKey({ task_id: 7, op: 'time_answer', fields: { bucket: 'hour' } }), stageKey({ task_id: 8, op: 'followup_answer', fields: { kind: 'dropped', answer: 'no_time' } })],
  w: [changeWords({ op: 'time_answer', fields: { bucket: 'few_days' } }), changeWords({ op: 'followup_answer', fields: { answer: 'no_time' } })] }));
"""
    if NODE is None:
        pytest.skip("node is not installed")
    got = subprocess.run([NODE, "-"], input=script, capture_output=True, text=True, timeout=30)
    assert got.returncode == 0, got.stderr[-2000:]
    out = json.loads(got.stdout.strip().splitlines()[-1])
    assert out["k"] == ["f:took:7", "f:dropped:8"]
    assert out["w"] == ["your time: a few days", "why it went: no time for it"]


# --- the owner's request (2026-11-27): the project on the card, and the task in full inside it --------------------------------------

def test_the_project_is_on_the_cards_head_line():
    r = _run(f"""
const e = entryOf('took', 7); e.item.about.project = {json.dumps(BAD)};
out.with = followItemHtml(e, pass(e));
out.without = followItemHtml(entryOf('dropped', 8), pass(entryOf('dropped', 8)));
""")
    assert '<div class="why new">A question about finished work · &lt;b&gt;bold&lt;/b&gt; &amp; &quot;q&quot;</div>' in r["with"]
    assert '<div class="why new">A question about a dropped task</div>' in r["without"]
    assert "Done " in r["with"] and "Dropped " in r["without"]                     # the day stays


def test_the_task_opens_in_the_card_read_only_and_closes_on_a_move():
    r = _run("""
const e = entryOf('took', 7), e2 = entryOf('took', 9);
rp.view = pass(e, e2); rp.drawnAt = 100;
out.closed = followItemHtml(e, pass(e));
followTaskToggle('f:took:7');
out.loaded = loaded.slice(); out.loading = followItemHtml(e, pass(e));
detailCache.set(7, { id: 7, status: 'done', context: 'Took the <wheel> off.', score: 12 });
out.open = followItemHtml(e, pass(e));
out.other = followItemHtml(e2, pass(e2));
rp.drawnAt = 200;                                                              // another item came in front, then this one again
out.after = followItemHtml(e, pass(e));
rp.drawnAt = 300; followTaskToggle('f:took:7'); out.reopen = followTaskOpen('f:took:7'); out.loaded2 = loaded.length;
followTaskToggle('f:took:7'); out.shut = followItemHtml(e, pass(e));
detailCache.set(8, { id: 8, failed: 'no connection' });
followTaskToggle('f:dropped:8'); out.retry = loaded.slice(-1)[0]; out.failedGone = !detailCache.has(8);
""")
    c = r["closed"]
    assert 'data-ftask="f:took:7" aria-expanded="false">Show the task</button>' in c and "data-fdetail" not in c
    assert c.index('data-ftask=') < c.index('class="fq"') < c.index('class="fanswers"')       # under the title, above the question
    assert r["loaded"] == [[7, None, True]]                                    # read with peek, as Review's editor reads a task
    assert "Loading the task…" in r["loading"] and "Hide the task" in r["loading"]
    o = r["open"]
    assert o.index('class="fanswers"') < o.index('data-fdetail="7"') < o.index('class="rvbar"')     # below the question and the answers
    assert "Where this stands" in o and "Took the &lt;wheel&gt; off." in o and "linked of 7" in o and "<dd>12</dd>" in o
    assert "Created." in o and "data-hist-undo" not in o and "data-hist-more" not in o            # History, with nothing that writes
    assert "data-act" not in o and "data-unlink" not in o and "<input" not in o and "<select" not in o
    assert re.findall(r'data-opt="(\w+)"', o) == ["under_30", "hour", "few_hours", "day", "few_days", "week_plus", "unsure", "next"]
    assert "data-fdetail" not in r["other"] and "Show the task" in r["other"]                     # per item key
    assert "data-fdetail" not in r["after"] and "Show the task" in r["after"]                     # closed by the move
    assert r["reopen"] is True and r["loaded2"] == 1                           # held in the cache: not read again
    assert "data-fdetail" not in r["shut"]
    assert r["retry"] == [8, None, True] and r["failedGone"] is True


def test_the_toggle_is_wired_apart_from_reviews_options():
    from test_aloud_page import JS as SRC
    assert "panel.querySelectorAll('[data-ftask]').forEach(b => b.onclick = () => followTaskToggle(b.dataset.ftask));" in SRC
    for name in ("followTaskOpen", "followTaskToggleHtml", "followTaskHtml", "followTaskToggle"):
        body = _fn(name)
        assert "aloud." not in body and "aloud" not in body.split("(", 1)[0], name
