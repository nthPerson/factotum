// Review aloud's page controller as it was deployed at 8fb301c, before the assistant's stage 2B gave the page Assist mode.
// Frozen: never edit this file. tests/test_aloud_page_parity.py holds today's controller to it, call for call and bar for bar,
// for a Review aloud session on the Review tab; it is the only record of what that session did on the page at 8fb301c.
// Cut mechanically from `git show 8fb301c:factotum/web/app.js` (commit 8fb301c) by tests/aloud_frozen.py `cut_controller`,
// the rule tests/test_aloud_page.py `_controller` cuts with: `const aloud`, the one-line ALOUD_* constants, SILENT_WAV,
// RV_SETTLE_MS, RV_FREE and rvSettles in the page's order, then every top-level aloud… function by name, each to the next
// top-level function, `window.` or comment line. tests/test_aloud_page_parity.py checks it against git.


  const aloud = { state: 'off', session: null, info: null, key: null, queue: [], seq: 0, saidKey: null, blobs: new Map(), lost: '', last: '', idle: null, wake: null, ahead: null, chain: Promise.resolve(), voices: null, sampleSeq: -1, sampleMsg: '', startTok: 0, mic: '', micP: null, micTok: 0, stream: null, ctx: null, vad: null, vadQ: Promise.resolve(), ears: false, earT: null, listenTok: 0, turn: 0, turnSeq: 0, heard: '', note: '', noteSeen: false, question: null, lead: null, then: 'listen', fetching: 0, speech: 0, quiet: 0, frames: 0, uttFront: null, discard: false, ending: false, script: null, hold: false, keyRead: null, hideT: null, sayT: null, sayReq: null, typeOpen: false, typed: false, noteFull: null, endAt: null, tail: '', uttAt: null, muteT: null, replyReq: null, replyT: null, claude: null, claudeT: null, endSaid: null, released: null, waitHint: false, placeAfter: null, earbud: false, stype: false, keys: false, reopening: null, perm: null, permStatus: null, stallT: null, stallPos: 0, stallLoose: false, stallReplayed: false, letGoing: false, letGoT: null, earWait: false, frameT: null };

  const ALOUD_IDLE_MS = 120000;      // waiting this long with no press and no new item pauses, and says so once

  const ALOUD_BLOBS = 12;            // clips kept as blob URLs

  const ALOUD_CONTROLS = 'button, a, input, select, textarea, label, [data-opt]';

  const ALOUD_KEYS = ['ArrowRight', 'ArrowLeft', '[', ']', 'd', 'k', 's', 'x', 't', 'l', 'a', 'Enter', ' '];

  const ALOUD_WORD = { starting: 'Starting…', speaking: 'Reading', answering: 'Answering', waiting: 'Your turn', paused: 'Paused', listening: 'Listening…', hearing: 'One moment', asking: 'Yes or no?', thinking: 'One moment…' };

  const ALOUD_EAR = { minSpeechMs: 128, preSpeechPadMs: 320, redemptionMs: 1100, positiveSpeechThreshold: 0.3, negativeSpeechThreshold: 0.25, shortSpeechMs: 1500, shortEndMs: 500, maxUtteranceMs: 30000, echoTailMs: 400, hiddenCloseMs: 60000, sayTimeoutMs: 25000, vadCallMs: 5000, pollMs: 25000, claudeMs: 95000, stallMs: 8000, noFramesMs: 1500, letGoMs: 1500 };

  const ALOUD_EAR0 = Object.freeze(Object.assign({}, ALOUD_EAR));     // the literal defaults, kept for aloudTune

  const ALOUD_TUNED = ['minSpeechMs', 'preSpeechPadMs', 'redemptionMs', 'positiveSpeechThreshold', 'negativeSpeechThreshold', 'shortSpeechMs', 'shortEndMs', 'echoTailMs'];

  const ALOUD_VAD = '/vendor/vad/0.0.31/';

  const ALOUD_MIC = { refused: 'The microphone was refused: answer by tapping or typing.', missing: 'No microphone here: answer by tapping or typing.', failed: 'Listening could not start: the detector did not load.', lost: 'The microphone stopped: tap Resume to listen again.', again: 'The microphone did not open again: tap Resume to listen.', stalled: 'The voice stopped: tap Resume to go on.' };

  const ALOUD_MIC_WANT = { audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 } };

  const ALOUD_DEVICE = { earbud: 'factotum.aloud.earbud', session: 'factotum.aloud.sessiontype' };

  const ALOUD_MEDIA = ['play', 'pause', 'stop', 'nexttrack', 'previoustrack'];      // the media keys earbud mode answers

  const ALOUD_MUTE_MS = 2000;        // a microphone track muted this long is lost (a call, another app taking the audio)

  const ALOUD_PERM = { granted: 'This device lets Review aloud use the microphone.', prompt: 'This device will ask for the microphone when Review aloud starts.', denied: 'This device refused the microphone. Allow it in the browser or the phone settings, then start again.' };

  const ALOUD_TYPED = { paused: 'Paused: tap Resume, then send your answer.', wait: 'Wait for the reply.' };

  const ALOUD_REPLY = { late: 'No reply came in time.' };

  const ALOUD_REACH = { tap: 'That did not reach Factotum. Tap again.', typed: 'That did not reach Factotum: ' };

  const ALOUD_NOT_PRESS = /^(?:list|say|later|pickdate|restart|resume)$/;

  const ALOUD_PRESS_KEYS = ['ArrowRight', 'ArrowLeft', '[', ']', 'd', 'k', 'x', 't', 'l', 'a'];

  const ALOUD_TYPED_CAP = 300;       // characters of a typed line (the box's maxlength; api.SAY_TEXT_CAP)

  const ALOUD_LIVE = ['speaking', 'waiting', 'listening', 'hearing', 'asking', 'thinking'];      // a session reading or listening here (not starting, not paused)

  const ALOUD_ICON = { play: '<svg width="14" height="14" viewBox="0 0 14 14" fill="currentColor"><path d="M3 1.5v11l9.5-5.5z"/></svg>', pause: '<svg width="14" height="14" viewBox="0 0 14 14" fill="currentColor"><rect x="2.5" y="1.5" width="3.2" height="11" rx="0.8"/><rect x="8.3" y="1.5" width="3.2" height="11" rx="0.8"/></svg>', mic: '<svg width="14" height="14" viewBox="0 0 14 14" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"><rect x="4.75" y="1" width="4.5" height="7.5" rx="2.25"/><path d="M2.5 6.5a4.5 4.5 0 0 0 9 0M7 11v2"/></svg>', type: '<svg width="14" height="14" viewBox="0 0 14 14" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linecap="round"><rect x="1" y="3.25" width="12" height="7.5" rx="1.3"/><path d="M3.6 5.9h.01M5.8 5.9h.01M8.2 5.9h.01M10.4 5.9h.01M4.6 8.3h4.8"/></svg>' };

  const SILENT_WAV = 'data:audio/wav;base64,UklGRnQAAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YVAAAACAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgA==';

  const RV_SETTLE_MS = 400;      // a tap on the decisions this soon after a new item came in front is not taken

  const RV_FREE = /^(?:say|list|next|back|first|continue|end|goto:)/;

  const rvSettles = (opt, inCard) => inCard && !RV_FREE.test(String(opt || ''));
  function aloudAhead() {
    const v = rp.view, n = v && v.ahead, s = aloud.session;
    if (!s || !n || !n.spoken || n.key === aloud.ahead || !ALOUD_LIVE.includes(aloud.state)) return;
    aloud.ahead = n.key;
    api('/api/aloud/speak', { method: 'POST', body: JSON.stringify({ session_id: s.id, key: n.key }) })
      .then(r => { for (const c of r.clips || []) aloud.chain = aloud.chain.then(() => aloud.session === s ? aloudClip(c.id).then(() => {}, () => {}) : null); })
      .catch(e => { if (e && e.status === 409 && aloud.session === s) aloudLost((e.body || {}).live, (e.body || {}).why); });
  }
  function aloudAnswer(r, seq, req) {
    if (!r || aloud.turn !== seq) return;
    if (r.claude && r.claude.seq != null && aloud.state === 'hearing') return aloudThink(r, req);
    aloud.turn = 0;
    const t = r.turn || {}, how = t.how, live = aloud.state === 'hearing';
    // A spoken, typed or tapped Apply: read in as the page's own, and its Undo offered as after the page's own Apply (task 10).
    if (r.applied && r.applied.batch_id != null) { lastBatch = r.applied.batch_id; rp.lastApply = r.applied.batch_id; const b = r.applied.batch_id; afterSpokenApply().then(() => toast('Applied', true, { batch: b })); }
    if (r.tray) trayAnswer(r.tray, null);
    // Noise and a dropped turn leave a question asked as it stands (the server keeps it); a lapsed one is gone.
    if (how === 'dropped' && t.what === 'lapsed') aloud.question = null;
    else if (how !== 'noise' && how !== 'dropped') aloud.question = r.question || null;
    if (!live) { aloudPassOf(r); return; }
    aloud.then = r.stop ? 'stop' : r.pause ? 'pause' : r.reread ? 'read' : 'listen';
    if (how === 'not_understood') aloud.heard = String(t.heard || '');
    else if (how === 'failed') aloud.note = 'Could not hear that: ' + (t.what || 'unknown');
    const all = how === 'noise' || !Array.isArray(r.reply) ? [] : r.reply;      // a dropped turn's is empty, but for a lapsed question's sentence
    // A tap's reply is words with no clip (`id` null): never played, shown on the bar as the note (the last sentence; the title
    // holds them all), and then the owner's turn, or the new front's reading.
    const words = all.filter(c => c && c.id == null && c.text), reply = all.filter(c => c && c.id != null);
    if (words.length) { aloud.note = String(words[words.length - 1].text); aloud.noteFull = [aloud.note, words.map(c => String(c.text)).join(' ')]; aloud.noteSeen = false; }
    const p = r.pass, front = p ? (p.state === 'checkpoint' ? 'checkpoint:' + p.cursor_key : (p.state === 'item' && p.cursor_key) || p.state) : null;
    if (p && front !== rp.drawn && aloud.then === 'listen') {
      if (words.length) aloud.noteSeen = true;      // the new front's reading takes its place: the card shows what was done
      aloud.lead = reply;
      passAnswer(p);
      afterPress('aloud-lead', () => { if (aloud.lead === reply && aloud.state === 'hearing') { aloud.lead = null; aloudReply(reply); } });
      return;
    }
    // Stop, pause or read again: held here and given to the reply, and a new item the pass brings in front waits for it
    // (aloudFront would read it, and reset `then`, under the reply: the review of 2026-11-21 found a spoken stop lost so).
    const then = aloud.then;
    aloud.hold = then !== 'listen';
    aloudPassOf(r);
    aloudReply(reply, then);
  }
  function aloudAnswerTap(yes) {
    const q = aloud.question;
    if (!q || q.kind === 'day' || aloud.turn || !aloud.session || !ALOUD_LIVE.includes(aloud.state)) return;      // a day is said or typed
    aloud.question = null;
    aloudCut();
    aloudSend({ answer: yes ? 'yes' : 'no', question: q.seq }, q);
  }
  function aloudAudio() { return document.getElementById('aloud-audio'); }
  function aloudAudioSession() {
    try { const s = navigator.audioSession; return s && typeof s === 'object' ? s : null; } catch (_) { return null; }
  }
  function aloudBar() {
    if (aloud.keys) aloudMediaState();
    const el = document.getElementById('aloud'), row = document.getElementById('aloud-row'); if (!el || !row) return;
    const html = ui.tab === 'review' && ui.page === null ? aloudBarHtml() : '';
    if (row.aloudHtml !== html) { row.innerHTML = html; row.aloudHtml = html; }
    el.hidden = !html;
    el.className = 'aloud ' + (aloud.state === 'off' ? 'st-lost' : 'st-' + aloudShown()) + (aloud.claude && aloud.state !== 'off' ? ' claude' : '');      // claude: the reply's row keeps its height (P5)
    const form = document.getElementById('aloud-typed'), box = document.getElementById('aloud-type');
    if (form && form.hidden !== !aloud.typeOpen) form.hidden = !aloud.typeOpen;
    const hint = document.getElementById('aloud-hint'), wait = !!(aloud.typeOpen && aloud.waitHint);
    if (hint) { if (hint.hidden !== !wait) hint.hidden = !wait; if (hint.textContent !== (wait ? ALOUD_TYPED.wait : '')) hint.textContent = wait ? ALOUD_TYPED.wait : ''; }
    if (box && document.activeElement !== box && box.value !== draft.aloudType) box.value = draft.aloudType;
    if (document.body) document.body.classList.toggle('aloud-on', !!html);
  }
  function aloudBarHtml() {
    const st = aloud.state;
    const btn = (k, icon, label, attrs) => `<button class="ab" data-aloud="${k}" aria-label="${label}" title="${label}"${attrs || ''}><span class="ai" aria-hidden="true">${icon}</span><span class="al">${label}</span></button>`;
    if (st === 'off') {
      if (!aloud.lost) return '';
      return `<span class="adot" aria-hidden="true"></span><span class="atext lost" role="status">${esc(aloud.lost)}</span><span class="abtns">${aloud.info && aloud.info.ready ? btn('start', ALOUD_ICON.play, 'Start again') : ''}${btn('dismiss', '✕', 'Close')}</span>`;
    }
    const note = st !== 'speaking' && st !== 'starting' && st !== 'hearing' && st !== 'thinking' && aloud.note;      // never said aloud: announced, and wrapped rather than cut
    const between = st === 'speaking' && aloud.claude && aloud.claude.idle;      // between two sentences of a reply: the tool at work, if any
    let text = between ? aloud.claude.status || aloud.last : st === 'speaking' || st === 'starting' ? aloud.last : st === 'hearing' ? '' : st === 'thinking' ? aloudThinkingText() : note || (aloud.heard ? `Heard “${aloud.heard}”` : '') || aloud.last;
    const mic = aloud.mic === 'open' && (st === 'speaking' || st === 'listening' || st === 'asking' || st === 'hearing' || st === 'thinking')
      ? btn('mic', ALOUD_ICON.mic, 'Listen', st === 'hearing' || aloud.claude ? ' disabled' : '') : '';
    const type = st !== 'starting' ? btn('type', ALOUD_ICON.type, 'Type', ` aria-expanded="${!!aloud.typeOpen}"`) : '';
    const buttons = mic + type + (st === 'waiting' || st === 'listening' || st === 'asking' ? btn('again', '↻', 'Read again') : '')
      + (st === 'paused' ? btn('resume', ALOUD_ICON.play, 'Resume') : st === 'starting' ? '' : btn('pause', ALOUD_ICON.pause, 'Pause'))
      + btn('stop', '✕', 'Stop');
    const q = aloud.question && st !== 'paused' && st !== 'starting' ? aloud.question : null;
    if (q && !note) text = '';      // the question's own line holds the words its clips say
    const off = aloud.turn ? ' disabled' : '';
    const yn = q && q.kind !== 'day';
    const ask = q ? `<div class="aask"><span class="aq" id="aloud-q" aria-hidden="true" title="${esc(q.ask)}">${esc(q.ask)}</span>` + (yn ? `<span class="ayn">`
      + `<button class="ayes" data-aloud="yes" aria-describedby="aloud-q"${off}>Yes</button><button class="ano" data-aloud="no" aria-describedby="aloud-q"${off}>No</button></span>` : '') + `</div>` : '';
    const word = ALOUD_WORD[st === 'speaking' && aloud.claude ? 'answering' : aloudShown()] || '';      // B9: Claude's reply is Answering, the item's own reading Reading
    const full = note && aloud.noteFull && aloud.noteFull[0] === note && aloud.noteFull[1] !== note ? aloud.noteFull[1] : '';      // a reply of several sentences
    return `<span class="adot" aria-hidden="true"></span><b class="aword" role="status">${word}</b>${note ? `<span class="atext anote" role="status"${full ? ` title="${esc(full)}"` : ''}>${esc(text)}</span>` : `<span class="atext" aria-hidden="true">${esc(text)}</span>`}<span class="abtns">${buttons}</span>${ask}`;
  }
  function aloudBlip() {
    const x = aloud.ctx;
    if (!x || x.state !== 'running' || typeof x.createOscillator !== 'function') return;
    try {
      const o = x.createOscillator(), g = x.createGain(), at = x.currentTime;
      o.frequency.value = 660; g.gain.value = 0.08;
      o.connect(g); g.connect(x.destination);
      o.start(at); o.stop(at + 0.12);
    } catch (_) {}
  }
  function aloudClaudeEnd() {
    const c = aloud.claude;
    aloudReplyGo();
    aloud.turn = 0;
    if (c && rp.drawn !== c.front) return aloudReadFront();
    if (c && c.question) aloud.question = c.question;
    aloudListen();
  }
  function aloudClaudeFailed(e) {
    const c = aloud.claude; if (!c) return;
    const own = e && (e.status === 409 || e.message === 'signed out');
    if (!own) aloudReleased(c);      // the server's turn may still be running: the next say lets it go there (A8)
    aloudReplyGo();
    ++aloud.seq;
    const a = aloudAudio(); if (a) a.pause();
    aloud.queue = []; aloud.fetching = 0; aloud.then = 'listen'; aloud.hold = false;
    if (aloud.state === 'speaking') aloud.state = 'thinking';
    if (own) { aloudTurnFailed(e, c.seq, { by: c.by }); return; }
    // B9: the page's own sentence about the request; the sentence was heard and reached Factotum, so never "Could not hear".
    if (aloud.turn !== c.seq) return;
    aloud.turn = 0;
    aloudReread();      // something may have been staged
    if (aloud.state !== 'thinking') return;
    aloud.note = ALOUD_REPLY.late; aloud.noteSeen = false; aloud.noteFull = null;
    aloudListen(true);
  }
  function aloudClip(id) {
    const have = aloud.blobs.get(id);
    if (have) { aloud.blobs.delete(id); aloud.blobs.set(id, have); return have; }
    const p = fetch('/api/aloud/audio/' + encodeURIComponent(id), { redirect: 'manual', credentials: 'same-origin' }).catch(netFail).then(async r => {
      noteBuild(r);
      if (expired(r)) { signedOut(); throw new Error('signed out'); }
      if (!r.ok) { const j = await r.json().catch(() => null); const e = new Error(r.status); e.status = r.status; e.body = j; if (j && typeof j.detail === 'string') e.detail = j.detail; throw e; }
      return URL.createObjectURL(await r.blob());
    });
    aloud.blobs.set(id, p);
    p.catch(() => { if (aloud.blobs.get(id) === p) aloud.blobs.delete(id); });
    const keep = new Set(aloud.queue.map(c => c.id).concat([id]));
    for (const [k, q] of [...aloud.blobs]) {
      if (aloud.blobs.size <= ALOUD_BLOBS) break;
      if (keep.has(k)) continue;
      aloud.blobs.delete(k); q.then(u => URL.revokeObjectURL(u), () => {});
    }
    return p;
  }
  function aloudCounts(e) {
    const t = e && e.target;
    if (e.type === 'keydown' && ALOUD_PRESS_KEYS.includes(e.key)) return true;
    const b = t && t.closest && t.closest('[data-opt]');
    if (b) {
      const opt = String((b.dataset || {}).opt || '');
      if (!(b.closest && b.closest('#panel')) || ALOUD_NOT_PRESS.test(opt)) return false;
      return !(rvSettles(opt, !!b.closest('.review .card')) && Date.now() - rp.drawnAt < RV_SETTLE_MS);
    }
    return !!(t && t.closest && t.closest('#tray-apply, #tray-apply-sel'));
  }
  function aloudCtxWake() {
    const c = aloud.ctx;
    if (c && c.state !== 'running' && c.state !== 'closed') { try { Promise.resolve(c.resume()).catch(() => {}); } catch (_) {} }
  }
  function aloudCut() {
    if (aloud.state !== 'speaking') return;
    if (aloud.key && aloud.keyRead === aloud.key) aloudSaid(aloud.key);
    aloudHush();
  }
  function aloudDeaf(play) {
    clearTimeout(aloud.earT); aloud.earT = null; ++aloud.listenTok; clearTimeout(aloud.frameT); aloud.frameT = null;
    if (aloud.uttFront && !aloud.ending) aloud.discard = true;
    aloud.speech = aloud.quiet = aloud.frames = 0;
    if (aloud.ears) {
      aloud.ears = false;
      const v = aloud.vad;
      if (v) aloudVadDo(() => v.pause()).catch(() => {});
    }
    if (play && aloud.earbud) aloudMicLetGo();
  }
  function aloudDeniedHtml() {
    if (!(aloud.info && aloud.info.ready)) return '';
    return `<div class="hint warn aloud-denied" id="aloud-denied">${esc(aloudDeniedText())}</div>`;
  }
  function aloudDeniedText() { return aloud.state === 'off' && aloud.perm === 'denied' && aloudListenOn() ? ALOUD_PERM.denied : ''; }
  function aloudDevice(name) {
    try { return !!ALOUD_DEVICE[name] && localStorage.getItem(ALOUD_DEVICE[name]) === '1'; } catch (_) { return false; }
  }
  function aloudDeviceHtml() {
    const box = (name, label, sub) => `<div class="field"><label for="aloud-dev-${name}">${label}<span class="sub">${sub}</span></label><div><label class="sw"><input type="checkbox" id="aloud-dev-${name}" data-aloud-dev="${name}"${aloudDevice(name) ? ' checked' : ''}><span>On</span></label></div></div>`;
    return box('earbud', 'Earbud press interrupts (this device)', 'The microphone closes while Review aloud speaks, so an earbud press can stop the voice, and the phone plays at full loudness. Listening starts a moment later.')
      + (aloudAudioSession() ? box('session', 'Tell the phone when it speaks and when it listens (this device)', 'Try this if the voice is quiet while listening is on.') : '');
  }
  function aloudDeviceSet(name, on) {
    if (!ALOUD_DEVICE[name]) return;
    try { if (on) localStorage.setItem(ALOUD_DEVICE[name], '1'); else localStorage.removeItem(ALOUD_DEVICE[name]); } catch (_) {}
    if (on) return;
    if (name === 'earbud') { if (aloud.keys) aloudMediaKeys(false); aloud.earbud = false; }
    if (name === 'session' && aloud.stype) { aloudSessionType('end'); aloud.stype = false; }
  }
  function aloudEars() {
    const v = aloud.vad;
    if (!v || aloud.ears || (aloud.state !== 'listening' && aloud.state !== 'asking')) return;
    if (aloudTyping()) return;      // the typed box has focus: the detector waits for its blur (aloudTypeBlur)
    aloud.speech = aloud.quiet = aloud.frames = 0; aloud.uttFront = null; aloud.uttAt = null; aloud.discard = false; aloud.ending = false;
    aloudCtxWake();
    if (aloud.stype) aloudSessionType('listen');
    aloud.ears = true;
    const mic = aloud.micTok;
    aloudVadDo(() => v.start()).then(() => {
      if (!aloud.earbud || mic !== aloud.micTok || aloud.vad !== v || !aloud.ears) return;      // whichever listen began it (N3)
      aloud.earWait = false; aloudBar();      // the microphone is open again: Listening… now (M4)
      // No frame within noFramesMs of the start: the stream was asked for again but nothing reaches the detector (M6).
      clearTimeout(aloud.frameT);
      aloud.frameT = setTimeout(() => { aloud.frameT = null; if (mic === aloud.micTok && aloud.ears && aloud.vad === v) aloudMicAgain(); }, ALOUD_EAR.noFramesMs);
    }, () => { if (aloud.vad === v) aloudMicFail('failed'); });
  }
  function aloudEnd() {
    ++aloud.seq;
    const a = aloudAudio(); if (a) { a.onended = a.onerror = null; aloudUnwatch(a); a.pause(); }
    clearTimeout(aloud.idle); aloud.idle = null;
    aloudRelease();
    aloudMicClose();
    if (aloud.keys) aloudMediaKeys(false);
    if (aloud.stype) aloudSessionType('end');
    aloud.earbud = false; aloud.stype = false; aloud.reopening = null; aloud.letGoing = false; aloud.earWait = false;
    aloud.state = 'off'; aloud.session = null; aloud.key = null; aloud.saidKey = null; aloud.queue = []; aloud.last = ''; aloud.ahead = null;
    clearTimeout(aloud.hideT); aloud.hideT = null; clearTimeout(aloud.sayT); aloud.sayT = null;
    aloudLetGo();      // a say in flight is aborted: its late answer is never this page's
    aloud.vadQ = Promise.resolve();      // a detector call that never settled stays with this session, never the next one's
    aloud.hold = false; aloud.keyRead = null; aloud.typed = false; aloud.typeOpen = false;      // the typed row closes; its text stays in draft
    // turnSeq keeps counting: an older session's answer never matches a newer turn.
    aloud.mic = ''; aloud.turn = 0; aloud.heard = ''; aloud.note = ''; aloud.noteSeen = false; aloud.noteFull = null; aloud.question = null; aloud.lead = null; aloud.then = 'listen'; aloud.fetching = 0;
    aloud.endAt = null; aloud.tail = ''; aloud.uttAt = null;      // no clip of this session has played; muteT went with aloudMicClose
    aloud.endSaid = null;      // the poll, its bounds and the Claude turn went with aloudLetGo
    aloud.discard = false; aloud.chain = Promise.resolve(); aloud.released = null; aloud.waitHint = false; aloud.placeAfter = null;
    for (const p of aloud.blobs.values()) p.then(u => URL.revokeObjectURL(u), () => {});
    aloud.blobs.clear();
  }
  async function aloudEndNow() {
    const v = aloud.vad;
    if (aloud.ending || !v || !aloud.ears) return;
    aloud.ending = true; aloud.ears = false;
    const tok = aloud.listenTok, sent = aloud.turnSeq;
    try { await aloudVadDo(() => v.pause()); } catch (_) {}
    aloud.ending = false;
    if (tok === aloud.listenTok && aloud.turnSeq === sent) aloudListen(true);
  }
  function aloudFailed(e) {
    if (e && e.status === 409) { aloudLost((e.body || {}).live, (e.body || {}).why); return; }
    if (e && e.message === 'signed out') { aloudEnd(); aloudBar(); return; }
    if (e && e.status === 400) { aloudEnd(); aloud.lost = 'Review aloud stopped: ' + aloudWhy(e); aloudInfo().then(aloudBar); aloudRedraw(); return; }
    if (aloud.then === 'done') { aloudStop('stopped'); aloudRedraw(); return; }      // the pass ended with an Apply: it stops even unsaid
    ++aloud.seq;
    const a = aloudAudio(); if (a) a.pause();
    aloud.queue = []; aloud.lead = null; aloud.fetching = 0; aloud.then = 'listen'; aloud.hold = false; aloud.last = 'Could not read this item: ' + aloudWhy(e);
    aloudListen();
    if (e && e.status === 503) aloudInfo();      // the worker's failure is now GET /api/aloud's `error`: what Settings shows stays current
  }
  function aloudFieldHtml() {
    return '<div class="field"><label>What to try on the phone<span class="sub">The checks for Review aloud on a phone, with what to change when one fails.</span></label><div><a id="aloud-field-link" href="/static/aloud-field.html">What to try on the phone</a></div></div>';
  }
  function aloudFinal(r, c) {
    if (r.tray) trayAnswer(r.tray, null);
    if (r.pass) passAnswer(r.pass);
    if (!r.tray || !r.pass) aloudReread();
    c.question = r.question || null;      // drawn once the reply's clips have ended (aloudClaudeEnd), never while one is said
    const m = /^([ts]):(\d+)$/.exec(c.front);
    if (m) afterPress('aloud-place', () => loadPlace(placeOf(m[1] === 't' ? 'review' : 'suggestion', +m[2])));      // a group, the checkpoint, the end: none
    if (!aloud.queue.length && (aloud.state === 'thinking' || c.idle)) { c.idle = false; aloudQueueEnd(); } else aloudBar();
  }
  async function aloudFinish() {
    const seq = ++aloud.seq, s = aloud.session; if (!s) return;
    aloudDeaf();
    const a = aloudAudio(); if (a) a.pause();
    clearTimeout(aloud.idle);
    const lead = aloud.lead || []; aloud.lead = null;
    aloud.question = null; aloud.key = null; aloud.keyRead = null; aloud.queue = lead.slice(); aloud.last = ''; aloud.then = 'done'; aloud.hold = true; aloud.state = 'speaking';
    aloudBar();
    aloud.fetching = seq;
    if (aloud.queue.length) aloudPlayNext(seq);
    let r;
    try { r = await api('/api/aloud/speak', { method: 'POST', body: JSON.stringify({ session_id: s.id, say: 'finished' }) }); }
    catch (e) {
      if (seq !== aloud.seq) return;
      aloud.fetching = 0;
      if (e && e.status === 409) aloudLost((e.body || {}).live, (e.body || {}).why); else { aloudStop('stopped'); aloudRedraw(); }
      return;
    }
    if (seq !== aloud.seq) return;
    aloud.fetching = 0;
    const idle = !aloud.queue.length;
    aloud.queue.push(...(r.clips || []));
    if (idle) aloudPlayNext(seq);
  }
  function aloudFrame(p) {
    if (aloud.frameT) { clearTimeout(aloud.frameT); aloud.frameT = null; }      // a frame came: the detector is fed (M6)
    if (!aloud.ears || aloud.ending) return;
    const x = p && typeof p.isSpeech === 'number' ? p.isSpeech : 0;
    if (x >= ALOUD_EAR.positiveSpeechThreshold) { aloud.speech++; aloud.quiet = 0; }
    else if (aloud.speech && x < ALOUD_EAR.negativeSpeechThreshold) aloud.quiet++;
    if (!aloud.speech) return;
    aloud.frames++;
    if (aloud.frames * 32 + ALOUD_EAR.preSpeechPadMs >= ALOUD_EAR.maxUtteranceMs || (aloud.speech * 32 < ALOUD_EAR.shortSpeechMs && aloud.quiet * 32 >= ALOUD_EAR.shortEndMs)) aloudEndNow();
  }
  function aloudFront(key) {
    if (!ALOUD_LIVE.includes(aloud.state)) return;      // off; starting reads the front itself; paused waits for Resume
    if (aloud.hold) return;      // a reply that ends in stop, pause or read again is playing, or a sentence's reply: it decides what comes after
    if (aloud.state === 'hearing') aloud.turn = 0;
    if ((key === 'end' || key === 'empty') && aloud.endSaid !== aloudPassKey()) return aloudSpeak(null, 'end');
    if (key === 'finished' && rp.finished && rp.finished.why === 'applied') {
      if (aloud.state === 'speaking' && aloud.queue.length) { aloud.then = 'finish'; aloud.hold = true; return; }
      return aloudFinish();
    }
    const v = rp.view;
    if (v && v.state === 'item' && v.cursor_key === key && v.current && v.current.spoken) aloudSpeak(key);
    else if (aloud.lead) { const lead = aloud.lead; aloud.lead = null; aloudReply(lead); }
    else aloudHush();
  }
  function aloudHidden(hidden) {
    if (hidden) aloudPause('hidden');
  }
  function aloudHush() {
    ++aloud.seq;
    const a = aloudAudio(); if (a) a.pause();
    aloud.queue = []; aloud.lead = null; aloud.fetching = 0; aloud.then = 'listen'; aloud.hold = false;
    aloudListen();
  }
  function aloudIdle() {
    clearTimeout(aloud.idle);
    aloud.idle = setTimeout(() => { if (aloud.state === 'waiting' || aloud.state === 'listening' || aloud.state === 'asking') aloudPause('idle'); }, ALOUD_IDLE_MS);
  }
  async function aloudInfo() {
    if (aloud.info === null) aloud.info = { enabled: false, ready: false, why: null, error: null, voice: null, live: null, listen: false, listen_why: null, ear_error: null };
    try { aloud.info = await api('/api/aloud'); aloudTune(aloud.info && aloud.info.tune); } catch (_) {}
    aloudPermission();
    return aloud.info;
  }
  function aloudLetGo() {
    const req = aloud.sayReq; aloud.sayReq = null;
    clearTimeout(aloud.sayT); aloud.sayT = null;
    if (req && req.ac) { try { req.ac.abort(); } catch (_) {} }
    aloudReplyGo();
  }
  function aloudLetGoDone() { clearTimeout(aloud.letGoT); aloud.letGoT = null; aloud.letGoing = false; }
  function aloudLetReplyGo(counted) {
    const c = aloud.claude;
    if (!counted) aloudReleased(c, true);      // the server's turn was not passed: the next say lets it go there (A8)
    aloudLetGo(); aloud.turn = 0; aloudHush(); if (!counted) aloudReread();
  }
  function aloudListen(now) {
    if (!ALOUD_LIVE.includes(aloud.state)) return;
    if (aloud.note) aloud.noteSeen = true;
    if (aloud.mic !== 'open' || !aloud.vad) { aloud.state = 'waiting'; aloudIdle(); aloudBar(); return; }
    aloud.state = aloud.question && aloud.question.kind !== 'day' ? 'asking' : 'listening';      // "Which day?" is answered by a day
    if (aloud.earbud && !aloud.ears) aloud.earWait = true;      // earbud mode: Your turn until the microphone is open again (aloudEars)
    aloudIdle(); aloudBar();
    clearTimeout(aloud.earT);
    const tok = ++aloud.listenTok;
    aloud.earT = setTimeout(() => { if (tok !== aloud.listenTok) return; aloud.earT = null; aloudEars(); }, now ? 0 : ALOUD_EAR.echoTailMs);
  }
  function aloudListenError(on) {
    const i = aloud.info || {};
    return on && i.enabled && i.ear_error ? 'Listening failed last time: ' + i.ear_error : '';
  }
  function aloudListenOn() {
    const box = document.getElementById('s-review.aloud.listen');
    return box ? !!box.checked : !!(aloud.info && aloud.info.listen);
  }
  function aloudListenWhy(on) {
    const i = aloud.info || {};
    return on && i.enabled && i.listen_why && i.listen_why !== i.why ? String(i.listen_why) : '';
  }
  function aloudLost(live, why) {
    if (!aloudOn()) return;
    aloudEnd();
    aloud.lost = live ? `Review aloud moved to ${live.device || 'another device'}` : 'Review aloud stopped. Tap to start again.';
    aloudRedraw();
  }
  function aloudMediaAction(action) {
    if (!aloud.keys || !aloud.session || ui.tab !== 'review' || ui.page !== null || document.hidden) return;
    const so = document.getElementById('signedout'); if (so && !so.hidden) return;
    if (action === 'nexttrack' || action === 'previoustrack') {
      const f = document.activeElement;
      if (ui.sheet || (f && typeof f.matches === 'function' && f.matches('input, select, textarea, [contenteditable]'))) return;
    }
    const st = aloud.state;
    if (st === 'off' || st === 'starting') return;
    if (action === 'nexttrack') { document.body.dispatchEvent(new KeyboardEvent('keydown', { key: ']', bubbles: true })); return; }
    if (action === 'previoustrack') { if (!aloud.hold && (st === 'waiting' || st === 'listening' || st === 'asking' || (st === 'speaking' && !aloud.claude))) aloudReadFront(); return; }
    if (st === 'speaking') { if (aloud.claude) aloudLetReplyGo(false); else aloudCut(); return; }
    if (st === 'paused' && !(aloud.info && aloud.info.listen && aloud.mic === '')) aloudResume(true);
  }
  function aloudMediaKeys(on) {
    aloud.keys = !!on;
    let ms = null;
    try { ms = navigator.mediaSession || null; } catch (_) {}
    if (!ms || typeof ms.setActionHandler !== 'function') return;
    for (const a of ALOUD_MEDIA) { try { ms.setActionHandler(a, on ? () => aloudMediaAction(a) : null); } catch (_) {} }
    try { ms.metadata = on && typeof MediaMetadata === 'function' ? new MediaMetadata({ title: 'Review aloud', artist: 'Factotum' }) : null; } catch (_) {}
    if (on) aloudMediaState();
    else { try { ms.playbackState = 'none'; } catch (_) {} }
  }
  function aloudMediaState() {
    try {
      const ms = navigator.mediaSession, want = aloud.state === 'speaking' ? 'playing' : 'paused';
      if (ms && ms.playbackState !== want) ms.playbackState = want;
    } catch (_) {}
  }
  function aloudMicAgain() {
    if (!aloudOn()) return;
    aloudMicClose(); aloud.mic = '';
    aloudSessionType('end');
    aloud.note = ALOUD_MIC.again; aloud.noteSeen = true; aloud.noteFull = null;
    if (ALOUD_LIVE.includes(aloud.state)) aloudPause('mic'); else aloudBar();
  }
  function aloudMicAsk() {
    if (!(aloud.info && aloud.info.listen) || aloud.mic === 'asking' || aloud.mic === 'open') return;
    const md = navigator.mediaDevices;
    if (!md || typeof md.getUserMedia !== 'function') { aloudMicFail('missing'); return; }
    aloud.mic = 'asking';
    try { aloud.micP = md.getUserMedia(ALOUD_MIC_WANT); }
    catch (e) { aloud.micP = Promise.reject(e); }
    aloud.micP.catch(() => {});
    try { if (!aloud.ctx) aloud.ctx = new AudioContext(); } catch (_) { aloud.ctx = null; }
  }
  function aloudMicClose() {
    ++aloud.micTok; ++aloud.listenTok;
    clearTimeout(aloud.earT); aloud.earT = null; clearTimeout(aloud.frameT); aloud.frameT = null;
    aloudLetGoDone(); aloud.earWait = false;
    const v = aloud.vad, s = aloud.stream, c = aloud.ctx;
    aloud.vad = null; aloud.stream = null; aloud.ctx = null; aloud.micP = null; aloud.ears = false; aloud.ending = false; aloud.uttFront = null; aloud.uttAt = null;
    clearTimeout(aloud.muteT); aloud.muteT = null;
    aloud.speech = aloud.quiet = aloud.frames = 0;
    if (v) { try { Promise.resolve(v.destroy()).catch(() => {}); } catch (_) {} }
    if (s) { try { s.getTracks().forEach(t => t.stop()); } catch (_) {} }
    if (c) { try { Promise.resolve(c.close()).catch(() => {}); } catch (_) {} }
  }
  function aloudMicFail(kind) {
    aloudMicClose();
    aloud.mic = kind; aloud.note = ALOUD_MIC[kind] || '';
    aloud.noteSeen = aloud.state === 'waiting' || aloud.state === 'listening' || aloud.state === 'asking';      // the owner's turn already: on the bar now
    if (aloud.state === 'listening' || aloud.state === 'asking') { aloud.state = 'waiting'; aloudIdle(); }
    aloudBar();
  }
  function aloudMicGone(tok) {
    if (tok !== aloud.micTok || aloud.mic !== 'open' || !aloudOn()) return;
    aloudMicClose(); aloud.mic = '';
    aloudSessionType('end');
    aloud.note = ALOUD_MIC.lost; aloud.noteSeen = true; aloud.noteFull = null;
    if (ALOUD_LIVE.includes(aloud.state)) aloudPause('mic'); else aloudBar();
  }
  function aloudMicLetGo() {
    const s = aloud.stream;
    if (!aloud.earbud || aloud.mic !== 'open' || aloud.ears || !s) return;
    clearTimeout(aloud.muteT); aloud.muteT = null;
    let tracks = [];
    try { tracks = s.getTracks(); } catch (_) {}
    // A pause the phone makes because the capture stopped (a route change) arrives as an event after the stop: the watchdog
    // takes it as the page's own for letGoMs (aloudWatch: played once, then the stall timer judges).
    aloud.letGoing = true;
    clearTimeout(aloud.letGoT);
    const tok = aloud.micTok;
    aloud.letGoT = setTimeout(() => { if (tok === aloud.micTok) aloudLetGoDone(); }, ALOUD_EAR.letGoMs);
    for (const t of tracks) { try { t.onended = t.onmute = t.onunmute = null; t.stop(); } catch (_) {} }
  }
  async function aloudMicOpen() {
    const tok = aloud.micTok, p = aloud.micP;
    if (!p || aloud.mic !== 'asking') return;
    let stream;
    try { stream = await p; }
    catch (e) {
      if (tok === aloud.micTok) aloudMicFail(e && (e.name === 'NotAllowedError' || e.name === 'SecurityError' || e.name === 'PermissionDeniedError') ? 'refused' : 'missing');
      return;
    }
    if (tok !== aloud.micTok) { try { stream.getTracks().forEach(t => t.stop()); } catch (_) {} return; }
    aloud.stream = stream;
    aloudMicWatch(stream, aloud.ctx, tok);
    let v;
    try {
      const vad = await aloudVadScript();
      if (tok !== aloud.micTok) return;      // closed meanwhile: the stream went with it
      v = await vad.MicVAD.new({
        model: 'v5', baseAssetPath: ALOUD_VAD, onnxWASMBasePath: ALOUD_VAD, audioContext: aloud.ctx || undefined,
        getStream: aloud.earbud ? aloudStreamNow : async () => stream, resumeStream: aloud.earbud ? aloudStreamNow : async () => stream, pauseStream: async () => {},
        startOnLoad: false, submitUserSpeechOnPause: true,
        minSpeechMs: ALOUD_EAR.minSpeechMs, preSpeechPadMs: ALOUD_EAR.preSpeechPadMs, redemptionMs: ALOUD_EAR.redemptionMs,
        positiveSpeechThreshold: ALOUD_EAR.positiveSpeechThreshold, negativeSpeechThreshold: ALOUD_EAR.negativeSpeechThreshold,
        onSpeechStart: aloudSpeechStart, onSpeechEnd: aloudUtterance, onVADMisfire: aloudMisfire, onFrameProcessed: aloudFrame,
      });
      if (tok !== aloud.micTok) { Promise.resolve(v.destroy()).catch(() => {}); return; }
      // The worklet loaded and the graph built now, so a failure is said at once and the first listen is quick; only while
      // nothing plays (the detector never runs under the app's own voice), else the first listen does it.
      const a = aloudAudio();
      if (!a || a.paused) { await aloudVadDo(() => v.start()); await aloudVadDo(() => v.pause()); }
      if (tok !== aloud.micTok) { Promise.resolve(v.destroy()).catch(() => {}); return; }
    } catch (e) {
      if (v) Promise.resolve(v.destroy()).catch(() => {});      // made, then failed or closed meanwhile: never left behind
      if (tok === aloud.micTok) { console.error('Review aloud: the detector did not load', e); aloudMicFail('failed'); }
      return;
    }
    aloud.vad = v; aloud.mic = 'open';
    if (aloud.earbud && aloud.state === 'speaking') aloudMicLetGo();      // the stream came while a clip plays: earbud mode lets it go
    if (aloud.state === 'waiting' || aloud.state === 'listening' || aloud.state === 'asking') aloudListen();
  }
  function aloudMicPress() {
    if (aloud.mic !== 'open' || aloud.claude) return;      // deaf while a sentence's reply is made and said
    if (aloud.state === 'speaking') aloudCut();
    else if (aloud.state === 'listening' || aloud.state === 'asking') { if (aloud.ears) aloudEndNow(); else aloudListen(true); }
  }
  function aloudMicWatch(stream, ctx, tok) {
    let tracks = [];
    try { tracks = stream.getAudioTracks(); } catch (_) {}
    for (const t of tracks) {
      t.onended = () => aloudMicGone(tok);
      t.onmute = () => { if (tok !== aloud.micTok) return; clearTimeout(aloud.muteT); aloud.muteT = setTimeout(() => { aloud.muteT = null; aloudMicGone(tok); }, ALOUD_MUTE_MS); };
      t.onunmute = () => { if (tok !== aloud.micTok) return; clearTimeout(aloud.muteT); aloud.muteT = null; };
    }
    if (ctx) ctx.onstatechange = () => { if (tok === aloud.micTok && ctx.state === 'closed') aloudMicGone(tok); };
  }
  function aloudMisfire() { aloud.uttFront = null; aloud.uttAt = null; aloud.discard = false; aloud.speech = aloud.quiet = aloud.frames = 0; }
  function aloudOn() { return aloud.state !== 'off'; }
  async function aloudOpen(tok) {
    let r;
    try { r = await api('/api/aloud/start', { method: 'POST', body: JSON.stringify({ device: deviceLabel() }) }); }
    catch (e) {
      if (aloud.state === 'starting' && tok === aloud.startTok) { aloudEnd(); aloud.lost = 'Could not start Review aloud: ' + aloudWhy(e); aloudInfo().then(aloudBar); aloudRedraw(); }
      return false;
    }
    if (aloud.state !== 'starting' || tok !== aloud.startTok) {
      if (r && r.session) api('/api/aloud/stop', { method: 'POST', body: JSON.stringify({ session_id: r.session.id, why: 'stopped' }) }).catch(() => {});
      return false;
    }
    aloud.session = r.session;
    return true;
  }
  function aloudOpened() {
    aloud.state = 'waiting';
    if (aloud.earbud && !aloud.keys) aloudMediaKeys(true);      // earbud mode: an earbud press arrives as a media key
    if (document.hidden) { aloudPause('hidden'); aloudRedraw(); return; }
    aloudWake();
    aloudRedraw();
    aloudReadFront();
  }
  function aloudPassKey() { return rp.view && rp.view.id != null ? rp.view.id : String(rp.drawn); }
  function aloudPassOf(r) {
    if (r.pass === undefined) return;
    if (r.pass === null && r.applied && r.applied.batch_id != null) {
      passReread(true).then(() => afterPress('review', () => { if (ui.tab === 'review' && ui.page === null && !typingNow()) render(); }));
      return;
    }
    passAnswer(r.pass);
  }
  function aloudPause(why) {
    if (!ALOUD_LIVE.includes(aloud.state)) return;
    if (aloud.claude) { aloudReleased(aloud.claude); aloudReplyGo(); aloud.turn = 0; aloudReread(); }      // a sentence's reply is let go (nothing of it is said while paused); what it staged is read
    ++aloud.seq;
    aloudDeaf();
    const a = aloudAudio(); if (a) a.pause();
    clearTimeout(aloud.idle); aloud.idle = null;
    aloud.queue = []; aloud.last = ''; aloud.lead = null; aloud.then = 'listen'; aloud.hold = false; aloud.fetching = 0; aloud.question = null; aloud.state = 'paused';
    aloudRelease();
    clearTimeout(aloud.hideT);
    aloud.hideT = setTimeout(() => {
      aloud.hideT = null;
      if (aloud.state !== 'paused' || !(aloud.mic === 'open' || aloud.mic === 'asking')) return;
      aloudMicClose(); aloud.mic = '';
      aloudSessionType('end');      // nothing is captured now: the phone is told so (the next listen says play-and-record again)
      aloudBar();
    }, ALOUD_EAR.hiddenCloseMs);
    aloudBar();
    if (why === 'idle') aloudSay('paused');
  }
  function aloudPcm16(f32) {
    const n = f32.length, b = new Uint8Array(n * 2);
    for (let i = 0; i < n; i++) {
      const s = Math.max(-1, Math.min(1, f32[i] || 0)), v = s < 0 ? Math.round(s * 32768) : Math.round(s * 32767);
      b[2 * i] = v & 255; b[2 * i + 1] = (v >> 8) & 255;
    }
    let bin = '';
    for (let i = 0; i < b.length; i += 0x8000) bin += String.fromCharCode.apply(null, b.subarray(i, i + 0x8000));
    return btoa(bin);
  }
  function aloudPermDrawn() {
    const line = document.getElementById('aloud-perm');
    if (line) {
      const text = aloudPermText(aloudListenOn());
      if (line.textContent !== text) line.textContent = text;
      line.className = 'hint aloud-why' + (text && aloud.perm === 'denied' ? ' warn' : '');
    }
    const b = document.getElementById('aloud-start'); if (b) b.title = aloudStartTitle();
    const d = document.getElementById('aloud-denied'); if (d) { const t = aloudDeniedText(); if (d.textContent !== t) d.textContent = t; }
  }
  function aloudPermText(on) { return on && aloud.perm && ALOUD_PERM[aloud.perm] || ''; }
  async function aloudPermission() {
    let st = null, status = null;
    try {
      const p = navigator.permissions;
      if (p && typeof p.query === 'function') status = await p.query({ name: 'microphone' });
    } catch (_) { status = null; }
    const old = aloud.permStatus;
    if (old && old !== status) { try { old.onchange = null; } catch (_) {} }
    aloud.permStatus = status;
    if (status) {
      st = Object.prototype.hasOwnProperty.call(ALOUD_PERM, status.state) ? status.state : null;
      try { status.onchange = () => { if (aloud.permStatus !== status) return; aloud.perm = Object.prototype.hasOwnProperty.call(ALOUD_PERM, status.state) ? status.state : null; aloudPermDrawn(); }; } catch (_) {}
    }
    aloud.perm = st;
    aloudPermDrawn();
    return st;
  }
  function aloudPlaceReload(front) {
    const m = /^([ts]):(\d+)$/.exec(String(front || ''));
    if (m) afterPress('aloud-place', () => loadPlace(placeOf(m[1] === 't' ? 'review' : 'suggestion', +m[2])));
  }
  async function aloudPlayNext(seq, fail = aloudFailed) {
    if (seq !== aloud.seq) return;
    const c = aloud.queue[0], a = aloudAudio();
    if (!c) {
      if (aloud.fetching === seq) {      // the item's own clips are still on their way: they play when they come
        // A sentence's reply: more is being made. Between two of its sentences the bar stays Answering (B9: no flip to One
        // moment… each time); `idle` says nothing is playing, so the next sentence that comes plays at once.
        if (aloud.claude && aloud.state === 'speaking') { aloud.claude.idle = true; aloudBar(); }
        return;
      }
      if (aloud.state === 'speaking') aloudQueueEnd(); else aloudBar();
      return;
    }
    // A reply clip that fails (its fetch, or the element's error) is skipped with the rest of the reply; what was to come after
    // it still happens (aloudReplyFailed). Any other clip's failure is `fail`'s.
    const failed = e => { if (seq !== aloud.seq) return; if (a) aloudUnwatch(a); if (c.part === 'reply' && fail === aloudFailed) aloudReplyFailed(e, seq); else fail(e); };      // the watch goes first: aloudReplyFailed pauses the element with this seq
    let url;
    try { url = await aloudClip(c.id); }
    catch (e) { failed(e); return; }
    if (seq !== aloud.seq || !a) return;
    aloud.last = c.text || '';
    a.onended = () => {
      if (seq !== aloud.seq) return;
      aloudUnwatch(a);      // the gap before the next clip, and a reply's wait for its next sentence, never count
      aloud.endAt = performance.now(); aloud.tail = String(c.text || '');      // the app's last words: a say tells its echo from the owner
      aloud.queue.shift();
      if (c.part === 'say' && aloud.key && !aloud.queue.some(q => q.part === 'say')) aloudSaid(aloud.key);
      aloudPlayNext(seq, fail);
      aloudAhead();
    };
    a.onerror = () => failed({ detail: 'the sentence could not be played.' });
    if (fail === aloudFailed && aloud.session) aloudWatch(a, seq);      // a session's clip only: never Settings' Play, never the unlock
    aloudDeaf(true);      // a clip is about to play: in earbud mode the microphone goes too, before play()
    if (aloud.stype) aloudSessionType('speak');
    aloud.endAt = null; aloud.tail = '';      // a clip plays: nothing has ended yet (one cut short leaves no tail to compare)
    if (c.part !== 'reply' && aloud.key) aloud.keyRead = aloud.key;      // the item's own reading has begun (a reply before it is not)
    a.src = url;
    try { const p = a.play(); if (p && p.catch) p.catch(err => { if (seq === aloud.seq && err && err.name === 'NotAllowedError') { if (fail === aloudFailed) aloudPause('refused'); else fail(err); } }); } catch (_) {}
    aloudBar();
    if (aloud.queue[1]) aloudClip(aloud.queue[1].id).catch(() => {});      // the next sentence while this one plays
  }
  async function aloudPollReply(seq, after) {
    const s = aloud.session, c = aloud.claude;
    if (!s || !c || c.seq !== seq || aloud.replyReq) return;
    const ac = typeof AbortController === 'function' ? new AbortController() : null;
    const req = { seq, after, ac };
    aloud.replyReq = req;
    clearTimeout(aloud.replyT);
    aloud.replyT = setTimeout(() => {
      if (aloud.replyReq !== req) return;
      aloud.replyReq = null; aloud.replyT = null;
      if (ac) { try { ac.abort(); } catch (_) {} }
      aloudClaudeFailed({ detail: 'no answer from Factotum.', late: true });
    }, ALOUD_EAR.pollMs);
    let r;
    try { r = await api('/api/aloud/reply?session_id=' + encodeURIComponent(s.id) + '&seq=' + encodeURIComponent(seq) + '&after=' + encodeURIComponent(after), ac ? { signal: ac.signal } : {}); }
    catch (e) {
      if (aloud.replyReq !== req) return;
      aloud.replyReq = null; clearTimeout(aloud.replyT); aloud.replyT = null;
      aloudClaudeFailed(e);
      return;
    }
    if (aloud.replyReq !== req) return;
    aloud.replyReq = null; clearTimeout(aloud.replyT); aloud.replyT = null;
    aloudReplyCame(r || {}, req);
  }
  function aloudPress(e) {
    const st = aloud.state;
    if (st === 'waiting' || st === 'listening' || st === 'asking') aloudIdle();
    const t = e && e.target;
    if (!t || !t.closest || t.closest('#aloud')) return;
    if (e.type === 'keydown') {
      if (e.ctrlKey || e.metaKey || e.altKey || t.closest('input, select, textarea, [contenteditable]') || !ALOUD_KEYS.includes(e.key)) return;
    } else if (!t.closest(ALOUD_CONTROLS)) return;
    // A question asked is let go by a press the server counts too (it drops the question then), in any state of the session:
    // also while it is being read, and one kept while paused (ruling 28, item 3: Resume would draw it); a tab, the tray's
    // toggle, the list or a link keep it, with Yes and No (fix round 1). The press's own redraw draws the bar.
    const counted = aloudCounts(e);
    if (counted) aloud.question = null;
    if (st !== 'speaking' && st !== 'hearing' && st !== 'listening' && st !== 'asking' && st !== 'thinking') return;
    // A sentence's reply (thinking, or speaking it): any press on a control lets it go (Ruling 22: the poll aborted, the voice
    // stopped, nothing more of it said, its question never drawn). A counted press's answer brings the next item, which is
    // read; after any other the tray and the pass are read again (the server's turn was not passed and may still stage) and
    // it listens: he is doing what he tapped. The bar's own buttons never reach here.
    if (aloud.claude) { aloudLetReplyGo(counted); return; }
    if (st === 'speaking') {
      if (aloud.key && aloud.keyRead === aloud.key) aloudSaid(aloud.key);      // one of its own clips was heard, not only a reply before it
      aloudHush();
      return;
    }
    if (st === 'hearing') { if (counted) { aloud.turn = 0; aloudLetGo(); aloudListen(); } return; }
    if (aloud.uttFront) aloud.discard = true;
    if (st === 'asking' && counted) { aloud.state = 'listening'; aloudBar(); }
  }
  function aloudQueueEnd() {
    const then = aloud.then; aloud.then = 'listen'; aloud.hold = false;
    if (then === 'read') return aloudReadFront();
    if (then === 'pause') return aloudPause('asked');
    if (then === 'stop') { const n = aloud.note; aloudStop('stopped'); if (n) aloud.lost = n; aloudRedraw(); return; }      // a reply that failed is said on the stopped bar
    if (then === 'claude') return aloudClaudeEnd();
    if (then === 'finish') return aloudFinish();
    if (then === 'done') { const said = aloud.last; aloudStop('stopped'); if (said) aloud.lost = said; aloudRedraw(); return; }      // the server's sentence stays on the stopped bar
    aloudListen();
  }
  function aloudReadFront() {
    const key = rp.drawn, v = rp.view, cur = v && v.current;
    const isItem = typeof key === 'string' && /^[tsg]:/.test(key);
    if (isItem && (!cur || cur.key !== key || cur.spoken)) return aloudSpeak(key);
    if (key === 'end' || key === 'empty') return aloudSpeak(null, 'end');
    if (key === 'finished' && rp.finished && rp.finished.why === 'applied') return aloudFinish();      // B9: an Apply elsewhere ended it
    aloudHush();
  }
  function aloudRedraw() {
    afterPress('aloud', () => { if (ui.tab === 'review' && ui.page === null && !typingNow()) render(); else aloudBar(); });
  }
  function aloudRelease() { const w = aloud.wake; aloud.wake = null; if (w) { try { Promise.resolve(w.release()).catch(() => {}); } catch (_) {} } }
  function aloudReleased(c, place) {
    if (!c || c.done) return;
    aloud.released = c.seq;
    if (place && /^[ts]:\d+$/.test(String(c.front || ''))) aloud.placeAfter = { seq: c.seq, front: c.front, left: 2 };
  }
  function aloudReply(clips, then) {
    const seq = ++aloud.seq;
    aloudDeaf();
    clearTimeout(aloud.idle);
    if (then) aloud.then = then;
    aloud.queue = (clips || []).slice(); aloud.fetching = 0; aloud.state = 'speaking';
    aloudBar();
    aloudPlayNext(seq);
  }
  function aloudReplyCame(r, req) {
    const c = aloud.claude; if (!c || c.seq !== req.seq) return;
    if (r.passed) { aloudReplyGo(); aloud.turn = 0; aloudHush(); aloudReread(); return; }
    const all = Array.isArray(r.sentences) ? r.sentences : [], got = all.filter(x => x && x.id != null);
    c.after = req.after + all.length;
    c.status = r.status ? String(r.status) : null;
    if (r.done) { c.done = true; aloud.fetching = 0; clearTimeout(aloud.claudeT); aloud.claudeT = null; }
    if (got.length) {
      aloud.queue.push(...got);
      got.forEach(x => aloudClip(x.id).catch(() => {}));      // B6: each sentence's clip fetched as soon as it is known
      if (aloud.state === 'thinking' || c.idle) { c.idle = false; aloud.state = 'speaking'; aloudPlayNext(c.play); }
    }
    if (r.done) return aloudFinal(r, c);
    aloudBar();
    aloudPollReply(c.seq, c.after);
  }
  function aloudReplyFailed(e, seq) {
    if (e && (e.status === 409 || e.status === 400 || e.message === 'signed out')) { aloud.hold = false; aloudFailed(e); return; }
    const a = aloudAudio(); if (a) a.pause();
    aloud.queue = aloud.queue.filter(q => q.part !== 'reply');
    aloud.note = 'Could not play the reply: ' + aloudWhy(e); aloud.noteSeen = false;
    if (e && e.status === 503) aloudInfo();
    aloudPlayNext(seq);
  }
  function aloudReplyGo() {
    const req = aloud.replyReq; aloud.replyReq = null;
    clearTimeout(aloud.replyT); aloud.replyT = null; clearTimeout(aloud.claudeT); aloud.claudeT = null;
    aloud.claude = null; aloud.waitHint = false;
    if (req && req.ac) { try { req.ac.abort(); } catch (_) {} }
  }
  function aloudReread() {
    trayPoll({ force: true }).then(() => passReread()).then(() => afterPress('review', () => { if (ui.tab === 'review' && ui.page === null && !typingNow()) render(); }));
  }
  async function aloudResume(byKey) {
    if (aloud.state !== 'paused') return;
    aloudUnlock();
    clearTimeout(aloud.hideT); aloud.hideT = null;
    aloudCtxWake();      // suspended or interrupted (WebKit): woken inside the tap
    if (aloud.mic === 'open' && !aloudStreamLive() && !byKey) { aloudMicClose(); aloud.mic = ''; }      // the stream ended meanwhile
    const again = aloud.mic === '';      // never asked, or let go while the page was hidden (aloudHidden): asked again here, in the tap
    if (again) aloudMicAsk();
    const s = aloud.session, tok = ++aloud.startTok;
    aloud.state = 'starting'; aloud.last = ''; aloud.lost = '';
    aloudBar();
    if (again && aloud.mic === 'asking') aloudMicOpen();
    let info = null;
    try { info = aloud.info = await api('/api/aloud'); } catch (_) {}
    if (aloud.state !== 'starting' || tok !== aloud.startTok) return;
    if (!(info && info.live && s && info.live.id === s.id)) {
      if (byKey) { aloudLost(info && info.live); return; }      // a key never takes a session over (M2): a Resume tap does
      if (!await aloudOpen(tok)) return;
    }
    aloudOpened();
  }
  function aloudSaid(key) {
    const s = aloud.session; if (!s || aloud.saidKey === key) return;
    aloud.saidKey = key;
    api('/api/aloud/said', { method: 'POST', body: JSON.stringify({ session_id: s.id, key }) })
      .catch(e => { if (e && e.status === 409 && aloud.session === s) aloudLost((e.body || {}).live, (e.body || {}).why); });
  }
  async function aloudSample(voice) {
    if (aloudOn()) return;
    aloudUnlock();
    const seq = aloud.sampleSeq = aloud.seq;
    aloud.queue = []; aloud.sampleMsg = '';
    aloudSettingsDrawn();
    let r;
    try { r = await api('/api/aloud/sample', { method: 'POST', body: JSON.stringify({ voice }) }); }
    catch (e) { if (seq === aloud.seq) aloudSampleFailed(e); return; }
    if (seq !== aloud.seq) return;
    aloud.queue = (r && r.clips || []).slice();
    aloudPlayNext(seq, aloudSampleFailed);
  }
  function aloudSampleFailed(e) {
    ++aloud.seq;
    const a = aloudAudio(); if (a) a.pause();
    aloud.queue = []; aloud.sampleMsg = aloudWhy(e);
    aloudSettingsDrawn();
    if (e && e.status === 503) aloudInfo().then(aloudSettingsDrawn);      // the worker's failure under the switch
  }
  function aloudSampleReady() { const v = aloud.voices; return !!(v && v.list && v.list.length); }
  function aloudSampleStop() {
    if (aloudOn() || aloud.sampleSeq !== aloud.seq) return;
    ++aloud.seq;
    const a = aloudAudio(); if (a) { a.onended = a.onerror = null; aloudUnwatch(a); a.pause(); }
    aloud.queue = [];
  }
  async function aloudSay(name) {
    const seq = ++aloud.seq, s = aloud.session; if (!s) return;
    aloudDeaf();
    let r;
    try { r = await api('/api/aloud/speak', { method: 'POST', body: JSON.stringify({ session_id: s.id, say: name }) }); }
    catch (e) { if (seq === aloud.seq && e && e.status === 409) aloudLost((e.body || {}).live, (e.body || {}).why); return; }
    if (seq !== aloud.seq) return;
    aloud.queue = (r.clips || []).slice();
    aloudPlayNext(seq);
  }
  async function aloudSend(body, asked) {
    const s = aloud.session; if (!s) return null;
    if (body.answer == null && aloud.question && aloud.question.seq != null) body = Object.assign({}, body, { showing: aloud.question.seq });
    const released = aloud.released;      // A8: a reply this page let go rides on the next say of the session, whatever its kind
    if (released != null) body = Object.assign({}, body, { released });
    const seq = ++aloud.turnSeq;
    aloud.turn = seq;
    aloudDeaf();
    clearTimeout(aloud.idle); aloud.idle = null;
    aloud.state = 'hearing'; aloud.heard = ''; aloud.note = ''; aloud.noteSeen = false;
    aloudBar();
    const front = String(body.front || rp.drawn || 'none').slice(0, 200);
    // No answer in sayTimeoutMs: given up as failed (aloud.turn = 0, so a late answer is ignored) and the request aborted.
    // The request is known by itself (`req`): once a stop aborted it, the bound gave it up or a newer one replaced it, nothing
    // it brings back (an answer, a 409 for the session that was stopped) touches the page, whatever its seq.
    const ac = typeof AbortController === 'function' ? new AbortController() : null;
    const req = { seq, ac, by: body.answer ? 'tap' : body.text != null ? 'typed' : 'voice', asked: asked || null, front };      // asked: a tap's question
    aloud.sayReq = req;
    clearTimeout(aloud.sayT);
    aloud.sayT = setTimeout(() => {
      if (aloud.sayReq !== req) return;
      aloud.sayReq = null; aloud.sayT = null;
      aloudTurnFailed({ detail: 'no answer from Factotum.', late: true }, seq, req);
      if (ac) ac.abort();
    }, ALOUD_EAR.sayTimeoutMs);
    let r;
    try { r = await api('/api/aloud/say', Object.assign({ method: 'POST', body: JSON.stringify(Object.assign({}, body, { session_id: s.id, seq, front })) }, ac ? { signal: ac.signal } : {})); }
    catch (e) {
      if (aloud.sayReq !== req) return null;
      aloud.sayReq = null; clearTimeout(aloud.sayT); aloud.sayT = null;
      aloudTurnFailed(e, seq, req);
      return null;
    }
    if (aloud.sayReq !== req) return null;
    aloud.sayReq = null; clearTimeout(aloud.sayT); aloud.sayT = null;
    if (released != null && aloud.released === released) aloud.released = null;      // answered: the server has let it go
    if (aloud.placeAfter && aloud.placeAfter.seq === released) { const f = aloud.placeAfter.front; aloud.placeAfter.left -= 1; if (aloud.placeAfter.left <= 0) aloud.placeAfter = null; aloudPlaceReload(f); }
    aloudAnswer(r, seq, req);
    return r;
  }
  function aloudSentencesWhy(on) {
    const i = aloud.info || {};
    return on && i.sentences_why ? String(i.sentences_why) : '';
  }
  function aloudSessionType(kind) {
    if (!aloud.stype) return;
    const want = { speak: 'playback', listen: 'play-and-record', end: 'auto' }[kind], s = aloudAudioSession();
    if (!want || !s) return;
    try { if (s.type !== want) s.type = want; } catch (_) {}
  }
  function aloudSettingsDrawn() {
    const sel = document.getElementById('s-speech.voice');
    if (sel) { const cur = sel.value; sel.innerHTML = voiceOptionsHtml(aloud.voices && aloud.voices.list, cur); }
    const b = document.getElementById('aloud-sample'); if (b) b.disabled = !aloudSampleReady();
    const w = document.getElementById('aloud-why'); if (w) w.textContent = aloudSettingsWhy();
    const x = document.getElementById('aloud-error'); if (x) x.textContent = aloudSettingsError();
    const on = !!(document.getElementById('s-review.aloud.listen') || {}).checked;
    const lw = document.getElementById('aloud-listen-why'); if (lw) lw.textContent = aloudListenWhy(on);
    const le = document.getElementById('aloud-listen-error'); if (le) le.textContent = aloudListenError(on);
    aloudPermDrawn();
    const son = !!(document.getElementById('s-review.aloud.sentences') || {}).checked;
    const sw = document.getElementById('aloud-sentences-why'); if (sw) sw.textContent = aloudSentencesWhy(son);
    const m = document.getElementById('aloud-sample-msg'); if (m) m.textContent = aloud.sampleMsg;
  }
  function aloudSettingsError() {
    const err = aloud.info && aloud.info.error;
    return err ? 'The reading voice failed last time: ' + err : '';
  }
  function aloudSettingsWhy() {
    const i = aloud.info || {}, v = aloud.voices || {};
    return (i.enabled && i.why) || v.why || '';
  }
  function aloudShown() { return aloud.state === 'listening' && (aloudTyping() || aloud.earWait) ? 'waiting' : aloud.state; }
  async function aloudSpeak(key, say) {
    const seq = ++aloud.seq, s = aloud.session;
    if (say) { key = null; if (say === 'end') aloud.endSaid = aloudPassKey(); }
    aloudDeaf();
    const a = aloudAudio(); if (a) a.pause();
    clearTimeout(aloud.idle);
    const lead = aloud.lead || []; aloud.lead = null;
    if (!lead.length) aloud.question = null;
    if (aloud.noteSeen) { aloud.note = ''; aloud.noteSeen = false; }
    aloud.key = key; aloud.keyRead = null; aloud.queue = lead.slice(); aloud.last = ''; aloud.heard = ''; aloud.then = 'listen'; aloud.hold = false; aloud.state = 'speaking';
    aloudBar();
    if (!s) return;
    aloud.fetching = seq;
    if (aloud.queue.length) aloudPlayNext(seq);
    let r;
    try { r = await api('/api/aloud/speak', { method: 'POST', body: JSON.stringify(say ? { session_id: s.id, say } : { session_id: s.id, key }) }); }
    catch (e) { if (seq === aloud.seq) { aloud.fetching = 0; aloudFailed(e); } return; }
    if (seq !== aloud.seq) return;
    aloud.fetching = 0;
    const idle = !aloud.queue.length;      // nothing playing: the lead has ended, or there was none
    aloud.queue.push(...(r.clips || []));
    if (idle) aloudPlayNext(seq);
    aloudAhead();
  }
  function aloudSpeechStart() {
    if (!aloud.ears || aloud.ending) return;
    aloud.uttFront = String(rp.drawn || 'none').slice(0, 200); aloud.discard = false; aloud.uttAt = performance.now();
    aloudIdle();
  }
  function aloudStallArm(a, seq, loose) {
    clearTimeout(aloud.stallT);
    const at = a.currentTime;
    aloud.stallPos = at; aloud.stallLoose = !!loose;
    aloud.stallT = setTimeout(() => {
      aloud.stallT = null;
      if (seq !== aloud.seq || aloud.state !== 'speaking' || a.ended || document.hidden || (a.paused && !aloud.stallLoose)) return;
      if (a.currentTime !== at) { aloudStallArm(a, seq, false); return; }
      aloudStalled();
    }, ALOUD_EAR.stallMs);
  }
  function aloudStalled() {
    const a = aloudAudio();
    aloudUnwatch(a);
    aloud.note = ALOUD_MIC.stalled; aloud.noteSeen = true; aloud.noteFull = null;
    aloudPause('stalled');
    if (a) { a.onended = a.onerror = null; try { a.removeAttribute('src'); a.load(); } catch (_) {} }
  }
  async function aloudStart() {
    if (aloud.state === 'starting') return;
    aloud.earbud = aloudDevice('earbud'); aloud.stype = aloudDevice('session') && aloudAudioSession() !== null;
    aloudUnlock();
    aloudMicAsk();
    const tok = ++aloud.startTok;
    aloud.state = 'starting'; aloud.lost = ''; aloud.last = ''; aloud.key = null; aloud.saidKey = null; aloud.queue = []; aloud.ahead = null;
    aloudBar();
    aloudMicOpen();
    if (!await aloudOpen(tok)) return;
    aloudOpened();
  }
  function aloudStartHtml() {
    if (!(aloud.info && aloud.info.ready)) return '';
    if (aloud.state !== 'off') return '<span class="btn small aloud-go aloud-slot" aria-hidden="true">Review aloud</span>';
    return `<button class="btn small aloud-go" id="aloud-start" data-aloud="start" title="${esc(aloudStartTitle())}">Review aloud</button>`;
  }
  function aloudStartTitle() {
    const perm = aloudPermText(aloudListenOn());
    return 'Read each item aloud; answer by tapping as ever' + (perm ? ' ' + perm : '');
  }
  async function aloudStop(why) {
    if (!aloudOn()) return;
    const s = aloud.session;
    aloudEnd(); aloudBar();
    if (!s) return;      // still starting: aloudOpen stops what its answer brings
    const body = JSON.stringify({ session_id: s.id, why });
    if (why === 'closed') { try { fetch('/api/aloud/stop', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body, keepalive: true, redirect: 'manual' }).catch(() => {}); } catch (_) {} return; }
    try { await api('/api/aloud/stop', { method: 'POST', body }); } catch (_) {}
  }
  function aloudStreamLive() {
    const s = aloud.stream;
    try { return !!(s && s.getAudioTracks().some(t => t.readyState === 'live')); } catch (_) { return false; }
  }
  async function aloudStreamNow() {
    if (aloudStreamLive()) return aloud.stream;
    const tok = aloud.micTok;
    aloud.reopening = tok;
    let s;
    try { s = await navigator.mediaDevices.getUserMedia(ALOUD_MIC_WANT); }
    catch (e) {
      if (tok === aloud.micTok) { aloud.reopening = null; aloudMicAgain(); }
      throw e;
    }
    if (tok !== aloud.micTok) { try { s.getTracks().forEach(t => t.stop()); } catch (_) {} throw new Error('the microphone was let go'); }
    aloud.reopening = null;
    aloud.stream = s;
    aloudMicWatch(s, aloud.ctx, tok);
    if (!aloud.ears && aloud.state === 'speaking') {      // the capture started under a clip: a pause of the element until it is let go is the page's own (aloudWatch)
      aloud.letGoing = true;
      aloudVadDo(() => { if (!aloud.ears && aloud.state === 'speaking') aloudMicLetGo(); if (!aloud.letGoT) aloudLetGoDone(); }).catch(() => { if (!aloud.letGoT) aloudLetGoDone(); });      // the stop holds the flag on (letGoT); no stop, no flag
    }
    return s;
  }
  function aloudThink(r, req) {
    const t = r.turn || {}, seq = r.claude.seq;
    if (r.tray) trayAnswer(r.tray, null);
    aloudReplyGo();
    aloud.turn = seq;      // the turn's answer is awaited until its reply has been said: Yes / No and a typed line wait
    const c = aloud.claude = { seq, by: (req && req.by) || 'voice', front: String((req && req.front) || rp.drawn || ''), after: 0, play: ++aloud.seq, status: null, done: false };
    aloud.question = null; aloud.heard = String(t.heard || ''); aloud.note = ''; aloud.noteSeen = false; aloud.noteFull = null;
    aloud.queue = []; aloud.lead = null; aloud.last = ''; aloud.fetching = c.play; aloud.then = 'claude'; aloud.hold = true; aloud.state = 'thinking';
    aloudDeaf();
    clearTimeout(aloud.idle); aloud.idle = null;
    aloud.claudeT = setTimeout(() => { if (aloud.claude === c) aloudClaudeFailed({ detail: 'no answer from Factotum.', late: true }); }, ALOUD_EAR.claudeMs);
    aloudPassOf(r);
    aloudBar();
    aloudBlip();
    aloudPollReply(seq, 0);
  }
  function aloudThinkingText() {
    const c = aloud.claude, heard = aloud.heard ? `Heard “${aloud.heard}”` : '', status = c && c.status ? c.status : '';
    let phone = false; try { phone = PHONE(); } catch (_) {}
    return (phone ? [heard, status] : [status, heard]).filter(Boolean).join(' · ');
  }
  function aloudTune(t) {
    if (!t || typeof t !== 'object') return;
    for (const name of ALOUD_TUNED) if (typeof t[name] === 'number' && isFinite(t[name])) ALOUD_EAR[name] = t[name];
    if (ALOUD_EAR.negativeSpeechThreshold >= ALOUD_EAR.positiveSpeechThreshold) {
      ALOUD_EAR.negativeSpeechThreshold = ALOUD_EAR0.negativeSpeechThreshold;
      ALOUD_EAR.positiveSpeechThreshold = ALOUD_EAR0.positiveSpeechThreshold;
    }
  }
  function aloudTurnFailed(e, seq, req) {
    if (aloud.turn !== seq) return;
    aloud.turn = 0;
    if (e && e.status === 409) { aloudLost((e.body || {}).live, (e.body || {}).why); return; }
    if (e && e.message === 'signed out') { aloudEnd(); aloudBar(); return; }
    // Something may have been staged: the tray and the pass are read again whatever the state is (paused, hidden).
    if (e && (e.status === 500 || e.late)) {
      trayPoll({ force: true }).then(() => passReread()).then(() => afterPress('review', () => { if (ui.tab === 'review' && ui.page === null && !typingNow()) render(); }));
    }
    const by = (req && req.by) || 'voice', refused = !!(e && e.status >= 400 && e.status < 500);
    const back = by === 'tap' && !!req.asked && !refused;
    if (back && !aloud.question) aloud.question = req.asked;      // also while paused or hidden: the server may still hold it
    if (aloud.state !== 'hearing' && aloud.state !== 'thinking') return;      // paused or hidden meanwhile: left as it is
    // A refusal (4xx) reached Factotum: the server's own sentence alone; "did not reach" is for a 5xx, the network and the bound.
    aloud.note = by === 'voice' ? 'Could not hear that: ' + aloudWhy(e) : back ? ALOUD_REACH.tap : refused ? aloudWhy(e) : ALOUD_REACH.typed + aloudWhy(e);
    aloud.noteSeen = false; aloud.noteFull = null;
    aloudListen(true);
    // Listening switched off meanwhile: the microphone goes; the state changes only from listening or asking (an item being
    // read, or a newer turn on its way, ends in waiting by itself once its queue or its answer is done).
    if (e && (e.status === 400 || e.status === 503)) aloudInfo().then(i => { if (i && i.listen === false && aloud.mic === 'open') { aloudMicClose(); aloud.mic = ''; if (aloud.state === 'listening' || aloud.state === 'asking') aloudListen(true); } });
  }
  function aloudType(open) {
    aloud.typeOpen = open === undefined ? !aloud.typeOpen : !!open;
    aloudBar();
    const box = document.getElementById('aloud-type'); if (!box) return;
    if (aloud.typeOpen) box.focus(); else if (document.activeElement === box) box.blur();
  }
  function aloudTypeBlur() {
    afterPress('aloud-type', () => { if (!aloudTyping() && (aloud.state === 'listening' || aloud.state === 'asking') && !aloud.ears) aloudListen(true); else aloudBar(); });
  }
  function aloudTypeFocus() { if (aloudOn()) { aloudDeaf(); aloudBar(); } }      // the word becomes Your turn
  function aloudTypeInput() {
    if (aloud.state === 'waiting' || aloud.state === 'listening' || aloud.state === 'asking') aloudIdle();
  }
  function aloudTypeKey(e) {
    if (e.key === 'Escape') { e.stopPropagation(); aloudType(false); return; }
    if (e.key !== 'Enter') return;
    e.preventDefault();
    if (e.isComposing || e.keyCode === 229) return;
    aloudTypedSend();
  }
  function aloudTypedOpen() {
    const el = document.getElementById('aloud');
    return !!aloud.typeOpen && !!el && !el.hidden;
  }
  async function aloudTypedSend() {
    const text = String(draft.aloudType || '').trim().slice(0, ALOUD_TYPED_CAP);
    if (text && aloud.claude && aloud.typeOpen && !aloud.waitHint) { aloud.waitHint = true; aloudBar(); }      // B9: held while the reply is made or said: said once, and only while the row is open (F5)
    if (!text || aloud.typed || aloud.turn || !aloud.session) return;      // a turn on its way: the line waits in the box
    if (!ALOUD_LIVE.includes(aloud.state)) { aloud.note = ALOUD_TYPED.paused; aloud.noteSeen = true; aloudBar(); return; }
    aloudCut();
    aloud.typed = true;
    let r = null;
    try { r = await aloudSend({ text }); } finally { aloud.typed = false; }
    if (!r || String(draft.aloudType || '').trim().slice(0, ALOUD_TYPED_CAP) !== text) return;      // failed, or typed on meanwhile
    draft.aloudType = '';
    const box = document.getElementById('aloud-type'); if (box) box.value = '';
  }
  function aloudTyping() { const a = document.activeElement; return !!a && a.id === 'aloud-type'; }
  function aloudUnlock() {
    const a = aloudAudio(); if (!a) return;
    ++aloud.seq;
    a.onended = a.onerror = null; aloudUnwatch(a);
    a.src = SILENT_WAV;
    try { const p = a.play(); if (p && p.catch) p.catch(() => {}); } catch (_) {}
  }
  function aloudUnwatch(a) {
    clearTimeout(aloud.stallT); aloud.stallT = null; aloud.stallLoose = false;
    if (a) a.onplaying = a.onpause = a.ontimeupdate = null;
  }
  function aloudUtterance(f32) {
    const front = aloud.uttFront, gone = aloud.discard, at = aloud.uttAt;
    aloud.uttFront = null; aloud.uttAt = null; aloud.discard = false; aloud.speech = aloud.quiet = aloud.frames = 0;
    if (!front || gone || !(aloud.ears || aloud.ending) || (aloud.state !== 'listening' && aloud.state !== 'asking')) return;
    const f = document.activeElement; if (f && f.id === 'aloud-type') return;
    const body = { pcm: aloudPcm16(f32 && f32.length > 480000 ? f32.subarray(0, 480000) : f32 || []), front };
    if (aloud.endAt != null && at != null) { body.after_ms = Math.min(600000, Math.max(0, Math.round(at - aloud.endAt))); body.tail = aloud.tail.slice(-200); }
    aloudSend(body);
  }
  function aloudVadDo(f) {
    const tok = aloud.micTok;
    const call = () => new Promise((ok, no) => {
      const t = setTimeout(() => {
        no(new Error('the detector did not answer'));
        if (tok === aloud.micTok && aloud.mic === 'open') { if (aloud.reopening === tok) aloudMicAgain(); else aloudMicFail('failed'); }      // earbud mode: the stream asked for again never came
      }, ALOUD_EAR.vadCallMs);
      Promise.resolve().then(f).then(v => { clearTimeout(t); ok(v); }, e => { clearTimeout(t); no(e); });
    });
    const p = aloud.vadQ.then(call, call);
    aloud.vadQ = p.catch(() => {});
    return p;
  }
  function aloudVadScript() {
    if (window.vad && window.vad.MicVAD) return Promise.resolve(window.vad);
    if (aloud.script) return aloud.script;
    aloud.script = new Promise((ok, no) => {
      const el = document.createElement('script');
      el.src = ALOUD_VAD + 'bundle.min.js'; el.async = true;
      el.onload = () => { if (window.vad && window.vad.MicVAD) ok(window.vad); else { aloud.script = null; no(new Error('no detector')); } };
      el.onerror = () => { aloud.script = null; try { el.remove(); } catch (_) {} no(new Error('the detector did not load')); };
      document.head.appendChild(el);
    });
    return aloud.script;
  }
  async function aloudVoices() {
    const mine = aloud.voices = { list: null, why: null };
    let r;
    try { r = await api('/api/aloud/voices'); } catch (e) { r = { voices: [], why: aloudWhy(e) }; }
    if (aloud.voices !== mine) return;      // Settings was left (or opened again) meanwhile
    aloud.voices = { list: Array.isArray(r && r.voices) ? r.voices.map(String) : [], why: (r && r.why) || null };
    aloudSettingsDrawn();
  }
  async function aloudWake() {
    if (aloud.wake || !(navigator.wakeLock && navigator.wakeLock.request)) return;
    try {
      const w = await navigator.wakeLock.request('screen');
      if (aloud.state === 'off' || aloud.state === 'paused' || aloud.wake) Promise.resolve(w.release()).catch(() => {}); else aloud.wake = w;
    } catch (_) {}
  }
  function aloudWatch(a, seq) {
    aloud.stallReplayed = false;
    a.onplaying = () => { if (seq === aloud.seq) aloudStallArm(a, seq, false); };
    a.ontimeupdate = () => { if (seq === aloud.seq && aloud.stallT && a.currentTime !== aloud.stallPos) aloudStallArm(a, seq, false); };
    a.onpause = () => {
      if (seq !== aloud.seq || a.ended || !a.paused || aloud.state !== 'speaking' || document.hidden) return;
      if (aloud.earbud && (aloud.reopening === aloud.micTok || aloud.letGoing)) {
        if (!aloud.stallReplayed) { aloud.stallReplayed = true; try { const p = a.play(); if (p && p.catch) p.catch(() => {}); } catch (_) {} }
        aloudStallArm(a, seq, true);
        return;
      }
      aloudStalled();
    };
  }
  function aloudWhy(e) { return (e && (e.detail || (e.network ? 'no network' : e.message))) || 'unknown'; }
