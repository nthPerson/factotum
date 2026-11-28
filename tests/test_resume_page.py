"""Task stats stage 3, Task 3: "Resume context" on the Stats tab. The section opened from a button in the tab's bar, read for the tab's own
period (GET /api/stats/resume, the contract of Task 2), drawn in each state (ok, nothing_visible, refused) with the server's text as text in a
<pre>, Copy and Download of exactly the server's words, and the public preview drawing its highlights section when nothing is public. The page's
functions are cut out of factotum/web/app.js by name and run in node on its stdin (the stubs of tests/test_stats_page.py)."""
import json
import re
import subprocess

import pytest

import test_stats_page as SP
from test_aloud_page import JS, NODE, _fn
from test_public_page import LISTING

BAD = "</pre><img src=x onerror=1>"
FORBIDDEN = ("blocked", "dependency", "worked", "logged", "spent", "weekend", "day off", "working week", "verified", "accurate")

RESUME_FUNCS = ("resumeQuery", "resumeFields", "resumeHtml", "resumeToggle", "resumeSync", "resumeRead", "resumeTap", "resumeCopy", "resumeSaid", "resumeDownload")
PUBLIC_FUNCS = ("publicPreviewHtml", "publicHeadHtml", "publicSha", "publicStaleHtml", "publicHighlightsHtml", "publicHlItemHtml", "publicHlBase",
                "publicHlFlags", "publicHlAuds", "publicHas", "publicConflictsHtml", "publicListsHtml", "publicNotesHtml", "publicActsHtml",
                "publicFramesHtml", "publicSwitchCost", "publicAnswerHtml", "publicFlagsNow", "publicHlReady", "publicHlItem")

# the stubs this file adds: a GET fetch (the download), the link clicked in code, the clipboard, the object address
EXTRA = r"""
const fetched = [], clicked = [], revoked = [], copied = [];
let fetchAnswer = () => ({ ok: true, status: 200, blob: async () => ({ size: 3 }), json: async () => ({}) });
const fetch = async (path, opts) => { fetched.push([path, opts]); return fetchAnswer(path); };
const document = { activeElement: null, getElementById: id => null,
  createElement: tag => ({ tag, style: {}, click() { clicked.push({ href: this.href, download: this.download }); }, remove() {} }),
  body: { appendChild() {} } };
const URL = { createObjectURL: b => 'blob:1', revokeObjectURL: u => { revoked.push(u); } };
const setTimeout = f => { f(); return 0; };
let clip = null;
const navigator = { get clipboard() { return clip; } };
const pub = { view: null, msg: {}, busy: '' };
const publicState = () => ({ hl: null });
"""


def _run(body, data=None):
    if NODE is None:
        pytest.skip("node is not installed")
    h = SP.HARNESS
    h = re.sub(r"const fetch = async .*\n", "", h)
    h = h.replace("const setTimeout = () => 0;", "")
    h = re.sub(r"const document = \{[^\n]*\n", "", h)
    consts = list(dict.fromkeys(list(SP.CONSTS) + ["RESUME_WORD", "PUBLIC_WORD"]))
    code = "\n".join(SP._const(c) for c in consts) + "\n" + "\n".join(_fn(f) for f in dict.fromkeys(SP.FUNCS + RESUME_FUNCS + PUBLIC_FUNCS))
    script = (h + EXTRA + code + f"\nconst DATA = {json.dumps(data or {})};\n(async () => {{\nconst out = {{}};\n" + body
              + "\nrequire('fs').writeSync(1, JSON.stringify(out) + '\\n');\n})().then(() => process.exit(0), e => { console.error(e && e.stack || e); process.exit(1); });\n")
    got = subprocess.run([NODE, "-"], input=script, capture_output=True, text=True, timeout=30)
    assert got.returncode == 0, got.stderr[-3000:]
    return json.loads(got.stdout.strip().splitlines()[-1])


OK = {"state": "ok", "from": "2026-09-01", "to": "2026-11-30", "text": "Private line\n## " + BAD + "\n- 12 tasks & more",
      "file": "resume-context-2026-09-01-to-2026-11-30.md"}
NOTHING = {"state": "nothing_visible", "text": "Nothing is set for the resume yet."}
REFUSED = {"state": "refused", "reasons": ["Project A needs a resume name. " + BAD], "private": {"conflicts": [{"slot": "skill", "name": "Falcon <b>pipeline</b>"}]}}
RANGE = {"from": "2026-11-01", "to": "2026-11-30"}


def test_it_opens_for_the_tabs_period():
    r = _run(r"""
answer = path => (path.startsWith('/api/stats/resume') ? DATA.ok : {});
stv.res = { range: DATA.range, params: { period: 'this_month' }, words: {} }; stv.at = Date.now(); stv.p.period = 'this_month';
const closed = renderStats();
stv.resume.open = true;
const loading = renderStats();
await settle();
out.closed = closed; out.loading = loading; out.first = calls.filter(c => c[0].startsWith('/api/stats/resume')).map(c => c[0]);
out.drawn = renderStats();
renderStats(); await settle();
out.again = calls.filter(c => c[0].startsWith('/api/stats/resume')).length;
// the period changes while it is open: read again for the new range
stv.res = { range: { from: '2026-10-01', to: '2026-10-31' }, params: { period: 'last_month' } }; stv.p.period = 'last_month';
renderStats(); await settle();
out.after = calls.filter(c => c[0].startsWith('/api/stats/resume')).map(c => c[0]);
// all time: neither
stv.res = { range: { from: '2020-01-01', to: '2026-11-30' }, params: { period: 'all' } }; stv.p.period = 'all';
renderStats(); await settle();
out.all = calls.filter(c => c[0].startsWith('/api/stats/resume')).map(c => c[0]).pop();
""", {"ok": OK, "range": RANGE})
    assert 'id="st-resume"' in r["closed"] and "st-resume-box" not in r["closed"] and "Resume context" in r["closed"]
    assert 'data-rs-state="loading"' in r["loading"] and "Building the resume context…" in r["loading"] and "Hide the resume context" in r["loading"]
    assert r["first"] == ["/api/stats/resume?from=2026-11-01&to=2026-11-30"] and 'data-rs-state="ok"' in r["drawn"]
    assert r["again"] == 1
    assert r["after"][-1] == "/api/stats/resume?from=2026-10-01&to=2026-10-31" and len(r["after"]) == 2
    assert r["all"] == "/api/stats/resume"


def test_each_state_is_drawn():
    r = _run(r"""
const W = RESUME_WORD, mk = res => resumeHtml({ open: true, res, error: '', msg: '' }, W);
out.ok = mk(DATA.ok); out.nothing = mk(DATA.nothing); out.refused = mk(DATA.refused);
out.failed = resumeHtml({ open: true, res: null, error: 'bad span' }, W);
out.shut = resumeHtml({ open: false, res: DATA.ok }, W);
""", {"ok": OK, "nothing": NOTHING, "refused": REFUSED})
    ok = r["ok"]
    assert 'data-rs-state="ok"' in ok and "Resume context for 1 September 2026 to 30 November 2026" in ok
    assert "Private: built from your own records for the period above. Check it before pasting it anywhere." in ok
    assert '<pre class="resumetext" id="rs-text">Private line\n## &lt;/pre&gt;&lt;img src=x onerror=1&gt;\n- 12 tasks &amp; more</pre>' in ok
    assert "<img" not in ok and ok.count("</pre>") == 1
    assert 'data-rs="copy"' in ok and 'data-rs="download"' in ok and 'href="/stats/publish"' in ok
    assert "Highlights for the resume are approved on the public page's preview." in ok.replace("&#39;", "'")
    assert 'data-rs-state="nothing_visible"' in r["nothing"] and "Nothing is set for the resume yet." in r["nothing"]
    rf = r["refused"]
    assert 'data-rs-state="refused"' in rf and "The resume context cannot be built until this is put right in your config file:" in rf
    assert "<img" not in rf and "&lt;img src=x onerror=1&gt;" in rf and "Falcon &lt;b&gt;pipeline&lt;/b&gt;" in rf and "<b>pipeline" not in rf
    assert "These names would have named a project you do not name in the resume: give the entry a public_name in your tag lists, or retire it." in rf
    assert 'data-rs-state="failed"' in r["failed"] and "The resume context could not be read: bad span" in r["failed"] and "Try again" in r["failed"]
    assert r["shut"] == ""


def test_copy_and_download():
    r = _run(r"""
const rs = stv.resume; Object.assign(rs, { open: true, res: DATA.ok, q: 'from=2026-09-01&to=2026-11-30' });
clip = { writeText: t => { copied.push(t); return Promise.resolve(); } };
resumeTap('copy'); await settle();
out.copied = copied.slice(); out.msg = rs.msg; out.drawnMsg = resumeHtml(rs, RESUME_WORD);
clip = null; resumeTap('copy'); out.failedMsg = rs.msg;
await resumeDownload();
out.fetched = fetched.map(f => f[0]); out.clicked = clicked; out.revoked = revoked; out.calls = calls.length; out.toasts = toasts.length;
fetchAnswer = () => ({ ok: false, status: 409, json: async () => ({ detail: 'Nothing here.' }) });
await resumeDownload(); out.err = rs.error;
""", {"ok": OK})
    # the fix pass (item 11) moved this pin on purpose: "Copied." is said on the button for a moment, then gone (this harness's
    # setTimeout runs at once), so the section drawn after it reads "Copy" again
    assert r["copied"] == [OK["text"]] and r["msg"] == "" and ">Copy</button>" in r["drawnMsg"] and r["failedMsg"] == "copyFailed"
    assert r["fetched"] == ["/api/stats/resume?from=2026-09-01&to=2026-11-30&format=md"]
    assert r["clicked"] == [{"href": "blob:1", "download": OK["file"]}] and r["revoked"] == ["blob:1"]
    assert r["calls"] == 0 and r["toasts"] == 0 and r["err"] == "Nothing here."


def test_the_preview_shows_highlights_with_nothing_public():
    r = _run(r"""
const W = PUBLIC_WORD;
out.none = publicPreviewHtml({ state: 'nothing_visible' }, W, { hl: null });
out.some = publicPreviewHtml({ state: 'nothing_visible' }, W, { hl: DATA.hl });
""", {"hl": LISTING})
    assert 'id="pub-hl"' not in r["none"] and 'data-pub-state="nothing_visible"' in r["none"]
    assert 'data-pub-state="nothing_visible"' in r["some"] and 'id="pub-hl"' in r["some"] and "data-pub-nothing" in r["some"]


def test_every_fixed_word_passes_the_forbidden_list():
    words = re.search(r"\n  const RESUME_WORD = .*", JS).group(0).lower().replace("marked as being worked on", "")
    for w in FORBIDDEN:
        assert w not in words, w
    assert "percent" not in words


def test_opening_scrolls_the_section_into_view_once():
    """Fix pass, item 11: on a phone the section opens far below the bar's button. Opening it scrolls the section into view
    once, after the draw that shows it; a redraw, an answer arriving and a period's new read do not; closing does not."""
    r = _run(r"""
const box = { n: 0, scrollIntoView(o) { this.n++; this.o = o; } };
document.getElementById = id => (id === 'st-resume-box' ? box : null);
answer = path => (path.startsWith('/api/stats/resume') ? DATA.ok : {});
stv.res = { range: DATA.range, params: { period: 'this_month' }, words: {} }; stv.at = Date.now(); stv.p.period = 'this_month';
resumeToggle(); renderStats(); await settle();
out.opened = box.n; out.opts = box.o;
renderStats(); await settle();
stv.res = { range: { from: '2026-10-01', to: '2026-10-31' }, params: { period: 'last_month' } }; stv.p.period = 'last_month';
renderStats(); await settle();
out.after = box.n; out.reads = calls.filter(c => c[0].startsWith('/api/stats/resume')).length;
resumeToggle(); out.closed = box.n; out.open = stv.resume.open;
""", {"ok": OK, "range": RANGE})
    assert r["opened"] == 1 and r["opts"] == {"block": "start"}
    assert r["after"] == 1 and r["reads"] == 2 and r["closed"] == 1 and r["open"] is False


def test_copied_is_said_on_the_button_without_a_redraw():
    """Fix pass, item 11: after a copy the button itself reads "Copied." for a moment (set in place: no redraw, so the text
    box keeps its scroll), then "Copy" again; a refused clipboard draws its sentence and puts the box's scroll back."""
    r = _run(r"""
const btn = { t: [], set textContent(v) { this.t.push(v); } }, pre = { scrollTop: 120 }, fresh = { scrollTop: 0 };
let r0 = 0;
document.getElementById = id => (id === 'rs-copy' ? btn : id === 'rs-text' ? (renders > r0 ? fresh : pre) : null);
const rs = stv.resume; Object.assign(rs, { open: true, res: DATA.ok });
out.copiedHtml = resumeHtml(Object.assign({}, rs, { msg: 'copied' }), RESUME_WORD);
clip = { writeText: t => { copied.push(t); return Promise.resolve(); } };
r0 = renders; resumeTap('copy'); await settle();
out.said = btn.t.slice(); out.redraws = renders - r0; out.msg = rs.msg; out.copied = copied.slice();
clip = null; r0 = renders; resumeTap('copy');
out.failedMsg = rs.msg; out.failRedraws = renders - r0; out.scroll = fresh.scrollTop;
out.failedHtml = resumeHtml(rs, RESUME_WORD);
""", {"ok": OK})
    assert 'id="rs-copy" data-rs="copy" aria-live="polite">Copied.</button>' in r["copiedHtml"] and "data-rs-msg" not in r["copiedHtml"]
    assert r["said"] == ["Copied.", "Copy"] and r["redraws"] == 0 and r["msg"] == "" and r["copied"] == [OK["text"]]
    assert r["failedMsg"] == "copyFailed" and r["failRedraws"] == 1 and r["scroll"] == 120
    assert "Copying did not work here. Select the text and copy it." in r["failedHtml"] and ">Copy</button>" in r["failedHtml"]
