// Review aloud for twenty minutes in Chromium, for tools/aloud_soak.py (run by it; by hand only for a check).
//
//   node tools/aloud_soak.mjs --base http://127.0.0.1:8751 --clips CLIPS.json --minutes 20 --sentences N --out PAGE.json
//                             --spend SPEND.json --ceiling USD --turn-worst USD [--min-words N] [--first-word WORD]
//                             [--shots DIR] [--real-audio 1] [--dry-sentences 1] [--heap-snapshots DIR] [--playwright DIR] [--chromium PATH]
//
// With --sentences above 0, before every sentence AND every spoken answer of --min-words words or more (what the server could
// hand to Claude when it does not match), it reads SPEND.json (aloud_soak.py rewrites it every 2 s from the copy's runs) and
// sends nothing once the counted sum plus --turn-worst would pass --ceiling, or when the file cannot be believed (`gate`, fails
// closed); a refused answer is replaced by a one-word one. --first-word (aloud_soak.py --check-gate only) is the first answer. Every
// finding (a state the timeline did not ask for, a word not heard or not understood, a refusal) fails the run in aloud_soak.py.
// Importing this file runs nothing: the pure checks (`allLive`, `newestLive`, `allEnded`, `gate`, and since 2026-11-24
// `screenKind`, `itemInFront`, `sentenceOk`, `everySentAtItem`, `outsidePanel`, `saysNothingToAdd`) can be tried alone, and
// tests/test_aloud_soak_tool.py does, in node.
//
// Fixed 2026-11-24 (stage 2B, task 2), before the page changes:
// - The sentences are sent only with an item in front. Before each one the driver reads the screen and brings an item in front
//   the way the owner would: at the checkpoint it says "keep going", on a group or a settled item "next", to a question "no",
//   from the end screen it looks again from the start; it waits up to 90 s, and a sentence with no item in front is a failed
//   check ("sentence i: an item in front") and is never sent. Each sentence's turn records the screen it was sent on, and
//   "every sentence was sent with an item in front" is a check. (In stage 2A all five fell on the checkpoint.)
// - --dry-sentences can pass: each sentence's check is `sentenceOk(turn, true)`: answered by the server without Claude, and the
//   bar back; aloud_soak.py adds that no run row of kind aloud-turn was written.
// - Chromium's listener figure is taken outside #panel on live targets (`outsidePanel`): at each sample the listeners on
//   #panel's descendants (DOMDebugger.getEventListeners, depth -1, pierce, less #panel's own: fix round 3) and those on nodes no longer in the page
//   (Runtime.queryObjects on EventTarget.prototype, after the forced GC) are kept beside JSEventListeners, with the listeners
//   on targets that are not nodes by kind as information. The whole-page figure
//   follows which Review card is drawn (129 against 76 in stage 2A) and stays in the report as information.
// - A reply that says "Nothing to add" (the say answer's reply, the reply route's sentences) is a finding.
//
// Fix round 1 (2026-11-24, the review of Task 2): with --sentences above 0 every answer that could reach Claude (two words or
// more) and every sentence passes the dollar gate READ JUST BEFORE IT IS SENT (`admit`, synchronous, then the send on the next
// line; a sentence's gate after `toItem` brought its item in front), and a say seen handed to Claude that the spend file does
// not count yet is a turn still running, counted at its worst too, so two model turns never share one admission; before a
// sentence the checkpoint is answered "yes" when sentences are on (one word: never Claude's) and a group "one by one" (the
// matcher's own words), and a run that never sees a single item names that a tool limitation (`wordBefore`, `toItem`); the
// detached count is the pure `tally`, run in the page; the gate's records say whether each was sent.
//
// One phone-sized page (390×844, touch) on /review. Its microphone is this script's: an init script replaces
// navigator.mediaDevices.getUserMedia with the stream of a MediaStreamAudioDestinationNode on an AudioContext of its own
// (a -60 dBFS noise floor under everything), and window.__soak.say(name) plays one of CLIPS (the reading voice's WAVs, base64)
// into it, so the page's real detector and the server's real ear hear what is said. The same init script counts, from
// outside the page's closure: timers outstanding (setTimeout / setInterval set, minus fired and cleared, by the line that set
// them), listeners added minus removed (by target kind and type; `once` and `signal` honoured), navigator.wakeLock.request
// calls and their sentinels' release (the native lock when it answers, a stub sentinel when it refuses), getUserMedia calls,
// and the bar's state sampled every 500 ms (transitions only). document.visibilityState / hidden are overridable
// (window.__soak.setHidden) and `visibilitychange` is dispatched; __soak.lose() dispatches `ended` on the live tracks;
// __soak.tracks() reports every stream's readyState. The soak's own sampler and its own listeners use the original functions,
// so they are not counted.
//
// The timeline (minutes scaled by --minutes / 20; the timed checks keep their real lengths): answers by spoken words from the
// start, the clip chosen by what the screen shows and said only when the bar says Listening… or Yes or no?; at 4, the
// sentences (up to four typed in the typed box, the fifth spoken), each with an item in front and no question standing; at 7, Pause for 70 s, then Resume; at 10, hidden for 20 s,
// shown, Resume; at 12, the microphone lost, Resume; at 14, silence for 130 s, Resume; answers to the end; Stop. Never Apply:
// a question about applying is answered No, the end screen is looked at again from the start, nothing else touches the tray.
//
// stdout carries one JSON line per mark ({"mark": "session"|"stop"|"done", …}); notes go to stderr; PAGE.json gets the
// whole record (checks, turns, transitions, snapshots, console errors). The page talks only to --base: any other request is
// aborted, so nothing touches the network but the dev server.
import { readFileSync, writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { join, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

function args(argv) {
  const a = {};
  for (let i = 0; i < argv.length; i += 2) {
    if (!argv[i].startsWith('--')) throw new Error(`unexpected ${argv[i]}`);
    a[argv[i].slice(2)] = argv[i + 1];
  }
  for (const k of ['base', 'clips', 'out']) if (!a[k]) throw new Error(`--${k} is required`);
  return a;
}

const note = s => process.stderr.write(`aloud_soak.mjs ${new Date().toTimeString().slice(0, 8)}: ${s}\n`);
const mark = o => process.stdout.write(JSON.stringify(o) + '\n');
const sleep = ms => new Promise(ok => setTimeout(ok, ms));
// Every interval the driver measures is on the monotonic clock: this machine's wall clock steps 12.8 s now and then.
const now = () => performance.timeOrigin + performance.now();

// What the brief's sentences are: information only, never a change.
const TYPED = ['what is this task about', 'when is it due', 'what is it linked to', 'is its date firm'];
export const SPOKEN = 'sentence';                       // the clip "What does the latest mail on this say?"
// The answers, in turn, on an item; one the item does not offer is "next".
export const CYCLE = ['keep', 'next', 'done', 'keep', 'later friday', 'next', 'drop', 'undo', 'keep', 'next'];
const LIVE_SAY = ['st-listening', 'st-asking'];
const MIC_LOST = 'The microphone stopped: tap Resume to listen again.';      // app.js ALOUD_MIC.lost
const PAUSED_SAID = 'paused';                                                   // the speak name of "Review aloud paused. Tap Resume to go on."
const READING_STUCK_MS = 90000;                // no item's reading takes this long: the loop records it and taps Next, as the owner would
const SAY_AFTER_MS = 1800;                       // after Listening… appears: past the 400 ms echo tail and the server's 1500 ms echo guard
const STALE_SPEND_MS = 30000;                    // a spend file older than this (or over 15 s ahead: the wall clock steps) is not believed

// --- pure checks, exported so they can be tried alone (fix round 1: none passes on an empty list) ---------------------------
// Every track of one stream live; an empty list (no stream, no track) is not "held".
export function allLive(list) { return Array.isArray(list) && list.length > 0 && list.every(x => x === 'live'); }
// The newest stream's tracks all live.
export function newestLive(streams) { return Array.isArray(streams) && streams.length > 0 && allLive(streams[streams.length - 1]); }
// Every track of every stream ended; no stream, or a stream with no track, is not "let go".
export function allEnded(streams) { return Array.isArray(streams) && streams.length > 0 && streams.every(t => Array.isArray(t) && t.length > 0 && t.every(x => x === 'ended')); }
// The dollar gate before each sentence. aloud_soak.py rewrites the spend file every 2 s from the copy's runs (a Claude row with
// no cost counted at the product's $0.25 floor). It fails closed: unreadable, no figure, an error, stale, no ceiling, or a sum
// that one more turn's worst case would take past the ceiling all refuse.
// --- the pure checks of 2026-11-24 (stage 2B, task 2): what the driver sees, a sentence, the listener figure -----------------
// The kind of screen in front, from what `look` read in the DOM (structure only, never a task's words): the checkpoint
// (.rvcheck), the end or a finished pass (.finish h2), a group (.card.group), an item that left the queue (.card.settled), an
// item (a task's card, or a suggestion card: .card[data-sugg]), or nothing of these (loading, another tab).
export function screenKind(look) {
  if (!look || typeof look !== 'object') return 'other';
  if (look.check) return 'checkpoint';
  if (look.end || look.fin) return 'end';
  if (look.item === 'group') return 'group';
  if (look.item === 'task' || look.item === 'card') return 'item';
  return look.item === 'settled' ? 'settled' : 'other';
}
// An item in front: a task's card or a suggestion card, not the checkpoint, the end, a group or a settled item. Whether a
// question stands is asked apart (`look.q`): a sentence waits for both.
export function itemInFront(look) { return screenKind(look) === 'item'; }
// A sentence's check. With dry false (a paid run): it went to Claude (the say answer's `claude`), Answering came, and the bar
// came back to listening. With dry true (--dry-sentences, sentences off on the copy): it reached the server as a turn and was
// answered (the say answer came, with no `claude`), and the bar came back; Answering is never required, and a dry sentence that
// reached Claude fails. `claude` is null on a turn whose say answer never came.
export function sentenceOk(turn, dry) {
  if (!turn || typeof turn !== 'object') return false;
  if (turn.status !== undefined && turn.status !== 200) return false;
  if (dry) return turn.claude === false && !!turn.back && (turn.how === undefined || !!turn.how);
  return turn.claude === true && !!turn.answering && !!turn.back;
}
// Every sentence asked for was sent, and each with an item in front (its `screen` the kind `screenKind` read just before it).
export function everySentAtItem(turns, n) {
  const sent = (Array.isArray(turns) ? turns : []).filter(t => t && t.sentence);
  return n > 0 && sent.length === n && sent.every(t => t.screen === 'item');
}
// Chromium's JSEventListeners less the listeners on #panel's descendants and those on DOM nodes no longer in the page (alive after
// the forced GC): what lies outside the panel on live targets (window, document, the bar, <audio>, the tray, the microphone's
// tracks, the detector). The panel is rebuilt on every render, and the page keeps a replaced panel's nodes alive for a while
// (measured 2026-11-24: 31 then 51 listeners on such nodes, whatever was drawn before), so neither belongs in a leak figure.
// null when the total or the panel's count is missing, or when the detached count was asked for and could not be read.
export function outsidePanel(total, inPanel, detached) {
  const num = v => typeof v === 'number' && isFinite(v);
  if (!num(total) || !num(inPanel)) return null;
  if (detached === undefined) return total - inPanel;
  return num(detached) ? total - inPanel - detached : null;
}
// A reply's sentences (a say answer's `reply`, the reply route's `sentences`) said "Nothing to add": never spoken in Review mode.
export function saysNothingToAdd(list) {
  return Array.isArray(list) && list.some(x => x && typeof x.text === 'string' && /nothing to add/i.test(x.text));
}

// The word the driver says before a sentence to bring an item in front, as the owner would (fix round 1, 2026-11-24): at the
// checkpoint "keep going", or with sentences on ("paid": --sentences above 0) the plain "yes" the matcher takes there as Keep going
// (aloud/match.py: at the checkpoint a YES word continues), one word, which never reaches Claude; "no" to a question; on a group
// the matcher's own "one by one" (match.COMMANDS one_by_one), which it takes only while the group offers Keep all (the card's
// data-opt "keep_all": some member undecided), once per group (`tried`), else "next"; "next" on a settled item;
// null on anything else (an item, the end, nothing drawn).
export function wordBefore(look, paid, tried) {
  const kind = screenKind(look);
  if (kind === 'checkpoint') return paid ? 'yes' : 'keep going';
  if (look && (look.q || look.st === 'asking')) return 'no';
  if (kind === 'group') return tried || !(look && Array.isArray(look.opts) && look.opts.includes('keep_all')) ? 'next' : 'one by one';
  if (kind === 'settled') return 'next';
  return null;
}
// Whether an answer could reach Claude and so must pass the dollar gate just before it is said: only with sentences asked for
// (--sentences above 0), and only an answer of at least turns.MIN_WORDS words (a shorter voice turn the matcher does not take is
// never handed to Claude). A sentence is always gated (typed, it goes to Claude whatever its length).
// Fix round 2 (2026-11-24): every word the driver says comes from these pure choosers, so a test can run them over every kind
// of screen and hold each word to the clips the soak's microphone can play (aloud_soak.py CLIPS).
// Whether the screen offers what a word answers (`look.opts`: the Review card's data-opt ids).
export function offeredOn(w, look) {
  const o = (look && Array.isArray(look.opts)) ? look.opts : [];
  if (w === 'next' || w === 'undo') return true;
  if (w === 'keep') return o.includes('keep') || o.includes('keep_all');
  if (w === 'later friday') return o.includes('later') || o.some(x => x.startsWith('until:'));
  return o.includes(w);
}
// The answering loop's word and its next state ({cyc, yn, afterSentence, firstWord}): "keep going" at the checkpoint; to a
// question "no" when it asks to apply or a sentence was just sent, else yes and no in turn; --first-word once; else the CYCLE,
// "next" for a word the screen does not offer.
export function answerWord(look, st) {
  let { cyc = 0, yn = 0, afterSentence = false, firstWord = '' } = st || {};
  let word;
  if (look && look.check) word = 'keep going';
  else if (look && look.st === 'asking') word = (look.q && /apply/i.test(look.q)) || afterSentence ? 'no' : (yn++ % 2 === 0 ? 'yes' : 'no');
  else if (firstWord) { word = firstWord; firstWord = ''; }
  else { word = CYCLE[cyc++ % CYCLE.length]; if (!offeredOn(word, look)) word = 'next'; }
  return { word, cyc, yn, firstWord };
}
// What is said instead of an answer the dollar gate refused: one word, never Claude's ("yes" at the checkpoint, Keep when
// offered, else Next); before a sentence, Next.
export function insteadOf(look) { return look && look.check ? 'yes' : offeredOn('keep', look) ? 'keep' : 'next'; }
export const BEFORE_INSTEAD = 'next';
// The word before a sentence and the groups already answered "one by one" (a new Set; the one given is not changed), N3.
export function toItemWord(look, paid, tried) {
  const kind = screenKind(look), done = new Set(tried || []);
  const gkey = kind === 'group' ? String((look && look.key) || 'group') : '';
  const word = wordBefore(look, paid, kind === 'group' && done.has(gkey));
  if (word === 'one by one') done.add(gkey);
  return { word, tried: done };
}
// Whether a single item (a task's card, a suggestion card, or one that left the queue) was drawn: what `toItem` needs to have
// seen before a run that never sent a sentence is a fault of the page rather than the tool's reach, N2.
export function sawAnItem(look) { return ['item', 'settled'].includes(screenKind(look)); }
// Where one listener's target lies, for the init script's exact count (fix round 3, 2026-11-24): `detached` a DOM node no
// longer in the page; `inside` a node the panel DRAWS (a descendant of #panel, rebuilt by every render, so its count follows the
// screen); `outside` anything else: window, document, the body, the bar, <audio>, a track, and #panel ITSELF, which render()
// never replaces (wire() delegates on it), so a listener added to it again and again is a leak and must be counted. `t` is
// {node, connected, isPanel, inPanel}. The init script runs this very function (its source is put in the script).
export function placeOf(t) {
  if (!t || !t.node) return 'outside';
  if (t.connected === false) return 'detached';
  return t.inPanel && !t.isPanel ? 'inside' : 'outside';
}
// The listeners DOMDebugger.getEventListeners returns on #panel's subtree (depth -1) less those on #panel itself: what the
// panel draws (fix round 3). Each listener names its node by `backendNodeId`; null when the panel's own id is not known.
export function panelDescendants(listeners, panelId) {
  if (!Array.isArray(listeners) || typeof panelId !== 'number') return null;
  return listeners.filter(l => !(l && l.backendNodeId === panelId)).length;
}
export function needsGate(word, nSent, minWords) {
  return nSent > 0 && String(word || '').split(/\s+/).filter(Boolean).length >= minWords;
}
// What lies on the targets Chromium counts, from the entries the page sample reads (one per target with listeners: `node` a DOM
// node or not, `connected` its isConnected, `n` its listeners, `kind` its constructor's name): `n` the listeners on DOM nodes
// that are NO LONGER in the page (never a connected node: counting those would subtract live listeners and the outside check
// could no longer fail), `o` the non-node targets by kind. The page runs this very function (its source is sent with the sample).
export function tally(entries) {
  let n = 0; const o = {};
  for (const e of Array.isArray(entries) ? entries : []) {
    if (!e || typeof e.n !== 'number' || !(e.n > 0)) continue;
    if (e.node) { if (e.connected === false) n += e.n; }
    else { const k = e.kind || 'Other'; o[k] = (o[k] || 0) + e.n; }
  }
  return { n, o };
}

// The dollar gate (fix round 1: `claudeSent`, the says this run has seen handed to Claude so far; those the spend file's `turns`
// does not count yet are turns still running, each counted at `worst` too, so two model turns never share one admission).
export function gate(text, nowMs, ceiling, worst, claudeSent = 0) {
  let s;
  try { s = JSON.parse(text); } catch (_) { return { ok: false, why: 'the spend file could not be read' }; }
  if (!s || typeof s !== 'object') return { ok: false, why: 'the spend file holds nothing' };
  if (s.error) return { ok: false, why: 'the copy\'s runs could not be read: ' + String(s.error).slice(0, 120) };
  if (typeof s.counted_usd !== 'number' || !isFinite(s.counted_usd) || typeof s.written_ms !== 'number') return { ok: false, why: 'the spend file has no figure' };
  if (!(typeof ceiling === 'number' && isFinite(ceiling) && typeof worst === 'number' && isFinite(worst))) return { ok: false, why: 'no ceiling given' };
  const age = nowMs - s.written_ms;
  if (!(age >= -15000 && age <= STALE_SPEND_MS)) return { ok: false, why: 'the spend file is ' + Math.round(age / 1000) + ' s old' };
  const seen = typeof s.turns === 'number' && isFinite(s.turns) ? s.turns : 0;
  const running = Math.max(0, (Number(claudeSent) || 0) - seen);
  const more = worst * (1 + running);
  if (s.counted_usd + more > ceiling) return { ok: false, spent: s.counted_usd, why: s.counted_usd.toFixed(4) + ' USD counted' + (running ? `, ${running} turn(s) still running` : '') + ', and one more turn (up to ' + worst + ') could pass the ' + ceiling + ' USD ceiling' };
  return { ok: true, spent: s.counted_usd };
}

const INIT = String.raw`(() => {
  if (window.__soak) return;
  const placeOf = ${placeOf.toString()};
  const S = window.__soak = {};
  const oST = window.setTimeout, oCT = window.clearTimeout, oSI = window.setInterval, oCI = window.clearInterval;
  const live = new Map();
  S.set = 0; S.fired = 0; S.cleared = 0;
  const site = () => {
    const l = ((new Error().stack || '').split('\n')[3] || '').trim();
    return l.replace(/^at /, '').replace(/https?:\/\/[^/]+/, '').replace(/\?v=[^:)]+/, '').slice(0, 140);
  };
  window.setTimeout = function (fn, ms, ...rest) {
    const where = site();
    let id;
    id = oST.call(window, function () { if (live.delete(id)) S.fired++; if (typeof fn === 'function') return fn.apply(this, rest); }, ms);
    live.set(id, { kind: 'timeout', where }); S.set++;
    return id;
  };
  window.setInterval = function (fn, ms, ...rest) {
    const id = oSI.call(window, fn, ms, ...rest);
    live.set(id, { kind: 'interval', where: site() }); S.set++;
    return id;
  };
  window.clearTimeout = function (id) { if (live.delete(id)) S.cleared++; return oCT.call(window, id); };
  window.clearInterval = function (id) { if (live.delete(id)) S.cleared++; return oCI.call(window, id); };

  const oAdd = EventTarget.prototype.addEventListener, oRem = EventTarget.prototype.removeEventListener;
  const reg = new WeakMap();
  // Every listener added and not removed, as a tag holding its target WEAKLY and never the listener (a listener that closes over
  // its element would keep a detached element alive: the first twenty-minute run measured that, 2,525 of them, as heap). The
  // listener itself lives only in reg, a WeakMap on the target. Counted by target at a snapshot (a node not in the page is not).
  const every = new Set();
  S.added = 0; S.removed = 0;
  const kindOf = t => t === window ? 'Window' : t === document ? 'Document' : (t && t.constructor && t.constructor.name) || 'Other';
  const capOf = o => typeof o === 'boolean' ? o : !!(o && o.capture);
  const slot = (t, type, cap) => { let m = reg.get(t); if (!m) { m = new Map(); reg.set(t, m); } const k = type + '|' + cap; let s = m.get(k); if (!s) { s = new Map(); m.set(k, s); } return s; };
  EventTarget.prototype.addEventListener = function (type, l, o) {
    if (!l || (typeof l !== 'function' && typeof l !== 'object')) return oAdd.call(this, type, l, o);
    const cap = capOf(o), s = slot(this, String(type), cap);
    if (s.has(l)) return;
    const k = kindOf(this) + ':' + type;
    const sig = o && typeof o === 'object' ? o.signal : null;
    if (sig && sig.aborted) return;
    const tag = { k, ref: new WeakRef(this), node: typeof Node !== 'undefined' && this instanceof Node };
    const e = { tag };
    const gone = () => { if (s.get(l) === e) { s.delete(l); every.delete(tag); S.removed++; } };
    e.real = o && typeof o === 'object' && o.once ? function (ev) { gone(); return typeof l === 'function' ? l.call(this, ev) : l.handleEvent(ev); } : l;
    if (sig) oAdd.call(sig, 'abort', gone, { once: true });
    s.set(l, e); every.add(tag); S.added++;
    return oAdd.call(this, type, e.real, o);
  };
  EventTarget.prototype.removeEventListener = function (type, l, o) {
    if (!l) return oRem.call(this, type, l, o);
    const cap = capOf(o), m = reg.get(this), s = m && m.get(String(type) + '|' + cap), e = s && s.get(l);
    if (e) { s.delete(l); every.delete(e.tag); S.removed++; return oRem.call(this, type, e.real, o); }
    return oRem.call(this, type, l, o);
  };

  // The wake lock: every request and every release counted; the native sentinel when it is granted, a stub when it is not.
  const nat = navigator.wakeLock && navigator.wakeLock.request ? navigator.wakeLock.request.bind(navigator.wakeLock) : null;
  S.wake = { requests: 0, releases: 0, held: 0, native: !!nat, stubbed: 0 };
  const counted = s => { const r = s.release.bind(s); let done = false; s.release = async () => { if (!done) { done = true; S.wake.releases++; S.wake.held--; } return r(); }; return s; };
  const stub = () => { const t = new EventTarget(); let rel = false; Object.defineProperty(t, 'released', { get: () => rel }); t.type = 'screen'; t.release = async () => { rel = true; }; return t; };
  try {
    Object.defineProperty(navigator, 'wakeLock', { configurable: true, value: { request: async type => {
      S.wake.requests++; S.wake.held++;
      if (nat) { try { return counted(await nat(type)); } catch (_) {} }
      S.wake.stubbed++;
      return counted(stub());
    } } });
  } catch (_) {}

  // The page's visibility, overridable.
  S.hidden = false;
  const dVis = Object.getOwnPropertyDescriptor(Document.prototype, 'visibilityState'), dHid = Object.getOwnPropertyDescriptor(Document.prototype, 'hidden');
  Object.defineProperty(document, 'visibilityState', { configurable: true, get() { return S.hidden ? 'hidden' : dVis.get.call(document); } });
  Object.defineProperty(document, 'hidden', { configurable: true, get() { return S.hidden || dHid.get.call(document); } });
  S.setHidden = h => { S.hidden = !!h; document.dispatchEvent(new Event('visibilitychange')); };

  // The microphone: one AudioContext of the soak's own, a bus with a -60 dBFS floor, a destination per getUserMedia.
  let ctx = null, bus = null;
  const dests = [];
  S.gum = 0; S.clips = {};
  const ensure = () => {
    if (!ctx) {
      ctx = new AudioContext({ sampleRate: 48000 });
      bus = ctx.createGain();
      const n = ctx.createBuffer(1, 48000 * 2, 48000), d = n.getChannelData(0), a = 0.001 * Math.sqrt(3);
      for (let i = 0; i < d.length; i++) d[i] = (Math.random() * 2 - 1) * a;
      const src = ctx.createBufferSource(); src.buffer = n; src.loop = true; src.connect(bus); src.start();
    }
    if (ctx.state !== 'running') ctx.resume().catch(() => {});
  };
  const ended = st => st.getAudioTracks().every(t => t.readyState === 'ended');
  const gum = async function () {
    S.gum++;
    ensure();
    for (const d of dests) if (!d.cut && ended(d.stream)) { try { bus.disconnect(d); } catch (_) {} d.cut = true; }
    const dest = ctx.createMediaStreamDestination();
    bus.connect(dest); dests.push(dest);
    return dest.stream;
  };
  try { MediaDevices.prototype.getUserMedia = gum; } catch (_) {}
  try { if (navigator.mediaDevices) navigator.mediaDevices.getUserMedia = gum; } catch (_) {}
  S.load = async (name, b64) => {
    ensure();
    const bytes = Uint8Array.from(atob(b64), c => c.charCodeAt(0));
    S.clips[name] = await ctx.decodeAudioData(bytes.buffer);
    return S.clips[name].duration;
  };
  S.say = name => new Promise((ok, no) => {
    ensure();
    const b = S.clips[name]; if (!b) { no(new Error('no clip ' + name)); return; }
    const s = ctx.createBufferSource(); s.buffer = b; s.connect(bus);
    let done = false;
    const fin = d => { if (done) return; done = true; try { s.disconnect(); } catch (_) {} ok(d); };
    s.onended = () => fin(b.duration);
    oST.call(window, () => fin(-1), (b.duration + 5) * 1000);      // the soak's own audio clock stalled: said as -1, never a hang
    s.start();
  });
  S.lose = () => { let n = 0; const d = dests[dests.length - 1]; if (d) for (const t of d.stream.getAudioTracks()) if (t.readyState === 'live') { t.dispatchEvent(new Event('ended')); n++; } return n; };
  S.tracks = () => dests.map(d => d.stream.getAudioTracks().map(t => t.readyState));
  S.snap = () => {
    const bySite = {}, kinds = { timeout: 0, interval: 0 };
    for (const v of live.values()) { kinds[v.kind]++; const k = v.kind + ' ' + v.where; bySite[k] = (bySite[k] || 0) + 1; }
    // A listener on a node the panel draws is counted apart (fix round 2): the panel's content is rebuilt by every render, so
    // what it holds follows which screen is drawn (a task's card has its note box, a group none). #panel ITSELF is never
    // replaced and counts with the rest (fix round 3, placeOf).
    const counts = {}; let listeners = 0, detached = 0, panel = 0;
    const pan = document.getElementById('panel');
    for (const e of every) {
      const t = e.ref.deref();
      if (!t) { every.delete(e); continue; }
      const where = placeOf({ node: e.node, connected: e.node ? t.isConnected : null, isPanel: t === pan, inPanel: !!(pan && e.node && pan.contains(t)) });
      if (where === 'detached') { detached++; continue; }
      if (where === 'inside') { panel++; continue; }
      counts[e.k] = (counts[e.k] || 0) + 1; listeners++;
    }
    return { detached, panel, at: performance.now(), timeouts: kinds.timeout, intervals: kinds.interval, set: S.set, fired: S.fired, cleared: S.cleared, bySite,
             listeners, byKind: Object.assign({}, counts), added: S.added, removed: S.removed, wake: Object.assign({}, S.wake), gum: S.gum, tracks: S.tracks() };
  };

  // The page's <audio id="aloud-audio">: its media events (a capture listener on the document, added with the original
  // addEventListener, so not counted) and, while the bar says Reading or Answering, its state every 5 s.
  S.media = [];
  const aud = () => document.getElementById('aloud-audio');
  const astate = a => ({ paused: a.paused, ended: a.ended, ct: Math.round(a.currentTime * 100) / 100, dur: isFinite(a.duration) ? Math.round(a.duration * 100) / 100 : null,
    rs: a.readyState, ns: a.networkState, err: a.error ? a.error.code : null, src: String(a.src || '').slice(0, 5) });
  for (const k of ['play', 'playing', 'pause', 'ended', 'error', 'stalled', 'waiting', 'emptied', 'abort']) {
    oAdd.call(document, k, e => { const a = e.target; if (a && a.id === 'aloud-audio' && S.media.length < 4000) S.media.push(Object.assign({ t: performance.now(), k }, astate(a))); }, true);
  }
  let lastA = 0;
  // The bar, every 500 ms, on the original setInterval (never counted): transitions only.
  S.trans = [];
  let last = '';
  oSI.call(window, () => {
    const el = document.getElementById('aloud'); if (!el) return;
    const w = el.querySelector('.aword'), st = (/\bst-([a-z]+)/.exec(el.className) || [])[1] || '';
    const word = w ? w.textContent : '', shown = !el.hidden;
    const k = st + '|' + word + '|' + shown;
    if (k !== last) { last = k; S.trans.push({ t: performance.now(), st, word, shown, text: shown ? el.innerText.replace(/\s+/g, ' ').trim().slice(0, 160) : '' }); }
    const now = performance.now(), au = aud();
    if (st === 'speaking' && au && now - lastA >= 5000 && S.media.length < 4000) { lastA = now; S.media.push(Object.assign({ t: now, k: 'sample' }, astate(au))); }
  }, 500);
})();`;

async function main() {
  const a = args(process.argv.slice(2));
  const minutes = Number(a.minutes || 20), nSent = Math.max(0, Math.min(5, Number(a.sentences || 0)));
  const scale = minutes / 20;
  const clips = JSON.parse(readFileSync(resolve(a.clips), 'utf8'));
  const req = createRequire(import.meta.url);
  const pw = a.playwright ? req(resolve(a.playwright)) : req('playwright-core');
  const base = a.base.replace(/\/$/, ''), origin = new URL(base).origin;
  // The page's audio goes to Chromium's fake output (a clock, no device) unless --real-audio 1: on this machine (WSL2) the real
  // output once in about fifteen Resumes froze an <audio> element's clock mid-clip (no event at all), which is the device's,
  // not the page's (task 9's report).
  const audioArgs = a['real-audio'] === '1' ? [] : ['--disable-audio-output'];
  const browser = await pw.chromium.launch({ executablePath: a.chromium || undefined, headless: true, args: ['--autoplay-policy=no-user-gesture-required'].concat(audioArgs) });
  const R = { minutes, sentences: nSent, metrics: [], gate: [], limits: [], answer_s: 0, recoveries: [], checks: [], turns: [], findings: [], events: [], errors: [], speaks: [], says: [], snaps: {}, heap: {}, trans: [] };
  const check = (name, ok, detail) => { R.checks.push({ name, ok: !!ok, detail: detail || '' }); note(`${ok ? 'pass' : 'FAIL'} ${name}${detail ? ': ' + detail : ''}`); return ok; };
  const finding = (what, detail) => { R.findings.push({ t: now(), what, detail: detail || '' }); note(`finding: ${what} ${detail || ''}`); };
  const event = (what, extra) => { R.events.push(Object.assign({ t: now(), what }, extra || {})); note(what); };
  const recovery = (what, ok) => { R.recoveries.push({ t: now(), what, pressed: !!ok }); note(`recovery: ${what}${ok ? '' : ' (the button was not there)'}`); };
  let stopped = false, answerRefused = false, firstWord = a['first-word'] || '';
  const dry = a['dry-sentences'] === '1';
  const ceiling = Number(a.ceiling), worst = Number(a['turn-worst']);
  const minWords = Number(a['min-words']) >= 1 ? Number(a['min-words']) : 2;      // turns.MIN_WORDS's default when aloud_soak.py gave none
  let page, cdp, t0 = now();
  try {
    const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, deviceScaleFactor: 2 });
    await ctx.addInitScript(INIT);
    page = await ctx.newPage();
    page.on('pageerror', e => R.errors.push({ t: now(), e: `pageerror: ${String(e)}`.slice(0, 300) }));
    page.on('console', m => { if (m.type() === 'error') R.errors.push({ t: now(), e: `console: ${m.text()}`.slice(0, 300) }); });
    page.on('request', r => {
      const p = new URL(r.url()).pathname;
      if (p === '/api/aloud/speak') { let b = {}; try { b = JSON.parse(r.postData() || '{}'); } catch (_) {} R.speaks.push({ t: now(), say: b.say || null, key: b.key || null }); }
    });
    page.on('response', async r => {
      const path = new URL(r.url()).pathname;
      if (path === '/api/aloud/reply') {      // a Claude reply as it is made: never "Nothing to add" (final-review-safety D)
        let b = null; try { b = await r.json(); } catch (_) {}
        if (b && saysNothingToAdd(b.sentences)) finding('a reply said "Nothing to add"', 'the reply route');
        return;
      }
      if (path !== '/api/aloud/say' || r.request().method() !== 'POST') return;
      const t = now();
      let b = null; try { b = await r.json(); } catch (_) {}
      if (b && saysNothingToAdd(b.reply)) finding('a reply said "Nothing to add"', 'the say answer');
      // claude: true or false from the say answer, null when no answer could be read (sentenceOk tells the two apart).
      R.says.push({ t, status: r.status(), turn: b && b.turn, claude: b ? !!b.claude : null, question: b && b.question ? b.question.ask : null, reply: b && Array.isArray(b.reply) ? b.reply.length : 0 });
    });
    await page.route('**/*', route => (new URL(route.request().url()).origin === origin ? route.continue() : route.abort()));
    cdp = await ctx.newCDPSession(page);
    await cdp.send('Performance.enable');
    try { await cdp.send('DOM.enable'); } catch (_) {}
    // A forced GC, then Chromium's own counts, kept under `label` (baseline, start, quarter, after_stop).
    // Beside JSEventListeners (the whole page, information since 2026-11-24): the listeners on #panel's descendants and those on
    // nodes no longer in the page, each read through the DevTools protocol in an object group released at once, so the sample
    // keeps nothing alive; a count that cannot be read is null, and the check then fails rather than guess.
    const panelListeners = async () => {
      try {
        const { result } = await cdp.send('Runtime.evaluate', { expression: 'document.getElementById("panel")', objectGroup: 'soak' });
        if (!result || !result.objectId) return null;
        const { listeners } = await cdp.send('DOMDebugger.getEventListeners', { objectId: result.objectId, depth: -1, pierce: true });
        const d = await cdp.send('DOM.describeNode', { objectId: result.objectId });
        return panelDescendants(listeners, d && d.node ? d.node.backendNodeId : null);      // fix round 3: #panel's own listeners count outside
      } catch (_) { return null; } finally { try { await cdp.send('Runtime.releaseObjectGroup', { objectGroup: 'soak' }); } catch (_) {} }
    };
    // Also, as information, the listeners on targets that are not nodes (tracks, the audio graph, workers), by constructor.
    const detachedListeners = async () => {
      try {
        const proto = await cdp.send('Runtime.evaluate', { expression: 'EventTarget.prototype', objectGroup: 'soak' });
        const q = await cdp.send('Runtime.queryObjects', { prototypeObjectId: proto.result.objectId, objectGroup: 'soak' });
        await cdp.send('Runtime.callFunctionOn', { objectId: q.objects.objectId, functionDeclaration: 'function () { window.__soakNodes = this; }', objectGroup: 'soak' });
        const r = await cdp.send('Runtime.evaluate', { includeCommandLineAPI: true, returnByValue: true, objectGroup: 'soak',
          expression: '(() => { const es = []; try { for (const x of window.__soakNodes) { try { if (x instanceof Window) continue; let c = 0; for (const l of Object.values(getEventListeners(x))) c += l.length; if (!c) continue; es.push({ node: x instanceof Node, connected: x instanceof Node ? x.isConnected : null, n: c, kind: (x.constructor && x.constructor.name) || "Other" }); } catch (_) {} } } finally { delete window.__soakNodes; } return (' + tally.toString() + ')(es); })()' });
        const v = r && r.result && r.result.value;
        return v && typeof v.n === 'number' ? v : null;
      } catch (_) { return null; } finally {
        try { await cdp.send('Runtime.evaluate', { expression: 'delete window.__soakNodes' }); } catch (_) {}
        try { await cdp.send('Runtime.releaseObjectGroup', { objectGroup: 'soak' }); } catch (_) {}
      }
    };
    const heap = async label => {
      for (let i = 0; i < 2; i++) { try { await cdp.send('HeapProfiler.collectGarbage'); } catch (_) {} }
      const m = await cdp.send('Performance.getMetrics');
      const get = n => { const v = (m.metrics || []).find(x => x.name === n); return v ? v.value : null; };
      const listeners = get('JSEventListeners'), panel = await panelListeners(), off = await detachedListeners(), detached = off ? off.n : null;
      R.metrics.push({ label, at: now(), heap: get('JSHeapUsedSize'), nodes: get('Nodes'), listeners, docs: get('Documents'),
        panel_listeners: panel, detached_listeners: detached, other_targets: off ? off.o : null, outside: outsidePanel(listeners, panel, detached), screen: screenKind(await look().catch(() => null)) });
      R.heap[label] = get('JSHeapUsedSize');
      return R.heap[label];
    };
    const snap = () => page.evaluate(() => window.__soak.snap());
    // --heap-snapshots DIR: a V8 heap snapshot (after the forced GC) at the session's start and after Stop, for aloud_soak.py to diff.
    const heapFile = async name => {
      if (!a['heap-snapshots']) return;
      const parts = [], take = d => parts.push(d.chunk);
      cdp.on('HeapProfiler.addHeapSnapshotChunk', take);
      try { await cdp.send('HeapProfiler.takeHeapSnapshot', { reportProgress: false }); } finally { cdp.off('HeapProfiler.addHeapSnapshotChunk', take); }
      writeFileSync(join(a['heap-snapshots'], `${name}.heapsnapshot`), parts.join(''));
    };
    const shot = async name => { if (a.shots) { try { await page.screenshot({ path: join(a.shots, `${name}.png`) }); } catch (_) {} } };
    const look = () => page.evaluate(() => {
      const p = document.getElementById('panel'), el = document.getElementById('aloud');
      const w = el && el.querySelector('.aword'), q = el && el.querySelector('#aloud-q'), fin = p && p.querySelector('.finish h2');
      return { st: el ? ((/\bst-([a-z]+)/.exec(el.className) || [])[1] || '') : '', word: w ? w.textContent : '', shown: !!el && !el.hidden,
        text: el && !el.hidden ? el.innerText.replace(/\s+/g, ' ').trim().slice(0, 200) : '', q: q ? q.textContent : null,
        check: !!(p && p.querySelector('.rvcheck')), fin: fin ? fin.textContent : null,
        // What is in front, by structure only (never its words): a group, a settled item, a suggestion card, a task's card.
        item: (() => { const c = p && p.querySelector('.review .card'); return !c ? null : c.classList.contains('group') ? 'group' : c.classList.contains('settled') ? 'settled' : c.dataset.sugg ? 'card' : 'task'; })(),
        key: (() => { const c = p && p.querySelector('.review .card'); return c ? c.dataset.key || null : null; })(),
        opts: p ? [...p.querySelectorAll('.review [data-opt]')].map(b => b.dataset.opt) : [],
        held: (() => { const t = window.__soak.trans; return t.length ? performance.now() - t[t.length - 1].t : 0; })() };
    });
    const click = async sel => { const b = await page.$(sel); if (!b) return false; try { await b.click({ timeout: 5000 }); return true; } catch (_) { return false; } };
    const waitFor = async (pred, ms, poll = 250) => { const end = now() + ms; let s; while (now() < end) { s = await look(); if (pred(s)) return s; await sleep(poll); } return null; };

    // --- the page, the clips, the baseline ---------------------------------------------------------------------------------
    await page.goto(`${origin}/review`);
    await page.waitForSelector('[data-aloud="start"]', { timeout: 60000 });
    for (const [name, b64] of Object.entries(clips)) await page.evaluate(([n, b]) => window.__soak.load(n, b), [name, b64]);
    await sleep(5000);
    await heap('baseline');
    R.snaps.baseline = await snap();
    await shot('baseline');

    // --- start ----------------------------------------------------------------------------------------------------------------
    await page.click('[data-aloud="start"]');
    const first = await waitFor(s => LIVE_SAY.includes('st-' + s.st), 120000);
    check('Start read the first item and listens', !!first, first ? first.word : 'no Listening… within 120 s');
    if (!first) throw new Error('the session did not reach Listening…');
    let sid = null;
    try { const r = await fetch(`${base}/api/aloud`); const j = await r.json(); sid = j.live && j.live.id; } catch (_) {}
    R.session = sid;
    mark({ mark: 'session', id: sid });
    t0 = now();
    await sleep(3000);
    await heap('start');
    R.snaps.start = await snap();
    await heapFile('start');
    await shot('started');

    // --- answering ---------------------------------------------------------------------------------------------------------
    let cyc = 0, yn = 0, listenAt = now(), lastSt = '', afterSentence = false, waitingSince = null;
    const saysNow = () => R.says.length;
    // The dollar gate for ONE answer, read just before it is said (fix round 1): synchronous, so nothing happens on the page
    // between the read and the send that follows it at once (`await say(...)` on the next line, at every send site; a test reads
    // the source for that). A word that cannot reach Claude (needsGate false) is not read for; a refused one is replaced by
    // `instead` (one word, never handed to Claude), and the refusal is a finding, recorded once. Returns the word to say and the
    // gate record, on which the caller marks `sent` once it is said.
    const claudeSent = () => R.says.filter(x => x.claude).length;
    const spendText = () => { try { return a.spend ? readFileSync(a.spend, 'utf8') : ''; } catch (_) { return ''; } };
    const admit = (word, s, instead) => {
      if (!needsGate(word, nSent, minWords)) return { word, rec: null };
      const g = gate(spendText(), Date.now(), ceiling, worst, claudeSent());
      const rec = { t: now(), sentence: null, answer: word, ok: g.ok, spent: g.spent === undefined ? null : g.spent, why: g.why || '', sent: false };
      R.gate.push(rec);
      if (g.ok) return { word, rec };
      if (!answerRefused) finding('an answer of ' + minWords + ' or more words refused by the dollar gate', `"${word}" not said, "${instead}" said instead: ${g.why}`);
      answerRefused = true;
      rec.instead = instead;
      note(`gate: "${word}" refused, "${instead}" said instead`);
      return { word: instead, rec };
    };
    // A sentence's gate (typed lines go to Claude whatever their length): read just before its send, as `admit`; a refusal is a
    // finding and a failed check, and the sentences after it are not tried.
    const admitSentence = i => {
      const g = gate(spendText(), Date.now(), ceiling, worst, claudeSent());
      const rec = { t: now(), sentence: i + 1, ok: g.ok, spent: g.spent === undefined ? null : g.spent, why: g.why || '', sent: false };
      R.gate.push(rec);
      if (!g.ok) {
        finding('a sentence refused by the dollar gate', g.why);
        check(`sentence ${i + 1}: the dollar gate let it go`, false, g.why);
        for (let j = i + 1; j < nSent; j++) R.gate.push({ t: now(), sentence: j + 1, ok: false, spent: null, why: 'not tried after a refusal', sent: false });
      }
      return rec;
    };
    const say = async (word, s) => {
      const n = saysNow(), at = now();
      let sayErr = null;
      const dur = await page.evaluate(w => window.__soak.say(w), word).catch(e => { sayErr = String(e && e.message || e).slice(0, 160); return null; });
      if (dur === null) {
        finding('the soak microphone could not say a word', `${word}: ${sayErr}`);
        const turn = { t: at, word, screen: s.q ? 'question' : screenKind(s), q: s.q, clip_s: null, heard: null, how: null, what: null, claude: false, status: null, ms: null };
        R.turns.push(turn);
        return turn;
      }
      if (dur < 0) finding('the soak microphone\'s own audio clock stalled while saying', word);
      let resp = null;
      const end = now() + 30000;
      while (now() < end) { if (R.says.length > n) { resp = R.says[n]; break; } await sleep(100); }
      const turn = { t: at, word, screen: s.q ? 'question' : screenKind(s), q: s.q, clip_s: Math.round(dur * 100) / 100,
        heard: resp && resp.turn ? resp.turn.heard : null, how: resp && resp.turn ? resp.turn.how : null, what: resp && resp.turn ? resp.turn.what : null,
        claude: resp ? resp.claude : false, status: resp ? resp.status : null, ms: resp ? Math.round(resp.t - at) : null };
      R.turns.push(turn);
      note(`said ${word} on ${turn.screen}: heard ${JSON.stringify(turn.heard)}, ${turn.how} ${turn.what}${turn.claude ? ' (to Claude)' : ''}`);
      if (!resp) finding('a spoken word got no say answer within 30 s', word);
      else if (turn.how === 'not_understood') finding('a spoken word was not understood', `${word} heard as ${turn.heard}`);
      else if (resp.claude && word !== SPOKEN) finding('a word went to Claude as a sentence', `${word} heard as ${turn.heard}`);
      return turn;
    };
    // One step of the loop: say what the screen calls for, or recover from a state the timeline did not ask for.
    const step = async () => {
      const s = await look();
      if (s.st !== lastSt) { if (LIVE_SAY.includes('st-' + s.st)) listenAt = now(); lastSt = s.st; }
      if (s.st === 'waiting') { waitingSince = waitingSince || now(); if (now() - waitingSince > 15000) { finding('Your turn for 15 s with no microphone', s.text); waitingSince = now(); } }
      else waitingSince = null;
      // A state the timeline did not ask for is a finding (the run fails); the loop then recovers so the rest can still be seen,
      // and says so: Resume on the bar for a pause, the bar's own "Start again" for a session that stopped (never the Review
      // tab's start button, and never once the timeline's own Stop has been pressed).
      if (s.st === 'paused') {
        finding('paused outside a scheduled check', s.text);
        const ok = await click('#aloud [data-aloud="resume"]');
        recovery('Resume pressed after a pause the timeline did not ask for', ok); await sleep(1000); return;
      }
      if (s.st === 'lost' || !s.shown) {
        finding('the session stopped outside the timeline', s.text);
        if (stopped) return;
        const ok = await click('#aloud [data-aloud="start"]');
        recovery('the bar\'s Start again pressed after the session stopped by itself', ok);
        await sleep(2000);
        return;
      }
      if (s.st === 'speaking' && s.word === 'Reading' && s.held > READING_STUCK_MS) {
        finding('Reading held past ' + READING_STUCK_MS / 1000 + ' s: Next pressed', s.text);
        await page.keyboard.press(']'); await sleep(2000); return;
      }
      if (!LIVE_SAY.includes('st-' + s.st)) { await sleep(250); return; }
      if (s.fin && /^All /.test(s.fin)) { event('the end screen: looked at again from the start'); await click('.finish [data-opt^="goto:"]'); await sleep(1500); return; }
      if (s.fin && /finished/i.test(s.fin)) { event('a finished pass: started again'); await click('[data-opt="restart"]'); await sleep(1500); return; }
      if (now() - listenAt < SAY_AFTER_MS) { await sleep(SAY_AFTER_MS - (now() - listenAt)); return; }
      // --first-word (--check-gate only) is the first answer, offered or not; the gate decides.
      const ans = { cyc, yn, afterSentence, firstWord };
      const pick = answerWord(s, ans);
      const word = pick.word;
      cyc = pick.cyc; yn = pick.yn; firstWord = pick.firstWord;
      // The dollar gate in the answering loop too (fix round 2), when this run has sentences on: the server hands a VOICE turn to
      // Claude only when it is not matched and has at least turns.MIN_WORDS words (the tune key review.aloud.tune.min_words; the
      // value in use comes from aloud_soak.py as --min-words, read from the config the server runs with). So "later friday" or
      // "keep going" misheard could cost a turn, and a one-word answer never can: those need no gate. A refused answer is never
      // said; a one-word answer the screen offers is said instead ("yes" at the checkpoint, Keep when offered, else Next).
      afterSentence = false;
      const ad = admit(word, s, insteadOf(s));
      await say(ad.word, s);
      if (ad.rec) ad.rec.sent = true;
      lastSt = '';
    };
    // The quarter-run heap sample (the lead's Ruling 7: the heap check compares the end with the JIT warmed), taken once, between
    // turns, at the first chance after a quarter of --minutes.
    let quarterDone = false;
    const quarterMaybe = async () => {
      if (quarterDone || now() < t0 + minutes * 60000 / 4) return;
      quarterDone = true;
      await heap('quarter');
      R.snaps.quarter = await snap();
      note(`quarter-run sample: ${Math.round(R.heap.quarter / 1024)} KB`);
    };
    const answerUntil = async atMin => {
      const end = t0 + atMin * 60000, from = now();
      while (now() < end) { await quarterMaybe(); await step(); }
      R.answer_s += Math.max(0, now() - from) / 1000;
    };
    // Before a scheduled check: the owner's turn must come (Listening… or Yes or no?); it not coming is a failed check, not a
    // check made in whatever state the bar is in.
    const ready = async name => {
      await quarterMaybe();
      const s = await toListening();
      check(`${name}: the owner's turn came before it`, !!s, s ? s.word : 'no Listening… or Yes or no? within 60 s');
      return s;
    };
    const toListening = async (ms = 60000) => {
      const end = now() + ms;
      while (now() < end) { const s = await look(); if (LIVE_SAY.includes('st-' + s.st)) return s; if (s.st === 'paused') { await click('#aloud [data-aloud="resume"]'); } await sleep(250); }
      return null;
    };
    const resumed = async () => { const ok = await click('#aloud [data-aloud="resume"]'); const s = ok && await waitFor(x => LIVE_SAY.includes('st-' + x.st) || x.st === 'speaking', 60000); return s; };
    // Before a sentence (2026-11-24; fix round 1): an item in front, the bar listening, no question standing, as the owner would
    // bring it: the word `wordBefore` gives (the checkpoint, a question, a group's "one by one" then "next", a settled item), each
    // through `admit` like any answer, the end screen's "Look again from the start" (step()), and a pause or a stop the timeline
    // did not ask for recovered by step() as a finding. Words are said SAY_AFTER_MS after the bar came to Listening… (the echo
    // tail and guard), as in the answering loop. Returns the look with the item in front, or {why, tool} when none came within
    // `ms`: `tool` is true when no single item was ever drawn (only groups, the checkpoint or the end): a limitation of the
    // tool's reach, not a fault of the page.
    const toItem = async (ms = 90000) => {
      const end = now() + ms;
      let key = '', since = now(), last = null, sawItem = false, tried = new Set();
      while (now() < end) {
        const s = await look(); last = s;
        if (sawAnItem(s)) sawItem = true;
        const k = s.st + '|' + screenKind(s) + '|' + (s.q || '');
        if (k !== key) { key = k; since = now(); }
        const live = LIVE_SAY.includes('st-' + s.st);
        if (live && itemInFront(s) && s.st === 'listening' && !s.q) {
          if (now() - since >= SAY_AFTER_MS) return s;
          await sleep(250); continue;
        }
        if (s.st === 'paused' || s.st === 'lost' || !s.shown || (live && screenKind(s) === 'end')) { await step(); key = ''; continue; }
        if (!live || now() - since < SAY_AFTER_MS) { await sleep(250); continue; }
        const kind = screenKind(s);
        const plan = toItemWord(s, nSent > 0, tried);
        if (!plan.word) { await sleep(250); continue; }
        tried = plan.tried;
        event(`before a sentence: "${plan.word}" said on the ${s.q || s.st === 'asking' ? 'question' : kind}`);
        const ad = admit(plan.word, s, BEFORE_INSTEAD);
        await say(ad.word, s);
        if (ad.rec) ad.rec.sent = true;
        key = '';
      }
      const where = last ? screenKind(last) + ', ' + last.st + (last.q ? ', a question' : '') : 'nothing read';
      if (!sawItem) return { tool: true, why: `TOOL LIMITATION: no single item could be put in front within ${Math.round(ms / 1000)} s (only groups, the checkpoint or the end were drawn; last: ${where})` };
      return { why: `no item in front within ${Math.round(ms / 1000)} s (last: ${where})` };
    };

    await answerUntil(4 * scale);

    // --- minute 4: the sentences ---------------------------------------------------------------------------------------------
    if (nSent > 0) {
      event('the sentences');
      for (let i = 0; i < nSent; i++) {
        // An item in front first; then the dollar gate, read for this sentence just before it is sent (typed or spoken, and with
        // --dry-sentences too, so it can be tried free), with nothing done on the page between the read and the send.
        const s = await toItem(90000);
        if (s.why) {
          if (s.tool) R.limits.push({ t: now(), what: `sentence ${i + 1}: ${s.why}` });
          else finding('no item could be brought in front for a sentence', `sentence ${i + 1}: ${s.why}`);
          check(`sentence ${i + 1}: an item in front`, false, s.why + '; not sent');
          R.turns.push({ t: now(), word: '(not sent)', sentence: i + 1, screen: 'none', claude: null, answering: false, back_ms: null });
          continue;
        }
        const screen = screenKind(s), typed = i < Math.min(nSent, 4) && i < 4;
        let text = typed ? TYPED[i] : 'spoken: what does the latest mail on this say';
        if (typed) {
          if (!(await page.$('#aloud-type:visible'))) await click('#aloud [data-aloud="type"]');
          await page.waitForSelector('#aloud-type', { state: 'visible', timeout: 10000 });
          await page.fill('#aloud-type', text);
        }
        const n = R.says.length;
        let at = now(), rec;
        if (typed) {
          rec = admitSentence(i);
          if (!rec.ok) { try { await page.fill('#aloud-type', ''); } catch (_) {} if (await page.$('#aloud-type:visible')) await click('#aloud [data-aloud="type"]'); break; }
          at = now();
          await page.press('#aloud-type', 'Enter');
          rec.sent = true;
          await sleep(300);
          await page.evaluate(() => { const b = document.getElementById('aloud-type'); if (b) b.blur(); });
        } else {
          rec = admitSentence(i);
          if (!rec.ok) break;
          at = now();
          await page.evaluate(w => window.__soak.say(w), SPOKEN);
          rec.sent = true;
        }
        let resp = null; const until = now() + 30000;
        while (now() < until) { if (R.says.length > n) { resp = R.says[n]; break; } await sleep(100); }
        const answered = dry ? null : await waitFor(x => x.word === 'Answering', 100000, 200);
        const back = await waitFor(x => LIVE_SAY.includes('st-' + x.st) || x.st === 'waiting', 120000, 300);
        const turn = { t: at, word: text, sentence: i + 1, screen, heard: resp && resp.turn ? resp.turn.heard : null, how: resp && resp.turn ? resp.turn.how : null,
          what: resp && resp.turn ? resp.turn.what : null, claude: resp ? resp.claude : null, status: resp ? resp.status : null, answering: !!answered,
          back: !!back, bar: back ? back.text : null, back_ms: back ? Math.round(now() - at) : null };
        R.turns.push(turn);
        const how = `${text}; sent on ${screen}; heard ${turn.heard}; ${turn.how} ${turn.what}; ${back ? Math.round((now() - at) / 1000) + ' s' : 'no return to listening'}`;
        if (dry) check(`sentence ${i + 1} was typed or said and answered without a Claude turn`, sentenceOk(turn, true), how + (back ? `; the bar: ${String(back.text || '').slice(0, 80)}` : ''));
        else check(`sentence ${i + 1} went to Claude and was answered`, sentenceOk(turn, false), how);
        afterSentence = true;
        if (await page.$('#aloud-type:visible')) await click('#aloud [data-aloud="type"]');
      }
      check('every sentence was sent with an item in front', everySentAtItem(R.turns, nSent),
        R.turns.filter(t => t.sentence).map(t => `${t.sentence}: ${t.screen}`).join(', ') || 'none sent');
    }
    await answerUntil(7 * scale);

    // --- minute 7: Pause for 70 s ------------------------------------------------------------------------------------------
    {
      await ready('Pause');
      const w0 = (await snap()).wake;
      event('pause for 70 s');
      await click('#aloud [data-aloud="pause"]');
      const p = await waitFor(x => x.st === 'paused', 3000, 100);
      check('Pause: the bar says Paused', !!(p && p.word === 'Paused'), p ? p.word : 'not paused');
      await sleep(1000);
      const w1 = (await snap()).wake;
      check('Pause: the wake lock released', w1.releases > w0.releases && w1.held === 0, `releases ${w0.releases}→${w1.releases}, held ${w1.held}`);
      await sleep(29000);
      const tr30 = await page.evaluate(() => window.__soak.tracks());
      check('Pause: the microphone still held at 30 s', newestLive(tr30), JSON.stringify(tr30.slice(-1)));
      await sleep(40000);
      const tr70 = await page.evaluate(() => window.__soak.tracks());
      check('Pause: every microphone track ended after a paused minute (70 s)', allEnded(tr70), JSON.stringify(tr70));
      await shot('paused-70s');
      const g0 = (await snap()).gum;
      const r = await resumed();
      await sleep(4000);
      const s1 = await snap();
      check('Pause: Resume reads on and asks for the microphone again', !!r && s1.gum > g0 && newestLive(s1.tracks), `${r ? r.word : 'not resumed'}; getUserMedia ${g0}→${s1.gum}`);
      check('Pause: Resume takes the wake lock again', s1.wake.requests > w1.requests && s1.wake.held === 1, `requests ${w1.requests}→${s1.wake.requests}, held ${s1.wake.held}`);
    }
    await answerUntil(10 * scale);

    // --- minute 10: hidden for 20 s ------------------------------------------------------------------------------------------
    {
      await ready('Hidden');
      const w0 = (await snap()).wake;
      event('hidden for 20 s');
      await page.evaluate(() => window.__soak.setHidden(true));
      const p = await waitFor(x => x.st === 'paused', 3000, 100);
      check('Hidden: paused', !!p, p ? p.word : 'not paused');
      await sleep(1000);
      const w1 = (await snap()).wake;
      check('Hidden: the wake lock released', w1.releases > w0.releases && w1.held === 0, `releases ${w0.releases}→${w1.releases}, held ${w1.held}`);
      await sleep(19000);
      const tr = await page.evaluate(() => window.__soak.tracks());
      check('Hidden: the microphone still held at 20 s', newestLive(tr), JSON.stringify(tr.slice(-1)));
      await page.evaluate(() => window.__soak.setHidden(false));
      await sleep(1500);
      const s2 = await look();
      check('Shown again: still paused (Resume is a tap)', s2.st === 'paused', s2.word);
      const g0 = (await snap()).gum;
      const r = await resumed();
      await sleep(3000);
      const s3 = await snap();
      check('Hidden: Resume reads on with the same microphone', !!r && s3.gum === g0 && newestLive(s3.tracks), `${r ? r.word : 'not resumed'}; getUserMedia ${g0}→${s3.gum}`);
      check('Hidden: a new wake-lock request after the release', s3.wake.requests > w1.requests && s3.wake.held === 1, `requests ${w1.requests}→${s3.wake.requests}, held ${s3.wake.held}`);
    }
    await answerUntil(12 * scale);

    // --- minute 12: the microphone lost --------------------------------------------------------------------------------------
    {
      await ready('Lost');
      event('the microphone lost');
      const n = await page.evaluate(() => window.__soak.lose());
      const p = await waitFor(x => x.st === 'paused', 4000, 100);
      check('Lost: paused with the lost sentence', !!(p && p.text.includes(MIC_LOST)), p ? p.text : `not paused (${n} tracks ended)`);
      await shot('mic-lost');
      const tr = await page.evaluate(() => window.__soak.tracks());
      check('Lost: the microphone let go', n > 0 && allEnded(tr), `${n} track(s) ended by lose(); ` + JSON.stringify(tr.slice(-2)));
      const g0 = (await snap()).gum;
      const r = await resumed();
      await sleep(4000);
      const s1 = await snap();
      check('Lost: Resume asks for the microphone again and listens', !!r && s1.gum > g0 && newestLive(s1.tracks), `${r ? r.word : 'not resumed'}; getUserMedia ${g0}→${s1.gum}`);
    }
    await answerUntil(14 * scale);

    // --- minute 14: silence for 130 s ----------------------------------------------------------------------------------------
    {
      const s = await ready('Silence');
      const at = now(), sp0 = R.speaks.filter(x => x.say === PAUSED_SAID).length;
      event('silence for 130 s');
      let pausedAt = null;
      while (now() - at < 130000) { const x = await look(); if (x.st === 'paused' && !pausedAt) pausedAt = now(); await sleep(500); }
      const x = await look();
      const said = R.speaks.filter(y => y.say === PAUSED_SAID).length - sp0;
      check('Silence: paused after two minutes', !!s && x.st === 'paused' && pausedAt && pausedAt - at >= 115000 && pausedAt - at <= 125000, pausedAt ? `paused at ${Math.round((pausedAt - at) / 1000)} s` : `not paused (${x.word})`);
      check('Silence: "Review aloud paused. Tap Resume to go on." said once', said === 1, `${said} speak(paused)`);
      await shot('silence-paused');
      const r = await resumed();
      check('Silence: Resume reads on', !!r, r ? r.word : 'not resumed');
    }
    await answerUntil(minutes);
    await quarterMaybe();      // a run shorter than its scheduled checks reaches the quarter here at the latest

    // --- Stop ----------------------------------------------------------------------------------------------------------------
    R.snaps.before_stop = await snap();
    mark({ mark: 'stop' });
    event('stop');
    stopped = true;
    check('Stop: the bar\'s Stop was there to press', await click('#aloud [data-aloud="stop"]'), '');
    const off = await waitFor(x => !x.shown || x.st === 'lost', 5000, 100);
    check('Stop: the bar goes', !!off, off ? off.text : 'still shown');
    await sleep(8000);
    await heap('after_stop');
    R.snaps.after_stop = await snap();
    await heapFile('after_stop');
    const tr = R.snaps.after_stop.tracks;
    check('Stop: every microphone track ended', allEnded(tr), JSON.stringify(tr.slice(-2)));
    check('Stop: no wake lock held', R.snaps.after_stop.wake.held === 0, JSON.stringify(R.snaps.after_stop.wake));
    await shot('stopped');
  } catch (e) {
    R.fatal = String(e && e.stack || e).slice(0, 600);
    note(`fatal: ${R.fatal}`);
  } finally {
    try { R.trans = await page.evaluate(() => window.__soak.trans); R.media = await page.evaluate(() => window.__soak.media); R.perf_at_end = await page.evaluate(() => performance.now()); } catch (_) {}
    R.wall_start = t0;
    writeFileSync(a.out, JSON.stringify(R, null, 1));
    mark({ mark: 'done', out: a.out });
    await browser.close();
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
  main().then(() => process.exit(0), e => { note(e && e.stack || e); process.exit(1); });
}
