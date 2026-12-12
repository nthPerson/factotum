"""The suggested link's question on Review's page (2026-11-29): the block above the note box and the decisions, a full sentence that
names both tasks, Link and Not related, Link… a page toggle (no press) over the five ways of linking, the staged line with Remove on either
task's card, the help line and the toasts that say what Keep does. The entries' options are the server's own (`review_pass.options`); the
page's functions are cut out of factotum/web/app.js by name and run in node on its stdin. A card without a suggested link is drawn as the page
drew it at bf6c09d, before this change, byte for byte (rendered from that commit when git has it, and pinned as a literal)."""
import functools
import json
import re
import subprocess
from datetime import date
from pathlib import Path

import pytest

from factotum import review_decide, review_pass as P
from test_aloud_page import JS, NODE, _fn

ROOT = Path(__file__).resolve().parent.parent
BASE = "bf6c09d"                     # the page before the suggested link's question moved
TODAY = date(2026, 11, 29)
BAD = "<b>bold</b> & \"q\" $&"
FORBIDDEN = {"blocked", "dependency"}
NEW_FUNCS = ("linkWaysOpen", "linkWaysToggle", "linkWaysReveal", "linkStagedHtml", "linkUnstage", "linkKeepCase", "linkAnswered",
             "linkShift", "linkShiftedAt", "linkTaskOpen", "linkTaskButton", "linkTaskToggle", "linkTaskHtml", "keepLinkProv")


@functools.lru_cache(maxsize=1)
def _base_js():
    """factotum/web/app.js as it was at BASE, or None when git cannot read it (a copy without the history)."""
    try:
        got = subprocess.run(["git", "show", f"{BASE}:factotum/web/app.js"], cwd=ROOT, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    return got.stdout if got.returncode == 0 and "function taskItemHtml(" in got.stdout else None


def _cut(src, name):
    m = re.search(rf"\n  (async )?function {name}\(", src)
    if not m:
        return None
    i = m.start() + 1
    ends = [x for x in (src.find("\n  function ", i + 1), src.find("\n  async function ", i + 1), src.find("\n  window.", i + 1),
                        src.find("\n  // ", i + 1)) if x > 0]
    return src[i:min(ends)]


def _const(src, name):
    m = re.search(rf"\n  const {name} = .*", src)
    return m.group(0) if m else None


def _task(tid, name):
    return {"id": tid, "name": name, "status": "open", "project": "Garden", "due": None, "hard": 0, "effort": "S", "mentions": 1,
            "score": 3, "why_now": "it was named", "context": "", "top_rank": None, "longterm": 0, "source": "manual", "source_link": None}


def _sugg(E, other, kind, dir_="out", name="Hand in the report", why="Its text names the other task"):
    return {"evidence_id": E, "kind": kind, "other": other, "other_name": name, "dir": dir_, "why": why, "keep": None}


PLANNER = {"id": 40, "label": "Set the due date to Friday", "reason": "the planner says so", "by": "planner",
           "change": {"op": "set", "fields": {"due": "2026-12-04"}}}
REC = {"label": "Keep it", "basis": "nothing changed since", "steps": ["keep"]}


def _entry(tid, name, sugs=(), evidence=(), rec=None, bare=False):
    item = {"key": f"t:{tid}", "task": _task(tid, name), "primary": "link_suggested" if sugs else "planner",
            "reasons": ["link_suggested"] if sugs else ["planner"], "flags": {}, "texts": {}, "evidence": list(evidence)}
    if not bare:
        item["link_suggestions"] = list(sugs)
    return {"key": f"t:{tid}", "kind": "task", "state": "waiting", "item": item, "options": P.options(item, rec, [], TODAY),
            "recommendation": rec, "rec_held": None, "later_choices": [{"id": "fri", "label": "Friday"}],
            "staged": {"decision": None, "beside": []}}


ENTRIES = {
    "any": _entry(12, "Draft the talk", [_sugg(9, 34, "any")]),
    "any_in": _entry(34, "Hand in the report", [_sugg(9, 12, "any", "in", "Draft the talk")]),
    "step_out": _entry(12, "Draft the talk", [_sugg(9, 34, "part_of")]),
    "step_in": _entry(12, "Draft the talk", [_sugg(9, 34, "part_of", "in")]),
    "wait_out": _entry(12, "Draft the talk", [_sugg(9, 34, "waits_on")]),
    "wait_in": _entry(12, "Draft the talk", [_sugg(9, 34, "waits_on", "in")]),
    "same": _entry(12, "Draft the talk", [_sugg(9, 34, "same_as")]),
    "two": _entry(12, "Draft the talk", [_sugg(9, 34, "any"), _sugg(10, 56, "any", name="Book the room"), _sugg(11, 78, "part_of", name="Print the slides")]),
    "bad": _entry(12, "Draft the talk", [_sugg(9, 34, "any", name=BAD, why=BAD)]),
    "plain": _entry(12, "Draft the talk", [], evidence=[PLANNER], rec=REC),
    "bare": _entry(12, "Draft the talk", [], bare=True),
    "next": _entry(77, "Water the beds"),
}

CONSTS = ("esc", "REASON_CLS", "recRing", "suggestionKeep", "RV_SETTLE_MS", "RV_FREE", "rvSettles", "args0", "LINK_WORD", "LINK_WAYS")
FUNCS = ("taskItemHtml", "stagedBannerHtml", "reasonText", "recHtml", "linkSuggestionsHtml", "suggestionStaged", "mailAboutHtml",
         "defaultKeep", "reviewOptions", "reviewCurrent", "reviewRun", "decideOn", "takeBack", "passAhead", "discardStaged") + NEW_FUNCS

HARNESS = r"""
const calls = [], toasts = [], moves = [];
let renders = 0, syncs = 0;
let answer = () => ({});
const api = async (path, opts) => { const body = opts && opts.body ? JSON.parse(opts.body) : null; calls.push([path, body]); return answer(path, body); };
const settle = async () => { for (let i = 0; i < 10; i++) await new Promise(r => setImmediate(r)); };
const staged = new Map(), tray = { busy: Promise.resolve(), meta: new Map(), base: new Map() };
const ui = { rvSay: false, rvNotes: {}, laterOpen: false, datePick: false, rvList: false, tab: 'review', rvEdit: false, ctxOpen: null, trayOpen: false, trayOff: new Set() };
let rp = { view: null, back: null, inflight: 0, said: '', drawnAt: 0 };
const toast = s => { toasts.push(s); }, render = () => { renders++; }, syncTray = () => { syncs++; }, persistStaged = () => syncTray();
const navHtml = () => '<nav></nav>', rvnavHtml = () => '<rvnav></rvnav>';
const trayKey = k => k, cardProv = () => [], deviceLabel = () => 'dev', chipLeft = () => {};
const passAnswer = () => {}, trayAnswer = () => {}, traySig = () => '', trayMetaSig = () => '', trayRedraw = () => {}, trayPoll = () => {};
const passMove = id => { moves.push(id); };
const data = { today: '2026-11-29' };
let phone = false; const scrolls = [], looked = [];
const PHONE = () => phone, innerHeight = 800, window = { scrollBy: (x, y) => scrolls.push([x, y]) };
const rect = (top, bottom, height) => ({ getClientRects: () => [1], getBoundingClientRect: () => ({ top, bottom, height }) });
const document = { querySelector: q => { looked.push(q); return q.endsWith('.lqways') ? rect(700, 980, 280) : q.endsWith('.rvbar') ? rect(740, 800, 60) : null; } };
const view = t => t, isOpenRow = () => true, OUTCOME_MAX = 300, isoPlus = () => '2026-11-30', nameOf = () => null;
const evidenceLinesHtml = () => '<evl></evl>', reviewSubHtml = x => `<sub ${x.id}>`, sinceHtml = () => '<since></since>', rvEditHtml = () => '<rvedit></rvedit>';
const dueForm = id => `<due ${id}>`, planFormHtml = id => `<plan ${id}>`, reminderForm = id => `<rem ${id}>`, reviewPlaceHtml = id => `<place ${id}>`;
const sayHtml = () => '<say></say>', rippleLineHtml = () => '<ripple></ripple>';
const decisionProv = (tid, kind) => ({ task_id: tid, op: kind, fields: {}, label: kind });
function pass(cur, ahead, list) { return { id: 1, rev: 1, state: 'item', cursor_key: cur.key, current: cur, ahead: ahead || null, list: list || [], counts: { items: 2, left: 2, position: 1 }, labels: {} }; }
const ENTRY = %s;
const card = k => { rp.view = pass(ENTRY[k], ENTRY.next); return taskItemHtml(ENTRY[k], rp.view); };
"""


def _run(body, src=None):
    """Run `body` in node over the page's functions cut from `src` (the page now, or BASE's text); a name the source does not have is
    left out (the base has none of this change's functions)."""
    if NODE is None:
        pytest.skip("node is not installed")
    src = JS if src is None else src
    funcs = [f for f in (_cut(src, n) for n in FUNCS) if f]
    consts = [c for c in (_const(src, n) for n in CONSTS) if c and c not in "".join(funcs)]      # a const cut with a function stays there
    script = (HARNESS % json.dumps(ENTRIES) + "\n".join(consts) + "\n" + "\n".join(funcs) + "\n(async () => {\nconst out = {};\n" + body
              + "\nrequire('fs').writeSync(1, JSON.stringify(out) + '\\n');\n})().then(() => process.exit(0), e => { console.error(e && e.stack || e); process.exit(1); });\n")
    got = subprocess.run([NODE, "-"], input=script, capture_output=True, text=True, timeout=30)
    assert got.returncode == 0, got.stderr[-3000:]
    return json.loads(got.stdout.strip().splitlines()[-1])


def _opts(h, suffix=None):
    o = re.findall(r'data-opt="([\w:-]+)"', h)
    return [x for x in o if x.endswith(suffix)] if suffix else o


T34 = '<span class="code">Task-34</span> Hand in the report'
# 2026-12-11, on purpose: Keep on a card with a suggested link of no known kind (`any`) now settles it as "leave unlinked" (the rule stages
# e:<E> dismissed beside the Keep), so for such a link the words that said Keep leaves it waiting were wrong and were reworded. A link of a
# known kind (part_of, waits_on, same_as) still waits after Keep, so its words are the old ones, verbatim (KEEP_SETTLES = ("any",) on the server).
KEEP_LINE = "Keep leaves them unlinked and does not ask again; you can still link them by hand."
KEEP_LINE_WAITS = "Keep leaves this question open: the card comes back until it is answered."
HELP_OLD = "Keep = no change; the item will not be asked about again until something changes."
HELP_NEW = "Keep = no change; this card has a suggested link, and Keep leaves the two tasks unlinked and does not ask again."
HELP_WAITS = "Keep = no change; this card has a suggested link, and Keep leaves it waiting: the card comes back until you answer it."
SETTLED = "Link staged · press Apply in the tray to save it"
KEPT = "Kept · left unlinked, and the suggested link is not asked again"
KEPT_WAITS = "Kept · the suggested link still waits, so this card comes back after Apply"
KEPT_ROW = "not linked to Task-{n}"                     # the label of the row the rule's Keep stages per suggestion (e:<E>, dismissed)
OPEN34 = '<button class="btn small lqopen" data-ltask="9" data-lother="34" aria-expanded="false" aria-label="Open Task-34">Open</button>'

# What BASE drew (captured from `git show bf6c09d:factotum/web/app.js` with this file's harness).
SAME_AS_BLOCK = ('<div class="extra lsug"><span class="chip">Suggested link</span><span>Same task as <span class="code">Task-34</span> Hand in the '
                 'report?</span><button class="btn small primary" data-opt="merge:9">Merge into 12</button><button class="btn small" '
                 'data-opt="not_related:9">Not the same</button><span class="hint">— Its text names the other task</span></div>')
PLAIN_CARD = (
    '<div class="review">\n'
    '      <nav></nav>\n'
    '      <div class="card" data-id="12" data-key="t:12">\n'
    '        \n'
    '        <div class="why warn">planner</div>\n'
    '        <evl></evl>\n'
    '        <h2>Draft the talk</h2>\n'
    '        <div class="sub" data-rvsub="12"><sub 12></div>\n'
    '        <since></since>\n'
    '        <p data-rvwhy="12">it was named</p>\n'
    '        <div class="rvedit-bar"><button class="btn small" data-rv-edit aria-expanded="false">✎ Edit this task</button><span class="hint">name, text, date, project, effort, who, links</span></div>\n'
    '        \n'
    '        <div class="rvrec"><span class="lead">Suggested answer</span><button class="btn rec" data-opt="rec" title="Stage the suggested answer (a); nothing is written until Apply">Keep it<kbd>a</kbd></button><span class="basis">nothing changed since</span></div>\n'
    '        <textarea id="rv-note" rows="2" placeholder="Optional note · Done or Drop: the outcome (up to 300 characters) · Keep or Later: added to the text"></textarea>\n'
    '        <div class="links"></div>\n'
    '        <div class="rvbar"><rvnav></rvnav><div class="big"><button class="done" data-opt="done">Done <kbd>d</kbd></button><button class=" recd" data-opt="keep">Keep <kbd>k</kbd></button><button class="later" data-opt="later">Later <kbd>s</kbd></button><button class="drop" data-opt="drop">Drop <kbd>x</kbd></button></div></div>\n'
    '        <div class="later-menu "><span class="hint">Comes back on:</span><button class="btn small" data-opt="until:fri">Friday</button><button class="btn small" data-opt="pickdate">📅 Pick a date…</button></div>\n'
    '        \n'
    '        <div class="extra"><span class="chip">Planner suggests</span><span>Set the due date to Friday <span class="hint" style="margin:0">— the planner says so</span></span><button class="btn small primary" data-opt="accept:40">Accept</button><button class="btn small" data-opt="dismiss:40">Dismiss</button></div>\n'
    '        \n'
    '        <div class="extra"><button class="btn small" data-opt="pin" aria-pressed="false">★ Pin to Top</button><button class="btn small" data-opt="longterm" aria-pressed="false">Mark long-term (never fades)</button><due 12><plan 12><rem 12></div>\n'
    '        <place 12>\n'
    '        <say></say>\n'
    '      </div>\n'
    '      <div class="note">Next leaves an item undecided: it comes round again after the last, and is in Review next time. Keep = no change; the item will not be asked about again until something changes. Later = hidden until the date you pick, then back in Review and Today. Decisions stage into the tray; Apply writes them all at once.</div></div>'
)


def test_the_block_stands_above_the_decisions():
    r = _run("out.any = card('any'); out.same = card('same'); out.step = card('step_out');")
    for k, h in r.items():
        i = h.index('class="extra lsug')
        assert i < h.index('id="rv-note"') < h.index('class="rvbar"'), k
        assert h.rindex('class="extra lsug') < h.index('id="rv-note"'), k              # no block after the planner's lines any more
        line, other = (KEEP_LINE, KEEP_LINE_WAITS) if k == "any" else (KEEP_LINE_WAITS, KEEP_LINE)
        assert h.count(line) == 1 and h.index(line) < h.index('id="rv-note"') and other not in h, k
        assert '<span class="chip">Suggested link</span>' in h and "— Its text names the other task" in h, k


def test_a_kind_any_block_offers_link_and_not_related_and_link_opens_the_ways():
    r = _run("""
out.closed = card('any');
const r0 = renders;
linkWaysToggle('t:12', 9);
out.posts0 = calls.length; out.drawn = renders - r0; out.toasts0 = toasts.length;
out.open = card('any');
linkWaysToggle('t:12', 9); out.shut = card('any');
linkWaysToggle('t:12', 9); out.reopened = card('any');
rp.drawnAt = 200; out.moved = taskItemHtml(ENTRY.any, rp.view);
rp.drawnAt = 0; out.next = taskItemHtml(ENTRY.next, pass(ENTRY.next));
out.bad = card('bad');
""")
    c, o = r["closed"], r["open"]
    assert "Is this task linked to " + T34 + "?" in c
    assert '<button class="btn small primary" data-lways="9" aria-expanded="false">Link…</button>' in c
    assert '<button class="btn small" data-opt="not_related:9">Not related</button>' in c
    assert _opts(c, ":9") == ["not_related:9"] and "How are they linked?" not in c       # no way and no link:9 while closed
    assert re.search(r"<button[^>]*data-lways[^>]*>", c).group(0).find("data-opt") < 0       # the toggle is no Review option
    assert r["posts0"] == 0 and r["toasts0"] == 0 and r["drawn"] == 1                     # nothing sent: only drawn again
    assert 'data-lways="9" aria-expanded="true">Link…</button>' in o and "How are they linked?" in o
    assert _opts(o, ":9") == ["not_related:9", "step:9", "has_step:9", "waits:9", "frees:9", "same:9"]
    for w in ("This task is a step of Task-34", "Task-34 is a step of this task", "This task waits on Task-34",
              "Task-34 waits on this task", "They are the same task (merge)"):
        assert f">{w}</button>" in o, w
    ways = [x for x in ENTRIES["any"]["options"] if x["kind"] == "way"]
    assert len(ways) == 5 and all(f'data-opt="{x["id"]}">{x["label"]}</button>' in o for x in ways)   # the server's ids and words
    assert "link:9" not in _opts(o)                                                       # Link… never sends link:9 on kind any
    assert "How are they linked?" not in r["shut"] and "How are they linked?" in r["reopened"]
    assert "How are they linked?" not in r["moved"]                                       # another item drawn closes it
    assert "lsug" not in r["next"]
    b = r["bad"]
    assert "<b>bold</b>" not in b and "&lt;b&gt;bold&lt;/b&gt; &amp; &quot;q&quot; $&amp;" in b
    assert "Is this task linked to <span class=\"code\">Task-34</span> &lt;b&gt;bold&lt;/b&gt; &amp; &quot;q&quot; $&amp;?" in b
    au = _fn("aloudCounts")
    assert "t.closest('[data-opt]')" in au                                               # Review aloud counts only [data-opt] presses


def test_a_way_sends_its_id_and_is_held_by_the_settle_guard():
    r = _run("""
const e = ENTRY.any; rp.view = pass(e, ENTRY.next); rp.drawnAt = 100;
linkWaysToggle('t:12', 9);
const h = taskItemHtml(e, rp.view);
out.guard = [...h.matchAll(/data-opt="([\\w:]+)"/g)].map(m => m[1]).filter(o => o.endsWith(':9')).map(o => [o, rvSettles(o, true)]);
answer = () => ({ keys: ['34:l12'], said: 'x', tray: null, pass: pass(e) });
for (const w of ['has_step:9', 'frees:9', 'step:9', 'waits:9', 'same:9']) { rp.view = pass(e, ENTRY.next); const pr = reviewRun(w); out[w] = staged.get('e:9') || null; await pr; await settle(); staged.clear(); }
out.posts = calls.filter(c => c[0] === '/api/review/decide').map(c => c[1]);
calls.length = 0; rp.view = pass(e, ENTRY.next); await reviewRun('link:9'); await settle(); out.link = calls.length;
""")
    assert [o for o, _ in r["guard"]] == ["not_related:9", "step:9", "has_step:9", "waits:9", "frees:9", "same:9"]
    assert all(held for _, held in r["guard"])                                           # held RV_SETTLE_MS after a draw, as the card's others
    assert [p["option"] for p in r["posts"]] == ["has_step:9", "frees:9", "step:9", "waits:9", "same:9"]
    assert all(p == {"key": "t:12", "option": p["option"], "args": {}, "device": "dev"} for p in r["posts"])
    assert r["has_step:9"]["op"] == "judge_evidence" and r["has_step:9"]["fields"] == {"evidence_id": 9, "verdict": "applied"}
    assert r["link"] == 0                                                                # link:9 on kind any is never sent
    assert "const RV_FREE = /^(?:say|list|next|back|first|continue|end|goto:)/;" in JS
    assert "panel.querySelectorAll('[data-lways]').forEach(b => b.onclick = () => linkWaysToggle(" in JS
    assert "has_step|waits|frees|" in _fn("reviewRun")


@pytest.mark.parametrize("k,q", [("step_out", "Is this task a step of " + T34 + "?"), ("step_in", "Is " + T34 + " a step of this task?"),
                                 ("wait_out", "Does this task wait on " + T34 + "?"), ("wait_in", "Does " + T34 + " wait on this task?")])
def test_the_known_kinds_ask_full_sentences_and_link_is_one_press(k, q):
    r = _run(f"""
out.h = card({json.dumps(k)});
answer = () => ({{ keys: ['k'], said: 'x', tray: null, pass: pass(ENTRY[{json.dumps(k)}]) }});
await reviewRun('link:9'); await settle();
out.posts = calls.filter(c => c[0] === '/api/review/decide').map(c => c[1].option);
""")
    h = r["h"]
    assert q in h and "data-lways" not in h and "How are they linked?" not in h
    assert '<button class="btn small primary" data-opt="link:9">Link</button><button class="btn small" data-opt="not_related:9">Not related</button>' in h
    assert _opts(h, ":9") == ["link:9", "not_related:9"]
    assert [o["id"] for o in ENTRIES[k]["options"] if o.get("evidence") == 9] == ["link:9", "not_related:9"]
    assert r["posts"] == ["link:9"]


def test_a_same_as_block_is_todays():
    """Moved on purpose 2026-12-11: the same_as block gains Open (before its why), as every suggested link block does; nothing else of it."""
    with_open = SAME_AS_BLOCK.replace('<span class="hint">', OPEN34 + '<span class="hint">')
    r = _run("out.h = card('same'); out.block = linkSuggestionsHtml(ENTRY.same.item, 't:12');")
    assert with_open in r["h"] and r["h"].count('class="extra lsug') == 1
    assert r["block"].startswith(with_open)
    old = _base_js()
    if old is not None:
        assert _run("out.block = linkSuggestionsHtml(ENTRY.same.item);", old)["block"] == SAME_AS_BLOCK


def test_two_blocks_toggle_alone():
    r = _run("""
out.closed = card('two');
linkWaysToggle('t:12', 10); out.ten = card('two');
linkWaysToggle('t:12', 9); out.nine = card('two');
""")
    c, ten, nine = r["closed"], r["ten"], r["nine"]
    assert c.count('class="extra lsug') == 3 and c.count(KEEP_LINE) == 1 and c.count(KEEP_LINE_WAITS) == 1
    assert c.index(KEEP_LINE) < c.index(KEEP_LINE_WAITS) < c.index('id="rv-note"')       # both cases: the any line first
    assert 'data-lways="9" aria-expanded="false"' in c and 'data-lways="10" aria-expanded="false"' in c
    assert "data-lways=\"11\"" not in c and 'data-opt="link:11"' in c                     # the known kind: Link is one press
    assert "Is this task a step of <span class=\"code\">Task-78</span> Print the slides?" in c
    assert 'data-lways="10" aria-expanded="true"' in ten and 'data-lways="9" aria-expanded="false"' in ten
    assert _opts(ten, ":10")[1:] == ["step:10", "has_step:10", "waits:10", "frees:10", "same:10"] and _opts(ten, ":9") == ["not_related:9"]
    assert ten.count("How are they linked?") == 2                                         # one group: its hint and its aria-label
    assert 'data-lways="9" aria-expanded="true"' in nine and 'data-lways="10" aria-expanded="false"' in nine
    assert _opts(nine, ":9")[1:] == ["step:9", "has_step:9", "waits:9", "frees:9", "same:9"] and _opts(nine, ":10") == ["not_related:10"]
    assert ">This task is a step of Task-56</button>" not in nine and ">This task is a step of Task-34</button>" in nine


def test_the_other_tasks_card_shows_the_staged_link():
    label = review_decide.change_words({"task_id": 34, "op": "link", "fields": {"kind": "part_of", "other": 12}})
    r = _run(f"""
staged.set('34:l12', {{ task_id: 34, op: 'link', fields: {{ kind: 'part_of', other: 12 }}, ev: 9, label: {json.dumps(label)} }});
staged.set('5', {{ task_id: 5, op: 'keep', fields: {{}}, label: 'kept' }});
staged.set('e:3', {{ task_id: 5, op: 'judge_evidence', fields: {{ evidence_id: 3, verdict: 'dismissed' }}, label: 'answered' }});
out.a = card('any'); out.b = card('any_in');
const s0 = syncs, r0 = renders;
linkUnstage(9);
out.left = [...staged.keys()]; out.synced = syncs - s0; out.drawn = renders - r0;
out.a2 = card('any'); out.b2 = card('any_in');
staged.set('e:9', {{ task_id: 12, op: 'judge_evidence', fields: {{ evidence_id: 9, verdict: 'dismissed' }}, label: 'not related to Task-34' }});
out.c = card('any_in'); linkUnstage(9); out.left2 = [...staged.keys()];
""")
    for k in ("a", "b"):
        h = r[k]
        assert f"<b>Staged: Task-34 {label}</b>" in h and '<button class="btn small" data-lunstage="9">Remove</button>' in h, k
        assert "Is this task linked" not in h and _opts(h, ":9") == [] and KEEP_LINE not in h and KEEP_LINE_WAITS not in h, k
        assert h.index("data-lunstage") < h.index('id="rv-note"') < h.index('class="rvbar"'), k   # in the question's place, above the decisions
        assert h.count("data-lunstage") == 1, k
        assert HELP_OLD in h, k
    assert r["left"] == ["5", "e:3"] and r["synced"] == 1 and r["drawn"] == 1             # every row of that answer, sent once
    for k in ("a2", "b2"):
        assert "Is this task linked to" in r[k] and "data-lunstage" not in r[k] and HELP_NEW in r[k], k
    assert "<b>Staged: Task-12 not related to Task-34</b>" in r["c"] and r["left2"] == ["5", "e:3"]
    assert "panel.querySelectorAll('[data-lunstage]').forEach(b => b.onclick = () => linkUnstage(" in JS
    assert "discardStaged(" in _fn("linkUnstage")


def test_the_help_line_changes_only_on_a_card_with_an_unanswered_suggestion():
    r = _run("""
out.any = card('any'); out.same = card('same'); out.step = card('step_out'); out.two = card('two'); out.plain = card('plain'); out.bare = card('bare');
staged.set('34:l12', { task_id: 34, op: 'link', fields: { kind: 'part_of', other: 12 }, ev: 9, label: 'x' }); out.answered = card('any');
""")
    assert HELP_NEW in r["any"] and HELP_OLD not in r["any"] and HELP_WAITS not in r["any"]
    for k in ("same", "step", "two"):                                                      # a known kind still waits (two: both cases)
        assert HELP_WAITS in r[k] and HELP_OLD not in r[k] and HELP_NEW not in r[k], k
    for k in ("plain", "bare", "answered"):
        assert HELP_OLD in r[k] and HELP_NEW not in r[k] and HELP_WAITS not in r[k], k


def test_keep_and_a_settling_link_toast_the_new_words():
    link = review_decide.SAID["link"]
    r = _run(f"""
const LINK = {json.dumps(link)};
const go = async (k, opt, said, state) => {{
  const e = ENTRY[k]; rp.view = pass(e, ENTRY.next); toasts.length = 0;
  answer = () => ({{ keys: ['x'], said, tray: null, pass: pass(ENTRY.next, null, [{{ key: e.key, state }}]) }});
  await reviewRun(opt); await settle(); return toasts.slice();
}};
out.keepLink = await go('any', 'keep', '', 'decided');
out.keepKnown = await go('step_out', 'keep', '', 'decided');
out.keepSame = await go('same', 'keep', '', 'decided');
out.keepBoth = await go('two', 'keep', '', 'decided');
out.keepPlain = await go('plain', 'keep', '', 'decided');
out.keepPlainSaid = await go('plain', 'keep', 'server words', 'decided');
out.settles = await go('any', 'has_step:9', LINK, 'answered');
out.settlesKnown = await go('step_out', 'link:9', LINK, 'answered');
out.stays = await go('any', 'step:9', LINK, 'waiting');
out.notRelated = await go('any', 'not_related:9', null, 'answered');
out.nopass = await (async () => {{ const e = ENTRY.any; rp.view = pass(e); toasts.length = 0; answer = () => ({{ keys: ['x'], said: LINK, tray: null, pass: null }}); await reviewRun('frees:9'); await settle(); return toasts.slice(); }})();
staged.set('34:l12', {{ task_id: 34, op: 'link', fields: {{}}, ev: 9, label: 'x' }});
out.keepAnswered = await go('any', 'keep', '', 'decided');
""")
    assert r["keepLink"] == [KEPT] and r["keepKnown"] == [KEPT_WAITS] and r["keepSame"] == [KEPT_WAITS]
    assert r["keepBoth"] == [KEPT_WAITS]                                                  # both cases: the card comes back, so it says so
    assert r["keepPlain"] == [] and r["keepPlainSaid"] == ["server words"]                # a card without one: the server's words, as before
    assert r["settles"] == [SETTLED] and r["settlesKnown"] == [SETTLED]
    assert r["stays"] == [link] and r["nopass"] == [link]                                 # not settled (or not known): today's words
    assert r["notRelated"] == []
    assert r["keepAnswered"] == []                                                        # the link already answered: Keep as before


PIN_LINE = '\n        <div class="extra"><button class="btn small" data-opt="pin"'


def _less_one_line(h):
    """BASE's card with the one template line it drew the link block on (empty here) taken out: the block and the staged line now stand
    above the note box, so the run of whitespace before the Pin / Long-term line is one "\n        " shorter. That run, once, and
    nothing else is all that may differ from what BASE drew (fix round 1, 2026-11-29: the ruling accepted it)."""
    assert h.count("\n        " + PIN_LINE) == 1
    return h.replace("\n        " + PIN_LINE, PIN_LINE)


def test_a_card_without_a_suggestion_is_drawn_as_before():
    body = "out.plain = card('plain'); out.bare = card('bare'); ui.laterOpen = true; ui.datePick = true; out.later = card('plain');"
    now = _run(body)
    assert _less_one_line(PLAIN_CARD) == now["plain"]
    assert HELP_OLD in now["plain"] and "lsug" not in now["plain"] and "data-lunstage" not in now["plain"]
    old = _base_js()
    if old is None:
        return
    was = _run(body, old)
    assert was["plain"] == PLAIN_CARD                                                     # the literal is what BASE drew, exactly
    assert {k: _less_one_line(v) for k, v in was.items()} == now


def test_the_words_are_the_servers_and_pass_the_forbidden_lists():
    r = _run("out.w = LINK_WORD; out.ways = LINK_WAYS;")
    w = r["w"]
    assert r["ways"] == list(P.WAYS)
    for n in P.WAYS:
        assert w[n] == P.WORDS["way_" + n], n
    assert (w["link"], w["linkMore"], w["notRelated"]) == (P.WORDS["link"], P.WORDS["link_more"], P.WORDS["not_related"])
    assert w["settled"] == SETTLED and w["kept"] == KEPT and w["keepLine"] == KEEP_LINE and w["keepHelp"] == HELP_NEW
    assert (w["keptWaits"], w["keepLineWaits"], w["keepHelpWaits"]) == (KEPT_WAITS, KEEP_LINE_WAITS, HELP_WAITS)
    assert w["settled"].startswith(review_decide.SAID["link"].split(" · ")[0])
    for v in w.values():
        assert not any(f in v.lower() for f in FORBIDDEN), v


def test_the_new_code_names_nothing_of_the_voice_controller():
    for name in NEW_FUNCS + ("linkSuggestionsHtml",):
        src = _fn(name)
        assert "aloud" not in src and "rvSettles" not in src and "RV_" not in src, name
        assert JS[:JS.index(f"\n  function {name}(")].rstrip().splitlines()[-1].lstrip().startswith("// "), name


def test_the_css_lays_out_the_question():
    css = (ROOT / "factotum" / "web" / "app.css").read_text(encoding="utf-8")
    for sel in (".card .lq ", ".card .lq .lqtop", ".card .lq .lqways", ".card .lqkeep", ".card .rvstaged.lqstaged"):
        assert sel in css, sel
    phone = css[css.index("/* The suggested link's question at a phone's width"):]
    phone = phone[:phone.index("\n}\n")]
    assert ".card .lq .lqtop { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); }" in phone
    assert ".card .lq .lqways { grid-template-columns: minmax(0, 1fr); }" in phone


def test_opening_the_ways_reveals_them_on_a_phone_and_closing_does_not():
    r = _run("""
phone = true; rp.view = pass(ENTRY.any, ENTRY.next); rp.drawnAt = 100;
linkWaysToggle('t:12', 9); out.open = scrolls.slice(); out.looked = looked.slice();
linkWaysToggle('t:12', 9); out.shut = scrolls.slice();
phone = false; linkWaysToggle('t:12', 9); out.desk = scrolls.slice();
""")
    assert r["open"] == [[0, 248]]                                       # 980 - (740 - 8): the ways' bottom clears the fixed bar
    assert r["looked"] == ["#panel .review .card .lqways", "#panel .review .card .rvbar"]
    assert r["shut"] == r["open"]                                        # closing scrolls nothing
    assert r["desk"] == r["open"]                                        # not on a desktop
    assert "if (ui.lWays) linkWaysReveal();" in _fn("linkWaysToggle")



def _wire_lines():
    """wire()'s two lines that take a [data-opt] press: the settle guard's, and the hold after a link answer reshaped the card."""
    got = [ln.strip() for ln in JS.splitlines() if ln.strip().startswith(("panel.querySelectorAll('[data-opt]').forEach(",
                                                                          "panel.querySelectorAll('.review .card [data-opt]').forEach("))]
    assert len(got) == 2
    return "\n".join(got)


def test_a_double_click_after_a_link_answer_never_lands_on_a_decision():
    """Final fix wave, finding 1: a way pressed collapses the tall block to its staged line on the SAME item, so the decisions move up under
    the pointer while rp.drawnAt stays; a decision (or any other card option the settle guard holds) within RV_SETTLE_MS of a link answer or
    Remove on the item in front is dropped, a move is not, and a card on which no link answer was pressed is unaffected."""
    r = _run("""
const made = new Map(), OPTS = ['has_step:9', 'not_related:9', 'done', 'keep', 'next', 'list'];
const panel = { querySelectorAll: () => OPTS.map(opt => { if (!made.has(opt)) made.set(opt, { dataset: { opt }, closest: () => ({}) }); return made.get(opt); }) };
function wireNow() { made.clear();
%s
}
const press = opt => made.get(opt).onclick();
const posted = () => calls.filter(c => c[0] === '/api/review/decide').map(c => c[1].option);
const e = ENTRY.any;
answer = () => ({ keys: ['k'], said: '', tray: null, pass: pass(e, ENTRY.next) });
rp.view = pass(e, ENTRY.next); rp.drawnAt = Date.now() - 5000;
wireNow(); press('has_step:9'); await settle();
wireNow(); press('done'); press('keep'); await settle();
out.inWindow = posted(); out.staged = [...staged.keys()];
press('list'); press('next'); await settle(); out.moves = moves.slice(); out.list = ui.rvList;
ui.lShift.at -= 400; wireNow(); press('done'); await settle(); out.after = posted();
calls.length = 0; staged.clear(); rp.view = pass(e, ENTRY.next);
staged.set('rel:34:part_of:12', { task_id: 34, op: 'link', fields: {}, ev: 9, label: 'is now part of Task-12' });
linkUnstage(9); wireNow(); press('keep'); await settle(); out.afterRemove = posted();
calls.length = 0; ui.lShift = { key: 't:12', at: Date.now() };
rp.view = pass(ENTRY.next); wireNow(); press('keep'); await settle(); out.otherCard = posted();
calls.length = 0; ui.lShift = null; rp.view = pass(ENTRY.plain, ENTRY.next); wireNow(); press('keep'); await settle(); out.plain = posted();
""" % _wire_lines())
    assert r["inWindow"] == ["has_step:9"] and r["staged"] == []          # Done and Keep inside 400 ms: nothing sent, nothing staged
    assert r["moves"] == ["next"] and r["list"] is True                   # a move and the list are taken, as the settle guard lets them
    assert r["after"] == ["has_step:9", "done"]                           # after 400 ms the decision is taken
    assert r["afterRemove"] == []                                         # Remove reshapes the card too
    assert r["otherCard"] == ["keep"] and r["plain"] == ["keep"]          # another item, or no link answer pressed: as before
    assert "if (sg) linkShift(key);" in _fn("reviewRun") and "linkShift(cur.key)" in _fn("linkUnstage")
    assert "const RV_FREE = /^(?:say|list|next|back|first|continue|end|goto:)/;" in JS


def test_the_staged_line_says_nothing_of_a_row_still_on_its_way():
    """Final fix wave, finding 2: while the answer is on its way the page's provisional row (its label "accepted") is not read out:
    "Staged · staging…" with no Remove; the server's row then reads as the tray does."""
    r = _run("""
const e = ENTRY.any; rp.view = pass(e, ENTRY.next);
let release; const held = new Promise(ok => { release = ok; });
answer = () => held.then(() => ({ keys: ['k'], said: '', tray: null, pass: pass(e, ENTRY.next) }));
const pr = reviewRun('has_step:9'); await settle();
out.flight = taskItemHtml(e, rp.view);
release(); await pr; await settle();
staged.set('rel:34:part_of:12', { task_id: 34, op: 'link', fields: { kind: 'part_of', other: 12 }, ev: 9, label: 'is now part of Task-12' });
out.server = taskItemHtml(e, rp.view);
""")
    f = r["flight"]
    assert '<div class="rvstaged lqstaged"><span class="what"><b>Staged · staging…</b></span></div>' in f
    assert "accepted" not in f and "data-lunstage" not in f and "Is this task linked" not in f
    assert "<b>Staged: Task-34 is now part of Task-12</b>" in r["server"] and 'data-lunstage="9">Remove</button>' in r["server"]


# ---------- 2026-12-11: Open on a suggested link, and Keep settles the link as "leave unlinked" ----------

PEEK = r"""
const detailCache = new Map(), detailBusy = new Set(), loaded = [];
const loadDetail = (id, before, peek) => { loaded.push([id, before === undefined ? null : before, !!peek]); detailBusy.add(id); };
const whereHtml = d => `<where ${d.id}>`, factsHtml = d => `<facts ${d.id}>`;
const detailAsyncHtml = (id, noTags) => `<async ${id} ${noTags}><a href="/t/5" data-open-task="5">Task-5</a><button class="btn small rm" data-unlink="34|part_of|5">Remove</button>`;
const historyHtml = id => `<hist ${id}><button class="btn small" data-hist-undo="3">Undo</button><button class="btn small" data-hist-more="34">Earlier</button>`;
Object.assign(globalThis, { detailCache, detailBusy, loadDetail, whereHtml, factsHtml, detailAsyncHtml, historyHtml });      // the page's names, seen by the cut functions
"""


def test_every_block_has_an_open_button_that_names_the_other_task():
    r = _run(PEEK + """
for (const k of ['any', 'any_in', 'step_out', 'step_in', 'wait_out', 'wait_in', 'same', 'two', 'bad']) out[k] = card(k);
""")
    for k in ("any", "step_out", "step_in", "wait_out", "wait_in", "same"):
        h = r[k]
        assert h.count(OPEN34) == 1, k                                                     # a real button, its accessible name names the task
        assert re.search(r"<button[^>]*data-ltask[^>]*>", h).group(0).find("data-opt") < 0, k   # no Review option: never a press, never sent
    assert 'data-ltask="9" data-lother="12" aria-expanded="false" aria-label="Open Task-12">Open</button>' in r["any_in"]
    two = r["two"]
    for e, n in ((9, 34), (10, 56), (11, 78)):
        assert f'data-ltask="{e}" data-lother="{n}" aria-expanded="false" aria-label="Open Task-{n}">Open</button>' in two, e
    assert OPEN34 in r["bad"]                                                              # the name is never in the label: only the number
    a = r["any"]
    assert a.index('data-opt="not_related:9"') < a.index("data-ltask") < a.index('id="rv-note"')      # beside the answers, above the decisions
    assert _opts(a, ":9") == ["not_related:9"]


def test_open_reads_the_task_with_peek_and_draws_it_read_only_in_the_card():
    r = _run(PEEK + """
const e = ENTRY.any; rp.view = pass(e, ENTRY.next); rp.drawnAt = 100;
ui.rvNotes['t:12'] = 'half a sentence'; staged.set('5', { task_id: 5, op: 'keep', fields: {}, label: 'kept' });
const before = JSON.stringify([...staged]), r0 = renders;
linkTaskToggle('t:12', 9, 34);
out.loaded = loaded.slice(); out.drawn = renders - r0; out.loading = card('any');
detailBusy.delete(34); detailCache.set(34, { id: 34, peeked: true });
out.open = card('any');
linkTaskToggle('t:12', 9, 34); out.shut = card('any'); out.loaded2 = loaded.length;
linkTaskToggle('t:12', 9, 34); out.reopened = card('any'); out.loaded3 = loaded.length;
rp.drawnAt = 200; out.moved = card('any');
rp.drawnAt = 100; detailCache.set(34, { id: 34, failed: 'no connection' }); ui.lTask = null;
linkTaskToggle('t:12', 9, 34); out.retry = loaded.slice(-1)[0]; out.failedGone = !detailCache.has(34);
detailBusy.delete(34); detailCache.set(34, { id: 34, missing: true }); out.missing = card('any');
detailCache.set(34, { id: 34, stale: true }); ui.lTask = null; linkTaskToggle('t:12', 9, 34); out.stale = loaded.slice(-1)[0];
out.calls = calls.length; out.toasts = toasts.length; out.moves = moves.slice(); out.note = ui.rvNotes['t:12'];
out.same = JSON.stringify([...staged]) === before; out.cursor = rp.view.cursor_key; out.shift = ui.lShift;
""")
    assert r["loaded"] == [[34, None, True]] and r["drawn"] == 1                           # GET /api/tasks/34?peek=1, through loadDetail
    assert r["calls"] == 0 and r["toasts"] == 0 and r["moves"] == []                       # nothing else sent, no move, no toast
    assert r["note"] == "half a sentence" and r["same"] and r["cursor"] == "t:12"          # what he typed, the tray and the cursor stay
    assert r["shift"]["key"] == "t:12"                                                      # the block reshaped: the decisions are held as after Link…'s answer
    assert '<p class="hint">Loading Task-34…</p>' in r["loading"]
    o = r["open"]
    assert 'aria-expanded="true" aria-label="Hide Task-34">Hide</button>' in o
    assert "<where 34>" in o and "<facts 34>" in o and "<async 34 true>" in o and "<hist 34>" in o   # the opened task's own functions, no tags
    assert 'data-open-task="5"' in o                                                        # a linked task still opens as anywhere else
    for gone in ("data-unlink", "data-hist-undo", "data-hist-more", "data-dlinks", "data-dhist", "data-fdetail"):
        assert gone not in o, gone                                                          # reads only: no Remove, no Undo, no swap target
    assert o.index("data-ltask") < o.index("<where 34>") < o.index('id="rv-note"')
    assert "<where 34>" not in r["shut"] and 'aria-expanded="false"' in r["shut"] and r["loaded2"] == 1
    assert "<where 34>" in r["reopened"] and r["loaded3"] == 1                              # held: not read again
    assert "<where 34>" not in r["moved"]                                                   # another item drawn closes it
    assert r["retry"] == [34, None, True] and r["failedGone"]                               # a failed read is asked again, with peek
    assert "Could not load Task-34 (404)." in r["missing"]
    assert r["stale"] == [34, None, True]


def test_open_is_wired_outside_the_review_options_and_the_guard_is_unchanged():
    assert "panel.querySelectorAll('[data-ltask]').forEach(b => b.onclick = () => linkTaskToggle(b.closest('.card').dataset.key, +b.dataset.ltask, +b.dataset.lother));" in JS
    assert "const RV_FREE = /^(?:say|list|next|back|first|continue|end|goto:)/;" in JS
    t = _fn("linkTaskToggle")
    assert "loadDetail(id, undefined, true)" in t and "linkShift(key)" in t and "api(" not in t
    assert "?peek=1" in _fn("loadDetail")


def test_keep_stages_the_leave_unlinked_rows_at_the_click_and_the_staged_line_reads_them():
    r = _run("""
const e = ENTRY.two; rp.view = pass(e, ENTRY.next);
let release; const held = new Promise(ok => { release = ok; });
answer = () => held.then(() => ({ keys: ['12', 'e:9', 'e:10'], said: '', tray: null, pass: pass(ENTRY.next) }));
const pr = reviewRun('keep'); await settle();
out.flight = [...staged].map(([k, v]) => [k, v.op, v.fields, v.label, !!v.local]);
out.flightCard = taskItemHtml(e, pass(e));
release(); await pr; await settle();
out.post = calls.filter(c => c[0] === '/api/review/decide').map(c => c[1]);
out.toasts = toasts.slice(); toasts.length = 0; staged.clear(); calls.length = 0;
staged.set('34:l12', { task_id: 34, op: 'link', fields: { kind: 'part_of', other: 12 }, ev: 9, label: 'x' });
rp.view = pass(ENTRY.any, ENTRY.next);
answer = () => ({ keys: ['12'], said: '', tray: null, pass: pass(ENTRY.next) });
const p2 = reviewRun('keep'); out.answered = [...staged.keys()]; await p2; await settle(); staged.clear();
rp.view = pass(ENTRY.plain, ENTRY.next); const p3 = reviewRun('keep'); out.plain = [...staged.keys()]; await p3; await settle(); staged.clear();
for (const k of ['step_out', 'wait_in', 'same']) { rp.view = pass(ENTRY[k], ENTRY.next); const p = reviewRun('keep'); out['known_' + k] = [...staged.keys()]; await p; await settle(); staged.clear(); }
rp.view = pass(ENTRY.any, ENTRY.next); const p4 = reviewRun('keep'); out.onlyAny = [...staged.keys()]; await p4; await settle(); staged.clear();
staged.set(12, { task_id: 12, op: 'keep', fields: {}, label: 'kept' });
staged.set('e:9', { task_id: 12, op: 'judge_evidence', fields: { evidence_id: 9, verdict: 'dismissed' }, label: 'not linked to Task-34' });
out.server = taskItemHtml(ENTRY.any, pass(ENTRY.any));
out.word = LINK_WORD.keptRow;
""")
    f = r["flight"]
    assert [str(k) for k, *_ in f] == ["12", "e:9", "e:10"]                               # kind any only: the part_of one (11) still waits
    for (k, op, fields, label, local), (E, N) in zip(f[1:], ((9, 34), (10, 56))):
        assert (k, op, fields, label, local) == (f"e:{E}", "judge_evidence", {"evidence_id": E, "verdict": "dismissed"}, f"not linked to Task-{N}", True)
    assert r["word"] == KEPT_ROW
    fc = r["flightCard"]
    assert fc.count("Staged · staging…") == 2 and "Is this task linked" not in fc
    assert "Is this task a step of <span class=\"code\">Task-78</span> Print the slides?" in fc and fc.count("lqopen") == 1
    assert r["post"] == [{"key": "t:12", "option": "keep", "args": {}, "device": "dev"}]   # the press is the rule's Keep alone
    assert r["toasts"] == [KEPT_WAITS]                                                    # the part_of link still waits: the card comes back
    assert [str(k) for k in r["answered"]] == ["34:l12", "12"]                              # a link already answered gets no row
    assert [str(k) for k in r["plain"]] == ["12"]
    for k in ("step_out", "wait_in", "same"):
        assert [str(x) for x in r["known_" + k]] == ["12"], k                              # a known kind: Keep as before, nothing for the link
    assert [str(x) for x in r["onlyAny"]] == ["12", "e:9"]
    s = r["server"]
    assert "<b>Staged: Task-12 not linked to Task-34</b>" in s and 'data-lunstage="9">Remove</button>' in s
    assert "not related" not in s.lower() and HELP_OLD in s                                 # nothing says the two were judged Not related


def test_the_new_words_pass_the_forbidden_lists():
    r = _run("out.w = LINK_WORD;")
    w = r["w"]
    assert (w["open"], w["hide"], w["openName"], w["hideName"]) == ("Open", "Hide", "Open Task-{n}", "Hide Task-{n}")
    for v in w.values():
        assert not any(f in v.lower() for f in FORBIDDEN), v
        assert "waits" not in v.lower() or v in (w["waits"], w["frees"], w["keptWaits"]), v      # a way, or a known kind's Keep
        assert "comes back" not in v.lower() or v in (w["keepLineWaits"], w["keepHelpWaits"], w["keptWaits"]), v   # only a known kind's words


def test_the_css_lays_out_open_and_the_task():
    css = (ROOT / "factotum" / "web" / "app.css").read_text(encoding="utf-8")
    for sel in (".card .lq .lqopen", ".card .lsug .lqtask", ".card .lsug .lqtask p.ctx"):
        assert sel in css, sel
    phone = css[css.index("/* The suggested link's question at a phone's width"):]
    phone = phone[:phone.index("\n}\n")]
    assert ".card .lq .lqtop .lqopen { grid-column: 1 / -1; margin-left: 0; }" in phone
