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
    assert len(paid) == 2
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
