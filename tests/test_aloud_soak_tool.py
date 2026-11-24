"""tools/aloud_soak.py and tools/aloud_soak.mjs (the assistant, stage 2B, Task 2): the soak tool's pure checks, tried alone.

The soak is run by hand on a database copy; nothing here starts a browser, a server or a worker. The `.mjs`'s exported pure
checks are imported in a node subprocess (importing it runs nothing: its `main()` runs only as the entry point), and the
`.py`'s pure functions are read from the file with `ast` and executed alone, since importing the tool would import
`aloud_restart` and `factotum`. The rest are reads of the two files' source (Planner's call 23)."""
import ast
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
MJS = ROOT / "tools" / "aloud_soak.mjs"
PY = ROOT / "tools" / "aloud_soak.py"
NODE = shutil.which("node")


def _node(body: str):
    """Runs `body` with the module imported as `m`; whatever it prints with out(x) comes back as JSON."""
    if NODE is None:
        pytest.skip("node is not installed")
    script = f"import * as m from {json.dumps(MJS.as_uri())};\nconst out = x => console.log(JSON.stringify(x));\n{body}\n"
    r = subprocess.run([NODE, "--input-type=module", "-e", script], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout.strip().splitlines()[-1])


def _pure(*names: str) -> dict:
    """The named top-level functions of tools/aloud_soak.py, with every top-level assignment of literals, run alone."""
    tree = ast.parse(PY.read_text())
    keep = []
    for n in tree.body:
        if isinstance(n, ast.FunctionDef) and n.name in names:
            keep.append(n)
        elif isinstance(n, ast.Assign):
            try:
                ast.literal_eval(n.value)
            except ValueError:
                continue
            keep.append(n)
    ns: dict = {}
    exec(compile(ast.Module(body=keep, type_ignores=[]), str(PY), "exec"), ns)
    assert all(callable(ns.get(n)) for n in names)
    return ns


def _mjs_section(start: str, end: str) -> str:
    src = MJS.read_text()
    i = src.index(start)
    return src[i:src.index(end, i)]


def test_a_sentence_waits_for_an_item_in_front():
    r = _node("""
out({
  check: m.itemInFront({ check: true, item: 'task' }),
  asked: m.itemInFront({ q: 'Keep it?', item: 'task' }),
  card: m.itemInFront({ item: 'card' }),
  end: m.itemInFront({ end: true }),
  fin: m.itemInFront({ fin: 'All 4 looked at.', item: null }),
  group: m.itemInFront({ item: 'group' }),
  settled: m.itemInFront({ item: 'settled' }),
  nothing: m.itemInFront({}), none: m.itemInFront(null),
  kinds: [{ check: true }, { fin: 'x' }, { item: 'group' }, { item: 'settled' }, { item: 'task' }, { item: 'card' }, {}].map(m.screenKind),
  five: m.everySentAtItem([1, 2, 3, 4, 5].map(i => ({ sentence: i, screen: 'item' })), 5),
  answers_too: m.everySentAtItem([{ word: 'keep', screen: 'checkpoint' }].concat([1, 2].map(i => ({ sentence: i, screen: 'item' }))), 2),
  stage2a: m.everySentAtItem([1, 2, 3, 4, 5].map(i => ({ sentence: i, screen: 'checkpoint' })), 5),
  one_off: m.everySentAtItem([{ sentence: 1, screen: 'item' }, { sentence: 2, screen: 'group' }], 2),
  short: m.everySentAtItem([{ sentence: 1, screen: 'item' }, { sentence: 2, screen: 'none' }], 2),
  missing: m.everySentAtItem([{ sentence: 1, screen: 'item' }], 2),
  zero: m.everySentAtItem([], 0),
});""")
    assert r["check"] is False and r["asked"] is True and r["card"] is True
    assert not any(r[k] for k in ("end", "fin", "group", "settled", "nothing", "none"))
    assert r["kinds"] == ["checkpoint", "end", "group", "settled", "item", "item", "other"]
    assert r["five"] is True and r["answers_too"] is True
    # Stage 2A's paid run: all five sentences fell on the checkpoint.
    assert not any(r[k] for k in ("stage2a", "one_off", "short", "missing", "zero"))


def test_dry_sentences_can_pass():
    r = _node("""
const t = { claude: false, back: true, answering: false };
out({
  dry: m.sentenceOk(t, true), paid: m.sentenceOk(t, false),
  dry_to_claude: m.sentenceOk({ claude: true, back: true, answering: true }, true),
  dry_no_answer: m.sentenceOk({ claude: null, back: true, answering: false }, true),
  dry_not_back: m.sentenceOk({ claude: false, back: false }, true),
  dry_refused: m.sentenceOk({ claude: false, back: true, status: 409 }, true),
  dry_unheard: m.sentenceOk({ claude: false, back: true, how: null }, true),
  dry_matcher: m.sentenceOk({ claude: false, back: true, how: 'not_understood', status: 200 }, true),
  paid_ok: m.sentenceOk({ claude: true, back: true, answering: true, status: 200 }, false),
  paid_no_answering: m.sentenceOk({ claude: true, back: true, answering: false }, false),
  paid_not_back: m.sentenceOk({ claude: true, back: false, answering: true }, false),
  none: m.sentenceOk(null, true),
});""")
    assert r["dry"] is True and r["paid"] is False
    assert r["dry_to_claude"] is False                # a dry sentence must never reach Claude
    assert not any(r[k] for k in ("dry_no_answer", "dry_not_back", "dry_refused", "dry_unheard", "none"))
    assert r["dry_matcher"] is True and r["paid_ok"] is True
    assert r["paid_no_answering"] is False and r["paid_not_back"] is False


def test_the_listener_check_compares_what_lies_outside_the_panel():
    ns = _pure("_outside", "listener_checks", "dry_run_check")
    lc = ns["listener_checks"]
    # Stage 2A's paid run, as the brief gives it: 129 → 212 on the whole page (two different cards), 55 → 55 outside #panel.
    paid = lc({"quarter": {"listeners": 129, "panel_listeners": 74}, "after_stop": {"listeners": 212, "panel_listeners": 157}})
    assert len(paid) == 3                     # fix round 1 added the third, the detached-node check
    assert paid[0]["ok"] is True and paid[0]["detail"].startswith("55 → 55")
    assert "outside #panel" in paid[0]["name"]
    assert paid[1]["ok"] is True and "129 → 212" in paid[1]["detail"] and "over" in paid[1]["detail"]
    assert "information: the count follows which Review card is drawn" in paid[1]["detail"]
    assert "(information)" in paid[1]["name"]
    leak = lc({"quarter": {"listeners": 129, "panel_listeners": 74}, "after_stop": {"listeners": 227, "panel_listeners": 157}})
    assert leak[0]["ok"] is False and leak[0]["detail"].startswith("55 → 70") and leak[1]["ok"] is True
    # The threshold: 10 % over is the edge (60.5 of 55).
    assert lc({"quarter": {"listeners": 155, "panel_listeners": 100}, "after_stop": {"listeners": 160, "panel_listeners": 100}})[0]["ok"] is True
    assert lc({"quarter": {"listeners": 155, "panel_listeners": 100}, "after_stop": {"listeners": 161, "panel_listeners": 100}})[0]["ok"] is False
    # Measured on a copy on 2026-11-24 (390×844): the first card drawn, then a group after the page kept the first card's nodes
    # alive (31 listeners), then after the list view (51): the brief's figure 76 → 107 → 127, outside on live targets 76 each.
    first = {"listeners": 107, "panel_listeners": 31, "detached_listeners": 0}
    group = {"listeners": 127, "panel_listeners": 20, "detached_listeners": 31}
    later = {"listeners": 165, "panel_listeners": 38, "detached_listeners": 51}
    assert lc({"quarter": first, "after_stop": later})[0]["ok"] is True
    assert lc({"quarter": group, "after_stop": later})[0]["detail"].startswith("76 → 76")
    # A count that could not be read fails; it is never taken as zero.
    for broken in ({"listeners": 165, "panel_listeners": None}, {"listeners": None, "panel_listeners": 38},
                   {"listeners": 165, "panel_listeners": 38, "detached_listeners": None}, {}):
        assert lc({"quarter": first, "after_stop": broken})[0]["ok"] is False
        assert lc({"quarter": broken, "after_stop": first})[0]["ok"] is False
    assert lc({})[0]["ok"] is False and lc({})[1]["ok"] is True
    # The page's twin.
    r = _node("""out([m.outsidePanel(129, 74), m.outsidePanel(127, 20, 31), m.outsidePanel(null, 1), m.outsidePanel(10, undefined),
                     m.outsidePanel(10, 2, null), m.outsidePanel(10, 2, NaN)]);""")
    assert r == [55, 76, None, None, None, None]
    # --dry-sentences: no aloud-turn row written; the rows --check-gate put in itself are left out.
    drc = ns["dry_run_check"]
    rows = [(700, "chat-turn", 0.1, 0, 0, 0, 0, 10, 1), (701, "aloud-turn", 0.04, 0, 0, 0, 0, 10, 1), (702, "aloud-turn", None, 0, 0, 0, 0, 10, 1)]
    assert drc(rows, set())["ok"] is False and "701" in drc(rows, set())["detail"]
    assert drc(rows, {701, 702})["ok"] is True
    assert drc(rows, {701})["ok"] is False
    assert drc([], set())["ok"] is True


def test_the_report_runs_the_new_checks():
    tree = ast.parse(PY.read_text())
    report = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "report")
    called = {c.func.id for c in ast.walk(report) if isinstance(c, ast.Call) and isinstance(c.func, ast.Name)}
    assert {"listener_checks", "dry_run_check"} <= called
    src = ast.get_source_segment(PY.read_text(), report)
    assert "JSEventListeners after Stop ≤ the quarter-run figure + " not in src      # the old pass rule is gone from the report
    assert re.search(r"if a\.dry_sentences and a\.sentences > 0:\s*\n\s*checks\.append\(dry_run_check\(rows, put_in", src)
    # The driver: each dry sentence is held to the dry rule, each paid one to the paid rule, and both are checked.
    sent = _mjs_section("// --- minute 4: the sentences", "// --- minute 7")
    assert "sentenceOk(turn, true)" in sent and "sentenceOk(turn, false)" in sent
    assert "resp.claude && answered && back" not in sent
    # An item in front first: toItem before anything is typed or said, and the check over all of them.
    assert sent.index("await toItem(") < sent.index("page.fill('#aloud-type'") < sent.index("window.__soak.say(w), SPOKEN")
    assert "check(`sentence ${i + 1}: an item in front`, false" in sent
    assert "check('every sentence was sent with an item in front', everySentAtItem(R.turns, nSent)," in sent
    to_item = _mjs_section("const toItem = async", "// --- minute 4")
    assert "itemInFront(s) && s.st === 'listening' && !s.q" in to_item
    # The heap sample keeps the panel's and the detached nodes' counts beside the total.
    heap = _mjs_section("const heap = async label", "const snap = ")
    assert "panel_listeners: panel" in heap and "detached_listeners: detached" in heap and "outsidePanel(listeners, panel, detached)" in heap


def test_the_soak_still_reads_only_the_pages_contract():
    src = MJS.read_text()
    for sel in ("getElementById('aloud')", "'.aword'", "'#aloud-q'", "'#aloud-type'", "st-", "getElementById('panel')", "'.rvcheck'"):
        assert sel in src, sel
    assert set(re.findall(r'data-aloud="([a-z]+)"', src)) <= {"start", "resume", "type", "pause", "stop"}
    assert set(re.findall(r'data-opt(?:\^)?="([a-z:]+)"', src)) <= {"continue", "goto:", "restart"}
    # The soak is Review mode's check: no selector of the stage-2B page's Assist mode.
    assert not re.search(r"#assist\b|getElementById\('assist'\)|aloud-talk|data-assist", src)


def test_a_spoken_nothing_to_add_is_a_finding():
    r = _node("""out([m.saysNothingToAdd([{ text: 'Kept.' }, { text: 'Nothing to add.' }]), m.saysNothingToAdd([{ text: 'nothing to add' }]),
                     m.saysNothingToAdd([{ text: 'Kept.' }]), m.saysNothingToAdd([{ id: 1 }]), m.saysNothingToAdd(null), m.saysNothingToAdd('Nothing to add')]);""")
    assert r == [True, True, False, False, False, False]
    handler = _mjs_section("page.on('response'", "await page.route(")
    assert "saysNothingToAdd(b.sentences)) finding(" in handler and "'/api/aloud/reply'" in handler
    assert "saysNothingToAdd(b.reply)) finding(" in handler



# --- fix round 1 (the review of Task 2: F1, F2, F3, F5, F6, F7, and F4's line) ------------------------------------------------

# The listener figures of the review's runs (quarter, after Stop: JSEventListeners, on #panel, on nodes no longer in the page;
# and every #panel figure sampled), each with the verdict the detached check must give.
REVIEW_RUNS = {
    "A": ([(117, 32, 0), (157, 31, 32)], (154, 28, 32), (163, 29, 32), True),       # the real page
    "B": ([(123, 32, 0), (171, 31, 32)], (218, 25, 32), (299, 29, 32), True),       # a live-target leak (the outside check fails it)
    "C": ([(119, 32, 0), (159, 31, 32)], (159, 25, 32), (171, 29, 32), True),
    "D": ([(148, 32, 29), (188, 31, 61)], (602, 25, 454), (926, 29, 747), False),   # top-level children held
    "D2": ([(148, 32, 31), (188, 31, 63)], (602, 25, 482), (924, 29, 795), False),  # every replaced element held: passed every check before
    "F": ([(93, 20, 0), (122, 19, 20)], (249, 11, 152), (255, 12, 152), True),
    "M": ([(117, 32, 0), (157, 31, 32)], (152, 25, 32), (204, 29, 32), True),       # ten microphone reopens
}


def _met(run):
    first, q, e, _ = REVIEW_RUNS[run]
    m = lambda t: {"listeners": t[0], "panel_listeners": t[1], "detached_listeners": t[2]}      # noqa: E731
    return {"baseline": m(first[0]), "start": m(first[1]), "quarter": m(q), "after_stop": m(e)}


def test_a_detached_dom_leak_fails_the_detached_check():
    lc = _pure("_outside", "listener_checks")["listener_checks"]
    for run, (_, _, _, ok) in REVIEW_RUNS.items():
        third = lc(_met(run))[2]
        assert third["ok"] is ok, (run, third)
        assert "nodes no longer in the page" in third["name"]
    assert lc(_met("D2"))[2]["detail"].startswith("482 → 795 (allowed 514")
    assert lc(_met("A"))[2]["detail"].startswith("32 → 32 (allowed 64")
    # A count not read fails; the first check's verdict is not changed by the third.
    broken = _met("A"); broken["after_stop"]["detached_listeners"] = None
    assert lc(broken)[2]["ok"] is False
    assert lc(_met("D2"))[0]["ok"] is True          # D2 passed the outside check: only the third catches it
    # The detached count the page runs: only nodes NOT connected (counting connected ones would subtract live listeners).
    r = _node("""out([m.tally([{ node: true, connected: false, n: 5, kind: 'HTMLDivElement' }, { node: true, connected: true, n: 7, kind: 'HTMLButtonElement' },
                            { node: false, connected: null, n: 1, kind: 'AudioContext' }, { node: false, n: 3, kind: 'MediaStreamTrack' },
                            { node: true, connected: false, n: 0 }, null]), m.tally(null)]);""")
    assert r == [{"n": 5, "o": {"AudioContext": 1, "MediaStreamTrack": 3}}, {"n": 0, "o": {}}]
    heap = _mjs_section("const detachedListeners = async", "const heap = async label")
    assert "' + tally.toString() + '" in heap                  # the page runs this very function


def test_the_microphone_reopens_are_named_beside_the_outside_figure():
    lc = _pure("_outside", "listener_checks")["listener_checks"]
    plain, named = lc(_met("M")), lc(_met("M"), 10)
    assert plain[0]["ok"] is False and named[0]["ok"] is False      # 95 → 143: the verdict stays
    assert "microphone reopens after the quarter: 10, about 4.6 listeners each on the page as deployed" in named[0]["detail"]
    assert "microphone" not in plain[0]["detail"] and "microphone" not in lc(_met("M"), 0)[0]["detail"]
    assert lc(_met("A"), 2)[0]["ok"] is True
    src = PY.read_text()
    assert 'reopens = sa.get("gum") - sq.get("gum")' in src and "checks += listener_checks(met, reopens)" in src


def _code(src):
    """The source with whole-line `//` comments blanked (their length kept), so a comment that names a send is not one."""
    return "\n".join(" " * len(l) if l.lstrip().startswith("//") else l for l in src.split("\n"))


def _send_sites(src):
    """Every place words reach the page (fix round 2, X2: in ANY form): a call of the driver's `say(`, the typed path's Enter
    (`page.press` or `page.keyboard` into the typed box), and any `__soak.say(` outside the driver's own `say` (whose callers are
    the gated sites) and outside the init script's definition of it. Each site is the start of its line, so the `await` that
    sends is the site's own."""
    own = src.index("const say = async (word, s) => {")
    own_end = src.index("\n    };", own)
    found = set()
    for m in re.finditer(r"\bsay\(|page\.press\('#aloud-type'|page\.keyboard\.(?:press|type)\(|__soak\.say\(", src):
        at = m.start()
        if src[at - 1:at] == "." and m.group(0) == "say(":
            continue                                          # `S.say(` / `x.say(`: not the driver's say
        if m.group(0) == "say(" and src[max(0, at - 6):at] in ("const ", "async "):
            continue
        if own <= at <= own_end and "__soak" in m.group(0):
            continue                                          # inside the driver's say: its callers are the sites
        if "S.say = name" in src[max(0, at - 40):at + 10]:
            continue
        line = src.rfind("\n", 0, at) + 1
        if src[line:at].lstrip().startswith("const say ="):
            continue
        found.add(line)
    return sorted(found)


def _without_refusal(text):
    """The text with the refusal branch cut out (`if (!rec.ok) break;` or `if (!rec.ok) { … break; }`: nothing after it is sent)."""
    text = text.replace("if (!rec.ok) break;", "")
    i = text.find("if (!rec.ok) {")
    if i < 0:
        return text
    depth, j = 0, text.index("{", i)
    for k in range(j, len(text)):
        depth += {"{": 1, "}": -1}.get(text[k], 0)
        if depth == 0:
            return text[:i] + text[k + 1:]
    raise AssertionError("unbalanced refusal block")


def test_every_send_that_could_reach_claude_is_gated_just_before():
    """F1. Every place the driver says or sends something (`await say(`, the typed sentence's Enter, the spoken sentence) is
    preceded, within its own few lines, by a gate read (`admit(`, which reads the gate for a word that could reach Claude, or
    `admitSentence(`, a sentence's), with no `await` between the read and the send but on the refusal path, which breaks out
    and sends nothing. The text from the last read before the site up to the site, refusal branch cut, holds no `await`."""
    src = _code(MJS.read_text())
    sites = [at for at in _send_sites(src) if "page.keyboard.press(']')" not in src[at:src.index("\n", at)]]      # Next by key: no words
    assert len(sites) == 4                                    # step(), toItem(), the typed sentence, the spoken sentence
    for at in sites:
        before = src[max(0, at - 1500):at]
        read = max(before.rfind("admit("), before.rfind("admitSentence("))
        assert read >= 0, src[at:at + 60]
        between = _without_refusal(before[read:])
        assert "await" not in between, (src[at:at + 60], between)
    # The sentence's gate is read after toItem brought its item in front, and the answers' gate is `admit`.
    sent = _mjs_section("// --- minute 4: the sentences", "// --- minute 7")
    assert sent.index("await toItem(") < sent.index("rec = admitSentence(i);")
    assert sent.count("admitSentence(") == 2 == sent.count("rec = admitSentence(i);")     # once on each path, typed and spoken
    assert "admitSentence(" not in sent[:sent.index("await toItem(")] and "gate(" not in sent[:sent.index("await toItem(")]
    adm = _mjs_section("const admit = (word, s, instead) =>", "const admitSentence = i =>")
    assert "gate(spendText(), Date.now(), ceiling, worst, claudeSent())" in adm and "await" not in adm      # N1
    ad = _mjs_section("const admitSentence = i =>", "const say = async")
    assert "gate(spendText(), Date.now(), ceiling, worst, claudeSent())" in ad and "await" not in ad
    assert "const ad = admit(plan.word, s, BEFORE_INSTEAD);\n        await say(ad.word, s);" in _mjs_section("const toItem = async", "// --- minute 4")
    # The gate counts a turn still running at one turn's worst too: never two model turns under one admission.
    now = 1_000_000
    f = lambda usd, turns: json.dumps({"counted_usd": usd, "written_ms": now, "turns": turns})      # noqa: E731
    r = _node(f"""const T = {json.dumps([f(0.10, 1), f(0.10, 1), f(0.10, 1), f(0.12, 0)])};
out([m.gate(T[0], {now}, 0.30, 0.08).ok, m.gate(T[1], {now}, 0.30, 0.08, 2).ok, m.gate(T[2], {now}, 0.30, 0.08, 3).ok,
     m.gate(T[3], {now}, 0.30, 0.08, 1).ok, m.gate(T[3], {now}, 0.30, 0.08, 2).why,
     m.needsGate('yes', 5, 2), m.needsGate('keep going', 5, 2), m.needsGate('one by one', 5, 2), m.needsGate('keep going', 0, 2)]);""")
    assert r[:4] == [True, True, False, True]
    assert "2 turn(s) still running" in r[4]
    assert r[5:] == [False, True, True, False]
    turns = _pure("claude_turns")["claude_turns"]
    rows = [(1, "chat-turn", 0.1, 0, 0, 0, 0, 1, 1), (2, "aloud-turn", None, 0, 0, 0, 0, 1, 1), (3, "planner", 0.2, 0, 0, 0, 0, 1, 0)]
    assert turns(rows, set()) == 2 and turns(rows, {2}) == 1
    assert '"turns": claude_turns(rows, self.put_in)' in PY.read_text()


def test_the_word_before_a_sentence_is_the_matchers():
    """F3 and F7 (M7): the checkpoint, a question, a group, a settled item; each word one the matcher takes there."""
    from factotum.aloud import match as M
    r = _node("""out([m.wordBefore({ check: true }, false, false), m.wordBefore({ check: true }, true, false),
     m.wordBefore({ item: 'task', q: 'Keep it?' }, true, false), m.wordBefore({ item: 'task', st: 'asking' }, false, false),
     m.wordBefore({ item: 'group', opts: ['keep_all'] }, true, false), m.wordBefore({ item: 'group', opts: ['keep_all'] }, true, true), m.wordBefore({ item: 'settled' }, false, false),
     m.wordBefore({ item: 'task' }, true, false), m.wordBefore({ fin: 'All 3 looked at.' }, true, false)]);""")
    assert r == ["keep going", "yes", "no", "no", "one by one", "next", "next", None, None]
    # A group all of whose members are decided offers no Keep all, and the matcher takes "one by one" only with it: "next".
    assert _node("out([m.wordBefore({ item: 'group' }, true, false), m.wordBefore({ item: 'group', opts: ['one_by_one'] }, false, false)]);") == ["next", "next"]
    assert "one_by_one" in M.COMMANDS and "keep_all" in open(ROOT / "factotum" / "aloud" / "match.py").read()
    assert "keep going" in M.CONTINUE and "yes" in M.YES and "no" in M.NO
    assert "one by one" in M.COMMANDS["one_by_one"] and "next" in M.COMMANDS["next"]
    to_item = _mjs_section("const toItem = async", "// --- minute 4")
    assert "toItemWord(s, nSent > 0, tried)" in to_item
    # M6: the settle wait after the bar came to Listening… before a sentence goes.
    assert "if (now() - since >= SAY_AFTER_MS) return s;" in to_item
    # A queue that never shows a single item is the tool's limitation, reported apart from the page's findings.
    assert "TOOL LIMITATION: no single item could be put in front" in to_item and "if (!sawItem) return { tool: true" in to_item
    sent = _mjs_section("// --- minute 4: the sentences", "// --- minute 7")
    assert "if (s.tool) R.limits.push(" in sent
    assert '"## Tool limitations (not faults of the page)"' in PY.read_text()


def test_the_gate_lines_say_what_was_sent_and_check_gate_says_it_fails():
    """F5, F6."""
    gl = _pure("gate_line")["gate_line"]
    assert gl({"sentence": 1, "ok": True, "spent": 0, "sent": True}) == "sentence 1: admitted, counted $0, sent"
    assert gl({"sentence": 2, "ok": True, "spent": 0, "sent": False}) == "sentence 2: admitted, counted $0, NOT sent"
    assert gl({"sentence": 3, "ok": True, "spent": 0}) == "sentence 3: admitted, counted $0, sent: not recorded"
    assert gl({"sentence": 4, "ok": False, "spent": None, "why": "not tried after a refusal", "sent": False}).startswith("sentence 4: refused, counted -, not sent")
    assert gl({"answer": "later friday", "ok": False, "spent": 0.29, "why": "x", "instead": "keep"}) == \
        'answer "later friday": refused, counted $0.29, not sent: x; "keep" said instead'
    src = PY.read_text()
    doc = ast.get_docstring(ast.parse(src))
    assert "reports FAIL and exits 1 BY DESIGN" in " ".join(doc.split())
    assert "the run then reports FAIL and exits" in src and '"1 by design")' in src



# --- fix round 2 (the re-review: R1, X2, N1, N2, N3) ---------------------------------------------------------------------------

def _clips():
    tree = ast.parse(PY.read_text())
    for n in tree.body:
        if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", None) == "CLIPS":
            return ast.literal_eval(n.value)
    raise AssertionError("no CLIPS")


def _first_word():
    tree = ast.parse(PY.read_text())
    return next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", None) == "GATE_FIRST_WORD")


def test_every_word_the_driver_can_say_has_a_clip():
    """R1. The words are collected by RUNNING the driver's own choosers over every kind of screen and state (`answerWord`,
    `insteadOf`, `toItemWord`, `BEFORE_INSTEAD`, `SPOKEN`, and --check-gate's first word), and the source is held to saying only
    what those choosers give; each word must be a key of CLIPS, the clips the soak's microphone can play."""
    first = _first_word()
    words = set(_node(f"""
const looks = [{{ check: true, st: 'listening' }}, {{ item: 'task', st: 'asking', q: 'Apply 2 changes?' }}, {{ item: 'task', st: 'asking', q: 'Keep it?' }},
  {{ item: 'task', st: 'listening', opts: ['keep', 'done', 'later', 'drop', 'until:x'] }}, {{ item: 'task', st: 'listening', opts: [] }},
  {{ item: 'card', st: 'listening', opts: ['create', 'dismiss'] }}, {{ item: 'group', key: 'g:1', st: 'listening', opts: ['keep_all'] }},
  {{ item: 'settled', st: 'listening', opts: [] }}, {{ fin: 'All 3 looked at.', st: 'listening' }}, {{}}];
const said = new Set([m.SPOKEN, m.BEFORE_INSTEAD]);
for (const l of looks) {{
  said.add(m.insteadOf(l));
  for (const paid of [false, true]) for (const tried of [new Set(), new Set(['g:1'])]) {{ const w = m.toItemWord(l, paid, tried).word; if (w) said.add(w); }}
  for (let cyc = 0; cyc <= m.CYCLE.length; cyc++) for (const yn of [0, 1]) for (const after of [false, true]) for (const fw of ['', {json.dumps(first)}])
    said.add(m.answerWord(l, {{ cyc, yn, afterSentence: after, firstWord: fw }}).word);
}}
out([...said]);"""))
    assert words - {None, ""} == words and len(words) >= 10
    missing = sorted(words - set(_clips()))
    assert not missing, f"words the driver can say with no clip: {missing}"
    # The driver says only what those choosers give: every say goes through admit, whose word is the chooser's or its `instead`.
    src = _code(MJS.read_text())
    step = _mjs_section("const step = async () =>", "const quarterMaybe")
    to_item = _mjs_section("const toItem = async", "// --- minute 4")
    assert "answerWord(s, ans)" in step and "admit(word, s, insteadOf(s))" in step
    assert "toItemWord(s, nSent > 0, tried)" in to_item and "admit(plan.word, s, BEFORE_INSTEAD)" in to_item
    assert sorted(re.findall(r"\badmit\((.*?)\);", src)) == ["plan.word, s, BEFORE_INSTEAD", "word, s, insteadOf(s)"]
    assert set(re.findall(r"\bawait say\(([^,]+),", src)) == {"ad.word"}
    assert re.findall(r"__soak\.say\(w\), (\w+)\)", src) == ["word", "SPOKEN"]
    # A word the page cannot play is a finding and the run goes on; a driver that dies anyway is still said plainly.
    say = _mjs_section("const say = async (word, s) =>", "// One step of the loop")
    assert ".catch(" in say and "finding('the soak microphone could not say a word'" in say
    assert '"the driver ran to the end", "ok": False' in PY.read_text()


def test_the_words_before_a_sentence_and_the_tool_limitation_are_pure():
    """N2, N3."""
    r = _node("""
const t = new Set();
const g = k => ({ item: 'group', key: k, st: 'listening', opts: ['keep_all', 'one_by_one'] });
const a = m.toItemWord(g('g:1'), true, t);
const b = m.toItemWord(g('g:1'), true, a.tried);
const c = m.toItemWord(g('g:2'), true, b.tried);
out([a.word, b.word, c.word, [...c.tried].sort(), t.size,
     m.sawAnItem({ item: 'task' }), m.sawAnItem({ item: 'card' }), m.sawAnItem({ item: 'settled' }), m.sawAnItem({ item: 'group' }),
     m.sawAnItem({ check: true }), m.sawAnItem({ fin: 'x' }), m.sawAnItem(null)]);""")
    assert r[:4] == ["one by one", "next", "one by one", ["g:1", "g:2"]]
    assert r[4] == 0                                          # the caller's set is not changed in place
    assert r[5:] == [True, True, True, False, False, False, False]
    to_item = _mjs_section("const toItem = async", "// --- minute 4")
    assert "if (sawAnItem(s)) sawItem = true;" in to_item and "tried = plan.tried;" in to_item



def test_the_init_scripts_count_leaves_the_panel_out():
    """Fix round 2, seen in the five-group run: the baseline drawn on a group (no note box) and after Stop on a task's card (its
    note box's keydown) failed the init script's exact count, 42 → 43, with nothing leaking. The count leaves out what lies inside
    #panel, as the Chromium figure does, and says it beside."""
    init = MJS.read_text()
    snap = init[init.index("S.snap = () => {"):init.index("S.media = [];")]
    assert "isPanel: t === pan, inPanel: !!(pan && e.node && pan.contains(t)) });" in snap
    assert "if (where === 'detached') { detached++; continue; }" in snap and "if (where === 'inside') { panel++; continue; }" in snap
    assert snap.index("panel++") < snap.index("counts[e.k] = (counts[e.k] || 0) + 1; listeners++;")
    assert "return { detached, panel," in snap
    assert "inside #panel {base.get('panel')}→{after.get('panel')} (not compared" in PY.read_text()



# --- fix round 3 (the second re-review: R2, C2) --------------------------------------------------------------------------------

def test_a_listener_on_the_panel_element_itself_counts_outside():
    """R2. #panel is never replaced by render(): a listener on it is outside, in the init script's exact count and in Chromium's
    figure alike; only what the panel DRAWS is set apart."""
    r = _node("""out([m.placeOf({ node: true, connected: true, isPanel: true, inPanel: true }),
     m.placeOf({ node: true, connected: true, isPanel: false, inPanel: true }),
     m.placeOf({ node: false }), m.placeOf({ node: true, connected: true, isPanel: false, inPanel: false }),
     m.placeOf({ node: true, connected: false, isPanel: false, inPanel: false }), m.placeOf({ node: true, connected: false, isPanel: false, inPanel: true }),
     m.placeOf(null),
     m.panelDescendants([{ backendNodeId: 7 }, { backendNodeId: 7 }, { backendNodeId: 9 }, { backendNodeId: 11 }], 7),
     m.panelDescendants([{ backendNodeId: 9 }], 7), m.panelDescendants([], 7), m.panelDescendants(null, 7), m.panelDescendants([{ backendNodeId: 9 }], null)]);""")
    # #panel itself outside; a child inside; window / document / a track (not nodes) outside; the body or the bar (connected,
    # not in the panel) outside; a former child no longer in the page detached.
    assert r == ["outside", "inside", "outside", "outside", "detached", "detached", "outside", 2, 1, 0, None, None]
    src = MJS.read_text()
    assert "const placeOf = ${placeOf.toString()};" in src                 # the init script runs this very function
    pl = _mjs_section("const panelListeners = async", "const detachedListeners = async")
    assert "DOM.describeNode" in pl and "panelDescendants(listeners, d && d.node ? d.node.backendNodeId : null)" in pl


# The reviewer's H2 (a listener added to #panel ITSELF at every redraw): at 0fc5390 the panel figure counted #panel's own
# listeners, so quarter 174 − 47 − 32 = 95 and after Stop 197 − 63 − 32 = 102 passed, and the detached room widened to 63.
# With only the panel's descendants subtracted (H2_FIXED: the figures of this round's own H2 run), the growth is outside.
H2_OLD = {"baseline": (123, 38, 0), "start": (164, 38, 32), "quarter": (174, 47, 32), "after_stop": (197, 63, 32)}
H2_FIXED = {"baseline": (123, 32, 0), "start": (164, 31, 32), "quarter": (174, 25, 32), "after_stop": (196, 29, 32)}   # 117 → 135


def _met3(fig):
    return {k: {"listeners": a, "panel_listeners": b, "detached_listeners": c} for k, (a, b, c) in fig.items()}


def test_a_leak_on_the_panel_element_fails_and_cannot_widen_the_detached_room():
    lc = _pure("_outside", "listener_checks")["listener_checks"]
    old = lc(_met3(H2_OLD))
    assert old[0]["ok"] is True and old[2]["detail"].endswith("the quarter's + 63, the largest #panel figure)")   # the blind spot as it was
    new = lc(_met3(H2_FIXED))
    assert new[0]["ok"] is False                                         # the leak is outside now: the outside check fails
    assert max(v[1] for v in H2_FIXED.values()) < 40                     # the room is the panel's descendants, not the leak
    assert new[2]["ok"] is True


def test_a_refusal_fallback_is_one_word_with_a_clip():
    """C2. What replaces a refused answer is said without the gate, so it must be one word (never handed to Claude) and have a clip."""
    words = _node("""const looks = [{ check: true }, { item: 'task', opts: ['keep'] }, { item: 'task', opts: [] }, { item: 'group', opts: ['keep_all'] },
  { item: 'group', opts: [] }, { item: 'card', opts: ['create'] }, { item: 'settled' }, { fin: 'x' }, {}, null];
out([...new Set(looks.map(m.insteadOf).concat([m.BEFORE_INSTEAD]))].map(w => [w, m.needsGate(w, 5, 2), w.split(' ').length]));""")
    assert words and all(gate is False and n == 1 for _, gate, n in words), words
    assert {w for w, _, _ in words} <= set(_clips())
