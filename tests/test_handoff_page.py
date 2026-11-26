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
from pathlib import Path

import pytest

from test_aloud_page import CLAUDE, DEFER, DRAWS, JS, LISTEN, NODE, STUBS, _controller, _fn
from test_assist_page import ASSIST_STUBS, REVIEW_START, ROUTES, STACK, STACK_HELPERS, TIMERS, _interpolations
from test_assist_cards_page import CARD_HELPERS, CARDS, GLUE, PRE

HO = ("handoffOf", "handoffGet", "handoffTake", "handoffKeepCard", "handoffRedraw", "handoffWatch", "handoffWant", "handoffNotNow", "handoffPick",
      "handoffChoices", "promptCardFor", "promptHandoffHtml", "promptCardHtml", "promptPageHtml", "handoffSend", "handoffFailed",
      "handoffSheetHtml", "handoffSheetDraw", "handoffSheetClose", "handoffSheetSend", "handoffCopy", "handoffStop", "handoffOpen",
      "handoffClick", "handoffInput", "handoffDismiss", "handoffKey", "handoffSettingsHtml", "handoffCheck", "taskHandoffsHtml",
      "handoffBusyDraw", "handoffCardRead", "handoffLiveOf", "handoffLiveGet", "handoffLiveHtml",
      # hand-off approval (2026-11-25): the approval on a prompt card, the passkeys, Settings' machines and folders
      "b64u", "unb64u", "handoffApprovalWhy", "handoffApprovalHtml", "handoffApprove", "handoffApprovePost", "handoffPasskeyFailed",
      "handoffRefuse", "handoffApproveDown", "passkeysOf", "passkeysGet", "passkeyAdd", "passkeyPost", "passkeyFailed", "passkeyRemove",
      "passkeyBlockText", "passkeyCopy", "passkeysSettingsHtml", "machinesSettingsHtml", "folderFormHtml", "handoffMachinesTake",
      "handoffMachineOn", "handoffFolderOpen", "handoffFolderCheck", "handoffFolderSave", "handoffFolderRemove", "handoffSettingsClick",
      "handoffApprovalOf", "handoffMachinesGet", "handoffWatchMs", "handoffSummaryWhole",
      # the fix round of 2026-11-26: readiness with its age, background checks, Pick it up
      "handoffAgo", "handoffReadyWords", "handoffAutoCheck", "handoffCheckDraft", "handoffSettingsOpened", "handoffShellSafe",
      "handoffPickUpLines", "handoffPickUpHtml", "handoffPickUpCopy")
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
// Hand-off approval (2026-11-25): the page's own address, the settings it holds, a confirm() answered by script, and WebAuthn
// faked (each call recorded in `ops` first, so a test sees what the tap did before anything else).
const location = { hostname: 'factotum.invalid', origin: 'https://factotum.invalid', pathname: '/' };
let settings = null; let confirmAnswer = true; const asked = []; const confirm = q => { asked.push(q); return confirmAnswer; };
window.PublicKeyCredential = function () {};
const credCalls = []; let credGet = () => new Promise(() => {}), credCreate = () => new Promise(() => {});
navigator.credentials = { get(o) { ops.push('credentials.get'); credCalls.push(['get', o]); return credGet(o); },
  create(o) { ops.push('credentials.create'); credCalls.push(['create', o]); return credCreate(o); } };
const buf = a => Uint8Array.from(a).buffer;
const domErr = name => Object.assign(new Error(name), { name });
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
// The approval a machine answered (its challenge, the ids both sides know, what it says it would run) and its routes.
const AP = (extra) => Object.assign({ challenge: 'AAECAwQ', expires_at: new Date(Date.now() + 600000).toISOString(), ids: ['AQID'], rp_id: 'factotum.invalid',
  summary: { path: '/home/u/src/app', remote_url: 'git@example.org:example-org/app.git', remote_was: null, default_branch: 'main', where: 'worktree', may: 'act',
    budget: 5, hours: 4, allow: ['npm test'], model: null, prompt_sha256: 'sha-1' } }, extra || {});
const HA = (extra) => H(Object.assign({ state: 'awaiting', approval: AP(), said: ['Waiting for your approval.'], machine: 'desk', sent_at: 'x', sent_from: 'Phone',
  claude_session_id: 'uuid-req', request_id: 7, path: '/home/u/src/app', default_branch: 'main', allow: ['npm test'], model: null }, extra || {}));
const CRED = { rawId: buf([1, 2, 3]), response: { authenticatorData: buf([4, 5]), clientDataJSON: buf([123, 125]), signature: buf([6, 7, 8]) } };
let hoApprove = (id, body) => ({ state: 'running', error: null, words: ['The session on desk is running.'], handoff: H({ state: 'running', said: ['The session on desk is running. It started now.'], machine: 'desk', claude_session_id: 'uuid-req', sent_from: 'Phone' }) });
let hoRefuse = id => ({ state: 'draft', error: 'not_approved', words: ['Not approved. Nothing ran.'], handoff: H({ error: 'not_approved', said: ['That prompt has not been sent.', 'Not approved. Nothing ran.'] }) });
let pkList = () => ({ passkeys: [{ id: 1, credential_id: 'AQID', public: 'BAUG', label: 'Laptop', added_at: '2026-11-25T10:00:00Z' }], rp_id: null });
let pkAdd = body => ({ passkey: { id: 2, credential_id: body.credential_id, public: 'BwgJ', label: body.label, added_at: '2026-11-25T11:00:00Z' } });
let pkDel = id => ({ removed: true });
const FOLDER = (extra) => Object.assign({ machine: 'desk', key: 'app', path: '/home/u/src/app', repo: 'example-org/app', default_branch: 'main', projects: [], only_here: false,
  where: 'worktree', may: 'plan', budget_usd: 5, hours: 4, look_first: [], allow: [], model: null }, extra || {});
const MROW = (extra) => Object.assign({ name: 'desk', route: 'ssh', off: false, ready: { ok: true, why: null, warn: null, limits: null, checked_at: 'x' }, limits: LIMITS,
  approvers: [{ id: 'AQID', label: 'Laptop' }], folders: [FOLDER()], file_folders: null, context_indexed: false, problem: null }, extra || {});
let mList = () => ({ machines: [MROW()], enabled: true });
let mOn = (name, body) => ({ machines: [MROW({ off: !body.on })] });
let fCheck = (name, body) => ({ ok: true, why: null, said: null, clean: true, ignored: true, path: body.path, remote_url: 'git@example.org:example-org/other.git', default_branch: 'main', repo: 'example-org/other', key: 'other' });
let fAdd = (name, body) => ({ folder: FOLDER({ key: 'other', path: body.path, repo: 'example-org/other' }), machines: [MROW({ folders: [FOLDER(), FOLDER({ key: 'other', path: body.path, repo: 'example-org/other' })] })] });
let fEdit = (name, key, body) => ({ folder: FOLDER(body), machines: [MROW({ folders: [FOLDER(body)] })] });
let fDel = (name, key) => ({ machines: [MROW({ folders: [] })] });
// The page's clock moved on by hand (the sheet's Send takes a pointerdown at least HOFF_SETTLE_MS after the sheet was drawn).
let hoSkew = 0; { const rn = performance.now.bind(performance); performance.now = () => rn() + hoSkew; }
const aH = answer;
answer = (path, body) => {
  let m = /^\/api\/cards\/(\d+)\/handoff$/.exec(path); if (m) return hoByCard(+m[1]);
  if (path === '/api/handoff/live') return hoLive();
  m = /^\/api\/handoffs\/(\d+)$/.exec(path); if (m) return body ? hoPut(+m[1], body) : hoGet(+m[1]);
  m = /^\/api\/handoffs\/(\d+)\/(confirm|send|copy|stop|approve|refuse)$/.exec(path);
  if (m) return { confirm: hoConfirm, send: hoSend, copy: hoCopy, stop: hoStop, approve: hoApprove, refuse: hoRefuse }[m[2]](+m[1], body);
  m = /^\/api\/handoff\/machines\/([^/]+)\/check$/.exec(path); if (m) return hoCheck(decodeURIComponent(m[1]));
  if (path === '/api/handoff/machines') return mList();
  m = /^\/api\/handoff\/machines\/([^/]+)\/enabled$/.exec(path); if (m) return mOn(decodeURIComponent(m[1]), body);
  m = /^\/api\/handoff\/machines\/([^/]+)\/folders\/check$/.exec(path); if (m) return fCheck(decodeURIComponent(m[1]), body);
  m = /^\/api\/handoff\/machines\/([^/]+)\/folders$/.exec(path); if (m) return fAdd(decodeURIComponent(m[1]), body);
  m = /^\/api\/handoff\/machines\/([^/]+)\/folders\/([^/]+)$/.exec(path); if (m) return body ? fEdit(decodeURIComponent(m[1]), m[2], body) : fDel(decodeURIComponent(m[1]), m[2]);
  if (path === '/api/passkeys') return body ? pkAdd(body) : pkList();
  m = /^\/api\/passkeys\/(\d+)$/.exec(path); if (m) return pkDel(+m[1]);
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
    assert '<code class="hoexact">claude --resume uuid-1</code>' in s["running"] and "Continue it yourself" in s["running"] and "Sent from Phone" in s["running"]
    assert "Pick it up on desk" in s["running"] and "Pick it up" not in s["refused"] and "Pick it up" not in s["discarded"]      # 2026-11-26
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
    assert '<code class="hoexact">claude --resume &lt;img' in r["sent"] and "Type it by hand" in r["sent"] and "data-ho-pu=" not in r["sent"]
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
// hand-off approval: a machine's folders are whole entries of handoff.folders now (the shape GET /api/handoff/machines gives)
const ST = { effective: { 'handoff.enabled': true }, handoff: { enabled_problem: null, machines: [
  MROW({ name: 'desk', ready: null, limits: null, approvers: [], context_indexed: true }),
  MROW({ name: 'shelf', route: 'copy', folders: [], problem: 'shelf is for copying only.', ready: null, limits: null, approvers: [] })] } };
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
    assert r["calls"] == 3      # drawing reads nothing and checks nothing; only Check now reaches a machine (then the rows read again)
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
    compact card (Today, the stack) offers Copy, Edit and Discard. 2026-11-26 (item 1): it also offers a "Send to…" that only
    OPENS the card's own page (the same `data-card-act="edit"` Edit is: openCard and nothing else), and no machine drop-down
    (it did nothing there); its one line of facts stays. The opener reaches neither confirm nor send, makes no token and
    no PUT; the page it opens reads its card and asks the machine's readiness, exactly as Edit's page does (item 2)."""
    r = _run(r"""
out.compact = await drawn(false); out.full = promptCardFor(PCARD(), true);
// the opener and Edit, tapped as the stack's and Today's buttons are (aloudCardTap): the page opened, nothing fetched
const cardTap = act => ({ dataset: { card: '21', cardAct: act, rev: '1' } });
const c0 = calls.length; const opened = await aloudCardTap(cardTap('edit')); await settle();
out.opener = { opened: cardsOpened.slice(), calls: calls.slice(c0).map(c => c.path), landed: opened };
// the page it opens (the real openCard reads the card's hand-off): its own reads and the machines' readiness, never confirm
hoByCard = id => H(); const c1 = calls.length; handoffCardRead(21); await settle(); for (let i = 0; i < 3; i++) { fireTimers(); await settle(); }
out.page = calls.slice(c1).map(c => [c.path, c.body || null]);
out.after = { sheet: !!hoff.sheet, confirms: confirms().length, sends: sends().length, puts: calls.filter(c => c.path === '/api/handoffs/3' && c.body).length };
""")
    c = r["compact"]
    assert 'data-ho-act="send"' not in c and "data-ho-set" not in c and "<select" not in c
    assert '<button class="btn small primary" data-card-act="edit" data-ho-opener data-card="21" data-rev="1">Send to…</button>' in c
    assert 'data-ho-act="copy"' in c and c.count('data-card-act="edit"') == 2 and 'data-card-act="discard"' in c
    assert 'class="acfacts hofacts">in a new worktree · acting without asking · $5.00 · 4 hours · the machine&#39;s default model' in c \
        or "class=\"acfacts hofacts\">in a new worktree · acting without asking · $5.00 · 4 hours · the machine's default model" in c
    assert 'data-ho-act="send"' in r["full"] and 'class="hosteps"' in r["full"] and "data-ho-opener" not in r["full"]
    assert r["opener"] == {"opened": [21], "calls": [], "landed": False}
    paths = [x[0] for x in r["page"]]
    assert paths[0] == "/api/cards/21/handoff" and "/api/handoff/machines/desk/check" in paths
    assert not any(re.search(r"/confirm$|/send$|/approve$", x) for x in paths) and r["after"] == {"sheet": False, "confirms": 0, "sends": 0, "puts": 0}
    # the button reaches openCard only, as Edit does; openCard reads the card's hand-off and draws, nothing else
    assert "if (act === 'edit') { openCard(id); return Promise.resolve(false); }" in _fn("aloudCardTap")
    assert "api(" not in _fn("openCard") and "handoffCardRead(id);" in _fn("openCard")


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
    assert "aprompt full" in p and 'data-ho-act="stop"' in p and "claude --resume uuid-1</code>" in p and 'data-ho-act="send"' not in p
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


# ---------- hand-off approval (2026-11-25): Approve and Refuse on the card's own page, the passkey asked first ----------

def test_approve_asks_the_passkey_first_then_posts():
    """The tap's first call is navigator.credentials.get, from the approval already in memory (the stored challenge decoded,
    this page's host as the relying party, the ids both sides know, user verification required); nothing is fetched before
    it; then POST approve with the four fields in base64url, and the card runs."""
    r = _run(r"""
handoffTake(HA(), 1); out.html = promptCardFor(PCARD(), true);
hoSkew += 700; credGet = o => Promise.resolve(CRED);
const o0 = ops.length, c0 = calls.length;
handoffDismiss({ target: hoBtn('approve', 3) }); click(hoBtn('approve', 3));
out.sync = ops.slice(o0); out.fetchedBefore = calls.length - c0;
await settle();
const o = credCalls[0][1].publicKey;
out.get = { challenge: Array.from(new Uint8Array(o.challenge)), rpId: o.rpId, ids: o.allowCredentials.map(c => [c.type, Array.from(new Uint8Array(c.id))]), uv: o.userVerification };
out.order = ops.slice(o0); out.post = hoCalls(/\/approve$/); out.after = promptCardFor(PCARD(), true); out.toast = toasts.slice(-1)[0];
""")
    assert 'data-ho-act="approve"' in r["html"] and 'data-ho-act="refuse"' in r["html"] and "Waiting for your approval" in r["html"]
    assert r["sync"] == ["credentials.get"] and r["fetchedBefore"] == 0
    assert r["get"] == {"challenge": [0, 1, 2, 3, 4], "rpId": "factotum.invalid", "ids": [["public-key", [1, 2, 3]]], "uv": "required"}
    assert r["order"][:2] == ["credentials.get", "/api/handoffs/3/approve"]
    assert r["post"] == [["/api/handoffs/3/approve", {"request_id": 7, "id": "AQID", "authenticator_data": "BAU", "client_data_json": "e30",
                                                       "signature": "BgcI"}]]
    assert 'data-ho-act="stop"' in r["after"] and 'data-ho-act="approve"' not in r["after"] and "running" in r["toast"]


def test_approve_keeps_the_sheets_settle_rule():
    """Approve acts only for a click whose pointerdown landed on it HOFF_SETTLE_MS after the block was first drawn (the tap that
    pressed the sheet's Send never presses Approve drawn under the same finger); a key, a script and a redraw change nothing."""
    r = _run(r"""
handoffTake(HA(), 1); promptCardFor(PCARD(), true); credGet = o => Promise.resolve(CRED);
handoffDismiss({ target: hoBtn('approve', 3) }); click(hoBtn('approve', 3)); await settle(); out.early = credCalls.length;
hoSkew += 300; promptCardFor(PCARD(), true); hoSkew += 400;
click(hoBtn('approve', 3)); await settle(); out.noDown = credCalls.length;
handoffDismiss({ target: hoBtn('approve', 3) }); click(hoBtn('approve', 3), 0); await settle(); out.key = credCalls.length;
handoffDismiss({ target: hoBtn('approve', 3) }); handoffClick({ target: hoBtn('approve', 3), detail: 1, isTrusted: false }); await settle(); out.script = credCalls.length;
handoffDismiss({ target: node(['button']) }); click(hoBtn('approve', 3)); await settle(); out.elsewhere = credCalls.length;
handoffDismiss({ target: hoBtn('approve', 3) }); click(hoBtn('approve', 3)); await settle(); out.ok = credCalls.length;
""")
    assert (r["early"], r["noDown"], r["key"], r["script"], r["elsewhere"], r["ok"]) == (0, 0, 0, 0, 0, 1)


def test_a_cancelled_face_id_leaves_the_card_waiting():
    r = _run(r"""
handoffTake(HA(), 1); promptCardFor(PCARD(), true); hoSkew += 700;
const t0 = toasts.length;
credGet = () => Promise.reject(domErr('NotAllowedError'));
handoffDismiss({ target: hoBtn('approve', 3) }); click(hoBtn('approve', 3)); await settle();
out.cancelled = { posts: hoCalls(/\/approve$/).length, html: promptCardFor(PCARD(), true), toasts: toasts.slice(t0) };
credGet = () => Promise.reject(domErr('AbortError'));
handoffDismiss({ target: hoBtn('approve', 3) }); click(hoBtn('approve', 3)); await settle(); out.abort = promptCardFor(PCARD(), true);
for (const n of ['InvalidStateError', 'SecurityError']) {
  credGet = () => Promise.reject(domErr(n));
  handoffDismiss({ target: hoBtn('approve', 3) }); click(hoBtn('approve', 3)); await settle(); out[n] = promptCardFor(PCARD(), true);
}
out.posts = hoCalls(/\/approve$/).length; out.toasts = toasts.slice(t0); out.state = hoff.cache.get(3).h.state;
// the machine did not take the signature: still waiting, Approve offered again, the line says so
credGet = () => Promise.resolve(CRED); hoApprove = () => ({ state: 'awaiting', error: 'not_approved', words: ['Waiting for your approval.'], handoff: HA({ error: 'not_approved' }) });
handoffDismiss({ target: hoBtn('approve', 3) }); click(hoBtn('approve', 3)); await settle(); out.refusedSig = promptCardFor(PCARD(), true);
""")
    c = r["cancelled"]
    assert c["posts"] == 0 and c["toasts"] == [] and "Face ID was cancelled." in c["html"] and 'data-ho-act="approve"' in c["html"]
    assert "Face ID was cancelled." in r["abort"]
    for n in ("InvalidStateError", "SecurityError"):
        assert "This device has no passkey this machine accepts." in r[n] and 'data-ho-act="approve"' in r[n], n
    assert r["posts"] == 0 and r["toasts"] == [] and r["state"] == "awaiting"
    assert "The machine did not take that approval." in r["refusedSig"] and 'data-ho-act="approve"' in r["refusedSig"]


def test_the_approval_draws_the_machines_summary_as_text():
    r = _run(r"""
const B = %s, FAKE = B + ' [x](javascript:alert(1)) <a href="javascript:alert(1)">y</a> https://evil.example/x';
handoffTake(HA({ prompt: FAKE, mark: B, machine: B, approval: AP({ summary: { path: B, remote_url: 'javascript:alert(1)//' + B, remote_was: B, default_branch: B, where: 'worktree',
  may: 'act', budget: null, hours: 4, allow: [B, FAKE], model: B, prompt_sha256: 'sha-1' } }) }), 1);
out.html = promptCardFor(PCARD(), true);
handoffTake(HA({ approval: AP({ summary: Object.assign({}, AP().summary, { may: 'plan', remote_was: null }) }) }), 1); out.plan = promptCardFor(PCARD(), true);
""" % json.dumps(BAD))
    h = r["html"]
    assert "<img" not in h and "&lt;img src=x onerror=alert(1)&gt;" in h and '" $&amp;' not in h and "&lt;a href=&quot;javascript:" in h
    assert not re.search(r'href="(?!/t/\d+"|/c/\d+")', h)
    assert "Its remote changed. It was &lt;img" in h and "No dollar cap" in h and h.count('class="hoallow"') == 1
    assert "javascript:alert(1)//&lt;img" in h and 'data-others="approval"' in h
    assert "Its remote changed" not in r["plan"] and 'class="hoallow"' not in r["plan"]      # the allow list only when it may act
    assert "claude --resume" not in h      # the request's uuid is no session to continue while it waits
    # every interpolation of the approval's markup is escaped, or a condition, or markup built of escaped pieces
    safe = {"id", "open", "list || `<li>${esc(w.allowNone)}</li>`", "cls", "act", "extra", "a ? `<div class=\"hohead\">${esc(w.approveHead)}</div>` : ''", "rows",
            "line ? `<div class=\"acfacts hoapline${why ? ' warn' : ''}\" role=\"status\">${esc(line)}</div>` : ''", "why ? ' warn' : ''", "btns",
            "exact.has(f[0]) ? ' hoexact' : ''"}
    loose = [x for x in _interpolations(_fn("handoffApprovalHtml")) if not x.startswith("esc(") and x not in safe]
    assert loose == []


def test_approve_is_only_on_the_cards_own_page_and_never_on_review():
    r = _run(r"""
handoffTake(HA(), 1);
out.compact = promptCardFor(PCARD(), false); out.full = promptCardFor(PCARD(), true);
await talk(); aloud.cards = [PCARD()];
ui.tab = 'review'; out.review = aloudStack();
""")
    assert 'data-ho-act="approve"' not in r["compact"] and "Open the card to approve it." in r["compact"] and 'href="/c/21" data-ho-open="21"' in r["compact"]
    assert 'data-ho-act="approve"' in r["full"]
    assert "aprompt" not in r["review"] and "approve" not in r["review"]
    for name in ("renderReview", "reviewShown", "navHtml", "taskItemHtml", "cardItemHtml", "listHtml", "rvEditHtml", "reviewSubHtml"):
        for word in ("handoffApprovalHtml", "handoffApprove", "handoffRefuse", "passkey"):
            assert word not in _fn(name), (name, word)
    ctl = _controller()
    for word in ("handoffApprov", "handoffRefuse", "passkey", "navigator.credentials"):
        assert word not in ctl, word
    for name in ("handoffApprovalHtml", "handoffApprove", "handoffApprovePost", "handoffRefuse", "passkeyAdd", "passkeysSettingsHtml", "machinesSettingsHtml"):
        assert "aloud" not in _fn(name), name


def test_no_passkey_on_this_device_offers_refuse_only():
    r = _run(r"""
const draw = extra => { handoffTake(HA(extra), 1); return promptCardFor(PCARD(), true); };
out.noIds = draw({ approval: AP({ ids: [] }) });
out.other = draw({ approval: AP({ rp_id: 'other.example.org' }) });
out.lapsed = draw({ approval: AP({ expires_at: new Date(Date.now() - 60000).toISOString() }) });
out.prompt = draw({ approval: AP({ summary: Object.assign({}, AP().summary, { prompt_sha256: 'sha-other' }) }) });
out.asking = draw({ approval: null });
delete window.PublicKeyCredential; out.noApi = draw({});
hoSkew += 700;
handoffDismiss({ target: hoBtn('approve', 3) }); click(hoBtn('approve', 3)); await settle(); out.gets = credCalls.length;
click(hoBtn('refuse', 3)); await settle(); out.refuse = hoCalls(/\/refuse$/);
""")
    for k, line in (("noIds", "Approve on a device with your passkey."), ("other", "This machine expects another address."),
                    ("lapsed", "The time to approve it has passed. Nothing ran."), ("prompt", "The machine holds another prompt than this card"),
                    ("asking", "Asking the machine…"), ("noApi", "Approve on a device with your passkey.")):
        assert line in r[k] and 'data-ho-act="approve"' not in r[k] and 'data-ho-act="refuse"' in r[k], k
    assert r["gets"] == 0 and r["refuse"] == [["/api/handoffs/3/refuse", {}]]


def test_send_then_the_approval_block_then_running():
    r = _run(r"""
await drawn(true);
hoSend = (id, body) => ({ state: 'awaiting', error: null, words: ['Waiting for your approval.'], push: { sent: 1, devices: 1 }, handoff: HA() });
click(hoBtn('send', 3, 'sha-1')); await settle();
hoSkew += 700; handoffDismiss({ target: sheetBtn('send') }); click(sheetBtn('send')); await settle();
out.sent = sends().length; out.toast = toasts.slice(-1)[0];
out.block = promptCardFor(PCARD(), true);
credGet = o => Promise.resolve(CRED);
// the same finger, at once: nothing; a deliberate tap 700 ms later: the passkey, then the run
handoffDismiss({ target: hoBtn('approve', 3) }); click(hoBtn('approve', 3)); await settle(); out.early = credCalls.length;
hoSkew += 700; handoffDismiss({ target: hoBtn('approve', 3) }); click(hoBtn('approve', 3)); await settle();
out.gets = credCalls.length; out.posts = hoCalls(/\/approve$/).length; out.running = promptCardFor(PCARD(), true);
""")
    assert r["sent"] == 1 and r["toast"] == "Waiting for your approval."
    b = r["block"]
    assert 'data-ho-act="approve"' in b and "/home/u/src/app" in b and "git@example.org:example-org/app.git" in b and "npm test" in b
    assert "What the machine would run" in b and 'data-ho-act="send"' not in b
    assert r["early"] == 0 and r["gets"] == 1 and r["posts"] == 1
    assert 'data-ho-act="stop"' in r["running"] and 'data-ho-act="approve"' not in r["running"] and "claude --resume uuid-req" in r["running"]


def test_not_approved_returns_the_draft_with_send_to_again():
    r = _run(r"""
handoffTake(HA(), 1); promptCardFor(PCARD(), true); hoSkew += 700;
click(hoBtn('refuse', 3)); await settle();
out.posts = hoCalls(/\/refuse$/); out.toast = toasts.slice(-1)[0]; out.html = promptCardFor(PCARD(), true);
// an approval the machine answered with a lapse: a draft again too
handoffTake(HA(), 1); credGet = () => Promise.resolve(CRED);
hoApprove = () => ({ state: 'draft', error: 'lapsed', words: ['Not approved. Nothing ran.'], handoff: H({ error: 'lapsed', said: ['That prompt has not been sent.', 'Not approved. Nothing ran.'] }) });
handoffDismiss({ target: hoBtn('approve', 3) }); click(hoBtn('approve', 3)); await settle();
out.lapsed = promptCardFor(PCARD(), true); out.lapsedToast = toasts.slice(-1)[0];
// a refusal answered 409 (it was approved elsewhere meanwhile): the server's words and the card read again
handoffTake(HA(), 1); hoRefuse = () => fail(409, 'That prompt is not waiting for an approval.'); const g0 = hoCalls(/^\/api\/handoffs\/3$/).length;
click(hoBtn('refuse', 3)); await settle(); out.r409 = { toast: toasts.slice(-1)[0], reads: hoCalls(/^\/api\/handoffs\/3$/).length - g0 };
""")
    assert r["posts"] == [["/api/handoffs/3/refuse", {}]] and r["toast"] == "Not approved. Nothing ran."
    for k in ("html", "lapsed"):
        assert 'data-ho-act="send"' in r[k] and "Not approved. Nothing ran." in r[k] and 'data-ho-act="approve"' not in r[k], k
    assert r["lapsedToast"] == "Not approved. Nothing ran."
    assert r["r409"] == {"toast": "That prompt is not waiting for an approval.", "reads": 1}


def test_an_awaiting_handoff_is_watched_and_listed():
    r = _run(r"""
handoffTake(HA(), 1); const g0 = hoCalls(/^\/api\/handoffs\/3$/).length;
fireTimers(); await settle(); out.reads = hoCalls(/^\/api\/handoffs\/3$/).length - g0;
out.live = handoffLiveHtml([{ id: 3, card_id: 21, state: 'awaiting', machine: 'desk', task: null, title: 'Fix it' }], HANDOFF_WORD);
""")
    assert r["reads"] == 1 and "waiting for your approval" in r["live"]


# ---------- Settings: the machines, their folders and switches ----------

SETTINGS_PRE = r"""
const ST = () => ({ effective: { 'handoff.enabled': true }, handoff: { enabled_problem: null, machines: [MROW(), MROW({ name: 'shelf', route: 'copy', off: true, ready: null, limits: null, approvers: [], folders: [], file_folders: 'Folders in the file are no longer read. Add them in Settings.' })] } });
const at = (sel, ds, extra) => { const el = Object.assign({ dataset: ds }, extra || {}); return { closest: s => s === sel ? el : null }; };
const shown = () => handoffSettingsHtml(settings, hoff.checks, HANDOFF_WORD);
settings = ST(); draft.hoFolder = null; draft.hoPkLabel = '';
"""


def test_adding_a_folder_checks_then_saves():
    r = _run(SETTINGS_PRE + r"""
out.before = shown();
click(at('[data-ho-fadd]', { hoFadd: 'desk' })); out.form = shown();
handoffInput({ type: 'input', target: { dataset: { hof: 'path' }, value: '/home/u/src/other' } });
click(at('[data-ho-fsave]', {})); await settle(); out.early = { adds: hoCalls(/\/folders$/).length, toast: toasts.slice(-1)[0] };
click(at('[data-ho-fcheck]', {})); out.checking = shown(); await settle();
out.checks = hoCalls(/\/folders\/check$/); out.checked = shown();
handoffInput({ type: 'change', target: { dataset: { hof: 'may' }, value: 'edits' } });
handoffInput({ type: 'input', target: { dataset: { hof: 'budget' }, value: '' } });
handoffInput({ type: 'input', target: { dataset: { hof: 'projects' }, value: 'Thesis, Home' } });
click(at('[data-ho-fmore]', {})); handoffInput({ type: 'input', target: { dataset: { hof: 'allow' }, value: 'npm test\n\n make lint ' } });
handoffInput({ type: 'change', target: { dataset: { hof: 'only_here' }, checked: true, type: 'checkbox' } });
click(at('[data-ho-fsave]', {})); await settle();
out.adds = hoCalls(/\/folders$/); out.after = shown(); out.form2 = draft.hoFolder; out.toast = toasts.slice(-1)[0];
// a path the machine refuses: its sentence, Add not offered
draft.hoFolder = null; click(at('[data-ho-fadd]', { hoFadd: 'desk' }));
handoffInput({ type: 'input', target: { dataset: { hof: 'path' }, value: '/tmp/x' } });
fCheck = () => ({ ok: false, why: 'path', said: 'desk cannot use that path: it is not a git checkout.', clean: null, ignored: null, path: null, remote_url: null, default_branch: null, repo: null, key: null });
click(at('[data-ho-fcheck]', {})); await settle(); out.refused = shown();
""")
    assert "/home/u/src/app" in r["before"] and 'data-ho-fadd="desk"' in r["before"] and "example-org/app" in r["before"]
    f = r["form"]
    assert 'id="hof-path"' in f and "Path on desk" in f and 'data-ho-fcheck' in f and 'id="hof-repo"' not in f
    assert r["early"]["adds"] == 0 and r["early"]["toast"] == "Check the path first."
    assert "Checking the path…" in r["checking"]
    assert r["checks"] == [["/api/handoff/machines/desk/folders/check", {"path": "/home/u/src/other"}]]
    assert "example-org/other" in r["checked"] and "main" in r["checked"] and "clean" in r["checked"]
    assert r["adds"] == [["/api/handoff/machines/desk/folders", {"path": "/home/u/src/other", "where": "worktree", "may": "edits", "budget_usd": None, "hours": 4,
                                                                   "projects": ["Thesis", "Home"], "only_here": True, "allow": ["npm test", "make lint"], "model": None}]]
    assert r["form2"] is None and r["toast"] == "Folder added." and r["after"].count("data-ho-fedit") == 2
    assert "it is not a git checkout." in r["refused"] and "data-ho-fsave" not in r["refused"] and 'id="hof-path"' in r["refused"]


def test_editing_and_removing_a_folder():
    r = _run(SETTINGS_PRE + r"""
click(at('[data-ho-fedit]', { hoM: 'desk', hoK: 'app' })); out.form = shown();
handoffInput({ type: 'input', target: { dataset: { hof: 'default_branch' }, value: 'trunk' } });
handoffInput({ type: 'input', target: { dataset: { hof: 'hours' }, value: '2' } });
click(at('[data-ho-fsave]', {})); await settle();
out.edits = calls.filter(c => /\/folders\/app$/.test(c.path)).map(c => [c.path, c.body]); out.toast = toasts.slice(-1)[0];
confirmAnswer = false; click(at('[data-ho-fdel]', { hoM: 'desk', hoK: 'app' })); await settle(); out.kept = calls.filter(c => /\/folders\/app$/.test(c.path) && !c.body).length;
confirmAnswer = true; click(at('[data-ho-fdel]', { hoM: 'desk', hoK: 'app' })); await settle();
out.dels = calls.filter(c => /\/folders\/app$/.test(c.path) && !c.body).length; out.after = shown(); out.asked = asked.slice(-1)[0];
""")
    f = r["form"]
    assert 'id="hof-path"' not in f and 'id="hof-branch"' in f and 'value="main"' in f and "data-ho-fsave" in f and "Path on desk" not in f
    assert r["edits"] == [["/api/handoff/machines/desk/folders/app", {"default_branch": "trunk", "where": "worktree", "may": "plan", "budget_usd": 5, "hours": 2,
                                                                        "projects": [], "only_here": False, "allow": [], "model": None}]]
    assert r["toast"] == "Folder saved."
    assert r["kept"] == 0 and r["dels"] == 1 and "No folder yet." in r["after"] and "Nothing on the machine changes." in r["asked"]


def test_a_machine_switch_posts_its_route_and_nothing_else():
    r = _run(SETTINGS_PRE + r"""
out.html = shown(); const c0 = calls.length;
handoffInput({ type: 'change', target: { dataset: { hoOn: 'desk' }, checked: false } }); await settle();
out.calls = calls.slice(c0).map(c => [c.path, c.body]); out.after = shown();
""")
    assert 'data-ho-on="desk" checked' in r["html"] and 'data-ho-on="shelf" >' in r["html"] and "data-key" not in r["html"].split("homachines")[1]
    assert r["calls"] == [["/api/handoff/machines/desk/enabled", {"on": False}]]
    assert 'data-ho-on="desk" >' in r["after"] and "switched off here" in r["after"]


def test_the_old_file_line_is_drawn_when_the_file_still_lists_folders():
    r = _run(SETTINGS_PRE + r"""
out.html = shown();
""")
    h = r["html"]
    assert "Folders in the file are no longer read. Add them in Settings." in h and h.count("Folders in the file are no longer read.") == 1
    assert "Accepts Laptop." in h and "At most acting without asking" in h


def test_settings_machines_and_folders_are_drawn_as_text():
    r = _run(SETTINGS_PRE + r"""
const B = %s;
settings.handoff.machines = [MROW({ name: B, approvers: [{ id: 'x', label: B }], problem: B, file_folders: B, folders: [FOLDER({ key: B, path: B, repo: B, default_branch: B, allow: [B], model: B, projects: [B] })] })];
click(at('[data-ho-fadd]', { hoFadd: B })); hoff.checks = {};
draft.hoFolder.check = { path: B, res: { ok: true, path: B, remote_url: 'javascript:alert(1)' + B, default_branch: B, repo: B, clean: false } }; draft.hoFolder.path = B;
out.html = shown();
""" % json.dumps(BAD))
    h = r["html"]
    assert "<img" not in h and "&lt;img src=x onerror=alert(1)&gt;" in h and '" $&amp;' not in h
    assert not re.search(r'href="', h)
    # every interpolation of Settings' new markup is escaped, or a condition, a fixed piece or markup built of escaped pieces
    # the fix pass: the orphans' list (a folder of a machine the file no longer names) is markup whose every value is esc()'d
    orphan_list = {x for x in _interpolations(_fn("machinesSettingsHtml")) if x.startswith("os.map(f =>")}
    assert len(orphan_list) == 1 and all(y.startswith("esc(") for y in re.findall(r"\$\{([^}]*)\}", next(iter(orphan_list))))
    safe = {"keys.map(k => `<li><b>${esc(k.label)}</b> <span class=\"hint\">${esc(String(k.added_at || '').slice(0, 10))}</span> <button class=\"btn small\" data-ho-pkdel=\"${esc(k.id)}\">${esc(w.remove)}</button></li>`).join('')",
            "off ? ' disabled' : ''", "list", "add", "line ? `<p class=\"hint hopkline\" role=\"status\">${esc(line)}</p>` : ''", "block",
            "good ? '' : ' warn'", "r && r.warn ? ' · ' + esc(r.warn) : ''", "ck.ok ? '' : ' warn'", "ready", "m.off ? '' : 'checked'", "lines.join('')", "fl",
            "adding ? '' : `<button class=\"btn small\" data-ho-fadd=\"${esc(name)}\">${esc(w.addFolder)}</button> `",
            "ms.length ? ms.map(one).join('') : `<p class=\"hint\">${esc(w.noMachines)}</p>`",
            "k", "list.map(x => `<option value=\"${esc(x)}\"${x === cur ? ' selected' : ''}>${esc(words[x] || x)}</option>`).join('')", "x === cur ? ' selected' : ''",
            "id", "extra", "box('path', 'hof-path', w.pathOn.replace('{machine}', () => name), '')", "ck && ck.busy ? ' disabled' : ''",
            "res.remote_url ? `<div class=\"hint code hogot\">${esc(res.remote_url)}</div>` : ''", "models",
            "f.busy ? ' disabled' : ''", "top", "sel('where', w.where, where, d.wheres)", "sel('may', w.may, may, d.mays)",
            "box('budget', 'hof-budget', w.capBox, ' inputmode=\"decimal\"')", "box('hours', 'hof-hours', w.hoursBox, ' inputmode=\"decimal\"')",
            "box('projects', 'hof-projects', w.projects, '')", "f.only_here ? 'checked' : ''", "f.more ? 'true' : 'false'", "more",
            "f.line ? `<div class=\"hint warn\" role=\"status\">${esc(f.line)}</div>` : ''", "save",
            "e['handoff.enabled'] === true ? 'checked' : ''", "ho.enabled_problem ? `<div class=\"hint warn\">${esc(ho.enabled_problem)}</div>` : ''",
            "orphans"} | orphan_list
    loose = [x for n in ("passkeysSettingsHtml", "machinesSettingsHtml", "folderFormHtml", "handoffSettingsHtml") for x in _interpolations(_fn(n))
             if not x.startswith("esc(") and x not in safe]
    assert loose == []
    # a field key interpolated in the form is one of the fixed names the form passes, never a value
    assert set(re.findall(r"(?:sel|box)\('(\w+)'", _fn("folderFormHtml"))) == {"path", "where", "may", "budget", "hours", "projects", "model", "modelPick", "default_branch"}


# --- the fix pass of the whole-stage review ---------------------------------------------------------------------------------

def test_an_incomplete_summary_offers_refuse_only():
    """FIX 4: Approve is offered only when the machine's summary holds the path, the remote, the default branch, where, may,
    the hours and the prompt's hash, each of its type, and the hash is the card's; else "The machine's answer is incomplete."
    with Refuse only."""
    r = _run(r"""
const draw = sm => { handoffTake(HA({ approval: AP({ summary: sm }) }), 1); return promptCardFor(PCARD(), true); };
const base = AP().summary;
out.whole = draw(base);
out.missing = {};
for (const k of ['path', 'remote_url', 'default_branch', 'where', 'may', 'hours', 'prompt_sha256']) {
  const sm = Object.assign({}, base); delete sm[k]; out.missing[k] = draw(sm);
}
out.typed = { hours: draw(Object.assign({}, base, { hours: '4' })), where: draw(Object.assign({}, base, { where: 'anywhere' })),
  path: draw(Object.assign({}, base, { path: 7 })), empty: draw({}) };
""")
    assert 'data-ho-act="approve"' in r["whole"] and "incomplete" not in r["whole"]
    for k, html in list(r["missing"].items()) + list(r["typed"].items()):
        assert "The machine&#39;s answer is incomplete." in html or "The machine's answer is incomplete." in html, k
        assert 'data-ho-act="approve"' not in html and 'data-ho-act="refuse"' in html, k


def test_the_path_is_drawn_as_it_is_and_the_read_mark_is_in_the_block():
    """FIX 4: a path, a remote and an allow entry are drawn in an element that keeps white space (two spaces stay two), and
    the read mark (Factotum's own words) is in the approval block."""
    r = _run(r"""
const sm = Object.assign({}, AP().summary, { path: '/home/u/a  b', remote_url: 'git@example.org:o/two  spaces.git', allow: ['npm  test'] });
handoffTake(HA({ mark: 'two mails', approval: AP({ summary: sm }) }), 1); out.html = promptCardFor(PCARD(), true);
""")
    h = r["html"]
    block = h[h.index('class="hoapprove"'):]
    assert '<span class="hoval hoexact">/home/u/a  b</span>' in block and "two  spaces.git</span>" in block
    assert '<code class="hoexact">npm  test</code>' in block
    assert "Drafted after reading two mails." in block
    css = (Path(__file__).resolve().parent.parent / "factotum" / "web" / "app.css").read_text()
    assert re.search(r"\.hoexact\s*\{\s*white-space:\s*pre-wrap;", css)


def test_a_request_past_its_time_is_read_again_every_15_seconds():
    """7c: between the request's expiry and the server's lapse the block says the time has passed (Refuse only) and the page
    reads the hand-off again every 15 s until it is a draft; otherwise every 20 s."""
    r = _run(r"""
const now = Date.now();
out.past = handoffWatchMs([HA({ approval: AP({ expires_at: new Date(now - 1000).toISOString() }) })], now);
out.live = handoffWatchMs([HA()], now);
out.running = handoffWatchMs([H({ state: 'running' })], now);
""")
    assert (r["past"], r["live"], r["running"]) == (15000, 20000, 20000)
    assert "handoffWatchMs(" in _fn("handoffWatch")


def test_orphaned_folders_are_listed_with_remove():
    """FIX 5: the folders of a machine the file no longer names are listed under their own heading, as text, each with
    Remove, which sends DELETE with the stored machine text."""
    r = _run(SETTINGS_PRE + r"""
settings.handoff.orphans = [{ machine: 'gone<b>box', key: 'old', path: '/home/u/old  one' }];
out.html = shown();
confirmAnswer = true; click(at('[data-ho-fdel]', { hoM: 'gone<b>box', hoK: 'old' })); await settle();
out.dels = calls.filter(c => /\/folders\/old$/.test(c.path)).map(c => c.path);
""")
    h = r["html"]
    assert "Folders of a machine the file no longer names" in h and "gone&lt;b&gt;box" in h and "gone<b>box" not in h
    assert 'data-ho-fdel data-ho-m="gone&lt;b&gt;box" data-ho-k="old"' in h and "/home/u/old  one" in h
    assert r["dels"] == ["/api/handoff/machines/gone%3Cb%3Ebox/folders/old"]


# ---------- the fix round after the owner's first real hand-offs (2026-11-26) ----------

def test_readiness_is_said_with_its_age_and_not_checked_only_when_never_asked():
    """Item 2: a machine's last answer is drawn with its age ("ready · checked 3 min ago", or its not-ready sentence with
    its age), on the card's machine picker and in Settings (the machine and each folder); "not checked yet" only when this
    service never asked that machine."""
    r = _run(r"""
const now = Date.now(), ago = ms => new Date(now - ms).toISOString();
out.words = { min: handoffReadyWords({ ok: true, checked_at: ago(180000) }, now, HANDOFF_WORD), why: handoffReadyWords({ ok: false, why: 'Claude Code is not signed in on desk.', checked_at: ago(7200000) }, now, HANDOFF_WORD),
  now: handoffReadyWords({ ok: true, checked_at: ago(5000) }, now, HANDOFF_WORD), hour: handoffReadyWords({ ok: true, checked_at: ago(3700000) }, now, HANDOFF_WORD),
  days: handoffReadyWords({ ok: true, checked_at: ago(3 * 86400000) }, now, HANDOFF_WORD), none: handoffReadyWords(null, now, HANDOFF_WORD), bad: handoffReadyWords({ ok: true, checked_at: 'x' }, now, HANDOFF_WORD) };
handoffTake(H({ machines: [MLAP, MDESK({ ready: { ok: true, why: null, warn: null, limits: LIMITS, checked_at: ago(180000) } }), MSHELF] }), 1);
out.card = promptCardFor(PCARD(), true);
const ST = { effective: { 'handoff.enabled': true }, handoff: { enabled_problem: null, machines: [
  MROW({ ready: { ok: true, why: null, warn: null, limits: LIMITS, checked_at: ago(180000) }, folders_ready: { app: { ok: false, why: 'The app folder on desk is not ready.', checked_at: ago(600000) } } }),
  MROW({ name: 'spare', ready: null, limits: null, approvers: [], folders: [] })] } };
out.settings = handoffSettingsHtml(ST, {}, HANDOFF_WORD);
""")
    w = r["words"]
    assert w == {"min": "ready · checked 3 min ago", "why": "Claude Code is not signed in on desk. · checked 2 hours ago", "now": "ready · checked just now",
                 "hour": "ready · checked 1 hour ago", "days": "ready · checked 3 days ago", "none": "not checked yet", "bad": "ready"}
    assert '<option value="desk">desk · ready · checked 3 min ago</option>' in r["card"]
    st = r["settings"]
    assert "ready · checked 3 min ago" in st and "The app folder on desk is not ready. · checked 10 min ago" in st
    assert st.count("not checked yet") == 1      # the spare machine only, never asked
    assert "handoffReadyWords" in _fn("machinesSettingsHtml") and "notChecked" not in _fn("machinesSettingsHtml")


def test_a_fresh_check_is_asked_in_the_background_on_opening_and_at_most_once_a_minute():
    """Item 2: Settings → Hand-off opened and a draft card's own page opened each ask the Check now route for a fresh check of
    its machines in the background, one request per machine, none while one is out, never more often than once a minute per
    machine from this page, and draw again with the answer (the drafts on that machine read again). Today and a compact card
    ask nothing; a machine switched off, with a problem or for copying only is not asked."""
    r = _run(r"""
settings = { effective: { 'handoff.enabled': true }, handoff: { enabled_problem: null, machines: [MROW(), MROW({ name: 'laptop', off: true }), MROW({ name: 'shelf', route: 'copy', problem: 'shelf is for copying only.' })] } };
const checks = () => hoCalls(/\/check$/).map(c => c[0]);
// Today and a compact card: no check
await drawn(false); out.compact = checks().length;
// Settings opened: drawn, then the check after the draw
handoffSettingsHtml(settings, hoff.checks, HANDOFF_WORD); out.atDraw = checks().length;
fireTimers(); await settle(); out.opened = checks();
handoffSettingsHtml(settings, hoff.checks, HANDOFF_WORD); fireTimers(); await settle(); out.again = checks().length;      // still open: no second check
hoffMore.setOpen = false; handoffSettingsHtml(settings, hoff.checks, HANDOFF_WORD); fireTimers(); await settle(); out.within = checks().length;      // left and opened within the minute
hoSkew += 61000; hoffMore.setOpen = false; handoffSettingsHtml(settings, hoff.checks, HANDOFF_WORD); fireTimers(); await settle(); out.later = checks().length;
// one at a time: a check on its way is not asked again
hoCheck = () => later('/check'); hoSkew += 61000; handoffAutoCheck('desk'); handoffAutoCheck('desk'); await settle(); out.busy = checks().length;
pending['/check'][0]({ name: 'desk', ready: { ok: true, why: null, warn: null, limits: LIMITS, checked_at: new Date().toISOString() }, folders: {} }); await settle();
// the card's page opened: its machines asked, the draft read again with the answer
hoCheck = name => ({ name, ready: { ok: true, why: null, warn: null, limits: LIMITS, checked_at: 'now' }, folders: {} });
hoSkew += 61000; hoByCard = id => H(); const g0 = hoCalls(/^\/api\/handoffs\/3$/).length, k0 = checks().length;
handoffCardRead(21); await settle(); await settle();
out.page = checks().slice(k0); out.reread = hoCalls(/^\/api\/handoffs\/3$/).length - g0;
// a sent card's page asks nothing
hoSkew += 61000; hoByCard = id => H({ state: 'running' }); const k1 = checks().length; handoffCardRead(21); await settle(); out.sent = checks().length - k1;
""")
    assert r["compact"] == 0 and r["atDraw"] == 0
    assert r["opened"] == ["/api/handoff/machines/desk/check"] and r["again"] == 1 and r["within"] == 1 and r["later"] == 2
    assert r["busy"] == 3
    assert r["page"] == ["/api/handoff/machines/laptop/check", "/api/handoff/machines/desk/check"] and r["reread"] >= 1
    assert r["sent"] == 0
    assert "const HOFF_SETTLE_MS = 600, HOFF_LIVE_MS = 30000, HOFF_CHECK_MS = 60000;" in JS
    assert "hoffMore.setOpen = false" in _fn("render") and "handoffCheckDraft(h)" in _fn("handoffCardRead")


def test_a_plan_draft_can_be_raised_to_act_when_the_machine_allows_it():
    """Item 3: a draft made under a folder's old default (plan) offers on its full card everything the machine's last known
    limits allow (act included), however old that answer; with no answer known yet the card says it is asking (or that it
    is not known) instead of offering its own values in silence. Raising it puts the new settings first (PUT), then the
    confirmation with them."""
    r = _run(r"""
const plan = { where: 'worktree', may: 'plan', budget_usd: 5, hours: 4 };
const old = new Date(Date.now() - 3 * 86400000).toISOString();
handoffTake(H({ settings: plan, machines: [MDESK({ ready: { ok: true, why: null, warn: null, limits: LIMITS, checked_at: old } })] }), 1);
out.known = promptCardFor(PCARD(), true);
handoffInput({ type: 'change', target: { dataset: { hoSet: 'may', hoId: '3' }, value: 'act' } });
click(hoBtn('send', 3, 'sha-1')); await settle();      // the settings put first; the prompt rebuilt, so it is read again
click(hoBtn('send', 3, 'sha-2')); await settle();
out.sent = calls.filter(c => /^\/api\/handoffs\/3(\/confirm)?$/.test(c.path) && c.body).map(c => [c.path, c.body]);
handoffSheetClose(); draft.hoSet = {};
handoffTake(H({ settings: plan, machines: [MDESK({ ready: null })] }), 1);
out.unknown = promptCardFor(PCARD(), true);
hoff.checks.desk = { busy: true }; out.asking = promptCardFor(PCARD(), true);
""")
    sel = lambda html, key: re.search(r'<select data-ho-set="%s"[^>]*>(.*?)</select>' % key, html).group(1)
    assert re.findall(r'value="(\w+)"', sel(r["known"], "may")) == ["plan", "edits", "act"] and 'value="plan" selected' in sel(r["known"], "may")
    assert "holim" not in r["known"]
    assert r["sent"][0][0] == "/api/handoffs/3" and r["sent"][0][1]["settings"]["may"] == "act"
    assert r["sent"][1][0] == "/api/handoffs/3/confirm" and r["sent"][1][1]["may"] == "act"
    assert re.findall(r'value="(\w+)"', sel(r["unknown"], "may")) == ["plan"]
    assert "What desk allows is not known yet, so only the card&#39;s own settings are offered." in r["unknown"] \
        or "What desk allows is not known yet, so only the card's own settings are offered." in r["unknown"]
    assert "Asking desk what it allows…" in r["asking"]


def test_pick_it_up_says_where_the_work_is_in_lines_to_copy():
    """Item 5: a card that was sent says where the work is, built from the hand-off's own fields only: the branch and the
    folder as they are on the machine, the line to continue the session there, the line to open that folder in VS Code (with
    the sentence that the session is listed there, for a worktree run), and for a worktree or branch run that ended the lines
    to see and land the work; each with Copy (the clipboard written first in the tap), on the full card and the compact one;
    a value a shell would read specially is shown and its line offered without Copy. Never on a draft, an awaiting card or a
    start that never happened."""
    r = _run(r"""
const RUN = extra => H(Object.assign({ state: 'running', machine: 'desk', path: '/home/u/src/app', default_branch: 'main', worktree: '/home/u/src/app/.claude/worktrees/factotum-h2',
  branch: 'worktree-factotum-h2', claude_session_id: '0b1c2d3e-0000-4000-8000-000000000001', sent_from: 'Phone', model: null }, extra || {}));
handoffTake(RUN(), 1); out.running = promptCardFor(PCARD({ state: 'accepted' }), true); out.compact = promptCardFor(PCARD({ state: 'accepted' }), false);
out.lines = handoffPickUpLines(RUN({ state: 'finished' }), HANDOFF_WORD);
out.branchRun = handoffPickUpLines(RUN({ state: 'stopped', settings: { where: 'branch', may: 'edits', budget_usd: 5, hours: 4 }, worktree: null, branch: 'factotum/h2' }), HANDOFF_WORD);
out.mainRun = handoffPickUpLines(RUN({ state: 'finished', settings: { where: 'main', may: 'edits', budget_usd: 5, hours: 4 }, worktree: null, branch: null }), HANDOFF_WORD);
out.none = ['draft', 'awaiting', 'discarded'].map(st => handoffPickUpLines(RUN({ state: st }), HANDOFF_WORD).length).concat([handoffPickUpLines(RUN({ state: 'failed', error: 'not_started' }), HANDOFF_WORD).length]);
// Copy: the line itself, first in the tap
handoffTake(RUN({ state: 'finished' }), 1); promptCardFor(PCARD({ state: 'accepted' }), true);
const o0 = ops.length;
click({ closest: s => s === '[data-ho-pu]' ? { dataset: { hoPu: '2', hoId: '3' } } : null }); out.copied = clips.slice(-1)[0]; out.order = ops.slice(o0);
// a path a shell reads specially: shown, its lines without Copy, never copied
const B = %s;
handoffTake(RUN({ state: 'finished', path: '/home/u/my app $(rm -rf ~)', worktree: '/home/u/my app $(rm -rf ~)/.claude/worktrees/factotum-h2' }), 1);
out.unsafe = promptCardFor(PCARD({ state: 'accepted' }), true); const k0 = clips.length;
click({ closest: s => s === '[data-ho-pu]' ? { dataset: { hoPu: '1', hoId: '3' } } : null }); out.unsafeCopies = clips.length - k0;
handoffTake(RUN({ machine: B, branch: B, path: B, worktree: B, default_branch: B, claude_session_id: B }), 1);
out.hostile = promptCardFor(PCARD({ state: 'accepted' }), true);
""" % json.dumps(BAD))
    run = r["running"]
    assert "Pick it up on desk" in run and "claude --resume" in run
    assert '<code class="hoexact">worktree-factotum-h2</code>' in run and '<code class="hoexact">/home/u/src/app/.claude/worktrees/factotum-h2</code>' in run
    assert "cd /home/u/src/app/.claude/worktrees/factotum-h2 &amp;&amp; claude --resume 0b1c2d3e-0000-4000-8000-000000000001" in run
    assert "code /home/u/src/app/.claude/worktrees/factotum-h2" in run and "lists the session there, not at the repository" in run
    assert "git -C" not in run and run.count("data-ho-pu=") == 4      # running: no log or merge yet
    assert "Pick it up on desk" in r["compact"] and "claude --resume" in r["compact"]
    texts = [x["text"] for x in r["lines"]]
    assert texts[-2:] == ["git -C /home/u/src/app log --oneline main..worktree-factotum-h2", "git -C /home/u/src/app merge worktree-factotum-h2"]
    assert all(x["safe"] for x in r["lines"])
    b = [x["text"] for x in r["branchRun"]]
    assert b[1] == "/home/u/src/app" and b[2].startswith("cd /home/u/src/app && claude --resume") and b[-1] == "git -C /home/u/src/app merge factotum/h2"
    assert not any(x["note"] for x in r["branchRun"])
    assert [x["text"] for x in r["mainRun"]][0] == "/home/u/src/app" and not any("git -C" in x["text"] for x in r["mainRun"])
    assert r["none"] == [0, 0, 0, 0]
    assert r["copied"] == "cd /home/u/src/app/.claude/worktrees/factotum-h2 && claude --resume 0b1c2d3e-0000-4000-8000-000000000001" and r["order"][0] == "clipboard"
    u = r["unsafe"]
    assert "my app $(rm -rf ~)" in u and "Type it by hand" in u and r["unsafeCopies"] == 0
    assert u.count("data-ho-pu=") == 1      # the branch alone is safe to copy
    h = r["hostile"]
    assert "<img" not in h and "&lt;img src=x onerror=alert(1)&gt;" in h and not re.search(r'href="(?!/t/\d+"|/c/\d+")', h)
    loose = [x for n in ("handoffPickUpHtml",) for x in _interpolations(_fn(n)) if not x.startswith("esc(")]
    assert loose == ["lines.map(row).join('')"]
    inner = re.findall(r"\$\{([^{}]*)\}", _fn("handoffPickUpHtml"))      # the row's own: every value through esc
    assert inner and [x for x in inner if not x.startswith("esc(")] == ["lines.map(row).join('')"], inner
    assert "md(" not in _fn("handoffPickUpHtml") and "href" not in _fn("handoffPickUpHtml")


def test_the_model_is_shown_wherever_a_runs_settings_are():
    """Item 6: the model a run will use on the compact card's facts, the full card (read only: the folder's), a sent card,
    Settings' folder rows and the approval block ("the machine's default model" when the folder names none); in the folder
    forms a picker above More (the machine's default, the three names, Another… with its box), the allow list under More."""
    r = _run(SETTINGS_PRE + r"""
handoffTake(H({ machines: [MDESK({ model: 'opus' })] }), 1);
out.compact = promptCardFor(PCARD(), false); out.full = promptCardFor(PCARD(), true);
handoffTake(H({ machines: [MDESK()] }), 1); out.fullDefault = promptCardFor(PCARD(), true);
handoffTake(HA({ approval: AP({ summary: Object.assign({}, AP().summary, { model: null }) }) }), 1); out.approval = promptCardFor(PCARD(), true);
settings.handoff.machines = [MROW({ folders: [FOLDER({ model: 'haiku' })] })];
out.row = shown();
click(at('[data-ho-fadd]', { hoFadd: 'desk' })); out.form = shown();
handoffInput({ type: 'change', target: { dataset: { hof: 'modelPick' }, value: 'other' } }); out.other = shown();
handoffInput({ type: 'input', target: { dataset: { hof: 'path' }, value: '/home/u/src/other' } });
click(at('[data-ho-fcheck]', {})); await settle();
handoffInput({ type: 'input', target: { dataset: { hof: 'model' }, value: 'claude-sonnet-9' } });
click(at('[data-ho-fsave]', {})); await settle(); out.addOther = hoCalls(/\/folders$/).slice(-1)[0][1].model;
click(at('[data-ho-fadd]', { hoFadd: 'desk' })); handoffInput({ type: 'input', target: { dataset: { hof: 'path' }, value: '/home/u/src/other' } });
click(at('[data-ho-fcheck]', {})); await settle(); handoffInput({ type: 'change', target: { dataset: { hof: 'modelPick' }, value: 'opus' } });
click(at('[data-ho-fsave]', {})); await settle(); out.addOpus = hoCalls(/\/folders$/).slice(-1)[0][1].model;
settings.handoff.machines = [MROW({ folders: [FOLDER({ model: 'claude-x-1' })] })];
click(at('[data-ho-fedit]', { hoM: 'desk', hoK: 'app' })); out.editOther = { pick: draft.hoFolder.modelPick, html: shown() };
click(at('[data-ho-fsave]', {})); await settle(); out.editSaved = calls.filter(c => /\/folders\/app$/.test(c.path) && c.body).slice(-1)[0].body.model;
""")
    assert "4 hours · model opus" in r["compact"] and 'class="acfacts homodel"><span class="holbl">Model</span> opus' in r["full"]
    assert "the machine&#39;s default model" in r["fullDefault"] or "the machine's default model" in r["fullDefault"]
    assert "Model</span> <span class=\"hoval\">the machine" in r["approval"]
    assert "4 hours · model haiku" in r["row"]
    f = r["form"]
    m = re.search(r'<select data-hof="modelPick">(.*?)</select>', f).group(1)
    assert re.findall(r'value="([\w-]*)"', m) == ["", "sonnet", "haiku", "opus", "other"] and "The machine&#39;s default" in m or "The machine's default" in m
    assert 'id="hof-model"' not in f and f.index('data-hof="modelPick"') < f.index("data-ho-fmore")
    assert 'id="hof-model"' in r["other"]
    assert r["addOther"] == "claude-sonnet-9" and r["addOpus"] == "opus"
    assert r["editOther"]["pick"] == "other" and 'value="claude-x-1"' in r["editOther"]["html"] and r["editSaved"] == "claude-x-1"
