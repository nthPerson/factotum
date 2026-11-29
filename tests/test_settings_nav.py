"""The navigation round of 2026-11-26: the tab row's new order (Today, Review, Chat, Search, Timeline, Projects, Log, Settings),
Settings in named sections with a sticky menu that marks every section on the screen, and the same menu in the voice guide.

The menu is one pure component (`secNavHtml`), handed its items and words; Settings' sections are made by wrapping what
`renderSettings` returns (`settingsSectioned`, pure), never by rewriting its statements (it is glue the frozen-controller
differential compares statement by statement). Run in node on its stdin, as the other page tests are."""
import json
import re
import subprocess
from html.parser import HTMLParser

import pytest

from factotum import api
from test_aloud_page import HTML, JS, NODE, STUBS, _controller, _fn

# Stats, stage 1s (the lead's ruling): the Stats tab stands between Projects and Log; Talk stays off it (its set below is unchanged).
# The Calendar tab, stage 2 (moved on purpose): Calendar stands after Timeline.
ORDER = ["today", "calendar", "review", "chat", "search", "timeline", "projects", "stats", "log", "settings"]  # moved on purpose (calendar edit and Talk, 2026-11-28): Calendar is the second tab
SECTIONS = ["review", "voice", "notifications", "inputs", "accounts", "outputs", "claude", "web", "handoff", "machines", "passkeys",
            "stats", "connections"]
BAD = "<img src=x onerror=alert(1)> &quot; ' \" $&"


def _consts(*names):
    out = []
    for n in names:
        m = re.search(rf"\n  const {n} = .*", JS)
        assert m, n
        out.append(m.group(0))
    return "\n".join(out)


def _node(body, funcs=(), consts=(), pre=""):
    if NODE is None:
        pytest.skip("node is not installed")
    # Written synchronously: Settings' whole page is over a pipe's buffer, and process.exit() would cut an asynchronous write.
    sync = "console.log = (...a) => require('fs').writeSync(1, a.join(' ') + '\\n');\n"
    script = (sync + STUBS + _controller() + "\n" + _consts(*consts) + "\n" + "\n".join(_fn(n) for n in funcs) + "\n" + pre
              + "\n(async () => {\n" + body + "\n})().then(() => process.exit(0), e => { console.error(e && e.stack || e); process.exit(1); });\n")
    out = subprocess.run([NODE, "-"], input=script, capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr[-3000:]
    return json.loads(out.stdout.strip().splitlines()[-1])


# ---------- 1. the tab order ----------

def test_the_tab_row_is_in_the_new_order_everywhere():
    assert re.findall(r'<button role="tab" data-tab="(\w+)"', HTML) == ORDER
    assert re.findall(r'data-tab="(\w+)" aria-selected="true"', HTML) == ["today"]
    tabs = re.search(r"\n  const TABS = \[([^\]]*)\];", JS).group(1)
    assert re.findall(r"'(\w+)'", tabs) == ORDER
    assert list(api.PAGE_TABS) == ORDER
    # Talk stays on the same tabs (stats since task stats 1v: Talk and the stack on the Stats tab), and the selected tab is
    # still scrolled into view on a phone, however it was opened
    # moved on purpose (calendar edit and Talk, 2026-11-28): Talk and the stack are drawn on the Calendar tab too
    talk = re.search(r"\n  const ALOUD_TALK_TABS = \[([^\]]*)\];", JS).group(1)
    assert set(re.findall(r"'(\w+)'", talk)) == {"today", "calendar", "timeline", "projects", "search", "review", "stats"}
    assert "if (b.dataset.tab === ui.tab && PHONE() && b.scrollIntoView) b.scrollIntoView({ block: 'nearest', inline: 'center' })" in _fn("render")


# ---------- 2. the menu, pure ----------

MENU = ("secNavHtml", "secOnScreen", "secTarget", "secNavDelta")


def test_the_menu_marks_the_sections_on_the_screen_and_draws_every_word_as_text():
    r = _node(r"""
const B = """ + json.dumps(BAD) + r""";
const items = [{ key: 'a', name: 'Alpha' }, { key: 'b', name: B, sub: true }, { key: B, name: 'Gone', off: true }, null, { name: 'no key' }];
const out = { html: secNavHtml(items, ['b', B], B, 'setnav'), none: secNavHtml(null, null, 'x'), odd: secNavHtml('x', 'y', null) };
console.log(JSON.stringify(out));""", funcs=MENU)
    h = r["html"]
    assert "<img" not in h and "&lt;img src=x onerror=alert(1)&gt;" in h
    btns = re.findall(r"<button [^>]*>", h)
    assert len(btns) == 3                                            # a null item or one with no key draws nothing
    assert 'data-secnav="a"' in btns[0] and "aria-current" not in btns[0]
    assert 'class="secb sub"' in btns[1] and 'aria-current="true"' in btns[1]
    assert 'class="secb off"' in btns[2] and 'aria-current="true"' in btns[2]
    assert h.startswith('<nav class="secnav setnav" aria-label="&lt;img') and h.endswith("</nav>")
    assert all('type="button"' in b for b in btns)
    assert r["none"] == '<nav class="secnav" aria-label="x"></nav>' and "<button" not in r["odd"]


def test_on_the_screen_is_any_part_inside_the_band_and_the_targets_are_below_the_sticky_rows():
    r = _node(r"""
const rects = [{ key: 'a', top: -500, bottom: 100 }, { key: 'b', top: 100, bottom: 700 }, { key: 'c', top: 700, bottom: 1200 },
               { key: 'd', top: 895, bottom: 1400 }, { key: 'e', top: -300, bottom: 125 }, null];
console.log(JSON.stringify({ on: secOnScreen(rects, 120, 900), none: secOnScreen(null, 0, 10),
  t1: secTarget(1000, 450, 130, 8), t0: secTarget(10, 20, 130, 8),
  d0: secNavDelta(0, 390, 20, 80, 16), dl: secNavDelta(0, 390, -60, -10, 16), dr: secNavDelta(0, 390, 400, 470, 16) }));""", funcs=MENU)
    assert r["on"] == ["b", "c"] and r["none"] == []                 # a sliver of 4 or 5 px at an edge is not on the screen
    assert r["t1"] == 1312 and r["t0"] == 0                          # the heading lands 8 px under the sticky rows, never above 0
    assert r["d0"] == 0 and r["dl"] == -76 and r["dr"] == 384


# ---------- 2. Settings in sections ----------

SETTINGS_FUNCS = ("renderSettings", "settingsSectioned", "secNavHtml", "sourcesSettingsHtml", "handoffSettingsHtml", "machinesSettingsHtml",
                  "passkeysSettingsHtml", "voiceGuideLinkHtml", "voiceOptionsHtml", "rippleModels", "passkeysOf", "handoffReadyWords", "handoffAgo",
                  "statsSettingsHtml", "statsCanvasLine", "statsFill", "tagsSettingsHtml", "tagsState")      # stats, stage 1s: Settings → Stats' Canvas read; 1b: the tags section
SETTINGS_PRE = r"""
let settings = null, connectors = { url: 'https://x/mcp', connectors: [], armed_until: null }, rippleInfo = null, pushInfo = {}, srcProblem = '';
const settingsDirty = new Map(), loadSettings = () => {}, loadPush = () => {};
const pushDeviceHtml = () => '<div class="field"><label>This device</label><div><button id="push-on">On</button></div></div>';
const pushDevicesHtml = () => '<p class="hint">none</p>';
const hoffMore = { setOpen: true, pkBusy: false, pkLine: '', pk: [] }, hoff = { checks: {} };
aloud.voices = { list: ['af_heart'] }; aloud.info = { enabled: true, ready: true, assist: true };
const location = { hostname: 'h', origin: 'https://h' };
settings = { config_file: 'config/factotum.yaml', accounts: [{ address: 'a@b', display: 'A', roles: ['monitor'], enabled: true }],
  effective: { 'review.aloud.enabled': true, 'assistant.enabled': true, 'speech.voice': 'af_heart', 'notify.provider': 'app', 'handoff.enabled': true },
  assistant_sources: [], handoff: { machines: [{ name: 'desk', route: 'ssh', folders: [], approvers: [] }], orphans: [] } };
"""
SETTINGS_CONSTS = ("HANDOFF_WORD", "HANDOFF_WHERE", "HANDOFF_MAY", "GUIDE_WORD", "LOOKUP_WORD", "SECNAV_WORD", "SETTINGS_SECS", "SETTINGS_VOICE", "TIME_WORD", "STATS_WORD", "stv", "TAG_WORD", "tgs")


class _Where(HTMLParser):
    """Which section (innermost) each control, id and heading lies in."""
    def __init__(self):
        super().__init__()
        self.stack, self.keys, self.ids, self.order, self.depth = [], {}, {}, [], 0
        self.navs = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "section":
            self.stack.append(a.get("data-setsec"))
            if a.get("data-setsec"):
                self.order.append(a["data-setsec"])
        here = next((s for s in reversed(self.stack) if s), None)
        if a.get("data-key"):
            self.keys.setdefault(a["data-key"], []).append(here)
        if a.get("id"):
            self.ids.setdefault(a["id"], []).append(here)
        if a.get("data-secnav") is not None:
            self.navs.append((a["data-secnav"], a.get("class"), a.get("aria-current")))

    def handle_endtag(self, tag):
        if tag == "section":
            self.stack.pop()


def _where(html):
    w = _Where()
    w.feed(html)
    assert w.stack == []
    return w


def test_settings_comes_in_its_sections_with_every_control_kept():
    r = _node(r"""
const plain = renderSettings();
const html = settingsSectioned(plain, SETTINGS_SECS, SECNAV_WORD, ['voice', 'notifications'], SETTINGS_VOICE);
console.log(JSON.stringify({ plain, html, again: settingsSectioned(html, SETTINGS_SECS, SECNAV_WORD, [], SETTINGS_VOICE),
  loading: settingsSectioned('<div class="empty">Loading settings…</div>', SETTINGS_SECS, SECNAV_WORD, [], SETTINGS_VOICE) }));""",
              funcs=SETTINGS_FUNCS, consts=SETTINGS_CONSTS, pre=SETTINGS_PRE)
    plain, html = r["plain"], r["html"]
    before, after = _where(plain), _where(html)
    # nothing added or removed: the same controls and ids, each once
    assert {k: len(v) for k, v in before.keys.items()} == {k: len(v) for k, v in after.keys.items()}
    assert set(before.ids) <= set(after.ids) and all(len(v) == 1 for v in after.ids.values())
    # the sections, in the brief's order, Machines and folders and Passkeys inside Hand-off
    assert after.order == SECTIONS
    assert [n[0] for n in after.navs] == SECTIONS
    assert [n[0] for n in after.navs if "sub" in (n[1] or "")] == ["machines", "passkeys"]
    assert [n[0] for n in after.navs if n[2] == "true"] == ["voice", "notifications"]
    sec = lambda key: after.keys[key][0]
    for k in ("notify.review_time", "lifecycle.fade_days", "lifecycle.review_cap", "review.recommend", "review.group_alike",
              "links.suggestions_per_review"):
        assert sec(k) == "review", k
    for k in ("review.aloud.enabled", "review.aloud.listen", "review.aloud.sentences", "claude.aloud.model", "assistant.enabled", "speech.voice"):
        assert sec(k) == "voice", k
    assert after.ids["voice-guide-link"] == ["voice"] and after.ids["aloud-sample"] == ["voice"]
    for k, s in (("notify.provider", "notifications"), ("sources.plaud.enabled", "inputs"), ("sinks.notion_notes.enabled", "outputs"),
                 ("claude.planner.enabled", "claude"), ("claude.budgets_usd.chat_turn", "claude"), ("assistant.web.enabled", "web"),
                 ("handoff.enabled", "handoff"), ("stats.time.ask", "stats"), ("server.oauth.enabled", "connections"), ("server.mcp_writes", "connections")):
        assert sec(k) == s, k
    assert after.ids["acc-0-address"] == ["accounts"] and after.ids["acc-add"] == ["accounts"] and after.ids["pk-label"] == ["passkeys"]
    assert after.ids["settings-save"] == ["connections"]
    # the headings keep their words; the new ones come from the word tables; each is the section's label
    for key, text in (("review", "Review and lifecycle"), ("voice", "Voice"), ("web", "Web lookups and your sources"), ("handoff", "Hand-off"),
                      ("machines", "Machines and folders"), ("passkeys", "Passkeys"), ("connections", "Connections")):
        assert re.search(rf'<section class="setsec[^"]*" data-setsec="{key}" aria-labelledby="set-{key}"><h[34][^>]* id="set-{key}">{re.escape(text)}</h[34]>', html), key
    # the menu stands before the settings, inside the page's own wrapper; a drawn page is never sectioned twice; loading is as it was
    assert html.startswith('<div class="setpage"><nav class="secnav setnav" aria-label="Settings sections">')
    assert r["again"] == html and r["loading"] == '<div class="empty">Loading settings…</div>'


def test_a_heading_the_table_does_not_know_is_a_section_of_its_own():
    r = _node(r"""
const html = '<div class="settings"><div class="note">n</div><h3>Review and lifecycle</h3>a<h3>Odd &amp; new</h3>b<h3>Connections</h3>c</div>';
console.log(JSON.stringify({ html: settingsSectioned(html, SETTINGS_SECS, SECNAV_WORD, [], SETTINGS_VOICE) }));""",
              funcs=MENU + ("settingsSectioned",), consts=SETTINGS_CONSTS)
    w = _where(r["html"])
    assert w.order == ["review", "more-1", "connections"] and ">Odd &amp; new</button>" in r["html"]
    assert '<div class="note">n</div><section' in r["html"]


def test_the_page_draws_settings_sectioned_and_marks_the_menu_after_every_draw():
    render = _fn("render")
    assert "settings: settingsPage }" in render
    # after the draw, before the header's control (whose line stays the last: tests/test_voice_guide_page.py)
    assert render.index("settingsNavLook(true);") < render.index("voiceGuideControl();")
    page = _fn("settingsPage")
    assert "renderSettings()" in page and "settingsSectioned(" in page and "setNav.on" in page
    # renderSettings itself is 8fb301c's glue as declared: the sections never touch its statements
    rs = _fn("renderSettings")
    assert "settingsSectioned" not in rs and "secNav" not in rs and "data-setsec" not in rs


def test_one_listener_each_no_timer_and_no_observer_that_could_pile_up():
    lines = JS.splitlines()
    assert lines.count("  window.addEventListener('scroll', secNavSoon, { passive: true });") == 1
    assert lines.count("  window.addEventListener('resize', secNavSoon);") == 1
    assert lines.count("  document.getElementById('voice-guide').addEventListener('scroll', secNavSoon, { capture: true, passive: true });") == 1
    assert lines.count("  document.addEventListener('click', secNavClick);") == 1
    code = "".join(_fn(n) for n in ("secNavSoon", "secNavApply", "settingsNavLook", "voiceGuideNavLook", "secNavClick", "secNavBars", "settingsPage"))
    assert "setInterval" not in code and "setTimeout" not in code and "IntersectionObserver" not in code
    assert "requestAnimationFrame" in _fn("secNavSoon")
    assert JS.count("new ResizeObserver(") == 1                     # the voice bar's height, observed once at load
    # the menu's tap moves no address and never names the voice's controller
    for n in ("secNavClick", "secNavApply", "settingsNavLook", "voiceGuideNavLook", "settingsSectioned", "secNavHtml", "settingsPage"):
        body = re.sub(r"'(?:[^'\\\n]|\\.)*'", "''", _fn(n))
        assert not re.search(r"\baloud", body, re.I), n
        assert "pushState" not in body and "location.hash" not in body, n


TAP_PRE = r"""
const win = { y: 2000, innerHeight: 800, scrolled: [], rm: false };
window.scrollTo = o => win.scrolled.push(o); window.matchMedia = q => ({ matches: win.rm });
Object.defineProperty(window, 'scrollY', { get: () => win.y }); Object.defineProperty(window, 'innerHeight', { get: () => win.innerHeight });
const getComputedStyle = el => ({ top: el.stickyTop + 'px' });
"""


def test_the_marks_follow_the_screen_and_a_tap_lands_the_heading_under_the_sticky_rows():
    """settingsNavLook and secNavClick on a fake panel: the boxes as a browser would give them at one scroll position."""
    r = _node(r"""
const mkBtn = key => ({ dataset: { secnav: key }, attrs: {}, setAttribute(k, v) { this.attrs[k] = v; }, removeAttribute(k) { delete this.attrs[k]; },
  getBoundingClientRect: () => ({ left: 0, right: 60 }), closest(s) { return s === '[data-secnav]' ? this : s === '.secnav' ? nav : null; } });
const btns = ['review', 'voice', 'notifications'].map(mkBtn);
const nav = { stickyTop: 83, offsetHeight: 44, scrollLeft: 0, querySelectorAll: () => btns, getBoundingClientRect: () => ({ top: 83, bottom: 127, left: 0, right: 390 }) };
const head = { focused: 0, attrs: {}, hasAttribute(k) { return k in this.attrs; }, setAttribute(k, v) { this.attrs[k] = v; }, focus(o) { this.focused++; this.opts = o; },
  getBoundingClientRect: () => ({ top: 1000 }) };
const mkSec = (key, top, bottom) => ({ dataset: { setsec: key }, getBoundingClientRect: () => ({ top, bottom }), querySelector: s => key === 'notifications' ? head : null });
const secs = [mkSec('review', -900, 300), mkSec('voice', 300, 1000), mkSec('notifications', 1000, 1600)];
const panel = { querySelector: s => s === '.secnav' ? nav : null, querySelectorAll: s => s === '[data-setsec]' ? secs : [] };
document.getElementById = id => id === 'panel' ? panel : null;
settingsNavLook(true);
const out = { marks: btns.map(b => b.attrs['aria-current'] || null), on: setNav.on.slice() };
const ev = { target: btns[2], prevented: 0, preventDefault() { this.prevented++; } };
secNavClick(ev);
out.scrolled = win.scrolled; out.focus = [head.focused, head.attrs.tabindex, head.opts]; out.prevented = ev.prevented;
win.rm = true; secNavClick(ev); out.reduced = win.scrolled[1].behavior;
panel.querySelector = () => null; settingsNavLook(true); out.left = setNav.on;
console.log(JSON.stringify(out));""", funcs=MENU + ("secNavApply", "settingsNavLook", "secNavClick"), consts=("setNav",), pre=TAP_PRE)
    assert r["marks"] == ["true", "true", None] and r["on"] == ["review", "voice"]
    assert r["scrolled"][0] == {"top": 2000 + 1000 - (83 + 44) - 8, "behavior": "smooth"} and r["reduced"] == "auto"
    assert r["focus"] == [1, "-1", {"preventScroll": True}] and r["prevented"] == 1
    assert r["left"] == []                                          # Settings left: nothing held for it


# ---------- 3. the voice guide's menu ----------

def test_the_guide_has_the_menu_under_its_close_with_switched_off_groups_lesser():
    r = _node(r"""
const G = { mode: 'review', costs: 'c', howto: [{ title: 'Start', steps: ['Tap Talk.'] }],
  groups: [{ key: 'review', title: 'On Review', when: 'w', entries: [{ say: 'keep', does: 'Keeps it.', via: 'fast', off: null }] },
           { key: 'lookups', title: 'Looking things up', when: 'w', entries: [{ say: 'look it up', does: 'Looks.', via: 'model', off: 'Turn on Web lookups.' }] },
           null, { key: 'empty', title: 'Empty', when: 'w', entries: [] }] };
console.log(JSON.stringify({ html: voiceGuideHtml(G, GUIDE_WORD, ['g-lookups']), loading: voiceGuideHtml(null, GUIDE_WORD, []) }));""",
              funcs=("voiceGuideHtml", "secNavHtml"), consts=("GUIDE_WORD",))
    h = r["html"]
    assert h.index('<div class="vghead">') < h.index('<nav class="secnav vgnav"') < h.index('<div class="vgbody">')
    w = _where(h)
    assert w.order == ["howto", "g-review", "g-lookups", "g-empty"] and [n[0] for n in w.navs] == w.order
    assert [n for n in w.navs if n[1] and "off" in n[1].split()] == [("g-lookups", "secb off", "true")]
    assert re.search(r'<button type="button" class="secb" data-secnav="howto">How it works</button>', h)
    assert '<nav class="secnav vgnav" aria-label="Sections">' in h and "secnav" not in r["loading"]


# ---------- 4. a row with many chips keeps a readable name (the owner's item of 2026-11-26) ----------

def test_a_rows_chips_are_capped_and_its_name_keeps_a_floor():
    """On a desktop the chips' track was `auto`: eight chips took their whole one-line width and the name was left a sliver
    that broke inside words ("Sustaina / ble"). The chips' track is capped (past the cap they wrap, right-aligned), the
    name's track has a floor of 16rem; the phone's stacked rows and the assistant's narrow column are as they were. The
    browser measurement is in the round's report (a row with nine chips at 1280 and 1900 px)."""
    css = (api.WEB / "app.css").read_text(encoding="utf-8")
    desk = re.search(r"\n\.row \.main \{ display: grid; grid-template-columns: ([^;]+);", css).group(1)
    assert re.fullmatch(r"22px minmax\(min\(16rem, 100%\), 1fr\) fit-content\(\d\d%\) auto", desk), desk
    cap = int(re.search(r"fit-content\((\d\d)%\)", desk).group(1))
    assert 50 <= cap <= 62
    assert ".row .title { grid-area: title; min-width: 0; overflow-wrap: anywhere; }" in css      # one long unbroken string still wraps
    assert ".row .meta { grid-area: meta; display: flex; align-items: center; gap: 6px; flex-wrap: wrap; justify-content: flex-end; }" in css
    phone = css[css.index("@media (max-width: 700px) {\n  .row .main"):]
    assert phone.startswith("@media (max-width: 700px) {\n  .row .main { grid-template-columns: 24px minmax(0, 1fr) 36px; grid-template-areas: \"ck title chev\" \". meta meta\";")
    assert "body.assist-on main:not(.rail-min) .row .main { grid-template-columns: 24px minmax(0, 1fr) 36px; grid-template-areas: \"ck title chev\" \". meta meta\"; }" in css
