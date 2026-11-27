"""Task stats 1b, Task 5: tags on the opened task. The block drawn for every opened task (open or closed), a picker per list that stages one
tray row per list, History's and the Log's words for a tag change and a tagging run, the switch in Settings -> Stats, and the real tray
applying a staged tag as the owner's and undoing it. The page's functions are cut out of factotum/web/app.js by name and run in node on its
stdin; the names are drawn from the payload, never hard-coded."""
import json
import re
import subprocess

import pytest
from fastapi.testclient import TestClient

from conftest import task
from factotum import tags
from factotum.api import create_app
from factotum.db import connect, upsert_task
from test_aloud_page import JS, NODE, _fn

BAD = "<img src=x onerror=alert(1)> & \"q\""


def _const(name):
    m = re.search(rf"\n  (?:const|let) {name} = .*", JS)
    assert m, name
    return m.group(0)


CONSTS = ("TAG_WORD", "TAG_LISTS", "tagSame", "STATS_WORD", "TIME_WORD", "TIME_KEYS", "DROP_WORD", "stv", "tgs")
FUNCS = ("tagNames", "tagListSaid", "tagStagedWords", "tagsSaid", "tagsTagged", "tagsStaged", "tagsHtml", "tagPick", "stageKey", "changeWords",
         "stageChange", "stageExtra", "detailAsyncHtml", "historyWords", "fieldSaid", "timeSaid", "batchLine", "batchDigest", "statsSettingsHtml",
         "statsCanvasLine", "statsFill", "tagsSettingsHtml", "tagsState")

HARNESS = r"""
const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const staged = new Map(), detailCache = new Map();
let renders = 0, trays = 0; const toasts = [];
const render = () => { renders++; }, syncTray = () => { trays++; }, persistStaged = () => { trays++; }, chipLeft = () => {}, toast = m => { toasts.push(m); };
const rewrittenHtml = () => '', linkedListHtml = () => '', nearbyHtml = () => '', taskHandoffsHtml = () => '';
const draft = { tagName: '', tagDesc: '' };
const linkTasks = esc, tref = n => 'Task-' + n, isNote = () => false, rippleNoted = () => false, textOf = v => v == null ? '' : String(v);
const logLinkWords = () => null, QUIET_NONE = 0, fmtWhen = s => s;
// a pick's elements: a select, or the checkboxes of one group
let boxes = [];
const document = { querySelectorAll: sel => boxes.filter(b => sel === `[data-tag-pick="${b.dataset.tagPick}"]`) };
const LISTS = {
  type: [{ key: 'writing', name: 'Writing' }, { key: 'study', name: 'Study & <b>' }],
  skill: [{ key: 'python', name: 'Python' }, { key: 'sql', name: 'SQL' }],
  signal: [{ key: 'decided', name: 'Decided' }, { key: 'led', name: 'Led others' }],
};
const PAYLOAD = (now, gone) => ({ id: 5, name: 'n', status: 'open', tags: { lists: LISTS, now: Object.assign({
  type: { keys: [], set: false, by: null, earlier: false }, skill: { keys: [], set: false, by: null, earlier: false }, signal: { keys: [], set: false, by: null, earlier: false } }, now || {}),
  gone: Object.assign({ type: [], skill: [], signal: [] }, gone || {}) } });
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


def test_the_block_draws_each_list_for_an_open_and_a_closed_task():
    r = _run(r"""
const bad = %s;
LISTS.skill[0].name = bad;
const p = PAYLOAD({ type: { keys: ['writing'], set: true, by: 'model', earlier: true }, skill: { keys: ['python', 'old'], set: true, by: 'owner', earlier: false } }, { skill: ['old'] });
detailCache.set(5, p);
out.open = detailAsyncHtml(5);
detailCache.set(6, Object.assign({}, p, { id: 6, status: 'done' }));
out.closed = detailAsyncHtml(6);
out.review = detailAsyncHtml(5, true);
out.none = tagsHtml({ id: 5 }, undefined, {});
LISTS.skill = [];
out.noSkills = tagsHtml({ id: 5 }, PAYLOAD().tags, {});
""" % json.dumps(BAD))
    h = r["open"]
    assert "<img" not in h and "&lt;img src=x onerror=alert(1)&gt;" in h
    assert 'data-tag-chip="type:writing"' in h and 'data-tag-pick="5|type"' in h and "None fits" in h
    assert h.count('type="checkbox"') == 4 and 'data-tag-pick="5|skill"' in h and 'data-tag-pick="5|signal"' in h
    assert 'title="no longer in your list"><s>old</s>' in h
    assert "set by you" in h and "tagged with an earlier version of your lists" in h and "Not tagged yet" in h
    assert "Kind of work" in h and "Skills" in h and "Signals" in h
    assert r["closed"].count('data-tags="6"') == 1 and 'data-tag-pick="6|type"' in r["closed"]
    assert "data-tags" not in r["review"] and r["none"] == ""
    assert "No skills in your list yet. Settings → Stats suggests some." in r["noSkills"] and 'data-tag-pick="5|skill"' not in r["noSkills"]


def test_a_pick_stages_one_row_per_list_and_the_servers_set_removes_it():
    r = _run(r"""
detailCache.set(5, PAYLOAD({ skill: { keys: ['python'], set: true, by: 'model', earlier: false } }));
const sel = { tagName: 'SELECT', value: 'study', dataset: { tagPick: '5|type' } };
tagPick(sel);
boxes = [{ tagName: 'INPUT', checked: true, value: 'python', dataset: { tagPick: '5|skill' } }, { tagName: 'INPUT', checked: true, value: 'sql', dataset: { tagPick: '5|skill' } }];
tagPick(boxes[0]);
out.rows = [...staged.entries()];
out.staged = tagsStaged(5);
out.html = detailAsyncHtml(5);
boxes[1].checked = false; tagPick(boxes[1]);
out.afterBack = [...staged.keys()];
sel.value = ''; tagPick(sel);
out.end = [...staged.keys()];
out.renders = renders;
""")
    keys = [k for k, _ in r["rows"]]
    assert keys == ["5:tags:type", "5:tags:skill"]
    assert r["rows"][0][1] == {"task_id": 5, "op": "tag", "fields": {"lists": {"type": ["study"]}}, "label": "kind: Study & <b>"}
    assert r["rows"][1][1]["fields"] == {"lists": {"skill": ["python", "sql"]}} and r["rows"][1][1]["label"] == "skills: Python, SQL"
    assert r["staged"] == {"type": ["study"], "skill": ["python", "sql"]} and r["html"].count("staged</span>") == 2
    assert r["afterBack"] == ["5:tags:type"] and r["end"] == []


def test_stage_key_and_words():
    r = _run(r"""
detailCache.set(5, PAYLOAD());
out.key = stageKey({ task_id: 5, op: 'tag', fields: { lists: { signal: ['led'] } } });
out.words = changeWords({ task_id: 5, op: 'tag', fields: { lists: { signal: ['led', 'zzz'], skill: [] } } });
""")
    assert r["key"] == "5:tags:signal" and r["words"] == "skills: none · signals: Led others, zzz"


def test_history_and_the_log_say_tags_in_words():
    r = _run(r"""
detailCache.set(5, PAYLOAD());
const ch = (new_, old) => ({ field: 'tags', old: old || {}, new: new_, source: 'tagging', task_id: 5 });
out.hist = historyWords(ch({ type: ['writing'], skill: ['python', 'ghost'], signal: [] }, { type: [] }), 5);
out.fs = fieldSaid(ch({ type: [] }));
const b = (src, n) => ({ id: 1, source: src, cause: {}, changes: Array.from({ length: n }, (_, i) => ({ task_id: 10 + i, task_name: 'T' + i, field: 'tags', new: { type: ['writing'] }, old: {} })) });
out.line = batchLine(b('tagging', 12));
out.one = batchLine(b('tagging', 1));
out.digest = batchDigest(b('tagging', 2));
out.owner = batchLine(b('ui', 1));
""")
    assert r["hist"] == "Tags: kind: Writing; skills: Python, ghost; signals: none."
    assert r["fs"] == "tags: kind: none"
    assert r["line"] == "12 tasks tagged" and r["one"] == "1 task tagged" and r["owner"] == "Task-10 tags"
    assert "2 tasks tagged" in r["digest"] and "tags: kind: Writing" in r["digest"]
    for k in ("hist", "fs", "line", "one"):
        assert "{" not in r[k] and "[" not in r[k] and '"' not in r[k], k
    assert "{" not in r["digest"] and "[" not in r["digest"]
    assert "tagging: 'tagging'" in JS and "'tagging': 'tagging', 'tags': 'tagging'" in JS


def test_the_switch_is_in_settings_stats():
    r = _run(r"""
out.on = statsSettingsHtml({ effective: { 'claude.tagging.enabled': true, 'stats.time.ask': true } }, TIME_WORD);
out.off = statsSettingsHtml({ effective: { 'claude.tagging.enabled': false } }, TIME_WORD);
""")
    on, off = r["on"], r["off"]
    assert 'data-key="claude.tagging.enabled"' in on and "Tag new tasks" in on and "About fifteen minutes after a task arrives" in on
    chk = lambda h: re.search(r'<input type="checkbox" id="s-claude.tagging.enabled"[^>]*>', h).group(0)  # noqa: E731
    assert "checked" in chk(on) and "checked" not in chk(off)
    assert on.index('data-key="stats.time.ask"') < on.index('data-key="claude.tagging.enabled"') < on.index("st-canvas-days")


def test_a_follow_up_cards_task_details_hold_no_tags():
    """The follow-up card's "Show the task" (followTaskHtml, data-fdetail) draws the task read-only: no tag chips, pickers or counted
    signals, on its first draw (detailAsyncHtml(id, true)) and when the details arrive again (swapDetail treats [data-fdetail] like
    Review's editor)."""
    if NODE is None:
        pytest.skip("node is not installed")
    extra = r"""
const followTaskOpen = () => true, whereHtml = () => '', factsHtml = () => '', historyHtml = () => '', taskFindingsHtml = () => '';
const wireDetail = () => {}, wireCards = () => {}, wireBadges = () => {}, byId = () => null, linkChipsHtml = () => '', view = t => t;
"""
    code = "\n".join(_const(c) for c in CONSTS + ("FOLLOW_WORD",)) + "\n" + "\n".join(_fn(f) for f in FUNCS + ("followTaskHtml", "swapDetail"))
    body = r"""
const out = {};
const p = PAYLOAD({ type: { keys: ['writing'], set: true, by: 'model', earlier: false } });
p.tags.counted = ['c_own', 'c_by_hand'];
detailCache.set(5, p);
out.first = followTaskHtml({ key: 'f:took:5', item: { about: { id: 5 } } });
out.opened = detailAsyncHtml(5);
const el = { innerHTML: '', closest: sel => (sel === '[data-rvedit], [data-fdetail]' ? {} : null) };
document.querySelectorAll = sel => (sel === '#panel [data-dlinks="5"]' ? [el] : []);
swapDetail(5);
out.swapped = el.innerHTML;
require('fs').writeSync(1, JSON.stringify(out) + '\n');
"""
    got = subprocess.run([NODE, "-"], input=HARNESS + extra + code + body, capture_output=True, text=True, timeout=30)
    assert got.returncode == 0, got.stderr[-3000:]
    r = json.loads(got.stdout.strip().splitlines()[-1])
    assert 'data-fdetail="5"' in r["first"] and "data-tags" not in r["first"] and "data-tag-counted" not in r["first"]
    assert "data-tags" not in r["swapped"] and "data-tag-" not in r["swapped"]
    assert 'data-tags="5"' in r["opened"] and 'data-tag-counted="c_own"' in r["opened"]      # the same task opened elsewhere has them


def test_a_staged_tag_applies_through_the_tray_as_the_owners(cfg, tmp_path):
    cfg["taxonomy"]["skills"] = [{"key": "python", "name": "Python", "description": "Python code."}]
    client = TestClient(create_app(cfg, db_path=str(tmp_path / "a.db")))
    c = connect(tmp_path / "a.db")
    upsert_task(c, task(id=5, name="t5"))
    c.commit()
    e = {"task_id": 5, "op": "tag", "fields": {"lists": {"skill": ["python"]}}, "label": "skills: Python"}
    r = client.post("/api/tray/ops", json={"ops": [{"put": "5:tags:skill", "entry": e}, {"put": "5:tags:type", "entry": {"task_id": 5, "op": "tag", "fields": {"lists": {"type": ["writing"]}}, "label": "kind: Writing"}}]})
    assert r.status_code == 200 and {x[0] for x in r.json()["entries"]} == {"5:tags:skill", "5:tags:type"}
    res = client.post("/api/tray/apply", json={"source": "ui"}).json()
    assert res["applied"] == 2 and res["skipped"] == []
    rows = c.execute("SELECT list, key, by FROM task_tags WHERE task_id = 5 ORDER BY list").fetchall()
    assert [tuple(x) for x in rows] == [("skill", "python", "owner"), ("type", "writing", "owner")]
    t = client.get("/api/tasks/5").json()
    assert t["tags"]["now"]["skill"]["by"] == "owner" and t["tags"]["now"]["type"]["keys"] == ["writing"]
    assert [h["field"] for h in t["history"]["entries"] if h["field"] == "tags"] == ["tags", "tags"]
    u = client.post(f"/api/batches/{res['batch_id']}/undo", json={}).json()
    assert u.get("undone") is not False and u.get("restored", 1) >= 1
    assert c.execute("SELECT COUNT(*) FROM task_tags WHERE task_id = 5").fetchone()[0] == 0
    assert tags.of_task(c, cfg, 5)["now"]["skill"]["set"] is False
