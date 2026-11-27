"""Task stats 1t, Task 4: the tag question on Review's page. The card (the follow-up card's frame, what Factotum filed the task as,
Right and Not right, the kinds as chips behind a toggle), what a press stages, Take back, History's words for a tag answer, and what an
Apply that leaves a tag answer out says. The entries and their options are built by the server's own code (`review_pass.options`,
`followups.answer_ids`), and what the page draws at a press is held equal to `followups.tag_stage`. The page's functions are cut out of
factotum/web/app.js by name and run in node on its stdin, with the stubs of `tests/test_review_followups_page.py`."""
import json
import re
import subprocess
from datetime import date

import pytest

import test_review_followups_page as F
import test_time_page as TP
from factotum import followups, lifecycle, review_pass as P, tray
from test_aloud_page import JS, NODE, _fn

BAD = "<b>bold</b> & \"q\" $&"
FORBIDDEN = F.FORBIDDEN | {"percent"}
KINDS = [{"key": "gardening", "name": "Gardening"}, {"key": "next", "name": "Next"}, {"key": "bad", "name": BAD}]
TYPE = {"list": "type", "key": "gardening", "name": "Gardening", "why": "unproven", "version": "v1", "keys": ["gardening"],
        "names": {"gardening": "Gardening"}}
NOTHING = {"list": "type", "key": None, "name": None, "why": "nothing_fits", "version": "v1", "keys": [], "names": {}}
SIGNAL = {"list": "signal", "key": "early", "name": "Early", "why": "weak", "version": "v2", "keys": ["early", "late", "loud"],
          "names": {"early": "Early", "late": "Late", "loud": "Loud"}}


def _item(tid, asks, kinds=True):
    it = {"key": f"f:tag:{tid}", "followup": "tag", "primary": "followup_tag", "reasons": ["followup_tag"], "asks": asks,
          "about": {"id": tid, "name": "Plan the spring beds", "project": "Garden", "status": "done", "closed_on": "2026-11-24"}}
    if kinds and asks["list"] == "type":
        it["kinds"] = KINDS
    return it


def _entry(tid, asks):
    """The pass's entry for a tag question: its options are the server's (review_pass.options on the queue's item)."""
    it = _item(tid, asks)
    return {"key": it["key"], "kind": "followup", "state": "waiting", "staged": {"decision": None, "beside": []}, "item": it,
            "options": P.options(it, None, [], date(2026, 11, 27)), "recommendation": None}


CONSTS = F.CONSTS + ("TAG_ANSWER_WORD", "TAG_WORD", "TAG_LISTS")
FUNCS = F.FUNCS + ("followTagHtml", "followTagRun", "followTagProv", "followKindsOpen", "followKindsToggle", "followKindsReveal",
                   "tagListSaid")

HARNESS = F.HARNESS + r"""
const PHONE = () => false;
const ENTRY = %s;
""" % json.dumps({"type": _entry(7, TYPE), "nothing": _entry(8, NOTHING), "signal": _entry(9, SIGNAL), "next": _entry(11, TYPE)})


def _const(name):
    m = re.search(rf"\n  const {name} = .*", JS)
    assert m, name
    return m.group(0)


def _run(body):
    if NODE is None:
        pytest.skip("node is not installed")
    code = "\n".join(_const(c) for c in CONSTS) + "\n" + "\n".join(_fn(f) for f in FUNCS)
    script = (HARNESS + code + "\n(async () => {\nconst out = {};\n" + body
              + "\nrequire('fs').writeSync(1, JSON.stringify(out) + '\\n');\n})().then(() => process.exit(0), e => { console.error(e && e.stack || e); process.exit(1); });\n")
    got = subprocess.run([NODE, "-"], input=script, capture_output=True, text=True, timeout=30)
    assert got.returncode == 0, got.stderr[-3000:]
    return json.loads(got.stdout.strip().splitlines()[-1])


def _opts(h):
    return re.findall(r'data-opt="([\w:]+)"', h)


def test_the_tag_card_draws_each_question():
    r = _run(f"""
const bad = JSON.parse(JSON.stringify(ENTRY.type)); bad.item.about.name = {json.dumps(BAD)}; bad.item.about.project = {json.dumps(BAD)};
bad.item.asks.name = {json.dumps(BAD)};
out.type = followItemHtml(ENTRY.type, pass(ENTRY.type));
out.signal = followItemHtml(ENTRY.signal, pass(ENTRY.signal));
out.nothing = followItemHtml(ENTRY.nothing, pass(ENTRY.nothing));
out.bad = followItemHtml(bad, pass(bad));
""")
    t, s, n = r["type"], r["signal"], r["nothing"]
    assert '<div class="why new">A question about a tag · Garden</div>' in t
    assert '<a href="/t/7" data-open-task="7">Plan the spring beds</a>' in t and "Done " in t and "Tue" in t
    assert 'data-ftask="f:tag:7"' in t and "Show the task" in t
    assert "Factotum filed it as Gardening." in t and "Right, or not right?" in t
    assert _opts(t) == ["right", "unsure", "next"]                                  # no chip and no bare not_right until the toggle
    assert '<button class="btn" data-fkinds="f:tag:7" aria-expanded="false">Not right</button>' in t
    assert 'class="fkinds"' not in t and "Which kind was it?" not in t
    assert t.index('class="ffiled"') < t.index('class="fq"') < t.index('class="fanswers"') < t.index('class="rvbar"')
    assert "Not sure" in t and "Skip for now" in t and "undecide" not in t
    assert "Factotum marked it: Early." in s and "Right, or not right?" in s
    assert _opts(s) == ["right", "not_right", "unsure", "next"] and "data-fkinds" not in s and 'class="fkinds"' not in s
    assert "Factotum found no kind for it." in n and "Which kind was it?" in n and "Right, or not right?" not in n
    assert _opts(n) == ["kind:gardening", "kind:next", "kind:bad", "none", "unsure", "next"] and "data-fkinds" not in n
    assert ">None of them</button>" in n and 'class="fanswers"' not in n
    b = r["bad"]
    assert "<b>bold</b>" not in b and "&lt;b&gt;bold&lt;/b&gt; &amp; &quot;q&quot; $&amp;" in b
    assert "Factotum filed it as &lt;b&gt;bold&lt;/b&gt; &amp; &quot;q&quot; $&amp;." in b
    for h in (t, s, n, b):
        assert "data-tag-chip" not in h and "data-tag-pick" not in h and "data-tags" not in h and "data-tag-counted" not in h


def test_not_right_opens_the_kinds_and_a_chip_decides():
    r = _run("""
const e = ENTRY.type, e2 = ENTRY.next;
rp.view = pass(e, e2); rp.drawnAt = 100;
answer = (p, b) => ({ keys: [b.key], tray: null, pass: pass(e2) });
followKindsToggle('f:tag:7');
out.posts0 = calls.length; out.open = followItemHtml(e, pass(e));
out.other = followItemHtml(e2, pass(e2));
rp.drawnAt = 200; out.moved = followItemHtml(e, pass(e)); rp.drawnAt = 100;
await reviewRun('not_right'); await settle(); out.bare = calls.length;
const pr = reviewRun('kind:next');
out.rows = [...staged.entries()]; out.front = rp.view.cursor_key; await pr; await settle();
out.posts = calls.filter(c => c[0] === '/api/review/decide').map(c => c[1]);
followKindsToggle('f:tag:7'); out.shut = followItemHtml(e, pass(e));
""")
    o = r["open"]
    assert r["posts0"] == 0 and 'aria-expanded="true">Not right</button>' in o
    assert '<div class="fkinds" role="group" aria-label="Which kind was it?"><p class="hint">Which kind was it?</p>' in o
    assert _opts(o) == ["right", "kind:next", "kind:bad", "unsure", "next"]           # the filed kind is left out (ruling 5)
    assert '<button class="chip" data-opt="kind:next">Next</button>' in o and "&lt;b&gt;bold" in o and "<b>bold" not in o
    assert 'class="fkinds"' not in r["other"] and 'class="fkinds"' not in r["moved"]   # per item key, closed by another item drawn
    assert r["bare"] == 0                                                           # a bare Not right on a kind sends nothing
    assert r["posts"] == [{"key": "f:tag:7", "option": "kind:next", "args": {}, "device": "dev"}]
    assert r["front"] == "f:tag:11"
    assert [k for k, _ in r["rows"]] == ["f:tag:7", "7:tags:type"]
    assert r["rows"][0][1]["label"] == "the tag: it was Next" and r["rows"][1][1]["label"] == "kind: Next"
    assert 'class="fkinds"' not in r["shut"]


@pytest.mark.parametrize("which,option", [("type", "right"), ("type", "unsure"), ("type", "kind:next"), ("type", "kind:gardening"),
                                          ("type", "kind:bad"), ("nothing", "none"), ("nothing", "kind:gardening"), ("nothing", "unsure"),
                                          ("signal", "right"), ("signal", "not_right"), ("signal", "unsure")])
def test_what_a_press_draws_is_what_the_rule_stages(which, option):
    e = {"type": _entry(7, TYPE), "nothing": _entry(8, NOTHING), "signal": _entry(9, SIGNAL)}[which]
    r = _run(f"""
const e = ENTRY[{json.dumps(which)}]; rp.view = pass(e); rp.drawnAt = 0;
answer = () => ({{ keys: [], tray: null, pass: pass(e) }});
const pr = reviewRun({json.dumps(option)});
out.rows = [...staged.entries()].map(([k, v]) => [k, Object.assign({{}}, v, {{ local: undefined, deciding: undefined }})]);
await pr; await settle();
out.posts = calls.filter(c => c[0] === '/api/review/decide').map(c => c[1].option);
""")
    want = [[k, v] for k, v in followups.tag_stage(e["item"], option)]
    got = [[k, {x: y for x, y in v.items() if y is not None}] for k, v in r["rows"]]
    assert got == want and r["posts"] == [option]


def test_take_back_takes_both_rows():
    r = _run("""
const e = ENTRY.type;
staged.set('f:tag:7', { task_id: 7, op: 'followup_answer', fields: { kind: 'tag', answer: 'not_right' }, label: 'the tag: it was Next' });
staged.set('7:tags:type', { task_id: 7, op: 'tag', fields: { lists: { type: ['next'] } }, label: 'kind: Next' });
staged.set('9:tags:type', { task_id: 9, op: 'tag', fields: { lists: { type: ['next'] } }, label: 'kind: Next' });
tray.meta.set('f:tag:7', { decides: 'f:tag:7' }); tray.meta.set('7:tags:type', { decides: 'f:tag:7' }); tray.meta.set('9:tags:type', { decides: null });
out.html = followItemHtml(e, pass(e));
answer = () => ({ keys: [], tray: null, pass: pass(e) });
rp.view = pass(e);
const pr = reviewRun('undecide'); out.left = [...staged.keys()]; await pr; await settle();
out.post = calls.filter(c => c[0] === '/api/review/decide').map(c => [c[1].key, c[1].option]);
""")
    assert "Staged: the tag: it was Next" in r["html"] and 'data-opt="undecide"' in r["html"] and "Take back" in r["html"]
    assert r["left"] == ["9:tags:type"]                                    # both rows of the answer go at the click; another's stays
    assert r["post"] == [["f:tag:7", "undecide"]]


def test_the_settle_guard_holds_the_chips_and_answers():
    r = _run("""
const e = ENTRY.type; rp.view = pass(e); rp.drawnAt = 50;
followKindsToggle('f:tag:7');
const h = followItemHtml(e, pass(e));
out.opts = [...h.matchAll(/data-opt="([\\w:]+)"/g)].map(m => [m[1], rvSettles(m[1], true)]);
out.toggle = /data-fkinds="[^"]*"[^>]*data-opt|data-opt="[^"]*"[^>]*data-fkinds/.test(h);
""")
    got = dict(map(tuple, r["opts"]))
    assert got.pop("next") is False and got and all(got.values())          # a press within RV_SETTLE_MS of the draw is dropped
    assert r["toggle"] is False                                             # the toggle is no Review option: never held, never counted
    assert "panel.querySelectorAll('[data-fkinds]').forEach(b => b.onclick = () => followKindsToggle(b.dataset.fkinds));" in JS
    assert "panel.querySelectorAll('[data-opt]').forEach(b => b.onclick = () => { if (rvSettles(b.dataset.opt, !!b.closest('.review .card')) && Date.now() - rp.drawnAt < RV_SETTLE_MS) return;" in JS
    for name in ("followTagHtml", "followTagRun", "followTagProv", "followKindsOpen", "followKindsToggle", "followKindsReveal"):
        body = _fn(name)
        assert "aloud" not in body, name
        assert JS[:JS.index(f"\n  function {name}(")].rstrip().splitlines()[-1].lstrip().startswith("// "), name


def test_no_key_answers_a_tag_question():
    keys = JS[JS.index("if (ui.tab === 'review') {", JS.index("document.addEventListener('keydown'")):]
    keys = keys[:keys.index("return; }") + 9]
    r = _run("""
rp.view = pass(ENTRY.type); const ran = [];
const reviewRun2 = id => ran.push(id);
""" + "function h(e, reviewRun) {" + keys + "}\n" + """
for (const k of ['d', 'k', 's', 'x', 'a', 't', 'l', 'r', 'n']) h({ key: k, ctrlKey: false, metaKey: false, altKey: false, preventDefault() {} }, reviewRun2);
out.ran = ran;
""")
    assert r["ran"] == []


def test_a_tag_cards_task_details_hold_no_tags():
    """The tag card's "Show the task" draws the task read-only through followTaskHtml (noTags), as for the other kinds."""
    r = _run("""
const e = ENTRY.type; rp.view = pass(e); rp.drawnAt = 5;
followTaskToggle('f:tag:7'); out.loaded = loaded.slice();
detailCache.set(7, { id: 7, status: 'done', context: 'x', score: 3 });
out.h = followItemHtml(e, pass(e));
""")
    assert r["loaded"] == [[7, None, True]]
    assert 'data-fdetail="7"' in r["h"] and "Hide the task" in r["h"] and "data-tags" not in r["h"] and "data-tag-" not in r["h"]
    assert "detailAsyncHtml(id, true)" in _fn("followTaskHtml")


def _tp_run(body):
    """tests/test_time_page.py's harness (History, the Log, the Apply toast) with TAG_ANSWER_WORD beside its constants."""
    if NODE is None:
        pytest.skip("node is not installed")
    code = "\n".join(TP._const(c) for c in TP.CONSTS + ("TAG_ANSWER_WORD",)) + "\n" + "\n".join(_fn(f) for f in TP.FUNCS)
    script = (TP.HARNESS + code + "\n(async () => {\nconst out = {};\n" + body
              + "\nconsole.log(JSON.stringify(out));\n})().then(() => process.exit(0), e => { console.error(e && e.stack || e); process.exit(1); });\n")
    got = subprocess.run([NODE, "-"], input=script, capture_output=True, text=True, timeout=30)
    assert got.returncode == 0, got.stderr[-3000:]
    return json.loads(got.stdout.strip().splitlines()[-1])


def test_history_says_a_tag_answer_in_words():
    r = _tp_run(r"""
const ch = (n, o) => ({ field: 'answer', new: n, old: o || null, task_id: 5 });
out.right = historyWords(ch({ kind: 'tag', answer: 'right' }), 5);
out.changed = historyWords(ch({ kind: 'tag', answer: 'not_right' }, { kind: 'tag', answer: 'right' }), 5);
out.unsure = fieldSaid(ch({ kind: 'tag', answer: 'unsure' }));
out.back = fieldSaid(ch(null, { kind: 'tag', answer: 'right' }));
out.dropped = fieldSaid(ch({ kind: 'dropped', answer: 'no_time' }));
const b = { id: 3, source: 'ui', cause: {}, changes: [{ task_id: 5, task_name: 'T', field: 'answer', new: { kind: 'tag', answer: 'not_right' }, old: null }] };
out.check = batchLine(b);
""")
    assert r["right"] == "The tag: right." and r["changed"] == "The tag: not right (was right)."
    assert r["unsure"] == "the tag: not sure" and r["back"] == "the tag: taken back"
    assert r["dropped"] == "why it went: no time for it"                   # a dropped task's answer as before
    assert "the tag: not right" in r["check"]                              # Check tags' batch in the Log
    for k in ("right", "changed", "unsure", "back", "check"):
        assert "why it went" not in r[k], k
    if NODE is None:
        pytest.skip("node is not installed")
    script = "\n".join(_const(c) for c in ("TIME_WORD", "TIME_KEYS", "DROP_WORD", "TAG_ANSWER_WORD")) + "\n" + "\n".join(
        _fn(f) for f in ("changeWords", "timeSaid")) + """
const cut60 = s => s, linkPredicate = () => '', tagStagedWords = () => '';
console.log(JSON.stringify([changeWords({ op: 'followup_answer', fields: { kind: 'tag', answer: 'right', how: 'check' } }),
  changeWords({ op: 'followup_answer', fields: { kind: 'tag', answer: 'not_right' } }), changeWords({ op: 'followup_answer', fields: { kind: 'dropped', answer: 'no_time' } })]));
"""
    got = subprocess.run([NODE, "-"], input=script, capture_output=True, text=True, timeout=30)
    assert got.returncode == 0, got.stderr[-2000:]
    assert json.loads(got.stdout.strip().splitlines()[-1]) == ["the tag: right", "the tag: not right", "why it went: no time for it"]


def test_an_apply_that_leaves_a_tag_answer_out_says_why():
    """Apply's toast says the first skipped reason exactly as before the stage, and a tag answer's reason (tray.TAG_CHANGED,
    TAG_ALONE) beside it only when one is skipped and is not the first: at most two reasons (1t's fix pass). The server took the
    rows out of its tray, and the tray's answer is the page's mirror, so nothing of that answer stays staged."""
    lead = "Not written: the "                                                   # the page's test for a tag answer's reason
    assert tray.TAG_CHANGED.startswith(lead) and tray.TAG_ALONE.startswith(lead)
    assert [w for w in tray.SKIPPED_WORDS.values() if w.startswith(lead)] == [tray.TAG_CHANGED, tray.TAG_ALONE]
    assert f"'{lead}'" in JS
    ordinary = ["Task 3 was changed since it was staged.", "Task 4 was changed since it was staged.",
                "Task 5 was changed since it was staged."]
    cases = {"one": [ordinary[0]], "three": ordinary, "then_tag": [ordinary[0], tray.NOT_ASKED, tray.TAG_ALONE, tray.TAG_CHANGED],
             "tag": [tray.TAG_CHANGED], "tag_first": [tray.TAG_CHANGED, ordinary[0], tray.TAG_CHANGED],
             "ref": ["no task made in this batch has ref 'm12-0'", ordinary[1]], "not_asked": [ordinary[0], tray.NOT_ASKED]}
    r = _tp_run(r"""
ui.tab = 'review';
const cases = %s;
for (const [k, whys] of Object.entries(cases)) {
  staged.clear();
  staged.set('f:tag:7', { task_id: 7, op: 'followup_answer', fields: { kind: 'tag', answer: 'not_right' }, label: 'the tag: it was Next' });
  staged.set('3', { task_id: 3, op: 'keep', fields: {}, label: 'kept' });
  applyRes = APPLIED({ applied: 1, skipped: whys.map((why, i) => ({ task_id: 7 + i, why })) });
  await applyAll(); await settle();
  out[k] = shown();
}
""" % json.dumps(cases))
    assert "1 change applied · 1 skipped: " + ordinary[0] in r["one"] and " · " + ordinary[0] + " · " not in r["one"]
    assert "1 change applied · 3 skipped: " + ordinary[0] in r["three"]
    assert ordinary[1] not in r["three"] and ordinary[2] not in r["three"]                        # the first reason only, as before
    assert "4 skipped: " + ordinary[0] + " · " + tray.TAG_ALONE in r["then_tag"]                  # an ordinary reason, then the tag's
    assert tray.NOT_ASKED not in r["then_tag"] and tray.TAG_CHANGED not in r["then_tag"]          # at most two reasons
    assert "1 skipped: " + tray.TAG_CHANGED in r["tag"] and r["tag"].count("Not written") == 1     # a tag reason alone
    assert r["tag_first"].count(tray.TAG_CHANGED) == 1 and ordinary[0] not in r["tag_first"]
    assert "the new task it links to was not in this Apply" in r["ref"] and ordinary[1] not in r["ref"]
    assert tray.NOT_ASKED not in r["not_asked"]                                                    # a 1f reason second: as before
    from test_tray_page import _run as tray_run
    got = tray_run("""
tray.booted = true;
server.set('f:tag:7', { task_id: 7, op: 'followup_answer', fields: { kind: 'tag', answer: 'not_right' }, label: 'the tag: it was Next' }); metas.set('f:tag:7', { decides: 'f:tag:7' });
server.set('7:tags:type', { task_id: 7, op: 'tag', fields: { lists: { type: ['design'] } }, label: 'kind: Design' });
rev = 1; trayAnswer(answer(), null, { quiet: true });
const before = [...staged.keys()].map(String);
api = (path, opts) => path === '/api/tray/apply' ? Promise.resolve((() => { server.clear(); metas.clear(); rev += 1; return { tray: answer(), applied: 1, batch_id: 2, skipped: [{ task_id: 7, why: 'Not written: the tag was changed on the task after your answer.' }] }; })()) : Promise.resolve(answer());
const res = await trayApply(null, { source: 'review' }); await settle();
console.log(JSON.stringify({ before, staged: [...staged.keys()].map(String), skipped: res.skipped }));
""")
    assert got["before"] == ["f:tag:7", "7:tags:type"] and got["staged"] == [] and got["skipped"][0]["why"] == tray.TAG_CHANGED


def test_the_words_pass_the_forbidden_lists_and_equal_the_servers():
    r = _run("out.f = FOLLOW_WORD; out.a = TAG_ANSWER_WORD;")
    f = r["f"]
    assert (f["tag"], f["filed"], f["marked"], f["noKind"], f["qTag"], f["qWhich"], f["notRight"]) == (
        "A question about a tag", "Factotum filed it as {kind}.", "Factotum marked it: {signal}.", "Factotum found no kind for it.",
        "Right, or not right?", "Which kind was it?", "Not right")
    L = followups.TAG_LABELS
    assert (f["tagRight"], f["tagNone"], f["tagUnsure"], f["tagKind"], f["tagNot"]) == (L["right"], L["none"], L["unsure"], L["kind"], L["not_signal"])
    assert r["a"] == {"right": "right", "not_right": "not right", "unsure": "not sure"}
    assert f["tag"] == lifecycle.MORE_LABELS["followup_tag"]
    assert f["notRight"] == P.WORDS["f_not_right"]
    for v in list(f.values()) + list(r["a"].values()):
        low = v.lower()
        assert not any(w in low for w in FORBIDDEN) and not re.search(r"\d", v), v
