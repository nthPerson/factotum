"""The fix round of 2026-11-26, item 4: Today came back drawn at its bottom on a phone. The cause: a tab change never moved
the window's scroll, so the place a long tab (Timeline, Settings, the Log, Review) was scrolled to carried over to the tab
entered, clamped to its height, and Today was drawn at its bottom (reproduced in Chromium at 390×844 on a copy: Settings
scrolled to 8790, a tap on Today drew Today at 1384, its bottom; with no scroll on the other tab Today stayed at 0, paused
voice session or not). A tap on the tab row now shows the tab's top: the window is scrolled to the top AFTER go() put the
new address (so the browser keeps the place of the tab left, and Back restores it), but on Chat, which scrolls itself to its
newest message."""
import json
import re
import subprocess

import pytest

from test_aloud_page import JS, NODE


def _listener() -> str:
    lines = [x for x in JS.splitlines() if x.strip().startswith("document.getElementById('tabs').addEventListener('click'")]
    assert len(lines) == 1
    return lines[0]


def test_a_tap_on_the_tab_row_shows_the_tabs_top():
    if NODE is None:
        pytest.skip("node is not installed")
    script = r"""
const order = []; let handler = null;
const document = { getElementById: id => id === 'tabs' ? { addEventListener: (k, f) => { if (k === 'click') handler = f; } } : null };
const window = { scrollTo: (x, y) => order.push(['scrollTo', x, y]) };
function go(tab) { order.push(['go', tab]); }
""" + _listener() + r"""
handler({ target: { closest: s => s === 'button' ? { dataset: { tab: 'today' } } : null } });
handler({ target: { closest: s => null } });
handler({ target: { closest: s => s === 'button' ? { dataset: { tab: 'chat' } } : null } });
console.log(JSON.stringify(order));
"""
    got = subprocess.run([NODE, "-"], input=script, capture_output=True, text=True, timeout=30)
    assert got.returncode == 0, got.stderr
    assert json.loads(got.stdout.strip()) == [["go", "today"], ["scrollTo", 0, 0], ["go", "chat"]]


def test_go_itself_and_back_keep_their_scroll():
    """Only the tab row's tap scrolls: go() (used before a jump to a task's row, and by Chat) and the address's popstate are
    as they were."""
    go = next(x for x in JS.splitlines() if x.strip().startswith("function go(tab)"))
    assert "scrollTo" not in go
    assert not re.search(r"addEventListener\('popstate'[^\n]*scrollTo\(0, 0\)", JS)
