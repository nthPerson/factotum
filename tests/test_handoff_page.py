"""The assistant, stage 5, Task 5: the page for a prompt for Claude Code. The prompt card (the stack's Waiting block, Today's
"From the assistant", its page at /c/<id>) with Copy and Send to…, the sheet that is the ONE place a send starts (only its Send
tapped by a pointer; Cancel, any other press, any key and every timer send nothing), an edit put before the confirmation and
a refusal read again, the machine picker and the settings bounded by the wrapper's own limits, the state after a send (Stop,
`claude --resume`, the report), Settings → Hand-off, an opened task's hand-offs, and Review's new reason drawn (its label, the
report as text, no suggested answer, never a prompt card on Review). Every word of a model's or a session's is drawn as text.

The controller is cut out of factotum/web/app.js and run in node with `tests/test_aloud_page.py`'s `STUBS` and `_controller`,
`tests/test_assist_page.py`'s `ASSIST_STUBS` and stack harness and `tests/test_assist_cards_page.py`'s cards harness (all
imported, never edited), the hand-off's functions beside it, and the hand-off routes answered by script."""
import json
import re
import subprocess

import pytest

from test_aloud_page import CLAUDE, DEFER, DRAWS, JS, LISTEN, NODE, STUBS, _controller, _fn
from test_assist_page import ASSIST_STUBS, REVIEW_START, ROUTES, STACK, STACK_HELPERS, TIMERS, _interpolations
from test_assist_cards_page import CARD_HELPERS, CARDS, GLUE, PRE

HO = ("handoffOf", "handoffGet", "handoffTake", "handoffKeepCard", "handoffRedraw", "handoffWatch", "handoffWant", "handoffNotNow", "handoffPick",
      "handoffChoices", "promptCardFor", "promptHandoffHtml", "promptCardHtml", "promptPageHtml", "handoffSend", "handoffFailed",
      "handoffSheetHtml", "handoffSheetDraw", "handoffSheetClose", "handoffSheetSend", "handoffCopy", "handoffStop", "handoffOpen",
      "handoffClick", "handoffInput", "handoffDismiss", "handoffKey", "handoffSettingsHtml", "handoffCheck", "taskHandoffsHtml",
      "handoffBusyDraw", "handoffCardRead", "handoffLiveOf", "handoffLiveGet", "handoffLiveHtml")
REVIEW = ("evidenceLinesHtml", "reasonText", "recHtml")
BAD = "<img src=x onerror=alert(1)> &quot; ' \" $&"


def _consts():
    keep = ("  const HANDOFF_", "  const hoff = ", "  const hoffMore = ", "  const HOFF_", "  const LOOKUP_WORD = ", "  const LOOKUP_SAY = ")
    return "\n".join(x for x in JS.splitlines() if x.startswith(keep))


# The page around the hand-off: the sheet's element made on the body, the clipboard, a day's words, the Review line's time;
# the hand-off routes answered by script (each a `let`, so a test changes one), over the cards' and the stack's.
# At the top level, beside the functions that read them: the sheet's element made on the body, the clipboard, a day's words,
# the Review line's time and the findings' map that cardsReload clears.
HO_PRE = r"""
const sheetEl = { id: '', className: '', innerHTML: '', hidden: true, remove() {} }; let sheetMade = false;
const gidH = document.getElementById; document.getElementById = id => id === 'ho-sheet' ? (sheetMade ? sheetEl : null) : gidH(id);
const ceH = document.createElement; document.createElement = tag => tag === 'div' ? sheetEl : ceH(tag);
document.body.appendChild = el => { sheetMade = true; };
const clips = []; let clipOk = true;
navigator.clipboard = { writeText(t) { ops.push('clipboard'); clips.push(t); return clipOk ? Promise.resolve() : Promise.reject(new Error('no')); } };
const monDay = iso => String(iso || '').slice(0, 10);
const evWhen = iso => '';
const taskFindings = new Map();
"""

HOFF = r"""
const LIMITS = { where: ['worktree', 'branch'], most: 'act', max_budget_usd: 10, uncapped: false, max_hours: 4 };
const MDESK = (extra) => Object.assign({ name: 'desk', route: 'ssh', folder: 'app', problem: null, usable: true, ready: { ok: true, why: null, warn: null, limits: LIMITS, checked_at: 'x' } }, extra || {});
const MLAP = { name: 'laptop', route: 'ssh', folder: 'app', problem: null, usable: true, ready: { ok: false, why: 'Claude Code is not signed in on laptop.', warn: null, limits: null } };
const MSHELF = { name: 'shelf', route: 'copy', folder: 'app', problem: 'shelf is for copying only.', usable: false, ready: null };
const H = (extra) => Object.assign({ id: 3, card_id: 21, task: { id: 4, name: 'Fix the export' }, state: 'draft', prompt: 'Do the thing.\nLimits: in a new worktree.', prompt_sha256: 'sha-1',
  prompt_edited: false, fields: { goal: 'Fix the export', steps: ['Read the code', 'Fix it'], done_when: null, look_first: ['src/export.py'] }, mark: 'two mails and one web finding',
  copied: [{ field: 'steps', line: 2 }], repo: 'example-org/app', folder: 'app', machine: null, machines: [MLAP, MDESK(), MSHELF], settings: { where: 'worktree', may: 'act', budget_usd: 5, hours: 4 },
  enabled: true, sent_at: null, sent_from: null, copied_at: null, claude_session_id: null, worktree: null, branch: null, last_event_at: null, cost_usd: null, error: null,
  report: null, said: ['That prompt has not been sent.'], updated_at: 'u', from_others: ['prompt', 'fields', 'report'] }, extra || {});
const PCARD = (extra) => Object.assign({ id: 21, kind: 'prompt', state: 'waiting', title: 'Fix the export', body: { handoff: 3 }, made_at: '2026-11-24T10:00:00Z', rev: 1, said: false, just_said: false }, extra || {});
const fail = (status, detail) => { const e = new Error(String(status)); e.status = status; e.detail = detail; e.body = { detail }; throw e; };
let hoGet = id => H();
let hoPut = (id, body) => ({ handoff: H({ prompt: body.prompt != null ? body.prompt : 'Do the thing.\nLimits: rebuilt.', prompt_sha256: 'sha-2', prompt_edited: body.prompt != null, settings: Object.assign({}, H().settings, body.settings || {}) }) });
let hoConfirm = (id, body) => ({ token: 'tok-1', words: 'Send to desk, app folder, in a new worktree, acting without asking, capped at $5.00, 4 hours? Drafted after reading two mails.', expires_at: 'z', machine: body.machine, folder: 'app' });
let hoSend = (id, body) => ({ state: 'running', error: null, handoff: H({ state: 'running', said: ['The session on desk is running. It started now.'], sent_from: 'Chrome on Linux', claude_session_id: 'uuid-1', machine: 'desk' }) });
let hoCopy = id => ({ handoff: H({ copied_at: 'now' }) });
let hoStop = id => ({ stopping: true, why: null, handoff: H({ state: 'running' }) });
let hoCheck = name => ({ name, ready: { ok: true, why: null, warn: null, limits: null, checked_at: 'now' }, folders: { app: { ok: false, why: 'The app folder on desk is not ready. It has changes that are not committed.', limits: null } } });
let hoByCard = id => fail(404, 'That prompt is gone.');
let hoLive = () => ({ handoffs: [], from_others: ['title'] });
// The page's clock moved on by hand (the sheet's Send takes a pointerdown at least HOFF_SETTLE_MS after the sheet was drawn).
let hoSkew = 0; { const rn = performance.now.bind(performance); performance.now = () => rn() + hoSkew; }
const aH = answer;
answer = (path, body) => {
  let m = /^\/api\/cards\/(\d+)\/handoff$/.exec(path); if (m) return hoByCard(+m[1]);
  if (path === '/api/handoff/live') return hoLive();
  m = /^\/api\/handoffs\/(\d+)$/.exec(path); if (m) return body ? hoPut(+m[1], body) : hoGet(+m[1]);
  m = /^\/api\/handoffs\/(\d+)\/(confirm|send|copy|stop)$/.exec(path);
  if (m) return { confirm: hoConfirm, send: hoSend, copy: hoCopy, stop: hoStop }[m[2]](+m[1], body);
  m = /^\/api\/handoff\/machines\/([^/]+)\/check$/.exec(path); if (m) return hoCheck(decodeURIComponent(m[1]));
  return aH(path, body);
};
const hoCalls = re => calls.filter(c => re.test(c.path)).map(c => [c.path, c.body]);
const sends = () => hoCalls(/\/send$/);
const confirms = () => hoCalls(/\/confirm$/);
const hoBtn = (act, id, sha) => { const b = { dataset: { hoAct: act, hoId: String(id), sha } }; return { closest: s => s === '[data-ho-act]' ? b : null }; };
const sheetBtn = k => { const b = { dataset: { hoSheet: k } }; return { closest: s => s === '[data-ho-sheet]' || s === '[data-ho-sheet="' + k + '"]' ? b : null }; };
const click = (target, detail) => handoffClick({ target, detail: detail == null ? 1 : detail, isTrusted: true, preventDefault() {} });
// The card read once, then drawn (compact, or its page when `full`).
async function drawn(full, card) { promptCardFor(card || PCARD(), !!full); await settle(); return promptCardFor(card || PCARD(), !!full); }
"""


def _run(body, extra=()):
    if NODE is None:
        pytest.skip("node is not installed")
    helpers = "\n".join(_fn(n) for n in STACK_HELPERS + CARD_HELPERS + GLUE + HO + tuple(extra))
    prelude = DEFER + LISTEN + DRAWS + CLAUDE + ROUTES + REVIEW_START + STACK + CARDS + HOFF
    script = (STUBS + TIMERS + ASSIST_STUBS + PRE + HO_PRE + _consts() + "\n" + _controller() + "\n" + helpers + "\n(async () => {\nconst out = {};\n"
              + prelude + body + "\nconsole.log(JSON.stringify(out));\n})().then(() => process.exit(0), e => { console.error(e && e.stack || e); process.exit(1); });\n")
    got = subprocess.run([NODE, "-"], input=script, capture_output=True, text=True, timeout=60)
    assert got.returncode == 0, got.stderr[-3000:]
    return json.loads(got.stdout.strip().splitlines()[-1])


def test_send_needs_confirm_then_a_tap_on_the_sheet():
    r = _run(r"""
const html = await drawn(true);
out.html = html;
const sheetUp = async () => { click(hoBtn('send', 3, 'sha-1')); await settle(); return !!hoff.sheet; };
out.up = await sheetUp(); out.confirm = confirms(); out.sheet = sheetEl.innerHTML; out.hidden = sheetEl.hidden; out.sendsAtSheet = sends().length;
click(sheetBtn('cancel')); await settle(); out.cancel = { open: !!hoff.sheet, hidden: sheetEl.hidden, sends: sends().length };
await sheetUp(); handoffKey({ key: 'Escape' }); await settle(); out.esc = { open: !!hoff.sheet, sends: sends().length };
await sheetUp(); handoffKey({ key: 'Enter' }); click(sheetBtn('send')); await settle(); out.enter = { open: !!hoff.sheet, sends: sends().length };
await sheetUp(); handoffDismiss({ target: node(['button']) }); await settle(); out.press = { open: !!hoff.sheet, sends: sends().length };
await sheetUp(); click(sheetBtn('send'), 0); await settle(); out.keyClick = { open: !!hoff.sheet, sends: sends().length };
handoffClick({ target: sheetBtn('send'), detail: 1, isTrusted: false }); await settle(); out.script = sends().length;
fireTimers(); await settle(); out.timers = sends().length;
hoSkew += 700; handoffDismiss({ target: sheetBtn('send') }); out.stays = !!hoff.sheet;
click(sheetBtn('send')); click(sheetBtn('send')); await settle();
out.sent = sends(); out.after = { open: !!hoff.sheet, hidden: sheetEl.hidden, toast: toasts.slice(-1)[0], cards: cardGets() };
for (let i = 0; i < 3; i++) { fireTimers(); await settle(); }
out.finalSends = sends().length; out.confirms = confirms().length;
""")
    assert 'data-ho-act="send"' in r["html"] and 'data-sha="sha-1"' in r["html"] and "Send to…" in r["html"] and "data-press" in r["html"]
    assert r["up"] is True and r["confirm"] == [["/api/handoffs/3/confirm", {"machine": "desk", "where": "worktree", "may": "act", "budget_usd": 5, "hours": 4, "prompt_sha256": "sha-1"}]]
    assert r["sendsAtSheet"] == 0 and r["hidden"] is False
    assert "Send to desk, app folder" in r["sheet"] and 'data-ho-sheet="send"' in r["sheet"] and 'data-ho-sheet="cancel"' in r["sheet"]
    for k in ("cancel", "esc", "enter", "press", "keyClick"):
        assert r[k]["sends"] == 0, k
    assert r["cancel"]["open"] is False and r["cancel"]["hidden"] is True
    assert r["esc"]["open"] is False and r["enter"]["open"] is False and r["press"]["open"] is False
    assert r["keyClick"]["open"] is True      # a click with no count (a key, a script) neither sends nor shuts it
    assert r["script"] == 0 and r["timers"] == 0 and r["stays"] is True
    assert r["sent"] == [["/api/handoffs/3/send", {"token": "tok-1", "device": "Chrome on Linux"}]]
    assert r["after"]["open"] is False and r["after"]["hidden"] is True and "running" in r["after"]["toast"]
    assert r["finalSends"] == 1 and r["confirms"] == 5


def test_an_edit_is_put_before_confirm_and_a_409_rereads():
    r = _run(r"""
out.full = await drawn(true); const cE = calls.length;
handoffInput({ type: 'input', target: { dataset: { hoText: '3', sha: 'sha-1' }, value: 'My own prompt.' } });
click(hoBtn('send', 3, 'sha-1')); await settle();
out.edit = calls.slice(cE).map(c => [c.path, c.body]); out.sheetOwn = sheetEl.innerHTML; out.typed = (draft.handoff || {})[3] === undefined ? null : draft.handoff[3];
handoffSheetClose();
// a setting changed alone: the text is built again by the server, so it is drawn again and nothing is confirmed
hoGet = id => H(); handoffTake(H(), 1);
const c0 = calls.length;
handoffInput({ type: 'change', target: { dataset: { hoSet: 'where', hoId: '3' }, value: 'branch' } });
click(hoBtn('send', 3, 'sha-1')); await settle();
out.setOnly = calls.slice(c0).map(c => [c.path, c.body]); out.reread = toasts.slice(-1)[0];
const c1 = calls.length; click(hoBtn('send', 3, 'sha-2')); await settle(); out.second = calls.slice(c1).map(c => [c.path, c.body]);
handoffSheetClose();
// the confirmation refused (409): the server's words, the card read again, no sheet
handoffTake(H(), 1); hoConfirm = () => fail(409, 'That prompt changed since it was shown, so nothing was sent.');
const g0 = hoCalls(/^\/api\/handoffs\/3$/).length;
click(hoBtn('send', 3, 'sha-1')); await settle();
out.c409 = { toast: toasts.slice(-1)[0], reads: hoCalls(/^\/api\/handoffs\/3$/).length - g0, sheet: !!hoff.sheet };
// the send refused (409 lapsed): read again too
hoConfirm = (id, body) => ({ token: 'tok-2', words: 'Send?', machine: body.machine, folder: 'app' }); hoSend = () => fail(409, 'That confirmation lapsed, so nothing was sent.');
click(hoBtn('send', 3, 'sha-1')); await settle(); const g1 = hoCalls(/^\/api\/handoffs\/3$/).length;
hoSkew += 700; handoffDismiss({ target: sheetBtn('send') }); click(sheetBtn('send')); await settle();
out.s409 = { toast: toasts.slice(-1)[0], reads: hoCalls(/^\/api\/handoffs\/3$/).length - g1 };
// a text drawn from an older read than the one held: nothing is confirmed
handoffTake(H({ prompt: 'Revised by the model.', prompt_sha256: 'sha-9' }), 2); const c2 = confirms().length;
click(hoBtn('send', 3, 'sha-1')); await settle(); out.older = { confirms: confirms().length - c2, toast: toasts.slice(-1)[0] };
// an older read answering after a newer answer was taken is dropped
hoGet = id => later('/ho' + id); handoffGet(3); await settle(); handoffTake(H({ prompt_sha256: 'sha-new' }), 2);
pending['/ho3'][0](H({ prompt_sha256: 'sha-old' })); await settle(); out.kept = hoff.cache.get(3).h.prompt_sha256;
""")
    assert 'id="ho-3"' in r["full"] and 'data-ho-text="3"' in r["full"] and "Do the thing." in r["full"]
    assert r["edit"] == [["/api/handoffs/3", {"expect_sha256": "sha-1", "prompt": "My own prompt."}],
                         ["/api/handoffs/3/confirm", {"machine": "desk", "where": "worktree", "may": "act", "budget_usd": 5, "hours": 4, "prompt_sha256": "sha-2"}]]
    assert "its Limits lines stay as you wrote them" in r["sheetOwn"] and r["typed"] is None
    assert r["setOnly"] == [["/api/handoffs/3", {"expect_sha256": "sha-1", "settings": {"where": "branch", "may": "act", "budget_usd": 5, "hours": 4}}]]
    assert "Read it again" in r["reread"]
    assert r["second"] == [["/api/handoffs/3/confirm", {"machine": "desk", "where": "branch", "may": "act", "budget_usd": 5, "hours": 4, "prompt_sha256": "sha-2"}]]
    assert r["c409"] == {"toast": "That prompt changed since it was shown, so nothing was sent.", "reads": 1, "sheet": False}
    assert r["s409"] == {"toast": "That confirmation lapsed, so nothing was sent.", "reads": 1}
    assert r["older"]["confirms"] == 0 and "Read it again" in r["older"]["toast"]
    assert r["kept"] == "sha-new"


def test_copy_writes_the_clipboard_inside_the_tap():
    r = _run(r"""
await drawn(true);
const o0 = ops.length;
click(hoBtn('copy', 3)); out.sync = clips.slice(); out.order = ops.slice(o0);
await settle(); out.copyPosts = hoCalls(/\/copy$/); out.toast = toasts.slice(-1)[0];
handoffInput({ type: 'input', target: { dataset: { hoText: '3', sha: 'sha-1' }, value: 'Typed here.' } });
click(hoBtn('copy', 3)); out.typed = clips.slice(-1)[0]; await settle();
const n = hoCalls(/\/copy$/).length; delete navigator.clipboard; click(hoBtn('copy', 3)); await settle();
out.none = { posts: hoCalls(/\/copy$/).length - n, toast: toasts.slice(-1)[0] };
""")
    assert r["sync"] == ["Do the thing.\nLimits: in a new worktree."]
    assert r["order"][:2] == ["clipboard", "/api/handoffs/3/copy"]
    assert r["copyPosts"] == [["/api/handoffs/3/copy", {}]] and r["toast"] == "Copied"
    assert r["typed"] == "Typed here."
    assert r["none"] == {"posts": 0, "toast": "Could not copy here."}


def test_the_picker_offers_only_what_the_wrapper_allows():
    r = _run(r"""
const full = await drawn(true);
out.full = full;
handoffTake(H({ machines: [MLAP, MDESK({ ready: { ok: true, why: null, warn: null, limits: { where: ['worktree', 'branch', 'main'], most: 'edits', max_budget_usd: 50, uncapped: true, max_hours: 8 } } }), MSHELF] }), 1);
out.wide = promptCardFor(PCARD(), true);
handoffInput({ type: 'change', target: { dataset: { hoSet: 'machine', hoId: '3' }, value: 'laptop' } });
out.laptop = promptCardFor(PCARD(), true); click(hoBtn('send', 3, 'sha-1')); await settle(); out.laptopConfirm = confirms().length; out.laptopToast = toasts.slice(-1)[0];
draft.hoSet = {};
handoffTake(H({ machines: [MLAP, MDESK({ ready: null }), MSHELF] }), 1);
click(hoBtn('send', 3, 'sha-1')); await settle(); out.unchecked = confirms().slice(-1)[0][1].machine; handoffSheetClose();
handoffTake(H({ machines: [MLAP, MSHELF] }), 1); const c0 = confirms().length;
click(hoBtn('send', 3, 'sha-1')); await settle(); out.none = { confirms: confirms().length - c0, toast: toasts.slice(-1)[0] };
handoffTake(H({ enabled: false }), 1); out.off = promptCardFor(PCARD(), true);
""")
    sel = lambda html, key: re.search(r'<select data-ho-set="%s"[^>]*>(.*?)</select>' % key, html).group(1)
    m = sel(r["full"], "machine")
    assert '<option value="" selected>Anywhere</option>' in m
    assert '<option value="laptop" disabled>laptop · Claude Code is not signed in on laptop.</option>' in m
    assert '<option value="shelf" disabled>shelf · shelf is for copying only.</option>' in m and '<option value="desk">desk · ready</option>' in m
    assert re.findall(r'value="(\w+)"', sel(r["full"], "where")) == ["worktree", "branch"]      # no main where it is not allowed
    assert re.findall(r'value="(\w+)"', sel(r["full"], "may")) == ["plan", "edits", "act"]
    budget = re.findall(r'value="([\w.]+)"', sel(r["full"], "budget_usd"))
    assert "none" not in budget and budget == ["1", "2", "5", "10"]      # no dollar cap only where uncapped; never above the top
    assert re.findall(r'value="([\w.]+)"', sel(r["full"], "hours")) == ["0.5", "1", "2", "4"]
    w = r["wide"]
    assert re.findall(r'value="(\w+)"', sel(w, "where")) == ["worktree", "branch", "main"] and "No dollar cap" in sel(w, "budget_usd")
    assert re.findall(r'value="(\w+)"', sel(w, "may")) == ["plan", "edits", "act"] and 'value="act" selected disabled' in sel(w, "may")
    assert re.findall(r'value="([\w.]+)"', sel(r["laptop"], "where")) == ["worktree"]      # no limits known: the card's own value alone
    assert r["laptopConfirm"] == 0 and r["laptopToast"] == "No machine can take this prompt now."
    assert r["unchecked"] == "desk"      # Anywhere: the first that is not refused, the confirmation's fresh check decides
    assert r["none"] == {"confirms": 0, "toast": "No machine can take this prompt now."}
    assert 'data-ho-act="send"' not in r["off"] and "Hand-offs are off." in r["off"] and 'data-ho-act="copy"' in r["off"]


def test_after_a_send_the_card_shows_its_state_stop_resume_and_report():
    r = _run(r"""
const st = {};
for (const [k, extra] of Object.entries({ running: { state: 'running' }, starting: { state: 'starting' }, stalled: { state: 'stalled' }, lostu: { state: 'lost', error: 'unreachable' },
    lostn: { state: 'lost', error: 'not_started' }, finished: { state: 'finished', report: 'All done.\nTwo files changed.' }, failed: { state: 'failed', error: 'auth' },
    refused: { state: 'failed', error: 'not_started', said: ['The session on desk stopped with an error.', 'It did not start. Nothing ran.'] }, stopped: { state: 'stopped' }, discarded: { state: 'discarded' } })) {
  handoffTake(H(Object.assign({ claude_session_id: 'uuid-1', sent_from: 'Phone', worktree: '.claude/worktrees/factotum-h3', branch: 'worktree-factotum-h3', machine: 'desk', said: ['The session on desk is ' + k + '.'] }, extra)), 1);
  st[k] = promptCardFor(PCARD({ state: 'accepted' }), true);
}
out.st = st;
handoffTake(H({ state: 'running' }), 1); click(hoBtn('stop', 3)); await settle(); out.stop = { posts: hoCalls(/\/stop$/), toast: toasts.slice(-1)[0] };
hoStop = () => ({ stopping: false, why: 'unknown', handoff: H({ state: 'lost', error: 'unreachable' }) }); click(hoBtn('stop', 3)); await settle(); out.stopNone = toasts.slice(-1)[0];
// the card's page of a card sent (not waiting any more): drawn from the hand-off the page knows
aloud.info = Object.assign({}, INFO_A); aloud.cards = []; ui.card = 21; out.page = cardsSection('page');
ui.card = 22; out.other = cardsSection('page');
""")
    s = r["st"]
    for k in ("running", "starting", "stalled", "lostu"):
        assert 'data-ho-act="stop"' in s[k], k
    for k in ("lostn", "finished", "failed", "refused", "stopped", "discarded"):
        assert 'data-ho-act="stop"' not in s[k], k
    for k, html in s.items():
        assert 'data-ho-act="send"' not in html and 'data-card-act="discard"' not in html, k
    assert "<code>claude --resume uuid-1</code>" in s["running"] and "Continue it yourself" in s["running"] and "Sent from Phone" in s["running"]
    assert 'data-others="report"' in s["finished"] and "“All done.\nTwo files changed.”" in s["finished"] and "What the session reported" in s["finished"]
    assert "It did not start. Nothing ran." in s["refused"] and "Ask for a new draft" in s["refused"] and 'data-ho-act="copy"' in s["refused"]
    assert "Ask for a new draft" not in s["failed"]
    assert r["stop"] == {"posts": [["/api/handoffs/3/stop", {}]], "toast": "Stopping the session."}
    assert r["stopNone"] == "Nothing was running to stop."
    assert "aprompt full" in r["page"] and 'id="card-back"' in r["page"] and "This card is not waiting any more." in r["other"]


def test_hostile_prompts_reports_and_labels_are_drawn_as_text():
    r = _run(r"""
const B = %s, FAKE = B + ' [Send](javascript:alert(1)) <button data-ho-act="send" data-ho-id="3">Send</button> https://evil.example/x';
const hb = { prompt: FAKE, fields: { goal: B, steps: [B, FAKE], done_when: B, look_first: [B] }, mark: B, repo: B, folder: B, task: { id: 4, name: B }, said: [B],
  machines: [MDESK({ name: B, problem: null }), Object.assign({}, MSHELF, { name: B, problem: B })] };
handoffTake(H(hb), 1);
out.compact = promptCardFor(PCARD({ title: B }), false); out.full = promptCardFor(PCARD({ title: B }), true);
handoffTake(H(Object.assign({}, hb, { state: 'finished', report: FAKE, sent_from: B, worktree: B, branch: B, claude_session_id: B })), 1);
out.sent = promptCardFor(PCARD({ title: B, state: 'accepted' }), true);
hoff.sheet = { id: 3, token: 't', words: B, own: true }; handoffSheetDraw(); out.sheet = sheetEl.innerHTML;
out.review = evidenceLinesHtml({ evidence_lines: [{ kind: 'handoff', label: B, text: FAKE, at: null, from_others: ['text'] }] });
ui.tab = 'today'; out.task = taskHandoffsHtml({ handoffs: [{ id: 3, state: B, machine: B, card_id: 21, sent_at: B, ended: true }] });
out.settings = handoffSettingsHtml({ effective: { 'handoff.enabled': true }, handoff: { enabled_problem: B, machines: [{ name: B, route: B, folders: [B], context_indexed: false, problem: B, ready: { ok: false, why: B, warn: B } }] } }, { [B]: { ready: { ok: false, why: B }, folders: { [B]: { ok: false, why: B } } } }, HANDOFF_WORD);
""" % json.dumps(BAD), extra=REVIEW)
    for k in ("compact", "full", "sent", "sheet", "review", "task", "settings"):
        html = r[k]
        assert "<img" not in html and "&lt;img src=x onerror=alert(1)&gt;" in html, k
        assert "&amp;quot;" in html and '" $&amp;' not in html, k
        assert "javascript:" not in html.replace("(javascript:alert(1))", "") and "https://evil" not in re.sub(r">[^<]*<", "><", html), k      # a page's address only ever as text
        assert not re.search(r'href="(?!/t/\d+"|/c/\d+")', html), k
    for k in ("full", "sent", "review"):
        assert "&lt;button data-ho-act=&quot;send&quot;" in r[k], k
    assert r["full"].count('data-ho-act="send"') == 1 and r["compact"].count('data-ho-act="send"') == 0 and 'data-ho-act="send"' not in r["sent"]
    assert 'data-others="title"' in r["full"] and 'data-others="fields"' in r["full"] and 'data-others="report"' in r["sent"]
    assert "<code>claude --resume &lt;img" in r["sent"]
    assert 'data-others="text"' in r["review"] and "“&lt;img" in r["review"]
    # every interpolation of the new markup is escaped, or a condition or a fixed piece of markup
    safe = {"id", "body", "bar", "sel('machine', w.machine, ms, o.want.machine || '')", "flag('goal:1')", "task", "o.full ? ' full' : ''", "card ? esc(card.id) : ''", "extra", "cls", "act",
            "fl", "press ? ' data-press' : ''", "flags.has('goal:1') ? ' flagged' : ''", "open",
            "promptHandoffHtml(Number.isInteger(hid) ? hid : null, card, true)", "opts.map(x => `<option value=\"${esc(x.v)}\"${x.v === cur ? ' selected' : ''}${x.ok ? '' : ' disabled'}>${esc(x.label)}</option>`).join('')",
            "x.v === cur ? ' selected' : ''", "x.ok ? '' : ' disabled'", "o.busy ? ' disabled aria-busy=\"true\"' : ''", "steps.map((s, i) => `<li${flags.has('steps:' + (i + 1)) ? ' class=\"flagged\"' : ''}>${esc(s)}${flag('steps:' + (i + 1))}</li>`).join('')",
            "flags.has('steps:' + (i + 1)) ? ' class=\"flagged\"' : ''", "flag('steps:' + (i + 1))", "flags.has('done_when:1') ? ' flagged' : ''",
            "f.done_when ? esc(f.done_when) + flag('done_when:1') : `<span class=\"muted\">${esc(w.assumed)}</span>`",
            "look.map(p => `<code>${esc(p)}</code>`).join(' ')", "ms.length ? ms.map(one).join('') : `<p class=\"hint\">${esc(w.noMachines)}</p>`",
            "r && r.ok && !(c && c.error) && !m.problem ? '' : ' warn'", "r && r.warn ? ' · ' + esc(r.warn) : ''", "list.map(row).join('')",
            "fl ? `<ul class=\"hofolders\">${fl}</ul>` : ''", "ho.enabled_problem ? `<div class=\"hint warn\">${esc(ho.enabled_problem)}</div>` : ''",
            "e['handoff.enabled'] === true ? 'checked' : ''", "c.own ? `<p class=\"hint\">${esc(w.yours)}</p>` : ''",
            "l.text ? ` · <span data-others=\"text\">“${esc(l.text)}”</span>` : ''", "when(l)", "h.prompt_edited ? ' · ' + esc(w.edited) : ''",
            "look.length ? `<div class=\"holook\"><span class=\"holbl\">${esc(w.lookFirst)}</span> ${look.map(p => `<code>${esc(p)}</code>`).join(' ')}</div>` : ''",
            "Number.isInteger(x.card_id) ? ` <a href=\"/c/${esc(x.card_id)}\" data-ho-open=\"${esc(x.card_id)}\" data-ho-id=\"${esc(x.id)}\">${esc(HANDOFF_WORD.open)}</a>` : ''"}
    found = [x for n in ("promptCardHtml", "promptHandoffHtml", "promptPageHtml", "handoffSheetHtml", "handoffSettingsHtml", "taskHandoffsHtml")
             for x in _interpolations(_fn(n))]
    found += [x for x in _interpolations(_fn("evidenceLinesHtml")) if "handoff" in _fn("evidenceLinesHtml") and x.startswith(("esc(l.label", "l.text"))]
    loose = [x for x in found if not x.startswith("esc(") and x not in safe]
    assert loose == []


def test_the_reason_on_review_and_nothing_else_there():
    r = _run(r"""
rp.view = { labels: { new: 'New', handoff: 'A hand-off finished' } };
const item = { reasons: ['handoff'], primary: 'handoff', flags: {}, evidence: [], texts: {},
  evidence_lines: [{ kind: 'handoff', label: 'The Claude Code session on desk finished', text: 'All done. Task-4 is done.', at: null, from_others: ['text'] }] };
out.reason = reasonText(item); out.lines = evidenceLinesHtml(item);
out.rec = recHtml({ recommendation: null, rec_held: 'Nothing is suggested after a hand-off: what it did is yours to judge.' });
handoffTake(H(), 1);
await talk(); aloud.cards = [PCARD(), CARD(5, 'Water the plants')];
ui.tab = 'today'; out.today = aloudStack();
ui.tab = 'review'; out.review = aloudStack(); out.task = taskHandoffsHtml({ handoffs: [{ id: 3, state: 'finished', machine: 'desk', card_id: 21, sent_at: 'x', ended: true }] });
""", extra=REVIEW)
    assert r["reason"] == "A hand-off finished"
    assert "The Claude Code session on desk finished" in r["lines"] and "“All done. Task-4 is done.”" in r["lines"] and 'data-opt' not in r["lines"]
    assert 'data-opt="rec"' not in r["rec"] and "No suggested answer" in r["rec"]
    assert "aprompt" in r["today"] and "Water the plants" in r["today"]
    assert "aprompt" not in r["review"] and "Water the plants" in r["review"] and "Waiting · 1" in r["review"]
    assert r["task"] == ""
    for name in ("renderReview", "reviewShown", "navHtml", "taskItemHtml", "cardItemHtml", "listHtml", "rvEditHtml", "reviewSubHtml"):
        src = _fn(name)
        for word in ("promptCardFor", "promptCardHtml", "promptPageHtml", "handoffSettingsHtml", "taskHandoffsHtml", "handoffSend", "handoffSheet"):
            assert word not in src, (name, word)
    assert "taskHandoffsHtml(d)" in _fn("detailAsyncHtml")      # Review's editor draws detailAsyncHtml: the list says nothing on Review
    # the controller names no hand-off function but in its Waiting block's filter (a prompt card never on Review)
    ctl = _controller()
    assert "handoff" not in ctl.replace("!(onReview && c.kind === 'prompt')", "") and "!(onReview && c.kind === 'prompt')" in _fn("aloudWaitingHtml")


def test_settings_hand_off():
    r = _run(r"""
const ST = { effective: { 'handoff.enabled': true }, handoff: { enabled_problem: null, machines: [
  { name: 'desk', route: 'ssh', folders: ['app'], context_indexed: true, problem: null, ready: null },
  { name: 'shelf', route: 'copy', folders: ['app'], context_indexed: false, problem: 'shelf is for copying only.', ready: null }] } };
out.html = handoffSettingsHtml(ST, hoff.checks, HANDOFF_WORD);
click({ closest: s => s === '[data-ho-check]' ? { dataset: { hoCheck: 'desk' } } : null }); await settle();
out.posts = hoCalls(/\/check$/); out.checked = handoffSettingsHtml(ST, hoff.checks, HANDOFF_WORD);
hoCheck = () => fail(409, 'Hand-offs are off. They can be switched on in Settings.');
click({ closest: s => s === '[data-ho-check]' ? { dataset: { hoCheck: 'shelf' } } : null }); await settle();
out.refused = handoffSettingsHtml(ST, hoff.checks, HANDOFF_WORD);
out.off = handoffSettingsHtml({ effective: { 'handoff.enabled': false }, handoff: { enabled_problem: 'No folder is set up for a prompt yet.', machines: [] } }, {}, HANDOFF_WORD);
out.busy = handoffSettingsHtml(ST, { desk: { busy: true } }, HANDOFF_WORD);
out.calls = calls.filter(c => /handoff/.test(c.path)).length;
""")
    h = r["html"]
    assert '<input type="checkbox" id="s-handoff.enabled" data-key="handoff.enabled" checked>' in h and "Hand-off to Claude Code" in h
    assert h.count('data-ho-check="') == 2 and "not checked yet" in h and "shelf is for copying only." in h and "<h3>Hand-off</h3>" in h
    assert ">Checking…</button>" in r["busy"] and "undefined" not in r["busy"]      # a check under way names itself (the label was empty)
    assert r["posts"] == [["/api/handoff/machines/desk/check", {}]]
    assert "The app folder on desk is not ready. It has changes that are not committed." in r["checked"]
    assert "Hand-offs are off. They can be switched on in Settings." in r["refused"]
    assert 'data-key="handoff.enabled" >' in r["off"] and "No folder is set up for a prompt yet." in r["off"] and "No machine is set up" in r["off"]
    assert r["calls"] == 2      # drawing reads nothing and checks nothing; only Check now reaches a machine
    # the switch is saved alone by the page's own saver (every [data-key] control saves only its key), and Settings draws it
    assert "panel.querySelectorAll('[data-key]').forEach(el => el.addEventListener('change'" in JS and "settingsDirty.set(el.dataset.key, v)" in JS
    assert "${handoffSettingsHtml(settings, hoff.checks, HANDOFF_WORD)}" in _fn("renderSettings")
    from factotum import config as C
    assert "handoff.enabled" in C.SETTINGS_KEYS and C.DEFAULTS["handoff.enabled"] is False


def test_the_handoff_words_pass_the_forbidden_words_check():
    from factotum import api
    lines = [x for x in JS.splitlines() if x.startswith("  const HANDOFF_")]
    assert [x.split(" = ")[0].strip() for x in lines] == ["const HANDOFF_WORD", "const HANDOFF_STATE", "const HANDOFF_WHERE", "const HANDOFF_MAY"]
    src = inspect_api = __import__("inspect").getsource(api.create_app)
    why = src[src.index("HANDOFF_WHY = {"):src.index("}", src.index("HANDOFF_WHY = {")) + 1]
    for text in lines + [why]:
        for bad in ("blocked", "dependency", "dependencies"):
            assert bad not in text.lower()
    brief = {"title": "Prompt for Claude Code", "copy": "Copy", "copied": "Copied", "send": "Send", "sendTo": "Send to…", "cancel": "Cancel",
             "stop": "Stop", "discard": "Discard", "anywhere": "Anywhere", "uncapped": "No dollar cap", "hours": "hours", "assumed": "assumed",
             "flagged": "repeats words it read", "resume": "Continue it yourself", "report": "What the session reported", "settings": "Hand-off",
             "check": "Check now", "machines": "Machines", "off": "Hand-offs are off."}
    for k, v in brief.items():
        assert f" {k}: '{v}'" in lines[0], k
    assert not re.search(r"\bmd\(", "".join(_fn(n) for n in HO))      # never markdown: a model's or a session's text is text
    assert re.search(r"\(ed-\(name\|context\|who\|why\)\|sg-\(name\|context\|who\)\|step-line\|lookup-q\|ho\)-\\d\+\$", JS)      # isDraftBox: ho-<id>
    css = (__import__("pathlib").Path(__file__).resolve().parent.parent / "factotum" / "web" / "app.css").read_text(encoding="utf-8")
    assert ".aprompt" in css and ".hosheet" in css and ".horeport" in css and ".hoflag" in css


# ---------- the fix pass of the whole-stage review (S1, S2, S3, S4) ----------

def test_a_second_tap_on_send_to_never_sends_through_the_sheet():
    """S1: on a phone the sheet's Send sits where Send to… was, so a second tap of Send to… lands on it. The sheet's Send acts
    only for a click whose pointerdown landed on it at least HOFF_SETTLE_MS after the sheet was drawn; Send to… is busy and
    inert from its tap until the sheet is up (or the confirmation failed), and two taps on it post one confirmation."""
    r = _run(r"""
await drawn(true);
const up = async () => { handoffSheetClose(); click(hoBtn('send', 3, 'sha-1')); await settle(); return !!hoff.sheet; };
for (const gap of [150, 400]) {
  out['up' + gap] = await up();
  hoSkew += gap; handoffDismiss({ target: sheetBtn('send') }); click(sheetBtn('send')); await settle();
  out['tap' + gap] = { sends: sends().length, open: !!hoff.sheet };
}
// a pointerdown elsewhere, then a click on Send: the sheet shut and nothing sent; a click with no pointerdown on Send: nothing
await up(); hoSkew += 700; handoffDismiss({ target: node(['button']) }); click(sheetBtn('send')); await settle();
out.elsewhere = { sends: sends().length, open: !!hoff.sheet };
await up(); hoSkew += 700; click(sheetBtn('send')); await settle(); out.noDown = { sends: sends().length, open: !!hoff.sheet };
// a key on the focused Send after the delay: shuts the sheet, never sends (Enter from another control neither)
handoffKey({ key: 'Enter' }); click(sheetBtn('send'), 0); await settle(); out.key = { sends: sends().length, open: !!hoff.sheet };
// one deliberate tap 700 ms after the sheet was drawn: one send
await up(); hoSkew += 700; handoffDismiss({ target: sheetBtn('send') }); click(sheetBtn('send')); await settle();
out.deliberate = { sends: sends().length, open: !!hoff.sheet };
// Send to… tapped twice while the confirmation is on its way: one confirmation, the button busy and inert meanwhile
handoffTake(H(), 1); hoff.sheet = null;
const btnEl = { dataset: { hoAct: 'send', hoId: '3' }, disabled: false, textContent: 'Send to…', attrs: {}, setAttribute(k, v) { this.attrs[k] = v; } };
document.querySelectorAll = sel => sel === '[data-ho-act="send"]' ? [btnEl] : [];
hoConfirm = () => later('/confirm');
const c0 = confirms().length;
click(hoBtn('send', 3, 'sha-1')); click(hoBtn('send', 3, 'sha-1')); await settle();
out.busy = { confirms: confirms().length - c0, disabled: btnEl.disabled, text: btnEl.textContent, aria: btnEl.attrs['aria-busy'], html: promptCardFor(PCARD(), true) };
pending['/confirm'][0]({ token: 'tok-9', words: 'Send?', machine: 'desk', folder: 'app' }); await settle();
out.after = { sheet: !!hoff.sheet, disabled: btnEl.disabled, text: btnEl.textContent, html: promptCardFor(PCARD(), true) };
// a confirmation that failed gives the button back too
handoffSheetClose(); hoConfirm = () => fail(409, 'That prompt changed since it was shown, so nothing was sent.');
click(hoBtn('send', 3, 'sha-1')); await settle(); out.failed = { disabled: btnEl.disabled, text: btnEl.textContent };
""")
    for gap in (150, 400):
        assert r[f"up{gap}"] is True and r[f"tap{gap}"] == {"sends": 0, "open": True}, gap
    assert r["elsewhere"] == {"sends": 0, "open": False}
    assert r["noDown"] == {"sends": 0, "open": True}
    assert r["key"] == {"sends": 0, "open": False}
    assert r["deliberate"] == {"sends": 1, "open": False}
    b = r["busy"]
    assert b["confirms"] == 1 and b["disabled"] is True and b["text"] == "Checking the machine…" and b["aria"] == "true"
    assert 'data-ho-act="send"' in b["html"] and 'disabled aria-busy="true"' in b["html"] and "Checking the machine…" in b["html"]
    a = r["after"]
    assert a["sheet"] is True and a["disabled"] is False and a["text"] == "Send to…" and "disabled aria-busy" not in a["html"]
    assert r["failed"] == {"disabled": False, "text": "Send to…"}
    assert "const HOFF_SETTLE_MS = 600" in JS


def test_the_compact_card_offers_no_send():
    """S4: Send to… only on the card's own page, where the goal, the steps, done-when and the whole prompt are drawn; the
    compact card (Today, the stack) offers Copy, Edit and Discard."""
    r = _run(r"""
out.compact = await drawn(false); out.full = promptCardFor(PCARD(), true);
""")
    c = r["compact"]
    assert 'data-ho-act="send"' not in c and "Send to…" not in c
    assert 'data-ho-act="copy"' in c and 'data-card-act="edit"' in c and 'data-card-act="discard"' in c
    assert 'data-ho-act="send"' in r["full"] and 'class="hosteps"' in r["full"]


def test_a_typed_edit_behind_a_models_revise_can_be_sent_after_one_refusal():
    """S2: his text typed before a model's revise is refused once (409 stale), the server's sentence said once, the card read
    again; his text is kept and compared with the fresh read, so the next Send to… puts it against the new hash."""
    r = _run(r"""
await drawn(true);
handoffInput({ type: 'input', target: { dataset: { hoText: '3', sha: 'sha-1' }, value: 'My own prompt.' } });
let revised = false;
hoPut = (id, body) => { if (body.expect_sha256 !== 'sha-3') { const e = new Error('409'); e.status = 409; e.detail = 'That prompt changed since it was shown, so nothing was sent.'; e.body = { detail: e.detail, why: 'stale' }; throw e; }
  return { handoff: H({ prompt: body.prompt, prompt_sha256: 'sha-4', prompt_edited: true }) }; };
hoGet = id => H({ prompt: 'Revised by the model.', prompt_sha256: 'sha-3' });
const t0 = toasts.length;
click(hoBtn('send', 3, 'sha-1')); await settle();
out.first = { toasts: toasts.slice(t0), typed: draft.handoff[3], base: draft.hoBase[3], held: hoff.cache.get(3).h.prompt_sha256 };
const p0 = hoCalls(/^\/api\/handoffs\/3$/).length;
click(hoBtn('send', 3, 'sha-3')); await settle();
out.second = { puts: calls.filter(c => c.path === '/api/handoffs/3' && c.body).slice(-1).map(c => c.body), sheet: !!hoff.sheet, confirms: confirms().slice(-1) };
""")
    f = r["first"]
    assert f["toasts"] == ["That prompt changed since it was shown, so nothing was sent."]
    assert f["typed"] == "My own prompt." and f["held"] == "sha-3" and f["base"] == "sha-3"
    s = r["second"]
    assert s["puts"] == [{"expect_sha256": "sha-3", "prompt": "My own prompt."}] and s["sheet"] is True
    assert s["confirms"][0][1]["prompt_sha256"] == "sha-4"


def test_a_sent_card_is_reached_from_any_tab_and_the_live_ones_are_listed():
    """S3: /c/<id> of a prompt card that waits no more reads its hand-off by the card's id (GET /api/cards/{id}/handoff), so a
    second tab or device with nothing in its session storage draws the running hand-off with Stop; a 404 there wins over the
    tab's own memory. Today lists the hand-offs live or lost track of, with or without a task, each with Open; nothing when
    there is none; every word drawn as text."""
    r = _run(r"""
ui.cardHo = {}; hoff.cache.clear(); aloud.info = Object.assign({}, INFO_A); aloud.cards = [];
hoByCard = id => id === 21 ? H({ state: 'running', said: ['The session on desk is running.'], machine: 'desk', claude_session_id: 'uuid-1', task: null }) : fail(404, 'That prompt is gone.');
ui.card = 21; out.before = cardsSection('page'); handoffCardRead(21); await settle(); out.page = cardsSection('page');
out.reads = hoCalls(/^\/api\/cards\/21\/handoff$/).length; out.kept = ui.cardHo[21];
ui.cardHo[22] = 3; ui.card = 22; handoffCardRead(22); await settle(); out.gone = cardsSection('page'); out.dropped = ui.cardHo[22] === undefined;
out.liveNone = handoffLiveHtml(handoffLiveOf(), HANDOFF_WORD); await settle(); out.liveEmpty = handoffLiveHtml(handoffLiveOf(), HANDOFF_WORD);
const B = %s;
hoLive = () => ({ handoffs: [{ id: 3, card_id: 21, state: 'running', error: null, machine: B, folder: 'app', task: null, title: B, sent_at: 'x', said: [B] },
  { id: 4, card_id: 30, state: 'lost', error: 'unreachable', machine: 'desk', folder: 'app', task: { id: 9, name: B }, title: 'Fix it', sent_at: 'x', said: [] }], from_others: ['title'] });
hoSkew += 31000; handoffLiveOf(); await settle(); out.live = handoffLiveHtml(handoffLiveOf(), HANDOFF_WORD);
out.liveReads = calls.filter(c => c.path === '/api/handoff/live').length;
""" % json.dumps(BAD))
    assert "This card is not waiting any more." in r["before"] and "aprompt" not in r["before"]
    assert "handoffCardRead(id);" in _fn("openCard")      # every card's page opened reads it, an address included
    p = r["page"]
    assert "aprompt full" in p and 'data-ho-act="stop"' in p and "<code>claude --resume uuid-1</code>" in p and 'data-ho-act="send"' not in p
    assert r["reads"] == 1 and r["kept"] == 3
    assert "This card is not waiting any more." in r["gone"] and "aprompt" not in r["gone"] and r["dropped"] is True
    assert r["liveNone"] == "" and r["liveEmpty"] == ""
    live = r["live"]
    assert "Sent to Claude Code · 2" in live and live.count('data-ho-live="') == 2
    assert 'href="/c/21" data-ho-open="21" data-ho-id="3"' in live and 'href="/c/30"' in live and "lost track" in live and "Task-9" in live
    assert "<img" not in live and "&lt;img src=x onerror=alert(1)&gt;" in live and '" $&amp;' not in live
    assert r["liveReads"] == 2
    assert "handoffLiveHtml(handoffLiveOf(), HANDOFF_WORD)" in _fn("renderToday")
    loose = [x for x in _interpolations(_fn("handoffLiveHtml")) if not x.startswith("esc(")]
    assert loose == ["x.title ? `<span data-others=\"title\">“${esc(x.title)}”</span> · ` : ''", "open", "xs.map(row).join('')"]
