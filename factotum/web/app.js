/* Factotum UI (phase 1). Talks only to /api. Pending changes live in this tab until Apply. */
(function () {
  'use strict';
  const PLAUD = 'https://web.plaud.ai/file/';
  const NOTION = 'https://app.notion.com/p/';
  const TABS = ['today', 'review', 'chat', 'search', 'timeline', 'projects', 'stats', 'log', 'settings'];

  let data = { tasks: [], projects: [], today: new Date().toISOString().slice(0, 10), top_cap: 7 };
  let settings = null;      // /api/settings payload
  // Settings changed but not saved yet: key → the value captured when its control changed; '#accounts' → true
  // when the accounts table changed. A save sends only these, so a value nobody touched stays the file's.
  const settingsDirty = new Map();
  let connectors = null;    // /api/connectors payload (Settings → Connections)
  let staged = new Map();   // tray key -> {task_id, op, fields, label, …}: a mirror of the server's tray (spoken Review stage 1), local changes laid over it
  // The tray lives on the server, one for every device (design §5.6). `base` is the server's tray as last answered (key → the
  // entry as canonical JSON, so an entry changed in place in `staged` is still seen as a change), `meta` its rows' meta
  // ({decides, origin, device, rev, updated_at}); `inflight` the ops on their way (key → canonical entry, null for a delete);
  // `busy` the chain every tray request waits on, so they reach the server one at a time and in order; `failed` why the
  // last send did not arrive ('' when it did); `carryFailed` why this browser's old tray could not be handed over.
  const tray = { rev: 0, base: new Map(), meta: new Map(), inflight: null, busy: Promise.resolve(), failed: '', queued: false, booted: false, carryFailed: '', unsentAt: 0, retry: null };
  // Review as a pass held on the server (spoken Review 2a, design 6.11): `view` the pass's View as last answered (or as drawn
  // ahead at a press), `loading` the begin in flight and `seq` the newest, `failed` why the last begin failed, `finished` what
  // to say once the pass ended here ({why, left}), `follow` (following another device, 2a-3), `said` a line the next draw
  // shows once (coming round), `inflight` the presses whose answers are awaited, `held` the newest answer kept until then,
  // `back` the View before a press drew ahead (a lost answer draws it again), `drawn` the item last drawn (a new one scrolls up).
  let rp = { view: null, loading: null, seq: 0, failed: '', finished: null, follow: null, said: '', inflight: 0, held: undefined, back: null, drawn: null, drawing: null, drawnAt: 0, checking: false };
  // Review aloud (design 2026-11-20-review-aloud §6.1, 6.2, 6.4, 7.1): the page reads each item that comes in front. `state`
  // off | starting | speaking | waiting | paused; `session` the live session's row as POST /api/aloud/start answered it; `info`
  // GET /api/aloud; `key` the item being read; `queue` its clips still to play ({id, part, text}, the one playing first);
  // `seq` the newest play (an ended or error of an older one does nothing); `saidKey` the item last reported read out;
  // `blobs` clip id → the promise of its blob URL (newest last, at most ALOUD_BLOBS); `lost` why this page no longer reads;
  // `last` the clip text on the bar (the server's), or why an item could not be read; `idle` the quiet timer; `wake` the
  // screen wake lock; `ahead` the item whose clips were asked for ahead; `chain` the clip fetches made ahead, one at a time.
  // Settings: `voices` GET /api/aloud/voices as {list, why} (null until Settings opens; list null while it loads);
  // `sampleSeq` the play Play started; `sampleMsg` why Play could not play (the server's sentence).
  // Listening (stage 3, design §6.1, 7.1): `state` also listening | hearing | asking. `mic` '' (not asked) | asking | open |
  // refused | missing | failed; `micP` the stream asked for in the tap; `micTok` the newest open (a close makes an older one's
  // late stream let go); `stream`, `ctx`, `vad` the microphone, its audio context and the detector; `vadQ` the detector's
  // start / pause calls one after another; `ears` true while the detector was started for listening; `earT` the echo's tail;
  // `listenTok` the newest listen (a deaf or a newer listen makes an older tail start nothing); `turn` the seq of the turn
  // whose answer is awaited (0: none; a press sets it to 0 and the answer is not drawn); `turnSeq` the last seq sent;
  // `heard` what the last turn heard, not understood; `note` a sentence for the bar in place of the clip text (a microphone
  // that cannot listen, a turn that failed), `noteSeen` once it was on the bar where no clip text covers it; `question`
  // the answer's {seq, ask, kind}; `lead` reply clips to play before the next item's own; `then` what the end of the queue does
  // (listen | read | pause | stop); `fetching` the play whose item's clips are still on their way; `speech`, `quiet`,
  // `frames` the frames of the utterance under way (speech, the quiet run, all since its first speech frame);
  // `uttFront` the item drawn when that speech began (null: none under way); `discard` a press came during it; `ending`
  // aloudEndNow is submitting it; `script` the detector's script loading; `hold` a reply that ends in stop, pause or read
  // again is playing (a new item in front waits for it); `keyRead` the item one of whose own clips has started; `hideT` the
  // hidden page's microphone timer; `sayT` the timer of the turn on its way; `sayReq` that request itself ({seq, ac}): its
  // answer or failure counts only while it is still this one (a stop aborts it; turnSeq keeps counting across sessions).
  // Typed answers (task 10): `typeOpen` the typed row is open (Type toggles it; its text is draft.aloudType); `typed` a typed
  // line is on its way (a second Enter meanwhile sends nothing); `noteFull` [note, every sentence] of a tap's reply shown as the
  // note (its title holds them all).
  // The fix pass (2026-11-21): `endAt` when the app's last clip ended (performance.now(); null while one plays and before the
  // first) and `tail` that clip's text, `uttAt` when the utterance under way began: a say carries after_ms and tail so the server
  // tells the app's own voice from the owner's; `muteT` the timer of a microphone track that went mute (lost after 2 s); `hideT`
  // is now the microphone's timer for any pause. `question` is {seq, ask, kind}: a `day` question has no Yes / No.
  // Sentences (stage 4, task 10): `state` also thinking (a sentence handed to Claude, its reply awaited, nothing to play).
  // `claude` the Claude turn being followed ({seq, by, front, after, play, status, done, question}: its seq, how it was said,
  // the item it is about, the sentences had so far, the play its clips belong to, the tool's friendly name while it works, the
  // final come, the final's question held until its clips have been said); `turn` stays its seq until its reply has been said. `replyReq` the poll on its way
  // ({seq, after, ac}: its answer counts only while it is still this one, as sayReq's); `replyT` that poll's bound (pollMs);
  // `claudeT` the whole turn's bound (claudeMs); `endSaid` the pass whose ending was said. All let go by aloudEnd.
  // The whole-stage fix pass (2026-11-21): `released` the seq of a Claude reply this page let go for any reason but a press the
  // server counts (an uncounted tap, a pause, a failed or late poll): the next say carries it and the server drops that turn
  // (A8); `waitHint` a typed Enter held while a reply is made or said (B9: "Wait for the reply." under the box, once);
  // `placeAfter` {seq, front, left} the card whose conversation is read again once the server's turn has ended (B10).
  // Part 5, task 6, the two switches of this device (ALOUD_DEVICE), read once when a session starts: `earbud` lets the microphone
  // go while a clip plays and sets the media keys (`keys`: the handlers are set), `stype` tells WebKit's Audio Session when it
  // speaks and when it listens; `reopening` the micTok of a stream being asked for again outside a tap. All let go by aloudEnd.
  // Part 5's fix pass: `stallT` / `stallPos` / `stallLoose` / `stallReplayed` the watchdog of a clip that stops (aloudWatch),
  // `letGoing` the page's own stop of the capture (earbud mode) is under way or just done (`letGoT` ends it), `earWait` Your turn until an earbud reopen is open,
  // `frameT` the check that frames come after it (aloudEars).
  // The assistant, stage 2B: `pageToken` the token the start answered when the assistant is on (a string, else null; kept here
  // and nowhere else, never shown), `mode` the session's ('review' or 'assist'), `startOpts` what the start was asked for
  // ({mode, tab?, task_id?}: Resume opens a session the server ended with the same). All let go by aloudEnd.
  const aloud = { state: 'off', session: null, info: null, key: null, queue: [], seq: 0, saidKey: null, blobs: new Map(), lost: '', last: '', idle: null, wake: null, ahead: null, chain: Promise.resolve(), voices: null, sampleSeq: -1, sampleMsg: '', startTok: 0, mic: '', micP: null, micTok: 0, stream: null, ctx: null, vad: null, vadQ: Promise.resolve(), ears: false, earT: null, listenTok: 0, turn: 0, turnSeq: 0, heard: '', note: '', noteSeen: false, question: null, lead: null, then: 'listen', fetching: 0, speech: 0, quiet: 0, frames: 0, uttFront: null, discard: false, ending: false, script: null, hold: false, keyRead: null, hideT: null, sayT: null, sayReq: null, typeOpen: false, typed: false, noteFull: null, endAt: null, tail: '', uttAt: null, muteT: null, replyReq: null, replyT: null, claude: null, claudeT: null, endSaid: null, released: null, waitHint: false, placeAfter: null, earbud: false, stype: false, keys: false, reopening: null, perm: null, permStatus: null, stallT: null, stallPos: 0, stallLoose: false, stallReplayed: false, letGoing: false, letGoT: null, earWait: false, frameT: null, pageToken: null, mode: 'review', startOpts: null, focus: null, revs: null, remote: null, followT: null, nowReq: null, nowGen: 0, focusReq: null, tags: null, heardSeq: 0, saidFocusRev: null, again: null, walk: null, strip: null, walkReq: null, stripReq: null, walkRev: null, stripRev: null, listAt: 0, playing: null, cards: null, cardsReq: null, cardsRev: null, cardSaid: null, cardBusy: null, lookups: null, lookupReq: null, gapT: null, findingSaying: null };
  const ALOUD_IDLE_MS = 120000;      // waiting this long with no press and no new item pauses, and says so once
  const ALOUD_BLOBS = 12;            // clips kept as blob URLs
  // A press that stops the reading: a control (never the bar's own), or one of Review's keys on no text box.
  const ALOUD_CONTROLS = 'button, a, input, select, textarea, label, [data-opt]';
  const ALOUD_KEYS = ['ArrowRight', 'ArrowLeft', '[', ']', 'd', 'k', 's', 'x', 't', 'l', 'a', 'Enter', ' '];
  const ALOUD_WORD = { starting: 'Starting…', speaking: 'Reading', answering: 'Answering', waiting: 'Your turn', paused: 'Paused', listening: 'Listening…', hearing: 'One moment', asking: 'Yes or no?', thinking: 'One moment…' };
  // The detector's pauses and thresholds, the one place they live (stage 5 tunes them): minSpeechMs, preSpeechPadMs, redemptionMs and the two thresholds go to the detector as they are (32 ms frames); a short answer (under shortSpeechMs of speech) ends after shortEndMs of quiet, any utterance at maxUtteranceMs; listening starts echoTailMs after the last clip; a pause (hidden or not) of hiddenCloseMs lets the microphone go; a turn with no answer in sayTimeoutMs is given up; one detector call is bounded by vadCallMs; one poll of a sentence's reply by pollMs (above the server's 10 s wait), the whole Claude turn by claudeMs; a session's clip whose playback clock stands still stallMs is a voice that stopped (aloudWatch); in earbud mode a detector that has had no frame noFramesMs after its start is a microphone that did not open again, and a pause of the element up to letGoMs after the page stopped the capture is the page's own (all timers: monotonic).
  const ALOUD_EAR = { minSpeechMs: 128, preSpeechPadMs: 320, redemptionMs: 1100, positiveSpeechThreshold: 0.3, negativeSpeechThreshold: 0.25, shortSpeechMs: 1500, shortEndMs: 500, maxUtteranceMs: 30000, echoTailMs: 400, hiddenCloseMs: 60000, sayTimeoutMs: 25000, vadCallMs: 5000, pollMs: 25000, claudeMs: 95000, stallMs: 8000, noFramesMs: 1500, letGoMs: 1500 };
  const ALOUD_EAR0 = Object.freeze(Object.assign({}, ALOUD_EAR));     // the literal defaults, kept for aloudTune
  const ALOUD_TUNED = ['minSpeechMs', 'preSpeechPadMs', 'redemptionMs', 'positiveSpeechThreshold', 'negativeSpeechThreshold', 'shortSpeechMs', 'shortEndMs', 'echoTailMs'];
  // The detector's five files (aloud.detector), fetched only when a start listens: from this versioned folder, never /static/.
  const ALOUD_VAD = '/vendor/vad/0.0.31/';
  // What the bar says, once, when this page cannot listen: Review aloud then reads, and answers are tapped.
  const ALOUD_MIC = { refused: 'The microphone was refused: answer by tapping or typing.', missing: 'No microphone here: answer by tapping or typing.', failed: 'Listening could not start: the detector did not load.', lost: 'The microphone stopped: tap Resume to listen again.', again: 'The microphone did not open again: tap Resume to listen.', stalled: 'The voice stopped: tap Resume to go on.' };
  // What the microphone is asked for, at the start tap and, in earbud mode, again when the owner's turn comes.
  const ALOUD_MIC_WANT = { audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 } };
  // This device's two switches (Settings → Review, never Settings keys): browser storage, '1' = on, anything else or a storage
  // that throws = off. Both off, a session makes exactly the calls it made before them.
  const ALOUD_DEVICE = { earbud: 'factotum.aloud.earbud', session: 'factotum.aloud.sessiontype' };
  const ALOUD_MEDIA = ['play', 'pause', 'stop', 'nexttrack', 'previoustrack'];      // the media keys earbud mode answers
  const ALOUD_MUTE_MS = 2000;        // a microphone track muted this long is lost (a call, another app taking the audio)
  // Part 5, task 8: what this device says of the microphone before the first tap (navigator.permissions, aloudPermission); nothing where it cannot say.
  const ALOUD_PERM = { granted: 'This device lets Review aloud use the microphone.', prompt: 'This device will ask for the microphone when Review aloud starts.', denied: 'This device refused the microphone. Allow it in the browser or the phone settings, then start again.' };
  // What the bar says when a typed line cannot go now (paused or starting: Resume is a tap, so the answer waits in the box).
  const ALOUD_TYPED = { paused: 'Paused: tap Resume, then send your answer.', wait: 'Wait for the reply.' };
  // A sentence's reply that did not come (a poll that failed or ran past its bound, the whole turn past claudeMs; B9).
  const ALOUD_REPLY = { late: 'No reply came in time.' };
  // A tap or a typed line that did not reach the server (fix round 1): "Could not hear that" is for a spoken turn only.
  const ALOUD_REACH = { tap: 'That did not reach Factotum. Tap again.', typed: 'That did not reach Factotum: ' };
  // A press the server counts (aloud.session.pressed: /api/review/decide, the pass's move and group routes, /api/tray/apply)
  // lets a question asked go; any other control keeps it. These Review options press nothing on the server.
  const ALOUD_NOT_PRESS = /^(?:list|say|later|pickdate|restart|resume)$/;
  const ALOUD_PRESS_KEYS = ['ArrowRight', 'ArrowLeft', '[', ']', 'd', 'k', 'x', 't', 'l', 'a'];
  const ALOUD_TYPED_CAP = 300;       // characters of a typed line (the box's maxlength; api.SAY_TEXT_CAP)
  const ALOUD_LIVE = ['speaking', 'waiting', 'listening', 'hearing', 'asking', 'thinking'];      // a session reading or listening here (not starting, not paused)
  // The assistant, stage 2B (Assist mode in the bar): every word the page adds, the follow's two intervals, the keys that act off
  // Review, the tabs Talk is drawn on, and the controls off Review that never reach a route the server counts.
  const ALOUD_ASSIST = { talk: 'Talk', talkTitle: 'Talk to Factotum: ask what is overdue or what to do next, then answer by voice or by typing', unsaid: '(not said yet)', remote: 'Talking on {device}', takeOver: 'Take over', close: 'Close', review: 'Review aloud', reviewTitle: 'Back to Review: the item in front is read', typed: 'Ask or answer: what\'s overdue, the second one, done…', choice: 'Say or type: the first, or the second.', status: { none: 'That task is not there any more.', closed: 'That task is closed already.', merged: 'That task was merged into Task-{into}.' }, why: { moved: 'That row moved before the tap: nothing changed.', review_only: 'This session reads Review only: stop it and tap Talk.', not_holder: 'Another device holds the voice.', none: 'Nothing is talking now.' }, moved: 'The assistant moved to {device}', stopped: 'The assistant stopped. Tap Talk to start again.', notStarted: 'Could not start the assistant: ', media: 'Factotum' };
  const ALOUD_FOLLOW = { liveMs: 3000, idleMs: 15000 };
  const ALOUD_OFF_KEYS = ['d', 'x', 's', 't', 'l', 'e'];      // off Review, the keys that act on the focused row (Today's d x s t l and e opening it)
  const ALOUD_TALK_TABS = ['today', 'timeline', 'projects', 'search', 'review', 'stats'];
  // The stack (Task 7): a row's state, a row's date class, and the strip's words, each as the page draws them.
  const ALOUD_ROW = { closed: 'closed since', changed: 'changed since', gone: 'gone', read: 'read', decided: 'staged' };
  const ALOUD_FACT = { overdue: 'overdue', slipped: 'date passed', today: 'today', tomorrow: 'tomorrow' };
  const ALOUD_STRIP = { title: 'Conversation', notSaid: 'written, not said', staged: 'staged · see the tray', heard: 'You', said: 'Factotum', thread: 'The whole session in Chat', list: 'List' };
  // Stage 3 (Task 5): the bar's line while the working list steps, and every word of the holding place's cards (the stack's
  // Waiting block, Today's "From the assistant", a card's page at /c/<id>), as the page draws them.
  const ALOUD_STEP = { going: 'Going through {title}: {n} of {total}', next: 'Next', back: 'Back', keepGoing: 'Keep going', end: 'End of the list', pause: 'Looked at {n} in {title}' };
  const ALOUD_CARD = { title: 'Waiting', today: 'From the assistant · {n}', create: 'Create', edit: 'Edit', discard: 'Discard', undo: 'Undo', justRead: 'just read', made: 'Created Task-{id}', discarded: 'Discarded', back: 'Back', stale: 'That card changed: look again.', gone: 'This card is not waiting any more.', loading: 'Loading the card…', name: 'Name', due: 'Due', project: 'Project', noProject: 'No project', page: 'A card from the assistant', backWait: 'Back to waiting' };
  // Stage 4 (Task 5): every word the page adds for web lookups and findings (the stack's Waiting block, Today, a card's page,
  // the opened task), Settings → Sources, Log → What left and Usage's line; and whose word let a row of What left go.
  const LOOKUP_WORD = { looking: 'Looking up', asking: 'Look this up?', edit: 'Edit question', send: 'Look up', cancel: 'Stop', failed: 'Did not finish', note: 'Add as note', noteFocus: 'Add to the focus', keep: 'Keep', discard: 'Discard', reading: 'Reading {label}…', whatLeft: 'What left', noSources: 'No sources are declared in the config file.', justRead: 'just read', kept: 'Kept', unsure: 'not sure', disagree: 'other sites disagree', nothing: 'The lookup found nothing it could say.', usage: 'Web lookups: {s} searches, {f} pages read.', fee: "A search's fee may not be in this figure.", lookup: 'Web lookup', source: 'Read from your source', empty: 'Nothing left this machine in the last {n} days.', loading: 'Loading what left…', sent: 'sent', notSent: 'not sent', unknown: 'not known yet', moved: 'That lookup changed: look again.', publish: 'Public work record', handoff: 'Hand-off' };
  const LOOKUP_SAY = { own_words: 'your own words', said: 'your spoken yes', tap: 'your tap', own_source: 'your own source', page_tap: 'a tap on the page' };
  // Stage 5 (Task 5): every word the page adds for a prompt for Claude Code (its card in the stack's Waiting block, Today and a
  // card's page; the sheet; Settings → Hand-off; an opened task's hand-offs), a hand-off's states, and the settings' choices.
  const HANDOFF_WORD = { title: 'Prompt for Claude Code', copy: 'Copy', copied: 'Copied', send: 'Send', sendTo: 'Send to…', cancel: 'Cancel', stop: 'Stop', discard: 'Discard', anywhere: 'Anywhere', uncapped: 'No dollar cap', hours: 'hours', assumed: 'assumed', flagged: 'repeats words it read', resume: 'Continue it yourself', report: 'What the session reported', settings: 'Hand-off', check: 'Check now', checking: 'Checking…', machines: 'Machines', machinesHead: 'Machines and folders', off: 'Hand-offs are off.', edit: 'Edit', loading: 'Loading the prompt…', gone: 'That prompt is gone.', goal: 'Goal', steps: 'Steps', doneWhen: 'Done when', lookFirst: 'Look first at', prompt: 'The prompt as it will be sent', machine: 'Machine', where: 'Where', may: 'May', budget: 'Budget', time: 'Time limit', notChecked: 'not checked yet', cannot: 'cannot take it', ready: 'ready', marked: 'Drafted after reading {mark}.', copiedLine: 'A line repeats words from what the session read.', yours: 'This is your own text, so its Limits lines stay as you wrote them.', reread: 'The prompt changed. Read it again, then tap Send to… again.', noMachine: 'No machine can take this prompt now.', newDraft: 'It cannot be sent again. Ask for a new draft to send it, or copy it.', sentFrom: 'Sent from {device}', open: 'Open', stopping: 'Stopping the session.', stopNone: 'Nothing was running to stop.', copyFailed: 'Could not copy here.', reach: 'Factotum could not be reached.', list: 'Prompts for Claude Code', sendBusy: 'Checking the machine…', live: 'Sent to Claude Code · {n}', switchLabel: 'Hand-off to Claude Code', switchSub: 'Talk may draft a prompt for Claude Code on one of your machines. You read it on its card, confirm it on a sheet and approve it with your passkey: nothing runs anywhere without your tap on Approve and Face ID. The machines are in the config file; their folders are added here.', noMachines: 'No machine is set up in the config file.', folder: '{folder} folder', task: 'For', repo: 'Repository', edited: 'edited by you', awaiting: 'Waiting for your approval', approve: 'Approve', refuse: 'Refuse', notApproved: 'Not approved. Nothing ran.', checkingPath: 'Checking the path…', approveHead: 'What the machine would run', apPath: 'Path', apRemote: 'Remote', remoteWas: 'Its remote changed. It was {was}.', apBranch: 'Default branch', apAllow: 'Commands it may run without asking', apModel: 'Model', apPrompt: 'The whole prompt', until: 'Approve by {time}, or it lapses.', asking: 'Asking the machine…', noIdHere: 'Approve on a device with your passkey.', otherAddress: 'This machine expects another address.', faceCancelled: 'Face ID was cancelled.', noKeyHere: 'This device has no passkey this machine accepts.', otherPrompt: 'The machine holds another prompt than this card, so it cannot be approved. Refuse it.', lapsedHere: 'The time to approve it has passed. Nothing ran.', approving: 'Approving…', notAccepted: 'The machine did not take that approval. Nothing ran. You can try again.', openToApprove: 'Open the card to approve it.', isOff: 'switched off here', accepts: 'Accepts {labels}.', acceptsNone: 'Accepts no passkey yet.', mostLine: 'At most {may} · {where} · {cap} · up to {hours} hours.', capTop: 'a cap up to {n}', capOrNone: 'a cap up to {n} or none', noFolders: 'No folder yet.', addFolder: 'Add a folder', pathOn: 'Path on {machine}', checkPath: 'Check', add: 'Add', save: 'Save', remove: 'Remove', more: 'More', projects: 'Projects (a comma between)', onlyHere: 'Only on this machine', defaultBranch: 'Default branch', allowBox: 'Commands it may run without asking, one a line', modelBox: 'Model (empty for the default)', capBox: 'Cap in dollars (empty for none)', hoursBox: 'Hours', clean: 'clean', notClean: 'has changes that are not committed', checkFirst: 'Check the path first.', folderSaved: 'Folder added.', folderChanged: 'Folder saved.', folderRemoved: 'Folder removed.', removeAsk: 'Remove the {folder} folder from Settings? Nothing on the machine changes.', passkeys: 'Passkeys', pkSub: 'A passkey on a device approves hand-offs with Face ID. A machine trusts only the keys in its own file: paste the block below into each machine\'s file, once per device.', pkNone: 'No passkey is stored yet.', pkLabel: 'Name for this device', pkAdd: 'Add this device', pkAdding: 'Waiting for Face ID…', pkLoading: 'Reading the passkeys…', pkCannot: 'This browser cannot add a passkey here.', pkStored: 'This device\'s passkey is stored already.', pkName: 'Name this device first, in 1 to 40 characters.', pkAdded: 'Passkey added. Paste the block into each machine\'s file.', pkBlock: 'The approve block for a machine\'s file', pkRemoveAsk: 'Remove this passkey from Factotum? A machine still trusts it until it is removed from that machine\'s file.', pkRemoved: 'Passkey removed from Factotum.', on: 'On', allowNone: 'none', branchIs: 'default branch {branch}', incomplete: 'The machine\'s answer is incomplete.', orphansHead: 'Folders of a machine the file no longer names', checkedAgo: 'checked {ago}', agoNow: 'just now', agoMin: '{n} min ago', agoHour: '1 hour ago', agoHours: '{n} hours ago', agoDays: '{n} days ago', limitsAsking: 'Asking {machine} what it allows…', limitsUnknown: 'What {machine} allows is not known yet, so only the card\'s own settings are offered.', modelDefault: 'the machine\'s default model', modelIs: 'model {model}', modelPick: 'Model', modelDefaultOpt: 'The machine\'s default', modelOther: 'Another…', modelOtherBox: 'Model name', pickUp: 'Pick it up on {machine}', puBranch: 'Branch', puFolder: 'Folder', puCode: 'Open that folder in VS Code', puCodeNote: 'Claude Code lists the session there, not at the repository\'s root.', puLog: 'See the work', puMerge: 'Land it on {branch}', puByHand: 'Type it by hand: it holds a character a shell reads specially.' };
  const HANDOFF_STATE = { draft: 'not sent', awaiting: 'waiting for your approval', starting: 'starting', running: 'running', stalled: 'quiet for a while', finished: 'finished', failed: 'stopped with an error', stopped: 'stopped', lost: 'lost track', discarded: 'discarded' };
  const HANDOFF_WHERE = { worktree: 'in a new worktree', branch: 'on a new branch', main: 'on the main branch' };
  const HANDOFF_MAY = { plan: 'planning only', edits: 'editing files', act: 'acting without asking' };
  // The fix pass of the whole-stage review (beside `hoff`, below): the live and lost-track hand-offs Today lists (GET /api/handoff/live: null until read),
  // when they were read and the read on its way; when the sheet was drawn and whether a pointerdown landed on its Send since;
  // the cards whose typed text is compared with the next fresh read (a 409 stale answered a PUT of his text).
  // Hand-off approval (2026-11-25): the challenge each approval block was first drawn for and when (apSeen, apAt: Approve acts only for a
  // pointerdown on it HOFF_SETTLE_MS after that, apDown), the quiet line a cancelled passkey prompt left (apLine), the approval on its way;
  // the passkeys read for Settings (GET /api/passkeys: null until read; pkAt when a read failed), an enrolment on its way and its line.
  // The fix round of 2026-11-26: when this page last asked each machine for a fresh check in the background (checkAt), and whether
  // Settings was drawn since it was last left (setOpen: a background check of its machines once per opening).
  const hoffMore = { live: null, liveAt: -Infinity, liveReq: null, sheetAt: 0, sheetDown: false, rebase: new Set(), apSeen: {}, apAt: {}, apDown: false, apLine: {}, approving: null, pk: null, pkReq: null, pkAt: -Infinity, pkBusy: false, pkLine: '', checkAt: {}, setOpen: false };
  // The sheet's Send acts only for a pointerdown on it at least this long after the sheet was drawn: a second tap on Send to…
  // (on a phone the sheet's Send sits where Send to… was) lands too early and sends nothing. The live list is read again
  // at most this often while Today is drawn. A machine is asked for a fresh check in the background at most once a minute.
  const HOFF_SETTLE_MS = 600, HOFF_LIVE_MS = 30000, HOFF_CHECK_MS = 60000;
  // A folder's model picker offers the machine's default, the three names Settings offers for a Claude run (rippleModels), and
  // Another… (a name typed, MODEL_RE on the server).
  const HOFF_MODELS = ['sonnet', 'haiku', 'opus'];
  // Stats (stage 1a, the record): every word the toast's time line, the start mark and Settings → Stats say. The six answers
  // and Not sure are definitions.TIME_LABELS, case folded (tests/test_time_page.py holds them equal).
  const TIME_WORD = { q: 'About how much of your own time did Task-{n} take?', under_30: 'under 30 min', hour: 'about an hour', few_hours: 'a few hours', day: 'about a day', few_days: 'a few days', week_plus: 'a week or more', unsure: 'Not sure', skip: 'Skip', saved: 'Saved', gone: 'Not saved: Task-{n} is not finished any more.', start: 'Working on it', started: 'Working on it since {day}', marked: 'Marked as being worked on', head: 'Stats', askLabel: 'Ask how long finished tasks took', askSub: 'After some tasks you finish, one line asks about how much of your own time it took: six answers, Not sure and Skip, at most three a day. The same question waits on Review for finished tasks it did not ask about. Free: no Claude run, and nothing leaves this machine. Off: the time question is not asked, here or on Review.' };
  // The time line's answers in the order drawn: definitions.TIME_BUCKETS, then Not sure.
  const TIME_KEYS = ['under_30', 'hour', 'few_hours', 'day', 'few_days', 'week_plus', 'unsure'];
  // Why a dropped task went, as History and the Log say it (definitions.DROP_LABELS; a test holds them equal).
  const DROP_WORD = { not_needed: 'not needed any more', someone_else: 'someone else did it', no_time: 'no time for it', decided_against: 'decided against it', not_real: 'it wasn\'t a real task', unsure: 'not sure' };
  const FOLLOW_WORD = { took: 'A question about finished work', dropped: 'A question about a dropped task', qTook: 'About how much of your own time did it take?', qDropped: 'Why did it go?', done: 'Done {day}', droppedOn: 'Dropped {day}', skip: 'Skip for now', staged: 'Staged: {what}', takeBack: 'Take back', showTask: 'Show the task', hideTask: 'Hide the task', loadingTask: 'Loading the task…', failedTask: 'Could not load the task ({why}).', note: 'Your answer is staged in the tray; Apply writes it, and History undoes it. A question you skip comes back on later days, for three weeks.', tag: 'A question about a tag', filed: 'Factotum filed it as {kind}.', marked: 'Factotum marked it: {signal}.', noKind: 'Factotum found no kind for it.', qTag: 'Right, or not right?', qWhich: 'Which kind was it?', notRight: 'Not right', tagRight: 'the tag: right', tagNone: 'the tag: no kind fits', tagUnsure: 'the tag: not sure', tagKind: 'the tag: it was {name}', tagNot: 'the tag: not {name}' };
  // A tag answer as History, the Log and the tray say it ("the tag: not right"): Check tags' answers and Review's (task stats 1t).
  const TAG_ANSWER_WORD = { right: 'right', not_right: 'not right', unsure: 'not sure' };
  // Stats (stage 1s, the Stats tab): every word the page itself draws there and in Settings → Stats. The plan's table first, verbatim; after
  // `canvasNoToken` the labels the panels need beside the server's sentences (outcomes, source groups, a panel's base, a range's caption).
  // Every sentence about a figure is Python's (GET /api/stats/panels' `words`): the page draws numbers and these labels, and words nothing.
  const STATS_WORD = { tab: 'Stats', period: 'Period', periods: [['this_week', 'This week'], ['last_week', 'Last week'], ['this_month', 'This month'], ['last_month', 'Last month'], ['last_12_months', 'The last 12 months'], ['all', 'All time'], ['custom', 'Custom range']], from: 'From', to: 'to', compareWeek: 'Compare with the week before', compareMonth: 'Compare with the month before', compareDays: 'Compare with the {n} days before', split: 'Split by', splits: [['none', 'Nothing'], ['project', 'Project'], ['area', 'Area'], ['source', 'Source'], ['type', 'Kind of work'], ['skill', 'Skill'], ['signal', 'Signal']], titles: { flow: 'Flow', follow: 'Follow-through', where: 'Where it went', kinds: 'Kinds and skills', signals: 'Signals', multi: 'Multi-step work and long-term goals', sources: 'Sources', days: 'Days from asked to finished', rhythm: 'Rhythm', people: 'People', claude: 'What Claude proposed', estimates: 'Your estimates', curio: 'Curiosities' }, outside: 'Outside deadlines', own: 'Your own commitments', pct: '({n}%)', against: 'against {n}', came: 'came in', finished: 'finished', dropped: 'dropped', letGo: 'let go', openNow: 'open now', openOn: 'open on {day}', ages: 'How old what is open is', ageRows: ['Under a week', '1 to 4 weeks', '1 to 3 months', 'Older'], week: 'a week', partWeek: 'part of a week in the period', before: 'the {n} days before', byProject: 'Share of estimated effort, by project', byArea: 'Share of estimated effort, by area', bySize: 'Finished tasks by size', plusLarge: '+ {n} L', closesByDay: 'When closes were recorded, by weekday', byHour: 'By hour', recordingsByDay: 'When recordings happened', weekdays: ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'], mostOwed: 'Most tasks owed to', kinds: ['Mail suggestions', 'Recording proposals', 'Planner proposals', 'Link suggestions', 'Filing', 'Ripples', 'Other'], cols: ['Kind', 'Offered', 'Accepted', 'Dismissed', 'Undone'], assistant: 'The assistant', table: 'Show the figures as a table', tableHide: 'Hide the table', more: 'Dates moved, undated commitments, why dropped', loading: 'Reading the stats…', failed: 'The stats could not be read: {why}', retry: 'Try again', list: 'How long did these take?', listMore: '{n} more', listAnswered: 'Answers you gave ({n})', listChange: 'Answers you gave can be changed here too.', ask: 'Ask about these stats', askHint: 'the same figures as the panels · a turn is a Claude run', askFirst: 'Ask about these stats: “which project slipped most this month?”', askFirstPhone: 'Ask about these stats', askNext: 'Ask a follow-up', close: 'Close', canvasLabel: 'Read what Canvas still knows', canvasSub: 'Factotum asks Canvas for the state of every item it has a task for, over the days you choose, and keeps only what Canvas said: handed in, graded, excused, missing, and whether an automatic zero was entered, never a grade. Free, no Claude run. It reaches Canvas and changes no task.', canvasDays: [[30, 'the last 30 days'], [100, 'the last 100 days'], [365, 'the last year'], [730, 'the last two years']], canvasRead: 'Read now', canvasAsked: 'Asked. The scheduler reads it within a minute.', canvasLast: 'Last read {when}: {line}', canvasFailed: 'The last read failed. The Log has the reason.', canvasNoScheduler: 'This instance runs no scheduler, so nothing here can read Canvas.', canvasNoToken: 'Canvas is not set up here: no Canvas token.', outcomes: { on_time: 'on time', within_day: 'within a day', late: 'late', missed: 'missed', aside: 'set aside ahead', dropped_after: 'dropped after it passed', lapsed: 'let lapse', open: 'open' }, ofN: '{a} of {b}', sources: { hand: 'By hand', recording: 'Recordings', canvas: 'Canvas', mail: 'Mail', chat: 'Chat', claude: 'Claude', calendar: 'Calendar', planner: 'Planner' }, noProject: 'No project', noSize: 'No size', bySource: 'Share of estimated effort, by source', bases: { flow: '{n} came in', where: '{n} tasks below large', whereAll: '{n} tasks with a size', multi: '{n} tasks with steps', sources: '{n} tasks', days: '{n} learned of', rhythm: '{n} closes', people: '{n} tasks owed', claude: '{n} offered', estimates: '{n} answers', curio: '{n} finished', kinds: '{n} tasks with a kind', signals: '{n} tasks finished and tagged' }, since: 'since {day}', notKept: 'Not enough records yet. Kept since {day}.', whereRow: '{share}% of {n}', whereCap: 'Each share is of the estimated hours, over the finished tasks below large it names; the large tasks after “+” are counted beside it, not in it.', whereCapAll: 'Each share is of the estimated hours, over the finished tasks with a size it names, large tasks included.', steps: '{d} of {n} steps', reached: 'reached', longterm: 'Long-term', half: 'half took this long or less', fourInFive: 'to where 4 in 5 had finished', days: 'days', weeksOf: 'Weeks beginning {from} to {to}.', owedRow: '{n} · {f} finished', size: 'Size', key: 'Name', leadShare: 'Leading, teaching, presenting and planning: {n}% of the estimated effort among tasks with a kind.', tagNone: { type: 'No kind', skill: 'No skill', signal: 'No signal' }, untagged: 'Not tagged yet', severalEach: 'A task with several counts once under each, so the rows do not add up to the total.', tagsLater: 'Kinds of work, skills and signals come once your tasks are tagged.', byTag: { type: 'Share of estimated effort, by kind of work', skill: 'Share of estimated effort, by skill', signal: 'Share of estimated effort, by signal' }, kindsBy: 'Finished tasks by kind of work', skillsBy: 'Finished tasks by skill', skillsGrid: 'Finished tasks by skill and project', sigModel: 'Signals read by the model', sigCounted: 'Signals from the record', effortX: '{n}% of the estimated effort', effortUnder: 'under 1% of the estimated effort', shareTasks: '% of tasks', shareEffort: '% of effort' };
  // The Stats tab's panels in the order drawn (stats.PANELS).
  const STATS_PANELS = ['flow', 'follow', 'where', 'kinds', 'signals', 'multi', 'sources', 'days', 'rhythm', 'people', 'claude', 'estimates', 'curio'];
  // The Stats tab: `p` the parameters (kept in this browser), `res` GET /api/stats/panels as last answered, `list` GET /api/stats/time/waiting,
  // `seq` the newest load (an older answer is dropped), `at` when `res` came, `tables` the charts shown as tables too, `listAll` every waiting
  // row shown, `listAnswered` the rows already answered shown; `canvasDays` the span Settings → Stats' Canvas read asks for (a page variable,
  // never a Settings key: 100 days at first); `more` Follow-through's lesser facts unfolded (kept here: a redraw rebuilds the panel); `publish`
  // the public work record's preview drawn in the tab's place while the address is /stats/publish (stage 2).
  const stv = { p: { period: 'this_month', from: '', to: '', compare: false, split: 'none' }, res: null, list: null, loading: false, error: '', seq: 0, at: 0, tables: new Set(), listAll: false, listAnswered: false, canvasDays: 100, more: false, publish: false, resume: { open: false, res: null, key: null, q: '', loading: false, busy: false, error: '', seq: 0, msg: '' } };
  // Stats stage 3: the resume context's fixed words (Stats tab, "Resume context"); the text itself is the server's, drawn as text.
  const RESUME_WORD = { open: 'Resume context', hide: 'Hide the resume context', head: 'Resume context for {span}', sub: 'Private: built from your own records for the period above. Check it before pasting it anywhere.', loading: 'Building the resume context…', failed: 'The resume context could not be read: {why}', retry: 'Try again', copy: 'Copy', copied: 'Copied.', copyFailed: 'Copying did not work here. Select the text and copy it.', download: 'Download', refused: 'The resume context cannot be built until this is put right in your config file:', conflicts: 'These names would have named a project you do not name in the resume: give the entry a public_name in your tag lists, or retire it.', highlights: 'Highlights for the resume are approved on the public page\'s preview.', previewLink: 'Open the preview' };
  // Settings → Stats' tags section (stage 1b, Task 6): the way chosen per offer, the open accept box (its text is in `draft`), a refusal's words per place, the tap in flight, Check tags' cards and answers until saved, the last sitting's line, the poll's timer, the full view (GET /api/stats/tags) and its read.
  const tgs = { way: {}, box: null, msg: {}, busy: '', check: null, done: '', poll: 0, view: null, readAt: 0, reading: false, readErr: '' };
  // Stats stage 2 (Task 5): the public work record's fixed words (the preview at /stats/publish, Publish and Download, highlights, Settings → Stats'
  // rows, the opened task's line). Every name, label, reason, draft and server sentence drawn beside them is data, through esc.
  const PUBLIC_WORD = { title: 'Public work record', back: 'Stats', loading: 'Building the preview…', failed: 'The preview could not be read: {why}', retry: 'Try again', nothing: 'No project is visible yet. To show one, give it public: detail and a public_name (or public: aggregate to count it without a name) in taxonomy.projects in your config file, then restart Factotum.', refused: 'The page cannot be built until this is put right in your config file:', conflicts: 'These names would have named a project you do not show: give the entry a public_name in your tag lists, or retire it.', conflictSlot: { kind: 'a kind of work', skill: 'a skill', signal: 'a signal', project: 'a project\'s public name' }, wide: 'At full width', phone: 'On a phone (390 px)', card: 'The card for your own page (320 × 260)', frameWide: 'Your public page at full width', framePhone: 'Your public page on a phone', frameCard: 'Your public card', noFrames: 'The preview could not be drawn: the build gave no address for it.', sizes: 'Sizes: {list}.', kb: '{f} {n} KB', mine: 'Only you see these lists: the page names only the projects shown by name.', named: 'Shown by name', unnamed: 'Counted without a name', notCounted: 'Not counted', noneHere: 'None.', asLabel: 'shown as {label}', keepOut: 'To keep a project out of every figure, set it to none.', withheldHead: 'Held back this time', withheld: { follow_outside_floor: 'Commitments to outside deadlines are held back until enough of them have come due.', follow_own_floor: 'Your own commitments are held back until enough of them have come due.', kinds_floor: 'Kinds of work are held back until enough finished tasks have a kind.', effort_answers: 'The share of estimated effort is held back until enough of your estimates are answered.', signals_unchecked: 'Signals read by the model are held back until you have checked a sample of tags.', data_file: 'The data file is left out because the page is not to be indexed. Download holds it.' }, withheldCode: 'Held back this time: {code}.', changedHead: 'Settings changed since the last Publish', changed: { named: '{project}: now shown by name. A reader who compares the two versions will see its name beside work that was already counted.', unnamed: '{project}: no longer shown by name. The old version names it; the new one still counts its work.', none: '{project}: now set to none. The totals fall by its work.', counted: '{project}: now counted without a name. The totals take in its work.' }, newHead: 'New since the last Publish', newNamed: 'Shown by name for the first time: {list}.', newTags: 'Tag names appearing for the first time: {list}.', newAdded: 'Highlights added: {n}.', newWithdrawn: 'Highlights withdrawn: {n}.', newPanels: 'Panels switched: {list}.', newNone: 'Nothing is new since the last Publish.', panels: { glance: 'At a glance', effort: 'Share of estimated effort', kinds: 'Kinds of work', skills: 'Skills', follow_through: 'Commitments that came due', goals: 'Multi-step work', signals: 'Signals', months: 'Finished tasks by month', projects: 'Projects' }, actsHead: 'Publish', noTitle: 'Set stats.public.title in your config file before publishing or downloading.', noFolder: 'No publish folder is set: give stats.publish.folder in your config file to publish into your site. Download works without one.', toFolder: 'Publish to {label}', toZip: 'Download a zip', confirmFolder: 'Check this, then publish', confirmZip: 'Check this, then download', publishNow: 'Publish', downloadNow: 'Download', cancel: 'Cancel', publishing: 'Writing the files…', zipping: 'Preparing the zip…', confirming: 'Asking for the confirmation…', downloaded: 'work-record.zip was handed to your browser.', written: 'Written: {list}.', removed: 'Removed: {list}.', unchanged: 'Unchanged: {list}.', confirmAgain: 'Confirm again', panelState: { new: '{panel}: new.', changed: '{panel}: changed.', added: '{panel}: now shown.', gone: '{panel}: no longer shown.' },notDone: 'Not done: {why}', stale: { changed: 'Your public work record is {days} days old and its numbers have changed.', withdrawn: 'Your public work record still shows a highlight you withdrew.', unnamed: 'Your public work record still names a project you no longer show by name.' }, staleBare: 'Your public work record has gone stale.', toFolderBare: 'Publish to your folder', later: 'Remind me later', laterDone: 'The reminder is put off.', hlHead: 'Highlights', hlSub: 'One sentence about finished work, drafted by a small Claude run. Nothing is shown until you approve its words.', needs: 'needs your approval for the public page', needsOther: 'needs your approval', flagsHead: 'Flagged words: edit them out, or tick each one to keep it.', flags: { address: 'an address', digits: 'a long number', task_number: 'a task number', person: 'a person', project: 'a project name', name_like: 'looks like a name', codename: 'a word only one project uses', repeats: 'words from the task names' }, sentence: 'The sentence', audHead: 'Approve it for', aud: { public: 'The public page', resume: 'The resume' }, approve: 'Approve', discard: 'Discard', withdraw: { public: 'Withdraw from the public page', resume: 'Withdraw from the resume' }, approvedFor: 'Approved for: {list}.', queued: 'Waiting to be drafted.', failedDraft: 'The draft did not finish.', draftAgain: 'Draft again', withdrawn: 'Withdrawn.', drafts: 'Waiting for you', approved: 'Approved', withdrawnHead: 'Withdrawn', reached: 'Draft highlights for reached goals', reachedN: '{n} reached goals wait for a highlight.', reachedOne: '1 reached goal waits for a highlight.', hlOff: 'Draft highlights is off in Settings → Stats.', asked: 'Asked. The scheduler drafts it within a few minutes.', askedN: 'Queued {n} drafts. They are drafted one at a time within the day\'s limit, so some may wait until a later day.', askedOne: 'Queued 1 draft. The scheduler drafts it within a few minutes.', hlNone: 'No highlight waits for you.', taskDraft: 'Draft a highlight', taskSaid: { queued: 'A highlight for this task waits to be drafted.', draft: 'A highlight for this task is drafted and needs your approval.', approved: 'This task has an approved highlight.', withdrawn: 'This task\'s highlight was withdrawn.', discarded: 'This task\'s last highlight was discarded.' }, taskOpen: 'Open the preview', setHead: 'Public work record', switch: 'Draft highlights', switchSub: 'One small Claude run with no tools writes one sentence about a multi-step task you finish in a project you show by name, or a task you ask for. Nothing is shown until you approve it.{cost}', switchBoth: ' About {lo} to {hi} cents a draft at API prices; at most {usd} a day, taps included.', switchRun: ' About {lo} to {hi} cents a draft at API prices.', switchDay: ' At most {usd} a day, taps included.', cents: '{n} cents', remind: 'Remind me when my public page is stale', remindSub: 'One notification when the page you published has gone stale. Nothing is sent before your first Publish or without a folder.', staleDays: 'Days before it counts as stale', staleDaysSub: 'At least 7; its numbers must have changed too.', visHead: 'What each project shows', visSub: 'Set in your config file (taxonomy.projects: public and resume); read only here.', visCols: ['Project', 'Public page', 'Resume'], vis: { detail: 'by name', aggregate: 'counted without a name', none: 'not counted' }, visNone: 'No project is set to show yet.', visFile: 'set in your config file', titleSet: 'The page has a title.', lastPub: 'Last published {when}, {how}.', hows: { folder: 'to {label}', download: 'as a zip' }, open: 'Preview your public page' };
  // The preview's state: `view` GET /api/stats/public/preview, `over` GET /api/stats/public, `hl` the highlights' listing (GET /api/stats/highlights,
  // then each tap's answer); one read at a time; `confirm` the confirmation in force {how, sha, words, token}: the token lives here only (never in
  // the address, `draft`, storage or an attribute) and is dropped at its one use or a refusal; `busy` the tap in flight; `msg` a refusal's or an
  // answer's words by the place they stand; `answer` Publish's answer; `tick`, `aud` and `flags` a highlight's ticked words, audiences and the
  // flags a 409 returned, by highlight id (its text is in draft.hl).
  const pub = { view: null, over: null, hl: null, reading: false, again: false, readErr: '', readAt: 0, confirm: null, busy: '', msg: {}, answer: null, tick: {}, aud: {}, flags: {} };
  try { Object.assign(stv.p, statsClean(JSON.parse(localStorage.getItem('factotum.stats') || '{}'))); } catch (_) {}
  // The hand-offs read (GET /api/handoffs/{id}: handoff.public) by id, each {h, rev: the card's rev it was read for}; the reads on
  // their way; the sheet (its token is this page's, good once); the one send or confirmation on its way; Settings' fresh checks;
  // the watch's timer (a live hand-off read again, never sent).
  const hoff = { cache: new Map(), req: new Map(), sheet: null, busy: null, checks: {}, watchT: null };
  // Stage 5 (Task 7): every word the voice guide's overlay adds (What can I say?); the guide's own words are the server's.
  const GUIDE_WORD = { open: 'What can I say?', title: 'Talking to Factotum', close: 'Close', howto: 'How it works', say: 'Say', does: 'What happens', fast: 'Answered at once', model: 'Claude answers', off: 'Switched off', loading: 'Loading…', failed: 'Could not load the guide.', settings: 'The voice commands', settingsSub: 'A how-to and every command you can say, with what is switched off and where to turn it on.', sections: 'Sections' };
  // The guide over the page: open, the newest GET's number (an older answer is dropped), its answer, a failed one; its menu's
  // sections on the screen (drawn into the next draw) and the first of them the menu was last scrolled to (2026-11-26).
  const vguide = { open: false, req: 0, data: null, failed: false, on: [], first: null };
  // The section menus (2026-11-26, the navigation round): Settings' sections in the order drawn, each [key, the menu's name,
  // its heading as drawn]; Machines and folders and Passkeys are Hand-off's sub-sections (their headings are h4.setsub).
  const SECNAV_WORD = { settings: 'Settings sections', voice: 'Voice' };
  // Settings' sections (settingsSectioned): the existing headings keep their words; Voice is new, its heading SECNAV_WORD's.
  const SETTINGS_SECS = [['review', 'Review', 'Review and lifecycle'], ['voice', 'Voice', SECNAV_WORD.voice], ['notifications', 'Notifications', 'Notifications'], ['inputs', 'Inputs', 'Inputs'], ['accounts', 'Email accounts', 'Email accounts'], ['outputs', 'Outputs', 'Outputs'], ['claude', 'Claude', 'Claude'], ['web', 'Web lookups and sources', 'Web lookups and your sources'], ['handoff', HANDOFF_WORD.settings, HANDOFF_WORD.settings], ['machines', HANDOFF_WORD.machinesHead, HANDOFF_WORD.machinesHead], ['passkeys', HANDOFF_WORD.passkeys, HANDOFF_WORD.passkeys], ['stats', 'Stats', 'Stats'], ['connections', 'Connections', 'Connections']];
  // Settings → Voice: the fields renderSettings draws under Review from the first key's up to (not with) the second's.
  const SETTINGS_VOICE = ['review.aloud.enabled', 'links.suggestions_per_review'];
  // What the Settings menu holds between redraws: the sections on the screen, the first of them it was scrolled to, a frame asked.
  const setNav = { on: [], first: null, frame: 0 };
  // The planned day (stage 1, design 2026-11-28 §5): every fixed word of a plan and of Soft / Hard. A plan is the day the owner
  // means to work on a task, not a date it is due: a passed one is "planned earlier", never said as a due date that has passed
  // (tests/test_planned_page.py reads this line). `past` and `far` are the server's plans.PAST and plans.FAR, word for word.
  const PLAN_WORD = { planFor: 'Plan for…', move: 'Move plan…', clear: 'Clear plan', planned: 'Planned', today: 'Today', tomorrow: 'Tomorrow',
    past: 'A plan is for today or a later day.', far: 'A plan is at most a year ahead.', staged: 'Plan staged · press Apply in the tray to save it',
    cleared: 'its plan cleared', plannedFor: 'planned for {day}', earlier: 'planned {day}', soft: 'Soft', hard: 'Hard',
    softDate: 'Soft date', hardDeadline: 'Hard deadline', keepEach: 'each keeps its own' };
  const PLAN_AHEAD = 366;      // plans.MAX_AHEAD: the last day a plan may be is today plus this many days
  const PLAN_DAY = /^\d{4}-\d{2}-\d{2}$/;      // a plan's day as views.overlay reads it (`_PLAN_DAY`, ASCII digits)
  const PLAN_TAP_MS = 400;      // a day pressed this soon after Plan for… opened the picker is the second tap of that press: not taken
  let planOpenedAt = 0;      // when Plan for… last opened a picker
  const ALOUD_NOT_COUNTED = '#tabs, [data-fold], .chev, [data-chev], a, #tray-toggle, [data-aloud], #aloud-talk';
  const ALOUD_ICON = { play: '<svg width="14" height="14" viewBox="0 0 14 14" fill="currentColor"><path d="M3 1.5v11l9.5-5.5z"/></svg>', pause: '<svg width="14" height="14" viewBox="0 0 14 14" fill="currentColor"><rect x="2.5" y="1.5" width="3.2" height="11" rx="0.8"/><rect x="8.3" y="1.5" width="3.2" height="11" rx="0.8"/></svg>', mic: '<svg width="14" height="14" viewBox="0 0 14 14" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"><rect x="4.75" y="1" width="4.5" height="7.5" rx="2.25"/><path d="M2.5 6.5a4.5 4.5 0 0 0 9 0M7 11v2"/></svg>', type: '<svg width="14" height="14" viewBox="0 0 14 14" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linecap="round"><rect x="1" y="3.25" width="12" height="7.5" rx="1.3"/><path d="M3.6 5.9h.01M5.8 5.9h.01M8.2 5.9h.01M10.4 5.9h.01M4.6 8.3h4.8"/></svg>' };
  // Ten milliseconds of silence (80 samples at 8 kHz): played inside the tap that starts or resumes, so the browser lets the element play later.
  const SILENT_WAV = 'data:audio/wav;base64,UklGRnQAAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YVAAAACAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgA==';
  const RV_SETTLE_MS = 400;      // a tap on the decisions this soon after a new item came in front is not taken
  // Which presses the settle guard holds: every control inside the card (the bar, the suggested answer, a group's task
  // buttons, the answers in the body all sit where the last card's controls were), but the moves, the list and the reading
  // line (review 2026-11-20: a double click on Keep landed on a group member's Drop drawn at the first click).
  const RV_FREE = /^(?:say|list|next|back|first|continue|end|goto:)/;
  const rvSettles = (opt, inCard) => inCard && !RV_FREE.test(String(opt || ''));
  let lastBatch = null;
  let chat = { threads: null, sessions: [], origin: null, current: null, messages: [], live: null, busy: false, place: null };   // place: the key of the conversation in place whose turn runs (stage 6)
  let lastTap = { id: null, at: 0 };   // for the hand-rolled double-click on rows
  let railTap = { id: null, timer: null };   // a Top tile waits a moment for a second tap before it acts
  // What is being typed, kept outside the DOM: every render() rebuilds the panel (a chat turn's status
  // line re-renders it every second), and a long prompt must survive that with its caret.
  const draft = { cmd: '', ask: '', askFor: null, pick: '', outcome: '', askToday: '', askTask: '', askTaskFor: null,
                  newLine: '', newName: '',      // the New task line; the phone sheet's "What needs doing" (stage 6)
                  findQ: '', picks: {},      // Find any task's box; the shared task picker's boxes by slot (stage 6)
                  cardEd: {},      // a card's page (/c/<id>): the fields typed, by card id (stage 3 of the assistant)
                  edit: {},      // the editor's typed text by task id: {name?, context?, who?} until it is staged (stage 6)
                  step: {},      // an Add a step line's text by task id (stage 6)
                  searchQ: '', askSearch: '',      // the Search tab's box and its question to Claude (2026-11-18)
                  askStats: '',      // the Stats tab's question to Claude (stats, stage 1s)
                  tagName: '', tagDesc: '',      // Settings → Stats: a suggestion's accept box, its name and description (stats, stage 1b)
                  hl: {},      // a highlight's sentence as edited, by highlight id (#hl-<id>, the public work record's preview; stats, stage 2)
                  sg: {}, askSg: '', askSgFor: null,      // a Review suggestion card's draft by evidence id, and the question on that card (2026-11-18)
                  aloudType: '',      // Review aloud's typed answer (#aloud-type, outside #panel: the bar never redraws it; task 10)
                  lookupEd: {},      // stage 4: a lookup's question as edited, by lookup id (the stack's box, outside #panel)
                  hoFolder: null, hoPkLabel: '' };      // hand-off approval: Settings' folder form (one at a time) and a passkey's name
  let asking = null;        // {id, name} of the task whose outcome the toast asks (ripples (stage 5): the outcome question)
  try { draft.cmd = sessionStorage.getItem('factotum.cmd') || ''; sessionStorage.removeItem('factotum.cmd'); } catch (_) {}   // kept by reloadKeepingDraft
  const TOUCH = () => window.matchMedia('(hover: none)').matches;
  let logView = 'all', logQuiet = false, logLimit = 60, logOpen = new Set(), usageDays = 7;
  try { const v = localStorage.getItem('factotum.logview'); if (['timeline', 'changes', 'runs', 'all', 'usage', 'left'].includes(v)) logView = v; logQuiet = localStorage.getItem('factotum.logquiet') === '1';
    if (localStorage.getItem('factotum.usagedays') === '30') usageDays = 30; } catch (_) {}
  let linkView = 'all';     // Today's and Timeline's All / Linked / Ready now (links (stage 4b): filters and the Linked view)
  try { const v = localStorage.getItem('factotum.linkview'); if (['all', 'linked', 'ready'].includes(v)) linkView = v; } catch (_) {}
  let summary = null;       // /api/summary payload: the Today summary, what changed since, the refresh state
  let sumTimer = null;
  // Which sections are folded, per tab ("today:week", "timeline:later", "projects:<name>"); kept in
  // this browser so the layout survives a reload and the next session.
  let folds = {};
  try { folds = JSON.parse(localStorage.getItem('factotum.folds') || '{}'); } catch (_) { folds = {}; }
  if (!folds || typeof folds !== 'object' || Array.isArray(folds)) folds = {};
  const folded = (key, dflt) => Object.prototype.hasOwnProperty.call(folds, key) ? !!folds[key] : !!dflt;
  function setFold(key, shut) { folds[key] = !!shut; try { localStorage.setItem('factotum.folds', JSON.stringify(folds)); } catch (_) {} }
  let ui = { tab: 'today', focus: null, focusAt: null, sel: new Set(), open: new Set(), laterOpen: false, datePick: false, trayOpen: false, trayOff: new Set(), rvNotes: {}, rvList: false, rvMemberLater: null, remOpen: null, dueOpen: null, sinceOpen: null,
             railOpen: !window.matchMedia('(max-width: 860px)').matches, chatDrawer: false,
             page: null, pageScroll: 0, pageMore: false, pageLater: false,      // the task page: its id, the list's scroll, a phone's More and Later open
             card: null,           // a card's page (/c/<id>, stage 3 of the assistant): the card's id
             bulkMore: false,      // the phone's short bar shows its second line (back to false when nothing is selected)
             askTask: null,        // the opened task whose conversation shows (stage 6; one at a time)
             newOpen: false,       // the New task line is open (stage 6; a desktop's list tabs)
             sheet: null,          // the phone's New task sheet when open: {due, pick, project, effort, links, hit, linking} (stage 6)
             findOpen: false,      // Find any task is open (stage 6)
             edWho: {},            // the editor's "is for" / "waiting on" choice by task id, kept only while its field is empty (stage 6)
             linkFor: null, linkHit: null,      // the opened task whose Link a task is open, and the task its picker found (stage 6)
             moreFor: null, mergeFor: null,     // the opened task whose More is open, and whose Merge into another picker shows (stage 6)
             bulkLink: false, bulkSwap: false,   // two selected rows: the Link line is open, and its two tasks are swapped (stage 6)
             rvEdit: false,                      // Review: the card's editor is open (kept in this browser; 2026-11-18)
             sgLinkFor: null, sgLinkHit: null,   // the suggestion card whose Link a task is open, and the task its picker found
             searchFilters: false,               // a phone's Search filters are unfolded
             planOpen: null, dueHard: null, bulkHard: null };      // the planned day: the task whose picker is open; Soft / Hard pressed in the open due form and in the bulk bar (null: none)
  // Stage 5: which hand-off each prompt card holds, kept for this tab, so a sent card's page (/c/<id>: not waiting any more) still
  // draws after a reload (handoffKeepCard writes it).
  try { const k = JSON.parse(sessionStorage.getItem('factotum.cardHo') || '{}'); ui.cardHo = k && typeof k === 'object' && !Array.isArray(k) ? k : {}; } catch (_) { ui.cardHo = {}; }
  try { ui.tab = parseAddress().tab; } catch (_) {}
  try { const r = localStorage.getItem('factotum.rail'); if (r === '0' || r === '1') ui.railOpen = r === '1'; } catch (_) {}
  try { ui.rvEdit = localStorage.getItem('factotum.rvedit') === '1'; } catch (_) {}
  try { ui.rvSay = localStorage.getItem('factotum.rvsay') === '1'; } catch (_) {}      // "Show how it would be read", per browser (2e)
  // The tray is drawn from its cache in load() (trayBoot); a tray this browser kept before it moved to the server is handed over there (carryOldTray).

  const TODAY = () => new Date(data.today + 'T12:00:00');
  const PHONE = () => window.matchMedia('(max-width: 700px)').matches;
  const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const byId = id => data.tasks.find(t => t.id === id);
  // An expired sign-in answers an /api request with a redirect to the login page on another origin; with
  // redirect: 'manual' the page sees it as an opaqueredirect. A 401 or 403 counts the same (/api sends
  // none of the three). A restarting server (502) or no network (fetch rejects) is not a sign-out.
  const expired = r => r.type === 'opaqueredirect' || r.status === 401 || r.status === 403;
  // The build stamp the page loaded with; every /api response carries the server's. When they differ a
  // newer app is on the server, and the next return to the front reloads (onReturn).
  const BUILD = (document.querySelector('meta[name="factotum-build"]') || {}).content || '';
  let newBuild = false;
  function noteBuild(r) { const b = r.headers.get('X-Factotum-Build') || ''; if (BUILD && b && b !== BUILD) newBuild = true; }
  // A fetch that rejects (no network, a refused connection) is marked `network` so a caller can tell it
  // from a fault in the page; its message is unchanged.
  const netFail = e => { if (e && typeof e === 'object') e.network = true; throw e; };
  const api = (path, opts) => fetch(path, Object.assign({ headers: { 'Content-Type': 'application/json' }, redirect: 'manual' }, opts)).catch(netFail).then(r => {
    noteBuild(r);
    if (expired(r)) { signedOut(); throw new Error('signed out'); }
    if (!r.ok) return r.json().catch(() => null).then(j => {
      // The message stays the status (what every toast shows); a refusal's own words ride along as `detail`, and the
      // whole answer as `body` (a tray route's refusal carries the tray beside its words).
      const e = new Error(r.status); e.status = r.status; e.body = j;
      if (j && typeof j.detail === 'string') e.detail = j.detail;
      if (j && j.factotum_refused === true) e.factotumRefused = true;      // Factotum's own refusal (a push address it does not post to)
      throw e;
    });
    return r.json();
  });

  // A task as it will be after Apply: its staged decision and date, and its links with the staged link
  // changes and suggestion verdicts drawn in (overlayRel), and the editor's staged edits (stage 6), and Pin and Long-term,
  // which stand beside the decision under "<id>:top" and "<id>:lt" (spoken Review stage 1). Never mutates `data`.
  const BESIDE = [':top', ':lt'];      // the keys that stand beside a task's decision: "<id>:top", "<id>:lt"
  function view(t) {
    const st = staged.get(t.id), due = staged.get(t.id + ':due'), rel = overlayRel(t);
    const top = staged.get(t.id + ':top'), lt = staged.get(t.id + ':lt');
    const edits = EDIT_FIELDS.map(f => staged.get(editKey(t.id, f))).filter(Boolean);
    const merged = [...staged.values()].some(s => s.op === 'merge' && s.task_id === t.id);
    const plan = staged.get(t.id + ':plan');      // the planned day (stage 1): views.overlay's P1, step for step
    if (!st && !due && !rel && !merged && !edits.length && !top && !lt && !plan) return t;
    const setOf = e => e && e.op === 'set' ? e.fields : {};
    const v = Object.assign({}, t, due ? due.fields : {}, ...edits.map(e => e.fields), setOf(top), setOf(lt), st ? st.fields : {});
    if (plan && plan.op === 'plan') {      // a day of null (or none) takes the plan off, a YYYY-MM-DD string sets it, anything else changes nothing
      const day = plan.fields && typeof plan.fields === 'object' && !Array.isArray(plan.fields) ? plan.fields.day : undefined;
      if (day == null) delete v.planned; else if (typeof day === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(day)) v.planned = day;
    }
    if (rel) v.rel = rel;
    if (merged) v.status = 'dropped';      // a staged merge: the duplicate leaves the lists
    if (top && top.op === 'pin_top') v.top_rank = v.top_rank || 99;
    if (top && top.op === 'unpin') v.top_rank = null;
    if (lt && lt.op === 'longterm') v.longterm = 1;
    if (!st) return v;
    if (st.op === 'done') v.status = 'done';
    if (st.op === 'drop') v.status = 'dropped';
    if (st.op === 'pin_top') v.top_rank = v.top_rank || 99;
    if (st.op === 'unpin') v.top_rank = null;
    if (st.op === 'longterm') v.longterm = 1;
    return v;
  }
  const openOnes = () => data.tasks.map(view).filter(t => t.status === 'open');
  const topList = () => openOnes().filter(x => x.top_rank).sort((a, b) => a.top_rank - b.top_rank);
  let topPos = new Map();   // task id -> its place in the Top list, rebuilt on every render
  const isoPlus = (n) => { const d = TODAY(); d.setDate(d.getDate() + n); return d.toISOString().slice(0, 10); };
  const nextFri = () => { const d = TODAY(); const delta = (5 - d.getDay() + 7) % 7 || 7; d.setDate(d.getDate() + delta); return d.toISOString().slice(0, 10); };

  function fmtDue(due) {
    if (!due) return null;
    const dt = new Date(due.length > 10 ? due : due + 'T12:00:00');
    const days = Math.round((startOfDay(dt) - startOfDay(TODAY())) / 86400000);
    const time = due.length > 10 ? ' ' + dt.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' }) : '';
    let label;
    if (days < -1) label = `${-days}d overdue`; else if (days === -1) label = 'yesterday';
    else if (days === 0) label = 'today' + time; else if (days === 1) label = 'tomorrow' + time;
    else if (days < 7) label = dt.toLocaleDateString([], { weekday: 'short' }) + time;
    else label = dt.toLocaleDateString([], { month: 'short', day: 'numeric' });
    return { label, days };
  }
  function startOfDay(d) { const x = new Date(d); x.setHours(0, 0, 0, 0); return x; }
  function fmtWhen(iso) { const d = new Date(iso); return d.toLocaleDateString([], { weekday: 'short' }) + ' ' + d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' }); }
  function daysTo(iso) { return Math.round((startOfDay(new Date(iso + 'T12:00:00')) - startOfDay(TODAY())) / 86400000); }

  // ---------- addresses (stage 1) ----------
  // Today is /, every other tab /<tab>, a task /t/<id>. A tab change is a history entry, so the
  // browser's Back and Forward move between tabs; an old /#<tab> link or /today is rewritten in place.
  function addressOf(tab) { return tab === 'today' ? '/' : '/' + tab; }
  function parseAddress() {
    const p = location.pathname;
    const t = /^\/t\/(\d+)$/.exec(p);
    if (t) return { tab: 'today', task: +t[1], legacy: false };
    const c = /^\/c\/(\d+)$/.exec(p);
    if (c) return { tab: 'today', task: null, card: +c[1], legacy: false };      // a card's page (stage 3 of the assistant): not a tab
    if (p === '/new') return { tab: 'today', task: null, legacy: false, add: true };
    if (p === '/help' || p === '/help/voice') return { tab: 'today', task: null, legacy: false, help: true };      // the voice guide, over the page
    if (p === '/stats/publish') return { tab: 'stats', task: null, legacy: false, publish: true };      // the public work record's preview (stats stage 2)
    if (p === '/') { const h = location.hash.replace('#', ''); return TABS.includes(h) ? { tab: h, task: null, legacy: true } : { tab: 'today', task: null, legacy: false }; }
    const name = p.slice(1);
    return { tab: TABS.includes(name) ? name : 'today', task: null, legacy: false };
  }
  // A task entry carries { page: true, from }: it was put there by the app, so a list address already lies
  // beneath it. A reload or self-update on a phone task page sees the mark and adds nothing under it.
  // `from` is the task page this one was opened from (the trail: the page's back button reads
  // "‹ Task-<from>"); kept in the entry, so it survives a reload.
  function setAddress(path, replace, from = null) {
    if (location.pathname + location.hash === path) return;
    const state = /^\/[tc]\//.test(path) ? { page: true, from } : null;
    if (replace) history.replaceState(state, '', path); else history.pushState(state, '', path);
  }
  function go(tab) { ui.tab = tab; ui.laterOpen = false; ui.page = null; ui.card = null; setAddress(addressOf(tab)); render(); }      // a tab covers a desktop's task page
  // Once after the first load (no event), and on every popstate (with it). On a desktop a task address
  // opens the task's row where a list shows it and leaves that tab's address in place of /t/<id>; a task
  // no list shows (closed, merged, missing) opens as the task page and keeps /t/<id>. On a phone it
  // opens the task page. A task page opened straight at /t/<id> (a reminder) gets / put beneath it, so
  // Back lands on Today instead of leaving the app.
  function applyAddress(ev) {
    const a = parseAddress();
    // The voice guide (/help/voice, /help): an overlay over the tab drawn; opened straight, over Today with / beneath it, so
    // Back and Close land on Today. Back from it closes it and leaves the page beneath as it was.
    if (a.help) {
      if (!ev && !(history.state && history.state.guide)) { setAddress('/', true); history.pushState({ guide: true }, '', '/help/voice'); }
      voiceGuideOpen(false); return;
    }
    if (vguide.open) voiceGuideClose(true);
    // The public work record's preview (stats stage 2: the reminder's push, Settings → Stats): the Stats tab drawn as the preview; opened
    // straight, with /stats beneath it, so Back lands on the Stats tab. Back from it (to /stats) draws the tab again: renderStats lets
    // stv.publish go once the address is not /stats/publish.
    if (a.publish) {
      if (!ev && !(history.state && history.state.pub)) { setAddress('/stats', true); history.pushState({ pub: true }, '', '/stats/publish'); }
      ui.card = null; ui.tab = 'stats'; ui.laterOpen = false; stv.publish = true;
      if (ui.page !== null) { closeTask(); return; }
      render(); return;
    }
    if (a.card != null) {      // a card's page on either device, with / beneath it when opened straight at /c/<id>
      if (!ev && !(history.state && history.state.page)) { setAddress('/', true); setAddress('/c/' + a.card); }
      openCard(a.card, false); return;
    }
    if (ui.card !== null) { ui.card = null; if (a.task === null && !a.add) { ui.tab = a.tab; setAddress(addressOf(a.tab), true); render(); window.scrollTo(0, ui.pageScroll); return; } }      // Back from a card's page
    if (a.task !== null && PHONE()) {
      if (!ev && !(history.state && history.state.page)) { setAddress('/', true); setAddress('/t/' + a.task); }
      openTask(a.task, false); return;
    }
    if (a.task !== null) {
      if (jumpTo(a.task, true, true) === 'row') setAddress(addressOf(ui.tab), true);
      else if (!ev && !(history.state && history.state.page)) { setAddress('/', true); setAddress('/t/' + a.task); }      // as on a phone: Back lands on Today
      return;
    }
    // /new (the long-press "New task"): Today with New task open. / REPLACES /new, so a reload opens Today plainly
    // and Back leaves the app as from /. Signed out, this never runs and /new stays for the reload after Sign in again.
    if (a.add) { ui.tab = 'today'; ui.laterOpen = false; ui.page = null; setAddress('/', true); render(); openNew(); return; }
    ui.tab = a.tab; ui.laterOpen = false;
    setAddress(addressOf(a.tab), true);      // a legacy /#<tab> or /today becomes the tab's path; otherwise nothing
    if (ui.page !== null) { closeTask(); return; }      // Back from the task page
    render();
  }

  // ---------- the voice guide (stage 5 of the assistant, Task 7) ----------
  // What can I say?: the server's how-to and command reference (GET /api/voice/guide) drawn over the page in #voice-guide,
  // outside #panel and the voice's bar, so a live voice session goes on while it is read (Ruling 7). Nothing here names the
  // voice's controller: the mode comes in the server's answer. The markup is pure: handed its data and its words, every
  // string through esc() (a project's name and a source's label are the owner's config text).
  function voiceGuideHtml(g, words, on) {
    const w = words || {}, list = v => Array.isArray(v) ? v : [];
    const top = `<div class="vgback" data-vg="close"></div><div class="vgbox" role="dialog" aria-modal="true" aria-labelledby="vg-title"><div class="vghead"><h2 id="vg-title">${esc(w.title)}</h2><button class="btn vgclose" data-vg="close">${esc(w.close)}</button></div>`;
    const head = top + '<div class="vgbody">', tail = '</div></div>';
    if (g === false) return head + `<p class="vgnote" role="status">${esc(w.failed)}</p>` + tail;
    if (!g || typeof g !== 'object') return head + `<p class="vgnote" role="status">${esc(w.loading)}</p>` + tail;
    // The menu (2026-11-26) under Close, outside the scrolling body: the how-to, then each group; a group whose every command is
    // switched off is lesser.
    const shown = list(g.groups).filter(gr => gr && typeof gr === 'object'), gk = gr => 'g-' + (gr.key == null ? '' : String(gr.key));
    const nav = secNavHtml([{ key: 'howto', name: w.howto }].concat(shown.map(gr => ({ key: gk(gr), name: gr.title,
      off: list(gr.entries).length > 0 && list(gr.entries).every(e => e && e.off) }))), on, w.sections, 'vgnav');
    const howto = list(g.howto).map(h => `<div class="vghow"><h4>${esc(h && h.title)}</h4><ol>${list(h && h.steps).map(x => `<li>${esc(x)}</li>`).join('')}</ol></div>`).join('');
    const row = e => {
      const off = e && e.off, model = e && e.via === 'model';
      return `<tr class="${off ? 'off' : ''}"><td class="vgsay">“${esc(e && e.say)}”</td><td><span class="vgdoes">${esc(e && e.does)}</span> <span class="vgvia${model ? ' model' : ''}">${esc(model ? w.model : w.fast)}</span>${off ? `<div class="vgoff"><b>${esc(w.off)}.</b> ${esc(off)}</div>` : ''}</td></tr>`;
    };
    const groups = shown.map(gr => `<section class="vggroup" data-vg-group="${esc(gr.key)}" data-setsec="${esc(gk(gr))}"><h3>${esc(gr.title)}</h3><p class="hint">${esc(gr.when)}</p>`
      + `<table class="vgtab"><thead><tr><th>${esc(w.say)}</th><th>${esc(w.does)}</th></tr></thead><tbody>${list(gr.entries).map(row).join('')}</tbody></table></section>`).join('');
    return top + nav + '<div class="vgbody">' + `<section class="vghowto" data-setsec="howto"><h3>${esc(w.howto)}</h3>${howto}</section>${groups}<p class="hint vgcosts">${esc(g.costs)}</p>` + tail;
  }
  // The guide drawn, or emptied and hidden; the page under it is never redrawn by it.
  function voiceGuideDraw() {
    const el = document.getElementById('voice-guide'); if (!el) return;
    el.hidden = !vguide.open;
    el.innerHTML = vguide.open ? voiceGuideHtml(vguide.failed ? false : vguide.data, GUIDE_WORD, vguide.on) : '';
    if (document.body && document.body.classList) document.body.classList.toggle('vguide-on', vguide.open);
    voiceGuideNavLook(true);
  }
  // Open: one GET per open (an answer to an older open is dropped), /help/voice while open (`push`: a tap; the address
  // already is it when Back, Forward or a straight load opened it). It never unloads or redraws the page under it.
  function voiceGuideOpen(push) {
    if (push && location.pathname !== '/help/voice') history.pushState({ guide: true }, '', '/help/voice');
    const n = ++vguide.req;
    vguide.open = true; vguide.data = null; vguide.failed = false; vguide.on = []; vguide.first = null;
    voiceGuideDraw();
    const b = document.querySelector ? document.querySelector('#voice-guide .vgclose') : null; if (b && b.focus) b.focus();
    return api('/api/voice/guide').then(g => { if (n === vguide.req && vguide.open) { vguide.data = g; voiceGuideDraw(); } },
      () => { if (n === vguide.req && vguide.open) { vguide.failed = true; voiceGuideDraw(); } });
  }
  // Close (Close, Esc, a tap outside: back off /help/voice; `fromHistory`: the browser's Back already left it).
  function voiceGuideClose(fromHistory) {
    if (!vguide.open) return;
    vguide.open = false; vguide.req++; vguide.data = null; vguide.failed = false;
    voiceGuideDraw();
    if (!fromHistory && /^\/help(\/voice)?$/.test(location.pathname)) history.back();
  }
  // The header's control, shown only with Review aloud or the assistant switched on, read from the settings the page holds
  // (loaded once after the first load: no request of its own).
  function voiceGuideShown(st) {
    const e = st && st.effective;
    return !!(e && (e['review.aloud.enabled'] === true || e['assistant.enabled'] === true));
  }
  function voiceGuideControl() {
    const a = document.getElementById('voice-help'); if (a) a.hidden = !voiceGuideShown(settings);
  }
  // Settings → Review, beside the field checklists: the same guide, by its address.
  function voiceGuideLinkHtml(words) {
    const w = words || {};
    return `<div class="field"><label>${esc(w.settings)}<span class="sub">${esc(w.settingsSub)}</span></label><div><a id="voice-guide-link" href="/help/voice" data-vguide>${esc(w.open)}</a></div></div>`;
  }
  // A tap on a link to the guide opens it over the page (a modified click is the browser's); Close and the backdrop close it.
  function voiceGuideClick(e) {
    const t = e && e.target;
    const a = t && t.closest ? t.closest('a[data-vguide]') : null;
    if (a) { if (e.button || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return; e.preventDefault(); voiceGuideOpen(true); return; }
    if (t && t.closest && t.closest('#voice-guide [data-vg="close"]')) { e.preventDefault(); voiceGuideClose(false); }
  }
  // At the window, before the document's own capture listeners: a press on the guide or on a link to it is the guide's
  // alone (no press on a page control, so a reading voice goes on); while it is open Esc closes it and no other key a person
  // types reaches the page under it (a box keeps its keys; a key the page itself dispatches, an earbud's, is not stopped).
  function voiceGuideCapture(e) {
    const t = e && e.target;
    if (e.type === 'keydown') {
      if (!vguide.open || !e.isTrusted) return;
      if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); voiceGuideClose(false); return; }
      if (t && t.closest && t.closest('input, select, textarea, [contenteditable]')) return;
      e.stopPropagation(); return;
    }
    if (t && t.closest && (t.closest('#voice-guide') || t.closest('a[data-vguide]'))) e.stopPropagation();
  }
  // The voice guide's menu: the groups on the screen inside the guide's scrolling body marked (`force`: after a draw, the first
  // of them brought into the menu's view however it stood). Nothing when the guide is shut.
  function voiceGuideNavLook(force) {
    const el = document.getElementById('voice-guide');
    if (!vguide.open || !el || typeof el.querySelector !== 'function') return;
    const nav = el.querySelector('.secnav'), box = el.querySelector('.vgbody'); if (!nav || !box) return;
    const r = box.getBoundingClientRect();
    secNavApply(nav, box, r.top, r.bottom, vguide, force);
  }

  // ---------- section menus (2026-11-26, the navigation round) ----------
  // One small component for Settings and the voice guide: a row of the sections' names that stays in view, every section on
  // the screen marked (aria-current), a tap scrolling that section's heading to just under the sticky rows with focus on it.
  // The markup is pure (handed its items and words, every word through esc); one window scroll listener, one on the guide and
  // one click listener, registered once at load, look in one animation frame; nothing is observed but the voice bar's height.
  function secNavHtml(items, on, label, cls) {
    const list = Array.isArray(items) ? items.filter(x => x && typeof x === 'object' && x.key != null) : [];
    const here = new Set(Array.isArray(on) ? on.map(String) : []);
    return `<nav class="secnav${cls ? ' ' + esc(cls) : ''}" aria-label="${esc(label)}">` + list.map(x => `<button type="button" class="secb${x.sub ? ' sub' : ''}${x.off ? ' off' : ''}" data-secnav="${esc(x.key)}"${here.has(String(x.key)) ? ' aria-current="true"' : ''}>${esc(x.name)}</button>`).join('') + '</nav>';
  }
  // The sections on the screen, pure: each box [top, bottom] that shows more than 8 px inside the band [top, bottom] (the
  // screen under the sticky rows, or the guide's body), in the order given.
  function secOnScreen(rects, top, bottom) {
    return (Array.isArray(rects) ? rects : []).filter(r => r && Math.min(r.bottom, bottom) - Math.max(r.top, top) > 8).map(r => r.key);
  }
  // Where to scroll to, pure: the heading `gap` px under what covers the top (`under`: the sticky rows' bottom), never above 0.
  function secTarget(now, headTop, under, gap) {
    return Math.max(0, Math.round(now + headTop - under - gap));
  }
  // How far to scroll the menu sideways so a name is in view, pure: 0 when it is, else its left edge `pad` px in.
  function secNavDelta(navLeft, navRight, left, right, pad) {
    return left < navLeft || right > navRight ? Math.round(left - navLeft - pad) : 0;
  }
  // Settings in its sections, pure: what renderSettings returns (never its statements: it is the frozen controller's glue),
  // its Voice fields (SETTINGS_VOICE) taken out from under Review into a section of their own after it, each <h3> a section and
  // each h4.setsub a sub-section of it (both as <section data-setsec> with the heading's id), the menu before them, the whole
  // in one wrapper. A heading the table does not know is a section of its own, named by its words; anything but Settings' own
  // markup (the loading line, a page already sectioned) comes back as it is.
  function settingsSectioned(html, secs, words, on, voiceKeys) {
    const open = '<div class="settings">', s = String(html == null ? '' : html), close = s.lastIndexOf('</div>');
    if (!s.startsWith(open) || close < 0) return s;
    let inner = s.slice(open.length, close);
    const table = Array.isArray(secs) ? secs : [], voice = table.find(x => x[0] === 'voice');
    const field = k => `<div class="field"><label for="s-${k}">`;
    const vs = Array.isArray(voiceKeys) ? inner.indexOf(field(voiceKeys[0])) : -1, ls = vs >= 0 ? inner.indexOf(field(voiceKeys[1]), vs) : -1;
    const ns = ls > vs ? inner.indexOf('<h3>', ls) : -1;
    if (voice && vs >= 0 && ns > ls) inner = inner.slice(0, vs) + inner.slice(ls, ns) + `<h3>${esc(voice[2])}</h3>` + inner.slice(vs, ls) + inner.slice(ns);
    const re = /<h3>([^<]*)<\/h3>|<h4 class="setsub">([^<]*)<\/h4>/g, marks = [];
    for (let m = re.exec(inner); m; m = re.exec(inner)) marks.push({ at: m.index, end: re.lastIndex, text: m[1] != null ? m[1] : m[2], sub: m[1] == null });
    if (!marks.length) return s;
    const known = new Map(table.map(x => [esc(x[2]), x])), used = new Set(), items = [];
    const plain = t => t.replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&amp;/g, '&');
    let out = '', inSec = false, inSub = false, more = 0;
    marks.forEach((mk, i) => {
      const k = known.get(mk.text), sub = mk.sub && inSec;
      let key = k && !used.has(k[0]) ? k[0] : 'more-' + (++more);
      while (used.has(key)) key = 'more-' + (++more);
      used.add(key);
      if (inSub) out += '</section>';
      if (!sub && inSec) out += '</section>';
      const id = esc('set-' + key);
      out += sub ? `<section class="setsec setsub" data-setsec="${esc(key)}" aria-labelledby="${id}"><h4 class="setsub" id="${id}">${mk.text}</h4>`
        : `<section class="setsec" data-setsec="${esc(key)}" aria-labelledby="${id}"><h3 id="${id}">${mk.text}</h3>`;
      inSub = sub; inSec = true;
      out += inner.slice(mk.end, i + 1 < marks.length ? marks[i + 1].at : inner.length);
      items.push({ key, name: k ? k[1] : plain(mk.text), sub });
    });
    out += (inSub ? '</section>' : '') + '</section>';
    return `<div class="setpage">${secNavHtml(items, on, (words || {}).settings, 'setnav')}${open}${inner.slice(0, marks[0].at)}${out}</div></div>`;
  }
  // Settings as the tab draws it: renderSettings, in its sections, the menu marked as it was before this draw.
  function settingsPage() {
    return settingsSectioned(renderSettings(), SETTINGS_SECS, SECNAV_WORD, setNav.on, SETTINGS_VOICE);
  }
  // The marks on a menu: each section's box read, the ones inside the band marked, kept in `st` for the next draw; when the
  // first of them changed (or `force`, after a draw), the menu scrolled sideways to show it. Only attributes and the menu's own
  // sideways scroll change: the panel is never redrawn, focus never moved.
  function secNavApply(nav, scope, top, bottom, st, force) {
    const rects = [...scope.querySelectorAll('[data-setsec]')].map(x => { const r = x.getBoundingClientRect(); return { key: x.dataset.setsec, top: r.top, bottom: r.bottom }; });
    const on = secOnScreen(rects, top, bottom), btns = [...nav.querySelectorAll('[data-secnav]')];
    st.on = on;
    btns.forEach(b => { if (on.includes(b.dataset.secnav)) b.setAttribute('aria-current', 'true'); else b.removeAttribute('aria-current'); });
    const first = on.length ? on[0] : null;
    if (!force && first === st.first) return;
    st.first = first;
    const b = first === null ? null : btns.find(x => x.dataset.secnav === first);
    if (!b) return;
    const n = nav.getBoundingClientRect(), r = b.getBoundingClientRect(), d = secNavDelta(n.left, n.right, r.left, r.right, 16);
    if (d) nav.scrollLeft += d;
  }
  // Settings' menu marked: the band is the screen under the menu's bottom (the sticky rows: the tab row, the voice's bar, the
  // menu). Off Settings, or with a task page over it, nothing is held for it.
  function settingsNavLook(force) {
    const p = document.getElementById('panel'), nav = p && p.querySelector('.secnav');
    if (!nav) { setNav.on = []; setNav.first = null; return; }
    secNavApply(nav, p, nav.getBoundingClientRect().bottom, window.innerHeight, setNav, force);
  }
  // A scroll or a resize: both menus looked at once, in the next frame (one frame asked at a time).
  function secNavSoon() {
    if (setNav.frame) return;
    setNav.frame = requestAnimationFrame(() => { setNav.frame = 0; settingsNavLook(false); voiceGuideNavLook(false); });
  }
  // A tap on a name: its section's heading scrolled to just under the sticky rows (in the guide, to the top of its body), with
  // focus moved to it for a keyboard and a screen reader; no address changes.
  function secNavClick(e) {
    const t = e && e.target, b = t && t.closest ? t.closest('[data-secnav]') : null; if (!b) return;
    const guide = b.closest('#voice-guide'), scope = guide ? guide.querySelector('.vgbody') : document.getElementById('panel');
    if (!scope) return;
    const sec = [...scope.querySelectorAll('[data-setsec]')].find(x => x.dataset.setsec === b.dataset.secnav);
    const head = sec && sec.querySelector(':scope > h3, :scope > h4'); if (!head) return;
    e.preventDefault();
    const how = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth';
    if (guide) scope.scrollTo({ top: secTarget(scope.scrollTop, head.getBoundingClientRect().top, scope.getBoundingClientRect().top, 8), behavior: how });
    else {
      const nav = b.closest('.secnav'), under = (parseFloat(getComputedStyle(nav).top) || 0) + nav.offsetHeight;
      window.scrollTo({ top: secTarget(window.scrollY, head.getBoundingClientRect().top, under, 8), behavior: how });
    }
    if (!head.hasAttribute('tabindex')) head.setAttribute('tabindex', '-1');
    head.focus({ preventScroll: true });
  }
  // The voice bar's height for the menu's sticky top (--aloud-h: 0 while it is hidden), read whenever the bar changes size.
  function secNavBars() {
    const a = document.getElementById('aloud');
    document.documentElement.style.setProperty('--aloud-h', (a ? a.offsetHeight : 0) + 'px');
    secNavSoon();
  }

  // ---------- notifications (stage 2) ----------
  // The service worker (/sw.js) only shows notifications and follows a tap on one; it never serves the app.
  let workerError = null;      // why registering the worker failed, when it did (a string)
  function registerWorker() {
    if (!('serviceWorker' in navigator)) return Promise.resolve(null);
    return navigator.serviceWorker.register('/sw.js', { scope: '/', updateViaCache: 'none' })
      .catch(e => { workerError = String((e && e.message) || e); return null; });
  }
  // A tap on a notification while the app is open: the worker posts the address and this window follows
  // it as Back and Forward do (a phone opens the task page, a desktop the task's row, /review the tab, /c/<id> the card's page,
  // /stats/publish the public work record's preview: the one widening, stats stage 2).
  function followPath(path) {
    if (!/^\/(t\/\d+|c\/\d+|stats\/publish|[a-z]+)?$/.test(path)) return;
    setAddress(path); applyAddress({ type: 'worker' });
  }
  if ('serviceWorker' in navigator) navigator.serviceWorker.addEventListener('message', e => { if (e.data && e.data.type === 'open' && typeof e.data.path === 'string') followPath(e.data.path); });

  // Settings → Notifications: this device's subscription and the devices Factotum sends to.
  let pushInfo = null;      // the GET /api/push answer: the public key (or why there is none), the provider, the devices
  let pushDev = { sub: null, busy: false, reason: '', ours: false };   // this browser's PushSubscription, a call in flight, a refusal from the last attempt (ours: Factotum's own, not the push service's)
  let pushLoading = null;   // the loadPush() in flight, so a render during it does not start another
  const isIOS = () => /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
  const installed = () => window.matchMedia('(display-mode: standalone)').matches || navigator.standalone === true;
  // An iPhone shows notifications only from the app added to the Home Screen.
  function pushSupport() {
    if (isIOS() && !installed()) return 'install';
    if (!('serviceWorker' in navigator) || !('PushManager' in window) || !('Notification' in window)) return 'unsupported';
    return 'ok';
  }
  // The name the devices table shows for this browser ("Chrome on Windows").
  function deviceLabel() {
    const ua = navigator.userAgent;
    if (/iPhone|iPod/.test(ua)) return 'iPhone';
    if (/iPad/.test(ua) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1)) return 'iPad';
    const browser = /Edg\//.test(ua) ? 'Edge' : /Firefox\//.test(ua) ? 'Firefox' : /Chrome\//.test(ua) ? 'Chrome' : /Safari\//.test(ua) ? 'Safari' : '';
    const os = /Android/.test(ua) ? 'Android' : /Windows/.test(ua) ? 'Windows' : /CrOS/.test(ua) ? 'ChromeOS' : /Mac OS X|Macintosh/.test(ua) ? 'Mac' : /Linux/.test(ua) ? 'Linux' : '';
    return browser && os ? `${browser} on ${os}` : 'This browser';
  }
  function b64uBytes(s) {
    const t = String(s || '').replace(/-/g, '+').replace(/_/g, '/');
    return Uint8Array.from(atob(t + '==='.slice((t.length + 3) % 4)), c => c.charCodeAt(0));
  }
  // A subscription made with another server key (the key file was made again) can never be sent to.
  function sameKey(sub, publicKey) {
    const k = sub && sub.options && sub.options.applicationServerKey;
    if (!k || !publicKey) return false;
    const a = new Uint8Array(k), b = b64uBytes(publicKey);
    return a.length === b.length && a.every((x, i) => x === b[i]);
  }
  // Never rejects: start-up chains it after the lists, and a failure there must not replace the panel.
  function loadPush() {
    if (pushLoading) return pushLoading;
    pushLoading = (async () => {
      try { pushInfo = await api('/api/push'); }
      catch (e) {
        if (e && e.message === 'signed out') return;
        pushInfo = { public_key: null, error: `the page could not ask it (${(e && e.message) || e})`, provider: null, devices: [] };
      }
      try {
        // Only with a registration: serviceWorker.ready would otherwise wait forever.
        if (pushSupport() === 'ok' && await navigator.serviceWorker.getRegistration('/'))
          pushDev.sub = await (await navigator.serviceWorker.ready).pushManager.getSubscription();
      } catch (_) { pushDev.sub = null; }
    })().finally(() => {
      pushLoading = null;
      renderRemind();
      // Signed out leaves pushInfo null; rendering Settings then would only ask again, and again.
      if (pushInfo !== null && ui.tab === 'settings' && ui.page === null) render();
    });
    return pushLoading;
  }
  const thisRow = () => (pushInfo && pushDev.sub && (pushInfo.devices || []).find(d => d.endpoint === pushDev.sub.endpoint)) || null;
  const failedLast = d => !!(d && d.last_failure_at && (!d.last_success_at || d.last_failure_at > d.last_success_at));
  function pushView() {
    const row = thisRow(), v = (state, reason) => ({ state, reason: reason || '', row });
    if (pushDev.busy) return v('working');
    const sup = pushSupport(); if (sup !== 'ok') return v(sup);
    if (!pushInfo) return v('loading');
    if (pushInfo.error) return v('server', pushInfo.error);
    if (Notification.permission === 'denied') return v('denied');
    if (pushDev.reason) return v(pushDev.ours ? 'notsent' : 'refused', pushDev.reason);
    if (failedLast(row)) return v(row.factotum_refused ? 'notsent' : 'refused', row.last_error);
    if (!pushDev.sub || !sameKey(pushDev.sub, pushInfo.public_key) || !row) return v('off');
    return v('on');
  }
  // The review nudge has somewhere to go: ntfy can send, or the app has a device to send to.
  function reviewPushOn() {
    const e = settings && settings.effective; if (!e) return false;
    const p = ['app', 'both'].includes(e['notify.provider']) ? e['notify.provider'] : 'ntfy';
    const ntfy = p !== 'app' && e['notify.ntfy.enabled'] && e['notify.ntfy.topic'];
    const app = p !== 'ntfy' && pushInfo && (pushInfo.devices || []).length > 0;
    return !!(ntfy || app);
  }
  function renderRemind() {
    const eff = settings && settings.effective;
    document.getElementById('remind').innerHTML = eff && eff['notify.review_time'] && reviewPushOn()
      ? `<span>Review at</span><span class="pill">${esc(eff['notify.review_time'])}</span>` : '';
  }
  function pushDeviceHtml() {
    const { state, reason } = pushView();
    const on = (label, dis) => `<button class="btn primary" id="push-on" ${dis ? 'disabled' : ''}>${label}</button>`;
    const p = settings && settings.effective ? settings.effective['notify.provider'] : 'ntfy';
    const control = {
      loading: 'Checking this device…',
      unsupported: '<b>This browser cannot show notifications from Factotum.</b> Use Chrome, Edge or Firefox on a computer or an Android phone, or the installed app on an iPhone.',
      install: '<b>On an iPhone, notifications work only in the installed app.</b> In Safari tap Share, then Add to Home Screen, and open Factotum from the Home Screen.',
      denied: '<b>This device does not allow notifications from Factotum.</b> Allow them in the browser\'s site settings (on an iPhone: Settings › Notifications › Factotum), then come back here.',
      server: `<b>Factotum cannot send notifications right now:</b> ${esc(reason)}`,
      off: `<div class="acts">${on('Turn on notifications on this device')}</div><p class="hint">Reminders and the evening review nudge will appear here and open the task they are about.</p>`,
      working: `<div class="acts">${on('Turning on…', true)}</div>`,
      on: `<b>Notifications are on for this device.</b><div class="acts"><button class="btn" id="push-test">Send a test</button><button class="btn" id="push-off">Turn off</button></div>`
        + (['app', 'both'].includes(p) ? '' : '<p class="hint">Reminders go to ntfy only at the moment. Choose The app or Both in "Send reminders to" to get them here.</p>'),
      refused: `<b>The push service refused:</b> ${esc(reason)}<div class="acts">${on('Try again')}${pushDev.sub ? '<button class="btn" id="push-off">Turn off</button>' : ''}</div>`,
      notsent: `<b>Factotum does not send to that address:</b> ${esc(String(reason).replace(/^not sent: /, ''))}<div class="acts">${on('Try again')}${pushDev.sub ? '<button class="btn" id="push-off">Turn off</button>' : ''}</div>`,
    }[state];
    return `<div class="field" id="push-device" data-state="${state}"><label>This device</label><div class="push-ctl">${control}</div></div>`;
  }
  const fmtStamp = iso => { if (!iso) return '—'; const d = new Date(iso); return d.toLocaleDateString('en-US', { month: 'short', day: 'numeric' }) + ' ' + d.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' }); };
  function pushDevicesHtml() {
    const list = (pushInfo && pushInfo.devices) || [];
    if (!list.length) return '<p class="hint">No device has notifications on yet.</p>';
    const mine = pushDev.sub ? pushDev.sub.endpoint : null;
    // data-l names a cell when a phone stacks each device into a block (app.css); a failure cell with none stays out there
    return `<div class="tablewrap"><table class="devices"><tr class="hd"><td class="code">device</td><td class="code">added</td><td class="code">last sent</td><td class="code">last failure</td><td></td></tr>${list.map(d => `<tr>
      <td>${esc(d.label)}${d.endpoint === mine ? ' (this device)' : ''}</td><td data-l="added">${esc((d.created_at || '').slice(0, 10))}</td><td data-l="last sent">${esc(fmtStamp(d.last_success_at))}</td>
      <td data-l="last failure" ${failedLast(d) ? '' : 'class="nofail"'}>${failedLast(d) ? esc(d.last_error || '') : '—'}</td><td>${d.endpoint === mine ? '' : `<button class="btn small" data-push-remove="${d.id}">Remove</button>`}</td></tr>`).join('')}</table></div>`;
  }
  // The permission is asked first, before any await: iOS asks only from inside the tap.
  async function pushOn() {
    const asked = Notification.permission === 'granted' ? Promise.resolve('granted') : Notification.requestPermission();
    pushDev.busy = true; pushDev.reason = ''; pushDev.ours = false; render();
    try {
      const perm = await asked;
      if (perm === 'denied') return;      // the render below shows the denied state
      if (perm !== 'granted') { toast('Notifications were not allowed'); return; }
      if (!(await navigator.serviceWorker.getRegistration('/')) && !(await registerWorker())) { pushDev.reason = workerError || 'the notification helper did not start'; return; }
      const reg = await navigator.serviceWorker.ready;
      let sub = await reg.pushManager.getSubscription();
      if (sub && !sameKey(sub, pushInfo.public_key)) { try { await sub.unsubscribe(); } catch (_) {} }
      try { sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: b64uBytes(pushInfo.public_key) }); }
      catch (e) { pushDev.reason = (e && (e.message || e.name)) || String(e); return; }
      pushDev.sub = sub;
      try { pushInfo = await api('/api/push/subscribe', { method: 'POST', body: JSON.stringify(Object.assign(sub.toJSON(), { label: deviceLabel(), origin: location.origin })) }); }
      catch (e) { if (e.message !== 'signed out') { pushDev.ours = !!e.factotumRefused; pushDev.reason = (e.factotumRefused ? '' : 'Factotum did not take the subscription: ') + (e.detail || e.message); } return; }
      toast('Notifications are on for this device');
    } catch (e) {
      pushDev.reason = (e && (e.message || e.name)) || String(e);
    } finally {
      pushDev.busy = false; render();
    }
  }
  async function pushTest() {
    if (!pushDev.sub) return;
    try {
      const out = await api('/api/push/test', { method: 'POST', body: JSON.stringify({ endpoint: pushDev.sub.endpoint }) });
      if (out.ok) toast('Test sent · it should appear in a few seconds');
      else if (out.removed) { pushDev.reason = 'it no longer knows this device. Turn notifications on again.'; pushDev.ours = false; }
      else { pushDev.reason = out.error || 'no reason given'; pushDev.ours = !!out.factotum_refused; }
    } catch (e) { if (e.message !== 'signed out') toast('Test not sent: ' + e.message); }
    await loadPush();
  }
  async function pushOff() {
    const sub = pushDev.sub; if (!sub) return;
    try { pushInfo = await api('/api/push/unsubscribe', { method: 'POST', body: JSON.stringify({ endpoint: sub.endpoint }) }); }
    catch (e) { if (e.message !== 'signed out') toast('Not turned off: ' + e.message); return; }
    try { await sub.unsubscribe(); } catch (_) {}
    pushDev.sub = null; pushDev.reason = ''; pushDev.ours = false;
    toast('Notifications are off for this device'); render();
  }
  async function pushRemove(id) {
    try { pushInfo = await api('/api/push/unsubscribe', { method: 'POST', body: JSON.stringify({ id }) }); }
    catch (e) { if (e.message !== 'signed out') toast('Not removed: ' + e.message); return; }
    toast('Device removed'); render();
  }

  // ---------- app extras (stage 8) ----------
  // The number beside Review and on the installed app's icon. Before Review is loaded it is the server's
  // count (GET /api/review/count, read in load()); while a pass is drawn, its View's counts.left (the same
  // number: review_queue.undecided_count, which leaves out what the tray already decides). The icon always gets what the tab shows.
  let reviewCount = null;
  let badgeShown;            // what the icon was last given (undefined: nothing yet), so a redraw calls nothing
  // null: not known yet (no Review page and no count has arrived), and the icon is then left as it is.
  function reviewShown() {
    if (rp.view) reviewCount = rp.view.counts.left;      // kept for when the view is let go (Finish for now, an Apply that ended it)
    return rp.view ? rp.view.counts.left : reviewCount === null ? null : (reviewCount || 0);
  }
  // Off (notify.app.badge), signed out, or 0: cleared. Before Settings has loaded, or while the count is not known: nothing.
  function syncBadge() {
    const out = !document.getElementById('signedout').hidden;
    const n = out ? 0 : !settings ? null : !settings.effective['notify.app.badge'] ? 0 : reviewShown();
    if (n === null || n === badgeShown) return;
    badgeShown = n;
    try {
      const p = n > 0 ? (typeof navigator.setAppBadge === 'function' ? navigator.setAppBadge(n) : null)
                      : (typeof navigator.clearAppBadge === 'function' ? navigator.clearAppBadge() : null);
      if (p && typeof p.catch === 'function') p.catch(() => {});
    } catch (_) {}
  }

  async function loadCount() {
    const excl = [...staged.keys()].filter(k => typeof k === 'number').join(',');      // what the tray decides (the count leaves it out; older pages sent it the same way)
    try { reviewCount = (await api('/api/review/count' + (excl ? '?exclude=' + excl : ''))).count; } catch (_) {}      // a failure keeps the last count; a sign-out shows its own screen
  }
  // The number beside Review and on the icon, without a redraw (render() and a return while something is typed).
  function showCount() { const rv = reviewShown(); document.getElementById('n-review').textContent = rv || ''; syncBadge(); }

  // ---------- loading ----------
  let pending = [];           // batches a skill staged (/api/proposals): Apply or Dismiss, above every tab
  async function load() {
    const was = sumBusy();
    await loadTasks();
    find.cache.clear(); if (find.done) find.done.clear(); find.found = null;      // a search answered before this load may be out of date
    srch.stale = true;      // the Search tab asks again when it is next drawn
    stv.at = 0;      // so does the Stats tab (stage 1s): an Apply or an Undo may have changed what it counts
    detailGen++; detailCache.forEach(d => { d.stale = true; });      // an opened task keeps what it shows until its new answer arrives
    try { pending = (await api('/api/proposals')).proposals; } catch (_) { pending = []; }
    try { summary = await api('/api/summary'); } catch (_) { summary = null; }
    if (!tray.booted) await trayBoot(); else if (tray.carryFailed) await carryOldTray({ quiet: true });      // the tray on the server; an old tray not handed over yet is tried again
    await loadCount();
    cardsReload();      // the holding place's cards, with the assistant on
    document.getElementById('today-label').textContent = '· ' + TODAY().toLocaleDateString([], { weekday: 'short', month: 'short', day: 'numeric' });
    render();        // what is being typed survives it (the drafts)
    watchSummary();
    if (was && !sumBusy()) refreshEnded();      // this load, not the poll, saw the refresh finish
  }
  function refreshEnded() {
    const last = ((summary || {}).refresh || {}).last || {};
    logData = null; if (ui.tab !== 'review') reviewStale();      // a review in progress keeps what it draws
    toast(last.ok ? 'Refreshed · ' + (last.line || '') : 'Refresh failed · ' + (last.line || ''));
  }
  // Something is being typed: a draft or a Review note, an open reminder or due-date form (their values
  // live only in the DOM), a chat turn running, or focus in a box of the panel (Settings, among others).
  // Focus in an empty draft-backed box does not count: its text lives in `draft` and render() puts the
  // focus and caret back, so a reload of the lists loses nothing (a box left focused and empty would
  // otherwise keep the lists stale on every return). render() uses the same list, through isDraftBox.
  const DRAFT_BOXES = ['cmd', 'rv-ask', 'chat-pick', 'rv-note', 'today-ask', 'task-ask', 'new-line', 'find-q', 'pick-link', 'pick-merge', 'pick-sheet', 'new-name', 'search-q', 'search-ask', 'stats-ask', 'sg-ask', 'pick-sglink', 'aloud-type', 'hof-path', 'hof-branch', 'hof-budget', 'hof-hours', 'hof-projects', 'hof-allow', 'hof-model', 'pk-label', 'tg-name', 'tg-desc'];
  // A box that can be closed with its text kept (the New task line, the phone sheet, an opened task's conversation,
  // Find) counts only while it is drawn: text kept out of sight must not keep the lists stale on every return.
  const drawn = id => !!document.getElementById(id);
  // A Review note is held per item (ui.rvNotes, by item key) and counts as typed only while its own item is in front with
  // the box drawn (review 2026-11-20): a note left behind with Next kept the page from following and from reloading, and the
  // next decision on another item cleared it.
  const rvNoteNow = () => { const k = rp.view && rp.view.cursor_key; return k && drawn('rv-note') ? ui.rvNotes[k] || '' : ''; };
  function typingNow() {
    // The read-out review's typed answer counts only while its row is shown: a session alone never makes this true.
    const shown = [drawn('new-line') ? draft.newLine : '', drawn('new-name') ? draft.newName : '', drawn('task-ask') ? draft.askTask : '', drawn('stats-ask') ? draft.askStats : '', ui.findOpen ? draft.findQ : '', aloudTypedOpen() ? draft.aloudType : ''];
    // The Search box's words are the search, not something half typed: they never count. Its question does, and a card's.
    if ([draft.cmd, draft.ask, draft.pick, draft.outcome, draft.askToday, draft.askSearch, draft.askSg, ...shown, ...Object.values(draft.picks), rvNoteNow()].some(s => (s || '').trim())) return true;
    if (Object.keys(draft.edit).some(id => edTyped(+id))) return true;      // an editor field typed in and not staged yet
    if (Object.values(draft.step).some(s => (s || '').trim())) return true;      // an Add a step line
    if (ui.remOpen !== null || ui.dueOpen !== null || chat.busy) return true;
    const a = document.activeElement;
    return !!(a && a.matches('input, textarea, select') && a.closest('#panel') && !isDraftBox(a.id));
  }
  // The app came back to the front. A newer build on the server reloads the page, or only says
  // "Update ready" while something is typed or a staged change has not reached the server yet; otherwise
  // the lists are reloaded, unless something is typed, when only the summary is polled so the box being
  // typed in is not redrawn. The tray is read again either way (another device may have staged or applied),
  // and a change that did not arrive is sent again.
  function onReturn() {
    if (document.hidden || !document.getElementById('signedout').hidden) return;
    if (newBuild) {
      if (typingNow() || trayUnsent() || aloudOn()) document.getElementById('update').hidden = false;
      else location.reload();
      return;
    }
    if (tray.booted) { syncTray(); trayPoll(); }      // before that, load() starts the tray from its cache (review 2026-11-19)
    // Off Review, a Review page loaded earlier is let go, so the number beside Review and on the icon is the
    // server's fresh count again (as at Refresh's end); a Review session in progress keeps its page. The icon is
    // set again even when the number did not change: a push may have put another number there in the meantime.
    // Before the typing check: with something typed only the count is asked for and shown, nothing is redrawn.
    if (ui.tab !== 'review') reviewStale();
    badgeShown = undefined;
    if (typingNow()) { if (ui.tab === 'today') { clearTimeout(sumTimer); pollSummary(); } loadCount().then(showCount); return; }
    if (ui.tab === 'review') followCheck();      // on Review: the pass read again (another device may have moved it), never begun
    if (ui.tab === 'log') logData = null;
    // The Today box's conversation is asked for again, so one gone quiet for 12 hours is let go in an app that
    // stays open (the server's rule, chat.place_thread). A closed one stays closed; one with a turn running stays.
    const tp = places.get('today:');
    if (tp && tp.loaded && !tp.live && !tp.loading && !tp.fresh) tp.loaded = false;
    // A failed reload keeps what is on screen: a sign-out shows its own screen and no network is not a
    // fault. Anything else (a server error, a bug in a redraw) is logged rather than lost.
    load().then(loadPush).catch(e => { if (!(e && (e.message === 'signed out' || e.network))) console.error('Reloading on return failed:', e); });
  }
  document.getElementById('update').onclick = () => reloadKeepingDraft();      // the tray is on the server, and what has not reached it yet is in its cache: both survive

  // ---------- the Today summary (SPEC §8.4) ----------
  // The planner's verdict, kept by the server with what has changed since. Python decides "stale";
  // this only shows it. Refresh asks the scheduler for the sweeps and the planner, then polls.
  const sumBusy = () => !!(summary && summary.refresh && summary.refresh.state !== 'idle');
  function summaryHtml() {
    // With no summary, the box shows only when something will write one: Refresh, the morning planner
    // (inside the brief) or the automatic rewrite. With all three off it would promise what never comes.
    const writer = !summary ? '' : summary.can_refresh ? 'Refresh writes one.' : summary.planner ? 'The morning planner writes one.' : summary.auto ? 'One is written automatically.' : '';
    if (!summary || (!summary.summary && (!openOnes().length || !writer))) return '<section class="summary" id="summary" hidden></section>';
    const s = summary.summary, rf = summary.refresh || {}, busy = sumBusy(), stale = s ? s.stale || [] : [];
    const when = s && s.at ? new Date(s.at).toLocaleString([], s.day === data.today ? { hour: 'numeric', minute: '2-digit' } : { weekday: 'short', hour: 'numeric', minute: '2-digit' }) : '';
    const btn = summary.can_refresh ? `<button class="btn small" id="sum-refresh" ${busy ? 'disabled' : ''} title="${sweepsSaid() ? `Sweeps ${sweepsSaid()} now, then runs the planner on what they found.` : 'Runs the planner now.'} About a minute.">${busy ? '<span class="spin"></span>Refreshing…' : '↻ Refresh'}</button>` : '';
    const reason = x => { const m = /^Task-(\d+) /.exec(x); return m ? `<a href="#" data-jump="${m[1]}">Task-${m[1]}</a> ${esc(x.slice(m[0].length))}` : esc(x); };
    return `<section class="summary ${stale.length ? 'stale' : ''}" id="summary">
      <div class="shead"><span class="lbl">Summary</span>${when ? `<span class="when">${esc(when)}${s.source === 'planner' ? ' · planner' : ''}</span>` : ''}${stale.length ? `<span class="chip stalechip">${stale.length === 1 && /^written /.test(stale[0]) ? esc(stale[0]) : `${stale.length} change${stale.length === 1 ? '' : 's'} since`}</span>` : ''}<span class="spacer"></span>${btn}</div>
      ${s ? `<p class="stext">${esc(s.text)}</p>` : `<p class="hint">No summary yet. ${writer}</p>`}
      ${stale.length && !busy ? `<ul class="since">${stale.slice(0, 4).map(x => `<li>${reason(x)}</li>`).join('')}${stale.length > 4 ? `<li>and ${stale.length - 4} more</li>` : ''}</ul><p class="hint">${summary.auto ? 'A new summary is written automatically' + (summary.can_refresh ? '; Refresh does it now, with a sweep.' : '.') : 'Automatic rewriting is off (Settings → Claude)' + (summary.can_refresh ? '; Refresh writes a new one.' : '.')}</p>` : ''}
      ${busy ? `<p class="hint"><span class="spin"></span>${rf.state === 'requested' ? 'Starting…' : (sweepsSaid() ? `Sweeping ${sweepsSaid()}, then the planner.` : 'Running the planner.') + ' About a minute.'}</p>` : ''}
      ${!busy && rf.last && !rf.last.ok ? `<p class="hint bad">The last refresh did not finish cleanly: ${esc(rf.last.line || '')}</p>` : ''}</section>`;
  }
  function swapSummary() {
    const el = document.getElementById('summary'); if (!el) return;
    el.outerHTML = summaryHtml(); wireSummary();
  }
  function wireSummary() {
    const b = document.getElementById('sum-refresh'); if (b) b.onclick = refreshSummary;
    document.querySelectorAll('#summary [data-jump]').forEach(a => a.onclick = e => { e.preventDefault(); jumpTo(+a.dataset.jump, false); });
  }
  async function refreshSummary() {
    try { summary = await api('/api/summary/refresh', { method: 'POST' }); }
    catch (e) { toast(e.message === '409' ? 'This instance runs no scheduler, so it cannot sweep' : 'Refresh failed: ' + e.message); return; }
    swapSummary(); watchSummary();
  }
  function watchSummary() { clearTimeout(sumTimer); sumTimer = setTimeout(pollSummary, sumBusy() ? 3000 : 45000); }
  async function pollSummary() {
    const was = sumBusy();
    if (document.hidden || (!was && ui.tab !== 'today')) { watchSummary(); return; }
    let next; try { next = await api('/api/summary'); } catch (_) { watchSummary(); return; }
    const changed = JSON.stringify(next) !== JSON.stringify(summary);
    summary = next;
    if (was && !sumBusy()) {     // a refresh just ended: the sweeps and the planner may have changed rows, Review and the Log
      refreshEnded();
      try {
        // The lists are redrawn; a tab with something being typed or decided (Settings, Chat, Review) only gets fresh data and the rail.
        if (['today', 'timeline', 'projects', 'log'].includes(ui.tab)) await load();
        else { await loadTasks(); renderRail(); wireRail(); }
      } catch (_) { swapSummary(); }
      watchSummary();
      return;
    }
    if (changed) swapSummary();
    watchSummary();
  }

  // ---------- reminders ----------
  // A reminder is staged under its own key, so it rides in the same batch as the task's decision
  // (Keep, Later, even Drop) without replacing it.
  const REPEATS = [['', 'once'], ['daily', 'every day'], ['weekdays', 'weekdays'], ['weekly', 'every week'], ['monthly', 'every month']];
  function defaultFireAt() { const d = TODAY(); d.setDate(d.getDate() + 1); return d.toISOString().slice(0, 10) + 'T09:00'; }
  function reminderForm(id) {
    const st = staged.get(id + ':r');
    if (st) return `<div class="remform"><span class="chip rem">⏰ staged: ${esc(st.label)}</span><button class="btn small" data-rem-clear="${id}">Remove</button></div>`;
    if (ui.remOpen !== id) return `<button class="btn small" data-rem-open="${id}">⏰ Set reminder</button>`;
    return `<div class="remform" data-rem-form="${id}">
      <input type="datetime-local" data-f="fire_at" value="${defaultFireAt()}" aria-label="When">
      <select data-f="repeat" aria-label="Repeat">${REPEATS.map(([v, l]) => `<option value="${v}">${l}</option>`).join('')}</select>
      <input type="text" data-f="label" placeholder="Label (optional)" aria-label="Label">
      <button class="btn small" data-rem-add="${id}">Add</button><button class="btn small" data-rem-cancel="${id}">Cancel</button></div>`;
  }
  // An attribute edit (due date) is staged under "<id>:due", beside the task's decision if any. `extra` may
  // carry `expect` and `note` (both sent with the change) and `ev` (a suggestion's evidence id, never sent);
  // a key whose value is undefined is left out. `quiet` (the editor, stage 6) stages without a render.
  function stageExtra(key, task_id, op, fields, label, extra = {}, quiet = false) {
    const more = Object.fromEntries(Object.entries(extra || {}).filter(([, v]) => v !== undefined));
    const prev = staged.get(key);
    if (prev && prev.fsug && prev.fsug !== more.fsug) {      // a filing chip's value under this key (the editor's): the same value keeps it accepted
      if (JSON.stringify(prev.fields) === JSON.stringify(fields)) more.fsug = prev.fsug; else chipLeft(prev, true);
    }
    staged.set(key, { task_id, op, fields, label, ...more });
    syncTray();
    if (!quiet) render();
  }
  // `quiet` (the editor, stage 6): no render and no toast; the editor redraws what is around its fields itself.
  // `hard` (the planned day, §5.7: Soft / Hard beside the date), when given with a date, is sent with it and said in the label
  // ("due Fri Nov 14 · hard deadline"); without it only the date is sent, as before.
  function stageDue(id, due, quiet = false, hard) {
    const withHard = !!due && hard !== undefined && hard !== null;
    const fields = withHard ? { due, hard: hard ? 1 : 0 } : { due: due || null };
    const label = due ? 'due ' + dayWords(due) + (withHard ? ' · ' + (hard ? PLAN_WORD.hardDeadline : PLAN_WORD.softDate).toLowerCase() : '') : 'due date removed';      // the page's own words: "due Fri Nov 14"
    if (withHard) staged.delete(editKey(id, 'hard'));      // one place holds the choice: the last one made
    stageExtra(id + ':due', id, 'set', fields, label, {}, quiet);
    if (!quiet) toast((due ? 'Due date staged' : 'Removal of the due date staged') + ' · press Apply in the tray to save it');
  }
  // Soft or hard beside a date the page sets (the planned day, §5.7): two joined toggles, `on` 0 (Soft), 1 (Hard) or null
  // (neither pressed: the bulk bar, where each ticked task keeps its own). `attrs` names the form they belong to.
  function softHardHtml(attrs, on) {
    return `<span class="softhard" role="group" aria-label="${PLAN_WORD.softDate} or ${PLAN_WORD.hardDeadline.toLowerCase()}"><button type="button" class="btn small" ${attrs} data-v="0" aria-pressed="${on === 0}" title="${PLAN_WORD.softDate}">${PLAN_WORD.soft}</button><button type="button" class="btn small" ${attrs} data-v="1" aria-pressed="${on === 1}" title="${PLAN_WORD.hardDeadline}">${PLAN_WORD.hard}</button></span>`;
  }
  // A Soft / Hard press shown in place, with no render: the date typed in the box beside them stays as typed.
  function softHardShow(root, sel, on) {
    root.querySelectorAll(sel).forEach(x => x.setAttribute('aria-pressed', String(on !== null && on !== undefined && +x.dataset.v === on)));
  }
  // `hard`: the task's own flag; open, the form presses it (an undated task starts Soft) until Soft or Hard is pressed (ui.dueHard).
  function dueForm(id, current, hard) {
    const st = staged.get(id + ':due');
    if (st) return `<span class="chip staged">${esc(st.label)}</span><button class="btn small" data-due-clear="${id}">Undo</button>`;
    if (ui.dueOpen !== id) return `<button class="btn small" data-due-open="${id}">📅 ${current ? 'Change due' : 'Set due'}</button>${current ? `<button class="btn small" data-due-none="${id}" title="The task keeps everything else and becomes undated">✕ Remove due date</button>` : ''}`;
    const present = current && hard ? 1 : 0, on = ui.dueHard === null || ui.dueHard === undefined ? present : ui.dueHard;
    return `<span class="remform" data-due-form="${id}" data-hard-now="${present}"><input type="date" value="${esc((current || '').slice(0, 10))}" aria-label="Due date">${softHardHtml(`data-due-hard="${id}"`, on)}<button class="btn small" data-due-set="${id}">Set</button>${current ? `<button class="btn small" data-due-none="${id}">Remove due date</button>` : ''}<button class="btn small" data-due-cancel="${id}">Cancel</button></span>`;
  }
  function wireDue(root) {
    root.querySelectorAll('[data-due-open]').forEach(b => b.onclick = () => { ui.dueOpen = +b.dataset.dueOpen; ui.dueHard = null; render(); });
    root.querySelectorAll('[data-due-cancel]').forEach(b => b.onclick = () => { ui.dueOpen = null; ui.dueHard = null; render(); });
    root.querySelectorAll('[data-due-set]').forEach(b => b.onclick = () => {
      const id = +b.dataset.dueSet; const v = root.querySelector(`[data-due-form="${id}"] input`).value; if (!v) { toast('Pick a date'); return; }
      const f = root.querySelector(`[data-due-form="${id}"]`), hard = ui.dueHard === null || ui.dueHard === undefined ? +((f && f.dataset.hardNow) || 0) : ui.dueHard;
      ui.dueOpen = null; ui.dueHard = null; stageDue(id, v, false, hard);
    });
    root.querySelectorAll('[data-due-none]').forEach(b => b.onclick = () => { ui.dueOpen = null; ui.dueHard = null; stageDue(+b.dataset.dueNone, null); });
    root.querySelectorAll('[data-due-clear]').forEach(b => b.onclick = () => { staged.delete(+b.dataset.dueClear + ':due'); syncTray(); render(); });
    root.querySelectorAll('[data-due-hard]').forEach(b => b.onclick = () => { ui.dueHard = +b.dataset.v; softHardShow(root, `[data-due-hard="${b.dataset.dueHard}"]`, ui.dueHard); });
    // The bulk bar's Soft / Hard: a press picks one for every ticked task, a second press on it lets each keep its own again.
    root.querySelectorAll('[data-bulk-hard]').forEach(b => b.onclick = () => { const v = +b.dataset.v; ui.bulkHard = ui.bulkHard === v ? null : v; softHardShow(root, '[data-bulk-hard]', ui.bulkHard); });
    if (!ui.sel || !ui.sel.size) ui.bulkHard = null;      // the next selection starts with neither pressed
  }
  function stageReminder(id) {
    const f = document.querySelector(`[data-rem-form="${id}"]`); if (!f) return;
    const fire_at = f.querySelector('[data-f=fire_at]').value, repeat = f.querySelector('[data-f=repeat]').value, label = f.querySelector('[data-f=label]').value.trim();
    if (!fire_at) { toast('Pick a date and time'); return; }
    const fields = { fire_at, label: label || null, repeat: repeat || null };
    staged.set(id + ':r', { task_id: id, op: 'add_reminder', fields, label: `remind ${fmtWhen(fire_at)}${repeat ? ' · ' + repeat : ''}${label ? ' · ' + label : ''}` });
    syncTray();
    ui.remOpen = null; render();
    toast('Reminder staged · press Apply in the tray to save it');
  }
  function wireReminders(root) {
    root.querySelectorAll('[data-rem-open]').forEach(b => b.onclick = () => { ui.remOpen = +b.dataset.remOpen; render(); });
    root.querySelectorAll('[data-rem-cancel]').forEach(b => b.onclick = () => { ui.remOpen = null; render(); });
    root.querySelectorAll('[data-rem-add]').forEach(b => b.onclick = () => stageReminder(+b.dataset.remAdd));
    root.querySelectorAll('[data-rem-clear]').forEach(b => b.onclick = () => { staged.delete(+b.dataset.remClear + ':r'); syncTray(); render(); });
  }

  // ---------- the tray on the server (spoken Review stage 1, design §5.6) ----------
  // `staged` is a mirror: the server's tray (`tray.base`) with this page's changes that have not been answered yet laid
  // over it. Every write site changes `staged` and ends in syncTray(), which keeps a cache and queues one send of the
  // difference, worked out when the send's turn comes (so changes made while one is in flight go together in the next,
  // once each and in order). Every answer replaces the mirror. A change that did not arrive stays "not saved yet" in the
  // bar, is in the cache, and is sent again; one the server refuses is taken back. An entry marked `local` (drawn from an
  // old tray that could not be handed over) is never sent.
  const TRAY_FIELDS = ['task_id', 'op', 'fields', 'expect', 'note', 'from_chat', 'label', 'ev', 'fsug', 'prop'];      // tray.SENT + tray.META: what the server keeps
  const TRAY_MAX_OPS = 200;              // tray.MAX_OPS: a larger difference goes in several calls
  const TRAY_UNSENT_MS = 3600000;        // a change the cache kept unsent is sent at the next start only within the hour
  const TRAY_CACHE = 'factotum.tray';
  const trayKey = k => /^\d+$/.test(String(k)) ? +k : String(k);      // a task's bare id is a number in `staged`, as its readers expect
  function stable(v) {      // JSON with sorted keys: the same entry gives the same text whatever order its keys were set in
    if (Array.isArray(v)) return '[' + v.map(x => stable(x === undefined ? null : x)).join(',') + ']';
    if (v && typeof v === 'object') return '{' + Object.keys(v).filter(k => v[k] !== undefined).sort().map(k => JSON.stringify(k) + ':' + stable(v[k])).join(',') + '}';
    return JSON.stringify(v === undefined ? null : v);
  }
  function trayCanon(e) { const o = {}; for (const f of TRAY_FIELDS) if (e && e[f] !== undefined) o[f] = e[f]; return stable(o); }
  // {rev, entries: [[key, entry, meta], …]} → {rev, base: key → canonical entry, meta: key → meta}, in the server's order.
  function trayFrom(t) {
    const base = new Map(), meta = new Map();
    for (const r of (t && t.entries) || []) {
      if (!Array.isArray(r) || !r[1] || typeof r[1] !== 'object') continue;
      const k = trayKey(r[0]);
      base.set(k, trayCanon(r[1])); meta.set(k, r[2] && typeof r[2] === 'object' ? r[2] : {});
    }
    return { rev: t && typeof t.rev === 'number' ? t.rev : 0, base, meta };
  }
  // The ops that turn `from` (key → canonical entry) into `to` (the staged Map). A local entry is never sent, and its key is not deleted.
  function trayDiff(from, to) {
    const ops = [], have = new Set();
    for (const [k, e] of to) {
      have.add(String(k));
      if (!e || typeof e !== 'object' || e.local) continue;
      const s = trayCanon(e);
      if (from.get(trayKey(k)) !== s) ops.push({ put: String(k), entry: JSON.parse(s) });
    }
    for (const k of from.keys()) if (!have.has(String(k))) ops.push({ del: String(k) });
    return ops;
  }
  function trayLay(ops) { for (const o of ops) { if (o.del != null) staged.delete(trayKey(o.del)); else staged.set(trayKey(o.put), o.entry); } }
  const traySig = () => [...staged].map(([k, e]) => String(k) + '\u0001' + (e && e.local ? 'L' : '') + trayCanon(e)).join('\u0002');
  const trayMetaSig = () => [...tray.meta].map(([k, m]) => `${k}:${m.origin || ''}:${m.device || ''}`).join(',');
  // Something staged here has not reached the server: a send in flight, or a difference not sent yet.
  function trayUnsent() { return !!tray.inflight || trayDiff(tray.base, staged).length > 0; }
  function trayCache() {
    if (!tray.booted) return;      // before trayBoot has read the cache, the empty start state would overwrite what it kept unsent
    const unsent = trayDiff(tray.base, staged);
    if (!unsent.length) tray.unsentAt = 0; else if (!tray.unsentAt) tray.unsentAt = Date.now();
    try { localStorage.setItem(TRAY_CACHE, JSON.stringify({ rev: tray.rev, entries: [...tray.base].map(([k, s]) => [String(k), JSON.parse(s), tray.meta.get(k) || {}]), unsent, unsentAt: tray.unsentAt })); } catch (_) {}
  }
  function syncTray() {
    if (!tray.booted) return;      // load() starts the tray (trayBoot), which sends what the cache kept
    trayCache();
    if (tray.queued) return;      // a send is waiting its turn: it takes this change too
    tray.queued = true;
    tray.busy = tray.busy.then(sendTray, sendTray);
  }
  async function sendTray() {
    tray.queued = false;
    try {
      for (;;) {
        const all = trayDiff(tray.base, staged); if (!all.length) break;
        const ops = all.slice(0, TRAY_MAX_OPS);
        const sent = new Map(ops.map(o => o.del != null ? [o.del, null] : [o.put, trayCanon(o.entry)]));
        tray.inflight = sent;
        let t;
        try { t = await api('/api/tray/ops', { method: 'POST', body: JSON.stringify({ ops, device: deviceLabel() }) }); }
        catch (e) { tray.inflight = null; trayFail(e, sent); break; }
        tray.inflight = null; tray.failed = '';
        trayAnswer(t, sent);
        if (all.length <= TRAY_MAX_OPS) break;
      }
    } finally { tray.inflight = null; trayCache(); trayBar(); }
  }
  // The server's tray (an answer to any tray route) replaces `base`; this page's changes not covered by `sent` (the ops
  // this answer acknowledges) are laid over it again. A read older than the one shown is ignored, unless `force` (the
  // first read, whatever the cache held). Redrawn only when what is drawn changed, after the press in progress, and
  // only the tray while something is typed; `quiet`: not at all (the caller draws).
  function trayAnswer(t, sent, how) {
    const o = how || {};
    if (!t || typeof t !== 'object' || typeof t.rev !== 'number' || t.same || !Array.isArray(t.entries)) return;
    if (t.rev < tray.rev && !o.force) return;
    const before = tray.rev;
    // What this page still has to send: its tray against the base the server holds once `sent` landed, so a change taken
    // back (or made again) while its send was in flight is a change too (review 2026-11-19).
    const assumed = new Map(tray.base);
    if (sent) for (const [k, s] of sent) { const kk = trayKey(k); if (s === null) assumed.delete(kk); else assumed.set(kk, s); }
    const pending = trayDiff(assumed, staged);
    const locals = [...staged].filter(([, e]) => e && e.local && !(o.drop && o.drop.has(e)));      // `drop`: a decision's provisional rows, answered now
    const was = traySig(), wasMeta = trayMetaSig();
    const nt = trayFrom(t);
    tray.rev = nt.rev; tray.base = nt.base; tray.meta = nt.meta;
    staged = new Map([...nt.base].map(([k, s]) => [k, JSON.parse(s)]));      // own copies: an entry changed in place is still a change (stageProposal)
    trayLay(pending);
    for (const [k, e] of locals) if (!staged.has(k)) staged.set(k, e);
    trayCache();
    // A new revision may move rows between Today's and Timeline's groups (a staged date, Later, Long-term or link): the server says
    // where (`lists: false`: an Apply, whose caller loads the tasks and their lists together).
    if (nt.rev !== before && o.lists !== false) listsAsk();
    if (!o.quiet) trayRedraw(was, wasMeta);
  }
  function trayRedraw(was, wasMeta) {
    const same = traySig() === was;
    if (same && trayMetaSig() === wasMeta) { trayBar(); return; }
    afterPress('tray', () => {
      if (same || typingNow()) { renderTray(); bottomRule(); placePageBar(); placeReviewBar(); }
      else render();
    });
  }
  // A send that failed. Refused (4xx): the change it names (else every change it carried) is taken back, unless it was
  // changed again since, and the toast says why; the rest goes again. Lost (no network, a server error, signed out): it
  // stays, "not saved yet" in the bar, and is sent again on the next change, on return, when the network is back, or in 15 s.
  function trayFail(e, sent) {
    if (e && e.status >= 400 && e.status < 500) {
      const was = traySig(), wasMeta = trayMetaSig();
      const bad = String(e.detail || '').split(': ')[0];
      const back = sent.has(bad) ? [bad] : [...sent.keys()];
      for (const k of back) {
        const cur = staged.get(trayKey(k));
        if ((cur && !cur.local ? trayCanon(cur) : null) !== sent.get(k)) continue;      // changed again since: that change goes next
        const b = tray.base.get(trayKey(k));
        if (b == null) staged.delete(trayKey(k)); else staged.set(trayKey(k), JSON.parse(b));
      }
      tray.failed = '';
      toast('Not staged: ' + (e.detail || e.message));
      if (e.body && e.body.tray) trayAnswer(e.body.tray, null, { quiet: true });
      trayRedraw(was, wasMeta);
      if (back.length < sent.size) syncTray();
      return;
    }
    tray.failed = e && e.message === 'signed out' ? 'signed out' : 'not saved yet';
    if (!tray.retry && tray.failed !== 'signed out') tray.retry = setTimeout(() => { tray.retry = null; syncTray(); }, 15000);
  }
  window.addEventListener('online', () => syncTray());
  // The server's tray now (on return, when the tray opens); `force` and `quiet` as trayAnswer's. Queued behind any send.
  function trayPoll(how) {
    const o = how || {};
    const run = async () => { try { trayAnswer(await api('/api/tray' + (o.force ? '' : '?since=' + tray.rev)), null, o); } catch (_) {} };
    tray.busy = tray.busy.then(run, run);
    return tray.busy;
  }
  // Apply through the server's tray: one batch (tray.apply) of `keys` (all when none), refused with 409 when a row changed
  // after the revision this page shows. It runs in the tray's queue (review 2026-11-19): every change staged here before
  // the press reaches the server first, and one staged while its request is in flight is sent after it and stays staged,
  // so a 409 is always another writer. The answer's tray replaces the mirror without a redraw (the caller reloads the
  // lists). Never cached or retried.
  function trayApply(keys, opts) {
    const o = opts || {};
    const run = async () => {
      if (tray.carryFailed) throw new Error('the changes this browser kept before are not in the shared tray yet');
      if (tray.failed || tray.inflight) throw new Error('some changes are not saved yet; Apply again when the connection is back');
      let res;
      try {
        res = await api('/api/tray/apply', { method: 'POST', body: JSON.stringify({ keys: keys ? [...keys].map(String) : null, seen_rev: tray.rev, source: o.source || 'ui', finish: !!o.finish, whole_tray: !keys }) });
      } catch (e) { if (e.body && e.body.tray) trayAnswer(e.body.tray, null); throw e; }
      trayAnswer(res.tray, null, { quiet: true, lists: false });      // the caller loads: its lists are drawn with its tasks, once
      return res;
    };
    const p = tray.busy.then(run, run);
    tray.busy = p.catch(() => {});
    return p;
  }
  // What a suggestion card's decision draws at the click (the rule's row, review_decide.plan): Create and Dismiss share
  // the card's key "e:<id>", so the later replaces the earlier; Take back (undecide) takes it out.
  function cardProv(key, option) {
    const m = /^s:(\d+)$/.exec(String(key)); if (!m) return [];
    const id = +m[1], k = 'e:' + id, sg = sgCard(id);
    if (option === 'undecide') return [[k, null]];
    if (option === 'dismiss') return [[k, { task_id: null, op: 'judge_evidence', fields: { evidence_id: id, verdict: 'dismissed' }, label: 'suggestion dismissed' }]];
    if (option === 'create') return [[k, { task_id: null, op: 'create_suggestion', fields: { evidence_id: id }, label: 'new task: ' + cut60(sg ? sgDraft(sg).name.trim() : '') }]];
    return [];
  }
  // One option on one Review item, staged by the server's rule (POST /api/review/decide, review_decide.stage): the one
  // page function that calls it. `key` is the item's ("t:412", "s:186"); `opts.from_chat` ({message_id, index}) lets the
  // server read the option from the stored proposal; `opts.prov` is what to draw at once ([[tray key, entry], …], drawn
  // `local`, never sent; null for a key taken out; a suggestion card's own row when not given), so the card moves at the click; `opts.fallback` runs instead when the
  // server refuses (a proposal it does not take as a decision is staged the page's way). Queued on `tray.busy`, so it
  // never overtakes a change staged before it. The answer's tray replaces the mirror; a refusal takes the provisional
  // rows back and says why.
  function decideOn(key, option, args, opts) {
    const o = opts || {}, prov = new Map(), viewBefore = rp.back || undefined;      // the View before a press drew ahead (passAhead)
    rp.back = null; rp.inflight++;
    for (const [k0, e] of o.prov || cardProv(key, option)) {
      const k = trayKey(k0);
      prov.set(k, e ? Object.assign({}, e, { local: true, deciding: true }) : null);
      if (e) staged.set(k, prov.get(k)); else staged.delete(k);
    }
    const mine = new Set([...prov.values()].filter(Boolean));
    const undo = () => {      // a provisional row still as drawn goes back to the server's; one changed since stays
      for (const [k, e] of prov) {
        if (e ? staged.get(k) !== e : staged.has(k)) continue;
        const b = tray.base.get(k);
        if (b == null) staged.delete(k); else staged.set(k, JSON.parse(b));
      }
    };
    // The answer (a refusal's too) carries the pass (spoken Review 2a): drawn by passAnswer; a lost one draws again what was
    // in front before the press.
    let pass;
    const run = async () => { try { await run1(); } finally { passAnswer(pass, true); } };
    const run1 = async () => {
      const body = { key, option: option || null, args: args || {}, device: deviceLabel() };
      if (o.from_chat) body.from_chat = o.from_chat;
      let r;
      try { r = await api('/api/review/decide', { method: 'POST', body: JSON.stringify(body) }); }
      catch (e) {
        pass = e && e.body && 'pass' in e.body ? e.body.pass : viewBefore;
        const was = traySig(), wasMeta = trayMetaSig();
        undo();
        if (e && e.body && e.body.tray) trayAnswer(e.body.tray, null, { quiet: true, drop: mine });
        if (e && e.status === 400 && o.fallback) { afterPress('tray', () => { o.fallback(); render(); }); return; }      // staged the page's way, after the press (review 2026-11-19)
        if (e && e.message !== 'signed out') toast('Not staged: ' + (e.detail || (e.network ? 'no connection; press it again when it is back' : e.message)));
        trayRedraw(was, wasMeta);
        return;
      }
      if ('pass' in r) pass = r.pass;
      // Discarded while on its way (Discard all, the tray's ✕): what the rule staged for it is taken out again (review 2026-11-19).
      const back = [...mine].some(e => e.takenBack);
      const was = traySig(), wasMeta = trayMetaSig();
      trayAnswer(r.tray, null, { drop: mine, quiet: back });
      if (back) { for (const k of r.keys || []) staged.delete(trayKey(k)); syncTray(); trayRedraw(was, wasMeta); return; }
      if ([...staged.values()].some(e => mine.has(e))) { undo(); trayPoll({ force: true }); }      // an answer older than the tray shown: read it again
      if (r.said) toast(r.said);
    };
    tray.busy = tray.busy.then(run, run);
    if (!o.quiet) render();
    return tray.busy;
  }
  // The first read (in load()): the cached tray is drawn and what it kept unsent is sent (within the hour; older is
  // dropped and said), then the server's tray is read whatever its revision, then this browser's old tray is handed over.
  async function trayBoot() {
    tray.booted = true;
    let c = null;
    try { c = JSON.parse(localStorage.getItem(TRAY_CACHE) || 'null'); } catch (_) { c = null; }
    if (c && typeof c === 'object' && Array.isArray(c.entries)) {
      const t = trayFrom(c);
      tray.rev = t.rev; tray.base = t.base; tray.meta = t.meta;
      staged = new Map([...t.base].map(([k, s]) => [k, JSON.parse(s)]));
      const unsent = (Array.isArray(c.unsent) ? c.unsent : []).filter(o => o && typeof o === 'object' && (typeof o.del === 'string' || (typeof o.put === 'string' && o.entry && typeof o.entry === 'object')));
      if (unsent.length && Date.now() - (+c.unsentAt || 0) < TRAY_UNSENT_MS) { trayLay(unsent); tray.unsentAt = +c.unsentAt; }
      else if (unsent.length) toast(`${unsent.length} change${unsent.length === 1 ? '' : 's'} staged here more than an hour ago never reached the server and ${unsent.length === 1 ? 'was' : 'were'} dropped`);
    }
    try { const b = JSON.parse(localStorage.getItem('factotum.staged.backup') || 'null'); if (b && Date.now() - (+b.at || 0) > 30 * 86400000) localStorage.removeItem('factotum.staged.backup'); } catch (_) {}
    syncTray();
    await trayPoll({ force: true, quiet: true });
    await carryOldTray({ quiet: true });
  }
  // A tray this browser kept before the tray moved to the server (localStorage['factotum.staged']) is handed over once
  // (tray.carry: what was carried before is skipped, a key another device staged is kept out) and then kept 30 days as
  // 'factotum.staged.backup'. When it cannot be, its entries are drawn here as `local` (never sent), Apply waits, the tray
  // says why, and the next load or return tries again.
  function carryOldTray(how) {
    const o = how || {};
    const run = async () => {
      let old = null;
      try { old = JSON.parse(localStorage.getItem('factotum.staged') || 'null'); } catch (_) { old = []; }
      for (const [k, e] of [...staged]) if (e && e.local && e.carried) staged.delete(k);      // an earlier try's; drawn again below if it fails again
      if (old === null) { tray.carryFailed = ''; return; }
      const entries = Array.isArray(old) ? old : [];
      let r = null;
      if (entries.length) {
        let id = '';
        try { id = localStorage.getItem('factotum.carryId') || ''; } catch (_) {}
        if (!/^[A-Za-z0-9_:.-]{1,120}$/.test(id)) {
          id = typeof crypto !== 'undefined' && crypto.randomUUID ? crypto.randomUUID() : 'c' + Date.now().toString(36) + Math.random().toString(36).slice(2, 10);
          try { localStorage.setItem('factotum.carryId', id); } catch (_) {}
        }
        try { r = await api('/api/tray/carry', { method: 'POST', body: JSON.stringify({ carry_id: id, entries, device: deviceLabel() }) }); }
        catch (e) {
          tray.carryFailed = e.detail || (e.network ? 'no connection' : e.message);
          for (const p of entries) {
            if (!Array.isArray(p) || !p[1] || typeof p[1] !== 'object') continue;
            const k = trayKey(p[0]);
            if (!staged.has(k)) staged.set(k, Object.assign({}, p[1], { local: true, carried: true }));
          }
          if (!o.quiet) { renderTray(); bottomRule(); }
          return;
        }
      }
      try { localStorage.setItem('factotum.staged.backup', JSON.stringify({ at: Date.now(), entries })); localStorage.removeItem('factotum.staged'); } catch (_) {}
      tray.carryFailed = '';
      if (!r) { if (!o.quiet) renderTray(); return; }
      trayAnswer(r, null, o);
      const n = r.carried || 0, out = r.kept_out || [];
      const kept = out.length ? `${out.length} kept out: ${out[0].why}` : '';
      if (n) toast(`${n} staged change${n === 1 ? '' : 's'} from this browser ${n === 1 ? 'is' : 'are'} in the tray on every device now` + (kept ? ' · ' + kept : ''), false, { holdMs: 12000 });
      else if (out.length) toast(`${out.length} staged change${out.length === 1 ? '' : 's'} from this browser ${out.length === 1 ? 'was' : 'were'} kept out: ${out[0].why}`, false, { holdMs: 12000 });
    };
    tray.busy = tray.busy.then(run, run);
    return tray.busy;
  }
  function persistStaged() { syncTray(); }

  // ---------- staging ----------
  // A filing chip's staged value (`fsug`: its evidence) has left the tray: the "accepted" verdict staged with it goes
  // too, or, when another value took its place (`replaced`), becomes a dismissal, so Apply never records a
  // suggestion as accepted that was not what was chosen.
  function chipLeft(entry, replaced) {
    const eid = entry && entry.fsug; if (!eid) return;
    const j = staged.get('e:' + eid); if (!j || (j.fields || {}).verdict !== 'applied') return;
    if (replaced) staged.set('e:' + eid, Object.assign({}, j, { fields: Object.assign({}, j.fields, { verdict: 'dismissed' }), label: 'filing suggestion not taken' }));
    else staged.delete('e:' + eid);
  }
  function discardStaged(keys) {   // keys as strings; undefined = every one. A decision still on its way is marked, so its answer is taken out too.
    [...staged.keys()].filter(k => !keys || keys.has(String(k))).forEach(k => { const e = staged.get(k); staged.delete(k); if (e && e.deciding) e.takenBack = true; chipLeft(e, false); });
    if (!staged.size) { ui.trayOpen = false; ui.trayOff = new Set(); }
    persistStaged(); render();
  }
  function stage(id, op, fields, label) {
    staged.set(id, { task_id: id, op, fields: fields || {}, label });
    syncTray();
    render();
  }
  function unstage(key) { staged.delete(key); syncTray(); render(); }
  function act(id, kind, extra) {
    const t = view(byId(id) || { id });
    const ops = {
      done: () => stage(id, 'done', {}, 'done'),
      drop: () => stage(id, 'drop', {}, 'dropped'),
      snooze: () => stage(id, 'set', { snoozed_until: isoPlus(1) }, 'snoozed to tomorrow'),
      tomorrow: () => stageDue(id, isoPlus(1)),
      nextweek: () => stageDue(id, isoPlus(7 - ((TODAY().getDay() + 6) % 7))),
      setdue: () => stageDue(id, extra, false, ui.bulkHard === null || ui.bulkHard === undefined ? undefined : ui.bulkHard),      // the bulk bar's Soft / Hard, when one is pressed
      cleardue: () => stageDue(id, null),
      // Pin and Long-term stand beside the decision (spoken Review stage 1): a Review card stays where it is, and a bare
      // id stays the task's decision alone. Pressed back to what the server holds, the staged change goes instead.
      top: () => { const s = byId(id) || {}; if (!t.top_rank === !s.top_rank) stageExtra(id + ':top', id, t.top_rank ? 'unpin' : 'pin_top', {}, t.top_rank ? 'unpinned' : 'pinned'); else unstage(id + ':top'); },
      longterm: () => { const s = byId(id) || {}, want = t.longterm ? 0 : 1; if (!!s.longterm !== !!want) stageExtra(id + ':lt', id, 'set', { longterm: want }, want ? 'long-term' : 'not long-term'); else unstage(id + ':lt'); },
      keep: () => stage(id, 'keep', {}, 'kept'),
      due: () => stageDue(id, extra),
      reopen: () => stage(id, 'reopen', {}, 'reopened'),
    };
    (ops[kind] || (() => {}))();
  }
  // keys: the staged entries to apply (the tray's dropdown); undefined = every one. The server's tray applies them as one
  // batch (tray.apply: new tasks first, never the label or `ev`, a chat create made from its stored proposal).
  async function applyAll(keys) {
    // A decision drawn at the click and still on its way is not in the server's tray yet: Apply waits for it, instead of
    // leaving it out (or, when it is all that is staged, doing nothing and saying nothing; review 2026-11-20).
    if ([...staged.values()].some(s => s && s.local && s.deciding)) await tray.busy.catch(() => {});
    const picked = (keys ? [...staged].filter(([k]) => keys.has(String(k))) : [...staged]).filter(([, s]) => !s.local);
    const chatMids = [...new Set(picked.map(([, s]) => s.from_chat && s.from_chat.message_id).filter(Boolean))];
    if (!picked.length) return;
    // A Done or Drop on a task others hang on, with no outcome said yet: the toast offers to say one (design §8.5).
    // Read before the request, while the task is still in the open list with its links.
    const say = picked.map(([, s]) => s).filter(s => (s.op === 'done' || s.op === 'drop') && !(s.fields || {}).outcome && hangsOn(byId(s.task_id)))
      .map(s => sayInfo(byId(s.task_id)));
    try {
      const res = await trayApply(keys ? picked.map(([k]) => String(k)) : null, { source: ui.tab === 'review' ? 'review' : 'ui', finish: ui.tab === 'review' });
      lastBatch = res.batch_id;
      // What came from a conversation is remembered as applied (a skipped one stays stageable; a made create is
      // marked by the server, which knows whether it was made).
      const skippedIds = new Set((res.skipped || []).map(k => k.task_id).filter(x => x != null));
      const fromProps = picked.filter(([, s]) => s.prop && s.op !== 'create' && !(s.task_id != null && skippedIds.has(s.task_id)));
      if (fromProps.length) { fromProps.forEach(([, s]) => appliedProps.set(s.prop, res.batch_id)); persistApplied(); }
      // A suggestion card's Create made (or reopened) its task: its draft is done with, and the batch's Undo brings the card back.
      const cards = (res.cards || []).filter(c => c.task_id != null);
      cards.forEach(c => { delete draft.sg[c.evidence_id]; });
      if (cards.length && res.batch_id != null) cardMade.set(res.batch_id, cards[0].task_id);
      ui.trayOpen = false; ui.trayOff = new Set();      // the answer's tray is the mirror now (trayApply)
      ui.sel.clear(); logData = null;
      if (ui.tab !== 'review') reviewStale();   // a stale Review would still show the old due date; read again on the next visit
      await load();
      // On Review the pass is read again, never begun: the item in front stays where it was (an Apply does not move the
      // cursor, so there is no pause), and an Apply that left nothing undecided ended the pass, which the page then says
      // (res.finished: the server's call, tray.finishes; a card editor's own Apply is no review).
      if (ui.tab === 'review') { await passReread(res.finished); render(); }
      if (chatMids.length) reloadPlacesWith(chatMids);      // a staged new task now reads "created Task-N" where it was proposed
      // A tray ref (m<message>-<index>) is the page's own name for a new task: never shown.
      // The first reason, as before task stats 1t; then the first reason a tag answer was left out (tray.TAG_CHANGED, TAG_ALONE:
      // both begin "Not written: the "), when one is among the skipped and is not the first reason. At most two reasons.
      const whys = res.skipped.map(s => String((s || {}).why || ''));
      const tagWhy = whys.slice(1).find(w => w.startsWith('Not written: the ') && w !== whys[0]);
      const why = String(res.skipped.length ? res.skipped[0].why : '').replace(/no task made in this batch has ref 'm\d+-\d+'/, 'the new task it links to was not in this Apply') + (tagWhy ? ' · ' + tagWhy : '');
      // Nothing applied: the server kept no batch (batch_id null), so the toast says why and offers no Undo.
      const msg = !res.applied && !(res.created || []).length && !res.skipped.length && (res.gone || []).length
        ? 'Nothing applied · those changes were applied or taken back on another device'
        : !res.applied && !(res.created || []).length && res.skipped.length
        ? `Nothing applied · ${res.skipped.length === 1 ? 'skipped' : res.skipped.length + ' skipped'}: ${why}`
        : `${res.applied} change${res.applied === 1 ? '' : 's'} applied` + (res.skipped.length ? ` · ${res.skipped.length} skipped: ${why}` : '');
      const closed = say.filter(x => !res.skipped.some(k => k.task_id === x.id));      // a skipped Done closed nothing
      closed.forEach(x => sayable.set(x.id, x));
      const buttons = [];
      if (closed.length) buttons.push({ text: 'Say how it went', attrs: `data-say="${closed[0].id}"`, run: () => askOutcome(closed[0].id) });
      let said = msg;
      if (cards.length) {      // "Created Task-N" first, with Open; the count of every change after it when the Apply held more than the cards
        const c = cards[0], made = c.reopened ? `Reopened Task-${c.task_id}` : c.already ? `Task-${c.task_id} was already created` : `Created Task-${c.task_id} · it shows as New in Review`;
        const more = cards.length > 1 ? ` · ${cards.length - 1} more new task${cards.length === 2 ? '' : 's'}` : '';
        const rest = picked.length > cards.length ? ` · ${res.applied} change${res.applied === 1 ? '' : 's'} applied in all` : '';
        said = made + more + rest + (res.skipped.length ? ` · ${res.skipped.length} skipped: ${why}` : '');
        buttons.push({ text: 'Open', run: () => goTask(c.task_id) });
      }
      // Stats (stage 1a): an Apply off Review that closed a task as done may ask how long it took, once, for this batch (a newer
      // Apply replaces an older one). Without "Say how it went" the line is drawn in this toast (timeFor), else in the next one.
      const timed = ui.tab !== 'review' && res.batch_id != null && picked.some(([, s]) => s.op === 'done' && s.task_id != null && !skippedIds.has(s.task_id));
      if (timed) { toast.time = res.batch_id; toast.offer = null; }
      else if (ui.tab === 'review') { toast.time = null; toast.offer = null; }      // no line is offered while he is on Review
      const tf = closed.length ? {} : { timeFor: res.batch_id };
      if (buttons.length) toast(said, true, Object.assign({ buttons, holdMs: closed.length ? 20000 : undefined }, tf));
      else toast(said, true, tf);
      if (timed) timeDue();
      if ((res.ripple_queued || []).length) watchRipple(res.batch_id);
    } catch (e) {
      if (e.status === 409) toast('Not applied: the tray changed on another device or by Claude since it was shown. Look at it and Apply again.');
      else toast('Apply failed: ' + (e.detail || e.message));
    }
  }
  // opts: {buttons: [{text, attrs, run}], holdMs, batch}: buttons after Undo, how long the toast stays (8 s
  // otherwise), and the batch its Undo names (the latest Apply's otherwise).
  // While the outcome question is open the toast is the question: the latest message waits (with the batch its
  // Undo meant then) and shows when it closes. `toast.next` is a message that shows when the current one ends.
  // Stats (stage 1a): opts.timeFor names the Apply this toast says (the time line may be drawn in it), opts.line a task whose
  // time line the toast is; `toast.cur` is the toast showing, {timeFor, say, line}, null when none shows.
  function toast(msg, undo, opts) {
    const el = document.getElementById('toast');
    if (asking) { toast.held = [msg, undo, Object.assign({}, opts, { batch: (opts || {}).batch != null ? opts.batch : lastBatch })]; return; }
    const o = opts || {}, extra = o.buttons || [], batch = o.batch != null ? o.batch : lastBatch;
    el.classList.remove('ask', 'timed');
    el.innerHTML = esc(msg) + (undo && batch ? ' <button id="undo">Undo</button>' : '') + extra.map((b, i) => ` <button data-tb="${i}" ${b.attrs || ''}>${esc(b.text)}</button>`).join('')
      + (o.line ? timeLineHtml(o.line, TIME_WORD) : '');
    el.classList.add('on');
    if (o.line) el.classList.add('timed');
    toast.cur = { timeFor: o.timeFor != null ? o.timeFor : null, say: extra.some(b => /\bdata-say=/.test(b.attrs || '')), line: !!o.line };
    clearTimeout(toast.t);
    toast.t = setTimeout(toastEnd, o.holdMs || 8000);
    if (o.line) timeWire(el, o.line);
    extra.forEach((b, i) => { el.querySelector(`[data-tb="${i}"]`).onclick = () => b.run(); });
    const u = document.getElementById('undo');
    if (u) u.onclick = async () => {
      const id = batch; u.disabled = true;
      let res;
      try { res = await undoBatch(id); } catch (e) { toast('Undo failed: ' + e.message, true, { batch: id }); return; }     // the batch stays undoable: Undo again
      if (res.undone === false) { await load(); toast(undoSaid(res), true, { batch: id }); return; }     // not undone: its Undo stays offered
      if (lastBatch === id) lastBatch = null;
      toast.undid = id;      // stats (stage 1a): no time line for a batch just undone, waiting or still on its way
      if (toast.time === id) toast.time = null;
      if (toast.offer && toast.offer.batch === id) toast.offer = null;
      await load(); toast(undoSaid(res));
    };
  }
  // A toast's time is over: the message waiting for its end, if one waits, then the time line, if one waits (stats, stage 1a).
  function toastEnd() {
    document.getElementById('toast').classList.remove('on', 'timed');
    toast.cur = null;
    const next = toast.next; toast.next = null;
    if (next && !asking) toast(...next);
    else if (next) toast.held = toast.held || next;
    timeDue();
  }

  // ---------- stats (stage 1a): how long a finished task took, and Working on it ----------
  // The moments the line may come: just after the Apply, when a toast's time ends, when the outcome question closes. With a
  // batch waiting in toast.time, no outcome question open and no toast with "Say how it went" showing, the server is asked
  // once which finished task to offer (POST /api/stats/time/ask; it notes the offer); then the offer is drawn (timeShow).
  function timeDue() {
    if (asking) return;
    if (toast.time != null) {
      if (toast.cur && toast.cur.say) return;
      const b = toast.time; toast.time = null;
      timeAsk(b);
      return;
    }
    timeShow();
  }
  // One ask for one batch; anything but a task offers nothing. A newer Apply waiting meanwhile wins.
  async function timeAsk(b) {
    let r = null;
    try { r = await api('/api/stats/time/ask', { method: 'POST', body: JSON.stringify({ batch_id: b }) }); } catch (_) { return; }
    if (!r || !r.task || !Number.isInteger(r.task.id) || toast.time != null || toast.undid === b) return;
    toast.offer = { task: r.task, batch: b };
    timeShow();
  }
  // The offer drawn: in the Apply's own toast while it shows (under its message and Undo, held 20 s), else in a toast of its own
  // when nothing shows; another toast showing keeps it waiting for that toast's end.
  function timeShow() {
    const f = toast.offer;
    if (!f || asking) return;
    const el = document.getElementById('toast'), cur = toast.cur;
    if (cur && cur.timeFor === f.batch && !cur.say && !cur.line) {
      toast.offer = null; cur.line = true;
      el.insertAdjacentHTML('beforeend', timeLineHtml(f.task, TIME_WORD));
      el.classList.add('timed');
      timeWire(el, f.task);
      clearTimeout(toast.t); toast.t = setTimeout(toastEnd, 20000);
      return;
    }
    if (cur) return;
    toast.offer = null;
    toast('', false, { line: f.task, holdMs: 20000 });
  }
  // The line (pure): the question, the task's name, the six answers and Not sure (data-time), and Skip.
  function timeLineHtml(task, w) {
    const id = Number(task && task.id);
    return `<div class="tline"><span class="tq">${esc(w.q.replace('{n}', id))}</span>${task && task.name ? `<span class="tname">${esc(task.name)}</span>` : ''}`
      + TIME_KEYS.map(k => `<button data-time="${k}">${esc(w[k])}</button>`).join('') + `<button data-time-skip>${esc(w.skip)}</button></div>`;
  }
  // The line's buttons: an answer saves at once; Skip lets the toast go and sends nothing.
  function timeWire(el, task) {
    el.querySelectorAll('[data-time]').forEach(b => { b.onclick = () => timeAnswer(task.id, b.dataset.time); });
    const s = el.querySelector('[data-time-skip]'); if (s) s.onclick = () => { clearTimeout(toast.t); toastEnd(); };
  }
  // An answer (or Not sure): one batch through the task's time route, said as "Saved" with an Undo that names that batch (the
  // Apply's Undo, lastBatch, is left as it was). A 409 is a task not finished any more: said so, nothing more.
  async function timeAnswer(id, bucket) {
    if (toast.timeBusy) return;
    toast.timeBusy = true;
    document.getElementById('toast').querySelectorAll('[data-time], [data-time-skip]').forEach(b => { b.disabled = true; });
    let res;
    try { res = await api(`/api/tasks/${id}/time`, { method: 'POST', body: JSON.stringify({ bucket, how: 'close' }) }); }
    catch (e) {
      toast.timeBusy = false;
      if (e.message === 'signed out') return;
      toast(e.status === 409 ? TIME_WORD.gone.replace('{n}', id) : 'Not saved: ' + (e.detail || e.message));
      return;
    }
    toast.timeBusy = false;
    logData = null;
    const d = detailCache.get(id); if (d) d.stale = true;
    if (res && res.batch_id != null) toast(TIME_WORD.saved, true, { batch: res.batch_id });
    else toast(TIME_WORD.saved);
  }
  // Working on it, on an open task: a start mark through the task's start route, said with an Undo that names its batch; a
  // mark already there is said with its day and no Undo.
  async function startMark(id) {
    let res;
    try { res = await api(`/api/tasks/${id}/start`, { method: 'POST', body: '{}' }); }
    catch (e) { if (e.message !== 'signed out') toast('Not marked: ' + (e.detail || e.message)); return; }
    const d = detailCache.get(id);
    if (d && !d.missing && !d.failed) { d.time = Object.assign({}, d.time, { started_at: res.at }); d.stale = true; }
    logData = null;
    if (res.already || res.batch_id == null) toast(TIME_WORD.started.replace('{day}', monDay(res.at)));
    else toast(TIME_WORD.marked, true, { batch: res.batch_id });
    render();
  }
  // The start button (pure): on an open task only; with a start mark in the task's loaded detail it says since when, disabled.
  function startBtnHtml(x, d, w) {
    if (!x || x.status !== 'open') return '';
    const since = d && d.time && d.time.started_at;
    return since ? `<button class="btn small" data-start="${x.id}" disabled>${esc(w.started.replace('{day}', monDay(since)))}</button>`
      : `<button class="btn small" data-start="${x.id}">${esc(w.start)}</button>`;
  }

  // ---------- ripples (stage 5): the outcome question ----------
  // Done is instant; the question follows, in the toast, and never blocks (design §8.5). It is asked only
  // when something hangs on the task: an open task waits on it, or it is a step of an open goal (the
  // server's `reminders.hanging_on` counts the same two). A task that only waits on another is not asked.
  const OUTCOME_MAX = 300;        // an outcome's length, as batches._fields cuts it
  const sayable = new Map();      // task id → what the question says about it, read before the Apply that closed it
  function hangsOn(t) {
    return !!(t && t.rel && ((t.rel.frees_open || []).length || (t.rel.goal_id != null && isOpenTask(t.rel.goal_id))));
  }
  function sayInfo(t) {
    return { id: t.id, name: t.name, frees: (t.rel.frees_open || []).slice(), goal: t.rel.goal_id != null && isOpenTask(t.rel.goal_id) ? t.rel.goal_id : null };
  }
  function askOutcome(id) {
    const s = sayable.get(id) || { id, name: (nameOf(id) || {}).name || '', frees: [], goal: null };
    const again = !!(asking && asking.id === id);      // redrawn with a reason it was not saved: the line and the reason stay
    if (!again) draft.outcome = '';
    asking = { id, name: s.name, err: again ? asking.err : '' };
    clearTimeout(toast.t);
    const el = document.getElementById('toast');
    el.classList.add('on', 'ask');
    el.innerHTML = outcomeHtml();
    const box = document.getElementById('outcome-say');
    box.oninput = () => { draft.outcome = box.value; };
    box.onkeydown = e => {
      if (e.key === 'Enter' && !e.isComposing && e.keyCode !== 229) { e.preventDefault(); saveOutcome(); }
      else if (e.key === 'Escape') { e.preventDefault(); closeAsk(); }
      e.stopPropagation();      // no key typed here acts on the list
    };
    el.onkeydown = e => {      // focus on a button or a link in the question: no key reaches the list or the Review card behind it
      if (!asking) return;
      if (e.key === 'Escape') { e.preventDefault(); closeAsk(); }
      e.stopPropagation();
    };
    el.querySelector('[data-say-save]').onclick = saveOutcome;
    el.querySelector('[data-say-skip]').onclick = () => closeAsk();
    el.querySelectorAll('[data-open-task]').forEach(a => a.onclick = e => { e.preventDefault(); goTask(+a.dataset.openTask); });
    box.focus();
  }
  function outcomeHtml() {
    const s = sayable.get(asking.id) || { frees: [], goal: null };
    const ref = n => `<a href="/t/${n}" data-open-task="${n}">Task-${n}</a>`;
    const hangs = [];
    if (s.frees.length) hangs.push(`${s.frees.map(ref).join(s.frees.length === 2 ? ' and ' : ', ')} ${s.frees.length === 1 ? 'waits' : 'wait'} on this`);
    if (s.goal != null) hangs.push(`a step of ${ref(s.goal)}`);
    return `<div class="q">How did ${ref(asking.id)} turn out?</div>
      ${asking.name ? `<div class="tname">${esc(asking.name)}</div>` : ''}
      <input id="outcome-say" maxlength="${OUTCOME_MAX}" autocomplete="off" placeholder="Optional, one line" aria-label="How did Task-${asking.id} turn out?" value="${esc(draft.outcome)}">
      <div class="hint">Optional${hangs.length ? ' · ' + hangs.join(' · ') : ''}</div>
      ${asking.err ? `<div class="hint bad">${esc(asking.err)}</div>` : ''}
      <div class="acts"><button class="btn primary" data-say-save>Save</button><button class="btn" data-say-skip>Nothing to add</button></div>`;
  }
  // Closed while its line is being saved (saveOutcome), the time line waits for the end of the "Saved" toast; closed with
  // "Nothing to add" or Escape, it may come now (stats, stage 1a).
  function closeAsk() {
    const saving = !!(asking && asking.busy);
    asking = null; draft.outcome = '';
    const el = document.getElementById('toast');
    el.classList.remove('ask', 'on'); el.innerHTML = ''; el.onkeydown = null;
    toast.cur = null;
    const held = toast.held; toast.held = null;
    if (held) toast(...held);
    if (!saving) timeDue();
  }
  // The owner's own line, applied at once through the write path (one batch, undoable): an outcome ripples at once.
  async function saveOutcome() {
    if (!asking || asking.busy) return;
    const id = asking.id, text = draft.outcome.trim();
    if (!text) { closeAsk(); return; }
    asking.busy = true;
    document.querySelectorAll('#toast .acts button').forEach(b => { b.disabled = true; });
    let res;
    try { res = await api('/api/batches/apply', { method: 'POST', body: JSON.stringify({ source: 'ui', changes: [{ task_id: id, op: 'set', fields: { outcome: text } }] }) }); }
    catch (e) {
      if (!asking || asking.id !== id) return;
      asking.busy = false;
      asking.err = e.message === 'signed out' ? '' : 'Not saved: ' + (e.detail || e.message) + '. Your line is kept.';
      askOutcome(id);
      return;
    }
    // A message held while the question was open (an Apply that failed meanwhile, a ripple that landed) is
    // not dropped: it shows when this one's own message ends.
    let held = null;
    if (asking && asking.id === id) { held = toast.held; toast.held = null; closeAsk(); }
    if (held) toast.next = held;
    const brief = held ? { holdMs: 4000 } : undefined;
    if (!res.applied) { toast('Not saved: ' + ((res.skipped[0] || {}).why || 'nothing changed'), false, brief); return; }
    lastBatch = res.batch_id; logData = null;
    await load();
    toast('Saved', true, brief);
    if ((res.ripple_queued || []).length) watchRipple(res.batch_id);
  }

  // ---------- ripples (stage 5): landing ----------
  // After an Apply that queued a ripple, the page asks GET /api/ripple?after=<that batch> at once, then every
  // 15 s while something is still pending and the page is visible, for at most 10 minutes; with ripples off or
  // no scheduler here it asks once and stops. What landed is read first: an answer can
  // carry a landed ripple and an empty queue together. One watcher at a time; a newer Apply replaces it.
  const RIPPLE_EVERY = 15000, RIPPLE_FOR = 600000;
  let rippleWatch = null;          // {after, until, timer, paused}
  function watchRipple(batchId) {
    if (rippleWatch) clearTimeout(rippleWatch.timer);
    rippleWatch = { after: batchId, until: Date.now() + RIPPLE_FOR, timer: null, paused: false };
    pollRipple(rippleWatch);
  }
  async function pollRipple(w) {
    if (rippleWatch !== w) return;
    if (document.hidden) { w.paused = true; return; }      // picked up again when the page is visible
    let r = null;
    try { r = await api('/api/ripple?after=' + w.after); } catch (_) {}      // no answer: asked again in 15 s
    if (rippleWatch !== w) return;
    if (r && (!r.enabled || !r.scheduler)) { rippleWatch = null; return; }
    const landed = r ? (r.landed || []).filter(l => !l.undone && (l.tasks || []).length) : [];
    if (landed.length) {
      w.after = Math.max(...landed.map(l => l.batch_id));
      await rippleLanded(landed);
      if (rippleWatch !== w) return;
    }
    if ((r && !(r.pending || []).length) || Date.now() >= w.until) { rippleWatch = null; return; }
    w.timer = setTimeout(() => pollRipple(w), RIPPLE_EVERY);
  }
  document.addEventListener('visibilitychange', () => {
    const w = rippleWatch;
    if (!document.hidden && w && w.paused) { w.paused = false; if (Date.now() < w.until) pollRipple(w); else rippleWatch = null; }
  });
  // The lists are read again, then the toast says how many linked tasks changed, with See changes (the first
  // one, opened with its History) and Undo. A draft-backed box (the command box, Review's ask and note, the
  // picker, the outcome line in the toast) survives the redraw, so typing there does not hold the reload back;
  // only a box whose value lives in the DOM alone does (an open reminder or due-date form, focus in another
  // input of the panel such as Settings). Then the lists are read when See changes is pressed.
  function domHoldsTyping() {
    if (ui.remOpen !== null || ui.dueOpen !== null) return true;
    const a = document.activeElement;
    return !!(a && a.matches('input, textarea, select') && a.closest('#panel') && !isDraftBox(a.id));
  }
  async function rippleLanded(landed) {
    const ids = new Set(landed.flatMap(l => l.tasks.map(t => t.id))), n = ids.size;
    const first = landed[0].tasks[0].id, batch = landed[0].batch_id;
    logData = null;
    let stale = domHoldsTyping();
    if (!stale) { try { await load(); } catch (_) { stale = true; } }
    toast(`${n} linked task${n === 1 ? '' : 's'} brought up to date`, false, { holdMs: 15000, buttons: [
      { text: 'See changes', attrs: `data-ripple-see="${first}"`, run: async () => { if (stale) { try { await load(); } catch (_) {} } jumpTo(first, true); } },
      { text: 'Undo', attrs: `data-ripple-undo="${batch}"`, run: () => undoAndSay(batch) }] });
  }
  // The sign-in has expired (see `expired`): a full-screen "Sign in again" over the whole app, whose
  // button reloads at the same address. The tray is on the server, and a change that has not reached it is in the
  // tray's cache (localStorage['factotum.tray']) and is sent after the reload, so it survives. The rest
  // of the app is made inert so nothing behind the screen can be reached with Tab.
  function signedOut() {
    const el = document.getElementById('signedout');
    if (!el.hidden) return;
    el.hidden = false;
    for (const c of document.querySelector('.app').children) if (c !== el) c.inert = true;
    document.getElementById('signin').focus();
    syncBadge();      // signed out: the icon is cleared
    if (aloudOn()) { aloudEnd(); aloudBar(); }      // Review aloud ends here: the microphone is let go behind the sign-in screen
  }
  // A reload the app asks for (Sign in again, Update) keeps what is in the command box: it is put in
  // sessionStorage, which survives the sign-in's round trip in this tab, and read back once on load.
  function reloadKeepingDraft() {
    try { if (draft.cmd.trim()) sessionStorage.setItem('factotum.cmd', draft.cmd); } catch (_) {}
    location.reload();
  }
  document.getElementById('signin').onclick = reloadKeepingDraft;

  // ---------- links (stage 4b): words and staging keys ----------
  // Where a staged change sits in the tray. A link is keyed by both ends and its kind, never by the bare id,
  // so it stands beside the task's decision instead of replacing it; a note sits beside both.
  function relKey(a, kind, b) { return `rel:${a}:${kind}:${b}`; }
  function stageKey(c, suffix) {
    const id = c.task_id, f = c.fields || {};
    if (c.op === 'link' || c.op === 'unlink') return relKey(id, f.kind, f.other);
    if (c.op === 'merge') return relKey(id, 'same_as', f.into);
    if (c.op === 'add_note') return `${id}:${suffix || 'note'}`;
    if (c.op === 'add_reminder') return id + ':r';
    if (c.op === 'time_answer') return 'f:took:' + id;      // a follow-up's answer stands under its item's key (the server's row)
    if (c.op === 'followup_answer') return 'f:' + f.kind + ':' + id;
    if (c.op === 'tag') return `${id}:tags:${Object.keys(f.lists || {})[0]}`;
    if (c.op === 'judge_evidence') return 'e:' + f.evidence_id;
    if (c.op === 'create') return 'new:' + (suffix || Date.now());      // a task that does not exist yet has no id to key it by
    if (c.op === 'plan') return id + ':plan';      // the planned day (stage 1): beside the decision, whatever the caller's suffix
    if (suffix) return `${id}:${suffix}`;
    // Pin and Long-term stand beside the decision (spoken Review stage 1; review_decide.stage_key): only a decision keeps the bare id.
    const only = k => Object.keys(f).length === 1 && k in f;
    if (c.op === 'pin_top' || c.op === 'unpin' || (c.op === 'set' && only('top_rank'))) return id + ':top';
    if (c.op === 'longterm' || (c.op === 'set' && only('longterm'))) return id + ':lt';
    return id;
  }
  function cut60(s) { s = String(s == null ? '' : s); return s.length > 60 ? s.slice(0, 60) + '…' : s; }
  // Read with the source task in front: "Task-12 now waits on Task-14".
  function linkPredicate(kind, other, removed) {
    const t = 'Task-' + other;
    if (kind === 'waits_on') return removed ? `no longer waits on ${t}` : `now waits on ${t}`;
    if (kind === 'part_of') return removed ? `is no longer part of ${t}` : `is now part of ${t}`;
    if (kind === 'same_as') return removed ? `is no longer merged into ${t}` : `merged into ${t}`;
    return '';
  }
  // A change in words, or '' when the caller's own label says it better.
  function changeWords(c) {
    const f = c.fields || {};
    if (c.op === 'link') return linkPredicate(f.kind, f.other, false);
    if (c.op === 'unlink') return linkPredicate(f.kind, f.other, true);
    if (c.op === 'merge') return linkPredicate('same_as', f.into, false);
    if (c.op === 'add_note') return `note “${cut60(f.text)}”`;
    if (c.op === 'time_answer') return 'your time: ' + timeSaid(f.bucket);
    if (c.op === 'followup_answer' && f.kind === 'tag') return 'the tag: ' + (TAG_ANSWER_WORD[f.answer] || 'not sure');
    if (c.op === 'followup_answer') return 'why it went: ' + (DROP_WORD[f.answer] || 'not sure');
    if (c.op === 'tag') return tagStagedWords(f.lists);
    if (c.op === 'plan') return f.day ? PLAN_WORD.plannedFor.replace('{day}', () => dayWords(f.day)) : PLAN_WORD.cleared;      // "planned for Thu Dec 3"
    if ((c.op === 'done' || c.op === 'drop') && f.outcome) return `${c.op === 'done' ? 'done' : 'dropped'} · “${cut60(f.outcome)}”`;
    return '';
  }
  function stageChange(c, label, extra, suffix) {
    const key = stageKey(c, suffix);
    stageExtra(key, c.task_id, c.op, c.fields || {}, changeWords(c) || label, extra);
    return key;
  }
  // A staged edit of a text field carries the text it started from (the server's, never the staged view),
  // so Apply skips it when the text changed meanwhile instead of writing over the newer one.
  function textExpect(id, fields) {
    const t = byId(id); if (!t || !fields) return undefined;
    const out = {};
    for (const k of ['context', 'name']) if (k in fields) out[k] = t[k] == null ? '' : t[k];
    return Object.keys(out).length ? out : undefined;
  }
  function suggestionStaged(eid) { return staged.has('e:' + eid) || [...staged.values()].some(s => s.ev === eid); }
  // A conversation's proposals already applied: "<message>-<index>" → the batch that applied them (stage 6). The
  // server marks a made create itself; a set, link, note or decision is remembered here, so neither the place nor
  // the Chat tab can stage it and apply it a second time. Kept in this browser (the newest 400); an Undo of that
  // batch makes them stageable again.
  let appliedProps = new Map();
  try { appliedProps = new Map(JSON.parse(localStorage.getItem('factotum.applied') || '[]').filter(e => Array.isArray(e) && typeof e[0] === 'string')); } catch (_) { appliedProps = new Map(); }
  function persistApplied() {
    const kept = [...appliedProps].slice(-400); appliedProps = new Map(kept);
    try { localStorage.setItem('factotum.applied', JSON.stringify(kept)); } catch (_) {}
  }
  const propApplied = (mid, i) => appliedProps.has(mid + '-' + i);
  // `undone: false`: nothing was restored because everything the batch wrote was changed since; the batch stays
  // undoable, so nothing here lets go of it (its task, the card it made, the proposals it applied).
  async function undoBatch(id) {
    const res = await api(`/api/batches/${id}/undo`, { method: 'POST' });
    if (res && res.undone === false) return res;
    const made = addedBy.get(id);      // an add undone: nothing about the dropped task stays attached, selected or open
    if (made != null) { addedBy.delete(id); ui.sel.delete(made); ui.open.delete(made); if (ui.focus === made) ui.focus = null; }
    if (cardMade.has(id)) { const t = cardMade.get(id); cardMade.delete(id); ui.sel.delete(t); ui.open.delete(t); if (ui.focus === t) ui.focus = null; reviewStale(); }      // a card's Create undone: Review is read again, so the card is back
    if (ui.tab === 'review') await passReread(false);      // an undo moves no pass (its items come back undecided): this page reads it again itself
    const before = appliedProps.size;
    for (const [k, b] of [...appliedProps]) if (b === id) appliedProps.delete(k);
    if (appliedProps.size !== before) persistApplied();
    return res;
  }
  // The ripples the batch set off follow it: undone with it, or kept when a linked task's text changed after.
  function undoSaid(res) {
    if (res.already) return 'Already undone';
    if (res.undone === false) {
      const w = (res.skipped || []).map(s => s.why);
      return 'Not undone: ' + (w.slice(0, 2).join('; ') || 'it was changed since') + (w.length > 2 ? ` · +${w.length - 2} more` : '');
    }
    const k = (res.skipped || []).length, u = (res.ripples_undone || []).length, kept = (res.ripples_kept || []).length;
    const said = ['Undone'];
    if (k) said.push(`${k} left as ${k === 1 ? 'it is' : 'they are'}: ${res.skipped[0].why}`);
    if (u) said.push(u === 1 ? 'the ripple it set off was undone too' : `the ${u} ripples it set off were undone too`);
    if (kept) said.push(`${kept === 1 ? 'a ripple it set off was' : kept + ' ripples it set off were'} kept, since the text changed after (undo in History if it no longer fits)`);
    return said.join(' · ');
  }

  // ---------- links (stage 4b): badges ----------
  // A task the page names, from the open list or, for one it did not load (closed, merged away), from `neighbours`.
  function nameOf(id) { return byId(id) || (data.neighbours || {})[String(id)] || null; }
  const isOpenTask = id => { const n = nameOf(id); return !!(n && n.status === 'open'); };
  const REL_OPS = ['link', 'unlink', 'merge'];
  const emptyRel = () => ({ links: [], waits_on_open: [], frees_open: [], goal_id: null, steps_open: 0, steps_total: 0, needed_by: null, needed_by_id: null, needed_by_via: null, changed: null, suggestions: [] });
  // A task's links with what is staged drawn in: a staged link at either end, an unlink, a merge, a suggestion
  // judged in the tray. undefined when nothing staged touches it (the server's `rel` stands as it is).
  function overlayRel(t) {
    // A link to a staged new task (its other end a tray ref, `m<message>-<index>`) is drawn once that task exists.
    const mine = [...staged.values()].filter(s => REL_OPS.includes(s.op) && typeof (s.fields || {}).other !== 'string' && (s.task_id === t.id || (s.fields || {}).other === t.id || (s.fields || {}).into === t.id));
    const sugg = (t.rel && t.rel.suggestions) || [];
    if (!mine.length && !sugg.some(s => suggestionStaged(s.evidence_id))) return undefined;
    const base = t.rel || emptyRel();
    const r = Object.assign({}, base, { links: (base.links || []).slice(), waits_on_open: (base.waits_on_open || []).slice(), frees_open: (base.frees_open || []).slice() });
    const drop = (arr, x) => arr.filter(y => y !== x);
    let suggs = sugg.filter(s => !suggestionStaged(s.evidence_id));
    for (const s of mine) {
      const f = s.fields || {};
      if (s.op === 'merge') {        // the pair's suggestions are settled by it; the duplicate's status is view()'s
        const other = s.task_id === t.id ? f.into : s.task_id;
        suggs = suggs.filter(x => x.other !== other);
        continue;
      }
      const dir = s.task_id === t.id ? 'out' : 'in', other = dir === 'out' ? f.other : s.task_id, kind = f.kind;
      const same = l => l.kind === kind && l.dir === dir && l.other === other;
      if (s.op === 'link') {
        if (r.links.some(same)) continue;      // already linked: Apply would skip it
        r.links.push({ kind, dir, other, staged: true });
        if (kind === 'waits_on' && isOpenTask(other)) {
          if (dir === 'out') r.waits_on_open = [other].concat(drop(r.waits_on_open, other));     // first, so its badge names it
          else r.frees_open = drop(r.frees_open, other).concat([other]);      // last: "do first" keeps naming what makes it urgent
        }
        if (kind === 'part_of') {
          if (dir === 'out') r.goal_id = other;
          else { r.steps_total += 1; if (isOpenTask(other)) r.steps_open += 1; }
        }
      } else {      // unlink
        if (!r.links.some(same)) continue;
        r.links = r.links.filter(l => !same(l));
        if (kind === 'waits_on') {
          if (dir === 'out') r.waits_on_open = drop(r.waits_on_open, other);
          else r.frees_open = drop(r.frees_open, other);
        }
        if (kind === 'part_of') {
          if (dir === 'out' && r.goal_id === other) r.goal_id = (r.links.find(l => l.kind === 'part_of' && l.dir === 'out') || {}).other || null;
          if (dir === 'in') { r.steps_total = Math.max(0, r.steps_total - 1); if (isOpenTask(other)) r.steps_open = Math.max(0, r.steps_open - 1); }
        }
      }
    }
    if (!r.frees_open.length && ['frees', 'chain'].includes(r.needed_by_via)) Object.assign(r, { needed_by: null, needed_by_id: null, needed_by_via: null });     // it frees nothing now
    r.suggestions = suggs;
    return r;
  }
  function isWaiting(x) { return !!(x.rel && x.rel.waits_on_open && x.rel.waits_on_open.length); }
  // The badges a row carries, in frame 1's order. `jump` names the task a tap goes to, `open` the row's own task.
  function badgesFor(x) {
    const r = x.rel; if (!r) return [];
    const links = r.links || [], out = [];
    const more = n => n > 1 ? ` +${n - 1}` : '';
    const tagged = (kind, dir, other) => links.some(l => l.staged && l.kind === kind && l.dir === dir && (other === undefined || l.other === other));
    const title = n => { const t = nameOf(n); return `Task-${n}` + (t ? ` · ${t.name}` + (t.status === 'done' ? ' (done)' : t.status === 'dropped' ? ' (dropped)' : '') : ''); };
    const frees = r.frees_open || [], waits = r.waits_on_open || [], sugg = (r.suggestions || []).filter(s => s.signal !== 'filing');      // a filing suggestion is a chip (filingChipsHtml)
    if (frees.length) {
      const n = r.needed_by_via === 'frees' && r.needed_by_id != null ? r.needed_by_id : frees[0];
      out.push({ kind: 'frees', look: tagged('waits_on', 'in', n) ? 'staged' : 'ok', text: (r.needed_by ? 'do first: frees ' : 'frees ') + `Task-${n}` + more(frees.length), jump: n, title: title(n) });
    }
    if (waits.length) out.push({ kind: 'waits', look: tagged('waits_on', 'out', waits[0]) ? 'staged' : 'wait', text: `waits on Task-${waits[0]}` + more(waits.length), jump: waits[0], title: title(waits[0]) });
    if (r.steps_total > 0) {
      const done = r.steps_total - (r.steps_open || 0);
      out.push({ kind: 'steps', look: tagged('part_of', 'in') ? 'staged' : 'ok', text: `${done} of ${r.steps_total} steps done`, open: x.id, done, total: r.steps_total, title: `Task-${x.id}: ${r.steps_open || 0} of ${r.steps_total} steps still open` });
    }
    if (r.changed) {
      const by = r.changed.by;
      out.push({ kind: 'changed', look: 'chg', text: by != null ? `updated by Task-${by}` : 'updated by a linked task', open: x.id, title: by != null ? title(by) : 'Changed by a linked task since you last looked' });
    }
    if (r.goal_id != null) {
      const goals = links.filter(l => l.kind === 'part_of' && l.dir === 'out').length;
      out.push({ kind: 'partof', look: tagged('part_of', 'out', r.goal_id) ? 'staged' : 'ok', text: `part of Task-${r.goal_id}` + more(goals), jump: r.goal_id, title: title(r.goal_id) });
    }
    if (sugg.length) {
      const s = sugg[0], n = s.other, T = `Task-${n}`;
      const said = s.kind === 'same_as' ? `same as ${T}?` : s.kind === 'part_of' ? (s.dir === 'in' ? `step: ${T}?` : `part of ${T}?`)
        : s.kind === 'waits_on' ? (s.dir === 'in' ? `frees ${T}?` : `waits on ${T}?`) : `linked to ${T}?`;
      out.push({ kind: 'suggest', look: 'sus', text: said + more(sugg.length), jump: n, title: title(n) });
    }
    return out;
  }
  const BADGE_ICON = {
    frees: '<svg aria-hidden="true" width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12h14"></path><path d="M13 6l6 6-6 6"></path></svg>',
    waits: '<svg aria-hidden="true" width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"></circle><path d="M12 7v5l3 2"></path></svg>',
    changed: '<span class="dot" aria-hidden="true"></span>',
  };
  const stepsBar = (done, total) => `<span class="bar" aria-hidden="true"><span style="width:${total ? Math.round(100 * done / total) : 0}%"></span></span>`;
  function badgeHtml(b) {
    const words = '<span>' + esc(b.text).replace(/Task-\d+/, '<span class="tid">$&</span>') + '</span>';      // one flex item: no gap before a "?" or "+1"
    const inner = (b.kind === 'steps' ? stepsBar(b.done, b.total) : BADGE_ICON[b.kind] || '') + words;
    const target = b.jump != null ? `href="/t/${b.jump}" data-lb="${b.jump}"` : `href="/t/${b.open}" data-lb-open="${b.open}"`;
    return `<a class="lb ${b.look}${b.kind === 'steps' ? ' steps' : ''}" ${target} title="${esc(b.title)}">${inner}</a>`;
  }
  // The steps badge alone and not a link (Review's progress chip).
  function stepsChip(rel) {
    if (!rel || !(rel.steps_total > 0)) return '';
    const done = rel.steps_total - (rel.steps_open || 0);
    return `<span class="lb ok steps">${stepsBar(done, rel.steps_total)}<span>${done} of ${rel.steps_total} steps done</span></span>`;
  }
  // A row's link badges and "needed for <date>": every badge on a desktop; one on a phone, the rest counted.
  function linkChipsHtml(x) {
    if (!x.rel) return '';
    const bs = badgesFor(x), r = x.rel;
    const need = r.needed_by ? new Date(String(r.needed_by).slice(0, 10) + 'T12:00:00').toLocaleDateString([], { month: 'short', day: 'numeric' }) : null;
    if (!PHONE()) return bs.map(badgeHtml).join('') + (need ? `<span class="chip need">needed for ${need}</span>` : '');
    const k = bs.length - 1;
    return (bs.length ? badgeHtml(bs[0]) : '') + (k > 0 ? `<span class="chip morelinks">${k === 1 ? '1 more link' : k + ' more links'}</span>` : '') + (need ? `<span class="chip need">for ${need}</span>` : '');
  }
  function wireBadges(root) {
    root.querySelectorAll('[data-lb]').forEach(a => a.addEventListener('click', e => { e.preventDefault(); e.stopPropagation(); goFromPage(+a.dataset.lb); }));
    root.querySelectorAll('[data-lb-open]').forEach(a => a.addEventListener('click', e => { e.preventDefault(); e.stopPropagation(); openTask(+a.dataset.lbOpen); }));
  }
  // A badge's tap: the named task's row on a desktop, its page on a phone.
  function goTask(id) { if (PHONE()) openTask(id); else jumpTo(id, false); }
  // A task named on the task page (a Linked tasks card, a Task-N in History): on a phone, or when no list
  // shows it, its page opens over this one with the trail; otherwise its row, like a badge's tap.
  function goFromPage(id) {
    if (ui.page !== null && (PHONE() || !listed(id))) openPage(id, true, ui.page);
    else goTask(id);
  }
  // Some open task has something a badge shows (a finished merge's same_as alone does not count, nor a filing
  // suggestion: that is a chip on a task added by hand, not a badge).
  function hasLinks() {
    return openOnes().some(x => x.rel && ((x.rel.links || []).some(l => l.kind === 'part_of' || l.kind === 'waits_on') || (x.rel.suggestions || []).some(s => s.signal !== 'filing') || x.rel.changed));
  }
  // The badge colours, under a list whose drawn rows carry a badge (`groups`: the list's groups, a folded one draws
  // no rows); the Linked view passes none.
  function legendHtml(groups) {
    if (PHONE() || !hasLinks()) return '';
    if (groups && !groups.some(g => !folded(g.key) && g.rows.some(x => badgesFor(x).length))) return '';
    return `<div class="lblegend"><span><i class="ok"></i>a link you or Claude confirmed</span><span><i class="sus"></i>a link the app suspects, one tap to confirm</span><span><i class="chg"></i>changed by a linked task since you last looked</span></div>`;
  }

  // ---------- suggestions (stage 7): filing chips ----------
  // What the filing run proposed for a task made by hand with only a name: a project, an effort (`filing` on the
  // task) and a link or twin (a suggestion with signal `filing`). Each is a dashed chip on the row, the opened row and
  // the task page: a tap stages it with its verdict, × dismisses it. Gone once either is staged.
  const FILING_SAID = { part_of: ['part of', 'step:'], waits_on: ['waits on', 'frees'], same_as: ['same as', 'same as'] };
  const filingLinks = x => ((x.rel && x.rel.suggestions) || []).filter(s => s.signal === 'filing' && FILING_SAID[s.kind]);
  function filingChipsHtml(x) {
    if (x.status !== 'open') return '';
    const chip = (eid, label, title) => `<span class="fsug"><button class="chip fsug-ok" data-fsug="${eid}" data-id="${x.id}" title="${esc(title)}">${esc(label).replace(/Task-\d+/, '<span class="tid">$&</span>')}</button><button class="fsug-no" data-fsug-no="${eid}" data-id="${x.id}" aria-label="Not this">×</button></span>`;
    const said = 'Suggested when you made it · tap to accept';
    // A field the editor has already staged keeps the editor's choice: its chip waits (a tap would replace that choice
    // under the same key). It is back if the edit is taken back, and the server drops it once the field is set.
    const srv = byId(x.id) || detailCache.get(x.id) || x;
    const edited = f => staged.has(editKey(x.id, f.field)) || (x[f.field] ?? null) !== (srv[f.field] ?? null);
    const fields = (x.filing || []).filter(f => !suggestionStaged(f.evidence_id) && !edited(f)).map(f => chip(f.evidence_id, f.label, said));
    const links = filingLinks(x).filter(s => !suggestionStaged(s.evidence_id)).map(s => {
      const T = `Task-${s.other}`, n = nameOf(s.other);
      return chip(s.evidence_id, `${FILING_SAID[s.kind][s.dir === 'in' ? 1 : 0]} ${T}?`, `${said} · ${T}${n ? ' ' + n.name : ''}`);
    });
    return fields.concat(links).join('');
  }
  function wireFilingChips(root) {
    // The server's task (the open list, or the opened task's payload) holds what the chip proposed.
    const src = id => byId(id) || detailCache.get(id) || {};
    root.querySelectorAll('[data-fsug]').forEach(b => b.addEventListener('click', e => {
      e.preventDefault(); e.stopPropagation();
      const id = +b.dataset.id, eid = +b.dataset.fsug, t = src(id);
      const f = (t.filing || []).find(c => c.evidence_id === eid);
      if (f) {      // under the editor's key: the row and the editor show it before Apply, a later choice replaces it
        stageJudge(eid, id, 'applied', 'filing suggestion accepted');      // first: the set below names its verdict (fsug)
        stageChange({ task_id: id, op: 'set', fields: { [f.field]: f.value } }, `filed: ${f.field} ${f.value}`, { fsug: eid }, 'edit-' + f.field);
      } else {
        const s = filingLinks(t).find(c => c.evidence_id === eid); if (!s) return;
        const c = s.kind === 'same_as'
          ? { task_id: s.keep === id ? s.other : id, op: 'merge', fields: { into: s.keep != null ? s.keep : s.other } }
          : { task_id: s.dir === 'out' ? id : s.other, op: 'link', fields: { kind: s.kind, other: s.dir === 'out' ? s.other : id } };
        stageChange(c, '', { ev: eid });
      }
      toast('Staged · press Apply in the tray');
    }));
    root.querySelectorAll('[data-fsug-no]').forEach(b => b.addEventListener('click', e => {
      e.preventDefault(); e.stopPropagation();
      stageJudge(+b.dataset.fsugNo, +b.dataset.id, 'dismissed', 'filing suggestion dismissed');
    }));
  }

  // ---------- links (stage 4b): filters and the Linked view ----------
  // One remembered choice for Today and Timeline. Without links the bar is not drawn and the choice reads as All.
  function setLinkView(v) { linkView = v; try { localStorage.setItem('factotum.linkview', v); } catch (_) {} }
  const effectiveLinkView = () => hasLinks() ? linkView : 'all';
  const dayMon = iso => iso ? new Date(String(iso).slice(0, 10) + 'T12:00:00').toLocaleDateString([], { month: 'short', day: 'numeric' }) : '';
  // What belongs together: a goal with its steps, a chain of waiting tasks from its first task, a suspected twin.
  // A task may sit in more than one group.
  function linkedGroups() {
    const open = openOnes(), byOpen = new Map(open.map(x => [x.id, x]));
    const out = [];
    const dueThenScore = (a, b) => (a.due || '9').localeCompare(b.due || '9') || (b.score || 0) - (a.score || 0);
    for (const g of open.filter(x => x.rel && x.rel.steps_total > 0).sort(dueThenScore)) {
      const steps = (g.rel.links || []).filter(l => l.kind === 'part_of' && l.dir === 'in').map(l => l.other).filter((id, i, a) => a.indexOf(id) === i);
      const closed = steps.filter(id => !byOpen.has(id)).map(id => { const t = byId(id); return t ? view(t) : nameOf(id); }).filter(Boolean);
      const total = g.rel.steps_total, done = total - (g.rel.steps_open || 0);
      out.push({ key: 'linked:g' + g.id, kind: 'goal', rows: [g].concat(steps.filter(id => byOpen.has(id)).map(id => byOpen.get(id))), closed, done, total });
    }
    for (const h of open.filter(x => x.rel && (x.rel.frees_open || []).length && !isWaiting(x))) {
      const rows = [h], seen = new Set([h.id]);
      const walk = t => { for (const id of (t.rel && t.rel.frees_open) || []) { const w = byOpen.get(id); if (!w || seen.has(id)) continue; seen.add(id); rows.push(w); walk(w); } };
      walk(h);
      if (rows.length < 2) continue;
      const late = rows.slice(1).filter(x => x.hard && x.due && fmtDue(x.due).days < 0).sort((a, b) => a.due.localeCompare(b.due))[0];
      out.push({ key: 'linked:w' + h.id, kind: 'waits', rows, late });
    }
    const twins = new Set();
    for (const x of open) for (const s of (x.rel && x.rel.suggestions) || []) {
      if (s.kind !== 'same_as' || twins.has(s.evidence_id) || suggestionStaged(s.evidence_id) || !byOpen.has(s.other)) continue;
      twins.add(s.evidence_id);
      const keep = s.keep != null ? s.keep : s.other, goes = keep === x.id ? s.other : x.id;
      if (!byOpen.has(keep) || !byOpen.has(goes) || keep === goes) continue;
      out.push({ key: 'linked:t' + s.evidence_id, kind: 'twin', rows: [byOpen.get(keep), byOpen.get(goes)], keep, goes, eid: s.evidence_id, why: s.why });
    }
    return out;
  }
  const SOURCE_SAID = { Canvas: 'from Canvas', Plaud: 'from a recording', Mail: 'from mail', Manual: 'made by hand', Ripple: 'suggested after a linked task changed' };
  function twinHtml(g) {
    const cell = x => { const d = fmtDue(x.due), from = SOURCE_SAID[x.source] || (x.source ? 'from ' + x.source : '');
      return `<div class="twt"><div><span class="code">Task-${x.id}</span> <span class="name">${esc(x.name)}</span></div><div class="src">${esc([from, d ? 'due ' + d.label : 'no date'].filter(Boolean).join(', '))}</div></div>`; };
    return `<section class="lgroup twin"><div class="lhead"><span class="lt">Possibly the same task, twice</span><span class="spacer"></span>${g.why ? `<span class="why">${esc(g.why)}</span>` : ''}</div>
      <div class="tw">${cell(g.rows[0])}${cell(g.rows[1])}<div class="twb"><button class="btn small primary" data-twin-merge="${g.goes}:${g.keep}:${g.eid}">Merge into ${g.keep}</button><button class="btn small" data-twin-not="${g.eid}:${g.goes}:${g.keep}">Not the same</button></div></div></section>`;
  }
  const TICK = '<svg role="img" aria-label="Done" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12l5 5 9-10"></path></svg>';
  const CROSS = '<svg role="img" aria-label="Dropped" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><path d="M7 7l10 10"></path><path d="M17 7L7 17"></path></svg>';
  function closedStepHtml(t) {
    const dropped = t.status === 'dropped', when = dayMon(t.completed_at);
    return `<a class="lstep closed${dropped ? ' dropped' : ''}" href="/t/${t.id}" data-lb="${t.id}">${dropped ? CROSS : TICK}<span class="body"><span><span class="code">Task-${t.id}</span> <span class="name">${esc(t.name)}</span></span>${t.outcome ? `<span class="outcome">Outcome: <span>${esc(t.outcome)}</span></span>` : ''}</span><span class="chip ${dropped ? 'dropped' : 'donechip'}">${dropped ? 'dropped' : 'done'}${when ? ' ' + esc(when) : ''}</span></a>`;
  }
  // Steps and waiting tasks are drawn indented: a copy carries `under`, never the row openOnes() returned.
  const under = x => Object.assign({}, x, { under: true });
  function linkedHtml() {
    const gs = linkedGroups();
    if (!gs.length) return '<div class="empty">No linked tasks.</div>';
    return gs.map(g => {
      if (g.kind === 'twin') return twinHtml(g);
      if (g.kind === 'goal') return `<section class="lgroup"><div class="lhead"><span class="lt">Steps of one goal</span><span class="spacer"></span>${stepsBar(g.done, g.total)}<span class="cnt">${g.done} of ${g.total} done</span>${listsSteps(g.rows[0].context) ? `<button class="btn small" data-make-steps="${g.rows[0].id}">Make them tasks</button>` : ''}</div>
        ${row(g.rows[0])}${g.closed.map(closedStepHtml).join('')}${g.rows.slice(1).map(x => row(under(x))).join('')}</section>`;
      const k = g.rows.length - 1, late = g.late && fmtDue(g.late.due);
      return `<section class="lgroup"><div class="lhead"><span class="lt">${k === 1 ? 'One task is holding up another' : `One task is holding up ${k} others`}</span><span class="spacer"></span>${late ? `<span class="late">the waiting task is ${esc(late.days === -1 ? '1d overdue' : late.label)}</span>` : ''}</div>
        ${row(g.rows[0])}${g.rows.slice(1).map(x => row(under(x))).join('')}</section>`;
    }).join('');
  }
  function linkBarHtml() {
    if (!hasLinks()) return '';
    const open = openOnes(), lv = linkView;
    const linked = new Set(); linkedGroups().forEach(g => g.rows.forEach(x => linked.add(x.id)));
    // Ready now hides a waiting task, never a hard-dated one (design §7.4): the server's count, less what the tray closes.
    const views = [['all', 'All', open.length], ['linked', 'Linked', linked.size], ['ready', 'Ready now', ((data.lists || LISTS_NONE).ready || []).filter(openNow).length]];
    return `<div class="linkbar"><div class="seg" role="tablist" aria-label="Show">${views.map(([k, l, n]) => `<button role="tab" data-linkview="${k}" aria-selected="${lv === k}">${l}<span class="n">${n}</span></button>`).join('')}</div>
      <span class="lhint">${lv === 'linked' ? 'Tasks that belong together, shown together.' : 'A badge names the linked task. Click it to jump there.'}</span></div>`;
  }

  // ---------- the opened task (stage 4b): linked tasks, provenance, History ----------
  // GET /api/tasks/<id> is asked only for a task that is open on screen (a desktop row, the page's task) and
  // kept by id. load() marks every entry stale and what is shown stays until the new answer arrives. On
  // arrival the page re-renders, or, while something is typed (typingNow), only the two containers the
  // answer fills are swapped in place, so the box being typed in is never redrawn.
  const detailCache = new Map();     // id → the payload (+ stale: true after a load()), {id, missing: true} on 404, or {id, failed: <message>}
  const detailBusy = new Set();      // ids whose request is in flight
  let detailGen = 0;                 // bumped by load(): an answer to a request sent before it arrives stale
  // `peek` (Review's editor): the task is read without stamping its neighbours as seen, so the card's reason stands.
  async function loadDetail(id, before, peek = false) {
    if (detailBusy.has(id)) return;
    detailBusy.add(id);
    const gen = detailGen, more = before != null;
    let d;
    try {
      const got = await api(`/api/tasks/${id}` + (more ? '?before=' + before : peek ? '?peek=1' : ''));
      if (peek) got.peeked = true;
      const had = detailCache.get(id);
      d = more && had && had.history
        ? Object.assign({}, got, { history: { entries: had.history.entries.concat(got.history.entries), more: got.history.more, next_before: got.history.next_before } })
        : got;
      const t = byId(id); if (!peek && t && t.rel) t.rel.changed = null;      // the server just stamped it: the "updated by" badge goes
    } catch (e) {
      if (e.message === 'signed out' || more) {       // signed out has its own screen; a failed Earlier keeps what is shown
        detailBusy.delete(id);
        if (more && e.message !== 'signed out') toast('Could not load earlier History: ' + e.message);
        return;
      }
      d = e.message === '404' ? { id, missing: true } : { id, failed: e.message };
    }
    detailBusy.delete(id);
    if (gen !== detailGen) d.stale = true;
    detailCache.set(id, d);
    // A task page still saying "Loading…" has no containers to swap (and no box to type in): it is drawn whole.
    typingNow() && document.querySelector(`#panel [data-dhist="${id}"], #panel [data-dlinks="${id}"]`) ? swapDetail(id) : render();
  }
  // Called at the end of render(): fetch what an opened row or the task page needs and has not got (or got
  // before a load()). The task page reads its task from here when no open list holds it.
  function ensureDetails() {
    const ids = PHONE() ? [] : [...ui.open].filter(id => document.querySelector(`#panel .row.open[data-id="${id}"]`));
    if (ui.page !== null) ids.push(ui.page);
    const rv = ui.page === null ? document.querySelector('#panel .review [data-rvedit]') : null;      // Review's editor lists the card's linked tasks
    const peek = rv ? +rv.dataset.rvedit : null;
    if (peek !== null && !ids.includes(peek)) ids.push(peek);
    for (const id of ids) { const d = detailCache.get(id); if ((!d || d.stale || (d.peeked && id !== peek)) && !detailBusy.has(id)) loadDetail(id, undefined, id === peek); }
  }
  const tref = n => `<a class="tref" href="/t/${n}" data-open-task="${n}">Task-${n}</a>`;
  const linkTasks = s => esc(s).replace(/Task-(\d+)/g, (_, n) => tref(n));
  // A date or a timestamp as "Nov 10", in this browser's zone (a date alone is read at noon).
  const monDay = iso => { const s = String(iso || ''); if (!s) return ''; const d = new Date(s.length > 10 ? s : s + 'T12:00:00'); return isNaN(d) ? '' : d.toLocaleDateString([], { month: 'short', day: 'numeric' }); };
  // A stamp's day where the owner is (YYYY-MM-DD), as History's times are local; a bare date is already a day.
  const localDay = iso => { const s = String(iso || ''); if (s.length <= 10) return s; const d = new Date(s); if (isNaN(d)) return s.slice(0, 10); const p = n => String(n).padStart(2, '0'); return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`; };
  const histWhen = iso => { const d = new Date(iso || ''); if (isNaN(d)) return ''; const p = n => String(n).padStart(2, '0'); return `${monDay(iso)} ${p(d.getHours())}:${p(d.getMinutes())}`; };
  function whereHtml(x) {
    return `<section class="dsec"><h4>Where this stands</h4><p class="ctx">${x.context ? esc(x.context) : 'Nothing written yet.'}</p></section>`;
  }
  // ---------- tags (stage 1b): the opened task's kind of work, skills and signals, and a picker per list ----------
  const TAG_WORD = { head: 'Tags', type: 'Kind of work', skill: 'Skills', signal: 'Signals', noneFits: 'None fits', notYet: 'Not tagged yet', fromRecord: 'from the record', byYou: 'set by you', earlier: 'tagged with an earlier version of your lists', noSkills: 'No skills in your list yet. Settings → Stats suggests some.', gone: 'no longer in your list', switch: 'Tag new tasks', switchSub: 'About fifteen minutes after a task arrives, one small Claude run with no tools gives it a kind of work, skills and signals from your lists. You can correct any tag on the task, and History undoes a run; each run\'s cost is in the Log.{run}{month}{bounds} Nothing older is tagged until you tap below.', switchRun: ' About {c_lo} to {c_hi} cents a run at API prices, one run for each recording, mail thread, course or task you add.', switchMonth: ' About {lo} to {hi} a month at your last 30 days\' rate ({n} runs).', switchMonthOne: ' About {lo} to {hi} a month at your last 30 days\' rate (1 run).', switchBounds: ' At most {usd} a day; {n} failed runs rest it until tomorrow.', switchBoundsOne: ' At most {usd} a day; one failed run rests it until tomorrow.', cents: '{n} cents', nums: ['no', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten'], staged: { type: 'kind: {v}', skill: 'skills: {v}', signal: 'signals: {v}', none: 'none' }, history: 'tags: {v}', tagged: '{n} tasks tagged', seed: 'Suggest skills from your finished tasks, about ${lo} to ${hi}', backfill: 'Tag your {n} earlier tasks', oneOrigin: 'One recording, thread or course at a time', mixed: 'Mixed, twenty at a time, by project', mixedWarn: 'Mixed is cheaper. A planted instruction in one task\'s text could then steer the tags of the other tasks in its run, whoever they came from. Signals read by the model stay off your public page until you have checked a sample either way.', est: 'About {runs} runs, ${lo} to ${hi}, about {hours} hours under the hourly cap.', estOne: 'About 1 run, ${lo} to ${hi}, about {hours} hours under the hourly cap.', start: 'Start', running: 'Tagging your earlier tasks: {left} to go.', runningRetag: 'Tagging again ({list}): {left} to go.', runningSeed: 'Suggesting skills from your finished tasks: one run, when the scheduler next looks.', runningBare: 'Tagging your earlier tasks: it goes on by itself.', runningRetagBare: 'Tagging again ({list}): it goes on by itself.', suggestionsN: '{n} suggestions waiting', suggestionsOne: '1 suggestion waiting', asideN: '{n} tasks set aside', reading: 'Reading what tagging can offer…', readFailed: 'What tagging can offer could not be read: {why}', goesOn: 'It goes on by itself: about {runs} runs, about {hours} hours under the hourly cap.', stop: 'Stop', noScheduler: 'This instance runs no scheduler, so nothing here can start a run.', off: 'Tag new tasks is off, so new tasks wait untagged; what you ask for here still runs.', suggestions: 'Suggested for your lists', suggested: '{list}: suggested for {n} tasks from {o} places, in {projects}.', suggestedPlain: '{list}: suggested for {n} tasks from {o} places.', notShown: 'Suggested from work you do not show.', accept: 'Accept', dismiss: 'Dismiss', cancel: 'Cancel', acceptSay: 'Accepting adds this name to your list. Names in your lists can appear on your public page.', name: 'Name', description: 'What it means, for the tagging run', accepted: 'Added to your list: {n} tasks tagged.', older: '{n} tasks were tagged with an earlier version of your lists ({list}).', olderOne: '1 task was tagged with an earlier version of your lists ({list}).', retag: 'Tag them again', aside: 'Set aside after two failed runs', tryAgain: 'Try again', check: 'Check tags', checkSub: 'Forty tasks, about ten minutes. For each list, tap Right or pick what it should be. Your corrections apply as one change you can undo.', right: 'Right', fix: 'Pick what it should be', save: 'Save these answers', close: 'Close', checkDone: '{n} tasks checked, as one change you can undo in History.', checkNone: 'No task to check now.', lastCheck: 'Last checked {when}: kind of work right on {a} of {n}.', lists: { type: 'Kind of work', skill: 'Skill', signal: 'Signal' }, counted: { c_outside: 'Outside deadline', c_own: 'Your own commitment', c_waiting: 'Someone was waiting', c_step: 'A step toward a goal', c_by_hand: 'Captured by hand', c_delivered: 'Delivered', c_short: 'On short notice' } };
  const TAG_LISTS = ['type', 'skill', 'signal'];
  // The names the opened tasks' payloads carry, by list and key: a key with no known name is its own name.
  function tagNames() {
    const out = { type: {}, skill: {}, signal: {} };
    for (const d of detailCache.values()) {
      const ls = d && d.tags && d.tags.lists;
      if (ls) for (const l of TAG_LISTS) for (const e of ls[l] || []) if (e && typeof e.key === 'string') out[l][e.key] = e.name || e.key;
    }
    return out;
  }
  // One list's keys in words: "kind: Writing", "skills: a, b", "signals: none".
  function tagListSaid(list, keys, names) {
    const ks = Array.isArray(keys) ? keys : [];
    const v = ks.length ? ks.map(k => String((names[list] || {})[k] || k)).join(', ') : TAG_WORD.staged.none;
    return (TAG_WORD.staged[list] || '{v}').replace('{v}', () => v);      // a function: a name holding "$&" is drawn as written
  }
  // A staged tag row's words (changeWords): the lists it names, one after another.
  function tagStagedWords(lists) {
    const names = tagNames();
    return TAG_LISTS.filter(l => lists && l in lists).map(l => tagListSaid(l, lists[l], names)).join(' · ');
  }
  // A tag change in History and the Log: "tags: kind: Writing; skills: none".
  function tagsSaid(c) {
    const names = tagNames(), nw = c.new && typeof c.new === 'object' ? c.new : {};
    const parts = TAG_LISTS.filter(l => l in nw).map(l => tagListSaid(l, nw[l], names));
    return TAG_WORD.history.replace('{v}', parts.length ? parts.join('; ') : TAG_WORD.staged.none);
  }
  // A tagging batch in the Log: "12 tasks tagged" (one task: "1 task tagged").
  function tagsTagged(b) {
    const n = new Set((b.changes || []).filter(c => c.field === 'tags' && c.task_id).map(c => c.task_id)).size;
    const w = TAG_WORD.tagged.replace('{n}', n);
    return n === 1 ? w.replace('tasks', 'task') : w;
  }
  // The keys staged for the opened task, by list (a list with no staged row is absent).
  function tagsStaged(id) {
    const out = {};
    for (const l of TAG_LISTS) { const st = staged.get(`${id}:tags:${l}`); if (st && st.op === 'tag' && st.fields && st.fields.lists && Array.isArray(st.fields.lists[l])) out[l] = st.fields.lists[l]; }
    return out;
  }
  // Two key lists name the same set.
  const tagSame = (a, b) => a.length === b.length && a.every(k => b.includes(k));
  // The block: each list's chips (staged keys in place of the server's), then a picker per list from the payload's lists. Pure.
  function tagsHtml(x, t, st) {
    if (!t || !t.lists || !t.now) return '';
    const id = x.id, sg = st || {}, w = TAG_WORD;
    const parts = TAG_LISTS.map(l => {
      const entries = Array.isArray(t.lists[l]) ? t.lists[l] : [], now = t.now[l] || { keys: [], set: false }, gone = ((t.gone || {})[l] || []);
      const names = {}; for (const e of entries) names[e.key] = e.name || e.key;
      const cur = l in sg ? sg[l] : (now.keys || []);
      const chips = cur.map(k => `<span class="chip tagchip ${l === 'type' ? 'tagtype' : 'tagsmall'}" data-tag-chip="${esc(l)}:${esc(k)}">${esc(names[k] || k)}</span>`)
        .concat(l in sg ? [] : gone.map(k => `<span class="chip tagchip tagsmall gone" data-tag-chip="${esc(l)}:${esc(k)}" title="${esc(w.gone)}"><s>${esc(k)}</s></span>`));
      const notes = [];
      if (l in sg) notes.push('<span class="chip staged">staged</span>');
      else if (!now.set) notes.push(`<span class="hint">${esc(w.notYet)}</span>`);
      else {
        if (now.by === 'owner') notes.push(`<span class="hint">${esc(w.byYou)}</span>`);
        if (now.earlier) notes.push(`<span class="hint">${esc(w.earlier)}</span>`);
      }
      let picker;
      if (!entries.length) picker = l === 'skill' ? `<p class="hint">${esc(w.noSkills)}</p>` : '';
      else if (l === 'type') picker = `<select data-tag-pick="${id}|type" aria-label="${esc(w.type)}"><option value=""${cur.length ? '' : ' selected'}>${esc(w.noneFits)}</option>${entries.map(e => `<option value="${esc(e.key)}"${cur.includes(e.key) ? ' selected' : ''}>${esc(e.name || e.key)}</option>`).join('')}</select>`;
      else picker = `<div class="tagpick">${entries.map(e => `<label class="tagopt"><input type="checkbox" data-tag-pick="${id}|${l}" value="${esc(e.key)}"${cur.includes(e.key) ? ' checked' : ''}> ${esc(e.name || e.key)}</label>`).join('')}</div>`;
      return `<div class="tagrow" data-tag-list="${l}"><div class="taghead"><b>${esc(w[l])}</b> ${notes.join(' ')}</div><div class="tagchips">${chips.join('')}</div>${picker}</div>`;
    });
    // 1b, Task 6: the counted signals (get_one's `counted`, read from the record): muted chips, never a picker, a key with no word left out
    const counted = (Array.isArray(t.counted) ? t.counted : []).filter(k => w.counted && Object.prototype.hasOwnProperty.call(w.counted, k));
    const rec = counted.length ? `<div class="tagrow tagrec" data-tag-list="counted"><div class="taghead"><b>${esc(w.signal)}</b> <span class="hint">${esc(w.fromRecord)}</span></div><div class="tagchips">${counted.map(k => `<span class="chip tagchip tagsmall tagrec" data-tag-counted="${esc(k)}">${esc(w.counted[k])}</span>`).join('')}</div></div>` : '';
    return `<section class="dsec tags" data-tags="${id}"><h4>${esc(w.head)}</h4>${parts.join('')}${rec}</section>`;
  }
  // A pick: the list's keys as now chosen, staged under "<id>:tags:<list>", or the row taken out when they are the server's again.
  function tagPick(el) {
    const [ids, list] = String(el.dataset.tagPick || '').split('|'), id = +ids, d = detailCache.get(id);
    if (!d || !d.tags || !TAG_LISTS.includes(list)) return;
    let keys;
    if (el.tagName === 'SELECT') keys = el.value ? [el.value] : [];
    else keys = [...document.querySelectorAll(`[data-tag-pick="${ids}|${list}"]`)].filter(c => c.checked).map(c => c.value);
    const key = `${id}:tags:${list}`, server = ((d.tags.now || {})[list] || {}).keys || [];
    if (tagSame(keys, server)) { const e = staged.get(key); staged.delete(key); chipLeft(e, false); persistStaged(); render(); return; }
    stageChange({ task_id: id, op: 'tag', fields: { lists: { [list]: keys } } }, '');
    toast('Tags staged · press Apply in the tray');
  }
  // The content of [data-dlinks]: what only the task's own payload knows. Nothing before it arrives.
  function detailAsyncHtml(id, noTags) {
    const d = detailCache.get(id);
    if (!d || d.missing || d.failed) return '';
    return rewrittenHtml(d) + (noTags ? '' : tagsHtml(d, d.tags, tagsStaged(id))) + linkedListHtml(d) + nearbyHtml(d) + taskHandoffsHtml(d)
      + (noTags || !d.highlight || typeof d.highlight !== 'object' ? '' : taskHighlightHtml(d, PUBLIC_WORD, pub.msg['task:' + d.id]));      // stats stage 2: get_one's highlight (left out under peek)
  }
  // When the text was last rewritten by a run another task set off. An undone rewrite is not the text any more.
  function rewrittenHtml(d) {
    const e = ((d.history || {}).entries || []).find(e => e.field === 'context' && !e.undone);
    const from = e && !rippleNoted(e, d.id) && e.cause && Array.isArray(e.cause.from) ? e.cause.from[0] : null;      // a note is not a rewrite
    if (!Number.isInteger(from)) return '';
    return `<p class="rewritten">Rewritten ${esc(monDay(e.at))} after ${tref(from)}. Earlier versions are in History.</p>`;
  }
  const LINK_KIND = { part_of: { out: 'part of', in: 'step' }, waits_on: { out: 'waits on', in: 'frees' }, same_as: { out: 'merged into', in: 'merged from' } };
  // An open task's step and waiting links each have Remove beside the entry (never inside its link), staging an
  // unlink; a staged removal is drawn struck through. A merge is undone in History, not here (stage 6).
  function linkedListHtml(d) {
    const rs = d.relations || [];
    if (!rs.length) return '';
    return `<section class="dsec"><h4>Linked tasks</h4>${rs.map(r => {
      const entry = linkedEntryHtml(r);
      if (d.status !== 'open' || !['part_of', 'waits_on'].includes(r.kind) || !(r.other || {}).id) return entry;
      const src = r.dir === 'out' ? d.id : r.other.id, dst = r.dir === 'out' ? r.other.id : d.id, st = staged.get(relKey(src, r.kind, dst));
      if (st && st.op === 'unlink') return `<div class="lkrow">${entry.replace('class="lk', 'class="lk removing')}<span class="chip staged">removal staged</span></div>`;
      return `<div class="lkrow">${entry}<button class="btn small rm" data-unlink="${src}|${r.kind}|${dst}">Remove</button></div>`;
    }).join('')}</section>`;
  }
  function linkedEntryHtml(r) {
    const o = r.other || {}, closed = o.status !== 'open';
    const kind = r.kind === 'waits_on' && r.dir === 'out' && closed ? 'waited on' : (LINK_KIND[r.kind] || {})[r.dir] || r.kind;
    let state;
    if (closed) state = `${o.status}${o.completed_at ? ' ' + monDay(o.completed_at) : ''}${o.outcome ? ': ' + o.outcome : ''}`;
    else {
      const g = byId(o.id), due = fmtDue(o.due), steps = g && g.rel && g.rel.steps_total > 0 ? g.rel : null;
      state = 'open' + (steps ? `, ${steps.steps_total - (steps.steps_open || 0)} of ${steps.steps_total} steps done` : '') + (due ? `, due ${due.label}` : '');
    }
    return `<a class="lk${closed ? ' closed' : ''}" href="/t/${o.id}" data-open-task="${o.id}"><span class="k">${esc(kind)}</span><span class="b"><span><span class="code">Task-${o.id}</span> <span class="name">${esc(o.name)}</span></span><span class="s">${esc(state)}</span></span></a>`;
  }
  // Provenance (design §4): tasks that share a recording or a mail thread, one line per place; never a link.
  function nearbyHtml(d) {
    const places = new Map();
    for (const n of d.nearby || []) {
      const k = n.via + '\n' + (n.label || '');
      if (!places.has(k)) places.set(k, { via: n.via, label: n.label, ids: [] });
      places.get(k).ids.push(n.id);
    }
    if (!places.size) return '';
    const lines = [...places.values()].map(p => `Same ${esc(p.via)}${p.label ? ` “${esc(p.label)}”` : ''} as ${p.ids.map(tref).join(', ')}.`);
    lines[lines.length - 1] += ' Shown for context, not a link.';
    return `<section class="dsec"><h4>Came from the same place</h4>${lines.map(l => `<p class="near">${l}</p>`).join('')}</section>`;
  }
  // A review batch applied through the connector or a skill (spoken Review, design 7.6): its cause's `applied_by`
  // (the page's Apply writes "page"); `staged_by` counts the rows each origin staged.
  // Claude's own origins and appliers: the connector, a skill, and an aloud session's assistant (Review aloud, design 5.1);
  // `said` (the owner's word, matched in Python) is his, as a tap is.
  const CLAUDE_ORIGINS = ['connector', 'skill', 'assistant'];
  const throughClaude = cause => !!cause && CLAUDE_ORIGINS.includes(cause.applied_by);
  const saidToClaude = cause => !!cause && !!cause.staged_by && CLAUDE_ORIGINS.some(o => !!cause.staged_by[o]);
  // The Log's chip of a review batch applied through Claude: the Timeline's narrow column says "through Claude".
  const batchWho = (b, narrow) => b.source === 'review' && throughClaude(b.cause) ? (narrow ? 'through Claude' : 'you, through Claude') : '';
  // Who made a change, from its batch's source.
  const WHO = { ui: 'you', review: 'you', command: 'you', automation: 'automatic', planner: 'planner', plaud: 'a recording', mail: 'mail', canvas: 'Canvas',
    connector: 'a connector', skill: 'Claude Code', chat: 'chat', ntfy: 'a reminder', import: 'import', assistant: 'Claude, in Review aloud', said: 'you, aloud' };
  // Plain text: History draws it through linkTasks (escaped, then each Task-N a link), as every other Task-N there.
  function whoText(e) {
    if (e.source === 'ripple') { const f = e.cause && Array.isArray(e.cause.from) ? e.cause.from[0] : null; return { text: Number.isInteger(f) ? `ripple from Task-${f}` : 'ripple', cls: 'chg' }; }
    if (e.source === 'review' && throughClaude(e.cause)) return { text: 'you, through Claude', cls: 'you' };
    const text = WHO[e.source] || String(e.source || '');
    return { text, cls: text === 'you' ? 'you' : '' };
  }
  const HIST_QUIET = new Set(['completed_at', 'closed_by', 'due_is_datetime', 'last_reviewed_at', 'close_on_sent_to']);
  const textOf = v => v == null ? '' : String(v);
  const isAppend = e => textOf(e.new) !== '' && textOf(e.new).startsWith(textOf(e.old));
  // A ripple only rewrites a text, and a rewrite its guard refused became a note (cause.noted): it says which
  // itself, so a rewrite of an empty text is not read as a note.
  const rippleNoted = (e, selfId) => e.source === 'ripple' && !!(e.cause && Array.isArray(e.cause.noted) && e.cause.noted.includes(selfId));
  const isNote = (e, selfId) => e.source === 'ripple' ? rippleNoted(e, selfId) : isAppend(e);
  // One History line, as HTML (task numbers are links). A link entry names the other task, seen from this one.
  const LINK_SAID = {
    'out waits_on': ['Now waits on {T}.', 'No longer waits on {T}.'], 'in waits_on': ['Now frees {T}.', 'No longer frees {T}.'],
    'out part_of': ['Linked as part of {T}.', 'No longer part of {T}.'], 'in part_of': ['{T} linked as a step.', '{T} is no longer a step.'],
    'out same_as': ['Merged into {T}.', 'No longer merged into {T}.'], 'in same_as': ['{T} merged into this task.', '{T} is no longer merged into this task.'] };
  const VERDICT_SAID = { applied: 'Suggestion accepted.', dismissed: 'Suggestion dismissed.', reviewed: 'Suggestion seen.', staged: 'Suggestion staged.' };
  // A ripple's rewrite that the guard refused (design §8.3) became a dated note; History says why.
  const NOTED_SAID = ' (the ripple\'s rewrite was not applied — it was empty, too long, or would have lost a link or a task reference — so its reason was added as a note)';
  // A change that gives its own reason (ripple.TOO_LONG: "the text is too long to rewrite safely, so a note was added",
  // in its Why line) is not given a second, different one.
  const notedSaid = e => /too long to rewrite safely/i.test(String(e.note || '')) ? '' : NOTED_SAID;
  function historyWords(e, selfId) {
    const v = e.new, o = e.old;
    if (e.field === 'link') {
      const l = (v != null ? v : o) || {}, said = LINK_SAID[`${l.dir} ${l.kind}`];
      if (said && Number.isInteger(l.other) && l.other !== selfId) return said[v != null ? 0 : 1].replace('{T}', tref(l.other));
    }
    if (e.field === 'context' && isNote(e, selfId)) return `Note added: “${linkTasks(textOf(v).slice(textOf(o).length).trim())}”` + (rippleNoted(e, selfId) ? notedSaid(e) : '');
    if (e.field === 'context') return 'Text rewritten.';
    if (e.field === 'name') return 'Renamed.';
    if (e.field === 'outcome') return `Outcome: “${linkTasks(textOf(v))}”`;
    if (e.field === 'evidence' && VERDICT_SAID[(v || {}).verdict]) return VERDICT_SAID[v.verdict];
    if (e.field === 'created') return 'Created.';
    if (e.field === 'tags') return esc(tagsSaid(e).replace(/^./, ch => ch.toUpperCase()) + '.');
    const s = fieldSaid(e);
    return esc(s.charAt(0).toUpperCase() + s.slice(1) + '.');
  }
  function diffHtml(e, selfId) {
    if (!['context', 'name', 'why_now'].includes(e.field) || (e.field === 'context' ? isNote(e, selfId) : isAppend(e))) return '';
    return beforeAfter(e.old, e.new);
  }
  // The content of [data-dhist]: one entry per batch, newest first, with its Undo.
  function historyHtml(id) {
    const d = detailCache.get(id);
    const head = '<div class="hhead"><h4>History</h4><span class="spacer"></span><span class="hint">how this task got to where it is</span></div>';
    if (!d) return head + '<p class="hint">Loading History…</p>';
    if (d.missing || d.failed) return head + `<p class="hint">Could not load History (${esc(d.missing ? '404' : d.failed)}).</p>`;
    const h = d.history || { entries: [] }, groups = [];
    for (const e of h.entries) { const g = groups[groups.length - 1]; if (g && g[0].batch_id === e.batch_id) g.push(e); else groups.push([e]); }
    const items = groups.map(g => {
      const e0 = g[0], who = whoText(e0), shown = g.filter(e => !HIST_QUIET.has(e.field));
      const undo = e0.undone ? '<span class="chip">undone</span>'
        : `<button class="btn small" data-hist-undo="${e0.batch_id}">${e0.batch_tasks > 1 ? `Undo all ${e0.batch_changes} changes made together` : 'Undo'}</button>`;
      const lines = shown.length ? shown.map(e => `<div class="hl">${historyWords(e, id)}${e.note ? ` <span class="why">Why: ${linkTasks(e.note)}</span>` : ''}</div>${diffHtml(e, id)}`).join('')
        : '<div class="hl">Reviewed, kept as it is.</div>';
      // A ripple whose cause was undone after its text was edited stays (batches.undo): said, with this Undo.
      const causeUndone = e0.source === 'ripple' && !!(e0.cause && e0.cause.cause_undone_at);
      const kept = causeUndone && !e0.undone ? '<div class="hl kept">Its cause was undone; this was kept because the text changed after. Undo it here if it no longer fits.</div>' : '';
      return `<div class="hitem${e0.undone ? ' undone' : ''}"><div class="hh"><span class="when">${esc(histWhen(e0.at))}</span><span class="who ${who.cls}">${linkTasks(who.text)}</span>${causeUndone ? '<span class="chip causechip">cause undone</span>' : ''}<span class="spacer"></span>${undo}</div>${lines}${kept}</div>`;
    }).join('');
    return head + (items ? `<div class="hlist">${items}</div>` : '<p class="hint">Nothing has changed since it was created.</p>')
      + (h.more ? `<button class="btn small" data-hist-more="${id}">Earlier</button>` : '');
  }
  // In place, while something is typed: the two containers, and the task's link badges (its "updated by"
  // badge goes once the answer has stamped it; a phone's "N more links" counts one fewer).
  function swapDetail(id) {
    document.querySelectorAll(`#panel [data-dlinks="${id}"]`).forEach(el => { el.innerHTML = detailAsyncHtml(id, !!el.closest('[data-rvedit], [data-fdetail]')); wireDetail(el); });
    document.querySelectorAll(`#panel [data-dhist="${id}"]`).forEach(el => { el.innerHTML = historyHtml(id); wireDetail(el); });
    document.querySelectorAll(`#panel [data-dfind="${id}"]`).forEach(el => { el.innerHTML = taskFindingsHtml(id); wireCards(el); });      // stage 4: the task's findings
    const t = byId(id);
    if (t) document.querySelectorAll(`#panel [data-lbs="${id}"]`).forEach(el => { el.innerHTML = linkChipsHtml(view(t)); wireBadges(el); });
  }
  function wireDetail(root) {
    root.querySelectorAll('[data-open-task]').forEach(a => a.onclick = e => { e.preventDefault(); goFromPage(+a.dataset.openTask); });
    root.querySelectorAll('[data-hist-undo]').forEach(b => b.onclick = async () => {
      const id = +b.closest('[data-dhist]').dataset.dhist;
      b.disabled = true;
      let res;
      try { res = await undoBatch(+b.dataset.histUndo); } catch (e) { b.disabled = false; toast('Undo failed: ' + e.message); return; }
      toast(undoSaid(res));
      const d = detailCache.get(id); if (d) d.stale = true;
      logData = null;
      await load();
    });
    root.querySelectorAll('[data-hist-more]').forEach(b => b.onclick = () => { const id = +b.dataset.histMore, d = detailCache.get(id); if (d && d.history) loadDetail(id, d.history.next_before); });
    root.querySelectorAll('[data-tag-pick]').forEach(el => el.onchange = () => tagPick(el));
    root.querySelectorAll('[data-unlink]').forEach(b => b.onclick = () => {      // Linked tasks' Remove (stage 6)
      const [src, kind, dst] = b.dataset.unlink.split('|');
      stageChange({ task_id: +src, op: 'unlink', fields: { kind, other: +dst } }, '');
      toast('Removal staged · press Apply in the tray');
    });
  }

  // ---------- rendering ----------
  function render() {
    document.body.classList.toggle('page-on', ui.page !== null || ui.card !== null);      // before measuring: the page hides the bar on a phone
    const bar = document.querySelector('header.bar'); if (bar) document.documentElement.style.setProperty('--bar-h', bar.offsetHeight + 'px');
    renderRail();
    const p = document.getElementById('panel');
    const fns = { today: renderToday, timeline: renderTimeline, projects: renderProjects, review: renderReview, search: renderSearch, stats: renderStats, chat: renderChat, log: renderLog, settings: settingsPage };
    const held = heldDraftBox(p);
    taskPlacesDrawn.clear(); editorsDrawn.clear();
    if (ui.tab !== 'review' || ui.page !== null) stopFollow();      // renderReview starts it again
    // Review aloud: leaving Review ends the session; a task page over Review pauses it (Resume is a tap). A session in Assist
    // mode is neither: its bar follows to every tab (Ruling 11: the mode decides, not the page token); its stopped sentence
    // and Start again stay off Review (aloud.again: a session lost or stopped in Assist mode).
    if (ui.tab !== 'review') { if (aloudOn() && aloudMode() !== 'assist') aloudStop('left'); if (aloud.again !== 'assist') aloud.lost = ''; }
    else if (ui.page !== null && aloudMode() !== 'assist') aloudPause('page');
    // Off Settings: a sample still playing stops, and the voices are asked again the next time it opens.
    if (ui.tab !== 'settings') { aloudSampleStop(); aloud.voices = null; aloud.sampleMsg = ''; }
    if (ui.tab !== 'settings' || ui.page !== null || ui.card !== null) hoffMore.setOpen = false;      // 2026-11-26: Settings left, so its next opening checks the machines again
    p.innerHTML = ui.card !== null ? cardsSection('page') : ui.page !== null ? taskPageHtml() : starterHtml() + pendingHtml() + fns[ui.tab]();
    // The focus mark on the copy j / k reached, not on every copy of a task drawn twice
    const rowsNow = [...p.querySelectorAll('.row')];
    if (ui.focusAt != null && rowsNow[ui.focusAt] && +rowsNow[ui.focusAt].dataset.id === ui.focus) rowsNow.forEach((r, n) => { if (n !== ui.focusAt) r.classList.remove('focus'); });
    // An opened task drawn twice (Timeline may list it in two sections) shows its details on the first copy only, which
    // also holds its conversation (taskPlacesDrawn): two copies doubled every button and every id inside them.
    const openSeen = new Set();
    rowsNow.forEach(r => { if (!r.classList.contains('open')) return; const id = r.dataset.id; if (openSeen.has(id)) { r.classList.remove('open'); const d = r.querySelector(':scope > .details'); if (d) d.innerHTML = ''; } else openSeen.add(id); });
    restoreDraftBox(held);
    p.querySelectorAll('textarea.grow').forEach(grow);
    document.querySelectorAll('#tabs button').forEach(b => { b.setAttribute('aria-selected', b.dataset.tab === ui.tab); if (b.dataset.tab === ui.tab && PHONE() && b.scrollIntoView) b.scrollIntoView({ block: 'nearest', inline: 'center' }); });
    document.getElementById('n-today').textContent = openOnes().filter(x => x.due && fmtDue(x.due).days <= 1).length || '';
    showCount();
    renderRemind();
    renderTray();
    renderSheet();
    bottomRule();
    aloudBar();
    wire();
    ensureDetails();
    settingsNavLook(true);      // Settings' menu: the sections on the screen after this draw (2026-11-26); nothing off Settings
    voiceGuideControl();      // the header's What can I say? (stage 5, Task 7)
  }
  // On a phone one thing sits at the bottom (stage 6): the tray, the short bar, the task page's bar, Review's
  // decisions, or else, on a list tab, the round New task button.
  function bottomRule() {
    document.body.classList.toggle('fab-on', PHONE() && LIST_TABS.includes(ui.tab) && ui.page === null && !staged.size && !ui.sel.size && !ui.sheet);
  }
  function starterHtml() {
    if (!(settings && settings.starter)) return '';
    return `<div class="starter" role="status"><b>Starter settings in use.</b> <span>Factotum is running on config/factotum.starter.yaml, not a file of your own.</span> ${ui.tab !== 'settings' ? '<button class="btn small" data-starter-help>How to make it your own</button>' : ''}</div>`;
  }
  function pendingHtml() {
    if (!pending.length) return '';
    return pending.map(p => `<div class="pending" data-pending="${p.id}"><div class="phead"><span class="chip top">${p.source === 'connector' ? 'Staged by Claude' : 'Staged by Claude Code'}</span><b>${esc(p.label || '')}</b><span class="hint" style="margin:0">${new Date(p.created_at).toLocaleString([], { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })}</span></div>
      <div class="plist">${p.changes.map(c => { const t = byId(c.task_id);
        if (c.op === 'create') return `<span class="chip">new task: ${esc(String((c.fields || {}).name || '').slice(0, 60))}${(c.fields || {}).due ? ' · due ' + esc(String(c.fields.due)) : ''}${(c.reminders || []).length ? ` · ${c.reminders.length} reminder${c.reminders.length === 1 ? '' : 's'}` : ''}${c.watch_sent_to ? ' · closes when mail to ' + esc(c.watch_sent_to) + ' is sent' : ''}</span>`;
        return `<span class="chip">Task-${c.task_id}${t ? ' ' + esc(t.name.slice(0, 40)) : ''} · ${esc(changeWords(c) || (c.op === 'watch_sent' ? 'close when mail' + ((c.fields || {}).to ? ' to ' + c.fields.to : '') + ' is sent' : c.op === 'set' ? Object.entries(c.fields || {}).filter(([k]) => k !== 'due_is_datetime').map(([k, v]) => `${k} ${v === null ? 'cleared' : String(v).slice(0, 40)}`).join(', ') : c.op === 'add_reminder' ? 'remind ' + fmtWhen(c.fields.fire_at) : c.op))}</span>`; }).join('')}</div>
      <div class="pact"><button class="btn small primary" data-pending-apply="${p.id}">Apply ${p.changes.length} change${p.changes.length === 1 ? '' : 's'}</button><button class="btn small" data-pending-dismiss="${p.id}">Dismiss</button></div></div>`).join('');
  }
  function renderRail() {
    const top = topList();
    topPos = new Map(top.map((x, i) => [x.id, i + 1]));
    const rail = document.getElementById('rail');
    rail.classList.toggle('collapsed', !ui.railOpen);
    document.querySelector('main').classList.toggle('rail-min', !ui.railOpen);
    // One tile per item: its rank, the name on up to three lines, then code, project and date. Folded,
    // only the rank is left (ringed red or amber by the date), and it still takes a click.
    rail.innerHTML = `<h2 id="rail-head" title="${ui.railOpen ? 'Fold the Top list' : 'Unfold the Top list'}"><span class="lbl">Top <span>${top.length} of ${data.top_cap}</span></span><button class="tog" aria-expanded="${ui.railOpen}" aria-label="${ui.railOpen ? 'Fold the Top list' : 'Unfold the Top list'}"></button></h2>
      <ol id="rail-list">${top.map((x, i) => { const d = fmtDue(x.due); const u = d ? (d.days < 0 ? 'crit' : d.days <= 1 ? 'warn' : '') : '';
        return `<li draggable="true" tabindex="0" role="button" data-id="${x.id}" class="${u}" title="${esc(x.name)}${d ? ' · ' + d.label : ''} — click to go to it, double-click to open its details"><span class="rank">${i + 1}</span><span class="tb"><span class="t">${esc(x.name)}</span><span class="m"><span class="code">Task-${x.id}</span><span>${esc(x.project || '—')}</span><span class="due ${u}">${d ? d.label + (x.hard ? ' · hard' : '') : 'no date'}</span></span></span></li>`; }).join('')}</ol>
      <div class="drop" id="rail-drop">Drag a row here, or press <b>t</b></div>`;
    document.getElementById('rail-head').onclick = () => { ui.railOpen = !ui.railOpen; try { localStorage.setItem('factotum.rail', ui.railOpen ? '1' : '0'); } catch (_) {} renderRail(); wireRail(); };
  }
  // Where a task's row is: this tab if it lists it, else Today, else Timeline (which lists every
  // open task). The section is unfolded, the row focused, scrolled to and flashed; `expand` opens its details.
  function groupsOf(tab) {
    if ((tab === 'today' || tab === 'timeline') && effectiveLinkView() === 'linked') return linkedGroups();
    return tab === 'today' ? todayGroups().groups : tab === 'timeline' ? timelineGroups() : tab === 'projects' ? projectGroups().map(([p, rows]) => ({ key: 'projects:' + p, rows })) : [];
  }
  // The list (this tab, else Today, else Timeline) and section that draws the task's row, or null.
  function findRow(id) {
    const tabs = [ui.tab, 'today', 'timeline'].filter((t, i, a) => ['today', 'timeline', 'projects'].includes(t) && a.indexOf(t) === i);
    for (const tab of tabs) { const g = groupsOf(tab).find(g => g.kind !== 'twin' && g.rows.some(r => r.id === id)); if (g) return { tab, key: g.key }; }      // a twin card draws no rows to scroll to
    return null;
  }
  // Some list draws the task's row once the link filter is All.
  function listed(id) {
    const was = linkView; linkView = 'all';
    try { return !!findRow(id); } finally { linkView = was; }
  }
  // `replace` (only when opening at /t/<id>) swaps the address instead of pushing the tab's: a /timeline
  // pushed above /t/<id> would let Back return there, jump and push again, so Back could never leave.
  // Returns 'row', or 'page' when no list holds the task (closed, merged, missing): its page opens instead.
  function jumpTo(id, expand, replace = false) {
    if (expand && PHONE()) { openTask(id); return 'page'; }      // a phone opens the task page instead (a Top tile's double-tap)
    let hit = findRow(id);
    if (!hit && linkView !== 'all') {      // filtered out by Linked or Ready now: All shows it (the choice stays when All does not either)
      const was = linkView; linkView = 'all';
      hit = findRow(id);
      if (hit) setLinkView('all'); else linkView = was;
    }
    if (!hit) { openPage(id, !replace); return 'page'; }
    const from = ui.tab, wasPage = ui.page !== null;
    ui.page = null;      // a desktop's task page gives way to the row
    if (folded(hit.key, hit.tab === 'projects')) setFold(hit.key, false);
    ui.tab = hit.tab; ui.focus = id; if (expand) ui.open.add(id);
    if (from !== hit.tab || wasPage) setAddress(addressOf(hit.tab), replace);
    render();
    const el = document.querySelector(`#panel .row[data-id="${id}"]`);
    if (el) { el.scrollIntoView({ block: 'center', behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' }); el.classList.add('flash'); }
    if (hit.tab === 'timeline' && from !== 'timeline') toast(`Task-${id} is not on Today · shown in Timeline`);
    return 'row';
  }
  // What a prompt carries: the selected rows; on the list tabs, the focused row when nothing is
  // selected. In Chat only what is attached there, so a thread can start with nothing at all.
  function attachedIds() { return ui.sel.size ? [...ui.sel] : (ui.tab !== 'chat' && ui.focus ? [ui.focus] : []); }
  function grow(el) { el.style.height = 'auto'; el.style.height = Math.min(el.scrollHeight + 2, 260) + 'px'; }
  // Open tasks matching what is typed in Chat's "attach a task" box: a number, or every word of the name.
  function pickMatches() { return matchOpen(draft.pick, ui.sel); }
  // Open tasks matching a typed number or words, leaving out `exclude` (shared with the task picker, stage 6).
  function matchOpen(text, exclude) {
    const q = (text || '').trim().toLowerCase(); if (!q) return [];
    const num = /^(task[-\s]?)?\d+$/.test(q) ? q.replace(/\D/g, '') : null, words = q.split(/\s+/);
    return openOnes().filter(x => !exclude.has(x.id) && (num ? String(x.id).startsWith(num) : words.every(w => (x.name + ' ' + (x.project || '')).toLowerCase().includes(w))))
      .sort((a, b) => num ? (String(b.id) === num) - (String(a.id) === num) || a.id - b.id : (b.score || 0) - (a.score || 0)).slice(0, 8);     // the exact number first
  }
  function chatAttach() {
    const ids = attachedIds();
    const chips = ids.map(id => { const t = byId(id); return `<span class="chip att" title="${esc(t ? t.name : '')}">Task-${id}${t ? ` <span class="nm">${esc(t.name)}</span>` : ''}<button data-detach="${id}" aria-label="Remove Task-${id} from this prompt">×</button></span>`; }).join('');
    const hits = ui.pickOpen ? pickMatches() : [];
    return `<div class="attach">${ids.length ? chips : '<span>No tasks attached</span>'}
        <button class="btn small" id="chat-pick-open" aria-expanded="${!!ui.pickOpen}">+ Attach a task</button>${ids.length > 1 ? '<button class="btn small" id="chat-detach-all">Remove all</button>' : ''}</div>
      ${ui.pickOpen ? `<div class="pick"><input id="chat-pick" value="${esc(draft.pick)}" placeholder="A task number, or words from its name" aria-label="Find a task to attach" autocomplete="off">
        <div class="hits">${hits.map(x => { const d = fmtDue(x.due); return `<button data-pick="${x.id}"><span class="code">Task-${x.id}</span> <span class="nm">${esc(x.name)}</span><span class="chip proj">${esc(x.project || '—')}</span>${d ? `<span class="chip">${d.label}</span>` : ''}</button>`; }).join('') || (draft.pick.trim() ? '<div class="hint">No open task matches.</div>' : '')}</div></div>` : ''}`;
  }
  // Mail is on (settings not loaded yet: as if it were): the mail buttons and words show only then.
  const mailOn = () => !settings || !!settings.effective['sources.mail.enabled'];
  // What Refresh sweeps, in words: only the inputs that are on (settings not loaded yet: all four).
  function sweepsSaid() {
    const e = settings && settings.effective;
    const s = [['sources.mail.enabled', 'mail'], ['sources.canvas.enabled', 'Canvas'], ['sources.calendar.enabled', 'the calendar'], ['sources.slack.enabled', 'Slack']].filter(([k]) => !e || e[k]).map(([, w]) => w);
    return s.length > 1 ? s.slice(0, -1).join(', ') + ' and ' + s[s.length - 1] : s[0] || '';
  }
  // What a chat prompt can ask about: mail and calendar only when their input is on (settings not loaded yet: all three).
  function chatTopics() {
    const eff = settings && settings.effective;
    const t = ['tasks'].concat(!eff || eff['sources.mail.enabled'] ? ['mail'] : [], !eff || eff['sources.calendar.enabled'] ? ['calendar'] : []);
    return 'your ' + (t.length > 1 ? t.slice(0, -1).join(', ') + ' or ' + t[t.length - 1] : t[0]);
  }
  function composer() {
    const ids = attachedIds(), inChat = ui.tab === 'chat';
    const ask = inChat ? 'Ask about ' + chatTopics() : '';
    const ph = inChat ? (TOUCH() ? ask : ask + ' · Enter sends, Shift+Enter starts a new line')
      : PHONE() ? 'done 389 · push 364 fri · or ask Claude' : 'Command: done 389 392 · push 364 fri · nodue 364 · top 23 · longterm 38 · or ask Claude in plain words';
    const box = `<div class="cmd"><textarea id="cmd" class="grow" rows="1" placeholder="${ph}" aria-label="Prompt or command">${esc(draft.cmd)}</textarea><button class="btn primary" id="cmd-go" ${inChat && chat.busy ? 'disabled' : ''}>Send</button></div>`;
    if (inChat) return `<div class="composer">${chatAttach()}${box}</div>`;       // no row hints and no bulk bar here: there are no rows
    const phone = PHONE();      // a tap opens the task page there; the tick box selects
    return `${handBarHtml()}${findHtml()}${ui.newOpen && !phone ? newLineHtml() : ''}<div class="composer"><div class="attach">${ids.length ? 'Attached: ' + ids.map(id => `<span class="chip">Task-${id}</span>`).join('') : phone ? 'Nothing attached · tick a row to attach it' : 'Nothing attached · tap a row to attach it'}</div>
      ${box}<div data-add-prev="cmd">${addPreviewHtml('cmd')}</div>
      <p class="hint keys">Tap a row to select it (the bulk bar appears) · <kbd>j</kbd><kbd>k</kbd> move · <kbd>d</kbd> done · <kbd>x</kbd> drop · <kbd>s</kbd> snooze · <kbd>t</kbd> top · <kbd>l</kbd> long-term · <kbd>e</kbd> details · double-click a row for details · <kbd>Esc</kbd> deselect</p>
      <p class="hint touch">${phone ? 'Tap a row to open it · tick the box to select it' : 'Tap a row to select it · double-tap or ▸ for details'}</p></div>
      ${bulkBarHtml()}`;
  }
  // The bar that acts on the ticked rows (the list tabs and Search): a phone's short one, a desktop's full one.
  function bulkBarHtml() {
    return PHONE() ? shortBar() : `<div class="bulk" id="bulk"><b id="bulk-n"></b> selected
        <button class="btn small" data-bulk="done">Done</button><button class="btn small" data-bulk="drop">Drop</button>
        <button class="btn small" data-bulk="snooze">Snooze to tomorrow</button>
        <span class="remform"><input type="date" id="bulk-date" aria-label="Due date">${softHardHtml('data-bulk-hard', ui.bulkHard)}<span class="hint shkeep">${PLAN_WORD.keepEach}</span><button class="btn small" data-bulk="setdue">Set due</button><button class="btn small" data-bulk="cleardue">Remove due date</button></span>
        <button class="btn small" data-bulk="top">Pin to Top</button><button class="btn small" data-bulk="longterm">Long-term</button>${ui.sel.size === 2 ? `<button class="btn small" data-bulk="link" aria-expanded="${ui.bulkLink}">Link</button>` : ''}
        <span class="spacer"></span><button class="btn small" data-bulk="clear">Clear</button>${bulkLinkHtml()}</div>`;
  }
  // The phone's bulk bar: one line (Done, Drop, Snooze, More, ✕) that takes the tray's place at the
  // bottom while rows are selected; More opens a second line with the rest of desktop's actions.
  function shortBar() {
    return `<div class="bulk short" id="bulk"><b id="bulk-n"></b>
        <button class="btn small" data-bulk="done">Done</button><button class="btn small" data-bulk="drop">Drop</button><button class="btn small" data-bulk="snooze">Snooze</button>
        ${ui.sel.size === 2 ? `<button class="btn small" data-bulk="link" aria-expanded="${ui.bulkLink}">Link</button>` : ''}<button class="btn small" id="bulk-more" aria-expanded="${ui.bulkMore}">More</button>
        <span class="spacer"></span><button class="btn small" data-bulk="clear" aria-label="Clear selection">✕</button>${bulkLinkHtml()}
        ${ui.bulkMore ? `<div class="bulk-more">
          <span class="remform"><input type="date" id="bulk-date" aria-label="Due date">${softHardHtml('data-bulk-hard', ui.bulkHard)}<span class="hint shkeep">${PLAN_WORD.keepEach}</span><button class="btn small" data-bulk="setdue">Set due</button><button class="btn small" data-bulk="cleardue">Remove due date</button></span>
          <button class="btn small" data-bulk="top">Pin to Top</button><button class="btn small" data-bulk="longterm">Long-term</button></div>` : ''}</div>`;
  }
  // A section of rows with a heading that folds it: {key, title, rows, cls, tag}. A folded section
  // renders no rows, so j/k and the bulk bar only ever see what is on screen.
  function group(g) {
    if (!g.rows.length) return '';
    const shut = folded(g.key);
    return `<section class="group ${shut ? 'folded' : ''}"><h3 class="${g.cls || ''}"><button class="fold" data-fold="${esc(g.key)}" aria-expanded="${!shut}">${g.title}<span class="n">${g.rows.length}</span></button></h3>${shut ? '' : `<div class="rows">${g.rows.map(x => row(x, g.tag ? g.tag(x) : '')).join('')}</div>`}</section>`;
  }
  // `more` (Search): {nameHtml: the name with the matched words marked, under: the matched text, drawn under the name}.
  function row(x, extraChip, more = {}) {
    const cls = ['row', x.status === 'done' ? 'done' : '', x.status === 'dropped' ? 'drop' : '', ui.open.has(x.id) ? 'open' : '', ui.sel.has(x.id) ? 'sel' : '', ui.focus === x.id ? 'focus' : '', isWaiting(x) ? 'waiting' : '', x.under ? 'under' : ''].join(' ');
    return `<div class="${cls}" data-id="${x.id}">
      <div class="main">
        <input type="checkbox" id="ck-${x.id}" aria-label="Select" ${ui.sel.has(x.id) ? 'checked' : ''}>
        <div class="title"><span class="code">Task-${x.id}</span> <span class="name">${more.nameHtml || esc(x.name)}</span>${more.under || ''}</div>
        <button class="chev" aria-label="Details" data-chev="${x.id}"></button>
        <div class="meta"${extraChip ? ` data-extra="${esc(extraChip)}"` : ''}>${chipsHtml(x, extraChip)}</div>
      </div>
      <div class="details">${ui.open.has(x.id) ? detailsHtml(x) : ''}</div></div>`;
  }
  // A task's chips (Top, long-term, date, effort, what is staged…): the row's .meta and the task page's.
  function chipsHtml(x, extraChip) {
    const d = fmtDue(x.due);
    const st = staged.get(x.id);
    const dueCls = d ? (d.days < 0 ? 'crit' : d.days <= 1 ? 'warn' : '') : '';
    const fadeDays = x.fade_at ? daysTo(x.fade_at) : null;
    return [
      `<span class="lbs" data-lbs="${x.id}">${linkChipsHtml(x)}</span>`,      // one box (display: contents) swapDetail redraws
      filingChipsHtml(x),      // outside .lbs: swapDetail rewrites that box with the link badges alone
      x.top_rank ? `<span class="chip top">Top ${topPos.get(x.id) || x.top_rank}</span>` : '',
      x.longterm_effective ? `<span class="chip lt">Long-term</span>` : '',
      x.close_on_sent_since ? `<span class="chip" title="Closes itself when a message to ${esc(x.close_on_sent_to || 'the watched address')} is sent">✉ closes on send</span>` : '',
      fadeDays !== null && fadeDays <= 7 && !x.top_rank ? `<span class="chip fade">fades ${fadeDays <= 0 ? 'now' : 'in ' + fadeDays + 'd'}</span>` : '',
      (x.reminders || []).length ? `<span class="chip rem">⏰ ${fmtWhen(x.reminders[0].fire_at)}</span>` : '',
      `<span class="chip proj">${esc(x.project || '—')}</span>`,
      extraChip || '',
      d ? `<span class="chip due ${dueCls} ${x.hard ? 'hard' : ''}" data-due="${x.id}" title="${x.hard ? 'Hard deadline' : 'Soft date'} · click to cycle">${d.label}</span>` : `<span class="chip due" data-due="${x.id}" title="No date · click to set">no date</span>`,
      planChipHtml(x),      // the planned day: a mark only, never clicked (the due chip stays the only chip that acts)
      `<span class="chip eff">${esc(x.effort || '?')}</span>`,
      st ? `<span class="chip staged">${esc(st.label)}</span>` : '',
      ...BESIDE.map(sfx => staged.get(x.id + sfx)).filter(Boolean).map(e => `<span class="chip staged">${esc(e.label)}</span>`),      // Pin and Long-term staged beside the decision say so by name
      stagedCountHtml(x.id),
    ].join('');
  }
  // What an opened row shows, in two columns: Where this stands, Linked tasks, Came from the same place and
  // the facts (score, why now, source, links, lifecycle, reminders); History beside them; then, for an open
  // task, its actions. The task page lays out the same parts (taskPageHtml). The two [data-…] containers
  // fill when the task's own payload arrives (detailCache). An open task's left column starts with its editor (stage 6).
  function detailsHtml(x) {
    const edit = isOpenRow(x.id) && !editorsDrawn.has(x.id);      // the one copy of a row listed twice that edits (and links by hand)
    return `<div class="dgrid"><div class="dcol">${edit ? editorHtml(x) : whereHtml(x)}<div data-dlinks="${x.id}">${detailAsyncHtml(x.id)}</div><div data-dfind="${x.id}">${taskFindingsHtml(x.id)}</div>${edit ? linkByHandHtml(x) : ''}${factsHtml(x)}</div>
        <div class="dcol" data-dhist="${x.id}">${historyHtml(x.id)}</div></div>${x.status !== 'open' ? '' : actionsHtml(x, edit)}${taskPlaceHtml(x.id)}`;
  }
  function factsHtml(x) {
    const links = (x.links || []).map(l => {
      if (l.kind === 'plaud_note') return `<a href="https://web.plaud.ai/file/${esc(l.ref)}" target="_blank" rel="noopener" title="${esc(l.label || '')}">Plaud</a>`;
      if (l.kind === 'note_page') return `<a href="${esc(l.ref)}" target="_blank" rel="noopener" title="${esc(l.label || '')}">Note</a>`;
      if (l.kind === 'calendar') return `<span class="chip">📅 ${esc(l.label || 'event')}</span>`;
      if (l.kind === 'notion_page') return `<a href="${NOTION}${l.ref.replace(/-/g, '')}" target="_blank" rel="noopener">Notion row</a>`;
      if (l.kind === 'mail_thread' || l.kind === 'mail_message') return `<span class="chip">✉ ${esc(l.label || l.kind)}</span>`;
      return `<a href="${esc(l.ref)}" target="_blank" rel="noopener">${esc(l.label || l.kind)}</a>`;
    }).join('');
    const srcLink = x.source_link ? `<a href="${esc(x.source_link)}" target="_blank" rel="noopener">${x.source === 'Plaud' ? 'Plaud note' : x.source === 'Canvas' ? 'Canvas' : 'Source'}</a>` : '';
    return `<dl><dt>Score</dt><dd>${x.score} · ${x.priority} · ${esc((x.score_reasons || []).join(' · '))}</dd>
            <dt>Why now</dt><dd>${esc(x.why_now) || '<span class="code">none yet</span>'}</dd></dl>
        <dl><dt>Source</dt><dd>${esc(x.source || '?')}${x.account ? ' · ' + esc(x.account) : ''} · ${x.mentions} mention${x.mentions === 1 ? '' : 's'} · created ${esc(localDay(x.created_at))}${x.legacy_status ? ' · was ' + esc(x.legacy_status) : ''}</dd>
            <dt>Links</dt><dd class="links">${srcLink}${links || (srcLink ? '' : '<span class="code">none</span>')}</dd>
            <dt>Lifecycle</dt><dd>${x.tier}${x.fade_at ? ' · fades ' + x.fade_at : ''}${x.last_call_at ? ' · last call ' + x.last_call_at : ''}${x.snoozed_until ? ' · snoozed until ' + x.snoozed_until : ''}</dd>
            <dt>Reminders</dt><dd>${(x.reminders || []).map(r => `<span class="chip rem">${fmtWhen(r.fire_at)}${r.repeat ? ' · ' + esc(r.repeat) : ''} ${esc(r.label || '')}</span>`).join(' ') || '<span class="code">none</span>'}</dd></dl>`;
  }
  // `more`: this copy draws More's line when it is open (one copy of a row listed twice; stage 6).
  function actionsHtml(x, more = true) {
    return `<div class="actions">
          <button class="btn small" data-act="done" data-id="${x.id}">Done</button>
          <button class="btn small" data-act="drop" data-id="${x.id}">Drop</button>
          <button class="btn small" data-act="snooze" data-id="${x.id}">Snooze to tomorrow</button>
          <button class="btn small" data-act="top" data-id="${x.id}">${x.top_rank ? 'Unpin' : 'Pin to Top'}</button>
          <button class="btn small" data-act="longterm" data-id="${x.id}">${x.longterm ? 'Clear long-term' : 'Mark long-term'}</button>
          ${startBtnHtml(x, detailCache.get(x.id), TIME_WORD)}
          ${dueForm(x.id, x.due, x.hard)}${planFormHtml(x.id, x.planned)}
          ${reminderForm(x.id)}
          <span class="spacer"></span>
          ${mailOn() ? `<button class="btn small" data-chat-canned="search_mail" data-id="${x.id}" title="A chat turn: finds the threads about this task and offers to link them">✉ Search related emails</button>
          <button class="btn small" data-chat-canned="draft_reply" data-id="${x.id}" title="A chat turn: saves a reply draft in Mailbird, never sends">✉ Draft reply</button>` : ''}
          <button class="btn small" data-chat-canned="related" data-id="${x.id}" title="A chat turn: finds the tasks this one belongs with and offers to link them">Ask Claude what else is related</button>
          <button class="btn small" data-ask-task="${x.id}">Ask Claude</button>
          <button class="btn small" data-more="${x.id}" aria-expanded="${ui.moreFor === x.id}">More</button>
        </div>${more ? moreHtml(x) : ''}`;
  }
  // ---------- the task page (stage 1, stage 4b) ----------
  // A task full-screen, rendered into #panel in place of the tab (render()): on a phone every task a tap
  // opens; on a desktop a task no list shows (closed, merged, missing), styled for a wide screen. An
  // open task is drawn like its row, staged changes included; whether it is closed is the server's word
  // (a staged Done keeps the actions, so the tray's Discard still makes sense). A task the open list
  // lacks comes from the opened task's payload (detailCache, asked by ensureDetails) and is read-only,
  // with Reopen. On a phone an open task's Done / Later / More are pinned at the bottom (.pagebar); its
  // other actions show under More.
  function taskPageHtml() {
    const id = ui.page, d = detailCache.get(id), from = history.state && history.state.from;
    const bar = `<div class="pbar"><button class="btn" id="page-back">‹ ${Number.isInteger(from) ? 'Task-' + from : 'Back'}</button><span class="code">Task-${id}</span><span class="talkslot pslot" id="aloud-talk-page"></span></div>`;
    const srv = byId(id) || (d && !d.missing && !d.failed ? d : null);
    if (!srv) return `<div class="taskpage" data-id="${id}">${bar}<div class="empty">${!d ? `Loading Task-${id}…` : d.missing ? `Task-${id} does not exist.` : `Could not load Task-${id} (${esc(d.failed)}).`}</div></div>`;
    const closed = srv.status !== 'open', phone = PHONE();
    const x = closed ? srv : Object.assign({}, view(srv), { status: srv.status });
    const st = staged.get(id);
    const reopen = !closed ? '' : st && st.op === 'reopen' ? `<span class="chip staged">${esc(st.label)}</span>`
      : `<button class="btn" data-act="reopen" data-id="${id}">Reopen</button>`;
    const acts = closed || (phone && !ui.pageMore) ? '' : phone ? `<section class="dsec pmore"><h4>More</h4>${actionsHtml(x)}</section>` : actionsHtml(x);
    const later = ui.pageLater ? `<div class="page-later"><span>Comes back on:</span><button class="btn small" data-page-later="tomorrow">Tomorrow</button><button class="btn small" data-page-later="fri">Friday</button><button class="btn small" data-page-later="nextweek">Next week</button></div>` : '';
    const pagebar = closed || !phone ? '' : `<div class="pagebar">${later}<button data-page="done">Done</button><button data-page="later" aria-expanded="${ui.pageLater}">Later</button><button data-page="more" aria-expanded="${ui.pageMore}">More</button></div>`;
    return `<div class="taskpage${pagebar ? ' barred' : ''}" data-id="${id}">${bar}<h2>${esc(x.name)}</h2><div class="meta">${chipsHtml(x)}</div>
      ${closed ? `<div class="closedline"><p>This task is ${esc(srv.status)}.</p>${reopen}</div>` : ''}
      <div class="details"><div class="dgrid"><div class="dcol">${isOpenRow(id) ? editorHtml(x) : whereHtml(x)}<div data-dlinks="${id}">${detailAsyncHtml(id)}</div><div data-dfind="${id}">${taskFindingsHtml(id)}</div>${isOpenRow(id) ? linkByHandHtml(x) : ''}${factsHtml(x)}</div>
        <div class="dcol" data-dhist="${id}">${historyHtml(id)}</div></div>${acts}${taskPlaceHtml(id)}</div>${pagebar}</div>`;
  }
  // A Later on the page's pinned bar: the task leaves the lists until the day, like the Review card's Later.
  function pageLater(kind) {
    const id = ui.page, when = { tomorrow: [isoPlus(1), 'tomorrow'], fri: [nextFri(), 'Friday'], nextweek: [isoPlus(7 - ((TODAY().getDay() + 6) % 7)), 'next week'] }[kind];
    if (id === null || !when) return;
    ui.pageLater = false;
    stage(id, 'set', { snoozed_until: when[0] }, 'later · back ' + when[1]);
  }
  // On a phone the task page; elsewhere the task's row, expanded in place. `push` is false when the address
  // is already /t/<id>; `from` is the task page it was opened from (the trail).
  function openTask(id, push = true, from = null) {
    if (!PHONE()) { jumpTo(id, true); return; }
    openPage(id, push, from);
  }
  // The task page on either device.
  function openPage(id, push = true, from = null) {
    if (ui.page === null) ui.pageScroll = window.scrollY;      // the list's place; a page opened over a page keeps it
    ui.page = id; ui.pageMore = ui.pageLater = false;
    if (push) setAddress('/t/' + id, false, from);
    render();                  // ensureDetails asks for the task's payload when it has none
    window.scrollTo(0, 0);
    taskOpened(id);
  }
  // A task was opened (its page, its row opened in place, a Top tile's double-tap, e): the voice brings it into focus when a
  // session that may (aloudFocusOpen) is live here or elsewhere. The one place an opened task reaches the voice.
  function taskOpened(id) { aloudFocusOpen(id); }
  // The holding place's cards outside the controller (stage 3): a card's page, /c/<id>, drawn into #panel as the task page is
  // (ui.card; Back returns), the Today section and the page's buttons. The three functions below are the only places outside
  // the controller that reach it for cards (declared in tests/aloud_frozen.py's OUTSIDE_SINCE).
  function openCard(id, push = true) {
    if (ui.page === null && ui.card === null) ui.pageScroll = window.scrollY;
    ui.card = id; ui.page = null;
    handoffCardRead(id);      // stage 5: a prompt card's hand-off read by the card's id, on any tab or device
    if (push) setAddress('/c/' + id);
    render(); window.scrollTo(0, 0);
  }
  // Today's "From the assistant" (where === 'today') or a card's page ('page'): the controller's list, read when none was.
  function cardsSection(where) {
    const cards = aloudCardsFor();
    const ho = ui.cardHo ? ui.cardHo[ui.card] : undefined;      // stage 5: a prompt card sent from here is not waiting any more
    if (where === 'page' && Number.isInteger(ho) && !(Array.isArray(cards) && cards.some(c => c.id === ui.card))) return promptPageHtml(ui.card, ho, null, ALOUD_CARD);
    if (where === 'page') return cardPageHtml(ui.card, cards, data.projects, draft.cardEd[ui.card], ALOUD_CARD);
    return cardsTodayHtml(cards, aloud.cardSaid, folded('today:cards', true), ALOUD_CARD);
  }
  // The cards' buttons in the panel (Today, a card's page): Create (with the page's edited fields), Discard, Edit; the fold;
  // Back; the editor's fields kept in draft.cardEd as typed. After a decision on its own page the page closes.
  function wireCards(root) {
    root.querySelectorAll('[data-card-act]').forEach(b => b.onclick = () => {
      const id = +b.dataset.card, onPage = ui.card === id;
      const card = (Array.isArray(aloud.cards) ? aloud.cards : []).find(c => c.id === id);
      aloudCardTap(b, onPage ? cardDraftOf(card, draft.cardEd[id]) : null).then(ok => { if (ok && onPage && ui.card === id) { delete draft.cardEd[id]; history.back(); } });
    });
    root.querySelectorAll('[data-cards-fold]').forEach(b => b.onclick = () => { setFold('today:cards', !folded('today:cards', true)); render(); });
    const back = root.querySelector('#card-back'); if (back) back.onclick = () => history.back();
    root.querySelectorAll('[data-card-ed]').forEach(el => { const f = () => { const id = ui.card; if (id === null) return; draft.cardEd[id] = Object.assign({}, draft.cardEd[id], { [el.dataset.cardEd]: el.value }); }; el.oninput = f; el.onchange = f; });
  }
  // A load reads the cards again (with the assistant on; the controller asks nothing otherwise), and an opened task's findings.
  function cardsReload() { aloudCardsGet(); taskFindings.clear(); }
  // Stage 4: the findings of an opened task (a desktop row opened, the task page), never on Review: GET /api/cards?state=waiting
  // &task_id=<id> once per task (cleared by a load), drawn as the stack draws them, from the controller's own list when it has
  // the card (so a decision there takes it away at once). Only with the assistant on. The one place outside the controller
  // that reads its cards for a task (declared in tests/aloud_frozen.py's OUTSIDE_SINCE).
  const taskFindings = new Map();      // task id → card ids ([] none), or 'busy' while read
  function taskFindingsHtml(id) {
    if (!(aloud.info && aloud.info.assist) || ui.tab === 'review' || !Number.isInteger(id)) return '';
    const have = taskFindings.get(id);
    if (have === undefined) { taskFindingsGet(id); return ''; }
    if (!Array.isArray(have) || !have.length) return '';
    const own = Array.isArray(aloud.cards) ? aloud.cards : null;
    const list = have.map(c => own ? own.find(o => o.id === c.id) : c).filter(c => c && c.kind === 'finding');
    return list.length ? `<section class="dsec dfind"><h4>${esc(LOOKUP_WORD.lookup)}</h4><div class="acards">${list.map(c => findingCardHtml(c, aloud.cardSaid, LOOKUP_WORD, null)).join('')}</div></section>` : '';
  }
  async function taskFindingsGet(id) {
    taskFindings.set(id, 'busy');
    let r = null;
    try { r = await api('/api/cards?state=waiting&task_id=' + encodeURIComponent(id)); } catch (_) { r = null; }
    if (taskFindings.get(id) !== 'busy') return;
    taskFindings.set(id, (r && Array.isArray(r.cards) ? r.cards : []).filter(c => c && c.kind === 'finding' && Number.isInteger(c.id)));
    if (!taskFindings.get(id).length) return;
    typingNow() && document.querySelector(`#panel [data-dfind="${id}"]`) ? swapDetail(id) : render();
  }
  function closeTask() { ui.page = null; render(); window.scrollTo(0, ui.pageScroll); }
  // The task page's pinned bar sits above the tray when the tray shows (like the bulk bar on a desktop).
  function placePageBar() {
    const pb = document.querySelector('#panel .pagebar'); if (!pb) return;
    const trayEl = document.getElementById('tray');
    pb.style.bottom = trayEl.classList.contains('on') ? trayEl.offsetHeight + 'px' : '';
  }
  // ---------- Today's and Timeline's groups: the server's lists (stage 0 of the assistant) ----------
  // The groups are Python's (views.screen_lists): GET /api/tasks carries them as `lists`, and GET /api/lists is asked again after
  // every tray acknowledgement (trayAnswer), since a staged date, Later, Long-term or link moves rows between groups; an answer
  // older than the lists held is dropped. Each id is drawn as this page's overlay shows it (view): its chip changes at the tap, a
  // row closed in the tray leaves at once (openNow), and a moved row changes group when the answer for that revision arrives.
  // An id this page does not hold yet is skipped (the next load brings it); a held row the lists do not name is not drawn (the
  // server read it closed). Without lists (a server older than this page) every open row is drawn in one plain group, in
  // GET /api/tasks' order, and the server is asked once more.
  const LISTS_NONE = { rev: -1, today: { all: [], ready: [], later_only: { all: [], ready: [] } }, timeline: { all: [], ready: [] }, top: [], ready: [] };
  const LISTS_RETRY_MS = 4000;      // a failed ask is asked once more after this long; the lists held stay drawn meanwhile
  const openNow = id => { const t = byId(id); return !!t && view(t).status === 'open'; };
  const listsShown = () => ui.tab === 'today' || ui.tab === 'timeline';
  const listsSig = l => JSON.stringify([l.today, l.timeline, l.ready]);
  // Lists the page can draw: a revision, Today's and Timeline's parts. Anything else is read as no lists (Ruling 18).
  const listsOk = l => !!l && typeof l === 'object' && typeof l.rev === 'number' && !!l.today && !!l.timeline;
  // listsGen: bumped when a GET /api/tasks starts (a load: a return, a Refresh's end, an Apply, an Undo, a task added); an answer
  // asked before it is dropped. listsLoading: such a load is out; an answer meanwhile is kept, not drawn (the load draws once).
  // listsStale: a tray change came while no tab drew the lists; they are asked on entering Today or Timeline (listsFresh).
  let listsReq = null, listsAgain = false, listsNoted = false, listsGen = 0, listsLoading = 0, listsStale = false, listsRetry = null, listsDayLoad = null;
  // The page's GET /api/tasks (load, the end of a Refresh).
  async function loadTasks() {
    listsGen += 1; listsLoading += 1;
    try { takeData(await api('/api/tasks?status=open')); } finally { listsLoading -= 1; }
  }
  // GET /api/tasks answered: its tasks and lists. Lists of an older tray revision than the ones held give way to those (a staged row
  // does not jump back) and the server is asked again; so are lists older than the tray, or none. Lists without their shape are
  // none (the server leaves them out when it cannot build them: every open row is drawn in the plain group).
  function takeData(d) {
    const held = data && data.lists;
    if (d && 'lists' in d && !listsOk(d.lists)) delete d.lists;
    data = d;
    if (held && d.lists && typeof d.lists.rev === 'number' && d.lists.rev < held.rev) { data.lists = held; listsAsk(); }
    else if (!data.lists || data.lists.rev < tray.rev) listsAsk();
    else listsStale = false;
  }
  function listsFresh() { if (listsStale) listsAsk(); }
  // The one GET /api/lists in flight, asked only while Today or Timeline is the tab (elsewhere the lists are marked stale); a call
  // while it runs asks once more after it. `retry`: the one retry of a failed ask.
  function listsAsk(retry) {
    if (!listsShown()) { listsStale = true; return null; }
    listsStale = false;
    if (listsReq) { listsAgain = true; return listsReq; }
    if (!retry) { clearTimeout(listsRetry); listsRetry = null; }
    const gen = listsGen;
    listsReq = api('/api/lists').then(l => listsTake(l, gen), e => listsFailed(e, retry))
      .catch(e => { console.error('Drawing Today and Timeline failed:', e); })
      .finally(() => {
        listsReq = null;
        if (listsAgain) { listsAgain = false; listsAsk(); }
      });
    return listsReq;
  }
  // An answer: dropped when asked before a load that has begun since (asked again if what is held is older than the tray), or
  // older than the lists held; built for another day than the page's, the page's data is loaded again instead (once a day). Drawn
  // after the press in progress, on Today or Timeline only, not under a task page, not while something is typed (the next render
  // draws it), not while a load is out, and not when nothing in it differs from what is drawn.
  // `lists: null` is the server saying it could not build them: a failed ask, not retried (the fault does not heal in seconds).
  function listsTake(l, gen) {
    if (!listsOk(l)) {
      if (l && typeof l === 'object' && l.lists === null) listsFailed(new Error('the server could not build them'), true);
      return;
    }
    const held = data.lists || LISTS_NONE;
    if (gen !== listsGen) { if (held.rev < tray.rev) listsAgain = true; return; }
    if (l.rev < held.rev) return;
    if (l.day && data.today && l.day !== data.today) { listsNewDay(l.day); return; }
    const same = !!data.lists && listsSig(data.lists) === listsSig(l);
    data.lists = l;
    if (same || listsLoading || !listsShown() || ui.page !== null || typingNow()) return;
    afterPress('lists', render);
  }
  // The page was left open past midnight: its tasks and lists are loaded again, so yesterday's groups are never drawn under today.
  function listsNewDay(day) {
    if (listsDayLoad === day || typingNow()) return;
    listsDayLoad = day;
    load().catch(e => { console.error('Reloading for a new day failed:', e); });
  }
  // A failed ask: the lists held stay drawn, and it is asked once more after a short wait (a retry's failure is not retried).
  function listsFailed(e, retry) {
    if (e && e.message === 'signed out') return;
    if (!retry && !listsRetry) listsRetry = setTimeout(() => { listsRetry = null; listsAsk(true); }, LISTS_RETRY_MS);
    if (data.lists || listsNoted) return;
    listsNoted = true;
    console.warn('Today and Timeline are drawn ungrouped: the server sent no lists (' + (e && e.message) + ').');
  }
  // One part's groups ('today' | 'timeline') for one filter ('all' | 'ready'): {key, title, cls, rows, tag}. A row nested under
  // another is drawn nested only while every row of its nest above it is drawn: once one has left (a staged close), the rest of that
  // nest is drawn flat in its place until the answer, never under a row it does not wait on.
  function listsGroups(part, lv) {
    if (!data.lists) return [{ key: part + ':open', title: 'Open tasks', cls: '', rows: openOnes() }];
    return (((data.lists[part] || {})[lv]) || []).map(g => {
      const nested = new Set(g.under || []), rows = [];
      let whole = false;
      for (const id of g.ids || []) {
        const t = byId(id), v = t && view(t);
        const drawn = !!v && v.status === 'open', inner = nested.has(id);
        if (!inner) whole = drawn;
        else if (!drawn) whole = false;
        if (drawn) rows.push(inner && whole ? under(v) : v);
      }
      const tag = g.key !== 'timeline:recent' ? undefined
        : x => `<span class="chip" title="Created ${esc(x.created_at || '')}">added ${x.created_at ? new Date(x.created_at).toLocaleDateString([], { month: 'short', day: 'numeric' }) : '?'}</span>`;
      return { key: g.key, title: g.title, cls: g.cls, rows, tag };
    });
  }
  // Shown wherever a list of open tasks would be, when there are none: how to add a first task (stage 6).
  function noTasksHtml() {
    // A phone's sheet reads no shorthand: it has taps for the date, project, effort and a link, and its Enter only
    // puts the keyboard away, so the phone is pointed at the taps and Add task.
    const how = PHONE() ? 'Tap <b>+</b> at the bottom, type what needs doing, tap a day, a project or an effort if you like, then <b>Add task</b>.'
      : 'Press <kbd>n</kbd> or <b>New task</b> and type one line, for example <code>Email the lab the dataset fri ~S</code>, then Enter.';
    return `<div class="empty"><b>No open tasks yet.</b> ${how} Or write a sentence in the box above and Claude files it for you. Tasks also arrive from the inputs you switch on in Settings and from suggestions in Review. Coming from a Notion tasks database? See docs/SETUP.md §5.</div>`;
  }
  // Today's groups for the filter shown, or for `lv`; Later rows are not in them (they wait on Timeline).
  function todayGroups(lv) {
    return { groups: listsGroups('today', (lv || effectiveLinkView()) === 'ready' ? 'ready' : 'all') };
  }
  function renderToday() {
    listsFresh();
    const { groups } = todayGroups();      // snoozed rows are not in these groups but are open: Timeline lists them
    const lists = effectiveLinkView() === 'linked' ? linkedHtml() : groups.map(group).join('') +
      (!openOnes().length ? noTasksHtml() : groups.some(g => g.rows.length) ? '' : todayEmptyHtml());
    return summaryHtml() + cardsSection('today') + handoffLiveHtml(handoffLiveOf(), HANDOFF_WORD) + composer() + todayPlaceHtml() + linkBarHtml() + lists + legendHtml(effectiveLinkView() === 'linked' ? null : groups) +
      `<div class="note">Soft dates that slipped, new items, and fading backlog are not here. They wait in <b>Review</b> so this screen stays short.</div>`;
  }
  // Today with no rows. Under Ready now the waiting tasks it hides may be due this week: say so, not "nothing is due".
  function todayEmptyHtml() {
    const ready = effectiveLinkView() === 'ready';
    const hidden = !ready ? 0 : new Set(todayGroups('all').groups.flatMap(g => g.rows.map(x => x.id))).size;
    // Rows Today would show but for Later: "nothing is due" would not be true
    const later = hidden ? 0 : (((data.lists || LISTS_NONE).today || {}).later_only || {})[ready ? 'ready' : 'all'] || [];
    const n = hidden ? 0 : later.filter(openNow).length;
    if (!hidden && n) return `<div class="empty">Nothing is due today or this week except ${n === 1 ? 'one task' : n + ' tasks'} you set for later. Every open task is on Timeline.</div>`;
    if (!hidden) return '<div class="empty">Nothing is due today or this week. Every open task is on Timeline.</div>';
    return `<div class="empty">Nothing here is ready now: ${hidden === 1 ? 'the one task' : `all ${hidden} tasks`} due today or this week ${hidden === 1 ? 'waits' : 'wait'} on another task. <b>All</b> shows ${hidden === 1 ? 'it' : 'them'}.</div>`;
  }
  // Timeline's groups for the filter shown; "Recently added" carries each row's day as a chip (`tag`).
  function timelineGroups() {
    return listsGroups('timeline', effectiveLinkView() === 'ready' ? 'ready' : 'all');
  }
  function renderTimeline() {
    listsFresh();
    if (!openOnes().length) return composer() + todayPlaceHtml() + noTasksHtml();
    const linked = effectiveLinkView() === 'linked', groups = linked ? null : timelineGroups();
    return composer() + todayPlaceHtml() + linkBarHtml() + (linked ? linkedHtml() : groups.map(group).join('')) + legendHtml(groups);
  }
  function projectGroups() {
    const m = new Map();
    openOnes().forEach(x => { const k = x.project || '—'; if (!m.has(k)) m.set(k, []); m.get(k).push(x); });
    return [...m.entries()].sort((a, b) => b[1].length - a[1].length);
  }
  function renderProjects() {
    if (!openOnes().length) return composer() + todayPlaceHtml() + noTasksHtml();
    return composer() + todayPlaceHtml() + projectGroups().map(([p, rows]) => {
      const fading = rows.filter(x => x.fade_at && daysTo(x.fade_at) <= 7).length;
      const due = rows.filter(x => x.due && fmtDue(x.due).days <= 7).length;
      const open = !folded('projects:' + p, true);         // a project starts folded; what was opened stays open next time
      return `<div class="proj-group ${open ? 'open' : ''}"><button data-proj="${esc(p)}" aria-expanded="${open}">${esc(p)} <span class="n">${rows.length} open · ${due} due this week</span>${fading ? `<span class="warnn">${fading} fading</span>` : ''}</button>${open ? `<div class="rows">${rows.sort((a, b) => (a.due || '9').localeCompare(b.due || '9')).map(x => row(x)).join('')}</div>` : ''}</div>`;
    }).join('');
  }
  // ---------- Review as a pass held on the server (spoken Review 2a, design 6.11) ----------
  // The server holds the order and one cursor (review_pass); the page draws the View it answers and sends every press
  // through reviewRun: a move to passMove, a decision or an answer to decideOn (the rule), whose answer carries the pass.
  // Next leaves an item undecided and it comes round after the last; Back returns to anything, decided or not; the list
  // jumps to any item. A press that moves on from the item in front draws the next one at once (the View's `ahead`) and
  // the answer replaces it; while several answers are awaited, only the newest is drawn.
  function reviewStale() { rp.view = null; rp.held = undefined; rp.finished = null; }
  function reviewCurrent() {
    const v = rp.view;
    if (!v) return { state: rp.failed ? 'failed' : rp.finished ? 'finished' : 'loading' };
    if ((v.state === 'item' || v.state === 'checkpoint') && v.current) return { state: v.state, key: v.current.key, kind: v.current.kind, entry: v.current, pass: v };
    return { state: v.state === 'empty' ? 'empty' : 'end', pass: v };
  }
  // The entry's options (the server's ids, words and keys), then the page's own: the Later menu and its date, the list, and
  // the moves. An item that left the queue offers the moves only.
  function reviewOptions(cur) {
    const own = [{ id: 'list', kind: 'page' }, { id: 'say', kind: 'page' }, { id: 'back', kind: 'move', key: '←' }, { id: 'next', kind: 'move', key: '→' }, { id: 'end', kind: 'move' }];
    if (!cur || !cur.entry || cur.entry.settled) return own;
    const e = cur.entry;
    if (e.kind === 'group') return (e.options || []).concat([{ id: 'one_by_one', kind: 'regroup' }], own);      // a regroup, not an option of the rule
    return (e.options || []).concat(e.kind === 'task' ? (e.later_choices || []).map(c => ({ id: 'until:' + c.id, label: c.label, kind: 'later' })).concat([{ id: 'pickdate', kind: 'page' }]) : [], own);
  }
  // A pass the server answered (a begin, a move, a decision): kept when it is the newest of its pass, and drawn once no
  // other press waits on an answer, after the press in progress (afterPress). undefined: nothing new; null: no live pass.
  function passAnswer(p, counted) {
    if (counted) rp.inflight = Math.max(0, rp.inflight - 1);
    if (p !== undefined) {
      const v = rp.held !== undefined ? rp.held : rp.view;
      if (p === null || !v || p.id !== v.id || (p.rev || 0) >= (v.rev || 0)) rp.held = p;
    }
    if (rp.inflight > 0 || rp.held === undefined) return;
    const next = rp.held; rp.held = undefined;
    rp.view = next; if (next) rp.finished = null;
    afterPress('review', () => {
      if (ui.tab !== 'review' || ui.page !== null || (typingNow() && next && rp.drawn === next.cursor_key)) { showCount(); return; }
      render();
    });
  }
  // At a press that moves on from the item in front, what comes next is drawn at once: the View's `ahead`, or the
  // checkpoint when the sitting is full. Not when nothing is known to be ahead (the answer draws what comes).
  function passAhead() {
    const v = rp.view; if (!v || v.state !== 'item' || !v.ahead) return;
    const shown = (v.list || []).filter(r => r.state !== 'gone').map(r => r.key);
    rp.back = v;
    rp.view = Object.assign({}, v, { cursor_key: v.ahead.key, current: v.ahead, ahead: undefined, state: v.checkpoint && v.checkpoint.looked >= v.checkpoint.cap ? 'checkpoint' : 'item',
      counts: Object.assign({}, v.counts, { position: shown.indexOf(v.ahead.key) + 1 || null }) });
  }
  // Begin a pass, or resume the live one (POST /api/review/pass): one in flight, the newest answer wins, a failure waits for Try again.
  async function loadPass(fresh) {
    const n = ++rp.seq;
    rp.failed = '';
    const p = api('/api/review/pass', { method: 'POST', body: JSON.stringify({ fresh: !!fresh, device: deviceLabel() }) });
    rp.loading = p;
    let r;
    try { r = await p; }
    catch (e) { if (n === rp.seq) { rp.failed = e.detail || e.message || String(e); render(); } throw e; }
    finally { if (rp.loading === p) rp.loading = null; }
    if (n !== rp.seq) return;
    rp.view = r.pass; rp.held = undefined; rp.finished = null; rp.said = ''; ui.laterOpen = false; ui.datePick = false; ui.rvList = false;
    render();
  }
  // The pass as it stands, read without beginning one (after an Apply: an Apply that left nothing undecided ended it, and
  // the page then says so instead of beginning another). No live pass and no such Apply: the next draw begins one, and a
  // screen saying an Apply left nothing to decide goes (an Undo of that batch put its items back: review 2026-11-20); the
  // owner's own Finish for now stays.
  async function passReread(applied) {
    let r; try { r = await api('/api/review/pass'); } catch (_) { return; }
    rp.held = undefined; rp.said = '';
    if (r.pass) { rp.view = r.pass; rp.finished = null; }
    else { rp.view = null; if (applied) rp.finished = { why: 'applied', left: 0 }; else if (rp.finished && rp.finished.why === 'applied') rp.finished = null; }
  }
  // Following the pass (design 6.5): another device, or Claude, moves the one cursor and stages decisions. Every 3 s, only
  // while Review is in front, the document visible, no task page open, nothing typed and no press of this page waiting on
  // an answer, the page asks what the pass and the tray are now (two small reads, no lock) and, when either differs from
  // what is drawn, reads them and redraws after the press in progress. Started by renderReview, stopped off Review and
  // while hidden (a return starts it again through load's render).
  const FOLLOW_MS = 3000;
  function followPass() { if (!rp.follow) rp.follow = setTimeout(followTick, FOLLOW_MS); }
  function stopFollow() { clearTimeout(rp.follow); rp.follow = null; }
  // While something is typed the look still runs, for Review aloud's session only (another device taking it over ends this
  // page's, microphone and all; B6), and nothing else is read or redrawn.
  async function followTick() {
    rp.follow = null;
    if (ui.tab !== 'review' || document.hidden) return;
    if (!(ui.page !== null || rp.inflight || rp.loading || pressing || aloud.turn)) await followCheck(typingNow());      // a spoken turn's own answer is the newer
    if (ui.tab === 'review' && !document.hidden) followPass();
  }
  // One look: what the pass and the tray are now, and when they moved, the pass read again (GET: never a begin) and the
  // tray asked for what changed. A pass ended elsewhere shows the finished screen (Start again begins one); one from another
  // day is let go, so the next draw begins today's. "Moved on <device>" when the cursor moved under this page.
  // Where a move the page did not make came from, in words: the pass names its driver "page · <device>", "connector", "skill", "aloud".
  function movedWhere(by) {
    const b = String(by || '');
    if (/^(connector|skill)/.test(b)) return 'by Claude';
    if (/^aloud/.test(b)) return 'by Review aloud';
    const d = b.replace(/^page( · )?/, '');
    return !d ? 'on another device' : d === deviceLabel() ? 'in another window' : 'on ' + d;
  }
  async function followCheck(typing) {
    const v = rp.view; if (!v || !v.id || rp.checking) return;
    if (typing && !aloud.session) return;      // typing, and no session to look after: nothing to read
    rp.checking = true;
    try {
      const mine = aloud.session;      // Review aloud: the session this page read with when it asked
      let n; try { n = await api('/api/review/pass/now'); } catch (_) { return; }
      if (mine && aloud.session === mine && (!n.aloud || n.aloud.id !== mine.id)) aloudLost(n.aloud, 'elsewhere');      // taken over, or ended by the server
      // B10: a reply let go by an uncounted press: its card's conversation is read again once the server's turn has ended
      // (twice: the exchange is written as the turn closes), here or on the next say's answer.
      const pa = aloud.placeAfter;
      if (pa && !(n.aloud_claude && n.aloud_claude.seq === pa.seq)) { pa.left -= 1; if (pa.left <= 0 && aloud.placeAfter === pa) aloud.placeAfter = null; aloudPlaceReload(pa.front); }
      if (typing) return;      // the lists are not read or redrawn under the text being typed
      // A new Review's day under a pass begun yesterday (midnight while following; review 2026-11-20): read it, and the GET
      // finds no pass of today, so this one is let go and the next draw begins today's.
      const newDay = !!n.today && !!v.today && n.today !== v.today;
      const spoken = spokenApply(n.last_apply);
      if (!(n.pass_id !== v.id || n.rev !== v.rev || n.tray_rev !== v.tray_rev || n.speaking !== v.speaking || n.speaking_at !== v.speaking_at || newDay || spoken)) return;
      let r; try { r = await api('/api/review/pass'); } catch (_) { return; }
      // An Apply made through Claude: the tray, the lists and the Log are read again, then said (whatever is drawn now).
      if (spoken) afterSpokenApply().then(() => toast('Applied through Claude · Undo in History'));
      if (rp.view !== v || rp.inflight || rp.loading) return;      // a press or a load meanwhile: its answer is the newer
      if (typeof n.tray_rev === 'number' && n.tray_rev > tray.rev) trayPoll();
      const p = r.pass;
      if (!p && n.pass_id === v.id) reviewStale();                  // still live, but from another day
      else if (!p) { rp.view = null; rp.held = undefined; rp.finished = { why: spoken ? 'applied' : 'elsewhere', left: (v.counts || {}).left || 0 }; }
      else {
        rp.view = p; rp.held = undefined; rp.finished = null;
        if (p.cursor_key !== v.cursor_key) { rp.said = ''; ui.laterOpen = false; ui.datePick = false; }
      }
      const who = p && p.id === v.id && p.cursor_key !== v.cursor_key && p.moved_by ? p.moved_by : '';
      afterPress('review', () => {
        if (ui.tab !== 'review' || ui.page !== null || typingNow()) { showCount(); return; }
        render();
        if (who && !spoken && !(p.speaking && /^(connector|skill)/.test(who))) toast('Moved ' + movedWhere(who));      // the line says Claude moves it
      });
    } finally { rp.checking = false; }
  }
  // The newest review batch the follow has seen (`last_apply` of /api/review/pass/now): the first look only notes it;
  // a newer one applied by a connector or a skill is a spoken Apply (design 7.6), which the page says and reads in.
  function spokenApply(la) {
    if (!la || la.batch_id == null) return false;
    const was = rp.lastApply; rp.lastApply = la.batch_id;
    return was !== undefined && la.batch_id > was && (la.by === 'connector' || la.by === 'skill') && la.batch_id !== lastBatch;
  }
  // What the page's own Apply does after its answer, for one made through Claude: the tray read, the lists and the Log
  // read again (the tasks it changed), Today told its Review is stale. The owner's open tray panel and the rows unticked
  // there stay (only keys the Apply took are forgotten; an emptied tray closes), and the reload is drawn through
  // afterPress, as the follow draws, so it never lands inside a press (review 2026-11-20).
  async function afterSpokenApply() {
    logData = null;
    await trayPoll({ force: true });
    const have = new Set([...staged.keys()].map(String));
    ui.trayOff = new Set([...ui.trayOff].filter(k => have.has(k)));
    if (!staged.size) ui.trayOpen = false;
    await new Promise(done => afterPress('spoken-apply', () => { load().catch(() => {}).then(done); }));
  }
  // One move of the shared cursor. Next and Back name the item drawn in front (`from`): when another device moved it
  // meanwhile, nothing moves and the answer's pass is drawn. Next draws what comes at once. The request waits its turn in
  // the tray's queue behind every decision pressed before it (review 2026-11-20): a Next on the item a Keep drew at the
  // click names that item, which the server's cursor reaches only once the Keep has landed.
  function passMove(to, key) {
    const v = rp.view; if (!v || !v.id) return;
    const body = { to, device: deviceLabel() };
    if (to === 'next' || to === 'back') body.from = v.cursor_key || null;
    if (key) body.key = key;
    rp.said = ''; ui.laterOpen = false; ui.datePick = false;
    if ((to === 'next' || to === 'continue') && v.state === 'checkpoint') rp.view = Object.assign({}, v, { state: 'item' });
    else if (to === 'next') passAhead();
    const was = rp.view !== v ? v : undefined; rp.back = null;
    rp.inflight++;
    if (was) render();
    const run = async () => {
      let r;
      try { r = await api('/api/review/pass/' + v.id + '/move', { method: 'POST', body: JSON.stringify(body) }); }
      catch (e) {
        if (e && e.status === 409) toast('This review has ended · ' + (e.body && e.body.pass ? 'here is today’s' : 'a new one begins'));
        else if (e && e.message !== 'signed out') toast('Not moved: ' + (e.detail || (e.network ? 'no connection' : e.message)));
        passAnswer(e && e.body && 'pass' in e.body ? e.body.pass : was, true);
        return;
      }
      if (r.moved === false) toast(r.why === 'first' ? 'This is the first item' : `Moved ${movedWhere(r.by)} meanwhile · this is where the review is now`);
      if (r.came_round) rp.said = `Back to the start · ${r.left} left undecided`;
      if (r.ended) rp.finished = { why: 'finished', left: (v.counts || {}).left || 0 };
      passAnswer('pass' in r ? r.pass : undefined, true);
    };
    tray.busy = tray.busy.then(run, run);
    return tray.busy;
  }
  // Take back what decides an item: the rows that decide it go at the click and the rule takes them out on the server
  // (with a pass, the item comes in front).
  function takeBack(key) {
    if (/^f:(took|dropped):\d+$/.test(String(key))) return decideOn(key, 'undecide', {}, { prov: [[key, null]] });      // a follow-up's one row stands under its own key
    if (/^f:tag:\d+$/.test(String(key))) return decideOn(key, 'undecide', {}, { prov: [...staged.keys()].filter(k => String(k) === key || (tray.meta.get(k) || {}).decides === key).map(k => [k, null]) });      // a tag answer's record and the tag row beside it (1t)
    const m = /^([ts]):(\d+)$/.exec(String(key)); if (!m) return;
    const id = +m[2];
    if (m[1] === 's') return decideOn('s:' + id, 'undecide');
    const keys = [...staged.keys()].filter(k => k === id || (tray.meta.get(k) || {}).decides === key);
    return decideOn(key, 'undecide', {}, { prov: keys.map(k => [k, null]) });
  }
  // The one dispatcher of Review: every button ([data-opt]), every key and the date box call it.
  function reviewRun(id, extra) {
    id = String(id || '');
    if (id !== 'list') rp.said = '';
    if (['next', 'back', 'first', 'continue', 'end'].includes(id)) return passMove(id);
    if (id.startsWith('goto:')) { ui.rvList = false; return passMove('goto', id.slice(5)); }
    if (id === 'list') { ui.rvList = !ui.rvList; render(); return; }
    if (id === 'say') { ui.rvSay = !ui.rvSay; try { localStorage.setItem('factotum.rvsay', ui.rvSay ? '1' : '0'); } catch (_) {} render(); return; }
    if (id === 'apply') return applyAll();
    if (id === 'apply-stop') { const b = lastBatch; return applyAll().then(() => { if (lastBatch !== b && rp.view && rp.view.id) return passMove('end'); }); }
    if (id === 'restart') { rp.finished = null; render(); return loadPass(true).catch(() => {}); }
    if (id === 'resume') { rp.failed = ''; render(); return loadPass(false).catch(() => {}); }
    if (id.startsWith('takeback:')) return takeBack(id.slice(9));
    const cur = reviewCurrent();
    if (cur.state !== 'item' || !cur.entry || cur.entry.settled) return;
    const key = cur.entry.key, item = cur.entry.item || {};
    if (cur.kind === 'group') return groupRun(id, cur);
    if (id === 'rec') return recRun(cur);
    if (cur.kind === 'card') return cardRun(id, +key.slice(2));
    if (cur.kind === 'followup') return followRun(id, cur);
    const x = item.task || {}, tid = x.id;
    if (id === 'later') { ui.laterOpen = !ui.laterOpen; ui.datePick = false; render(); revealLaterMenu(); return; }
    if (id === 'pickdate') { ui.datePick = !ui.datePick; render(); revealLaterMenu(); return; }
    if (id === 'undecide') return takeBack(key);
    // Pin and Long-term stand beside the decision (the rule's <id>:top / <id>:lt): pressed back to what the task is, the
    // staged one goes. What is drawn at the click is the rule's row.
    if (id === 'pin' || id === 'longterm') return decideOn(key, id, {}, { prov: [besideProv(x, id === 'pin' ? 'top' : 'longterm')] });
    const ans = /^(accept|dismiss|follow|not_about|link|step|waits|same|merge|not_related):(\d+)$/.exec(id);
    if (ans) {      // an answer on the card: a proposal, a mail about it, a suggested link (its line goes at the click)
      const eid = +ans[2], ev = (item.evidence || []).find(e => e.id === eid), c = (ev && ev.change) || {};
      if (ans[1] === 'accept' && (c.op === 'done' || c.op === 'drop')) {      // this IS the decision: the card moves on
        ui.laterOpen = false; ui.datePick = false; delete ui.rvNotes[key];
        passAhead();
        return decideOn(key, id, {}, { prov: [[tid, { task_id: tid, op: c.op, fields: c.fields || {}, label: c.op === 'done' ? 'done' : 'dropped' }]] });
      }
      const no = ['dismiss', 'not_about', 'not_related'].includes(ans[1]);
      return decideOn(key, id, {}, { prov: [['e:' + eid, { task_id: tid, op: 'judge_evidence', fields: { evidence_id: eid, verdict: no ? 'dismissed' : 'applied' }, label: no ? 'answered' : 'accepted' }]] });
    }
    // A decision (the rule's: it stamps the review, judges the card's evidence, makes a note with Done or Drop the outcome
    // (a longer one goes to the text, and the answer says so) and stages one with Keep or Later beside it, all deciding this
    // item, so Take back takes them all). Later's day: one of the server's choices, or a date after today.
    if (id === 'until-date') { const rd = document.getElementById('rv-date'); if (!rd || !rd.value) { toast('Pick a date first'); return; } id = 'until:' + rd.value; }
    let opt = id, kind = id;
    const args = Object.assign({}, args0(extra));
    if (id.startsWith('until:')) {
      const u = id.slice(6), named = (cur.entry.later_choices || []).some(c => c.id === u);
      if (!named && !/^\d{4}-\d{2}-\d{2}$/.test(u)) return;
      if (!named && u <= ((rp.view || {}).today || data.today)) { toast('Pick a day after today'); return; }      // the rule refuses today too
      opt = 'later'; args.until = u; kind = named ? u : 'date';
    } else if (!['done', 'drop', 'keep'].includes(id)) return;
    const text = (ui.rvNotes[key] || '').trim();
    if (text) args.note = text;
    // Shut before the decision is staged: what is drawn next must not open with this one's Later menu.
    ui.laterOpen = false; ui.datePick = false; delete ui.rvNotes[key];      // only this item's note: one typed on another stays with it
    passAhead();
    return decideOn(key, opt, args, { prov: [[tid, decisionProv(tid, kind, args.until)]] });
  }
  const args0 = a => (a && typeof a === 'object' ? a : {});
  // A suggestion card's Create and Dismiss are decisions staged by the rule (review_decide, item s:<id>): the next item is
  // drawn at the click and the tray lists it; Apply makes the task (one batch with its links and the card's verdict), and
  // the batch's Undo brings the card back (Create again then reopens the same task). Take back unstages it.
  function cardRun(opt, id) {
    if (opt === 'undecide') return takeBack('s:' + id);
    if (opt === 'dismiss') { passAhead(); return decideOn('s:' + id, 'dismiss'); }
    if (opt !== 'create') return;
    const card = sgCard(id), edited = !!card && sgDirty(card);      // an untouched card is created exactly as suggested
    if (card && !sgDraft(card).name.trim()) { toast('Not staged: a task needs a name'); return; }
    passAhead();
    return decideOn('s:' + id, 'create', edited ? { draft: sgBody(sgDraft(card)).create } : {});
  }
  // A follow-up's answer is a decision staged by the rule (item f:<kind>:<task>): the next item is drawn at the click with the
  // row the rule will put (its label in the tray's words); Take back unstages it. Nothing else is a press here, and no key is.
  function followRun(id, cur) {
    const key = cur.entry.key, it = cur.entry.item || {}, kind = String(it.followup || ''), about = it.about || {};
    if (id === 'undecide') return takeBack(key);
    if (kind === 'tag') return followTagRun(id, cur);
    if (!(cur.entry.options || []).some(o => o.id === id && o.id !== 'undecide')) return;
    const tid = about.id;
    const e = kind === 'took' ? { task_id: tid, op: 'time_answer', fields: { bucket: id, how: 'review' }, label: 'your time: ' + timeSaid(id) }
      : { task_id: tid, op: 'followup_answer', fields: { kind: 'dropped', answer: id, how: 'review' }, label: 'why it went: ' + (DROP_WORD[id] || 'not sure') };
    passAhead();
    return decideOn(key, id, {}, { prov: [[key, e]] });
  }
  // A tag question's answer (task stats 1t): Right, Not sure, None of them, a kind's chip, or Not right on a signal, each an option the
  // server offered, staged by its rule with the rows it will put drawn at once. Not right on a kind is no answer here (the rule asks which
  // kind): the page's toggle shows the kinds instead, and a chip answers.
  function followTagRun(id, cur) {
    const e = cur.entry, a = (e.item || {}).asks || {};
    if (!(e.options || []).some(o => o.id === id && o.id !== 'undecide')) return;
    if (id === 'not_right' && a.list !== 'signal') return;
    const prov = followTagProv(e, id); if (!prov) return;
    passAhead();
    return decideOn(e.key, id, {}, { prov });
  }
  // The rows followups.tag_stage puts for an answer, in its order and words, drawn until the server's own replace them; null for anything
  // else. A kind's or signal's name is the entry's (his config's words, set by Python), never typed here.
  function followTagProv(entry, option) {
    const it = entry.item || {}, a = it.asks, about = it.about || {};
    if (!a || typeof a !== 'object' || typeof option !== 'string') return null;
    const tid = about.id, key = entry.key, lst = a.list, keys = Array.isArray(a.keys) ? a.keys : [], names = a.names || {};
    const was = lst === 'type' ? keys.slice() : [a.key];
    const record = (answer, now, label) => [key, { task_id: tid, op: 'followup_answer', fields: { kind: 'tag', answer, how: 'review', detail: { [lst]: { was, now }, versions: { [lst]: a.version } } }, label }];
    if (option === 'unsure') return [record('unsure', was.slice(), FOLLOW_WORD.tagUnsure)];
    if (option === 'right' || option === 'none' || (a.key != null && option === 'kind:' + a.key)) return [record('right', was.slice(), option === 'none' ? FOLLOW_WORD.tagNone : FOLLOW_WORD.tagRight)];
    if (option.startsWith('kind:')) {
      const k = option.slice(5), x = (it.kinds || []).find(x => x && x.key === k); if (!x) return null;
      return [record('not_right', [k], FOLLOW_WORD.tagKind.replace('{name}', () => x.name)),
        [`${tid}:tags:type`, { task_id: tid, op: 'tag', fields: { lists: { type: [k] } }, label: tagListSaid('type', [k], { type: { [k]: x.name } }) }]];
    }
    if (option === 'not_right' && lst === 'signal') {
      const rest = keys.filter(k => k !== a.key && Object.prototype.hasOwnProperty.call(names, k));
      return [record('not_right', [], FOLLOW_WORD.tagNot.replace('{name}', () => a.name)),
        [`${tid}:tags:signal`, { task_id: tid, op: 'tag', fields: { lists: { signal: rest } }, label: tagListSaid('signal', rest, { signal: names }) }]];
    }
    return null;
  }
  // A group of alike new tasks (spoken Review 2d, design 6.9). Keep all (and the suggested answer, which is Keep all there)
  // stages one Keep per task not yet decided, each its own row in the tray (Undo on one takes back that one); a task is
  // decided by itself with its own key, and the group stays in front until the last one is; Open takes the task out of the
  // group and brings it in front; One by one puts the tasks in the group's place. What each press stages is drawn at the click.
  function groupRun(id, cur) {
    const e = cur.entry, gk = e.key, ms = (e.item || {}).members || [];
    const open = ms.filter(m => (m.state === 'waiting' || m.state === 'passed') && m.task && !staged.has(m.task.id));
    if (id === 'keep_all' || (id === 'rec' && e.recommendation)) {
      if (!open.length) return;
      ui.rvMemberLater = null;
      passAhead();
      // The suggested answer names what was shown (its steps, the tasks drawn undecided): the server stages it only when it
      // is still the answer, else it answers 409 with the pass and the card is drawn again.
      const args = id === 'rec' ? { steps: e.recommendation.steps || [], members: open.map(m => m.key) } : {};
      return decideOn(gk, id, args, { prov: open.map(m => [m.task.id, decisionProv(m.task.id, 'keep')]) });
    }
    if (id === 'one_by_one') { ui.rvMemberLater = null; return passRegroup(gk, 'one_by_one'); }
    const m = /^member:(t:(\d+)):(done|drop|keep|later|open|until:(tomorrow|fri|nextweek))$/.exec(id); if (!m) return;
    const mk = m[1], tid = +m[2], what = m[3];
    if (what === 'later') { ui.rvMemberLater = ui.rvMemberLater === mk ? null : mk; render(); return; }
    ui.rvMemberLater = null;
    if (what === 'open') { passRegroup(gk, 'take_out', tid); return passMove('goto', mk); }
    if (open.length === 1 && open[0].key === mk) passAhead();      // the last one decided: the group is, and the next item comes
    if (what.startsWith('until:')) return decideOn(mk, 'later', { until: m[4] }, { prov: [[tid, decisionProv(tid, m[4])]] });
    return decideOn(mk, what, {}, { prov: [[tid, decisionProv(tid, what)]] });
  }
  // One change of a group in the pass (POST …/group: take one out, or one by one), queued like a move behind the presses
  // before it; the answer's pass is drawn.
  function passRegroup(key, op, taskId) {
    const v = rp.view; if (!v || !v.id) return;
    const body = { key, op, device: deviceLabel() };
    if (taskId != null) body.task_id = taskId;
    rp.said = ''; rp.inflight++;
    const run = async () => {
      let r;
      try { r = await api('/api/review/pass/' + v.id + '/group', { method: 'POST', body: JSON.stringify(body) }); }
      catch (e) {
        if (e && e.message !== 'signed out') toast('Not changed: ' + (e.detail || (e.network ? 'no connection' : e.message)));
        passAnswer(e && e.body && 'pass' in e.body ? e.body.pass : undefined, true);
        return;
      }
      passAnswer('pass' in r ? r.pass : undefined, true);
    };
    tray.busy = tray.busy.then(run, run);
    return tray.busy;
  }
  // The suggested answer (spoken Review 2c, design 6.8): the option `rec` with the steps it shows, which the server
  // expands through the rule, exactly as the same presses one by one. What those presses would draw at
  // the click is drawn now; the note rides on the step that takes one (Done, Drop, Keep, Later), else it stays in the box.
  // It moves on as a decision does: when the answer holds a decision, or settles an undecided item.
  function recRun(cur) {
    const e = cur.entry, r = e.recommendation; if (!r) return;
    const key = e.key, item = e.item || {}, tid = (item.task || {}).id, steps = r.steps || [];
    // The steps go with it: the server stages the answer only when it is still the one drawn here (else 409 and the pass,
    // drawn again), so evidence that came after this card was drawn never turns the press into an answer nobody saw.
    const args = { steps }, prov = [];
    const text = (ui.rvNotes[key] || '').trim(), takes = steps.some(s => REC_NOTE_TAKERS.includes(s));
    if (text && takes) args.note = text;
    for (const s of steps) {
      const m = /^(accept|follow|link):(\d+)$/.exec(s);
      if (s === 'done' || s === 'drop' || s === 'keep') prov.push([tid, decisionProv(tid, s)]);
      else if (s === 'dismiss' && cur.kind === 'card') prov.push(...cardProv(key, 'dismiss'));
      else if (m) {
        const eid = +m[2], ev = (item.evidence || []).find(x => x.id === eid), c = (ev && ev.change) || {};
        if (m[1] === 'accept' && (c.op === 'done' || c.op === 'drop')) prov.push([tid, { task_id: tid, op: c.op, fields: c.fields || {}, label: c.op === 'done' ? 'done' : 'dropped' }]);
        else prov.push(['e:' + eid, { task_id: tid, op: 'judge_evidence', fields: { evidence_id: eid, verdict: 'applied' }, label: 'accepted' }]);
      }
    }
    ui.laterOpen = false; ui.datePick = false;
    if (args.note) delete ui.rvNotes[key];      // only this item's note, and only when it went with the answer
    // A link alone settles the item only when the link was all it was here for (beside fading, slipped or mail to read the
    // decision is still the owner's, and the item stays in front).
    if (r.answer !== 'link' || ((e.state === 'waiting' || e.state === 'passed') && (item.reasons || []).every(x => x === 'link_suggested'))) passAhead();
    return decideOn(key, 'rec', args, { prov });
  }
  const REC_NOTE_TAKERS = ['done', 'drop', 'keep', 'later'];
  // The suggested answer on the card: one wide button (key a) with why under it, in plain words; or, where the rules would
  // have suggested closing a task the design calls risky, the sentence that says none is suggested and why.
  function recHtml(entry) {
    const r = entry && entry.recommendation;
    if (!r) return entry && entry.rec_held ? `<div class="rvrec held"><span class="lead">No suggested answer</span><span class="basis">${esc(entry.rec_held)}</span></div>` : '';
    return `<div class="rvrec"><span class="lead">Suggested answer</span><button class="btn rec" data-opt="rec" title="Stage the suggested answer (a); nothing is written until Apply">${esc(r.label)}<kbd>a</kbd></button><span class="basis">${esc(r.basis)}</span></div>`;
  }
  // The decision button the suggestion is (one step, that decision) wears a ring, so the phone's bar shows it too.
  const recRing = (entry, id) => { const r = entry && entry.recommendation; return !!r && (r.steps || []).length === 1 && r.steps[0] === id; };
  // ---------- Review (stage 4b): link reasons in words, link suggestions ----------
  // A link reason's colour; any other reason keeps the rule it had (last call red, new / back teal, else amber).
  const REASON_CLS = { freed: 'ok', steps_done: 'ok', blocker_gone: 'warn', linked_changed: 'chg', link_suggested: 'new', ripple: 'chg' };
  // The card's reason line: the server's sentence for a link reason (every Task-N in it opens that task),
  // else the reason's label; then the other reasons and the planner's and the ripple's flags.
  // A card whose only proposals (ripples aside) are mail cards ("This mail is about Task-N") says From your
  // mail, not Planner suggests, and its planner flag adds nothing: the mail line under it says it.
  function reasonText(item) {
    const { reasons, primary, flags } = item, said = (item.texts || {})[primary];
    const props = (item.evidence || []).filter(e => e.change && e.by !== 'ripple');
    const mailOnly = props.length > 0 && props.every(e => e.change.op === 'follow_thread');
    const label = r => r === 'planner' && mailOnly ? 'From your mail' : ((rp.view || {}).labels || {})[r] || r;
    const head = said ? esc(said).replace(/Task-(\d+)/g, '<a href="/t/$1" data-open-task="$1">Task-$1</a>') : esc(label(primary));
    const flag = k => flags && flags[k] && !(k === 'planner' && mailOnly) ? ` · <b>${esc(flags[k])}</b>` : '';
    return head + (reasons.length > 1 ? ' · also ' + esc(reasons.slice(1).map(label).join(', ')) : '') + flag('planner') + flag('ripple');
  }
  // "This mail is about Task-N. Follow its thread?" (mail_triage's about card, a follow_thread proposal): who
  // wrote, the subject and why, then Follow its thread or Not about this. Drawn in place of the Accept line.
  function mailAboutHtml(e, tid) {
    const c = e.change || {}, m = c.mail || {}, f = c.fields || {}, subject = m.subject || f.subject || '';
    const from = [m.sender ? esc(m.sender) : '', subject ? `“${esc(subject)}”` : ''].filter(Boolean).join(' · ');
    const hint = from || e.reason ? ` <span class="hint">— ${from}${from && e.reason ? ', ' : ''}${e.reason ? esc(e.reason) : ''}</span>` : '';
    return `<div class="extra mailabout"><span class="chip">From your mail</span><span>This mail is about Task-${tid}. Follow its thread?${hint}</span>`
      + `<button class="btn small primary" data-opt="follow:${e.id}">Follow its thread</button><button class="btn small" data-opt="not_about:${e.id}">Not about this</button></div>`;
  }
  // Which of two tasks a merge keeps when the suggestion does not say: the Canvas row, else the older, else
  // the lower id (relations.default_survivor's rule, on what the page holds).
  function defaultKeep(a, b) {
    const A = nameOf(a) || {}, B = nameOf(b) || {}, ca = A.source === 'Canvas', cb = B.source === 'Canvas';
    if (ca !== cb) return ca ? a : b;
    const ka = A.created_at || '', kb = B.created_at || '';
    return ka !== kb ? (ka < kb ? a : b) : Math.min(a, b);
  }
  const suggestionKeep = (s, card) => s.keep != null ? s.keep : defaultKeep(card, s.other);
  // A suggested link on the card: the question, one tap to confirm it, or Not related. Gone once either is staged.
  function linkSuggestionsHtml(item) {
    const card = item.task.id;
    return (item.link_suggestions || []).filter(s => !suggestionStaged(s.evidence_id)).map(s => {
      const N = s.other, out = s.dir === 'out', T = `<span class="code">Task-${N}</span>${s.other_name ? ' ' + esc(s.other_name) : ''}`;
      const btn = (act, words, primary) => `<button class="btn small${primary ? ' primary' : ''}" data-opt="${act === 'not' ? 'not_related' : act}:${s.evidence_id}">${esc(words)}</button>`;      // the rule's answers
      let q, bs;
      if (s.kind === 'same_as') { q = `Same task as ${T}?`; bs = btn('merge', `Merge into ${suggestionKeep(s, card)}`, true) + btn('not', 'Not the same'); }
      else if (s.kind === 'part_of' || s.kind === 'waits_on') {
        q = s.kind === 'part_of' ? (out ? `Part of ${T}?` : `${T} is a step of this?`) : (out ? `Waits on ${T}?` : `${T} waits on this?`);
        bs = btn('link', 'Link', true) + btn('not', 'Not related');
      } else { q = `Related to ${T}?`; bs = btn('step', 'is a step of it') + btn('waits', 'waits on it') + btn('same', 'is the same task') + btn('not', 'Not related'); }
      return `<div class="extra lsug"><span class="chip">Suggested link</span><span>${q}</span>${bs}${s.why ? `<span class="hint">— ${esc(s.why)}</span>` : ''}</div>`;
    }).join('');
  }
  // What a suggestion's button stages: the link or merge, carrying the suggestion (the server judges it with the
  // change), or the suggestion dismissed.
  // The chips under a Review card's name; drawn again in place when the card's editor stages a change (editRefresh).
  function reviewSubHtml(x) {
    const d = fmtDue(x.due);
    return `<span class="code">Task-${x.id}</span><span class="chip proj">${esc(x.project || '—')}</span>${d ? `<span class="chip due ${d.days < 0 ? 'crit' : ''} ${x.hard ? 'hard' : ''}">${d.label}</span>` : '<span class="chip">no date</span>'}<span class="chip eff">${esc(x.effort || '?')}</span>${x.rel && x.rel.steps_total ? stepsChip(x.rel) : ''}<span class="chip">${x.mentions} mention${x.mentions === 1 ? '' : 's'}</span><span class="chip">score ${x.score}</span>`;
  }
  // Review's editor (2026-11-18): everything an opened task offers for changing it, in the card. The fields stage
  // beside the decision (stageEdit); the linked tasks (with Remove) arrive with the task's own payload, read with
  // `peek` so that looking here does not mark its neighbours seen; then Link a task, Add a step and More's line.
  function rvEditHtml(x) {
    const id = x.id;
    return `<div class="rvedit" data-rvedit="${id}">${editorHtml(x)}<div data-dlinks="${id}">${detailAsyncHtml(id, true)}</div>${linkByHandHtml(x)}${moreHtml(x, true)}</div>`;
  }
  // Who wrote and about what, behind "Thread updated" and "Mentioned in Slack" (spoken Review 2b, design 6.7): the
  // server's evidence_lines, one per mail or Slack row, under the reason line. Every value through esc; the server
  // never sends an address alone ("someone"). A time this week reads "Fri 9:00 AM", an older one "Nov 9".
  function evWhen(iso) {
    if (!iso) return '';
    const d = new Date(iso); if (isNaN(d)) return '';
    return Math.abs(startOfDay(TODAY()) - startOfDay(d)) < 6 * 86400000 ? fmtWhen(iso) : d.toLocaleDateString([], { month: 'short', day: 'numeric' });
  }
  function evidenceLinesHtml(item) {
    const ls = (item && item.evidence_lines) || [];
    if (!ls.length) return '';
    const when = l => evWhen(l.at) ? ` · <span class="evt">${esc(evWhen(l.at))}</span>` : '';
    return `<div class="evl">${ls.map(l => {
      if (l.kind === 'handoff') return `<div class="evho"><span class="evk" aria-label="Claude Code">›_</span> ${esc(l.label)}${l.text ? ` · <span data-others="text">“${esc(l.text)}”</span>` : ''}${when(l)}</div>`;      // stage 5: Python's label, then the session's report as text
      if (l.kind === 'mail') return `<div><span class="evk" aria-label="Mail">✉</span> ${l.maybe ? 'may be from ' : ''}<b>${esc(l.who)}</b>${l.reply ? ' replied' : ''}${l.subject ? ` · “${esc(l.subject)}”` : ''}${when(l)}</div>`;
      if (l.label != null) return `<div><span class="evk" aria-label="Slack">#</span> ${esc(l.label)}${when(l)}</div>`;
      return `<div><span class="evk" aria-label="Slack">#</span> ${esc(l.where)} · <b>${esc(l.who)}</b>: ${esc(l.text)}${when(l)}</div>`;
    }).join('')}</div>`;
  }
  // "Show how it would be read" (spoken Review 2e): at the foot of the card, the server's sentences for the ear (spoken.py)
  // in grey, so the wording can be checked on real items without the Claude app. The page writes no words of its own here.
  function sayHtml(entry) {
    const s = entry && entry.spoken;
    if (!s) return '';
    const body = ui.rvSay ? `<div class="rvsay-text"><p>${esc(s.say || '')}</p>${s.basis ? `<p>${esc(s.basis)}</p>` : ''}${s.question ? `<p class="q">${esc(s.question)}</p>` : ''}</div>` : '';
    return `<div class="rvsay"><button class="linkish" data-opt="say" aria-expanded="${!!ui.rvSay}">${ui.rvSay ? 'Hide how it would be read' : 'Show how it would be read'}</button>${body}</div>`;
  }
  // Review is one of: loading, failed, an item (a task or a suggestion card; one that left the queue says so), the
  // checkpoint after "Items per sitting", the end (everything looked at), or finished (the pass ended here).
  function renderReview() {
    const c = reviewCurrent();
    // The checkpoint holds the key of the item after it: drawn as its own thing, so Keep going brings that item in front anew
    // (Review aloud reads it, and the settle guard holds its controls).
    rp.drawing = c.state === 'checkpoint' ? 'checkpoint:' + c.key : c.key || c.state;
    followPass();
    if (aloud.info === null) aloudInfo().then(i => { if (i && i.ready) aloudRedraw(); });      // the Review aloud button, where speech is ready
    if (c.state === 'failed') return `<div class="empty">Could not load Review: ${esc(rp.failed)} <button class="btn small" data-opt="resume">Try again</button></div>`;
    if (c.state === 'loading') { if (!rp.loading) loadPass().catch(() => {}); return '<div class="empty">Loading review queue…</div>'; }      // a failure is drawn above, from rp.failed
    if (c.state === 'finished') return finishedHtml();
    if (c.state === 'empty' || c.state === 'end') return endHtml(c.pass);
    if (c.state === 'checkpoint') return checkpointHtml(c.pass);
    if (c.entry.settled) return settledHtml(c.entry, c.pass);
    return c.kind === 'card' ? cardItemHtml(c.entry, c.pass) : c.kind === 'followup' ? followItemHtml(c.entry, c.pass) : c.kind === 'group' ? groupItemHtml(c.entry, c.pass) : taskItemHtml(c.entry, c.pass);
  }
  // While Claude drives the review (spoken Review stage 3, design 7.6): one line at the top, "Through Claude · 9 of 17 ·
  // just now", from the View's `speaking` (a connector's or skill's last look under ten minutes old) and `speaking_at`.
  // Not a bar and not a control: nothing is locked, a tap here goes through the same tray and cursor.
  function spokenLineHtml(v) {
    if (!v || !v.speaking) return '';
    const c = v.counts || {}, s = Math.max(0, (Date.now() - (Date.parse(v.speaking_at) || Date.now())) / 1000);
    const when = s < 60 ? 'just now' : s < 3600 ? `${Math.round(s / 60)} min ago` : '';
    return `<div class="rvspoken" role="status"><span class="dot" aria-hidden="true"></span>Through Claude${c.position ? ` · ${c.position} of ${c.items}` : ''}${when ? ' · ' + when : ''}</div>`;
  }
  // ---------- Review aloud (design 2026-11-20-review-aloud §6, 7.1) ----------
  // The page reads the item in front as the server's sentences made into clips (POST /api/aloud/speak, then each clip's
  // audio), on the one <audio> element outside #panel; the owner answers by tapping as ever, or, where listening is on
  // (GET /api/aloud's `listen`), aloud. Two hooks into the one path: wire()'s "a new item came in front" (aloudFront) and
  // the capture-phase pointerdown, with Review's keys (aloudPress), which stops the voice before the settle guard and
  // anything else, and wins over a spoken answer on its way. After a tap nothing is confirmed aloud: the next item is
  // read. The page writes no words about a task: the bar shows the text of the clip the server sent.
  function aloudOn() { return aloud.state !== 'off'; }
  function aloudAudio() { return document.getElementById('aloud-audio'); }
  // GET /api/aloud → aloud.info (a placeholder while the first one is on its way, so it is asked for once).
  async function aloudInfo() {
    if (aloud.info === null) aloud.info = { enabled: false, ready: false, why: null, error: null, voice: null, live: null, listen: false, listen_why: null, ear_error: null };
    try { aloud.info = await api('/api/aloud'); aloudTune(aloud.info && aloud.info.tune); } catch (_) {}
    aloudPermission();
    return aloud.info;
  }
  // Whether this device lets the page use the microphone, before any tap (part 5, task 8): navigator.permissions.query, in
  // try, as aloud.perm, one of ALOUD_PERM's keys or null where the browser cannot say (no API, a name it does not know, a
  // state it does not name). Asked from aloudInfo only, never inside a tap: an await before getUserMedia makes iOS refuse
  // the microphone. The status's onchange (the newest one's alone) redraws the Settings line and the start button's title.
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
  // The sentence for this device, only where listening is `on` (the microphone is asked for only then); else nothing.
  function aloudPermText(on) { return on && aloud.perm && ALOUD_PERM[aloud.perm] || ''; }
  // Whether listening is on, as far as the page knows: Settings' Listen for answers as drawn (a change not saved yet), else
  // GET /api/aloud's `listen` (the switch AND the ear ready). The Settings line, the start button's title and the line beside it.
  function aloudListenOn() {
    const box = document.getElementById('s-review.aloud.listen');
    return box ? !!box.checked : !!(aloud.info && aloud.info.listen);
  }
  // The start button's title: what it does, and what this device says of the microphone when the session would listen.
  function aloudStartTitle() {
    const perm = aloudPermText(aloudListenOn());
    return 'Read each item aloud; answer by tapping as ever' + (perm ? ' ' + perm : '');
  }
  // In place: the line under Listen for answers (as its switch is drawn) and the start button's title, never a redraw.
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
  // Beside the start button, only while nothing is read here: a device that refused the microphone, where listening is on
  // (an iPhone never shows the button's title). Start still reads and takes taps; the bar then says the microphone was refused.
  function aloudDeniedText() { return aloud.state === 'off' && aloud.perm === 'denied' && aloudListenOn() ? ALOUD_PERM.denied : ''; }
  function aloudDeniedHtml() {
    if (!(aloud.info && aloud.info.ready)) return '';
    return `<div class="hint warn aloud-denied" id="aloud-denied">${esc(aloudDeniedText())}</div>`;
  }
  // The file's pauses and thresholds (review.aloud.tune, delivered by GET /api/aloud): only a finite number replaces a default;
  // a negative threshold that reaches the positive one would throw inside the detector, so both go back to their defaults.
  // The detector reads them at each MicVAD.new; aloudFrame reads them at every frame.
  function aloudTune(t) {
    if (!t || typeof t !== 'object') return;
    for (const name of ALOUD_TUNED) if (typeof t[name] === 'number' && isFinite(t[name])) ALOUD_EAR[name] = t[name];
    if (ALOUD_EAR.negativeSpeechThreshold >= ALOUD_EAR.positiveSpeechThreshold) {
      ALOUD_EAR.negativeSpeechThreshold = ALOUD_EAR0.negativeSpeechThreshold;
      ALOUD_EAR.positiveSpeechThreshold = ALOUD_EAR0.positiveSpeechThreshold;
    }
  }
  // The "Review aloud" button beside the position: only where speech is ready and nothing is being read here. `ready` is the
  // switch and what is installed; a worker that failed last time (`error`) does not hide it: a start is the retry.
  // While this page reads, the button keeps its slot, unseen and inert: on a phone the position line wraps around it, and
  // without it the line re-wrapped and the card moved a moment after the tap that started or stopped (2026-11-21).
  // In Assist mode the slot is a visible "Review aloud" that takes the session back to Review (aloudToReview, wired in wire()).
  function aloudStartHtml() {
    if (!(aloud.info && aloud.info.ready)) return '';
    if (aloud.state !== 'off' && aloudMode() === 'assist') return `<button class="btn small aloud-go" id="aloud-review" data-aloud="review" title="${esc(ALOUD_ASSIST.reviewTitle)}">${ALOUD_ASSIST.review}</button>`;
    if (aloud.state !== 'off') return '<span class="btn small aloud-go aloud-slot" aria-hidden="true">Review aloud</span>';
    return `<button class="btn small aloud-go" id="aloud-start" data-aloud="start" title="${esc(aloudStartTitle())}">Review aloud</button>`;
  }
  // Inside the tap, before anything is awaited: the element plays a moment of silence, which lets it play later (iOS).
  function aloudUnlock() {
    const a = aloudAudio(); if (!a) return;
    ++aloud.seq;
    a.onended = a.onerror = null; aloudUnwatch(a);
    a.src = SILENT_WAV;
    try { const p = a.play(); if (p && p.catch) p.catch(() => {}); } catch (_) {}
  }
  async function aloudWake() {
    if (aloud.wake || !(navigator.wakeLock && navigator.wakeLock.request)) return;
    try {
      const w = await navigator.wakeLock.request('screen');
      if (aloud.state === 'off' || aloud.state === 'paused' || aloud.wake) Promise.resolve(w.release()).catch(() => {}); else aloud.wake = w;
    } catch (_) {}
  }
  function aloudRelease() { const w = aloud.wake; aloud.wake = null; if (w) { try { Promise.resolve(w.release()).catch(() => {}); } catch (_) {} } }
  // The page redraws once the press in progress is over: the panel on Review (the start button comes or goes), else the bar.
  function aloudRedraw() {
    afterPress('aloud', () => { if (aloudSurface() && !typingNow()) render(); else aloudBar(); });
  }
  // The session was started with the assistant on (the start answered a page token): it may leave Review.
  function aloudAssistOk() { return aloud.pageToken !== null; }
  // The session's mode, as the server last said it: 'review' or 'assist'.
  function aloudMode() { return aloud.mode; }
  // Whether the bar is drawn here: a session in Assist mode (it holds a page token) on every tab and under a task page; any
  // other, Review mode with a token or not, on Review only, not under a task page (Ruling 11).
  function aloudSurface() { return (aloudAssistOk() && aloudMode() === 'assist') || (ui.tab === 'review' && ui.page === null); }
  // Where the page is: the tab and the task page (the one other reader of ui.tab / ui.page, beside aloudSurface).
  function aloudWhere() { return { tab: ui.tab, page: ui.page }; }
  // Review's own place: the Review tab with no task page over it.
  function aloudOnReview() { const w = aloudWhere(); return w.tab === 'review' && w.page === null; }
  // A session in Assist mode (Ruling 11): where Assist mode's rules (keys, presses, the follow) hold, on any tab.
  function aloudElsewhere() { return aloudAssistOk() && aloudMode() === 'assist'; }
  // What a say names as its front: in Assist mode the focus token the server last answered ('none' with nothing in focus);
  // in Review mode the item drawn on Review.
  function aloudFrontKey() { return aloudMode() === 'assist' ? (aloud.focus && aloud.focus.token) || 'none' : rp.drawn; }
  // POST start: true when this page now holds the live session. Each start (or Resume) has its own token: the answer of a
  // start that was given up (Stop, or Stop and Start again inside one round trip) is never taken as the session, and the
  // session it opened on the server is stopped again.
  async function aloudOpen(tok) {
    const o = aloud.startOpts || { mode: 'review' }, body = { device: deviceLabel(), mode: o.mode };
    if (o.tab != null) body.tab = o.tab;
    if (o.task_id != null) body.task_id = o.task_id;
    let r;
    try { r = await api('/api/aloud/start', { method: 'POST', body: JSON.stringify(body) }); }
    catch (e) {
      if (aloud.state === 'starting' && tok === aloud.startTok) { aloudEnd(); aloud.lost = (o.mode === 'assist' ? ALOUD_ASSIST.notStarted : 'Could not start Review aloud: ') + aloudWhy(e); aloudInfo().then(aloudBar); aloudRedraw(); }
      return false;
    }
    if (aloud.state !== 'starting' || tok !== aloud.startTok) {
      if (r && r.session) api('/api/aloud/stop', { method: 'POST', body: JSON.stringify({ session_id: r.session.id, why: 'stopped' }) }).catch(() => {});
      return false;
    }
    aloud.session = r.session;
    aloud.pageToken = typeof r.page_token === 'string' && r.page_token ? r.page_token : null; aloud.mode = 'review';
    if (aloud.pageToken !== null && o.mode === 'assist') aloud.mode = 'assist';      // Talk: the server started it in Assist mode
    return r;
  }
  // The open came back: read the front, unless the page went to the background meanwhile (then paused, as a hidden page is).
  // In Assist mode `r` (the start's answer, or null after a Resume of a session still live) goes to aloudOpenedAssist.
  function aloudOpened(r) {
    aloud.state = 'waiting';
    if (aloud.earbud && !aloud.keys) aloudMediaKeys(true);      // earbud mode: an earbud press arrives as a media key
    if (document.hidden) { aloudPause('hidden'); aloudRedraw(); return; }
    if (aloudMode() === 'assist') { aloudOpenedAssist(r); return; }
    aloudWake();
    aloudRedraw();
    aloudReadFront();
  }
  // The tap on "Review aloud": the audio unlocked and the microphone asked for first (both are allowed only inside a tap,
  // before anything is awaited), then the session, the wake lock, and the item in front read. The detector loads beside.
  // This device's switches are read here, once a session (aloudEnd lets them go): the detector is built for one or the other.
  // `opts` ({mode, tab?, task_id?}) is what the start asks for; none is Review aloud, mode review.
  async function aloudStart(opts) {
    if (aloud.state === 'starting') return;
    aloud.earbud = aloudDevice('earbud'); aloud.stype = aloudDevice('session') && aloudAudioSession() !== null;
    aloudUnlock();
    aloudMicAsk();
    aloud.startOpts = Object.assign({ mode: 'review' }, opts || {});
    const tok = ++aloud.startTok;
    aloud.state = 'starting'; aloud.lost = ''; aloud.last = ''; aloud.key = null; aloud.saidKey = null; aloud.queue = []; aloud.ahead = null; aloud.again = null; aloud.remote = null;
    aloudBar();
    aloudMicOpen();
    const r = await aloudOpen(tok);
    if (!r) return;
    aloudOpened(r);
  }
  // Everything this page holds for a session let go: the audio, the timer, the wake lock, the clips, the microphone.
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
    aloud.again = aloud.startOpts && aloud.startOpts.mode === 'assist' ? 'assist' : null;      // a session Talk started restarts as Talk
    clearTimeout(aloud.followT); aloud.followT = null; aloud.nowReq = null; aloud.nowGen = 0; aloud.focusReq = null; aloud.heardSeq = 0;
    aloud.focus = null; aloud.revs = null; aloud.remote = null; aloud.tags = null; aloud.saidFocusRev = null;
    aloud.walk = null; aloud.strip = null; aloud.walkReq = null; aloud.stripReq = null; aloud.walkRev = null; aloud.stripRev = null; aloud.listAt = 0; aloud.playing = null;      // the stack's
    aloud.cards = null; aloud.cardsReq = null; aloud.cardsRev = null; aloud.cardSaid = null; aloud.cardBusy = null;      // the holding place's: read again where they are drawn
    clearTimeout(aloud.gapT); aloud.gapT = null; aloud.lookups = null; aloud.lookupReq = null; aloud.findingSaying = null;      // stage 4's: the session's lookups and its gap
    aloud.pageToken = null; aloud.mode = 'review'; aloud.startOpts = null;
    for (const p of aloud.blobs.values()) p.then(u => URL.revokeObjectURL(u), () => {});
    aloud.blobs.clear();
  }
  // Stop (✕), leave Review ('left'), close the page ('closed': a keepalive fetch, which outlives the page).
  async function aloudStop(why) {
    if (!aloudOn()) return;
    const s = aloud.session;
    aloudEnd(); aloudBar();
    if (!s) return;      // still starting: aloudOpen stops what its answer brings
    const body = JSON.stringify({ session_id: s.id, why });
    if (why === 'closed') { try { fetch('/api/aloud/stop', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body, keepalive: true, redirect: 'manual' }).catch(() => {}); } catch (_) {} return; }
    try { await api('/api/aloud/stop', { method: 'POST', body }); } catch (_) {}
  }
  // Read the item that is drawn (rp.drawn, not the View's cursor, which runs ahead of the screen while a box has focus),
  // when it is an item with sentences; the end (or nothing to review) is the ending's sentence (speak `end`); the checkpoint
  // and a finished pass are silent. When the View is ahead the drawn item's sentences are the server's to find (POST speak by key).
  // In Assist mode the focus's line is said again instead (nothing in focus: the owner's turn).
  function aloudReadFront() {
    if (aloudMode() === 'assist') return aloudSpeakFocus();
    const key = rp.drawn, v = rp.view, cur = v && v.current;
    const isItem = typeof key === 'string' && /^[tsgf]:/.test(key);
    if (isItem && (!cur || cur.key !== key || cur.spoken)) return aloudSpeak(key);
    if (key === 'end' || key === 'empty') return aloudSpeak(null, 'end');
    if (key === 'finished' && rp.finished && rp.finished.why === 'applied') return aloudFinish();      // B9: an Apply elsewhere ended it
    aloudHush();
  }
  // The pass the ending belongs to: the View's id, else the screen's name (nothing to review has no pass).
  function aloudPassKey() { return rp.view && rp.view.id != null ? rp.view.id : String(rp.drawn); }
  // Hook 1, from wire(): a new item came in front (a press, a follow, a load, a spoken answer). A turn still on its way is
  // not drawn when it comes (the front it was about has gone); reply clips a spoken answer left (`lead`) are said first.
  // The end (or nothing to review) coming in front says the ending once per pass (the server's words: what is staged and how
  // to apply it; no question is drawn for it). A pass that an Apply ended says that everything is applied and stops: after
  // the reply being said, when one is.
  function aloudFront(key) {
    if (!ALOUD_LIVE.includes(aloud.state)) return;      // off; starting reads the front itself; paused waits for Resume
    if (aloudMode() === 'assist') return;      // Assist mode: Review's item in front is not what is read (the focus is)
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
  // Hook 2, the capture-phase pointerdown (and Review's keydown): while reading, a press on a control, or one of Review's
  // keys on no text box, stops the voice at once; the press then does what it does. A finger on the card's text (a scroll)
  // and the bar's own buttons do not. A reading cut short counts as read out. While a turn is on its way (hearing) a press
  // the server counts wins: that turn's answer is neither drawn nor played and its request is let go (the server drops the
  // turn by its press count; the press's own answer and the follow bring what landed); any other press (a tab, the list, a
  // link, Space) leaves the turn's answer to be drawn and said, as the server takes it (fix pass B5). While listening, an
  // utterance under way is not sent, and a question asked is let go. In waiting, listening and asking any press puts off the pause.
  function aloudPress(e) {
    const st = aloud.state;
    if (st === 'waiting' || st === 'listening' || st === 'asking') aloudIdle();
    const t = e && e.target;
    if (!t || !t.closest || t.closest('#aloud')) return;
    if (e.type === 'keydown') {
      if (e.ctrlKey || e.metaKey || e.altKey || t.closest('input, select, textarea, [contenteditable]') || !(aloudElsewhere() && !aloudOnReview() ? ALOUD_OFF_KEYS : ALOUD_KEYS).includes(e.key)) return;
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
    if (aloud.claude) { aloudTagCut(aloudCountsSure(e)); aloudLetReplyGo(counted); return; }
    if (st === 'speaking') {
      if (aloud.key && aloud.keyRead === aloud.key) aloudSaid(aloud.key);      // one of its own clips was heard, not only a reply before it
      aloudTagCut(aloudCountsSure(e));      // Assist mode: a line cut by a press the server certainly counts is heard (any other cut: not)
      aloudHush();
      return;
    }
    if (st === 'hearing') { if (counted) { aloud.turn = 0; aloudLetGo(); aloudListen(); } return; }
    if (aloud.uttFront) aloud.discard = true;
    if (st === 'asking' && counted) { aloud.state = 'listening'; aloudBar(); }
  }
  // The press is one the server counts: one of Review's decision or move keys, a Review option in the panel that is not only
  // drawn (the list, the reading line, Later's menu, a date picker, a reload) and that the settle guard lets through, or the
  // tray's Apply. The settle guard's test is wire()'s own, on its clock (ruling 28, item 7): a press it drops reaches no
  // route, so the turn's answer and the question stay.
  // In Assist mode (aloudElsewhere), aloudCountsElsewhere's broader guess, but with `strict` (aloudCountsSure).
  // `strict` (aloudCountsSure): Review's own rule below whatever the mode, never the guess.
  function aloudCounts(e, strict) {
    const t = e && e.target;
    if (aloudElsewhere() && !strict) return aloudCountsElsewhere(e);
    if (e.type === 'keydown' && ALOUD_PRESS_KEYS.includes(e.key)) return true;
    const b = t && t.closest && t.closest('[data-opt]');
    if (b) {
      const opt = String((b.dataset || {}).opt || '');
      if (!(b.closest && b.closest('#panel')) || ALOUD_NOT_PRESS.test(opt)) return false;
      return !(rvSettles(opt, !!b.closest('.review .card')) && Date.now() - rp.drawnAt < RV_SETTLE_MS);
    }
    return !!(t && t.closest && t.closest('#tray-apply, #tray-apply-sel'));
  }
  // A sentence's reply let go by a press (aloudPress, or an earbud's media key, aloudMediaAction): the voice stopped, nothing more
  // of it said. After a press the server does not count, its turn is let go there by the next say (A8) and the tray and the
  // pass are read again; a counted press's answer brings the next item.
  function aloudLetReplyGo(counted) {
    const c = aloud.claude;
    if (!counted) aloudReleased(c, true);      // the server's turn was not passed: the next say lets it go there (A8)
    aloudLetGo(); aloud.turn = 0; aloudHush(); if (!counted) aloudReread();
  }
  // The say on its way is let go: aborted, its bound cleared; its answer or failure is never this page's. So is a sentence's
  // reply being followed (aloudReplyGo).
  function aloudLetGo() {
    const req = aloud.sayReq; aloud.sayReq = null;
    clearTimeout(aloud.sayT); aloud.sayT = null;
    if (req && req.ac) { try { req.ac.abort(); } catch (_) {} }
    aloudReplyGo();
  }
  // A Claude reply let go for any reason but a press the server counts (A8): its seq rides on the next say (`released`), and
  // with `place` (an uncounted press) the card's conversation is read again once the server's turn has ended (B10). Not after
  // the reply's final came: the server's turn has ended by then.
  function aloudReleased(c, place) {
    if (!c || c.done) return;
    aloud.released = c.seq;
    if (place && /^[ts]:\d+$/.test(String(c.front || ''))) aloud.placeAfter = { seq: c.seq, front: c.front, left: 2 };
  }
  // The card's conversation of `front` read again (after the press that let its reply go, once the turn has ended).
  function aloudPlaceReload(front) {
    const m = /^([ts]):(\d+)$/.exec(String(front || ''));
    if (m) afterPress('aloud-place', () => loadPlace(placeOf(m[1] === 't' ? 'review' : 'suggestion', +m[2])));
  }
  // A sentence's reply let go: the poll aborted (its late answer is never this page's), both bounds cleared, the turn forgotten.
  // The caller says what comes next (aloud.turn, the voice, listening).
  function aloudReplyGo() {
    const req = aloud.replyReq; aloud.replyReq = null;
    clearTimeout(aloud.replyT); aloud.replyT = null; clearTimeout(aloud.claudeT); aloud.claudeT = null;
    aloud.claude = null; aloud.waitHint = false;
    if (req && req.ac) { try { req.ac.abort(); } catch (_) {} }
  }
  // Audio off; the item stays what it was; the owner's turn (listening, or waiting with no microphone).
  function aloudHush() {
    ++aloud.seq;
    const a = aloudAudio(); if (a) a.pause();
    aloud.queue = []; aloud.lead = null; aloud.fetching = 0; aloud.then = 'listen'; aloud.hold = false;
    aloudTagsDrop();
    aloudListen();
  }
  function aloudIdle() {
    clearTimeout(aloud.idle);
    aloud.idle = setTimeout(() => { if (aloud.state === 'waiting' || aloud.state === 'listening' || aloud.state === 'asking') aloudPause('idle'); }, ALOUD_IDLE_MS);
  }
  // POST said once per item: the last `say` clip ended, or a press cut the reading short.
  function aloudSaid(key) {
    const s = aloud.session; if (!s || aloud.saidKey === key) return;
    aloud.saidKey = key;
    api('/api/aloud/said', { method: 'POST', body: JSON.stringify({ session_id: s.id, key }) })
      .catch(e => { if (e && e.status === 409 && aloud.session === s) aloudLost((e.body || {}).live, (e.body || {}).why); });
  }
  function aloudWhy(e) { return (e && (e.detail || (e.network ? 'no network' : e.message))) || 'unknown'; }
  // A speak, a clip or a play that failed: someone else has the session (409), Review aloud was switched off or speech went
  // (400), the sign-in expired (the page's own screen), or the item could not be read (503 and the rest: said on the bar).
  function aloudFailed(e) {
    if (e && e.status === 409) { aloudLost((e.body || {}).live, (e.body || {}).why); return; }
    if (e && e.message === 'signed out') { aloudEnd(); aloudBar(); return; }
    if (e && e.status === 400) { aloudEnd(); aloud.lost = 'Review aloud stopped: ' + aloudWhy(e); aloudInfo().then(aloudBar); aloudRedraw(); return; }
    if (aloud.then === 'done') { aloudStop('stopped'); aloudRedraw(); return; }      // the pass ended with an Apply: it stops even unsaid
    ++aloud.seq;
    const a = aloudAudio(); if (a) a.pause();
    aloud.queue = []; aloud.lead = null; aloud.fetching = 0; aloud.then = 'listen'; aloud.hold = false; aloud.last = 'Could not read this item: ' + aloudWhy(e);
    aloudTagsDrop();
    aloudListen();
    if (e && e.status === 503) aloudInfo();      // the worker's failure is now GET /api/aloud's `error`: what Settings shows stays current
  }
  // One clip's audio as a blob URL: fetched once (the page's own fetch: the cookie, a redirect seen as a sign-out), kept
  // newest last, the oldest not in the queue revoked past ALOUD_BLOBS.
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
  // POST speak for the item; its clips queued and played in the server's order; then the item ahead made and fetched.
  // Reply clips a spoken answer left (`lead`) play first, at once, while the item's own are asked for. With `say` (the
  // ending, `end`) a fixed sentence of the server's is read in the item's place, and the pass is noted as told.
  async function aloudSpeak(key, say) {
    const seq = ++aloud.seq, s = aloud.session;
    if (say) { key = null; if (say === 'end') aloud.endSaid = aloudPassKey(); }
    aloudDeaf();
    const a = aloudAudio(); if (a) a.pause();
    clearTimeout(aloud.idle);
    const lead = aloud.lead || []; aloud.lead = null;
    if (!lead.length) aloud.question = null;
    if (aloud.noteSeen) { aloud.note = ''; aloud.noteSeen = false; }
    aloudTagsDrop();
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
  // The item ahead (the View's `ahead`), asked for once: the server makes its clips after this item's, and they are fetched
  // one at a time, so the next item plays at once after a tap.
  function aloudAhead() {
    const v = rp.view, n = v && v.ahead, s = aloud.session;
    if (!s || !n || !n.spoken || n.key === aloud.ahead || !ALOUD_LIVE.includes(aloud.state)) return;
    aloud.ahead = n.key;
    api('/api/aloud/speak', { method: 'POST', body: JSON.stringify({ session_id: s.id, key: n.key }) })
      .then(r => { for (const c of r.clips || []) aloud.chain = aloud.chain.then(() => aloud.session === s ? aloudClip(c.id).then(() => {}, () => {}) : null); })
      .catch(e => { if (e && e.status === 409 && aloud.session === s) aloudLost((e.body || {}).live, (e.body || {}).why); });
  }
  // The next clip of the queue, when `seq` is still the newest play. Its end plays the one after; the last `say` clip's end
  // reports the item read out (so before anything is heard about it); the queue's end is the owner's turn (aloudQueueEnd).
  // The detector is paused before every clip plays: the app never hears itself.
  // `fail` is what a failure does: a session's (aloudFailed), or Play's in Settings (aloudSampleFailed), which has no session.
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
      aloudTagEnded(c);      // Assist mode: the last clip of a focus line or a list page heard to its end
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
    try { const p = a.play(); if (p && p.catch) p.catch(err => { if (seq === aloud.seq && err && err.name === 'NotAllowedError') { if (fail === aloudFailed) aloudPause('refused'); else fail(err); } }); aloudTagBegan(c, p, seq); } catch (_) {}
    aloudBar();
    if (aloud.queue[1]) aloudClip(aloud.queue[1].id).catch(() => {});      // the next sentence while this one plays
  }
  // The watchdog for a clip that stops without ending (part 5's fix pass, R6): a session's clip, once it plays (`playing`),
  // whose playback clock stands still ALOUD_EAR.stallMs, or a `pause` the page did not cause, pauses the session as Pause
  // does, with ALOUD_MIC.stalled on the bar. The page's own pauses bump aloud.seq first, so they are not it; nor is the
  // `pause` the spec fires just before `ended` at a clip's natural end (a.ended), one on a hidden page (the ordinary hidden
  // pause), one after the element plays again (a stale event), or, in earbud mode, one while the page reopens or lets go of the
  // microphone (played once, then the timer judges). Set in aloudPlayNext; taken off at a clip's end, its failure, aloudEnd,
  // aloudUnlock and aloudSampleStop.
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
  // The timer, from now: it acts only when this clip is still the one, the session still reads, the page is shown and the
  // clock has not moved (moved: set again). `loose`: after the page's own pause in earbud mode a paused element counts too.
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
  function aloudUnwatch(a) {
    clearTimeout(aloud.stallT); aloud.stallT = null; aloud.stallLoose = false;
    if (a) a.onplaying = a.onpause = a.ontimeupdate = null;
  }
  // The voice stopped by itself: as a lost microphone is said (aloudMicGone), the sentence on the bar, then paused; never said
  // aloud (only a quiet pause speaks), and a Claude reply is let go by the pause (`released`). Resume reads the item again.
  // The element keeps no clip afterwards: a play the page did not start (a system media key, a headset button) plays nothing.
  function aloudStalled() {
    const a = aloudAudio();
    aloudUnwatch(a);
    aloud.note = ALOUD_MIC.stalled; aloud.noteSeen = true; aloud.noteFull = null;
    aloudPause('stalled');
    if (a) { a.onended = a.onerror = null; try { a.removeAttribute('src'); a.load(); } catch (_) {} }
  }
  // A queue played to its end: what the last answer asked for (read the front again, pause, stop), else the owner's turn.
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
  // A reply clip failed: the session's own failures as any clip's (lost, switched off, signed out); else the reply's other
  // clips go, the failure is said once on the bar (`note`: where the owner's turn comes, or the stopped bar's line), and the
  // queue goes on: the next item's own clips after a lead, else the queue's end, which does what the reply was to do next
  // (stop, pause, read again, listen) and lets the hold go.
  function aloudReplyFailed(e, seq) {
    if (e && (e.status === 409 || e.status === 400 || e.message === 'signed out')) { aloud.hold = false; aloudFailed(e); return; }
    const a = aloudAudio(); if (a) a.pause();
    aloud.queue = aloud.queue.filter(q => q.part !== 'reply');
    aloudTagsDrop();
    aloud.note = 'Could not play the reply: ' + aloudWhy(e); aloud.noteSeen = false;
    if (e && e.status === 503) aloudInfo();
    aloudPlayNext(seq);
  }
  // The server's reply to a turn, played as a queue (the bar shows each clip's text), then `then` (given, or as it stands).
  function aloudReply(clips, then) {
    const seq = ++aloud.seq;
    aloudDeaf();
    clearTimeout(aloud.idle);
    if (then) aloud.then = then;
    aloudTagsDrop();
    aloud.queue = (clips || []).slice(); aloud.fetching = 0; aloud.state = 'speaking';
    aloudBar();
    aloudPlayNext(seq);
  }
  // A fixed sentence (session.SAID), played without changing the state.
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
  // In the background, under a task page, quiet too long, asked aloud, or the microphone lost: the voice stops, the detector
  // is paused and the wake lock goes; Resume is a tap (iOS allows audio only inside one). Only a quiet pause says so aloud. A
  // turn still on its way is drawn when it comes, and nothing of it is said. Paused for hiddenCloseMs, hidden or not, the
  // microphone is let go (the browser's indicator must not stay on while nothing listens; C6); Resume asks for it again.
  function aloudPause(why) {
    if (!ALOUD_LIVE.includes(aloud.state)) return;
    if (aloud.claude) { aloudReleased(aloud.claude); aloudReplyGo(); aloud.turn = 0; aloudReread(); }      // a sentence's reply is let go (nothing of it is said while paused); what it staged is read
    ++aloud.seq;
    aloudDeaf();
    const a = aloudAudio(); if (a) a.pause();
    clearTimeout(aloud.idle); aloud.idle = null;
    aloud.queue = []; aloud.last = ''; aloud.lead = null; aloud.then = 'listen'; aloud.hold = false; aloud.fetching = 0; aloud.question = null; aloud.state = 'paused';
    aloudTagsDrop();
    if (aloud.findingSaying !== null || aloud.gapT !== null) { clearTimeout(aloud.gapT); aloud.gapT = null; aloud.findingSaying = null; }      // stage 4: right after Resume is a gap again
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
  // The tap on Resume: the audio unlocked first, the audio context woken and a microphone whose stream ended asked for again
  // (all inside the tap); a session the server ended meanwhile is started again; the front read.
  // `byKey`: an earbud's play key (aloudMediaAction), outside any tap: a detector whose stream ended is kept, and its start asks
  // for the stream again when the owner's turn comes (aloudStreamNow, which pauses with "tap Resume" when that is refused).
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
    let r = null;
    if (!(info && info.live && s && info.live.id === s.id)) {
      if (byKey) { aloudLost(info && info.live); return; }      // a key never takes a session over (M2): a Resume tap does
      r = await aloudOpen(tok);
      if (!r) return;
    }
    aloudOpened(r);
  }
  // The page went to the background: paused, as before (the pause's own timer lets the microphone go after hiddenCloseMs,
  // C6). Coming back changes nothing: Resume is a tap.
  function aloudHidden(hidden) {
    if (hidden) aloudPause('hidden');
    if (hidden) { clearTimeout(aloud.followT); aloud.followT = null; } else aloudFollowEnsure();      // the follow waits for the page to be shown again
  }
  // Not this page's any more: another device took it over, or the server ended it (a restart, quiet too long).
  function aloudLost(live, why) {
    if (!aloudOn()) return;
    const assist = aloudMode() === 'assist';
    aloudEnd();
    aloud.lost = live ? `Review aloud moved to ${live.device || 'another device'}` : 'Review aloud stopped. Tap to start again.';
    if (assist) {      // Assist mode's own words; a takeover leaves the remote bar's session known, so Take over can take it back
      aloud.lost = live ? ALOUD_ASSIST.moved.replace('{device}', () => live.device || 'another device') : ALOUD_ASSIST.stopped;
      if (live && live.id != null) aloud.remote = { id: live.id, device: String(live.device || ''), mode: null, focus: null, closed: false };
      aloud.again = 'assist';      // its Start again starts Assist mode again, and render keeps the sentence off Review
    }
    aloudRedraw();
  }
  // ---------- the assistant, stage 2B: Assist mode in the bar (Task 6) ----------
  // A session that holds a page token (started with the assistant on) may leave Review: the server says its mode on every
  // answer (`mode`, with `focus` and `revs`), and in Assist mode a say names the focus token as its front. Everything here is
  // gated on Assist mode (or on a remote session in Assist mode): a Review-mode session on Review does what 8fb301c's did.
  // An answer's mode and focus taken in (a say, a reply's final, a focus or a speak answer): Assist mode keeps the focus the
  // server answered and its revisions; true when the answer took the session back to Review mode (the caller then brings the
  // page to Review, Planner's call 5). An answer with no `mode` (a server before 2B, a Review-only session) changes nothing.
  function aloudModeFrom(r) {
    if (!r || typeof r !== 'object' || !aloudAssistOk() || !aloudOn()) return false;
    if (r.mode === 'review') {
      if (aloudMode() !== 'assist') return false;
      aloud.mode = 'review'; aloud.focus = null; aloud.revs = null; aloud.saidFocusRev = null; aloud.nowGen++;
      aloud.walk = null; aloud.strip = null; aloud.walkReq = null; aloud.stripReq = null; aloud.walkRev = null; aloud.stripRev = null; aloud.playing = null;      // the stack goes with Assist mode
      return true;
    }
    if (r.mode !== 'assist') return false;
    if (aloudMode() !== 'assist') { aloud.mode = 'assist'; aloud.key = null; aloud.keyRead = null; }      // Review's item is not what is read now
    aloud.nowGen++;      // newer than any look of the follow on its way
    if (Object.prototype.hasOwnProperty.call(r, 'focus')) aloud.focus = r.focus && typeof r.focus === 'object' ? Object.assign({}, r.focus, { heard: !!r.focus.heard }) : null;
    if (r.revs && typeof r.revs === 'object') { aloud.revs = Object.assign({}, r.revs); if (r.revs.focus != null) aloud.saidFocusRev = r.revs.focus; aloudStackRevs(r.revs); }
    if (r.lookup && typeof r.lookup === 'object') aloudLookupSeen(r.lookup);      // stage 4: the session's newest lookup (absent: none)
    return false;
  }
  // Back to review, held here: the Review tab, where the item is read (Planner's call 5).
  function aloudBackTo() {
    if (!aloudOnReview()) go('review');
  }
  // After an Assist start (Talk, Take over, a Resume that opened a new session): its focus and its clips (tagged), played as a
  // reply; nothing to say: listening, silent (D16). `r` null (a Resume of the session still live): the focus's line again.
  function aloudOpenedAssist(r) {
    aloudWake();
    if (r && typeof r === 'object') { aloudModeFrom({ mode: 'assist', focus: r.focus || null }); if (r.status && r.status !== 'ok') aloudStatusNote(r.status, r.into); }
    aloudWalkGet(); aloudStripGet();      // the stack: what the voice works through, and the conversation so far
    aloudRedraw();
    const clips = r && Array.isArray(r.clips) ? r.clips : [];
    if (clips.length) aloudReply(clips);
    else if (!r && aloud.focus) aloudSpeakFocus();
    else aloudListen();
  }
  // A sentence of the page's own on the bar (a status, a refusal): shown at the owner's turn, never said.
  function aloudNote(words) {
    aloud.note = String(words || ''); aloud.noteSeen = false; aloud.noteFull = null;
    aloudBar();
  }
  // The focus route's or the start's status when it is not ok: the task is gone, closed, or merged into another.
  function aloudStatusNote(status, into) {
    const w = ALOUD_ASSIST.status[status];
    if (w) aloudNote(w.replace('{into}', () => String(into == null ? '' : into)));
  }
  // The focus's line said again (POST speak {say: 'focus'}): Read again, Previous on the earbuds, a Resume, a tap elsewhere
  // said here. Nothing in focus: the owner's turn.
  async function aloudSpeakFocus() {
    const s = aloud.session;
    if (!s || !ALOUD_LIVE.includes(aloud.state)) return;
    if (!aloud.focus) { aloudHush(); return; }
    const seq = ++aloud.seq;
    aloudDeaf();
    const a = aloudAudio(); if (a) a.pause();
    clearTimeout(aloud.idle);
    aloudTagsDrop();
    aloud.queue = []; aloud.lead = null; aloud.last = ''; aloud.heard = ''; aloud.then = 'listen'; aloud.hold = false; aloud.state = 'speaking';
    aloudBar();
    aloud.fetching = seq;
    let r;
    try { r = await api('/api/aloud/speak', { method: 'POST', body: JSON.stringify({ session_id: s.id, say: 'focus' }) }); }
    catch (e) { if (seq !== aloud.seq) return; aloud.fetching = 0; if (e && e.status === 400) aloudHush(); else aloudFailed(e); return; }
    if (seq !== aloud.seq) return;
    aloud.fetching = 0;
    aloudModeFrom({ mode: 'assist', focus: r.focus || null });
    aloud.queue.push(...(r.clips || []));
    aloudPlayNext(seq);
  }
  // Talk, in the header: Assist mode from this tab, with the task open here (the task page, or the one row opened in place)
  // brought into focus and said first; nothing open: listening, silent. The audio and the microphone inside the tap (aloudStart).
  function aloudTalk() {
    if (aloud.state !== 'off' || !(aloud.info && aloud.info.assist)) return;
    const w = aloudWhere();
    let task = Number.isInteger(w.page) ? w.page : null;
    if (task === null && w.tab !== 'stats' && ui.open && ui.open.size === 1) { const one = [...ui.open][0]; if (Number.isInteger(one)) task = one; }
    const opts = { mode: 'assist', tab: w.tab };
    if (task !== null) opts.task_id = task;
    return aloudStart(opts);
  }
  // Talk's markup: only where the design puts it, with the assistant on and Review aloud ready, while nothing talks here and no
  // remote bar offers Take over (that is the way in then). `page`: the phone's task page's top row (no id; a refused microphone
  // said beside it as text, since an iPhone shows no title). The microphone's line, where the browser says one, in the title.
  function aloudTalkHtml(page) {
    const i = aloud.info;
    if (!i || !i.ready || !i.assist || aloud.state !== 'off' || !ALOUD_TALK_TABS.includes(aloudWhere().tab)) return '';
    if (aloud.remote && !aloud.remote.closed && !aloud.lost) return '';
    const perm = aloudPermText(aloudListenOn()), title = ALOUD_ASSIST.talkTitle + (perm ? ' · ' + perm : ''), denied = page ? aloudDeniedText() : '';
    return `<button class="btn small talk${page ? ' aloud-talk' : ''}"${page ? '' : ' id="aloud-talk-btn"'} data-aloud="talk" title="${esc(title)}"><span class="ai" aria-hidden="true">${ALOUD_ICON.mic}</span><span>${ALOUD_ASSIST.talk}</span></button>${denied ? `<span class="hint warn aloud-denied">${esc(denied)}</span>` : ''}`;
  }
  // Talk drawn into the header's #aloud-talk and the task page's #aloud-talk-page (render draws that slot empty in the page's
  // top row; the header is hidden there on a phone), each when its markup changed, with its own click handler, set once.
  function aloudTalkDraw() {
    for (const [id, page] of [['aloud-talk', false], ['aloud-talk-page', true]]) {
      const el = document.getElementById(id); if (!el) continue;
      const html = aloudTalkHtml(page);
      if (el.aloudHtml !== html) { el.innerHTML = html; el.aloudHtml = html; }
      if (!el.onclick) el.onclick = e => { const t = e && e.target; if (t && t.closest && t.closest('[data-aloud="talk"]')) aloudTalk(); };
    }
  }
  // The focus line under the bar in Assist mode: "▸ n · name", the name the page's own row's (byId, as text), dimmed with
  // "(not said yet)" until its line was heard here. A tap goes to the task.
  function aloudFocusHtml() {
    if (!aloudAssistOk() || aloudMode() !== 'assist' || !aloud.focus) return '';
    const f = aloud.focus;
    let name = '';
    try { const t = Number.isInteger(f.task_id) ? byId(f.task_id) : null; name = t && t.name ? String(t.name) : ''; } catch (_) { name = ''; }
    const n = Number.isInteger(f.n) ? f.n : '';
    return `<button class="afocus${f.heard ? '' : ' unsaid'}" data-aloud="focus" title="${Number.isInteger(f.task_id) ? 'Go to Task-' + f.task_id : ''}"><span class="afn">▸ ${esc(n)}</span>${name ? `<span class="afname">· ${esc(name)}</span>` : ''}${f.heard ? '' : `<span class="afunsaid">${esc(ALOUD_ASSIST.unsaid)}</span>`}</button>`;
  }
  // The remote bar: another device talks ("Talking on <device> · ▸ n · name", all as text), Take over and Close.
  function aloudRemoteHtml() {
    const r = aloud.remote; if (!r) return '';
    const f = r.focus && typeof r.focus === 'object' ? r.focus : null;
    const where = ALOUD_ASSIST.remote.replace('{device}', () => r.device || 'another device');
    const focus = f && f.n != null ? ` · ▸ ${esc(f.n)}${f.name ? ' · ' + esc(f.name) : ''}` : '';
    const b = (k, icon, label) => `<button class="ab" data-aloud="${k}" aria-label="${label}" title="${label}"><span class="ai" aria-hidden="true">${icon}</span><span class="al">${label}</span></button>`;
    const take = aloud.info && aloud.info.ready ? b('start', ALOUD_ICON.play, ALOUD_ASSIST.takeOver) : '';
    return `<span class="adot" aria-hidden="true"></span><span class="atext aremote">${esc(where)}${focus}</span><span class="abtns">${take}${b('dismiss', '✕', ALOUD_ASSIST.close)}</span>`;
  }
  // The bar's Start again and the remote bar's Take over: a remote session taken over in its own mode (Review mode on the Review
  // tab, Assist mode with its focus brought back), a session Talk started started again as Talk; else Review aloud, as ever.
  function aloudTakeOver() {
    const r = aloud.state === 'off' && aloud.remote && !aloud.remote.closed ? aloud.remote : null;
    if (!r && aloud.again !== 'assist') return aloudStart();
    const mode = r && r.mode === 'review' ? 'review' : 'assist';
    if (mode === 'review') { if (!aloudOnReview()) go('review'); return aloudStart({ mode }); }
    const opts = { mode, tab: aloudWhere().tab };
    if (r && r.focus && Number.isInteger(r.focus.id)) opts.task_id = r.focus.id;
    return aloudStart(opts);
  }
  // Close on the stopped or the remote bar: the sentence goes, and the remote bar stays closed while that session lives.
  function aloudClose() {
    aloud.lost = '';
    if (aloud.remote) aloud.remote = Object.assign({}, aloud.remote, { closed: true });
    aloudBar();
  }
  // A tap on the focus line: to the task (its page on a phone, its row opened in place on a desktop).
  function aloudGoFocus() {
    const f = aloud.focus;
    if (f && Number.isInteger(f.task_id)) openTask(f.task_id);
  }
  // The clips the server tagged for a heard report: {focus: token} (a focus line), {list: {token, keys_said}} (a list page) or,
  // stage 3, {card: id} (a card's sentence: reported to POST /api/cards/{id}/heard).
  function aloudTagOf(c) {
    if (!c || typeof c !== 'object') return null;
    if (Number.isInteger(c.card) && c.card > 0) return { token: 'card:' + c.card, keys: [], card: c.card };
    if (typeof c.focus === 'string' && c.focus) return { token: c.focus, keys: [] };
    const l = c.list;
    if (l && typeof l === 'object' && typeof l.token === 'string' && l.token) return { token: l.token, keys: Array.isArray(l.keys_said) ? l.keys_said.filter(k => typeof k === 'string').slice(0, 50) : [], walk: Number.isInteger(l.walk_id) ? l.walk_id : null };
    return null;
  }
  // A tag's signature: its token and the rows it said (one heard report per signature).
  function aloudTagSig(tag) { return tag.token + '|' + tag.keys.join(','); }
  // A tagged clip has begun playing (its play() promise resolved): kept until it ends or is cut.
  function aloudTagBegan(c, p, seq) {
    const tag = aloudTagOf(c);
    if (!tag || !aloudAssistOk() || aloudMode() !== 'assist') return;
    const mark = () => { if (seq !== aloud.seq) return; if (!aloud.tags) aloud.tags = { began: {}, sent: [] }; aloud.tags.began[aloudTagSig(tag)] = tag; if (tag.walk != null && aloud.playing !== tag.walk) { aloud.playing = tag.walk; aloudStackDraw(); } };
    if (p && typeof p.then === 'function') p.then(mark, () => {}); else mark();
  }
  // A tagged clip ended: when it was its tag's last clip in the queue, the tag was heard here.
  function aloudTagEnded(c) {
    const tag = aloudTagOf(c);
    if (!tag) return;
    const k = aloudTagSig(tag);
    if (aloud.queue.some(q => { const t = aloudTagOf(q); return !!t && aloudTagSig(t) === k; })) return;
    if (aloud.tags) delete aloud.tags.began[k];
    aloudHeard(tag, false);
  }
  // A reading cut by a press: one the server counts reports what had begun as heard (Planner's call 27); any other cut, nothing.
  function aloudTagCut(counted) {
    aloudFindingCut();      // stage 4: a finding said at a gap and cut by any press is said, not heard ({cut: true})
    const t = aloud.tags; if (!t) return;
    const began = t.began; t.began = {};
    if (counted) for (const k of Object.keys(began)) aloudHeard(began[k], true);
    else aloudUnplayed();
  }
  // The queue let go (a pause, a failure, a stall, a new reading): what had begun is not heard.
  function aloudTagsDrop() { aloudFindingCut(); if (aloud.tags) aloud.tags.began = {}; aloudUnplayed(); }
  // POST heard, only from the page that holds the session (its page token), once per tag; {focus: true} marks the focus line
  // heard; a 409 means the session is not this page's any more.
  // Stage 4: `cut` (a press or a pause cut it, else false) rides with a FINDING's report only (aloudFindingOf): cut, it is said
  // and not heard (Planner's call 12); a task card's report is stage 3's body, unchanged.
  function aloudHeard(tag, cut) {
    const s = aloud.session;
    if (!tag || !s || aloud.pageToken === null || aloudMode() !== 'assist') return;
    if (!aloud.tags) aloud.tags = { began: {}, sent: [] };
    const k = aloudTagSig(tag);
    if (aloud.tags.sent.includes(k)) return;
    aloud.tags.sent = aloud.tags.sent.concat([k]).slice(-24);
    if (tag.card != null) {      // a card's sentence: its own route, never a focus or a list
      const finding = aloudFindingOf(tag.card), fs = aloud.findingSaying;
      if (fs && typeof fs === 'object' && fs.id === tag.card) aloud.findingSaying = { id: tag.card, ended: true };      // this gap is used
      api(`/api/cards/${tag.card}/heard`, { method: 'POST', body: JSON.stringify({ session_id: s.id, page_token: aloud.pageToken, ...(finding ? { cut: !!cut } : {}) }) })
        .catch(e => { if (aloud.session === s && e && e.status === 409) aloudLost((e.body || {}).live, (e.body || {}).why); });
      return;
    }
    ++aloud.heardSeq;
    api('/api/assistant/heard', { method: 'POST', body: JSON.stringify({ session_id: s.id, page_token: aloud.pageToken, token: tag.token, keys: tag.keys }) })
      .then(r => { if (aloud.session === s && r && r.heard && tag.walk != null) aloudWalkGet(); if (aloud.session !== s || !r || !r.focus || !aloud.focus || aloud.focus.token !== tag.token || aloud.focus.heard) return; aloud.focus = Object.assign({}, aloud.focus, { heard: true }); aloudBar(); })
      .catch(e => { if (aloud.session === s && e && e.status === 409) aloudLost((e.body || {}).live, (e.body || {}).why); });
  }
  // An opened task (openPage, the chevron, a double-tap, e, a Top tile's double-tap, through taskOpened): brought into focus
  // when the session is held here with a page token (in Review mode too: the server switches it), or when another device's
  // session is in Assist mode (Planner's call 7: never a Review-mode one); not when it is the focus already.
  function aloudFocusOpen(id) {
    if (!Number.isInteger(id) || id < 1) return;
    if (aloud.focusReq && aloud.focusReq.task_id === id) return;
    if (aloudOn()) {
      const s = aloud.session;
      if (!aloudAssistOk() || aloudMode() !== 'assist' || !s || !(ALOUD_LIVE.includes(aloud.state) || aloud.state === 'paused')) return;
      if (aloudMode() === 'assist' && aloud.focus && aloud.focus.task_id === id) return;
      aloudFocusPost({ session_id: s.id, task_id: id, by: 'open' });
      return;
    }
    const r = aloud.remote;
    if (!r || r.closed || r.mode !== 'assist' || !(aloud.info && aloud.info.assist)) return;
    if (r.focus && r.focus.id === id) return;
    aloudFocusPost({ session_id: r.id, task_id: id, by: 'open' });
  }
  // The one sender of POST /api/assistant/focus, known by aloud.focusReq (a later one replaces it; a late answer touches
  // nothing). The page that holds the session sends its token and plays the line; another page draws the remote focus.
  async function aloudFocusPost(body) {
    const s = aloud.session, held = !!s && aloud.pageToken !== null;
    const req = { task_id: body.task_id };
    aloud.focusReq = req;
    let r;
    try {
      r = held ? await api('/api/assistant/focus', { method: 'POST', body: JSON.stringify({ ...body, page_token: aloud.pageToken }) })
        : await api('/api/assistant/focus', { method: 'POST', body: JSON.stringify(body) });
    } catch (e) {
      if (aloud.focusReq !== req) return;
      aloud.focusReq = null;
      if (!held || aloud.session !== s || (e && e.message === 'signed out')) return;
      const b = (e && e.body) || {};
      if (e && e.status === 409 && (b.why === 'moved' || b.why === 'review_only')) { aloudNote(ALOUD_ASSIST.why[b.why]); if (b.why === 'moved') aloudWalkGet(); return; }
      if (e && e.status === 409) { aloudLost(b.live, b.why); return; }
      aloudNote(ALOUD_REACH.tap);
      return;
    }
    if (aloud.focusReq !== req) return;
    aloud.focusReq = null;
    aloud.nowGen++;
    if (!r || r.status !== 'ok') { if (held && aloud.session === s && r) aloudStatusNote(r.status, r.into); return; }
    if (r.remote) {
      if (!held && aloud.remote && aloud.remote.id === body.session_id) { aloud.remote = Object.assign({}, aloud.remote, { focus: r.focus && typeof r.focus === 'object' ? r.focus : null }); aloudBar(); }
      return;
    }
    if (!held || aloud.session !== s) return;
    aloudModeFrom({ mode: 'assist', focus: r.focus || null });
    aloudWalkGet();      // the stack: the focus's place (and a walk of one) moved
    aloud.question = null;      // the open is a press the server counts: a question asked is gone
    if (aloud.state === 'hearing' || aloud.state === 'thinking') { aloud.turn = 0; aloudLetGo(); }      // the server drops that turn
    if (aloud.state === 'paused') { aloudBar(); return; }      // Resume says it
    const clips = Array.isArray(r.clips) ? r.clips : [];
    if (clips.length) aloudReply(clips); else aloudHush();
  }
  // "Review aloud" in an Assist session (the slot on Review): POST /api/assistant/review; Review mode, the Review tab, and the
  // answer's clips played as the item's reading (aloud.key the answer's key, so its end reports it read out as Review's does).
  async function aloudToReview() {
    const s = aloud.session;
    if (!s || !aloudAssistOk() || aloudMode() !== 'assist' || !(ALOUD_LIVE.includes(aloud.state) || aloud.state === 'paused')) return;
    aloudUnlock();      // inside the tap: the reading after the answer may play
    if (aloud.claude) { aloudReplyGo(); aloud.turn = 0; }
    if (aloud.state === 'hearing') { aloud.turn = 0; aloudLetGo(); }
    if (aloud.state === 'speaking') { aloudTagCut(true); aloudHush(); }      // the switch is a press the server counts
    const seq = aloud.seq;
    let r;
    try { r = await api('/api/assistant/review', { method: 'POST', body: JSON.stringify({ session_id: s.id }) }); }
    catch (e) {
      if (aloud.session !== s || seq !== aloud.seq) return;
      const b = (e && e.body) || {};
      if (e && e.status === 409 && b.why === 'review_only') { aloudNote(ALOUD_ASSIST.why.review_only); return; }
      if (e && e.status === 409) { aloudLost(b.live, b.why); return; }
      if (e && e.message !== 'signed out') aloudNote(ALOUD_REACH.tap);
      return;
    }
    if (aloud.session !== s || seq !== aloud.seq) return;      // pressed, paused or stopped meanwhile: the next say or Resume says it
    aloud.nowGen++;
    aloudModeFrom({ mode: 'review' });
    aloudTagsDrop();
    const play = ++aloud.seq;
    aloudDeaf();
    const a = aloudAudio(); if (a) a.pause();
    clearTimeout(aloud.idle);
    aloud.question = null; aloud.key = typeof r.key === 'string' ? r.key : null; aloud.keyRead = null; aloud.lead = null; aloud.last = ''; aloud.heard = '';
    aloud.queue = Array.isArray(r.clips) ? r.clips.slice() : []; aloud.fetching = 0; aloud.then = 'listen'; aloud.hold = true; aloud.state = 'speaking';
    aloudBackTo();      // under the hold: the Review tab's item in front is not read over this one
    aloud.hold = false;
    aloudRedraw();
    if (!aloud.queue.length) { aloud.state = 'waiting'; return aloudReadFront(); }
    aloudBar();
    aloudPlayNext(play);
  }
  // The follow (Planner's call 21): GET /api/assistant/now every liveMs while a session lives (held here with a page token, but
  // not in Review mode on Review, where Review's own follow watches; or held elsewhere), every idleMs with none; never on a
  // hidden or signed-out page, never with the assistant off, never for a Review-only session, never on the Review tab with
  // nothing held here. 0: no follow now.
  function aloudFollowWant() {
    const i = aloud.info;
    if (!i || !i.assist || document.hidden) return 0;
    const so = document.getElementById('signedout'); if (so && !so.hidden) return 0;
    if (aloudOn()) return aloudAssistOk() && aloudMode() === 'assist' ? ALOUD_FOLLOW.liveMs : 0;
    if (aloudWhere().tab === 'review') return 0;
    return aloud.remote ? ALOUD_FOLLOW.liveMs : ALOUD_FOLLOW.idleMs;
  }
  // One timer (setTimeout), from aloudBar and so from every render: set when the follow is wanted and none is set, cleared
  // when it is not.
  function aloudFollowEnsure() {
    const ms = aloudFollowWant();
    if (!ms) { clearTimeout(aloud.followT); aloud.followT = null; return; }
    if (aloud.followT) return;
    aloud.followT = setTimeout(() => { aloud.followT = null; aloudFollow(); }, ms);
  }
  // One look, known by aloud.nowReq and aloud.nowGen: an answer, a focus or a review answer that came meanwhile is newer, so
  // the look is dropped; one answered after the session ended or changed touches nothing.
  async function aloudFollow() {
    if (!aloudFollowWant()) return;
    const gen = aloud.nowGen, mine = aloud.session, req = {};
    aloud.nowReq = req;
    let n = null;
    try { n = await api('/api/assistant/now'); } catch (_) { n = null; }
    if (aloud.nowReq !== req) return;
    aloud.nowReq = null;
    if (n && gen === aloud.nowGen && aloud.session === mine) aloudNow(n, mine);
    aloudFollowEnsure();
  }
  // What a look found. Held here: another session live is a takeover (aloudLost); in Assist mode a focus moved by a tap
  // elsewhere and not said here is said once per revision, when the voice is idle (else at the next look). Not held here: the
  // remote bar's session, its mode and its focus (as the server names it), Close remembered while it is the same session.
  function aloudNow(n, mine) {
    const live = n.live && typeof n.live === 'object' ? n.live : null;
    if (mine) {
      if (aloud.session !== mine) return;
      if (!live || live.id !== mine.id) { aloudLost(live, 'elsewhere'); return; }
      if (aloudMode() !== 'assist') return;
      aloudStackRevs(n.revs);
      if (n.lookup && typeof n.lookup === 'object') aloudLookupSeen(n.lookup);      // stage 4: a lookup another turn or the worker moved
      const rev = n.revs && n.revs.focus, f = n.focus;
      if (aloud.question && f && aloud.focus && Number.isInteger(f.id) && f.id !== aloud.focus.task_id) { aloud.question = null; aloudBar(); }      // a question about a task no longer in focus
      if (rev == null || rev === aloud.saidFocusRev) return;
      if (!f || f.said_here) { aloud.saidFocusRev = rev; return; }
      if ((aloud.state !== 'listening' && aloud.state !== 'waiting') || aloud.turn || aloud.claude || aloud.hold) return;
      aloud.saidFocusRev = rev;
      aloudSpeakFocus();
      return;
    }
    const was = aloud.remote;
    aloud.remote = live ? { id: live.id, device: String(live.device || ''), mode: live.mode === 'review' ? 'review' : 'assist', focus: n.focus && typeof n.focus === 'object' ? n.focus : null, closed: !!(was && was.id === live.id && was.closed) } : null;
    aloudBar();
  }
  // A press the server CERTAINLY counts (I1), the only kind that makes a half-said line heard: in Review mode Review's strict
  // rule; in Assist mode a Review key on the Review tab, a row of the stack ([data-press]: POST /api/assistant/focus), a row's
  // own action button in the panel ([data-act]: staged through POST /api/tray/ops), a Review option or the tray's Apply
  // (aloudCounts' strict rule). Never the generous guess below: when unsure the line stays "(not said yet)".
  function aloudCountsSure(e) {
    const t = e && e.target;
    if (!aloudElsewhere()) return aloudCounts(e);
    if (e.type === 'keydown') return aloudOnReview() && ALOUD_PRESS_KEYS.includes(e.key);
    if (!t || !t.closest || t.closest('#aloud')) return false;
    if (t.closest('[data-press]')) return !aloudRowSettling();      // a row held by the settle guard posts nothing
    if (t.closest('#panel [data-act]')) return true;
    return aloudCounts(e, true);
  }
  // Elsewhere (aloudElsewhere), the page's guess at a press the server counts (Planner's call 8): a key that acts there, a row of
  // the stack ([data-press]), or any control outside the bar but the fixed list that never reaches a counted route.
  function aloudCountsElsewhere(e) {
    const t = e && e.target;
    if (e.type === 'keydown') return (aloudOnReview() ? ALOUD_PRESS_KEYS : ALOUD_OFF_KEYS).includes(e.key);
    if (!t || !t.closest) return false;
    if (t.closest('[data-press]')) return true;
    if (t.closest('#aloud') || t.closest(ALOUD_NOT_COUNTED)) return false;
    return !!t.closest(ALOUD_CONTROLS);
  }
  // The rows of the task in focus marked .infocus (from aloudBar, so after every render and every change of the focus).
  function aloudMarkFocus() {
    if (typeof document.querySelectorAll !== 'function') return;
    const f = aloudAssistOk() && aloudMode() === 'assist' ? aloud.focus : null, id = f && Number.isInteger(f.task_id) ? f.task_id : null;
    document.querySelectorAll('#panel .row.infocus').forEach(r => { if (+r.dataset.id !== id) r.classList.remove('infocus'); });
    if (id !== null) document.querySelectorAll(`#panel .row[data-id="${id}"]`).forEach(r => r.classList.add('infocus'));
  }
  // The second capture keydown (off Review, a session holding a page token): a key that acts there stops the voice as Review's
  // keys do on Review (aloudPress, with the keys and the counting of aloudElsewhere).
  function aloudKeyElsewhere(e) {
    aloudPress(e);
  }
  // The typed box's hint: Assist mode's words while in Assist mode, the page's own otherwise (kept on the element).
  function aloudTypedHint(box) {
    if (box.aloudHint == null) box.aloudHint = box.placeholder || '';
    const want = aloudMode() === 'assist' ? ALOUD_ASSIST.typed : box.aloudHint;
    if (box.placeholder !== want) box.placeholder = want;
  }
  // ---------- the assistant, stage 2B: the stack (Task 7) ----------
  // Beside the panel, outside it (#assist), for a session in Assist mode held here: the list the voice works through, as the
  // server numbered it (numbers never move, closed rows struck), the pending list in its place while its first page is read,
  // and the last four exchanges. Every string of the server's or of others' is drawn as text (esc). Nothing is sorted,
  // filtered or counted here.
  // The stack's markup: '' but for a session in Assist mode held here on a task tab.
  function aloudStack() {
    if (!aloudAssistOk() || aloudMode() !== 'assist' || !ALOUD_TALK_TABS.includes(aloudWhere().tab)) return '';
    const shown = aloudShownList(), w = shown.list;
    let out = '';
    if (w && w.kind === 'list') {
      const shut = folded('assist:list', false), title = String(w.title || '').replace(/_/g, ' ');
      const f = aloud.focus, fid = f && Number.isInteger(f.task_id) ? f.task_id : null;
      out += `<div class="ablock${shut ? ' folded' : ''}"><h3 class="ahead"><button class="afold" data-fold="assist:list" aria-expanded="${!shut}">${esc(ALOUD_STRIP.list)}${title ? ' · ' + esc(title) : ''}</button></h3>${shut ? '' : stackListHtml(w, shown.pending, fid, ALOUD_ROW, ALOUD_FACT)}</div>`;
    }
    const st = aloud.strip;
    if (st && Array.isArray(st.strip) && st.strip.length) {
      let phone = false; try { phone = PHONE(); } catch (_) {}
      const shut = folded('assist:talk', phone);
      out += `<div class="ablock${shut ? ' folded' : ''}">${stackStripHead(st, shut, ALOUD_STRIP)}${shut ? '' : stackStripHtml(st, ALOUD_STRIP)}</div>`;
    }
    return out + aloudWaitingHtml();
  }
  // The list drawn: the pending one while its first page plays (aloud.playing), else the working one; {list, pending}.
  function aloudShownList() {
    const a = aloud.walk;
    if (!a || typeof a !== 'object') return { list: null, pending: false };
    if (a.pending && aloud.playing != null && a.pending.id === aloud.playing) return { list: a.pending, pending: true };
    return { list: a.working || null, pending: false };
  }
  // Drawn into #assist through afterPress (never inside a press), only when its markup changed; body.assist-on with it. A new
  // list drawn starts the settle guard (aloud.listAt). Its click handler is set once, here.
  function aloudStackDraw() {
    const el = document.getElementById('assist'); if (!el) return;
    afterPress('assist', () => {
      const html = aloudStack(), a = document.activeElement;
      const typing = !!(a && a.dataset && a.dataset.lookupQ != null && typeof el.contains === 'function' && el.contains(a));      // stage 4: a lookup's box being typed in is never redrawn
      if (el.aloudHtml !== html && !typing) { el.innerHTML = html; el.aloudHtml = html; }
      if (el.hidden !== !html) el.hidden = !html;
      const w = aloudShownList(), lk = html && w.list ? (w.pending ? 'p' : 'w') + w.list.id : '';
      if (lk !== (el.aloudList || '')) { el.aloudList = lk; if (lk) aloud.listAt = performance.now(); }
      if (!el.onclick) el.onclick = aloudStackClick;
      if (!el.oninput) el.oninput = aloudStackInput;      // stage 4: an edited lookup question, kept in draft as typed
      aloudLookupBoxes(el);
      if (document.body) document.body.classList.toggle('assist-on', !!html);
    });
  }
  // A click in the stack: a numbered row into focus; a task's badge opened (and so brought into focus); the thread in Chat; a fold.
  function aloudStackClick(e) {
    const t = e && e.target; if (!t || !t.closest) return;
    const row = t.closest('[data-aloud-row]');
    if (row) { aloudRowTap(+row.dataset.aloudRow, +row.dataset.task, row.dataset.alist === 'pending'); return; }
    const lb = t.closest('a.lb');
    if (lb) { if (e.preventDefault) e.preventDefault(); const id = +String(lb.getAttribute('href') || '').split('/').pop(); if (Number.isInteger(id) && id > 0) { openTask(id); aloudFocusOpen(id); } return; }
    const th = t.closest('[data-thread]');
    if (th) { if (e.preventDefault) e.preventDefault(); chat.current = +th.dataset.thread; chat.threads = null; go('chat'); return; }
    const cb = t.closest('[data-card-act]');
    if (cb) { aloudCardTap(cb); return; }
    const lb2 = t.closest('[data-lookup-act]');
    if (lb2) { aloudLookupTap(lb2); return; }
    const fb = t.closest('[data-fold]');
    if (fb) { let phone = false; try { phone = PHONE(); } catch (_) {} const k = fb.dataset.fold; setFold(k, !folded(k, k === 'assist:talk' && phone)); aloudStackDraw(); }
  }
  // Within RV_SETTLE_MS of a new list drawn: a tap on its rows is not taken.
  function aloudRowSettling() { return aloud.listAt > 0 && performance.now() - aloud.listAt < RV_SETTLE_MS; }
  // A numbered row tapped: POST focus {by: list, n, task_id} (the server resolves n in the working list and answers 409
  // moved when that place is not this task any more). A row of the pending list, which n does not name yet, by its task
  // ({by: row}). Held by the settle guard after a new list.
  function aloudRowTap(n, taskId, pending) {
    const s = aloud.session;
    if (!s || !aloudAssistOk() || aloudMode() !== 'assist' || !(ALOUD_LIVE.includes(aloud.state) || aloud.state === 'paused')) return;
    if (!Number.isInteger(taskId) || taskId < 1 || aloudRowSettling()) return;
    if (pending || !Number.isInteger(n) || n < 1) aloudFocusPost({ session_id: s.id, task_id: taskId, by: 'row' });
    else aloudFocusPost({ session_id: s.id, task_id: taskId, by: 'list', n });
  }
  // A list reading let go before it was heard: the working list is drawn again.
  function aloudUnplayed() {
    if (aloud.playing === null) return;
    aloud.playing = null; aloudStackDraw();
  }
  // The revisions of an answer or a look: the walk and the strip read again when theirs moved.
  function aloudStackRevs(revs) {
    if (!revs || typeof revs !== 'object' || !aloud.session || !aloudAssistOk() || aloudMode() !== 'assist') return;
    if (revs.walk != null && revs.walk !== aloud.walkRev) { aloud.walkRev = revs.walk; aloudWalkGet(); }
    if (revs.strip != null && revs.strip !== aloud.stripRev) { aloud.stripRev = revs.strip; aloudStripGet(); }
    if (revs.cards != null && revs.cards !== aloud.cardsRev) { aloud.cardsRev = revs.cards; if (revs.cards === 0) aloudCardsTake([]); else aloudCardsGet(); }      // 0: no card at all, nothing to read
  }
  // GET /api/assistant/walk, known by aloud.walkReq: an answer a newer request superseded, or one after the session ended or
  // changed, touches nothing; 409 (nothing live) is no list. A list read out and heard here stops being "playing".
  async function aloudWalkGet() {
    const s = aloud.session;
    if (!s || !aloudAssistOk() || aloudMode() !== 'assist') return;
    const req = {}; aloud.walkReq = req;
    let r;
    try { r = await api('/api/assistant/walk'); }
    catch (e) { if (aloud.walkReq !== req) return; aloud.walkReq = null; if (aloud.session === s && e && e.status === 409) { aloud.walk = null; aloudStackDraw(); } return; }
    if (aloud.walkReq !== req) return;
    aloud.walkReq = null;
    if (aloud.session !== s || !r || typeof r !== 'object' || r.session_id !== s.id) return;
    const stepWas = aloudStepHtml();
    aloud.walk = r;
    if (aloud.playing != null && !(r.pending && r.pending.id === aloud.playing)) aloud.playing = null;
    aloudStackDraw();
    // The bar's stepping line follows the walk read here (Keep going gone once the list goes on): the bar redrawn when it changed.
    if (aloudStepHtml() !== stepWas) aloudBar();
  }
  // GET /api/assistant/strip, known by aloud.stripReq, as aloudWalkGet.
  async function aloudStripGet() {
    const s = aloud.session;
    if (!s || !aloudAssistOk() || aloudMode() !== 'assist') return;
    const req = {}; aloud.stripReq = req;
    let r;
    try { r = await api('/api/assistant/strip'); }
    catch (e) { if (aloud.stripReq !== req) return; aloud.stripReq = null; if (aloud.session === s && e && e.status === 409) { aloud.strip = null; aloudStackDraw(); } return; }
    if (aloud.stripReq !== req) return;
    aloud.stripReq = null;
    if (aloud.session !== s || !r || typeof r !== 'object' || r.session_id !== s.id) return;
    aloud.strip = r;
    aloudStackDraw();
  }
  // ---------- the assistant, stage 3: stepping on the bar, the holding place's cards (Task 5) ----------
  // While the working list steps (GET /api/assistant/walk's `stepping`), the move a press asks for, else null: Next and Back
  // only while the focus is the list's own item (the move names that item, as drawn); at the pause Next is Keep going; none
  // at the end, in Review mode, or with no list.
  function aloudStepTo(want) {
    const w = aloud.walk;
    if (!aloudElsewhere() || !w || typeof w !== 'object' || !w.stepping || !w.working || typeof w.working !== 'object') return null;
    if (w.state === 'checkpoint') return want === 'next' || want === 'continue' ? 'continue' : null;
    if (w.state !== 'item' || (want !== 'next' && want !== 'back')) return null;
    const f = aloud.focus;
    return f && f.walk_id === w.working.id && typeof f.key === 'string' && f.key ? want : null;
  }
  // The bar's line while the working list steps: where the voice is in it, Next and Back while its item is in focus, Keep
  // going at the pause, the end said; '' otherwise. Every word as text.
  function aloudStepHtml() {
    const w = aloud.walk;
    if (!aloudElsewhere() || !w || typeof w !== 'object' || !w.stepping || !w.working || typeof w.working !== 'object') return '';
    if (w.state === 'end') return `<div class="astep"><span class="asteps">${esc(ALOUD_STEP.end)}</span></div>`;
    const c = w.counts && typeof w.counts === 'object' ? w.counts : {}, here = aloudStepTo('next') === 'next';
    const f = aloud.focus, n = here ? (Number.isInteger(f.n) ? f.n : w.cursor_n) : null, title = String(w.working.title || '').replace(/_/g, ' ');
    const line = w.state === 'checkpoint' ? ALOUD_STEP.pause.replace('{n}', () => String(c.looked == null ? '…' : c.looked)).replace('{title}', () => title) : ALOUD_STEP.going.replace('{title}', () => title).replace('{n}', () => (n == null ? '…' : String(n))).replace('{total}', () => (c.total == null ? '…' : String(c.total)));
    const b = (k, words) => `<button class="btn small" data-aloud="${k}" data-press>${esc(words)}</button>`;
    const btns = w.state === 'checkpoint' ? b('step-continue', ALOUD_STEP.keepGoing) : here ? b('step-back', ALOUD_STEP.back) + b('step-next', ALOUD_STEP.next) : '';
    return `<div class="astep"><span class="asteps">${esc(line)}</span>${btns ? `<span class="astepb">${btns}</span>` : ''}</div>`;
  }
  // A click on the stepping line (#aloud-row's own handler, set in Assist mode): Next, Back, Keep going.
  function aloudStepClick(e) {
    const t = e && e.target, b = t && t.closest ? t.closest('[data-aloud^="step-"]') : null;
    if (!b) return;
    const to = aloudStepTo(String((b.dataset || {}).aloud || '').slice(5));
    if (to) aloudStepMove(to);
  }
  // POST /api/assistant/walk/{the working list}/move {session_id, to, from: the item drawn in focus, page_token}: one move on
  // its way at a time (aloud.focusReq); the answer's focus taken and its line played as aloudFocusPost plays an open's; a 409
  // (moved, first, not stepping…) says the server's words and reads the walk again, nothing moved; a session that is not this
  // page's any more is lost. The tap is a press the server counts: a line it cuts is heard (aloudTagCut).
  async function aloudStepMove(to) {
    const s = aloud.session, w = aloud.walk;
    if (!s || !(ALOUD_LIVE.includes(aloud.state) || aloud.state === 'paused') || aloudStepTo(to) !== to || (aloud.focusReq && aloud.focusReq.step)) return;
    const from = to === 'next' || to === 'back' ? aloud.focus.key : undefined;
    const req = { step: to }; aloud.focusReq = req;
    if (aloud.claude) { aloudReplyGo(); aloud.turn = 0; }
    if (aloud.state === 'hearing' || aloud.state === 'thinking') { aloud.turn = 0; aloudLetGo(); }
    if (aloud.state === 'speaking') { aloudTagCut(true); aloudHush(); }
    let r;
    try { r = await api(`/api/assistant/walk/${w.working.id}/move`, { method: 'POST', body: JSON.stringify({ session_id: s.id, to, from, page_token: aloud.pageToken }) }); }
    catch (e) {
      if (aloud.focusReq !== req) return;
      aloud.focusReq = null;
      if (aloud.session !== s || (e && e.message === 'signed out')) return;
      const b = (e && e.body) || {};
      if (e && e.status === 409 && ['moved', 'first', 'not_stepping', 'not_session_walk', 'review_only'].includes(b.why)) { aloudNote(String(b.detail || ALOUD_ASSIST.why.moved)); aloudWalkGet(); return; }
      if (e && e.status === 409) { aloudLost(b.live, b.why); return; }
      aloudNote(ALOUD_REACH.tap);
      return;
    }
    if (aloud.focusReq !== req) return;
    aloud.focusReq = null;
    if (aloud.session !== s) return;
    aloud.nowGen++;
    aloudModeFrom({ mode: 'assist', focus: r && r.focus && typeof r.focus === 'object' ? r.focus : null });
    aloudWalkGet();
    aloud.question = null;
    if (aloud.state === 'paused') { aloudBar(); return; }
    const clips = r && Array.isArray(r.clips) ? r.clips : [];
    if (clips.length) aloudReply(clips); else aloudHush();
  }
  // GET /api/cards?state=waiting (the holding place), known by aloud.cardsReq: an answer a newer request superseded touches
  // nothing; only with the assistant on (GET /api/aloud's `assist`); a failure is no card. Read on load, when the cards'
  // revision moved (aloudStackRevs), after a decision, and where they are drawn when none were read.
  async function aloudCardsGet() {
    if (!(aloud.info && aloud.info.assist)) return;
    const req = {}; aloud.cardsReq = req;
    let r = null;
    try { r = await api('/api/cards?state=waiting'); } catch (_) { r = null; }
    if (aloud.cardsReq !== req) return;
    aloud.cardsReq = null;
    aloudCardsTake(r && Array.isArray(r.cards) ? r.cards : []);
  }
  // The cards taken in (a read, or none when the revision says there is no card): kept with the card just said, and drawn
  // where they show (the stack; Today or a card's page through a render, not while something is typed) when they changed.
  function aloudCardsTake(list) {
    const cards = list.filter(c => c && typeof c === 'object' && Number.isInteger(c.id) && c.id > 0);
    const j = cards.find(c => c.just_said === true), said = j ? j.id : null;
    const same = Array.isArray(aloud.cards) && JSON.stringify(aloud.cards) === JSON.stringify(cards) && aloud.cardSaid === said;
    aloud.cards = cards; aloud.cardSaid = said;
    if (same) return;
    afterPress('cards', () => { if (!typingNow()) render(); else aloudStackDraw(); });
  }
  // The cards Today and a card's page draw: [] with the assistant off (nothing read), null until GET /api/aloud and then the
  // first read have answered (the read asked here when none was).
  function aloudCardsFor() {
    const i = aloud.info;
    if (!i || i.assist === undefined) return null;      // GET /api/aloud not answered yet
    if (!i.assist) return [];
    if (aloud.cards === null && !aloud.cardsReq) aloudCardsGet();
    return Array.isArray(aloud.cards) ? aloud.cards : null;
  }
  // The stack's third block, Waiting: every card that waits, the one just said marked; folded under 'assist:waiting'.
  // Stage 4: the session's lookups (asking, looking, failed) and the findings there too, after the task cards; never on the
  // Review tab (the findings and lookups are left out there, the task cards stay as stage 3 drew them).
  function aloudWaitingHtml() {
    const all = Array.isArray(aloud.cards) ? aloud.cards : [], onReview = aloudWhere().tab === 'review';
    const cards = all.filter(c => c.kind !== 'finding' && !(onReview && c.kind === 'prompt')), n = cards.length + (onReview ? 0 : all.length - cards.length + aloudLookupsShown().length);
    if (!n) return '';
    const shut = folded('assist:waiting', false);
    return `<div class="ablock${shut ? ' folded' : ''}"><h3 class="ahead"><button class="afold" data-fold="assist:waiting" aria-expanded="${!shut}">${esc(ALOUD_CARD.title)} · ${esc(n)}</button></h3>${shut ? '' : cardsListHtml(cards, aloud.cardSaid, ALOUD_CARD)}` + (shut || onReview ? '' : aloudOutsideHtml()) + '</div>';
  }
  // A card's button tapped (the stack, Today, a card's page): Create (with the page's edited fields), Discard, or Edit (the
  // card's page, /c/<id>). The decision's promise: true when it landed.
  function aloudCardTap(b, draft) {
    const d = (b && b.dataset) || {}, id = +d.card, act = d.cardAct;
    if (!Number.isInteger(id) || id < 1) return Promise.resolve(false);
    if (act === 'edit') { openCard(id); return Promise.resolve(false); }
    const rev = d.rev != null && /^\d+$/.test(String(d.rev)) ? +d.rev : undefined;      // stage 4: a finding's buttons carry the rev drawn
    if (act === 'note' || act === 'note-focus') return aloudFindingNote(id, act === 'note' ? 'asked' : 'task', act === 'note' ? null : +d.task, rev);
    return act === 'accept' || act === 'discard' ? aloudCardAct(id, act, act === 'accept' ? draft : null, rev) : Promise.resolve(false);
  }
  // Accept or discard a waiting card (POST /api/cards/{id}/accept | discard) with the rev drawn, an accept with the fields the
  // owner edited only; or take a decision back (undo, with the rev the decision answered). One at a time (aloud.cardBusy): a
  // second tap while one is on its way sends nothing. A refusal (409 stale, not_waiting, changed; 404 gone) is said in the
  // server's words and the cards are read again; after a decision the toast offers Undo. A made or dropped task reaches the
  // lists through load(). True when it landed.
  async function aloudCardAct(id, act, draft, rev) {
    if (aloud.cardBusy || !['accept', 'discard', 'undo'].includes(act)) return false;
    if (rev == null) { const c = (Array.isArray(aloud.cards) ? aloud.cards : []).find(x => x.id === id); if (!c) return false; rev = c.rev; }
    if (!Number.isInteger(rev)) return false;
    const tok = { id }; aloud.cardBusy = tok;
    const body = act === 'undo' ? { rev } : Object.assign({ rev, device: deviceLabel() }, act === 'accept' && draft && typeof draft === 'object' && Object.keys(draft).length ? { draft } : {});
    let r;
    try { r = await api(`/api/cards/${id}/${act}`, { method: 'POST', body: JSON.stringify(body) }); }
    catch (e) {
      if (aloud.cardBusy === tok) aloud.cardBusy = null;
      if (e && e.message === 'signed out') return false;
      const b = (e && e.body) || {};
      toast(e && (e.status === 409 || e.status === 404) ? String(b.detail || ALOUD_CARD.stale) : ALOUD_REACH.tap);
      aloudCardsGet();
      return false;
    }
    if (aloud.cardBusy === tok) aloud.cardBusy = null;
    const after = r && r.card && Number.isInteger(r.card.rev) ? r.card.rev : null;
    const offer = act !== 'undo' && after !== null ? { buttons: [{ text: ALOUD_CARD.undo, run: () => aloudCardUndo(id, after) }] } : undefined;
    const kept = !!(r && r.status === 'kept');      // stage 4: accept on a finding keeps it, no task made
    toast(kept ? LOOKUP_WORD.kept : act === 'accept' ? ALOUD_CARD.made.replace('{id}', () => String(r && r.task_id)) : act === 'discard' ? ALOUD_CARD.discarded : ALOUD_CARD.backWait, false, offer);
    aloudCardsGet();
    if (act !== 'discard' && !kept) load();
    return true;
  }
  // Undo in the toast after a decision: the card waits again (POST /api/cards/{id}/undo with the rev the decision answered).
  function aloudCardUndo(id, rev) { return aloudCardAct(id, 'undo', null, rev); }
  // ---------- the assistant, stage 4: lookups, findings said at a gap (Task 5) ----------
  // A lookup is learned from an answer's `lookup` ({id, state}: a say, a reply's final, a look of the follow) and then read
  // with GET /api/lookups/{id}?after=<state> (the server's long poll), one at a time; its card is drawn in the stack's Waiting
  // block until it is done (its finding then waits there as a card). A finding is said only at a gap of THIS page's session
  // in Assist mode: nothing playing, nothing asked, no turn or reply on its way, the page shown, not paused; heard is reported
  // at its last clip's end ({cut: false}), said when a press or a pause cut it ({cut: true}). `aloud.lookups` is {list, said}.
  // A gap: the session held here in Assist mode, its owner's turn, nothing playing, asked or on its way, he is not speaking
  // (no utterance under way: `speech` frames counted or its start seen, `uttFront`), the page shown.
  // `mine`: the gap's own finding read is on its way (aloud.findingSaying.asking) and does not count against it.
  function aloudGap(mine) {
    const fs = aloud.findingSaying;
    if (!aloud.session || !aloudElsewhere() || (fs !== null && !(mine && fs && typeof fs === 'object' && fs.asking))) return false;
    if (aloud.state !== 'listening' && aloud.state !== 'waiting') return false;
    if (aloud.question || aloud.turn || aloud.sayReq || aloud.claude || aloud.queue.length || aloud.hold || aloud.speech > 0 || aloud.uttFront !== null) return false;
    return !document.hidden;
  }
  // A finding may wait to be said: a lookup of this session came back with a card not said here yet, at most two a session.
  function aloudFindingDue() {
    const L = aloud.lookups;
    if (!L || typeof L !== 'object' || !Array.isArray(L.list) || L.said >= 2) return false;
    return L.list.some(l => l.state === 'done' && Number.isInteger(l.card_id) && !l.spoken);
  }
  // A gap moment (the owner's turn begins: a reply's end with nothing asked, between two items of a walk, right after Resume):
  // the gap is looked at once the turn has settled (a timer of 0), only when a finding may wait (no timer otherwise).
  function aloudGapSoon() {
    if (!aloudElsewhere() || !aloudFindingDue() || aloud.gapT !== null) return;
    aloud.gapT = setTimeout(() => { aloud.gapT = null; aloudFindingNow(false); }, 0);
  }
  // The finding said: at once (`atOnce`, its lookup came back within seconds of the yes) when this is a gap, else only from a
  // gap moment. GET /api/cards/next (the oldest finding of the session not said yet; reads only), its clips played as a
  // reply, each tagged {card: id}; one finding per gap; the gap looked at again when the read comes back.
  async function aloudFindingNow(atOnce) {
    const s = aloud.session, L = aloud.lookups;
    if (!s || !aloudGap() || !aloudFindingDue()) return false;
    const claim = { id: null, asking: true, atOnce: !!atOnce }; aloud.findingSaying = claim;
    let r = null;
    try { r = await api('/api/cards/next?session_id=' + encodeURIComponent(s.id)); } catch (_) { r = null; }
    if (aloud.session !== s || aloud.findingSaying !== claim || aloud.lookups !== L) return false;
    aloud.findingSaying = null;
    const card = r && r.card && Number.isInteger(r.card.id) ? r.card : null, clips = r && Array.isArray(r.clips) ? r.clips.filter(c => c && c.card === (card && card.id)) : [];
    if (!card || !clips.length) { for (const l of L.list) if (l.state === 'done') l.spoken = true; return false; }      // nothing waits: none is said again
    for (const l of L.list) if (l.card_id === card.id) l.spoken = true;
    if (!aloudGap()) return false;      // the gap went while it was read: the next gap moment says it
    L.said += 1;
    aloudReply(clips);
    aloud.findingSaying = { id: card.id, ended: false };
    aloudCardsGet();
    return true;
  }
  // A card of the holding place is a finding (a heard report then carries `cut`): the one said at the gap, a card read as one,
  // or a lookup's card.
  function aloudFindingOf(id) {
    const fs = aloud.findingSaying;
    if (fs && typeof fs === 'object' && fs.id === id) return true;
    if (Array.isArray(aloud.cards) && aloud.cards.some(c => c && c.id === id && c.kind === 'finding')) return true;
    const L = aloud.lookups;
    return !!(L && typeof L === 'object' && Array.isArray(L.list) && L.list.some(l => l.card_id === id));
  }
  // A finding said at a gap and cut before its last clip ended (any press, a pause, a new reading): reported said, not heard.
  function aloudFindingCut() {
    const fs = aloud.findingSaying;
    if (!fs || typeof fs !== 'object' || !Number.isInteger(fs.id) || fs.ended) return;
    aloud.findingSaying = { id: fs.id, ended: true };
    aloudHeard({ token: 'card:' + fs.id, keys: [], card: fs.id }, true);
  }
  // An answer named the session's newest lookup: read again when it is new or its state moved (never a second poll for it).
  function aloudLookupSeen(l) {
    if (!l || !Number.isInteger(l.id) || l.id < 1 || !aloud.session || !aloudElsewhere()) return;
    const L = aloud.lookups, have = L && typeof L === 'object' && Array.isArray(L.list) ? L.list.find(x => x.id === l.id) : null;
    if (have && have.state === l.state) return;
    if (aloud.lookupReq && aloud.lookupReq.id === l.id) return;
    aloudLookupPoll(l.id);
  }
  // GET /api/lookups/{id}?after=<the state known> (the server answers when it moved, or after ten seconds): one outstanding
  // (aloud.lookupReq); an older or another lookup's answer, or one after the session ended, is dropped; it ends on done, failed,
  // declined, lapsed or lost (done with a card: the cards read again, and the finding said at once when the lookup says so).
  async function aloudLookupPoll(id) {
    const s = aloud.session;
    if (!s || !Number.isInteger(id) || id < 1) return;
    if (!aloud.lookups || typeof aloud.lookups !== 'object' || !Array.isArray(aloud.lookups.list)) aloud.lookups = { list: [], said: 0 };
    const L = aloud.lookups, have = L.list.find(x => x.id === id);
    const req = { id }; aloud.lookupReq = req;
    let r;
    try { r = await api(`/api/lookups/${id}` + (have && typeof have.state === 'string' ? '?after=' + encodeURIComponent(have.state) : '')); }
    catch (e) {
      if (aloud.lookupReq !== req) return;
      aloud.lookupReq = null;
      if (aloud.session === s && aloud.lookups === L && e && e.status === 404) { L.list = L.list.filter(x => x.id !== id); aloudStackDraw(); }
      return;
    }
    if (aloud.lookupReq !== req || aloud.session !== s || aloud.lookups !== L) return;
    aloud.lookupReq = null;
    if (!r || typeof r !== 'object' || r.id !== id || typeof r.state !== 'string') return;
    const was = L.list.find(x => x.id === id), spoken = !!(was && was.spoken);
    L.list = L.list.filter(x => x.id !== id).concat([Object.assign({}, r, { spoken })]).slice(-3);
    aloudStackDraw();
    if (['done', 'failed', 'declined', 'lapsed', 'lost'].includes(r.state)) {
      if (r.state === 'done' && Number.isInteger(r.card_id)) { aloudCardsGet(); if (r.at_once) aloudFindingNow(true); }
      return;
    }
    aloudLookupPoll(id);
  }
  // The lookups the stack draws as cards: asking, queued or running, or one that failed or was lost (its sentence said why).
  function aloudLookupsShown() {
    const L = aloud.lookups;
    if (!L || typeof L !== 'object' || !Array.isArray(L.list)) return [];
    return L.list.filter(l => ['asking', 'queued', 'running', 'failed', 'lost'].includes(l.state));
  }
  // The lookups' cards and the findings, after the task cards in the Waiting block (aloudWaitingHtml); every string through esc.
  function aloudOutsideHtml() {
    const holder = !!aloud.session && aloudAssistOk(), ed = draft.lookupEd || {}, f = aloud.focus, fid = f && Number.isInteger(f.task_id) ? f.task_id : null;
    const ls = aloudLookupsShown().map(l => lookupCardHtml(l, holder, holder && Object.prototype.hasOwnProperty.call(ed, String(l.id)), LOOKUP_WORD)).join('');
    const finds = (Array.isArray(aloud.cards) ? aloud.cards : []).filter(c => c.kind === 'finding').map(c => findingCardHtml(c, aloud.cardSaid, LOOKUP_WORD, fid)).join('');
    return ls || finds ? '<div class="acards aoutside">' + ls + finds + '</div>' : '';
  }
  // A lookup's button in the stack: Edit question (the holding page only), Look up (the edited question), Stop.
  function aloudLookupTap(b) {
    const d = (b && b.dataset) || {}, id = +d.lookup;
    if (!Number.isInteger(id) || id < 1) return;
    if (d.lookupAct === 'edit') aloudLookupEdit(id);
    else if (d.lookupAct === 'send') aloudLookupSend(id);
    else if (d.lookupAct === 'stop') aloudLookupStop(id);
  }
  // Edit question: the box opens with the question as asked, only on the page that holds the session (its token).
  function aloudLookupEdit(id) {
    if (!aloud.session || !aloudAssistOk() || !aloudElsewhere()) return;
    const l = aloudLookupsShown().find(x => x.id === id);
    if (!l || l.state !== 'asking') return;
    if (!draft.lookupEd) draft.lookupEd = {};
    draft.lookupEd[String(id)] = String(l.question || '');
    aloudStackDraw();
  }
  // Look up: POST /api/lookups/{id}/edit {session_id, page_token} for the row's own token, then /confirm {token, question}
  // with the question as edited (checked again by the server). A 409 reads the lookup again (it moved, lapsed, or another page
  // holds the session); a 400 says the server's words and keeps the box. One send at a time (aloud.lookupReq is the poll's).
  async function aloudLookupSend(id) {
    const s = aloud.session, ed = draft.lookupEd || {}, k = String(id);
    if (!s || !aloudAssistOk() || !aloudElsewhere() || !Object.prototype.hasOwnProperty.call(ed, k) || ed['#busy'] === k) return false;
    const question = String(ed[k] || '').trim();
    if (!question) return false;
    ed['#busy'] = k;
    let r;
    try {
      const t = await api(`/api/lookups/${id}/edit`, { method: 'POST', body: JSON.stringify({ session_id: s.id, page_token: aloud.pageToken }) });
      if (aloud.session !== s) return false;
      r = await api(`/api/lookups/${id}/confirm`, { method: 'POST', body: JSON.stringify({ token: String((t && t.token) || ''), question }) });
    } catch (e) {
      if (ed['#busy'] === k) delete ed['#busy'];
      if (aloud.session !== s || (e && e.message === 'signed out')) return false;
      const b = (e && e.body) || {};
      if (e && e.status === 400) { aloudNote(String(b.detail || ALOUD_REACH.tap)); return false; }
      if (e && e.status === 409) { delete ed[k]; aloudNote(String(b.detail || LOOKUP_WORD.moved)); aloudLookupPoll(id); aloudStackDraw(); return false; }
      aloudNote(ALOUD_REACH.tap);
      return false;
    }
    if (ed['#busy'] === k) delete ed['#busy'];
    delete ed[k];
    if (aloud.session !== s) return false;
    if (r && r.lookup && typeof r.lookup === 'object') aloudLookupSeen(r.lookup); else aloudLookupPoll(id);
    aloudStackDraw();
    return true;
  }
  // Stop: POST /api/lookups/{id}/cancel (a reader killed, a queued one failed); the lookup read again.
  async function aloudLookupStop(id) {
    const s = aloud.session;
    if (!s || !aloudAssistOk() || !aloudElsewhere()) return;
    try { await api(`/api/lookups/${id}/cancel`, { method: 'POST', body: '{}' }); } catch (_) {}
    if (aloud.session === s) aloudLookupPoll(id);
  }
  // A finding added to a task as a note by a tap (POST /api/cards/{id}/note {rev, target, task_id?}: a press): `asked` the
  // lookup's task, `task` the task named (the focus, or the opened task). The server's sentence said on the bar or in a toast;
  // the tray read (the note is staged there under <task>:note-f<card>). A refusal (409, 404) says why and reads the cards.
  async function aloudFindingNote(id, target, taskId, rev) {
    if (aloud.cardBusy || (target === 'task' && !(Number.isInteger(taskId) && taskId > 0))) return false;
    if (rev == null) { const c = (Array.isArray(aloud.cards) ? aloud.cards : []).find(x => x.id === id); if (!c) return false; rev = c.rev; }
    if (!Number.isInteger(rev)) return false;
    const tok = { id }; aloud.cardBusy = tok;
    let r;
    try { r = await api(`/api/cards/${id}/note`, { method: 'POST', body: JSON.stringify(Object.assign({ rev, target }, target === 'task' ? { task_id: taskId } : {})) }); }
    catch (e) {
      if (aloud.cardBusy === tok) aloud.cardBusy = null;
      if (e && e.message === 'signed out') return false;
      const b = (e && e.body) || {};
      toast(e && (e.status === 409 || e.status === 404) ? String(b.detail || ALOUD_CARD.stale) : ALOUD_REACH.tap);
      aloudCardsGet();
      return false;
    }
    if (aloud.cardBusy === tok) aloud.cardBusy = null;
    const said = r && Array.isArray(r.say) && r.say.length ? String(r.say[0]) : '';
    if (said) toast(said);
    if (r && r.status === 'staged') trayPoll();
    return !!(r && r.status === 'staged');
  }
  // What is typed in a lookup's box, kept in draft as typed (the stack never draws the value: aloudLookupBoxes puts it back).
  function aloudStackInput(e) {
    const t = e && e.target, k = t && t.dataset ? t.dataset.lookupQ : null;
    if (k == null) return;
    if (!draft.lookupEd) draft.lookupEd = {};
    if (Object.prototype.hasOwnProperty.call(draft.lookupEd, String(k))) draft.lookupEd[String(k)] = String(t.value || '').slice(0, 200);
  }
  // The lookup boxes drawn: their text put back from draft, never into the one being typed in.
  function aloudLookupBoxes(el) {
    if (!el || typeof el.querySelectorAll !== 'function' || !draft.lookupEd) return;
    el.querySelectorAll('[data-lookup-q]').forEach(b => { const v = draft.lookupEd[String(b.dataset.lookupQ)]; if (v != null && document.activeElement !== b && b.value !== v) b.value = v; });
  }
  // The stack's markup, pure and outside the controller: each helper is handed the data and its words (ALOUD_ROW, ALOUD_FACT,
  // ALOUD_STRIP) and draws every string of the server's or of others' as text (esc). Nothing is sorted, filtered or counted.
  // The numbered rows, in the server's order with the server's numbers: each a button the settle guard holds ([data-press]).
  function stackListHtml(w, pending, fid, rowWords, factWords) {
    const rows = w && Array.isArray(w.rows) ? w.rows : [];
    return `<ol class="alist">${rows.map(r => stackRowHtml(r, fid, pending, rowWords, factWords)).join('')}</ol>`;
  }
  // One row: "n · name · fact · state", its words as text; a closed or gone row struck, keeping its number.
  function stackRowHtml(r, fid, pending, rowWords, factWords) {
    const gone = r.name == null, struck = gone || r.state === 'closed';
    const st = gone ? 'gone' : r.state === 'closed' ? 'closed' : r.state === 'decided' || r.staged ? 'decided' : r.changed ? 'changed' : r.read ? 'read' : '';
    const fact = stackFact(r.fact, factWords);
    const cls = 'arow' + (fid !== null && r.task_id === fid ? ' infocus' : '') + (struck ? ' struck' : '');
    return `<li><button class="${cls}" data-press data-aloud-row="${esc(r.n)}" data-task="${esc(r.task_id)}"${pending ? ' data-alist="pending"' : ''}><span class="an">${esc(r.n)}</span><span class="aname">${esc(r.name)}</span>${fact ? `<span class="afact">${esc(fact)}</span>` : ''}${st ? `<span class="ast">${esc(rowWords[st])}</span>` : ''}</button></li>`;
  }
  // A row's date in words: its class when it says enough (overdue, passed, today, tomorrow), else the day.
  function stackFact(fact, factWords) {
    if (!fact || typeof fact !== 'object') return '';
    if (Object.prototype.hasOwnProperty.call(factWords, fact.class)) return factWords[fact.class];
    if (typeof fact.due !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(fact.due)) return '';
    try { return new Date(fact.due + 'T12:00:00').toLocaleDateString([], { weekday: 'short', month: 'short', day: 'numeric' }); } catch (_) { return fact.due; }
  }
  // The strip's heading: the fold, and the session's thread in Chat (a real path, /chat) when it has one.
  function stackStripHead(st, shut, words) {
    const th = Number.isInteger(st.thread_id) ? `<a class="athread" href="/chat" data-thread="${esc(st.thread_id)}">${esc(words.thread)}</a>` : '';
    return `<h3 class="ahead"><button class="afold" data-fold="assist:talk" aria-expanded="${!shut}">${esc(words.title)}</button>${th}</h3>`;
  }
  // The last four exchanges: what was heard, what was said, what was written and not said (muted), the task it was about as
  // a badge, a fast-path turn's staged chip. No Take back here (Planner's call 9: the tray has it).
  function stackStripHtml(st, words) {
    const rows = Array.isArray(st && st.strip) ? st.strip.slice(-4) : [];
    return `<ul class="astrip">${rows.map(x => stackExchangeHtml(x, words)).join('')}</ul>`;
  }
  // One exchange, every string as text.
  function stackExchangeHtml(x, words) {
    const said = Array.isArray(x.said) ? x.said.join(' ') : x.said, quiet = Array.isArray(x.not_said) ? x.not_said : [];
    const chips = (Array.isArray(x.chips) ? x.chips : []).map(c => Number.isInteger(c && c.id) ? `<span class="achip"><a class="lb" href="/t/${esc(c.id)}">Task-${esc(c.id)}</a> ${esc(c.name)}</span>` : '').join('');
    const staged = x.staged ? `<span class="chip astaged">${esc(words.staged)}</span>` : '';
    return `<li class="ax">${x.heard ? `<div class="aheard"><b>${esc(words.heard)}</b> ${esc(x.heard)}</div>` : ''}`
      + `${said ? `<div class="asaid"${x.others ? ' data-others="said"' : ''}><b>${esc(words.said)}</b> ${esc(said)}</div>` : ''}`
      + `${quiet.length ? `<div class="anotsaid"><span class="alabel">${esc(words.notSaid)}</span> ${esc(quiet.join(' '))}</div>` : ''}`
      + `${chips || staged ? `<div class="achips">${chips}${staged}</div>` : ''}`
      + `${x.reading ? `<div class="areading">${esc(LOOKUP_WORD.reading.replace('{label}', () => String(x.reading)))}</div>` : ''}</li>`;
  }
  // The holding place's cards, pure and outside the controller (as the stack's helpers): each is handed the cards and its words
  // (ALOUD_CARD). A card's title and body are the model's words, so every string is drawn as text (esc) and the title inside
  // “…”, marked as others' words (data-others).
  // The cards in the server's order (oldest first), the one just said marked.
  function cardsListHtml(cards, said, words) {
    return `<div class="acards">${cards.map(c => cardHtml(c, said, words)).join('')}</div>`;
  }
  // One card: its title, its day and project, Create and Discard (presses the server counts: data-press) and Edit.
  function cardHtml(c, said, words) {
    if (c.kind === 'finding') return findingCardHtml(c, said, LOOKUP_WORD, null);      // stage 4: a finding is drawn as one, never with Create
    if (c.kind === 'prompt') return promptCardFor(c, false);      // stage 5: a prompt for Claude Code, compact (its page holds the box)
    const b = c.body && typeof c.body === 'object' ? c.body : {}, facts = [b.due, b.project].filter(x => x != null && x !== '').map(String);
    const btn = (act, label, cls, press) => `<button class="btn small${cls}" data-card-act="${act}" data-card="${esc(c.id)}"${press ? ' data-press' : ''}>${esc(label)}</button>`;
    return `<div class="acard" data-card-id="${esc(c.id)}"><div class="actitle" data-others="title">“${esc(c.title)}”${c.id === said ? ` <span class="chip ajust">${esc(words.justRead)}</span>` : ''}</div>`
      + `${facts.length ? `<div class="acfacts" data-others="body">${esc(facts.join(' · '))}</div>` : ''}`
      + `<div class="acbtns">${btn('accept', words.create, ' primary', true)}${btn('edit', words.edit, '', false)}${btn('discard', words.discard, '', true)}</div></div>`;
  }
  // Today's section, folded until opened (its own fold key and handler: the panel's generic one assumes an open default):
  // "From the assistant · N"; nothing at all with no card.
  function cardsTodayHtml(cards, said, shut, words) {
    if (!Array.isArray(cards) || !cards.length) return '';
    return `<section class="group cardsgroup${shut ? ' folded' : ''}"><h3><button class="fold" data-cards-fold aria-expanded="${!shut}">${esc(words.today.replace('{n}', () => String(cards.length)))}</button></h3>${shut ? '' : cardsListHtml(cards, said, words)}</section>`;
  }
  // A card's page (/c/<id>): Back, the card's title, its editor (name, due, project from the page's projects; the values typed
  // kept in `ed`), Create and Discard; a card that is not waiting (decided, gone, unknown) says so; null cards: still loading.
  function cardPageHtml(id, cards, projects, ed, words) {
    const bar = `<div class="pbar"><button class="btn" id="card-back">‹ ${esc(words.back)}</button><span class="code">${esc(words.page)}</span></div>`;
    if (cards === null) return `<div class="taskpage cardpage">${bar}<div class="empty">${esc(words.loading)}</div></div>`;
    const c = (Array.isArray(cards) ? cards : []).find(x => x.id === id);
    if (!c) return `<div class="taskpage cardpage">${bar}<div class="empty">${esc(words.gone)}</div></div>`;
    if (c.kind === 'finding') return '<div class="taskpage cardpage" data-card-id="' + esc(c.id) + '">' + bar + findingCardHtml(c, null, LOOKUP_WORD, null) + '</div>';      // stage 4
    if (c.kind === 'prompt') return promptPageHtml(c.id, c.body && c.body.handoff, c, words);      // stage 5: the prompt's own page
    const b = c.body && typeof c.body === 'object' ? c.body : {}, e = ed && typeof ed === 'object' ? ed : {};
    const val = k => (Object.prototype.hasOwnProperty.call(e, k) ? e[k] : b[k]) == null ? '' : String(Object.prototype.hasOwnProperty.call(e, k) ? e[k] : b[k]);
    const ps = (Array.isArray(projects) ? projects : []).map(String); if (val('project') && !ps.includes(val('project'))) ps.push(val('project'));
    const opts = `<option value="">${esc(words.noProject)}</option>` + ps.map(p => `<option value="${esc(p)}"${p === val('project') ? ' selected' : ''}>${esc(p)}</option>`).join('');
    return `<div class="taskpage cardpage" data-card-id="${esc(c.id)}">${bar}<h2 data-others="title">“${esc(c.title)}”</h2>`
      + `<div class="cardedit"><label class="sfield">${esc(words.name)}<input type="text" maxlength="80" data-card-ed="name" value="${esc(val('name') || c.title)}"></label>`
      + `<label class="sfield">${esc(words.due)}<input type="date" data-card-ed="due" value="${esc(val('due').slice(0, 10))}"></label>`
      + `<label class="sfield">${esc(words.project)}<select data-card-ed="project">${opts}</select></label></div>`
      + `<div class="acbtns"><button class="btn primary" data-card-act="accept" data-card="${esc(c.id)}" data-press>${esc(words.create)}</button><button class="btn" data-card-act="discard" data-card="${esc(c.id)}" data-press>${esc(words.discard)}</button></div></div>`;
  }
  // The fields of a card's page that differ from the card's own (what an accept's draft carries: the edited fields only).
  function cardDraftOf(card, ed) {
    const b = card && card.body && typeof card.body === 'object' ? card.body : {}, out = {};
    for (const [k, v] of Object.entries(ed && typeof ed === 'object' ? ed : {})) {
      const was = k === 'name' ? (b.name == null ? card.title : b.name) : b[k], now = v == null ? '' : String(v);
      if (!['name', 'due', 'project'].includes(k) || now === String(was == null ? '' : was) || (k === 'name' && !now.trim())) continue;
      out[k] = now === '' ? null : now;
    }
    return out;
  }
  // Stage 4 (Task 5): a finding's card and a lookup's card, pure and outside the controller (as the cards' helpers): each is
  // handed its data and its words (LOOKUP_WORD). A question, a claim, a host, a path and a title are the model's or a web
  // page's words: every string drawn as text (esc), a claim and a title inside “…” marked as others' (data-others); a page's
  // address is shown as text, never as a link; nothing of a card is said here.
  // A finding: the question, each finding (its claim, where it came from and when, not sure, others disagree), Add as note
  // (the lookup's task), Add to the focus (`focusId`, when a task is in focus), Keep and Discard (presses: data-press).
  function findingCardHtml(c, said, words, focusId) {
    const b = c.body && typeof c.body === 'object' ? c.body : {}, fs = Array.isArray(b.findings) ? b.findings.filter(f => f && typeof f === 'object') : [];
    const btn = (act, label, cls, extra) => `<button class="btn small${cls}" data-card-act="${act}" data-card="${esc(c.id)}" data-rev="${esc(c.rev)}"${extra} data-press>${esc(label)}</button>`;
    const one = f => {
      const src = [String(f.host == null ? '' : f.host) + String(f.path == null ? '' : f.path), f.date == null ? '' : String(f.date)].filter(Boolean).join(' · ');
      const tags = [f.confidence === 'low' ? words.unsure : '', f.disagree === true ? words.disagree : ''].filter(Boolean).join(' · ');
      return `<li class="afind"><span class="aclaim" data-others="claim">“${esc(f.claim)}”</span>${src ? ` <span class="asrc" data-others="source">${esc(src)}</span>` : ''}${tags ? ` <span class="aunsure">${esc(tags)}</span>` : ''}</li>`;
    };
    const focus = Number.isInteger(focusId) && focusId > 0 ? btn('note-focus', words.noteFocus, '', ` data-task="${esc(focusId)}"`) : '';
    const note = fs.length ? btn('note', words.note, ' primary', '') + focus : '';
    return `<div class="acard afinding" data-card-id="${esc(c.id)}"><div class="actitle" data-others="title">“${esc(c.title)}”${c.id === said ? ` <span class="chip ajust">${esc(words.justRead)}</span>` : ''}</div>`
      + (fs.length ? `<ul class="afinds">${fs.map(one).join('')}</ul>` : `<div class="acfacts">${esc(words.nothing)}</div>`)
      + `<div class="acbtns">${note}${btn('accept', words.keep, '', '')}${btn('discard', words.discard, '', '')}</div></div>`;
  }
  // A lookup's card: asking (the question, Edit question on the holding page; editing: its box and Look up), looking (Stop on
  // the holding page), or failed (Did not finish, and the server's sentence why). '' for any other state.
  function lookupCardHtml(l, holder, editing, words) {
    const others = Array.isArray(l.from_others) && l.from_others.length ? ' data-others="question"' : '';
    const q = `<div class="alq"${others}>“${esc(l.question)}”</div>`, id = esc(l.id);
    const btn = (act, label, cls) => `<button class="btn small${cls}" data-lookup-act="${act}" data-lookup="${id}"${act === 'send' ? ' data-press' : ''}>${esc(label)}</button>`;
    const card = (cls, state, body) => `<div class="acard alookup ${cls}" data-lookup-id="${id}"><div class="acstate">${esc(state)}</div>${body}</div>`;
    if (l.state === 'asking') {
      if (holder && editing) return card('asking', words.asking, `<textarea class="alqbox" id="lookup-q-${id}" data-lookup-q="${id}" maxlength="200" rows="2" aria-label="${esc(words.edit)}"></textarea><div class="acbtns">${btn('send', words.send, ' primary')}</div>`);
      return card('asking', words.asking, q + (holder ? `<div class="acbtns">${btn('edit', words.edit, '')}</div>` : ''));
    }
    if (l.state === 'queued' || l.state === 'running') return card('looking', words.looking, q + (holder ? `<div class="acbtns">${btn('stop', words.cancel, '')}</div>` : ''));
    if (l.state === 'failed' || l.state === 'lost') {
      const why = Array.isArray(l.said) && l.said.length ? String(l.said[0]) : '';
      return card('failed', words.failed, q + (why ? `<div class="acfacts">${esc(why)}</div>` : ''));
    }
    return '';
  }
  // ---------- the assistant, stage 5: a prompt for Claude Code (Task 5) ----------
  // A prompt card (a card of kind `prompt`, body {handoff: id}) draws its hand-off as GET /api/handoffs/{id} gives it: the prompt
  // exactly as it would be sent and its SHA-256, the model's fields, the mark, the machines, the settings, the state. Every
  // string of the model's or of a session's (the prompt, the goal, the steps, the report, sent_from, the worktree, the branch,
  // the repository) is drawn as text through esc, never md(), never a link. NOTHING sends but a tap on the sheet's Send: the
  // card's Send to… puts an edit first (PUT, with the hash the edit began from), then asks for the sheet (POST confirm, the
  // settings exactly as the card holds them and the hash of the text drawn); the sheet's Send posts its token once. None of
  // this names the controller: the stack draws a prompt card through cardHtml, and one document listener takes the clicks.
  // The hand-off read for a prompt card, or null while it is read (read again when its card's rev moved).
  function handoffOf(hid, rev) {
    if (!Number.isInteger(hid) || hid < 1) return null;
    const got = hoff.cache.get(hid);
    if ((!got || (rev != null && got.rev !== rev)) && !hoff.req.has(hid)) handoffGet(hid, rev);
    return got ? got.h : null;
  }
  // GET /api/handoffs/{id}: one read per hand-off on its way; an answer overtaken by a newer one (a later read, a PUT's or a
  // send's answer, taken meanwhile) is dropped; a 404 is kept as gone.
  async function handoffGet(hid, rev) {
    const req = { rev }; hoff.req.set(hid, req);
    let h = null, gone = false;
    try { h = await api('/api/handoffs/' + hid); } catch (e) { gone = !!(e && e.status === 404); }
    if (hoff.req.get(hid) !== req) return;
    hoff.req.delete(hid);
    if (h && h.id === hid) handoffTake(h, rev);
    else if (gone) handoffTake({ id: hid, gone: true }, rev);
  }
  // An answer about a hand-off taken in: kept (with the card's rev it was read for), a read still on its way dropped as older,
  // the card's page told which hand-off its card holds (ui.cardHo: a sent card leaves the waiting list), drawn when it changed.
  function handoffTake(h, rev) {
    const was = hoff.cache.get(h.id);
    hoff.req.delete(h.id);
    hoff.cache.set(h.id, { h, rev: rev !== undefined ? rev : was ? was.rev : undefined });
    if (hoffMore.rebase.has(h.id) && h.state === 'draft' && typeof (draft.handoff || {})[h.id] === 'string' && draft.hoBase) { draft.hoBase[h.id] = String(h.prompt_sha256 || ''); hoffMore.rebase.delete(h.id); }
    if (Number.isInteger(h.card_id)) handoffKeepCard(h.card_id, h.id);
    if (!was || JSON.stringify(was.h) !== JSON.stringify(h)) handoffRedraw();
    handoffWatch();
  }
  // A prompt card's hand-off remembered for its page (ui.cardHo, this tab's session storage; the newest hundred).
  function handoffKeepCard(cardId, hid) {
    if (!ui.cardHo || typeof ui.cardHo !== 'object') ui.cardHo = {};
    if (ui.cardHo[cardId] === hid) return;
    ui.cardHo[cardId] = hid;
    const keys = Object.keys(ui.cardHo); if (keys.length > 100) delete ui.cardHo[keys[0]];
    try { sessionStorage.setItem('factotum.cardHo', JSON.stringify(ui.cardHo)); } catch (_) {}
  }
  // The panel and the stack drawn again (after the press under way; not while something else is typed).
  function handoffRedraw() { afterPress('handoff', () => { if (!typingNow()) render(); }); }
  // While a hand-off the page holds is live it is read again every HANDOFF_WATCH_MS: reads only, a poll's answer never sends.
  function handoffWatch() {
    if (hoff.watchT !== null) return;
    const live = [...hoff.cache.values()].filter(x => x.h && ['awaiting', 'starting', 'running', 'stalled'].includes(x.h.state)).map(x => x.h.id);
    if (!live.length) return;
    hoff.watchT = setTimeout(() => { hoff.watchT = null; live.forEach(id => { if (!hoff.req.has(id)) handoffGet(id); }); }, handoffWatchMs([...hoff.cache.values()].map(x => x.h), Date.now()));
  }
  // How soon the watch reads again, pure: every 15 s while an awaiting hand-off is past its time on this page's clock (the page
  // says so with Refuse only) until the server's lapse makes it a draft, else every 20 s.
  function handoffWatchMs(hs, now) {
    const past = (hs || []).some(h => h && h.state === 'awaiting' && h.approval && Number.isFinite(Date.parse(String(h.approval.expires_at || ''))) && now > Date.parse(String(h.approval.expires_at)));
    return past ? 15000 : 20000;
  }
  // What the card's controls hold: the machine picked ('' is Anywhere) and the settings, the card's own unless changed here.
  function handoffWant(h) {
    const s = ((draft.hoSet || {})[h.id]) || {}, own = h.settings || {};
    const out = { machine: typeof s.machine === 'string' ? s.machine : (typeof h.machine === 'string' ? h.machine : '') };
    for (const k of ['where', 'may', 'budget_usd', 'hours']) out[k] = Object.prototype.hasOwnProperty.call(s, k) ? s[k] : own[k];
    return out;
  }
  // Why a machine the card may run on cannot take it now (its problem, not usable, its last check not ready), or null.
  function handoffNotNow(m, words) {
    if (!m || !m.usable || m.problem) return String((m && m.problem) || words.cannot);
    if (m.ready && !m.ready.ok) return String(m.ready.why || words.cannot);
    return null;
  }
  // The machine a pick names ('' is Anywhere: the first ready one in the card's order, else the first not refused, whose fresh
  // check at the confirmation decides); null when none can take it.
  function handoffPick(h, pick, words) {
    const ms = Array.isArray(h.machines) ? h.machines : [], can = m => handoffNotNow(m, words) === null;
    if (pick) { const m = ms.find(x => x.name === pick); return m && can(m) ? m : null; }
    return ms.find(m => can(m) && m.ready && m.ready.ok) || ms.find(can) || null;
  }
  // The choices the settings' controls offer: what the picked machine's wrapper allows for the folder (its last check's limits:
  // no `main` unless listed, may up to its most, a dollar cap up to its top and "No dollar cap" only where uncapped, hours up to
  // its longest), else the card's own value alone. A value the card holds that is not allowed stays, shown and not choosable.
  function handoffChoices(lim, cur, words) {
    const L = lim && typeof lim === 'object' ? lim : null, o = (v, label, ok) => ({ v: v == null ? 'none' : String(v), label, ok });
    const money = n => '$' + Number(n).toFixed(2), hrs = n => String(n) + ' ' + words.hours;
    const nums = (base, top, curN) => [...new Set(base.concat([top], typeof curN === 'number' ? [curN] : []))].filter(n => typeof n === 'number' && n > 0 && n <= top).sort((a, b) => a - b);
    const keep = (list, v, label) => list.some(x => x.v === (v == null ? 'none' : String(v))) ? list : list.concat([o(v, label, false)]);
    const where = L ? ['worktree', 'branch', 'main'].filter(x => (Array.isArray(L.where) ? L.where : []).includes(x)).map(x => o(x, HANDOFF_WHERE[x], true)) : [];
    const mays = ['plan', 'edits', 'act'], may = L ? mays.slice(0, mays.indexOf(L.most) + 1).map(x => o(x, HANDOFF_MAY[x], true)) : [];
    const budget = L ? (L.uncapped === true ? [o(null, words.uncapped, true)] : []).concat(nums([1, 2, 5, 10, 20, 50], Number(L.max_budget_usd) || 0, cur.budget_usd).map(n => o(n, money(n), true))) : [];
    const hours = L ? nums([0.5, 1, 2, 4, 8, 12, 24], Number(L.max_hours) || 0, cur.hours).map(n => o(n, hrs(n), true)) : [];
    return { where: keep(where, cur.where, HANDOFF_WHERE[cur.where] || String(cur.where)), may: keep(may, cur.may, HANDOFF_MAY[cur.may] || String(cur.may)),
      budget_usd: keep(budget, cur.budget_usd, cur.budget_usd == null ? words.uncapped : money(cur.budget_usd)), hours: keep(hours, cur.hours, hrs(cur.hours)) };
  }
  // A prompt card wherever it is drawn (the stack's Waiting block and Today: compact; a card's page: `full`), from its card.
  function promptCardFor(card, full) {
    const hid = card && card.body && Number.isInteger(card.body.handoff) ? card.body.handoff : null;
    return promptHandoffHtml(hid, card, full);
  }
  // The card's markup from the hand-off held (loading or gone said so), with this page's choices and typed text.
  function promptHandoffHtml(hid, card, full) {
    const h = Number.isInteger(hid) ? handoffOf(hid, card ? card.rev : undefined) : { gone: true }, w = HANDOFF_WORD;
    if (!h || h.gone) return `<div class="acard aprompt"><div class="acstate">${esc(w.title)}</div><div class="acfacts">${esc(h ? w.gone : w.loading)}</div></div>`;
    handoffWatch();
    const want = handoffWant(h), pick = handoffPick(h, want.machine, w), ms = Array.isArray(h.machines) ? h.machines : [], now = Date.now();
    // the limits the machine's last answer gave (2026-11-26: whatever its age; the confirm checks afresh), else the first known
    const from = pick && pick.ready && pick.ready.limits ? pick : ms.find(m => m.ready && m.ready.limits && (!want.machine || m.name === want.machine)) || pick;
    const lim = from && from.ready ? from.ready.limits || null : null;
    const machines = ms.map(m => { const why = handoffNotNow(m, w); return { name: String(m.name), why, checked: !!m.ready, label: !m.usable || m.problem ? why : handoffReadyWords(m.ready, now, w) }; });
    const typed = (draft.handoff || {})[h.id], ask = from ? String(from.name) : String(want.machine || ((ms[0] || {}).name || ''));
    const limLine = lim || h.state !== 'draft' || !ask ? '' : (hoff.checks[ask] && hoff.checks[ask].busy ? w.limitsAsking : w.limitsUnknown).replace('{machine}', () => ask);
    const model = from ? from.model : pick ? pick.model : null;
    return promptCardHtml(h, { card, full: !!full, text: typeof typed === 'string' ? typed : String(h.prompt || ''), want, machines, limLine,
      model: typeof model === 'string' && model ? model : null, now,
      choices: handoffChoices(lim, want, w), words: w, states: HANDOFF_STATE, wheres: HANDOFF_WHERE, mays: HANDOFF_MAY, busy: !!hoff.busy && hoff.busy.id === h.id,
      approval: h.state === 'awaiting' ? handoffApprovalOf(h, !!full) : null });
  }
  // The prompt card, pure: handed the hand-off and everything else (`o`); every string of the server's, the model's or a
  // session's drawn as text (esc). Draft: the goal and steps as the model's (data-others), lines that repeat what the session
  // read marked, the mark, the prompt (a box on the card's page, kept in draft.handoff as typed), the machine picked (each greyed
  // with its why when it cannot take it now; Anywhere first) and, on the card's page, the four settings; Copy, Send to… (with the
  // hash of the text drawn), Edit (compact) and Discard (a waiting card). After a send: the state in the server's words, Stop
  // while it runs (or Factotum lost track of a start), where it ran, `claude --resume <session id>` as text, the report in “…”.
  // A start refused by the machine used the card up: Copy and one line that a new draft is needed, never Send again.
  function promptCardHtml(h, o) {
    const w = o.words, id = esc(h.id), card = o.card, f = h.fields && typeof h.fields === 'object' ? h.fields : {};
    const isDraft = h.state === 'draft', canSend = isDraft && h.enabled !== false;
    const flags = new Set((Array.isArray(h.copied) ? h.copied : []).filter(c => c && typeof c === 'object').map(c => String(c.field) + ':' + String(c.line)));
    const flag = k => flags.has(k) ? ` <span class="hoflag">${esc(w.flagged)}</span>` : '';
    const said = Array.isArray(h.said) ? h.said.map(String).join(' ') : '';
    const goal = card && card.title != null ? card.title : f.goal;
    const task = h.task && Number.isInteger(h.task.id) ? `<div class="acfacts hotask">${esc(w.task)} <a class="lb" href="/t/${esc(h.task.id)}">Task-${esc(h.task.id)}</a> ${esc(h.task.name)}</div>` : '';
    const where = [h.repo ? w.repo + ' ' + h.repo : '', h.folder ? w.folder.replace('{folder}', () => String(h.folder)) : ''].filter(Boolean).join(' · ');
    let body = `<div class="acstate">${esc(w.title)} · ${esc(o.states[h.state] || h.state)}${h.prompt_edited ? ' · ' + esc(w.edited) : ''}</div>`
      + `<div class="actitle${flags.has('goal:1') ? ' flagged' : ''}" data-others="title">“${esc(goal)}”${flag('goal:1')}</div>` + task
      + (where ? `<div class="acfacts" data-others="repo">${esc(where)}</div>` : '');
    if (o.full) {
      const steps = Array.isArray(f.steps) ? f.steps : [], look = Array.isArray(f.look_first) ? f.look_first : [];
      body += `<div class="hofields" data-others="fields"><div class="holbl">${esc(w.steps)}</div><ol class="hosteps">${steps.map((s, i) => `<li${flags.has('steps:' + (i + 1)) ? ' class="flagged"' : ''}>${esc(s)}${flag('steps:' + (i + 1))}</li>`).join('')}</ol>`
        + `<div class="hodone${flags.has('done_when:1') ? ' flagged' : ''}"><span class="holbl">${esc(w.doneWhen)}</span> ${f.done_when ? esc(f.done_when) + flag('done_when:1') : `<span class="muted">${esc(w.assumed)}</span>`}</div>`
        + (look.length ? `<div class="holook"><span class="holbl">${esc(w.lookFirst)}</span> ${look.map(p => `<code>${esc(p)}</code>`).join(' ')}</div>` : '') + '</div>';
    }
    if (h.mark) body += `<div class="acfacts homark">${esc(w.marked.replace('{mark}', () => String(h.mark)))}</div>`;
    if (flags.size) body += `<div class="acfacts hoflagline">${esc(w.copiedLine)}</div>`;
    if (said) body += `<div class="acfacts hosaid" role="status">${esc(said)}</div>`;
    if (h.state === 'awaiting') body += handoffApprovalHtml(h, o.approval || { full: !!o.full, words: w, wheres: o.wheres, mays: o.mays, host: '', canAsk: false, now: 0, line: '', busy: false, until: '' });
    if (isDraft && o.full) body += `<label class="holbl" for="ho-${id}">${esc(w.prompt)}</label><textarea id="ho-${id}" class="hoprompt" data-ho-text="${id}" data-sha="${esc(h.prompt_sha256)}" rows="14" spellcheck="false">${esc(o.text)}</textarea>`;
    else if (!(h.state === 'awaiting' && o.full)) body += `<details class="hopre"><summary>${esc(w.prompt)}</summary><pre class="hoprompt" data-others="prompt">${esc(isDraft ? o.text : h.prompt)}</pre></details>`;
    const modelWords = o.model ? w.modelIs.replace('{model}', () => o.model) : w.modelDefault;
    if (canSend) {
      const sel = (key, label, opts, cur) => `<label class="hoctl"><span class="holbl">${esc(label)}</span><select data-ho-set="${esc(key)}" data-ho-id="${id}">${opts.map(x => `<option value="${esc(x.v)}"${x.v === cur ? ' selected' : ''}${x.ok ? '' : ' disabled'}>${esc(x.label)}</option>`).join('')}</select></label>`;
      const ms = [{ v: '', label: w.anywhere, ok: true }].concat(o.machines.map(m => ({ v: m.name, label: m.name + ' · ' + String(m.label || (m.why !== null ? m.why : m.checked ? w.ready : w.notChecked)), ok: m.why === null })));
      const cur = k => o.want[k] == null ? 'none' : String(o.want[k]);
      const facts = [o.wheres[o.want.where] || o.want.where, o.mays[o.want.may] || o.want.may, o.want.budget_usd == null ? w.uncapped : '$' + Number(o.want.budget_usd).toFixed(2), String(o.want.hours) + ' ' + w.hours, modelWords].join(' · ');
      body += o.full ? `<div class="hoset">${sel('machine', w.machine, ms, o.want.machine || '')}` + sel('where', w.where, o.choices.where, cur('where')) + sel('may', w.may, o.choices.may, cur('may')) + sel('budget_usd', w.budget, o.choices.budget_usd, cur('budget_usd')) + sel('hours', w.time, o.choices.hours, cur('hours')) + '</div>'
          + `<div class="acfacts homodel"><span class="holbl">${esc(w.apModel)}</span> ${esc(o.model || w.modelDefault)}</div>` + (o.limLine ? `<div class="acfacts hint holim" role="status">${esc(o.limLine)}</div>` : '')
        : `<div class="acfacts hofacts">${esc(facts)}</div>`;
    } else if (isDraft) body += `<div class="acfacts hint warn">${esc(w.off)}</div>`;
    if (!isDraft && h.state !== 'discarded') {
      const ran = [h.sent_from ? w.sentFrom.replace('{device}', () => String(h.sent_from)) : '', h.model ? w.modelIs.replace('{model}', () => String(h.model)) : w.modelDefault].filter(Boolean).join(' · ');
      if (ran) body += `<div class="acfacts" data-others="ran">${esc(ran)}</div>`;
      body += handoffPickUpHtml(h, w);
      if (h.state === 'failed' && h.error === 'not_started') body += `<div class="acfacts hint warn">${esc(w.newDraft)}</div>`;
      if (h.report) body += `<div class="horeport"><div class="holbl">${esc(w.report)}</div><div class="hoq" data-others="report">“${esc(h.report)}”</div></div>`;
    }
    const btn = (act, label, cls, extra) => `<button class="btn small${cls}" data-ho-act="${act}" data-ho-id="${id}"${extra}>${esc(label)}</button>`;
    const live = ['starting', 'running', 'stalled'].includes(h.state) || (h.state === 'lost' && h.error === 'unreachable');
    const waiting = !!card && card.state === 'waiting' && isDraft;
    const cardBtn = (act, label, press) => `<button class="btn small" data-card-act="${act}" data-card="${esc(card.id)}" data-rev="${esc(card.rev)}"${press ? ' data-press' : ''}>${esc(label)}</button>`;
    body += '<div class="acbtns">' + (h.state !== 'discarded' && h.prompt ? btn('copy', w.copy, '', '') : '')
      + (canSend && o.full ? btn('send', o.busy ? w.sendBusy : w.sendTo, ' primary', ` data-sha="${esc(h.prompt_sha256)}" data-press${o.busy ? ' disabled aria-busy="true"' : ''}`) : '')
      + (canSend && waiting && !o.full ? `<button class="btn small primary" data-card-act="edit" data-ho-opener data-card="${esc(card.id)}" data-rev="${esc(card.rev)}">${esc(w.sendTo)}</button>` : '')
      + (live ? btn('stop', w.stop, '', '') : '') + (waiting && !o.full ? cardBtn('edit', w.edit, false) : '') + (waiting ? cardBtn('discard', w.discard, true) : '') + '</div>';
    return `<div class="acard aprompt${o.full ? ' full' : ''}" data-card-id="${card ? esc(card.id) : ''}" data-ho="${id}">${body}</div>`;
  }
  // A prompt card's page (/c/<id>): Back and the full card; `hid` from the card, or from ui.cardHo once the card was sent.
  function promptPageHtml(cardId, hid, card, cw) {
    const bar = `<div class="pbar"><button class="btn" id="card-back">‹ ${esc(cw.back)}</button><span class="code">${esc(HANDOFF_WORD.title)}</span></div>`;
    return `<div class="taskpage cardpage" data-card-id="${esc(cardId)}">${bar}${promptHandoffHtml(Number.isInteger(hid) ? hid : null, card, true)}</div>`;
  }
  // Send to… on a card: the shown text's hash must be the hand-off held (else it is drawn again and nothing is asked); an
  // edit is put first (PUT {expect_sha256: the hash the typing began from, prompt?, settings?}) and the answer must hold the text
  // he read (a settings change rebuilds a text that is not his: drawn again, asked again); then POST confirm with the settings
  // exactly as the hand-off holds them and its hash, and the sheet with the server's words. A refusal says the server's words;
  // a 409 or 404 reads the card again. Nothing here sends: only the sheet's Send does.
  async function handoffSend(id, shown) {
    if (hoff.busy) return false;
    const got = hoff.cache.get(id), h = got && got.h, w = HANDOFF_WORD;
    if (!h || h.gone || h.state !== 'draft') return false;
    if (shown !== h.prompt_sha256) { toast(w.reread); handoffRedraw(); return false; }
    const want = handoffWant(h), typed = (draft.handoff || {})[id], edited = typeof typed === 'string' && typed !== h.prompt;
    const own = h.settings || {}, setChanged = ['where', 'may', 'budget_usd', 'hours'].some(k => want[k] !== own[k]);
    const m = handoffPick(h, want.machine, w);
    if (!m) { toast(w.noMachine); return false; }
    const tok = { id }; hoff.busy = tok; handoffBusyDraw();
    try {
      let cur = h;
      if (edited || setChanged) {
        const body = { expect_sha256: edited && typeof (draft.hoBase || {})[id] === 'string' ? draft.hoBase[id] : h.prompt_sha256 };
        if (edited) body.prompt = typed;
        if (setChanged) body.settings = { where: want.where, may: want.may, budget_usd: want.budget_usd, hours: want.hours };
        const r = await api('/api/handoffs/' + id, { method: 'PUT', body: JSON.stringify(body) });
        cur = r && r.handoff && r.handoff.id === id ? r.handoff : null;
        if (!cur) { toast(w.reach); return false; }
        if (edited) { delete draft.handoff[id]; if (draft.hoBase) delete draft.hoBase[id]; }
        if (draft.hoSet && draft.hoSet[id]) draft.hoSet[id] = { machine: want.machine };
        handoffTake(cur);
        if (cur.prompt !== (edited ? typed : h.prompt)) { toast(w.reread); return false; }
      }
      const s = cur.settings || {};
      const r = await api(`/api/handoffs/${id}/confirm`, { method: 'POST', body: JSON.stringify({ machine: m.name, where: s.where, may: s.may, budget_usd: s.budget_usd, hours: s.hours, prompt_sha256: cur.prompt_sha256 }) });
      if (!r || typeof r.token !== 'string' || !r.token) { toast(w.reach); return false; }
      hoff.sheet = { id, token: r.token, words: String(r.words || ''), machine: r.machine, folder: r.folder, own: !!cur.prompt_edited };
      handoffSheetDraw();
      return true;
    } catch (e) {
      if (e && e.status === 409 && (e.body || {}).why === 'stale' && typeof (draft.handoff || {})[id] === 'string') hoffMore.rebase.add(id);      // S2: his text kept, compared with the fresh read
      handoffFailed(e, id); return false;
    }
    finally { if (hoff.busy === tok) { hoff.busy = null; handoffBusyDraw(); } }
  }
  // Send to… drawn busy and inert while its confirmation is on its way (the button disabled in place at the tap, since a
  // redraw may wait for the press to end; promptCardHtml draws it so too), and as before once the sheet is up or it failed.
  function handoffBusyDraw() {
    const b = hoff.busy, all = typeof document.querySelectorAll === 'function' ? document.querySelectorAll('[data-ho-act="send"]') : [];
    for (const el of all) {
      const on = !!b && String(b.id) === String(el.dataset && el.dataset.hoId);
      el.disabled = on; el.textContent = on ? HANDOFF_WORD.sendBusy : HANDOFF_WORD.sendTo;
      if (typeof el.setAttribute === 'function') el.setAttribute('aria-busy', on ? 'true' : 'false');
    }
  }
  // A refused or failed call about a hand-off: the server's words (a 409 or 404 then reads the card again: it moved, lapsed,
  // was sent or discarded), else that Factotum could not be reached.
  function handoffFailed(e, id) {
    if (e && e.message === 'signed out') return;
    const why = String((e && (e.detail || (e.body && e.body.detail))) || '');
    if (e && (e.status === 409 || e.status === 404)) { toast(why || HANDOFF_WORD.reread); handoffGet(id); return; }
    toast(e && e.status === 400 && why ? why : HANDOFF_WORD.reach);
  }
  // The sheet, pure: the server's confirmation words (machine, folder, where, may, budget, time, the mark), the line that his
  // own text keeps its Limits lines, Send and Cancel. Any other press or any key dismisses it (handoffDismiss, handoffKey).
  function handoffSheetHtml(c, w) {
    return `<div class="hosheet-box" role="dialog" aria-modal="true" aria-labelledby="ho-sheet-words"><p id="ho-sheet-words" class="howords">${esc(c.words)}</p>`
      + (c.own ? `<p class="hint">${esc(w.yours)}</p>` : '')
      + `<div class="acbtns"><button class="btn primary" data-ho-sheet="send" data-press>${esc(w.send)}</button><button class="btn" data-ho-sheet="cancel">${esc(w.cancel)}</button></div></div>`;
  }
  // The sheet drawn (made once, on the body, above everything) or hidden.
  function handoffSheetDraw() {
    let el = document.getElementById('ho-sheet');
    if (!hoff.sheet) { if (el) { el.hidden = true; el.innerHTML = ''; } return; }
    if (!el) { el = document.createElement('div'); el.id = 'ho-sheet'; el.className = 'hosheet'; document.body.appendChild(el); }
    el.innerHTML = handoffSheetHtml(hoff.sheet, HANDOFF_WORD); el.hidden = false;
    hoffMore.sheetAt = performance.now(); hoffMore.sheetDown = false;
  }
  // Cancel, Esc, any other press: the sheet goes and its token is never sent (it lapses on the server).
  function handoffSheetClose() { if (!hoff.sheet) return; hoff.sheet = null; handoffSheetDraw(); }
  // The sheet's Send, tapped (a pointer's click: handoffClick): the token posted once (POST send {token, device}); the sheet
  // goes at the tap, so a second tap finds none. The answer's state in the server's words, with Open to the card's page; the
  // cards read again (the card was accepted). A refusal says the server's words and reads the card again.
  async function handoffSheetSend() {
    const s = hoff.sheet;
    if (!s || hoff.busy) return false;
    hoff.sheet = null; handoffSheetDraw();
    const tok = { id: s.id }; hoff.busy = tok;
    let r;
    try { r = await api(`/api/handoffs/${s.id}/send`, { method: 'POST', body: JSON.stringify({ token: s.token, device: deviceLabel() }) }); }
    catch (e) { if (hoff.busy === tok) hoff.busy = null; handoffFailed(e, s.id); return false; }
    if (hoff.busy === tok) hoff.busy = null;
    const h = r && r.handoff && r.handoff.id === s.id ? r.handoff : null;
    if (h) handoffTake(h);
    const said = h && Array.isArray(h.said) && h.said.length ? String(h.said[0]) : String(HANDOFF_STATE[r && r.state] || '');
    const cid = h && Number.isInteger(h.card_id) ? h.card_id : null;
    toast(said, false, cid !== null && ui.card !== cid ? { buttons: [{ text: HANDOFF_WORD.open, run: () => handoffOpen(cid, s.id) }] } : undefined);
    hoffMore.liveAt = -Infinity;
    cardsReload();
    return true;
  }
  // Copy: the text the card shows (his edit when he typed one) written to the clipboard first thing in the tap, before anything
  // is awaited (a browser refuses a write after one), then POST copy (copied_at only).
  function handoffCopy(id) {
    const got = hoff.cache.get(id), h = got && got.h;
    if (!h || h.gone) return false;
    const typed = (draft.handoff || {})[id], text = h.state === 'draft' && typeof typed === 'string' ? typed : String(h.prompt || '');
    let p = null;
    try { p = navigator.clipboard && typeof navigator.clipboard.writeText === 'function' ? navigator.clipboard.writeText(text) : null; } catch (_) { p = null; }
    if (!p) { toast(HANDOFF_WORD.copyFailed); return false; }
    Promise.resolve(p).then(() => toast(HANDOFF_WORD.copied), () => toast(HANDOFF_WORD.copyFailed));
    api(`/api/handoffs/${id}/copy`, { method: 'POST', body: '{}' }).then(r => { if (r && r.handoff && r.handoff.id === id) handoffTake(r.handoff); }, () => {});
    return true;
  }
  // Stop a session that runs (or one Factotum lost track of): POST stop; what the machine said in the page's words.
  async function handoffStop(id) {
    let r;
    try { r = await api(`/api/handoffs/${id}/stop`, { method: 'POST', body: '{}' }); } catch (e) { handoffFailed(e, id); return false; }
    if (r && r.handoff && r.handoff.id === id) handoffTake(r.handoff);
    hoffMore.liveAt = -Infinity;
    toast(r && r.stopping ? HANDOFF_WORD.stopping : HANDOFF_WORD.stopNone);
    return true;
  }
  // A card's page for a hand-off (an opened task's line, Open after a send): off Review, the card's page with its hand-off known.
  function handoffOpen(cardId, hid) {
    if (!Number.isInteger(cardId) || cardId < 1) return;
    if (Number.isInteger(hid) && hid > 0) handoffKeepCard(cardId, hid);
    if (ui.tab === 'review') ui.tab = 'today';
    openCard(cardId);
  }
  // Every click the hand-off's controls take, wherever they are drawn (the stack, Today, a card's page, the sheet, Settings, an
  // opened task): the sheet's Send only from a pointer (a click with a count: never a key, never a script), its Cancel; Copy,
  // Send to…, Stop; Check now; a task's hand-off opened.
  function handoffClick(e) {
    const t = e && e.target; if (!t || typeof t.closest !== 'function') return;
    const s = t.closest('[data-ho-sheet]');
    if (s) {
      if (s.dataset.hoSheet !== 'send') { handoffSheetClose(); return; }
      const down = hoffMore.sheetDown; hoffMore.sheetDown = false;
      if (e.isTrusted !== false && e.detail >= 1 && down && performance.now() - hoffMore.sheetAt >= HOFF_SETTLE_MS) handoffSheetSend();
      return;
    }
    const pu = t.closest('[data-ho-pu]');
    if (pu) { handoffPickUpCopy(+pu.dataset.hoId, +pu.dataset.hoPu); return; }
    const b = t.closest('[data-ho-act]');
    if (b) {
      const id = +b.dataset.hoId, act = b.dataset.hoAct;
      if (!Number.isInteger(id) || id < 1) return;
      if (act === 'copy') handoffCopy(id); else if (act === 'send') handoffSend(id, String(b.dataset.sha || '')); else if (act === 'stop') handoffStop(id);
      else if (act === 'approve') { const down = hoffMore.apDown; hoffMore.apDown = false; if (e.isTrusted !== false && e.detail >= 1 && down) handoffApprove(id); }
      else if (act === 'refuse') { const at = hoffMore.apAt[id]; if (typeof at !== 'number' || performance.now() - at >= HOFF_SETTLE_MS) handoffRefuse(id); }
      return;
    }
    const c = t.closest('[data-ho-check]');
    if (c) { handoffCheck(String(c.dataset.hoCheck || '')); return; }
    const op = t.closest('[data-ho-open]');
    if (op) { if (e.preventDefault) e.preventDefault(); handoffOpen(+op.dataset.hoOpen, +op.dataset.hoId); return; }
    if (!handoffSettingsClick(t)) statsSettingsClick(t);      // Settings → Stats' Read now (stage 1s)
  }
  // What is typed in a prompt's box (draft.handoff, with the hash the typing began from) and a setting chosen (draft.hoSet;
  // the card drawn again, since the machine picked decides the choices).
  function handoffInput(e) {
    const t = e && e.target; if (!t || !t.dataset) return;
    if (t.dataset.hoText != null) {
      const id = +t.dataset.hoText; if (!Number.isInteger(id)) return;
      if (!draft.handoff) draft.handoff = {};
      if (!draft.hoBase) draft.hoBase = {};
      if (typeof draft.handoff[id] !== 'string') draft.hoBase[id] = String(t.dataset.sha || '');
      draft.handoff[id] = String(t.value == null ? '' : t.value);
      return;
    }
    if (t.dataset.hof != null) {
      const f = draft.hoFolder, k = t.dataset.hof;
      if (!f || !['path', 'default_branch', 'where', 'may', 'budget', 'hours', 'projects', 'only_here', 'allow', 'model', 'modelPick'].includes(k)) return;
      f[k] = t.type === 'checkbox' ? !!t.checked : String(t.value == null ? '' : t.value);
      if (k === 'modelPick') handoffRedraw();      // Another… shows the model's box
      return;
    }
    if (t.dataset.hoPklabel != null) { draft.hoPkLabel = String(t.value == null ? '' : t.value); return; }
    if (t.dataset.hoOn != null) { if (e.type === 'change') handoffMachineOn(String(t.dataset.hoOn), !!t.checked); return; }
    if (t.dataset.hoSet != null && e.type === 'change') {
      const id = +t.dataset.hoId, k = t.dataset.hoSet, v = String(t.value == null ? '' : t.value);
      if (!Number.isInteger(id) || !['machine', 'where', 'may', 'budget_usd', 'hours'].includes(k)) return;
      if (!draft.hoSet) draft.hoSet = {};
      const s = Object.assign({}, draft.hoSet[id]);
      s[k] = k === 'machine' || k === 'where' || k === 'may' ? v : k === 'budget_usd' && v === 'none' ? null : Number(v);
      draft.hoSet[id] = s;
      handoffRedraw();
    }
  }
  // A press anywhere but the sheet's Send dismisses the sheet (capture, before the press acts).
  function handoffDismiss(e) {
    handoffApproveDown(e);
    if (!hoff.sheet) return;
    const t = e && e.target;
    if (t && typeof t.closest === 'function' && t.closest('[data-ho-sheet="send"]')) { hoffMore.sheetDown = performance.now() - hoffMore.sheetAt >= HOFF_SETTLE_MS; return; }
    handoffSheetClose();
  }
  // Any key while the sheet is open dismisses it: a key never sends.
  function handoffKey() { handoffSheetClose(); }
  // Settings → Hand-off: the switch (handoff.enabled, saved alone by the page's saver) and the server's sentence when it cannot be
  // on; the machines the config file names, with their switches and the folders kept in Settings (machinesSettingsHtml); then
  // the passkeys (passkeysSettingsHtml, read once with GET /api/passkeys). The two parts are pure; this reads what they draw, and
  // on Settings' opening (hoffMore.setOpen, cleared by render when Settings is left) asks its machines for a fresh check after the draw.
  function handoffSettingsHtml(st, checks, w) {
    const e = (st && st.effective) || {}, ho = (st && st.handoff) || {}, cred = navigator.credentials;
    if (!hoffMore.setOpen) { hoffMore.setOpen = true; setTimeout(handoffSettingsOpened, 0); }      // 2026-11-26: drawn on Settings' opening, its machines checked afresh after the draw
    const make = !!(window.PublicKeyCredential && cred && typeof cred.create === 'function');
    return `<h3>${esc(w.settings)}</h3>`
      + `<div class="field"><label for="s-handoff.enabled">${esc(w.switchLabel)}<span class="sub">${esc(w.switchSub)}</span></label><div><label class="sw"><input type="checkbox" id="s-handoff.enabled" data-key="handoff.enabled" ${e['handoff.enabled'] === true ? 'checked' : ''}><span>On</span></label>${ho.enabled_problem ? `<div class="hint warn">${esc(ho.enabled_problem)}</div>` : ''}</div></div>`
      + machinesSettingsHtml({ machines: Array.isArray(ho.machines) ? ho.machines : [], orphans: Array.isArray(ho.orphans) ? ho.orphans : [], checks: checks || {}, form: draft.hoFolder || null, words: w, wheres: HANDOFF_WHERE, mays: HANDOFF_MAY, now: Date.now() })
      + passkeysSettingsHtml({ keys: passkeysOf(), label: draft.hoPkLabel || '', host: location.hostname, origin: location.origin, make, busy: hoffMore.pkBusy, line: hoffMore.pkLine, words: w });
  }
  // Check now: a fresh readiness check of one machine (POST, not a press, it sends nothing); what it found, or the server's
  // sentence, shown under the machine until the next check.
  async function handoffCheck(name) {
    if (!name || (hoff.checks[name] && hoff.checks[name].busy)) return;
    hoff.checks[name] = { busy: true }; hoffMore.checkAt[name] = performance.now();
    handoffRedraw();
    let r = null, err = '';
    try { r = await api('/api/handoff/machines/' + encodeURIComponent(name) + '/check', { method: 'POST', body: '{}' }); }
    catch (e) { if (e && e.message === 'signed out') { delete hoff.checks[name]; return; } err = String((e && (e.detail || (e.body && e.body.detail))) || HANDOFF_WORD.reach); }
    hoff.checks[name] = err ? { error: err } : { ready: r && r.ready ? r.ready : null, folders: r && r.folders ? r.folders : null };
    handoffRedraw();
    if (err) return;
    handoffMachinesGet();
    for (const [id, x] of hoff.cache) if (x.h && x.h.state === 'draft' && (x.h.machines || []).some(m => m && m.name === name) && !hoff.req.has(id)) handoffGet(id);      // 2026-11-26: the drafts on that machine read again, with its answer
  }
  // An opened task's hand-offs (from GET /api/tasks/{id}: {id, state, machine, card_id, sent_at, ended}), never on Review: each
  // its state, its machine, when it was sent, and its card's page when the card is still kept.
  function taskHandoffsHtml(d) {
    const list = d && Array.isArray(d.handoffs) ? d.handoffs.filter(x => x && Number.isInteger(x.id)) : [];
    if (!list.length || ui.tab === 'review') return '';
    const row = x => {
      const facts = [HANDOFF_STATE[x.state] || String(x.state || ''), x.machine ? String(x.machine) : '', x.sent_at ? monDay(x.sent_at) : ''].filter(Boolean).join(' · ');
      const open = Number.isInteger(x.card_id) ? ` <a href="/c/${esc(x.card_id)}" data-ho-open="${esc(x.card_id)}" data-ho-id="${esc(x.id)}">${esc(HANDOFF_WORD.open)}</a>` : '';
      return `<div class="horow"><span>${esc(facts)}</span>${open}</div>`;
    };
    return `<section class="dsec dhand"><h4>${esc(HANDOFF_WORD.list)}</h4>${list.map(row).join('')}</section>`;
  }
  // A card's page opened (openCard, on any tab or device, an address included): the hand-off its card holds read by the card's
  // id (GET /api/cards/{id}/handoff), taken in and written to ui.cardHo, which cardsSection reads; a 404 (not a prompt card,
  // or its hand-off gone) takes the card out of ui.cardHo. So ui.cardHo, this tab's memory, is a shortcut until the answer
  // and never wins over it. Reads only; a failed read leaves it as it was.
  async function handoffCardRead(cardId) {
    if (!Number.isInteger(cardId) || cardId < 1) return;
    let h = null, none = false;
    try { h = await api('/api/cards/' + cardId + '/handoff'); } catch (e) { none = !!(e && e.status === 404); }
    if (h && Number.isInteger(h.id) && h.id > 0 && h.card_id === cardId) { handoffTake(h); handoffRedraw(); handoffCheckDraft(h); return; }
    if (!none || !ui.cardHo || ui.cardHo[cardId] === undefined) return;
    delete ui.cardHo[cardId];
    try { sessionStorage.setItem('factotum.cardHo', JSON.stringify(ui.cardHo)); } catch (_) {}
    handoffRedraw();
  }
  // The hand-offs live or lost track of (with or without a task), read for Today when never read or read HOFF_LIVE_MS ago
  // (sooner after a send or a stop): reads only. Null until the first answer.
  function handoffLiveOf() {
    if (!hoffMore.liveReq && performance.now() - hoffMore.liveAt >= HOFF_LIVE_MS) handoffLiveGet();
    return hoffMore.live;
  }
  async function handoffLiveGet() {
    const req = {}; hoffMore.liveReq = req;
    let r = null;
    try { r = await api('/api/handoff/live'); } catch (_) { r = null; }
    if (hoffMore.liveReq !== req) return;
    hoffMore.liveReq = null; hoffMore.liveAt = performance.now();
    const list = r && Array.isArray(r.handoffs) ? r.handoffs.filter(x => x && Number.isInteger(x.id)) : hoffMore.live;
    if (JSON.stringify(list) === JSON.stringify(hoffMore.live)) return;
    hoffMore.live = list; handoffRedraw();
  }
  // Today's list of them, pure: nothing when there is none; each its title (the model's words) in “…”, its state, machine and
  // task, and Open (its card's page, where Stop and the report are). Every string drawn as text.
  function handoffLiveHtml(list, w) {
    const xs = Array.isArray(list) ? list.filter(x => x && Number.isInteger(x.id)) : [];
    if (!xs.length) return '';
    const row = x => {
      const facts = [HANDOFF_STATE[x.state] || String(x.state || ''), x.machine ? String(x.machine) : '', x.task && Number.isInteger(x.task.id) ? 'Task-' + x.task.id + ' ' + String(x.task.name || '') : ''].filter(Boolean).join(' · ');
      const open = Number.isInteger(x.card_id) ? ` <a href="/c/${esc(x.card_id)}" data-ho-open="${esc(x.card_id)}" data-ho-id="${esc(x.id)}">${esc(w.open)}</a>` : '';
      return `<div class="horow" data-ho-live="${esc(x.id)}">${x.title ? `<span data-others="title">“${esc(x.title)}”</span> · ` : ''}<span class="acfacts">${esc(facts)}</span>${open}</div>`;
    };
    return `<section class="group holive"><h3>${esc(w.live.replace('{n}', () => String(xs.length)))}</h3>${xs.map(row).join('')}</section>`;
  }
  // ---------- the fix round after the first real hand-offs (2026-11-26): readiness with its age, background checks, Pick it up ----------
  // Every function below lives outside the voice controller and reads none of it; every value a machine or a session gave is
  // drawn through esc, never as a link, and nothing in it is run by Factotum.
  // How long ago a readiness was checked, in words, pure: "just now", "3 min ago", "1 hour ago", "4 days ago"; '' when unknown.
  function handoffAgo(iso, now, w) {
    const t = Date.parse(String(iso || ''));
    if (!Number.isFinite(t)) return '';
    const s = Math.max(0, (now - t) / 1000);
    if (s < 60) return w.agoNow;
    if (s < 3600) return w.agoMin.replace('{n}', () => String(Math.floor(s / 60)));
    if (s < 172800) { const n = Math.floor(s / 3600); return n === 1 ? w.agoHour : w.agoHours.replace('{n}', () => String(n)); }
    return w.agoDays.replace('{n}', () => String(Math.floor(s / 86400)));
  }
  // A machine's last readiness as words, pure: "ready · checked 3 min ago", or its not-ready sentence with its age; "not
  // checked yet" only when this service never asked that machine (no answer kept).
  function handoffReadyWords(r, now, w) {
    if (!r || typeof r !== 'object') return w.notChecked;
    const ago = handoffAgo(r.checked_at, now, w), head = r.ok ? w.ready : String(r.why || w.cannot);
    return ago ? head + ' · ' + w.checkedAgo.replace('{ago}', () => ago) : head;
  }
  // A machine asked for a fresh check in the background (Settings → Hand-off opened, a draft card's own page opened): the
  // Check now route, one at a time per machine and at most once every HOFF_CHECK_MS per machine from this page. True when asked.
  function handoffAutoCheck(name) {
    if (!name || (hoff.checks[name] && hoff.checks[name].busy)) return false;
    const at = hoffMore.checkAt[name];
    if (typeof at === 'number' && performance.now() - at < HOFF_CHECK_MS) return false;
    handoffCheck(name);
    return true;
  }
  // A draft's machines that can take it asked for a fresh check (its card's own page opened), so its pickers offer what each
  // machine allows now and its machines say how long ago they were checked.
  function handoffCheckDraft(h) {
    if (!h || h.state !== 'draft' || h.enabled === false) return;
    (Array.isArray(h.machines) ? h.machines : []).forEach(m => { if (m && m.usable && !m.problem && typeof m.name === 'string') handoffAutoCheck(m.name); });
  }
  // Settings → Hand-off opened: each machine that is on and can be reached asked for a fresh check in the background.
  function handoffSettingsOpened() {
    const st = settings || {}, e = st.effective || {}, ms = st.handoff && Array.isArray(st.handoff.machines) ? st.handoff.machines : [];
    if (e['handoff.enabled'] !== true) return;
    ms.forEach(m => { if (m && !m.off && !m.problem && m.route !== 'copy' && typeof m.name === 'string') handoffAutoCheck(m.name); });
  }
  // Whether a value can go in a line he copies into a shell as it is, pure: letters, digits and / . _ @ + - only, not
  // starting with a dash. Anything else is shown, and its line is offered without Copy (typed by hand).
  function handoffShellSafe(v) { return typeof v === 'string' && v !== '' && /^[A-Za-z0-9/._@+-]+$/.test(v) && v[0] !== '-'; }
  // "Pick it up" on a card that was sent, pure: from the hand-off's own public fields only (machine, path, worktree, branch,
  // default_branch, claude_session_id, settings.where), the branch and the folder the session ran in (the worktree for a
  // worktree run, the folder's path otherwise), the line that continues the session there, the line that opens that folder in
  // VS Code, and for a worktree or branch run that ended the lines that show and land the work. Each {label, text, note, safe}.
  function handoffPickUpLines(h, w) {
    const st = h && h.state;
    if (!['starting', 'running', 'stalled', 'finished', 'failed', 'stopped', 'lost'].includes(st) || (st === 'failed' && h.error === 'not_started')) return [];
    const str = v => typeof v === 'string' && v !== '' ? v : null;
    const where = (h.settings || {}).where, path = str(h.path), wt = str(h.worktree), branch = str(h.branch), sid = str(h.claude_session_id), db = str(h.default_branch);
    const folder = where === 'worktree' ? (wt && wt[0] === '/' ? wt : wt && path ? path.replace(/\/+$/, '') + '/' + wt : null) : path;
    const out = [];
    if (branch) out.push({ label: w.puBranch, text: branch, vals: [branch] });
    if (folder) out.push({ label: w.puFolder, text: folder, vals: [folder] });
    if (sid) out.push({ label: w.resume, text: (folder ? 'cd ' + folder + ' && ' : '') + 'claude --resume ' + sid, vals: folder ? [folder, sid] : [sid] });
    if (folder) out.push({ label: w.puCode, text: 'code ' + folder, vals: [folder], note: where === 'worktree' ? w.puCodeNote : '' });
    if (['finished', 'failed', 'stopped', 'lost'].includes(st) && (where === 'worktree' || where === 'branch') && path && branch && db) {
      out.push({ label: w.puLog, text: 'git -C ' + path + ' log --oneline ' + db + '..' + branch, vals: [path, db, branch] });
      out.push({ label: w.puMerge.replace('{branch}', () => db), text: 'git -C ' + path + ' merge ' + branch, vals: [path, branch] });
    }
    return out.map(x => ({ label: x.label, text: x.text, note: x.note || '', safe: x.vals.every(handoffShellSafe) }));
  }
  // The block, pure: "Pick it up on {machine}", each line as text (esc, never a link) with Copy, or without Copy and a line
  // to type it by hand when a value holds a character a shell reads specially. Nothing when the card was not sent.
  function handoffPickUpHtml(h, w) {
    const lines = handoffPickUpLines(h, w);
    if (!lines.length) return '';
    const row = (x, i) => `<div class="hopu"><span class="holbl">${esc(x.label)}</span> <code class="hoexact">${esc(x.text)}</code>`
      + (x.safe ? ` <button class="btn small" data-ho-pu="${esc(i)}" data-ho-id="${esc(h.id)}">${esc(w.copy)}</button>` : `<div class="acfacts hint warn">${esc(w.puByHand)}</div>`)
      + (x.note ? `<div class="acfacts hint">${esc(x.note)}</div>` : '') + '</div>';
    return `<div class="hopickup" data-others="ran"><div class="holbl hohead">${esc(w.pickUp.replace('{machine}', () => String(h.machine || '')))}</div>${lines.map(row).join('')}</div>`;
  }
  // A Pick it up line's Copy: the line worked out again from the hand-off held (never read from the page), written to the
  // clipboard first thing in the tap; a line holding an unsafe value is never copied.
  function handoffPickUpCopy(id, i) {
    const got = hoff.cache.get(id), h = got && got.h, x = h ? handoffPickUpLines(h, HANDOFF_WORD)[i] : null;
    if (!x || !x.safe) return false;
    let p = null;
    try { p = navigator.clipboard && typeof navigator.clipboard.writeText === 'function' ? navigator.clipboard.writeText(x.text) : null; } catch (_) { p = null; }
    if (!p) { toast(HANDOFF_WORD.copyFailed); return false; }
    Promise.resolve(p).then(() => toast(HANDOFF_WORD.copied), () => toast(HANDOFF_WORD.copyFailed));
    return true;
  }
  // ---------- hand-off approval (2026-11-25): Approve and Refuse on a prompt card, the passkeys, Settings' machines and folders ----------
  // Every function below lives outside the voice controller, names nothing of it and reads no part of it. Everything a machine
  // or a stranger wrote (a path, a remote, an allow entry, the prompt, a label) is drawn through esc, never as a link or HTML.
  // The page never makes an approval: it asks this device's passkey (Face ID) and hands the browser's answer on; the MACHINE
  // verifies it against a key in its own file. navigator.credentials.get and .create are the first call of their taps.
  // Bytes (an ArrayBuffer or a typed array) as base64url text with no padding, as the routes take them.
  function b64u(bytes) {
    const a = ArrayBuffer.isView(bytes) ? new Uint8Array(bytes.buffer, bytes.byteOffset, bytes.byteLength) : new Uint8Array(bytes || 0);
    let s = '';
    for (let i = 0; i < a.length; i++) s += String.fromCharCode(a[i]);
    return btoa(s).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  }
  // base64url (or base64) text as bytes; text that is not that is null.
  function unb64u(s) {
    if (typeof s !== 'string' || !/^[A-Za-z0-9_\-+/]*={0,2}$/.test(s)) return null;
    const t = s.replace(/=+$/, '').replace(/-/g, '+').replace(/_/g, '/');
    if (t.length % 4 === 1) return null;
    try { return Uint8Array.from(atob(t + '==='.slice((t.length + 3) % 4)), c => c.charCodeAt(0)); } catch (_) { return null; }
  }
  // Why Approve cannot be offered for an awaiting hand-off here, as the line to draw, or null, pure (o: {words, host, canAsk,
  // now}): the machine has not answered yet; the time to approve has passed; the machine holds another prompt than this card;
  // the machine expects another address than this page's (Ruling 4: a sentence, never a failed Face ID); this browser cannot
  // ask a passkey, or no passkey both Factotum and that machine know.
  function handoffApprovalWhy(h, o) {
    const a = h && h.approval, w = o.words;
    if (!a || typeof a !== 'object') return w.asking;
    const exp = Date.parse(String(a.expires_at || ''));
    if (Number.isFinite(exp) && o.now > exp + 5000) return w.lapsedHere;
    const sm = a.summary && typeof a.summary === 'object' ? a.summary : {};
    if (!handoffSummaryWhole(sm) || typeof h.prompt_sha256 !== 'string') return w.incomplete;
    if (sm.prompt_sha256 !== h.prompt_sha256) return w.otherPrompt;
    if (a.rp_id && a.rp_id !== o.host) return w.otherAddress;
    if (!o.canAsk || !Array.isArray(a.ids) || !a.ids.some(x => unb64u(x))) return w.noIdHere;
    return null;
  }
  // Whether the machine's summary holds everything Approve signs for, pure: the path, the remote, the default branch, where and
  // may of their sets, the hours a number and the prompt's hash; anything missing or of another type offers Refuse only.
  function handoffSummaryWhole(sm) {
    const str = v => typeof v === 'string' && v !== '';
    return !!sm && str(sm.path) && str(sm.remote_url) && str(sm.default_branch) && ['worktree', 'branch', 'main'].includes(sm.where)
      && ['plan', 'edits', 'act'].includes(sm.may) && typeof sm.hours === 'number' && Number.isFinite(sm.hours) && str(sm.prompt_sha256);
  }
  // The approval on an awaiting prompt card, pure (o: {full, words, wheres, mays, host, canAsk, now, line, busy, until}). On a
  // compact card one line and Open (Approve is only on the card's own page). On the card's page what the MACHINE says it would
  // run (the machine, the real path, the remote and its earlier one when it changed, the default branch, where, may, the cap,
  // the hours, the command allow list when it may act, the model), the whole prompt in a scrolling box, then Approve and
  // Refuse; Refuse alone with the line that says why when Approve cannot be offered here.
  function handoffApprovalHtml(h, o) {
    const w = o.words, a = h.approval && typeof h.approval === 'object' ? h.approval : null, id = esc(h.id);
    if (!o.full) {
      const open = Number.isInteger(h.card_id) ? ` <a href="/c/${esc(h.card_id)}" data-ho-open="${esc(h.card_id)}" data-ho-id="${id}">${esc(w.open)}</a>` : '';
      return `<div class="acfacts hoapnote">${esc(w.openToApprove)}${open}</div>`;
    }
    const sm = a && a.summary && typeof a.summary === 'object' ? a.summary : {}, why = handoffApprovalWhy(h, o);
    let rows = '';
    if (a) {
      const cap = sm.budget == null ? w.uncapped : '$' + Number(sm.budget).toFixed(2);
      const facts = [[w.machine, h.machine], [w.apPath, sm.path], [w.apRemote, sm.remote_url], [w.apBranch, sm.default_branch], [w.where, o.wheres[sm.where] || sm.where],
        [w.may, o.mays[sm.may] || sm.may], [w.budget, cap], [w.time, sm.hours == null ? '' : String(sm.hours) + ' ' + w.hours], [w.apModel, sm.model || w.modelDefault]];
      const exact = new Set([w.apPath, w.apRemote]);
      rows = facts.filter(f => f[1] != null && f[1] !== '').map(f => `<div class="hofact"><span class="holbl">${esc(f[0])}</span> <span class="hoval${exact.has(f[0]) ? ' hoexact' : ''}">${esc(f[1])}</span></div>`).join('');
      if (sm.remote_was) rows += `<div class="acfacts hint warn hoexact">${esc(w.remoteWas.replace('{was}', () => String(sm.remote_was)))}</div>`;
      if (sm.may === 'act') {
        const list = (Array.isArray(sm.allow) ? sm.allow : []).map(x => `<li><code class="hoexact">${esc(x)}</code></li>`).join('');
        rows += `<div class="hofact"><span class="holbl">${esc(w.apAllow)}</span><ul class="hoallow">${list || `<li>${esc(w.allowNone)}</li>`}</ul></div>`;
      }
      if (typeof h.mark === 'string' && h.mark) rows += `<div class="acfacts hint homark">${esc(w.marked.replace('{mark}', () => h.mark))}</div>`;
      rows += `<div class="holbl">${esc(w.apPrompt)}</div><pre class="hoprompt" data-others="prompt">${esc(h.prompt)}</pre>`;
    }
    const btn = (act, label, cls, extra) => `<button class="btn${cls}" data-ho-act="${act}" data-ho-id="${id}" data-press${extra}>${esc(label)}</button>`;
    const btns = (why ? '' : btn('approve', o.busy ? w.approving : w.approve, ' primary', o.busy ? ' disabled aria-busy="true"' : '')) + btn('refuse', w.refuse, '', o.busy ? ' disabled' : '');
    const line = why || o.line || (o.until || '');
    return `<div class="hoapprove" data-others="approval">${a ? `<div class="hohead">${esc(w.approveHead)}</div>` : ''}${rows}`
      + `${line ? `<div class="acfacts hoapline${why ? ' warn' : ''}" role="status">${esc(line)}</div>` : ''}<div class="acbtns">${btns}</div></div>`;
  }
  // What the approval block of an awaiting hand-off is drawn with here (this page's host, whether it can ask a passkey, the line a
  // cancelled prompt left, the approval on its way, when it lapses); on the card's page, the time the block was first drawn for
  // its challenge, which the settle rule of Approve and Refuse counts from.
  function handoffApprovalOf(h, full) {
    const a = h.approval && typeof h.approval === 'object' ? h.approval : null, ch = a ? String(a.challenge || '') : '';
    if (full && hoffMore.apSeen[h.id] !== ch) { hoffMore.apSeen[h.id] = ch; hoffMore.apAt[h.id] = performance.now(); }
    const exp = a ? new Date(String(a.expires_at || '')) : null;
    const until = exp && Number.isFinite(exp.getTime()) ? HANDOFF_WORD.until.replace('{time}', () => exp.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })) : '';
    const cred = navigator.credentials;
    return { full: !!full, words: HANDOFF_WORD, wheres: HANDOFF_WHERE, mays: HANDOFF_MAY, host: location.hostname, now: Date.now(), until,
      canAsk: !!(window.PublicKeyCredential && cred && typeof cred.get === 'function'), line: hoffMore.apLine[h.id] || '', busy: hoffMore.approving === h.id };
  }
  // A pointerdown (capture, before the press acts): whether it landed on an Approve drawn at least HOFF_SETTLE_MS ago, so the tap
  // that pressed the sheet's Send can never also press Approve drawn under the same finger.
  function handoffApproveDown(e) {
    const t = e && e.target, b = t && typeof t.closest === 'function' ? t.closest('[data-ho-act]') : null;
    const at = b && b.dataset && b.dataset.hoAct === 'approve' ? hoffMore.apAt[b.dataset.hoId] : undefined;
    hoffMore.apDown = typeof at === 'number' && performance.now() - at >= HOFF_SETTLE_MS;
  }
  // Approve, tapped (a pointer's click: handoffClick): navigator.credentials.get FIRST, from the approval already in memory (the
  // challenge, this page's host as the relying party, the ids both sides know, user verification required), then POST approve
  // with the browser's answer. A cancelled or failed passkey prompt is never a failed hand-off: one quiet line, Approve again.
  function handoffApprove(hid) {
    const got = hoff.cache.get(hid), h = got && got.h, cred = navigator.credentials;
    if (!h || h.state !== 'awaiting' || !h.approval || hoffMore.approving !== null) return false;
    const canAsk = !!(window.PublicKeyCredential && cred && typeof cred.get === 'function');
    if (handoffApprovalWhy(h, { words: HANDOFF_WORD, host: location.hostname, canAsk, now: Date.now() }) !== null) return false;
    const challenge = unb64u(h.approval.challenge), ids = h.approval.ids.map(unb64u).filter(Boolean);
    if (!challenge || !ids.length) return false;
    let p;
    try { p = cred.get({ publicKey: { challenge, rpId: location.hostname, allowCredentials: ids.map(id => ({ type: 'public-key', id })), userVerification: 'required', timeout: 120000 } }); }
    catch (e) { p = Promise.reject(e); }
    hoffMore.approving = hid; delete hoffMore.apLine[hid]; handoffRedraw();
    return Promise.resolve(p).then(c => handoffApprovePost(hid, c), e => handoffPasskeyFailed(hid, e))
      .then(ok => { if (hoffMore.approving === hid) { hoffMore.approving = null; handoffRedraw(); } return ok; });
  }
  // The browser's answer passed on (POST approve {id, authenticator_data, client_data_json, signature}, each base64url): the
  // machine alone decides. Running, a draft again, failed or starting: the server's words; still waiting (the machine did not
  // take the signature): a line on the card and Approve again; a refusal says the server's words and reads the card again.
  async function handoffApprovePost(hid, c) {
    const w = HANDOFF_WORD, r0 = c && c.response;
    if (!r0 || !c.rawId || !r0.authenticatorData || !r0.clientDataJSON || !r0.signature) { hoffMore.apLine[hid] = w.noKeyHere; return false; }
    const got = hoff.cache.get(hid), rid = got && got.h ? got.h.request_id : null;
    const body = { request_id: rid, id: b64u(c.rawId), authenticator_data: b64u(r0.authenticatorData), client_data_json: b64u(r0.clientDataJSON), signature: b64u(r0.signature) };
    let r;
    try { r = await api(`/api/handoffs/${hid}/approve`, { method: 'POST', body: JSON.stringify(body) }); }
    catch (e) { hoffMore.approving = null; handoffFailed(e, hid); return false; }
    const ho = r && r.handoff && r.handoff.id === hid ? r.handoff : null;
    hoffMore.approving = null; hoffMore.liveAt = -Infinity;
    if (ho) handoffTake(ho);
    if (r && r.state === 'awaiting') { hoffMore.apLine[hid] = w.notAccepted; handoffRedraw(); return false; }
    const said = ho && Array.isArray(ho.said) ? ho.said.map(String) : [];
    toast(said.length ? (ho.state === 'draft' ? said[said.length - 1] : said[0]) : String(HANDOFF_STATE[r && r.state] || ''));      // a draft's reason is its last sentence
    cardsReload();
    return true;
  }
  // A passkey prompt that did not give an answer: cancelled (NotAllowedError, AbortError) or no key here (anything else).
  function handoffPasskeyFailed(hid, e) {
    const n = e && e.name;
    hoffMore.apLine[hid] = n === 'NotAllowedError' || n === 'AbortError' ? HANDOFF_WORD.faceCancelled : HANDOFF_WORD.noKeyHere;
    hoffMore.approving = null; handoffRedraw();
    return false;
  }
  // Refuse: POST refuse (the machine drops the request); the card is a draft again, "Not approved. Nothing ran.".
  async function handoffRefuse(hid) {
    if (hoffMore.approving !== null) return false;
    let r;
    try { r = await api(`/api/handoffs/${hid}/refuse`, { method: 'POST', body: '{}' }); } catch (e) { handoffFailed(e, hid); return false; }
    const ho = r && r.handoff && r.handoff.id === hid ? r.handoff : null;
    delete hoffMore.apLine[hid]; hoffMore.liveAt = -Infinity;
    if (ho) handoffTake(ho);
    toast(HANDOFF_WORD.notApproved);
    return true;
  }
  // The stored passkeys for Settings (GET /api/passkeys), null until read; a failed read is tried again after half a minute.
  function passkeysOf() {
    if (hoffMore.pk === null && !hoffMore.pkReq && performance.now() - hoffMore.pkAt >= 30000) passkeysGet();
    return hoffMore.pk;
  }
  async function passkeysGet() {
    const req = {}; hoffMore.pkReq = req;
    let r = null;
    try { r = await api('/api/passkeys'); } catch (_) { r = null; }
    if (hoffMore.pkReq !== req) return;
    hoffMore.pkReq = null;
    if (r && Array.isArray(r.passkeys)) hoffMore.pk = r.passkeys.filter(k => k && typeof k === 'object' && typeof k.credential_id === 'string');
    else hoffMore.pkAt = performance.now();
    handoffRedraw();
  }
  // Add this device: navigator.credentials.create FIRST in the tap (ES256 only, user verification required, no attestation, this
  // page's host as the relying party, a random user id, every stored id excluded), then POST the credential id, the public key
  // the browser hands over and the label. Nothing is asked without a name or before the stored ids are read.
  function passkeyAdd(label) {
    const w = HANDOFF_WORD, keys = hoffMore.pk, cred = navigator.credentials;
    if (!Array.isArray(keys) || hoffMore.pkBusy) return false;
    if (!(window.PublicKeyCredential && cred && typeof cred.create === 'function')) { hoffMore.pkLine = w.pkCannot; handoffRedraw(); return false; }
    const name = String(label == null ? '' : label).trim();
    if (!name || name.length > 40) { hoffMore.pkLine = w.pkName; handoffRedraw(); return false; }
    const user = new Uint8Array(16), challenge = new Uint8Array(32);
    crypto.getRandomValues(user); crypto.getRandomValues(challenge);
    let p;
    try {
      p = cred.create({ publicKey: { rp: { id: location.hostname, name: 'Factotum' }, user: { id: user, name, displayName: name }, challenge,
        pubKeyCredParams: [{ type: 'public-key', alg: -7 }], authenticatorSelection: { userVerification: 'required', residentKey: 'preferred' }, attestation: 'none',
        excludeCredentials: keys.map(k => unb64u(k.credential_id)).filter(Boolean).map(id => ({ type: 'public-key', id })), timeout: 120000 } });
    } catch (e) { p = Promise.reject(e); }
    hoffMore.pkBusy = true; hoffMore.pkLine = ''; handoffRedraw();
    return Promise.resolve(p).then(c => passkeyPost(c, name), passkeyFailed).then(ok => { hoffMore.pkBusy = false; handoffRedraw(); return ok; });
  }
  // The new passkey stored (POST /api/passkeys {credential_id, spki, label}); a browser that hands over no public key says so.
  async function passkeyPost(c, name) {
    const w = HANDOFF_WORD, r0 = c && c.response;
    let spki = null;
    try { spki = r0 && typeof r0.getPublicKey === 'function' ? r0.getPublicKey() : null; } catch (_) { spki = null; }
    if (!c || !c.rawId || !spki) { hoffMore.pkLine = w.pkCannot; return false; }
    let r;
    try { r = await api('/api/passkeys', { method: 'POST', body: JSON.stringify({ credential_id: b64u(c.rawId), spki: b64u(spki), label: name }) }); }
    catch (e) { if (e && e.message === 'signed out') return false; hoffMore.pkLine = String((e && (e.detail || (e.body && e.body.detail))) || w.reach); return false; }
    const k = r && r.passkey;
    if (k && typeof k === 'object' && Array.isArray(hoffMore.pk)) hoffMore.pk = hoffMore.pk.concat([k]);
    draft.hoPkLabel = ''; hoffMore.pkLine = w.pkAdded;
    return true;
  }
  // A passkey that was not made: cancelled, one this device holds already, or a browser that cannot make one here.
  function passkeyFailed(e) {
    const n = e && e.name, w = HANDOFF_WORD;
    hoffMore.pkLine = n === 'NotAllowedError' || n === 'AbortError' ? w.faceCancelled : n === 'InvalidStateError' ? w.pkStored : w.pkCannot;
    return false;
  }
  // Remove a stored passkey (asked first): a machine's own file still trusts it until he removes it there.
  async function passkeyRemove(pid) {
    const w = HANDOFF_WORD;
    if (!Number.isInteger(pid) || !confirm(w.pkRemoveAsk)) return false;
    try { await api('/api/passkeys/' + pid, { method: 'DELETE' }); }
    catch (e) { if (e && e.message === 'signed out') return false; if (!(e && e.status === 404)) { hoffMore.pkLine = String((e && (e.detail || (e.body && e.body.detail))) || w.reach); handoffRedraw(); return false; } }
    if (Array.isArray(hoffMore.pk)) hoffMore.pk = hoffMore.pk.filter(k => k.id !== pid);
    hoffMore.pkLine = w.pkRemoved; handoffRedraw();
    return true;
  }
  // The `approve` block for a machine's file: this page's host as rp_id, its origin, every stored key (its id, its public point,
  // its label), the default wait. Text to paste, never anything the page runs.
  function passkeyBlockText(keys, host = location.hostname, origin = location.origin) {
    const ks = (Array.isArray(keys) ? keys : []).map(k => ({ id: String(k.credential_id), public: String(k.public), label: String(k.label) }));
    return '"approve": ' + JSON.stringify({ rp_id: host, origins: [origin], keys: ks, wait_s: 600 }, null, 2);
  }
  // Copy the block: written to the clipboard first thing in the tap.
  function passkeyCopy() {
    let p = null;
    try { p = navigator.clipboard && typeof navigator.clipboard.writeText === 'function' ? navigator.clipboard.writeText(passkeyBlockText(hoffMore.pk)) : null; } catch (_) { p = null; }
    if (!p) { toast(HANDOFF_WORD.copyFailed); return false; }
    Promise.resolve(p).then(() => toast(HANDOFF_WORD.copied), () => toast(HANDOFF_WORD.copyFailed));
    return true;
  }
  // Settings → Passkeys, pure (d: {keys (null while read), label, host, origin, make (this browser can make one), busy, line,
  // words}): each stored key with Remove, the name box and Add this device (inert until the stored ids are read, while one is
  // made, or where this browser cannot make one), and the block for each machine's file with Copy.
  function passkeysSettingsHtml(d) {
    const w = d.words, keys = Array.isArray(d.keys) ? d.keys : null;
    const list = keys === null ? `<p class="hint">${esc(w.pkLoading)}</p>` : keys.length
      ? `<ul class="hokeys">${keys.map(k => `<li><b>${esc(k.label)}</b> <span class="hint">${esc(String(k.added_at || '').slice(0, 10))}</span> <button class="btn small" data-ho-pkdel="${esc(k.id)}">${esc(w.remove)}</button></li>`).join('')}</ul>`
      : `<p class="hint">${esc(w.pkNone)}</p>`;
    const off = keys === null || !d.make || d.busy;
    const add = `<div class="hopkadd"><label class="hoctl"><span class="holbl">${esc(w.pkLabel)}</span><input type="text" id="pk-label" data-ho-pklabel maxlength="40" value="${esc(d.label)}" autocomplete="off"></label>`
      + ` <button class="btn small primary" data-ho-pkadd${off ? ' disabled' : ''}>${esc(d.busy ? w.pkAdding : w.pkAdd)}</button></div>`;
    const line = d.make ? d.line : w.pkCannot;
    const block = keys && keys.length ? `<div class="holbl">${esc(w.pkBlock)}</div><pre class="hoblock">${esc(passkeyBlockText(keys, d.host, d.origin))}</pre><button class="btn small" data-ho-pkcopy>${esc(w.copy)}</button>` : '';
    return `<h4 class="setsub">${esc(w.passkeys)}</h4><p class="hint">${esc(w.pkSub)}</p>${list}${add}${line ? `<p class="hint hopkline" role="status">${esc(line)}</p>` : ''}${block}`;
  }
  // Settings → Hand-off's machines, pure (d: {machines, checks, form, words, wheres, mays}): each machine its route, its switch
  // (handoff.machines_off through its own route, never a Settings key), its state as last checked (or as Check now found it),
  // the limits and the passkeys its own file names, the old file's line, its folders (each its path, repository, default branch
  // and the card's defaults, its readiness from Check now, Edit and Remove), Add a folder and Check now.
  function machinesSettingsHtml(d) {
    const w = d.words, ms = Array.isArray(d.machines) ? d.machines : [], checks = d.checks || {}, form = d.form;
    const one = m => {
      const name = String(m.name), c = checks[name], r = c && c.ready ? c.ready : m.ready, fr = c && c.folders && typeof c.folders === 'object' ? c.folders : {};
      const kept = m.folders_ready && typeof m.folders_ready === 'object' ? m.folders_ready : {}, now = typeof d.now === 'number' ? d.now : 0;
      const state = c && c.error ? c.error : m.problem ? m.problem : m.off ? w.isOff : handoffReadyWords(r, now, w);
      const good = !(c && c.error) && !m.problem && !m.off && r && r.ok, L = m.limits && typeof m.limits === 'object' ? m.limits : null;
      const lines = [`<div class="hint${good ? '' : ' warn'}">${esc(state)}${r && r.warn ? ' · ' + esc(r.warn) : ''}</div>`];
      if (L) {
        const money = '$' + Number(L.max_budget_usd || 0).toFixed(2), cap = (L.uncapped ? w.capOrNone : w.capTop).replace('{n}', () => money);
        lines.push(`<div class="hint">${esc(w.mostLine.replace('{may}', () => d.mays[L.most] || String(L.most)).replace('{where}', () => (Array.isArray(L.where) ? L.where : []).map(x => d.wheres[x] || String(x)).join(', '))
          .replace('{cap}', () => cap).replace('{hours}', () => String(L.max_hours)))}</div>`);
      }
      if (m.ready) {
        const labels = (Array.isArray(m.approvers) ? m.approvers : []).map(a => String((a && (a.label || a.id)) || '')).filter(Boolean);
        lines.push(`<div class="hint">${esc(labels.length ? w.accepts.replace('{labels}', () => labels.join(', ')) : w.acceptsNone)}</div>`);
      }
      if (m.file_folders) lines.push(`<div class="hint warn">${esc(m.file_folders)}</div>`);
      const folders = (Array.isArray(m.folders) ? m.folders : []).filter(f => f && typeof f === 'object' && typeof f.key === 'string');
      const fl = folders.map(f => {
        const facts = [f.repo, f.default_branch, d.wheres[f.where] || f.where, d.mays[f.may] || f.may, f.budget_usd == null ? w.uncapped : '$' + Number(f.budget_usd).toFixed(2), String(f.hours) + ' ' + w.hours,
          f.model ? w.modelIs.replace('{model}', () => String(f.model)) : w.modelDefault].filter(x => x != null && x !== '').join(' · ');
        const ck = fr[f.key] ? Object.assign({ checked_at: r && r.checked_at }, fr[f.key]) : kept[f.key];
        const ready = ck ? `<div class="hint${ck.ok ? '' : ' warn'}">${esc(handoffReadyWords(ck, now, w))}</div>` : '';
        const editing = form && form.machine === name && form.key === f.key;
        return `<li class="hofolder"><div><b>${esc(f.key)}</b> <span class="code">${esc(f.path)}</span></div><div class="hint">${esc(facts)}</div>${ready}`
          + (editing ? folderFormHtml(form, m, d) : `<div class="acbtns"><button class="btn small" data-ho-fedit data-ho-m="${esc(name)}" data-ho-k="${esc(f.key)}">${esc(w.edit)}</button> <button class="btn small" data-ho-fdel data-ho-m="${esc(name)}" data-ho-k="${esc(f.key)}">${esc(w.remove)}</button></div>`) + '</li>';
      }).join('');
      const adding = form && form.machine === name && !form.key;
      return `<div class="horow" data-ho-machine="${esc(name)}"><div class="srchead"><b>${esc(name)}</b> <span class="code">${esc(m.route)}</span>`
        + ` <label class="sw"><input type="checkbox" data-ho-on="${esc(name)}" ${m.off ? '' : 'checked'}><span>${esc(w.on)}</span></label></div>${lines.join('')}`
        + (fl ? `<ul class="hofolders">${fl}</ul>` : `<p class="hint">${esc(w.noFolders)}</p>`)
        + (adding ? folderFormHtml(form, m, d) : '') + `<div class="acbtns">${adding ? '' : `<button class="btn small" data-ho-fadd="${esc(name)}">${esc(w.addFolder)}</button> `}`
        + `<button class="btn small" data-ho-check="${esc(name)}">${esc(c && c.busy ? w.checking : w.check)}</button></div></div>`;
    };
    const os = (Array.isArray(d.orphans) ? d.orphans : []).filter(f => f && typeof f === 'object' && typeof f.key === 'string' && typeof f.machine === 'string');
    const orphans = os.length ? `<div class="horow hoorphans"><div class="lbl">${esc(w.orphansHead)}</div><ul class="hofolders">${os.map(f => `<li class="hofolder"><div><b>${esc(f.key)}</b> <span class="code">${esc(f.machine)}</span> <span class="code hoexact">${esc(f.path)}</span></div>`
      + `<div class="acbtns"><button class="btn small" data-ho-fdel data-ho-m="${esc(f.machine)}" data-ho-k="${esc(f.key)}">${esc(w.remove)}</button></div></li>`).join('')}</ul></div>` : '';
    return `<h4 class="setsub">${esc(w.machinesHead)}</h4><div class="sources homachines">${ms.length ? ms.map(one).join('') : `<p class="hint">${esc(w.noMachines)}</p>`}${orphans}</div>`;
  }
  // The form of one folder, pure: to add one, its path on that machine with Check (what the machine read shown: the repository,
  // the default branch, clean or not, the remote as text) and Add once the check of that very path succeeded; to change one, its
  // default branch (never its path, repository, machine or key: Ruling 10). Then the card's defaults (where and may within the
  // machine's limits, the cap, the hours, the projects, only on this machine) and under More the command allow list, one a line,
  // and a model name. Every typed value is kept in draft.hoFolder.
  function folderFormHtml(f, m, d) {
    const w = d.words, name = String(m.name), add = !f.key, L = m.limits && typeof m.limits === 'object' ? m.limits : null;
    const keep = (list, v) => list.includes(v) ? list : list.concat([v]);
    const mays = ['plan', 'edits', 'act'], where = keep(L && Array.isArray(L.where) && L.where.length ? L.where.filter(x => d.wheres[x]) : ['worktree', 'branch', 'main'], f.where);
    const may = keep(L ? mays.slice(0, mays.indexOf(L.most) + 1) : mays, f.may);
    const sel = (k, label, list, words, cur = f[k]) => `<label class="hoctl"><span class="holbl">${esc(label)}</span><select data-hof="${k}">${list.map(x => `<option value="${esc(x)}"${x === cur ? ' selected' : ''}>${esc(words[x] || x)}</option>`).join('')}</select></label>`;
    const box = (k, id, label, extra) => `<label class="hoctl"><span class="holbl">${esc(label)}</span><input type="text" id="${id}" data-hof="${k}" value="${esc(f[k] == null ? '' : f[k])}" autocomplete="off" spellcheck="false"${extra}></label>`;
    let top = '';
    if (add) {
      const ck = f.check && f.check.path === f.path ? f.check : null, res = ck && ck.res ? ck.res : null;
      top = `<div class="hopath">${box('path', 'hof-path', w.pathOn.replace('{machine}', () => name), '')} <button class="btn small" data-ho-fcheck${ck && ck.busy ? ' disabled' : ''}>${esc(ck && ck.busy ? w.checkingPath : w.checkPath)}</button></div>`;
      if (ck && ck.error) top += `<div class="hint warn" role="status">${esc(ck.error)}</div>`;
      else if (res && res.ok) {
        const got = [res.repo, res.default_branch ? w.branchIs.replace('{branch}', () => res.default_branch) : '', res.clean === true ? w.clean : res.clean === false ? w.notClean : ''].filter(Boolean).join(' · ');
        top += `<div class="hint hogot" role="status">${esc(got)}</div>${res.remote_url ? `<div class="hint code hogot">${esc(res.remote_url)}</div>` : ''}`;
      } else if (res) top += `<div class="hint warn" role="status">${esc(String(res.said || w.cannot))}</div>`;
    } else top = box('default_branch', 'hof-branch', w.defaultBranch, ' maxlength="100"');
    const checked = add ? !!(f.check && f.check.path === f.path && f.check.res && f.check.res.ok) : true;
    const more = f.more ? `<label class="hoctl hoallowbox"><span class="holbl">${esc(w.allowBox)}</span><textarea id="hof-allow" data-hof="allow" rows="4" spellcheck="false">${esc(f.allow || '')}</textarea></label>` : '';
    const save = checked ? `<button class="btn small primary" data-ho-fsave${f.busy ? ' disabled' : ''}>${esc(add ? w.add : w.save)}</button> ` : '';
    const pick = HOFF_MODELS.includes(f.modelPick) || f.modelPick === 'other' ? f.modelPick : '';
    const models = sel('modelPick', w.modelPick, [''].concat(HOFF_MODELS, ['other']), Object.assign({ '': w.modelDefaultOpt, other: w.modelOther }, Object.fromEntries(HOFF_MODELS.map(x => [x, x]))), pick)
      + (pick === 'other' ? box('model', 'hof-model', w.modelOtherBox, ' maxlength="64"') : '');
    return `<div class="hoform">${top}<div class="hoset">${sel('where', w.where, where, d.wheres)}${sel('may', w.may, may, d.mays)}${box('budget', 'hof-budget', w.capBox, ' inputmode="decimal"')}${box('hours', 'hof-hours', w.hoursBox, ' inputmode="decimal"')}</div>`
      + `<div class="hoset">${models}</div>`
      + `<div class="hoset">${box('projects', 'hof-projects', w.projects, '')}<label class="sw hoonly"><input type="checkbox" data-hof="only_here" ${f.only_here ? 'checked' : ''}><span>${esc(w.onlyHere)}</span></label></div>`
      + `<button class="btn small" data-ho-fmore aria-expanded="${f.more ? 'true' : 'false'}">${esc(w.more)}</button>${more}`
      + `${f.line ? `<div class="hint warn" role="status">${esc(f.line)}</div>` : ''}<div class="acbtns">${save}<button class="btn small" data-ho-fcancel>${esc(w.cancel)}</button></div></div>`;
  }
  // The machines as a route answered them, into the settings the page holds, and drawn again.
  function handoffMachinesTake(list, orphans) {
    if (Array.isArray(list) && settings && settings.handoff) settings.handoff.machines = list;
    if (Array.isArray(orphans) && settings && settings.handoff) settings.handoff.orphans = orphans;
    handoffRedraw();
  }
  // A machine's switch (POST /api/handoff/machines/{name}/enabled {on}: only that); a refusal says the server's words.
  async function handoffMachineOn(name, on) {
    let r = null;
    try { r = await api('/api/handoff/machines/' + encodeURIComponent(name) + '/enabled', { method: 'POST', body: JSON.stringify({ on: !!on }) }); }
    catch (e) { if (e && e.message === 'signed out') return false; toast(String((e && (e.detail || (e.body && e.body.detail))) || HANDOFF_WORD.reach)); handoffRedraw(); return false; }
    handoffMachinesTake(r && r.machines);
    return true;
  }
  // A folder's form opened (one at a time): to add one on a machine (the defaults where a worktree and planning only, $5, four
  // hours), or to change one (its values as saved).
  function handoffFolderOpen(name, key) {
    const ms = settings && settings.handoff && Array.isArray(settings.handoff.machines) ? settings.handoff.machines : [];
    const m = ms.find(x => x && String(x.name) === name);
    if (!name) return;
    if (key === null) { draft.hoFolder = { machine: name, key: null, path: '', where: 'worktree', may: 'plan', budget: '5', hours: '4', projects: '', only_here: false, allow: '', model: '', modelPick: '', more: false, check: null, line: '', busy: false }; handoffRedraw(); return; }
    const f = m && Array.isArray(m.folders) ? m.folders.find(x => x && x.key === key) : null;
    if (!f) return;
    const allow = Array.isArray(f.allow) ? f.allow.map(String) : [];
    draft.hoFolder = { machine: name, key, default_branch: String(f.default_branch || ''), where: f.where, may: f.may, budget: f.budget_usd == null ? '' : String(f.budget_usd),
      hours: String(f.hours), projects: (Array.isArray(f.projects) ? f.projects : []).join(', '), only_here: !!f.only_here, allow: allow.join('\n'), model: f.model ? String(f.model) : '',
      modelPick: !f.model ? '' : HOFF_MODELS.includes(String(f.model)) ? String(f.model) : 'other', more: !!allow.length, check: null, line: '', busy: false };
    handoffRedraw();
  }
  // Check, in the add form: the machine's check of the path as typed (POST …/folders/check {path}; it writes and starts nothing).
  async function handoffFolderCheck() {
    const f = draft.hoFolder;
    if (!f || f.key || (f.check && f.check.busy)) return false;
    const path = String(f.path || '').trim();
    if (!path) { f.line = HANDOFF_WORD.checkFirst; handoffRedraw(); return false; }
    const ck = { path: f.path, busy: true }; f.check = ck; f.line = ''; handoffRedraw();
    let r = null, err = '';
    try { r = await api('/api/handoff/machines/' + encodeURIComponent(f.machine) + '/folders/check', { method: 'POST', body: JSON.stringify({ path }) }); }
    catch (e) { if (e && e.message === 'signed out') return false; err = String((e && (e.detail || (e.body && e.body.detail))) || HANDOFF_WORD.reach); }
    if (draft.hoFolder !== f || f.check !== ck) return false;
    f.check = err ? { path: ck.path, error: err } : { path: ck.path, res: r && typeof r === 'object' ? r : null };
    handoffRedraw();
    return !err;
  }
  // Add (POST …/folders: the path checked, the card's defaults) or Save (PUT …/folders/{key}: the defaults and the default branch).
  // The repository, the default branch and the real path of a new folder are what the machine reads, never typed here.
  async function handoffFolderSave() {
    const f = draft.hoFolder, w = HANDOFF_WORD;
    if (!f || f.busy) return false;
    const num = v => { const t = String(v == null ? '' : v).trim(), n = Number(t); return t === '' ? null : Number.isFinite(n) ? n : t; };
    const body = {};
    if (!f.key) {
      if (!(f.check && f.check.path === f.path && f.check.res && f.check.res.ok)) { toast(w.checkFirst); return false; }
      body.path = String(f.path).trim();
    } else body.default_branch = String(f.default_branch || '').trim();
    Object.assign(body, { where: f.where, may: f.may, budget_usd: num(f.budget), hours: num(f.hours), projects: String(f.projects || '').split(',').map(x => x.trim()).filter(Boolean),
      only_here: !!f.only_here, allow: String(f.allow || '').split('\n').map(x => x.trim()).filter(Boolean),
      model: f.modelPick === 'other' ? String(f.model || '').trim() || null : HOFF_MODELS.includes(f.modelPick) ? f.modelPick : null });
    const url = '/api/handoff/machines/' + encodeURIComponent(f.machine) + '/folders' + (f.key ? '/' + encodeURIComponent(f.key) : '');
    f.busy = true; f.line = ''; handoffRedraw();
    let r = null;
    try { r = await api(url, { method: f.key ? 'PUT' : 'POST', body: JSON.stringify(body) }); }
    catch (e) { f.busy = false; if (e && e.message === 'signed out') return false; f.line = String((e && (e.detail || (e.body && e.body.detail))) || w.reach); handoffRedraw(); return false; }
    if (draft.hoFolder === f) draft.hoFolder = null;
    toast(f.key ? w.folderChanged : w.folderSaved);
    handoffMachinesTake(r && r.machines);
    return true;
  }
  // Remove a folder from Settings (asked first; nothing on the machine changes).
  async function handoffFolderRemove(name, key) {
    const w = HANDOFF_WORD;
    if (!name || !key || !confirm(w.removeAsk.replace('{folder}', () => key))) return false;
    let r = null;
    try { r = await api('/api/handoff/machines/' + encodeURIComponent(name) + '/folders/' + encodeURIComponent(key), { method: 'DELETE' }); }
    catch (e) { if (e && e.message === 'signed out') return false; toast(String((e && (e.detail || (e.body && e.body.detail))) || w.reach)); return false; }
    toast(w.folderRemoved);
    handoffMachinesTake(r && r.machines, r && r.orphans);
    return true;
  }
  // The machines read again (GET /api/handoff/machines, reads only), after Check now filled the cache its rows are drawn from.
  async function handoffMachinesGet() {
    let r = null;
    try { r = await api('/api/handoff/machines'); } catch (_) { return; }
    if (r && Array.isArray(r.machines)) handoffMachinesTake(r.machines, r.orphans);
  }
  // A click on Settings' hand-off controls (handoffClick hands it on): the folder forms, a passkey added, removed or its block
  // copied. True when it was one of them.
  function handoffSettingsClick(t) {
    let el = t.closest('[data-ho-pkadd]');
    if (el) { passkeyAdd(draft.hoPkLabel); return true; }
    if ((el = t.closest('[data-ho-pkcopy]'))) { passkeyCopy(); return true; }
    if ((el = t.closest('[data-ho-pkdel]'))) { passkeyRemove(+el.dataset.hoPkdel); return true; }
    if ((el = t.closest('[data-ho-fadd]'))) { handoffFolderOpen(String(el.dataset.hoFadd || ''), null); return true; }
    if ((el = t.closest('[data-ho-fedit]'))) { handoffFolderOpen(String(el.dataset.hoM || ''), String(el.dataset.hoK || '')); return true; }
    if ((el = t.closest('[data-ho-fdel]'))) { handoffFolderRemove(String(el.dataset.hoM || ''), String(el.dataset.hoK || '')); return true; }
    if ((el = t.closest('[data-ho-fcheck]'))) { handoffFolderCheck(); return true; }
    if ((el = t.closest('[data-ho-fsave]'))) { handoffFolderSave(); return true; }
    if ((el = t.closest('[data-ho-fmore]'))) { if (draft.hoFolder) { draft.hoFolder.more = !draft.hoFolder.more; handoffRedraw(); } return true; }
    if ((el = t.closest('[data-ho-fcancel]'))) { draft.hoFolder = null; handoffRedraw(); return true; }
    return false;
  }
  // ---------- Review aloud listening (design §6.1, 7.1; stage 3) ----------
  // Half-duplex, as the owner chose: the detector runs only while listening (or asking), never while a clip plays, and starts
  // echoTailMs after the last one. A finished utterance goes up as 16 kHz PCM16 (POST /api/aloud/say) with the item that was
  // drawn when the speech began; the answer is the server's reply, played before the next item, and the tray and the pass
  // drawn as a decision's answer draws them.
  // Inside the tap, before anything is awaited: the microphone asked for and the audio context made, only where listening
  // is on. A browser with no microphone says so once.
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
  // The detector's script, added once (on the first start that listens, never at page load), from the versioned folder.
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
  // The stream asked for in the tap, awaited; the detector loaded on it (paused, the stream kept open across pauses); then
  // listening when the owner's turn has come meanwhile. A close (stop, lost, a failed start) meanwhile lets all of it go.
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
  // The microphone lost while a session is live (B7): a track that ends, one muted for ALOUD_MUTE_MS, or the audio context
  // closed. Without this the detector is fed silence while the bar says Listening… (WebKit: a call, Siri, another app).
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
  // The microphone went while this session had it: let go properly, said once on the bar, and paused (the sentence names
  // Resume, which asks for the microphone again inside its tap). An older stream's event (a newer open) does nothing.
  function aloudMicGone(tok) {
    if (tok !== aloud.micTok || aloud.mic !== 'open' || !aloudOn()) return;
    aloudMicClose(); aloud.mic = '';
    aloudSessionType('end');
    aloud.note = ALOUD_MIC.lost; aloud.noteSeen = true; aloud.noteFull = null;
    if (ALOUD_LIVE.includes(aloud.state)) aloudPause('mic'); else aloudBar();
  }
  // The audio context woken when it is not running (suspended, or WebKit's interrupted), before listening and in Resume.
  function aloudCtxWake() {
    const c = aloud.ctx;
    if (c && c.state !== 'running' && c.state !== 'closed') { try { Promise.resolve(c.resume()).catch(() => {}); } catch (_) {} }
  }
  function aloudStreamLive() {
    const s = aloud.stream;
    try { return !!(s && s.getAudioTracks().some(t => t.readyState === 'live')); } catch (_) { return false; }
  }
  // This page cannot listen: the microphone let go, said once on the bar, and the reading and waiting of stage 2 go on.
  function aloudMicFail(kind) {
    aloudMicClose();
    aloud.mic = kind; aloud.note = ALOUD_MIC[kind] || '';
    aloud.noteSeen = aloud.state === 'waiting' || aloud.state === 'listening' || aloud.state === 'asking';      // the owner's turn already: on the bar now
    if (aloud.state === 'listening' || aloud.state === 'asking') { aloud.state = 'waiting'; aloudIdle(); }
    aloudBar();
  }
  // The detector destroyed, the tracks stopped, the context closed: the browser's microphone light goes out.
  function aloudMicClose() {
    ++aloud.micTok; ++aloud.listenTok;
    clearTimeout(aloud.earT); aloud.earT = null; clearTimeout(aloud.frameT); aloud.frameT = null;
    aloudLetGoDone(); aloud.earWait = false;
    const v = aloud.vad, s = aloud.stream, c = aloud.ctx;
    aloud.vad = null; aloud.stream = null; aloud.ctx = null; aloud.micP = null; aloud.ears = false; aloud.ending = false; aloud.uttFront = null; aloud.uttAt = null;
    clearTimeout(aloud.muteT); aloud.muteT = null;
    aloud.speech = aloud.quiet = aloud.frames = 0;
    // Ruling 8 (stage 2B): every handler aloudMicWatch set goes with them (the tracks' ended / mute / unmute, the context's
    // statechange), and the detector's worklet port, which its destroy leaves open with its onmessage, is closed after it: each
    // kept the stream, its tracks, the context and the detector alive, about 4.6 listeners a microphone reopen.
    if (v) { let node = null; try { node = v.getAudioInstances().vadNode; } catch (_) {} try { Promise.resolve(v.destroy()).catch(() => {}).then(() => { try { if (node && node.port) { node.port.onmessage = null; node.port.close(); } } catch (_) {} }); } catch (_) {} }
    if (s) { try { s.getTracks().forEach(t => { t.onended = t.onmute = t.onunmute = null; t.stop(); }); } catch (_) {} }
    if (c) { try { c.onstatechange = null; Promise.resolve(c.close()).catch(() => {}); } catch (_) {} }
  }
  // ---------- Review aloud on the phone (part 5, task 6): this device's two switches ----------
  // On only when this browser's storage says '1'; anything else, or a storage that throws (a private window, site data turned
  // off), is off. Never a Settings key: the Settings saver never sees them.
  function aloudDevice(name) {
    try { return !!ALOUD_DEVICE[name] && localStorage.getItem(ALOUD_DEVICE[name]) === '1'; } catch (_) { return false; }
  }
  // A checkbox changed: kept in this browser. Switched on, it takes effect at the next start (the detector is built for one
  // mode or the other); switched off during a session, what it set goes at once: the media keys, the session type.
  function aloudDeviceSet(name, on) {
    if (!ALOUD_DEVICE[name]) return;
    try { if (on) localStorage.setItem(ALOUD_DEVICE[name], '1'); else localStorage.removeItem(ALOUD_DEVICE[name]); } catch (_) {}
    if (on) return;
    if (name === 'earbud') { if (aloud.keys) aloudMediaKeys(false); aloud.earbud = false; }
    if (name === 'session' && aloud.stype) { aloudSessionType('end'); aloud.stype = false; }
  }
  // WebKit's Audio Session (Safari 16.4+), or null where the browser has none.
  function aloudAudioSession() {
    try { const s = navigator.audioSession; return s && typeof s === 'object' ? s : null; } catch (_) { return null; }
  }
  // Settings → Review, under Review aloud: the two checkboxes of this device. Their ids are not s-… and they carry no data-key,
  // so the Settings saver (settingsDirty) never sees them; wire() sends a change to aloudDeviceSet. The second is drawn only
  // where the browser has an Audio Session.
  function aloudDeviceHtml() {
    const box = (name, label, sub) => `<div class="field"><label for="aloud-dev-${name}">${label}<span class="sub">${sub}</span></label><div><label class="sw"><input type="checkbox" id="aloud-dev-${name}" data-aloud-dev="${name}"${aloudDevice(name) ? ' checked' : ''}><span>On</span></label></div></div>`;
    return box('earbud', 'Earbud press interrupts (this device)', 'The microphone closes while Review aloud speaks, so an earbud press can stop the voice, and the phone plays at full loudness. Listening starts a moment later.')
      + (aloudAudioSession() ? box('session', 'Tell the phone when it speaks and when it listens (this device)', 'Try this if the voice is quiet while listening is on.') : '');
  }
  // Settings → Review, under the two device switches: one link to the owner's field checklist, a static page behind the sign-in
  // (a real path, never a fragment; it opens in the same app).
  function aloudFieldHtml() {
    return '<div class="field"><label>What to try on the phone<span class="sub">The checks for Review aloud on a phone, with what to change when one fails.</span></label><div><a id="aloud-field-link" href="/static/aloud-field.html">What to try on the phone</a></div></div>';
  }
  // Settings → Review, under Review aloud's checklist: the owner's checks for Talk on the phone (a static page, a real path).
  function aloudAssistFieldHtml() {
    return '<div class="field"><label>What to try with Talk on the phone<span class="sub">The checks for Talk and Assist mode on a phone, with what to note when one fails.</span></label><div><a id="assist-field-link" href="/static/assist-field.html">What to try with Talk on the phone</a></div></div>';
  }
  // The detector's stream in earbud mode (its getStream and resumeStream): the live one, else, after aloudMicLetGo, asked for
  // again outside a tap (the phone allowed it in a launch where permission was given: an assumption the phone checks). It is
  // watched with the session's micTok, as the first one. Refused or failed: paused with "tap Resume" (aloudMicAgain); one that
  // comes after a close is stopped; one that comes after the voice began is let go again once the detector has paused.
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
  // Earbud mode, a clip about to play: the stream's tracks stopped (the phone then lets an earbud press through, and plays at
  // full loudness), the detector object kept. On purpose, so never a lost microphone: the watch's listeners are taken off and
  // its mute timer cleared first (track.stop() fires no ended event; this does not rely on that).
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
  function aloudLetGoDone() { clearTimeout(aloud.letGoT); aloud.letGoT = null; aloud.letGoing = false; }
  // The stream asked for again did not come (refused, failed, or past the detector's bound): let go, said once on the bar,
  // and paused; Resume asks for it again inside its tap, as for a lost microphone.
  function aloudMicAgain() {
    if (!aloudOn()) return;
    aloudMicClose(); aloud.mic = '';
    aloudSessionType('end');
    aloud.note = ALOUD_MIC.again; aloud.noteSeen = true; aloud.noteFull = null;
    if (ALOUD_LIVE.includes(aloud.state)) aloudPause('mic'); else aloudBar();
  }
  // Earbud mode's media keys: the handlers set (on) or set back to null (off), with what the phone shows for them. Set in
  // aloudOpened, cleared by aloudEnd and when the switch goes off.
  function aloudMediaKeys(on) {
    aloud.keys = !!on;
    let ms = null;
    try { ms = navigator.mediaSession || null; } catch (_) {}
    if (!ms || typeof ms.setActionHandler !== 'function') return;
    for (const a of ALOUD_MEDIA) { try { ms.setActionHandler(a, on ? () => aloudMediaAction(a) : null); } catch (_) {} }
    try { ms.metadata = on && typeof MediaMetadata === 'function' ? new MediaMetadata({ title: aloudMode() === 'assist' ? ALOUD_ASSIST.media : 'Review aloud', artist: 'Factotum' }) : null; } catch (_) {}
    if (on) aloudMediaState();
    else { try { ms.playbackState = 'none'; } catch (_) {} }
  }
  // The Media Session's playback state follows the voice (from aloudBar, which every change of state draws).
  function aloudMediaState() {
    try {
      const ms = navigator.mediaSession, want = aloud.state === 'speaking' ? 'playing' : 'paused';
      if (ms && ms.playbackState !== want) ms.playbackState = want;
    } catch (_) {}
  }
  // An earbud press, through the paths a tap or a key takes: play / pause / stop while the voice speaks stop it as a press on
  // the card does (a Claude reply is let go as an uncounted press lets it go), then listening; while paused they resume (a
  // microphone let go after the pause's minute would need asking outside a tap: then nothing, and Resume is a tap); while
  // listening nothing. Next is Review's ] key, so aloudPress and Review's key handler run as for the key; Previous reads the
  // item again, as Read again. Nothing off Review, under a task page, or with no session (a stale handler included).
  // Never on a hidden page or behind the sign-in screen (M2, Ruling 9: a pocket's or a lock screen's event is not a press).
  // Next and Previous act only where a real key would (M1, Ruling 11): not with the New task sheet open or a box holding the
  // focus (Review's key handler's own conditions; the page never counts a press it does not send). Play, pause and stop act
  // wherever the page is shown: stopping the voice from the earbuds never depends on where the caret is.
  function aloudMediaAction(action) {
    if (!aloud.keys || !aloud.session || !aloudSurface() || document.hidden) return;
    const so = document.getElementById('signedout'); if (so && !so.hidden) return;
    if (action === 'nexttrack' || action === 'previoustrack') {
      const f = document.activeElement;
      if (ui.sheet || (f && typeof f.matches === 'function' && f.matches('input, select, textarea, [contenteditable]'))) return;
    }
    const st = aloud.state;
    if (st === 'off' || st === 'starting') return;
    if (aloudMode() === 'assist' && (action === 'nexttrack' || action === 'previoustrack')) {      // off stepping Next does nothing (2B's call 19)
      const to = aloudStepTo(action === 'nexttrack' ? 'next' : 'back');
      if (to) { aloudStepMove(to); return; }      // while the list steps: Next moves on, Previous goes back one (Planner's call 8)
      if (action === 'previoustrack' && !aloud.hold && !aloud.claude && (st === 'waiting' || st === 'listening' || st === 'asking')) aloudSpeakFocus();
      return;
    }
    if (action === 'nexttrack') { document.body.dispatchEvent(new KeyboardEvent('keydown', { key: ']', bubbles: true })); return; }
    if (action === 'previoustrack') { if (!aloud.hold && (st === 'waiting' || st === 'listening' || st === 'asking' || (st === 'speaking' && !aloud.claude))) aloudReadFront(); return; }
    if (st === 'speaking') { if (aloud.claude) aloudLetReplyGo(false); else aloudCut(); return; }
    if (st === 'paused' && !(aloud.info && aloud.info.listen && aloud.mic === '')) aloudResume(true);
  }
  // WebKit's Audio Session told what the app does now, only with this device's switch on and the API present: 'speak' →
  // playback, 'listen' → play-and-record, 'end' → auto. Written only when it changes.
  function aloudSessionType(kind) {
    if (!aloud.stype) return;
    const want = { speak: 'playback', listen: 'play-and-record', end: 'auto' }[kind], s = aloudAudioSession();
    if (!want || !s) return;
    try { if (s.type !== want) s.type = want; } catch (_) {}
  }
  // One detector call at a time, in order (a start must not overtake the pause before it), each bounded by vadCallMs: one
  // that never settles is a detector that failed (said once; stage 2 after), and the queue goes on.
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
  // The owner's turn: `listening` ('asking' with a question), the detector started after the echo's tail; `now` with no
  // tail (nothing was playing). With no microphone it is stage 2's `waiting`. The quiet timer runs either way.
  // A sentence of the page's own on the bar (`note`) counts as seen from here on: the next reading may take its place. Never
  // from a mere draw: the start draws a moment of `waiting` before the reading, and the sentence was gone before anyone saw it.
  function aloudListen(now) {
    if (!ALOUD_LIVE.includes(aloud.state)) return;
    aloudGapSoon();      // stage 4: the owner's turn begins, a gap moment where a finding that waits may be said (Assist mode only)
    if (aloud.note) aloud.noteSeen = true;
    if (aloud.mic !== 'open' || !aloud.vad) { aloud.state = 'waiting'; aloudIdle(); aloudBar(); return; }
    aloud.state = aloud.question && aloud.question.kind !== 'day' && aloud.question.kind !== 'choice' ? 'asking' : 'listening';      // "Which day?" is answered by a day, a choice by its words
    if (aloud.earbud && !aloud.ears) aloud.earWait = true;      // earbud mode: Your turn until the microphone is open again (aloudEars)
    aloudIdle(); aloudBar();
    clearTimeout(aloud.earT);
    const tok = ++aloud.listenTok;
    aloud.earT = setTimeout(() => { if (tok !== aloud.listenTok) return; aloud.earT = null; aloudEars(); }, now ? 0 : ALOUD_EAR.echoTailMs);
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
  // The detector paused, nothing submitted: speaking, a turn on its way, paused, the typed box focused (aloudTypeFocus).
  // `play`: a clip is about to play (aloudPlayNext), where earbud mode lets the microphone go (aloudMicLetGo); never while
  // hearing or thinking, where the half-duplex above already holds.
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
  function aloudSpeechStart() {
    if (!aloud.ears || aloud.ending) return;
    aloud.uttFront = String(aloudFrontKey() || 'none').slice(0, 200); aloud.discard = false; aloud.uttAt = performance.now();
    aloudIdle();
  }
  function aloudMisfire() { aloud.uttFront = null; aloud.uttAt = null; aloud.discard = false; aloud.speech = aloud.quiet = aloud.frames = 0; }
  // Each 32 ms frame while listening: the speech and the quiet run counted from the first speech frame. A short answer
  // (under shortSpeechMs of speech) ends after shortEndMs of quiet, not the detector's longer pause; nothing runs past
  // maxUtteranceMs (with the pad before it).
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
  // The utterance ends now: the detector's pause submits it (submitUserSpeechOnPause), and it stays paused until the answer.
  // Nothing went up (too short for the detector, or let go): listening again at once.
  async function aloudEndNow() {
    const v = aloud.vad;
    if (aloud.ending || !v || !aloud.ears) return;
    aloud.ending = true; aloud.ears = false;
    const tok = aloud.listenTok, sent = aloud.turnSeq;
    try { await aloudVadDo(() => v.pause()); } catch (_) {}
    aloud.ending = false;
    if (tok === aloud.listenTok && aloud.turnSeq === sent) aloudListen(true);
  }
  // Float32 samples in -1..1 → base64 of PCM16 little-endian. Pure.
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
  // The detector's finished utterance (16 kHz mono): sent when it began while listening, nothing pressed during it, and the
  // typed box has no focus; at most 30 s of it. With it, when a clip has ended since the session began, `after_ms` (from the
  // end of the app's last clip to the start of this speech, on the monotonic clock) and `tail` (that clip's last 200
  // characters): the server takes the app's own last words come back as noise (turns.ECHO_GUARD_MS).
  function aloudUtterance(f32) {
    const front = aloud.uttFront, gone = aloud.discard, at = aloud.uttAt;
    aloud.uttFront = null; aloud.uttAt = null; aloud.discard = false; aloud.speech = aloud.quiet = aloud.frames = 0;
    if (!front || gone || !(aloud.ears || aloud.ending) || (aloud.state !== 'listening' && aloud.state !== 'asking')) return;
    const f = document.activeElement; if (f && f.id === 'aloud-type') return;
    const body = { pcm: aloudPcm16(f32 && f32.length > 480000 ? f32.subarray(0, 480000) : f32 || []), front };
    if (aloud.endAt != null && at != null) { body.after_ms = Math.min(600000, Math.max(0, Math.round(at - aloud.endAt))); body.tail = aloud.tail.slice(-200); }
    aloudSend(body);
  }
  // One turn up (POST /api/aloud/say): the detector paused, `hearing`; the answer drawn by aloudAnswer, a failure by
  // aloudTurnFailed. `body` is {pcm}, {text} (a typed line) or {answer, question} (a tapped yes / no); `front` the item it is
  // about. The answer when one came in time, else null (a failure, or given up at sayTimeoutMs): a typed line is cleared
  // only on an answer.
  // A spoken or typed turn names the question the bar shows (`showing`, A1): the server answers that question and no other,
  // and clears one it holds that the page is not showing.
  async function aloudSend(body, asked) {
    const s = aloud.session; if (!s) return null;
    if (aloud.findingSaying !== null) { aloudFindingCut(); aloud.findingSaying = null; }      // stage 4: his turn (a finding still being said is cut); the next gap may say one again
    if (body.answer == null && aloud.question && aloud.question.seq != null) body = Object.assign({}, body, { showing: aloud.question.seq });
    const released = aloud.released;      // A8: a reply this page let go rides on the next say of the session, whatever its kind
    if (released != null) body = Object.assign({}, body, { released });
    const seq = ++aloud.turnSeq;
    aloud.turn = seq;
    aloudDeaf();
    clearTimeout(aloud.idle); aloud.idle = null;
    aloud.state = 'hearing'; aloud.heard = ''; aloud.note = ''; aloud.noteSeen = false;
    aloudBar();
    const front = String(body.front || aloudFrontKey() || 'none').slice(0, 200);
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
  // The answer of a turn, unless a press (or a new item in front) came since. The tray and the View are drawn as a
  // decision's answer draws them; a spoken Apply is read in as the page's own. A new item in front: the reply is said
  // first, then the item (`lead`, through aloudFront; played here when nothing was drawn). Otherwise the reply plays,
  // then `then`. Noise says nothing, nor does a dropped turn, but for a lapsed question's sentence and an item that moved
  // before the answer was taken (the server's sentences). Paused meanwhile: drawn, not said; a question it asks is kept (the
  // next turn names it, or the server clears it).
  // A sentence handed to Claude (`claude`: {seq}) is followed by aloudThink while the turn is still heard here; with `claude`
  // null this is stage 3's path, unchanged.
  function aloudAnswer(r, seq, req) {
    if (!r || aloud.turn !== seq) return;
    const back = aloudModeFrom(r);      // Assist mode's answer: its mode and focus; true when it took the session back to Review
    if (r.claude && r.claude.seq != null && aloud.state === 'hearing') return aloudThink(r, req);
    aloud.turn = 0;
    const t = r.turn || {}, how = t.how, live = aloud.state === 'hearing';
    if (aloudMode() === 'assist' && (t.what === 'added' || t.what === 'accept')) load();      // stage 3: a task added by voice joins the lists (the focus line names it)
    // A spoken, typed or tapped Apply: read in as the page's own, and its Undo offered as after the page's own Apply (task 10).
    if (r.applied && r.applied.batch_id != null) { lastBatch = r.applied.batch_id; rp.lastApply = r.applied.batch_id; const b = r.applied.batch_id; afterSpokenApply().then(() => toast('Applied', true, { batch: b })); }
    // Back to review with a changed tray: the Review tab first, under the hold, since the tray's answer may render and render
    // off Review ends a session in Review mode (Task 6's re-check, item 3).
    const early = back && !!r.tray, held = aloud.hold;
    if (early) { aloud.hold = true; aloudBackTo(); }
    if (r.tray) trayAnswer(r.tray, null);
    if (early) aloud.hold = held;
    // Noise and a dropped turn leave a question asked as it stands (the server keeps it); a lapsed one is gone.
    if (how === 'dropped' && t.what === 'lapsed') aloud.question = null;
    else if (how !== 'noise' && how !== 'dropped') aloud.question = r.question || null;
    if (!live) { aloudPassOf(r); if (back) aloudBackTo(); return; }
    aloud.then = r.stop ? 'stop' : r.pause ? 'pause' : r.reread ? 'read' : 'listen';
    if (how === 'not_understood') aloud.heard = String(t.heard || '');
    else if (how === 'failed') aloud.note = 'Could not hear that: ' + (t.what || 'unknown');
    const all = how === 'noise' || !Array.isArray(r.reply) ? [] : r.reply;      // a dropped turn's is empty, but for a lapsed question's sentence
    // A tap's reply is words with no clip (`id` null): never played, shown on the bar as the note (the last sentence; the title
    // holds them all), and then the owner's turn, or the new front's reading.
    const words = all.filter(c => c && c.id == null && c.text), reply = all.filter(c => c && c.id != null);
    if (words.length) { aloud.note = String(words[words.length - 1].text); aloud.noteFull = [aloud.note, words.map(c => String(c.text)).join(' ')]; aloud.noteSeen = false; }
    const p = aloudMode() === 'assist' ? null : r.pass, front = p ? (p.state === 'checkpoint' ? 'checkpoint:' + p.cursor_key : (p.state === 'item' && p.cursor_key) || p.state) : null;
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
    if (back) aloudBackTo();      // back to review: the Review tab, under the hold, before the reply and the item read again
    aloudReply(reply, then);
  }
  // The answer's pass drawn as a decision's answer draws it; after an Apply that ended the pass (`pass` null) it is read with
  // GET, as after the page's own Apply, never begun again with POST (B4).
  // In Assist mode an answer carries no pass (null): Review's own is left as it is.
  function aloudPassOf(r) {
    if (r.pass === undefined) return;
    if (r.pass === null && aloudMode() === 'assist' && !(r.applied && r.applied.batch_id != null)) return;
    if (r.pass === null && r.applied && r.applied.batch_id != null) {
      passReread(true).then(() => afterPress('review', () => { if (aloudSurface() && !typingNow()) render(); }));
      return;
    }
    passAnswer(r.pass);
  }
  // A turn that could not be taken: lost (409), signed out, or said on the bar and listening again. After a 500 the tray and
  // the pass are read again (something may have been staged); after a 400 or 503 GET /api/aloud again (listening may be off).
  // A tap that did not reach the server (a 5xx, the network, the bound; not a refusal) puts its question back as it was: the
  // server may still hold it. The sentence on the bar says what kind of turn failed (fix round 1).
  function aloudTurnFailed(e, seq, req) {
    if (aloud.turn !== seq) return;
    aloud.turn = 0;
    if (e && e.status === 409) { aloudLost((e.body || {}).live, (e.body || {}).why); return; }
    if (e && e.message === 'signed out') { aloudEnd(); aloudBar(); return; }
    // Something may have been staged: the tray and the pass are read again whatever the state is (paused, hidden).
    if (e && (e.status === 500 || e.late)) {
      trayPoll({ force: true }).then(() => passReread()).then(() => afterPress('review', () => { if (aloudSurface() && !typingNow()) render(); }));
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
  // ---------- Review aloud: a sentence's reply (stage 4, task 10; plan "One sentence, end to end", 4 to 8) ----------
  // A sentence the matcher did not take went to Claude: the say answered at once with `claude: {seq}`. The page beeps, says
  // "One moment…" (with what it heard, and the tool at work), and reads the reply from GET /api/aloud/reply, one poll at a
  // time (each holds a server thread up to 10 s): each sentence plays as it comes, in order, the microphone deaf until the
  // reply has been said; the final draws the tray, the pass and a question a tool asked (the server has said it already),
  // and the card's conversation is read again. A counted press lets it go (aloudPress); a poll that fails or passes pollMs,
  // or a turn past claudeMs, is a failed turn. The page writes no words about the task: every sentence is the server's.
  function aloudThink(r, req) {
    const t = r.turn || {}, seq = r.claude.seq;
    if (r.tray) trayAnswer(r.tray, null);
    aloudReplyGo();
    aloud.turn = seq;      // the turn's answer is awaited until its reply has been said: Yes / No and a typed line wait
    const c = aloud.claude = { seq, by: (req && req.by) || 'voice', front: String((req && req.front) || aloudFrontKey() || ''), after: 0, play: ++aloud.seq, status: null, done: false };
    aloud.question = null; aloud.heard = String(t.heard || ''); aloud.note = ''; aloud.noteSeen = false; aloud.noteFull = null;
    aloud.queue = []; aloud.lead = null; aloud.last = ''; aloud.fetching = c.play; aloud.then = 'claude'; aloud.hold = true; aloud.state = 'thinking';
    aloudTagsDrop();
    aloudDeaf();
    clearTimeout(aloud.idle); aloud.idle = null;
    aloud.claudeT = setTimeout(() => { if (aloud.claude === c) aloudClaudeFailed({ detail: 'no answer from Factotum.', late: true }); }, ALOUD_EAR.claudeMs);
    aloudPassOf(r);
    aloudBar();
    aloudBlip();
    aloudPollReply(seq, 0);
  }
  // A short tone (120 ms, 660 Hz, quiet) on the microphone's audio context when it is running: the sentence went to Claude.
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
  // One poll of the reply (the sentences after `after`), known by itself (`replyReq`): once let go, given up or replaced,
  // nothing it brings back touches the page. Never two at once.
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
  // A poll's answer: `passed` (the owner pressed past it, here or elsewhere) stops the voice and the polling at once; new
  // sentences join the queue and play in order (speaking while one plays, thinking while none is left and more is coming);
  // `done` draws the final; otherwise the next poll, after the sentences had so far.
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
  // The final: the tray and the pass drawn as a turn's answer draws them (either missing means no update: both are read
  // again, never an empty tray drawn from a null), a question a tool asked drawn (never said again), the card's conversation
  // read again; then, once the queue has been said, aloudClaudeEnd.
  function aloudFinal(r, c) {
    const back = aloudModeFrom(r);
    const early = back && !!r.tray, held = aloud.hold;      // back to review: the Review tab before the tray's answer may render (as aloudAnswer)
    if (early) { aloud.hold = true; aloudBackTo(); }
    if (r.tray) trayAnswer(r.tray, null);
    if (early) aloud.hold = held;
    if (r.pass) passAnswer(r.pass);
    if (!r.tray || (!r.pass && aloudMode() !== 'assist')) aloudReread();
    if (back) aloudBackTo();
    c.question = r.question || null;      // drawn once the reply's clips have ended (aloudClaudeEnd), never while one is said
    const m = /^([ts]):(\d+)$/.exec(c.front);
    if (m) afterPress('aloud-place', () => loadPlace(placeOf(m[1] === 't' ? 'review' : 'suggestion', +m[2])));      // a group, the checkpoint, the end: none
    if (!aloud.queue.length && (aloud.state === 'thinking' || c.idle)) { c.idle = false; aloudQueueEnd(); } else aloudBar();
  }
  // The reply said to its end: the turn is over (typed lines and Yes / No go again); the item now in front is read when the
  // reply moved it, else the owner's turn, with the final's question drawn now that it has been said (asking).
  function aloudClaudeEnd() {
    const c = aloud.claude;
    aloudReplyGo();
    aloud.turn = 0;
    if (aloudMode() === 'assist') { if (c && c.question) aloud.question = c.question; return aloudListen(); }      // Assist mode: the owner's turn
    if (c && rp.drawn !== c.front) return aloudReadFront();
    if (c && c.question) aloud.question = c.question;
    aloudListen();
  }
  // The reply could not be had: lost (409), signed out, or the turn failed as stage 3 says a turn fails ("Could not hear
  // that: no answer from Factotum." for a spoken one, "did not reach" for a typed one), the tray and the pass read again,
  // and listening again.
  function aloudClaudeFailed(e) {
    const c = aloud.claude; if (!c) return;
    const own = e && (e.status === 409 || e.message === 'signed out');
    if (!own) aloudReleased(c);      // the server's turn may still be running: the next say lets it go there (A8)
    aloudReplyGo();
    ++aloud.seq;
    const a = aloudAudio(); if (a) a.pause();
    aloud.queue = []; aloud.fetching = 0; aloud.then = 'listen'; aloud.hold = false;
    aloudTagsDrop();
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
  // The tray and the pass read again (after a final that did not carry them, or a reply the owner was pressed past elsewhere).
  function aloudReread() {
    trayPoll({ force: true }).then(() => passReread()).then(() => afterPress('review', () => { if (aloudSurface() && !typingNow()) render(); }));
  }
  // After an Apply that ended the pass (rp.finished 'applied'), in a live session: the server's sentence that everything is
  // applied, then the session stops (`done`), the microphone with it; the stopped bar keeps that sentence.
  async function aloudFinish() {
    const seq = ++aloud.seq, s = aloud.session; if (!s) return;
    aloudDeaf();
    const a = aloudAudio(); if (a) a.pause();
    clearTimeout(aloud.idle);
    const lead = aloud.lead || []; aloud.lead = null;
    aloudTagsDrop();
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
  // ---------- Review aloud: Yes / No, Listen, the typed answer (stage 3, task 10) ----------
  // A press of the page's own that cuts the reading (Listen, a tapped yes / no, a typed line sent): as a press on the card
  // does, the item counts as read out once one of its own clips was heard, and the voice stops; then the owner's turn.
  function aloudCut() {
    if (aloud.state !== 'speaking') return;
    if (aloud.key && aloud.keyRead === aloud.key) aloudSaid(aloud.key);
    aloudHush();
  }
  // Listen (only while the microphone is open): reading, it cuts the voice and listens; listening (or asking), it ends the
  // utterance now, or starts the detector at once when the echo's tail (or the typed box's focus) still holds it.
  function aloudMicPress() {
    if (aloud.mic !== 'open' || aloud.claude) return;      // deaf while a sentence's reply is made and said
    if (aloud.state === 'speaking') aloudCut();
    else if (aloud.state === 'listening' || aloud.state === 'asking') { if (aloud.ears) aloudEndNow(); else aloudListen(true); }
  }
  // A tapped Yes or No: the question the bar shows, answered once (a second tap, or one while a turn is on its way, sends
  // nothing); the question goes from the bar at once. The server's answer brings it back when it asks again; a tap that did
  // not reach it puts it back (aloudTurnFailed).
  function aloudAnswerTap(yes) {
    const q = aloud.question;
    if (!q || q.kind === 'day' || q.kind === 'choice' || aloud.turn || !aloud.session || !ALOUD_LIVE.includes(aloud.state)) return;      // a day or a choice is said or typed
    aloud.question = null;
    aloudCut();
    aloudSend({ answer: yes ? 'yes' : 'no', question: q.seq }, q);
  }
  // The typed row is on the screen: Type opened it and the bar is shown.
  function aloudTypedOpen() {
    const el = document.getElementById('aloud');
    return !!aloud.typeOpen && !!el && !el.hidden;
  }
  function aloudTyping() { const a = document.activeElement; return !!a && a.id === 'aloud-type'; }
  // Type: the typed row opened, its text from draft and the focus in it (inside the tap, so a phone's keyboard comes up), or
  // closed with its text kept.
  function aloudType(open) {
    aloud.typeOpen = open === undefined ? !aloud.typeOpen : !!open;
    aloudBar();
    const box = document.getElementById('aloud-type'); if (!box) return;
    if (aloud.typeOpen) box.focus(); else if (document.activeElement === box) box.blur();
  }
  // While the typed box has focus nothing the microphone hears is sent: the detector is paused (aloudEars waits for the
  // blur) and aloudUtterance drops what it hands over. Typing puts off the quiet pause.
  function aloudTypeFocus() { if (aloudOn()) { aloudDeaf(); aloudBar(); } }      // the word becomes Your turn
  function aloudTypeInput() {
    if (aloud.state === 'waiting' || aloud.state === 'listening' || aloud.state === 'asking') aloudIdle();
  }
  // The box's keys: Escape closes the row (its text kept); Enter sends, never the page's form, and never while an input method
  // is composing (that Enter commits the composition: half-composed text is never sent).
  function aloudTypeKey(e) {
    if (e.key === 'Escape') { e.stopPropagation(); aloudType(false); return; }
    if (e.key !== 'Enter') return;
    e.preventDefault();
    if (e.isComposing || e.keyCode === 229) return;
    aloudTypedSend();
  }
  // The box let go: listening again when it is the owner's turn and the detector is not running. After the press that
  // blurred it (a redraw inside a press loses its click).
  function aloudTypeBlur() {
    afterPress('aloud-type', () => { if (!aloudTyping() && (aloud.state === 'listening' || aloud.state === 'asking') && !aloud.ears) aloudListen(true); else aloudBar(); });
  }
  // Enter: the typed line goes up as the owner's own word, what saying it would do (the server matches it; a yes or no
  // answers a question asked). The voice stops first, so nothing is read over the answer. Sent with or without a
  // microphone, listening on or off; not while paused or starting (Resume is a tap: the bar says so and the text waits).
  // The box is cleared only on an answer; on any failure its text stays.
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
  // The bar: a dot and the state's word, the clip text being read (the server's, cut by CSS), Listen while the microphone
  // is open, Type, Read again, Pause or Resume, and Stop. Off, it says why this page stopped reading, if it did. The state
  // word, that reason and the page's own sentence (`note`) are each role="status" (C7: the typed form, the buttons and the
  // clip text are in no live region); the clip text is aria-hidden, since the voice is saying it already. Once the owner's
  // turn has come, a sentence of this page's own (`note`) or what the last
  // turn heard takes the clip text's place. A question asked (the server's `ask`) stands on a line of its own under it with
  // Yes and No (disabled while a turn is on its way); the voice says it, so it is aria-hidden too and describes the two buttons.
  // A `day` question ("Which day?") has no Yes / No: it is answered by saying or typing a day (B3).
  // The typed row is index.html's, under #aloud-row: never drawn here (aloudBar only shows or hides it).
  function aloudBarHtml() {
    const st = aloud.state;
    const btn = (k, icon, label, attrs) => `<button class="ab" data-aloud="${k}" aria-label="${label}" title="${label}"${attrs || ''}><span class="ai" aria-hidden="true">${icon}</span><span class="al">${label}</span></button>`;
    if (st === 'off') {
      if (!aloud.lost) return aloud.remote && !aloud.remote.closed ? aloudRemoteHtml() : '';      // another device talks: the remote bar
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
    const yn = q && q.kind !== 'day' && q.kind !== 'choice';      // a choice is answered by its words: the first, or the second
    const ask = q ? `<div class="aask"><span class="aq" id="aloud-q" aria-hidden="true" title="${esc(q.ask)}"${q.kind === 'choice' ? ' data-others="names"' : ''}>${esc(q.ask)}</span>` + (yn ? `<span class="ayn">`
      + `<button class="ayes" data-aloud="yes" aria-describedby="aloud-q"${off}>Yes</button><button class="ano" data-aloud="no" aria-describedby="aloud-q"${off}>No</button></span>` : '') + `</div>` : '';
    const word = ALOUD_WORD[st === 'speaking' && aloud.claude ? 'answering' : aloudShown()] || '';      // B9: Claude's reply is Answering, the item's own reading Reading
    const full = note && aloud.noteFull && aloud.noteFull[0] === note && aloud.noteFull[1] !== note ? aloud.noteFull[1] : '';      // a reply of several sentences
    return `<span class="adot" aria-hidden="true"></span><b class="aword" role="status">${word}</b>${note ? `<span class="atext anote" role="status"${full ? ` title="${esc(full)}"` : ''}>${esc(text)}</span>` : `<span class="atext" aria-hidden="true">${esc(text)}</span>`}<span class="abtns">${buttons}</span>${ask}${aloudFocusHtml()}${aloudStepHtml()}`;
  }
  // While Claude works on a sentence: the tool at work (the server's friendly name), then what was heard (escaped by the bar).
  // On a phone, where the line shows a dozen characters, what was heard comes first (B9).
  function aloudThinkingText() {
    const c = aloud.claude, heard = aloud.heard ? `Heard “${aloud.heard}”` : '', status = c && c.status ? c.status : '';
    let phone = false; try { phone = PHONE(); } catch (_) {}
    return (phone ? [heard, status] : [status, heard]).filter(Boolean).join(' · ');
  }
  // The state as the bar shows it: listening with the typed box focused is the owner's turn (the detector is paused then).
  // In earbud mode also until the detector's start has resolved: the microphone is asked for again then (M4).
  function aloudShown() { return aloud.state === 'listening' && (aloudTyping() || aloud.earWait) ? 'waiting' : aloud.state; }
  // Drawn into #aloud-row when its markup changed (the typed row under it is never redrawn: only shown or hidden, its text put
  // back from draft should anything have rebuilt it); hidden off Review, under a task page, and when nothing is to be said.
  function aloudBar() {
    if (aloud.keys) aloudMediaState();
    const el = document.getElementById('aloud'), row = document.getElementById('aloud-row'); if (!el || !row) return;
    aloudTalkDraw(); aloudFollowEnsure(); aloudMarkFocus(); aloudStackDraw();      // the assistant: Talk in the header, the follow, the rows of the focus, the stack
    const remote = aloud.state === 'off' && !aloud.lost && !!aloud.remote && !aloud.remote.closed;      // the remote bar, on every tab
    const html = aloudSurface() || remote || (aloud.state === 'off' && aloud.again && aloud.lost) ? aloudBarHtml() : '';
    if (row.aloudHtml !== html) { row.innerHTML = html; row.aloudHtml = html; }
    if (aloudElsewhere() && !row.onclick) row.onclick = aloudStepClick;      // the stepping line's Next, Back and Keep going (Assist mode only)
    el.hidden = !html;
    el.className = 'aloud ' + (aloud.state === 'off' ? (remote ? 'st-remote' : 'st-lost') : 'st-' + aloudShown()) + (aloud.claude && aloud.state !== 'off' ? ' claude' : '');      // claude: the reply's row keeps its height (P5)
    const form = document.getElementById('aloud-typed'), box = document.getElementById('aloud-type');
    if (form && form.hidden !== !aloud.typeOpen) form.hidden = !aloud.typeOpen;
    const hint = document.getElementById('aloud-hint'), wait = !!(aloud.typeOpen && aloud.waitHint);
    if (hint) { if (hint.hidden !== !wait) hint.hidden = !wait; if (hint.textContent !== (wait ? ALOUD_TYPED.wait : '')) hint.textContent = wait ? ALOUD_TYPED.wait : ''; }
    if (box && document.activeElement !== box && box.value !== draft.aloudType) box.value = draft.aloudType;
    if (box && (aloudMode() === 'assist' || box.aloudHint != null)) aloudTypedHint(box);
    if (document.body) document.body.classList.toggle('aloud-on', !!html);
    if (document.body) document.body.classList.toggle('aloud-aok', !!html && (aloudElsewhere() || (remote && aloud.remote.mode === 'assist') || (aloud.state === 'off' && aloud.again === 'assist')));      // the bar under a phone's task page: Assist mode only (Ruling 11)
  }
  // ---------- Review aloud in Settings: the switch's sentence, the reading voice, Play ----------
  // The voices as the installed model names them, by their first letter (a… American English, b… British English, the rest
  // Other languages), each group sorted; the current value selected, and first on its own when the list lacks it (as
  // rippleModels keeps a model the list does not name). Pure.
  function voiceOptionsHtml(list, cur) {
    const names = (list || []).map(String), want = cur == null ? '' : String(cur);
    const opt = n => `<option value="${esc(n)}"${n === want ? ' selected' : ''}>${esc(n)}</option>`;
    const groups = [['American English', n => n[0] === 'a'], ['British English', n => n[0] === 'b'], ['Other languages', n => n[0] !== 'a' && n[0] !== 'b']];
    return (want && !names.includes(want) ? opt(want) : '')
      + groups.map(([label, has]) => { const g = names.filter(has).sort(); return g.length ? `<optgroup label="${label}">${g.map(opt).join('')}</optgroup>` : ''; }).join('');
  }
  // GET /api/aloud/voices, asked each time Settings opens and never kept past it. The server lists them from the model's
  // voices file and starts no worker (2026-11-21). A failure is an empty list with its reason.
  async function aloudVoices() {
    const mine = aloud.voices = { list: null, why: null };
    let r;
    try { r = await api('/api/aloud/voices'); } catch (e) { r = { voices: [], why: aloudWhy(e) }; }
    if (aloud.voices !== mine) return;      // Settings was left (or opened again) meanwhile
    aloud.voices = { list: Array.isArray(r && r.voices) ? r.voices.map(String) : [], why: (r && r.why) || null };
    aloudSettingsDrawn();
  }
  // Play needs the voices: while they load, or when speech is not ready, it is disabled.
  function aloudSampleReady() { const v = aloud.voices; return !!(v && v.list && v.list.length); }
  // The server's sentence under the switch: switched on, what keeps Review aloud from running (GET /api/aloud's why); off,
  // what keeps speech from running, if anything (the voices' why), since "it is off" is what the switch already shows.
  function aloudSettingsWhy() {
    const i = aloud.info || {}, v = aloud.voices || {};
    return (i.enabled && i.why) || v.why || '';
  }
  // The reading voice's newest failure (GET /api/aloud's `error`), under the switch beside the sentence: it does not stop a
  // start, which is the retry; a worker call that succeeds clears it.
  function aloudSettingsError() {
    const err = aloud.info && aloud.info.error;
    return err ? 'The reading voice failed last time: ' + err : '';
  }
  // Under Listen for answers, with Review aloud on and the switch on (`on`, as drawn): what keeps it from listening (GET
  // /api/aloud's listen_why: the listening model missing, …; not when it is the sentence under Review aloud already), and the
  // listening model's newest failure. Nothing while either switch is off: that is what the switches already show.
  function aloudListenWhy(on) {
    const i = aloud.info || {};
    return on && i.enabled && i.listen_why && i.listen_why !== i.why ? String(i.listen_why) : '';
  }
  function aloudListenError(on) {
    const i = aloud.info || {};
    return on && i.enabled && i.ear_error ? 'Listening failed last time: ' + i.ear_error : '';
  }
  // Under Answer sentences with Claude, with the switch on (`on`, as drawn): why Claude cannot run on this machine today (GET
  // /api/aloud's sentences_why, the server's sentence), else nothing.
  function aloudSentencesWhy(on) {
    const i = aloud.info || {};
    return on && i.sentences_why ? String(i.sentences_why) : '';
  }
  // The voice field, the Play button, the sentence and Play's failure brought up to date in place: the list arrives seconds
  // after Settings is drawn, and a redraw of the panel would take what is being typed in another field.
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
    aloudTalkDraw();      // GET /api/aloud read again: Talk comes or goes with the assistant's switch
  }
  // Play: the server's sample sentence in `voice` (the picker's, saved or not, Review aloud on or off), played as a queue of
  // clips with no session. The audio is unlocked inside the tap, before anything is awaited; a second tap cuts the first and
  // plays the voice chosen now. A session live on this page owns the audio, so Play then does nothing (none is live in
  // Settings: leaving Review stops it).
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
  // Play could not play (a 400 or 503, a clip not fetched, a play refused): the server's sentence beside the button.
  function aloudSampleFailed(e) {
    ++aloud.seq;
    const a = aloudAudio(); if (a) a.pause();
    aloud.queue = []; aloud.sampleMsg = aloudWhy(e);
    aloudSettingsDrawn();
    if (e && e.status === 503) aloudInfo().then(aloudSettingsDrawn);      // the worker's failure under the switch
  }
  // Off Settings: a sample still playing stops (never a session's reading).
  function aloudSampleStop() {
    if (aloudOn() || aloud.sampleSeq !== aloud.seq) return;
    ++aloud.seq;
    const a = aloudAudio(); if (a) { a.onended = a.onerror = null; aloudUnwatch(a); a.pause(); }
    aloud.queue = [];
  }
  // Above the card: Back, where the review stands, the list, Next. On a phone Back and Next are in the bar at the bottom.
  function navHtml(v) {
    const c = v.counts || {};
    const where = rp.said ? `<b>${esc(rp.said)}</b>` : `${c.position ? `${c.position} of ${c.items}` : `${c.items} item${c.items === 1 ? '' : 's'}`} · ${c.left} left undecided${staged.size ? ` · ${staged.size} staged` : ''}${c.left ? ` · ~${Math.max(1, c.minutes_left || 1)} min` : ''}`;
    return `${spokenLineHtml(v)}<div class="rvtop"><button class="btn small rvb" data-opt="back" title="Back: the item before this one (← or [)">‹ Back</button><span class="rvpos">${where}</span>${aloudStartHtml()}`
      + `<button class="btn small" data-opt="list" aria-expanded="${!!ui.rvList}">List ${ui.rvList ? '▴' : '▾'}</button><button class="btn small rvn" data-opt="next" title="Next: leave this one undecided; it comes round again (→ or ])">Next ›</button></div>${aloudDeniedHtml()}${ui.rvList ? listHtml(v) : ''}`;
  }
  // The phone's row of moves, above the decisions in the bar at the bottom.
  function rvnavHtml(v) {
    const c = v.counts || {};
    return `<div class="rvnav"><button data-opt="back" aria-label="Back: the item before this one">‹</button><span>${rp.said ? esc(rp.said) : `${c.position ? `${c.position} of ${c.items} · ` : ''}${c.left} left`}</span><button data-opt="next" aria-label="Next: leave this one undecided">›</button></div>`;
  }
  // Every item of the pass with its state; a tap goes to it. Skipped ones come round again; settled ones are struck through.
  const RV_STATE = { waiting: '', passed: 'skipped', decided: 'staged', answered: 'answered', gone: 'settled' };
  function listHtml(v) {
    const rows = (v.list || []).map(r => {
      const front = r.key === v.cursor_key && v.state === 'item', gone = r.state === 'gone';
      const st = front ? 'in front' : r.state === 'decided' && r.staged ? r.staged : RV_STATE[r.state] || '';
      const mem = (r.members || []).map(m => `<span class="rvmem st-${esc(m.state)}"><span class="rvst">${esc(m.staged || RV_STATE[m.state] || '')}</span><span>${esc(m.name || '')}</span></span>`).join('');      // a group: each task's state
      return `<button class="rvrow st-${esc(r.state)}${front ? ' front' : ''}" data-opt="goto:${esc(r.key)}" ${gone || front ? 'disabled' : ''}><span class="rvst">${esc(st)}</span><span class="nm">${esc(r.name || '')}</span><span class="rvwhy">${esc(r.why || '')}${r.due ? ' · ' + esc(r.due) : ''}</span>${mem ? `<span class="rvmems">${mem}</span>` : ''}</button>`;
    }).join('');
    return `<div class="rvlist">${rows}<div class="rvlfoot"><span class="hint">Skipped items come round again, and stay in Review next time. Nothing is written until Apply.</span><button class="btn small" data-opt="end">Finish for now</button></div></div>`;
  }
  // What the tray decides on this task (the mirror: drawn at the click), and what is staged beside it; Take back.
  function stagedBannerHtml(entry) {
    const m = /^t:(\d+)$/.exec(entry.key); if (!m) return '';
    const id = +m[1], d = staged.get(id); if (!d) return '';
    const beside = [...staged].filter(([k, e]) => k !== id && e && e.task_id === id && e.op !== 'judge_evidence' && !e.deciding && !(tray.meta.get(k) || {}).decides).map(([, e]) => e.label).filter(Boolean);
    return `<div class="rvstaged"><span class="what"><b>Staged: ${esc(d.label || d.op)}</b>${beside.length ? ` · and ${esc(beside.join(', '))}` : ''}</span>${d.local ? '<span class="hint">staging…</span>' : ''}<button class="btn small" data-opt="undecide" ${d.local ? 'disabled' : ''}>Take back</button></div>`;
  }
  function taskItemHtml(entry, v) {
    const it = entry.item, primary = it.primary;
    const x = view(it.task);   // staged edits (a due date set on this card) show at once, not only after Apply
    const cls = REASON_CLS[primary] || (primary === 'last_call' ? 'crit' : primary === 'new' || primary === 'back' ? 'new' : 'warn');
    const note = ui.rvNotes[entry.key] || '';
    const edit = ui.rvEdit && isOpenRow(x.id);      // the card's editor (2026-11-18): the same one an opened task has
    const opts = reviewOptions(reviewCurrent());
    const DEC = { done: 'done', later: 'later', drop: 'drop' };
    const big = opts.filter(o => o.kind === 'decision').map(o => `<button class="${DEC[o.id] || ''}${recRing(entry, o.id) ? ' recd' : ''}" data-opt="${esc(o.id)}">${esc(o.label)}${o.key ? ` <kbd>${esc(o.key)}</kbd>` : ''}</button>`).join('');
    const later = opts.filter(o => o.kind === 'later').map(o => `<button class="btn small" data-opt="${esc(o.id)}">${esc(o.label)}</button>`).join('');
    return `<div class="review">
      ${navHtml(v)}
      <div class="card" data-id="${x.id}" data-key="${esc(entry.key)}">
        ${stagedBannerHtml(entry)}
        <div class="why ${cls}">${reasonText(it)}</div>
        ${evidenceLinesHtml(it)}
        <h2>${esc(x.name)}</h2>
        <div class="sub" data-rvsub="${x.id}">${reviewSubHtml(x)}</div>
        ${sinceHtml(it)}
        <p data-rvwhy="${x.id}">${esc(x.why_now || (x.score_reasons || []).join(' · '))}</p>${x.context && !edit ? `<p class="ctx ${ui.ctxOpen === x.id ? 'open' : ''}">${esc(x.context)}</p><button class="btn small more" data-ctx-more="${x.id}">${ui.ctxOpen === x.id ? 'Less' : 'More'}</button>` : ''}
        <div class="rvedit-bar"><button class="btn small" data-rv-edit aria-expanded="${edit}">${edit ? 'Close the editor' : '✎ Edit this task'}</button>${edit ? '' : '<span class="hint">name, text, date, project, effort, who, links</span>'}</div>
        ${edit ? rvEditHtml(x) : ''}
        ${recHtml(entry)}
        <textarea id="rv-note" rows="2" placeholder="${PHONE() ? 'Note · Done or Drop: the outcome · Keep or Later: added to the text' : `Optional note · Done or Drop: the outcome (up to ${OUTCOME_MAX} characters) · Keep or Later: added to the text`}">${esc(note)}</textarea>
        <div class="links">${x.source_link ? `<a href="${esc(x.source_link)}" target="_blank" rel="noopener">${x.source === 'Plaud' ? 'Plaud note' : 'Source'}</a>` : ''}</div>
        <div class="rvbar">${rvnavHtml(v)}<div class="big">${big}</div></div>
        <div class="later-menu ${ui.laterOpen ? 'on' : ''}"><span class="hint">Comes back on:</span>${later}<button class="btn small" data-opt="pickdate">📅 ${ui.datePick ? 'Hide date' : 'Pick a date…'}</button></div>
        ${ui.laterOpen && ui.datePick ? `<div class="remform datepick"><label for="rv-date" class="hint">Comes back on</label><input type="date" id="rv-date" min="${isoPlus(1)}" value="${isoPlus(1)}" aria-label="Pick a date"><button class="btn small primary" data-opt="until-date">Use this date</button></div>` : ''}
        ${(it.evidence || []).filter(e => e.change && !staged.has('e:' + e.id)).map(e => e.by === 'ripple' ? rippleLineHtml(e, x.id) : e.change.op === 'follow_thread' ? (suggestionStaged(e.id) ? '' : mailAboutHtml(e, x.id)) : `<div class="extra"><span class="chip">Planner suggests</span><span>${esc(e.label)}${e.reason ? ` <span class="hint" style="margin:0">— ${esc(e.reason)}</span>` : ''}</span><button class="btn small primary" data-opt="accept:${e.id}">Accept</button><button class="btn small" data-opt="dismiss:${e.id}">Dismiss</button></div>`).join('')}
        ${linkSuggestionsHtml(it)}
        <div class="extra"><button class="btn small" data-opt="pin" aria-pressed="${!!x.top_rank}">${x.top_rank ? '★ On Top · unpin' : '★ Pin to Top'}</button><button class="btn small" data-opt="longterm" aria-pressed="${!!x.longterm}">${x.longterm ? 'Long-term · clear' : 'Mark long-term (never fades)'}</button>${dueForm(x.id, x.due, x.hard)}${planFormHtml(x.id, x.planned)}${reminderForm(x.id)}</div>
        ${reviewPlaceHtml(x.id)}
        ${sayHtml(entry)}
      </div>
      <div class="note">Next leaves an item undecided: it comes round again after the last, and is in Review next time. Keep = no change; the item will not be asked about again until something changes. Later = hidden until the date you pick, then back in Review and Today. Decisions stage into the tray; Apply writes them all at once.</div></div>`;
  }
  // A group of alike new tasks (2d): where they came from, one row per task (its chips; Done, Drop, Later, Open; a task
  // decided by itself shows its decision with Undo), the suggested answer, and in the bar Keep all (or Keep the other n)
  // and One by one. No note box: a note belongs to one task (Open it).
  function groupItemHtml(entry, v) {
    const it = entry.item || {}, ms = it.members || [];
    const opts = reviewOptions(reviewCurrent()), ka = opts.find(o => o.id === 'keep_all');
    const big = (ka ? `<button class="done${recRing(entry, 'keep_all') ? ' recd' : ''}" data-opt="keep_all">${esc(ka.label)} <kbd>k</kbd></button>` : '')
      + `<button data-opt="one_by_one">One by one</button>`;
    return `<div class="review">
      ${navHtml(v)}
      <div class="card group" data-key="${esc(entry.key)}">
        <div class="why new">${esc(it.why || '')}${it.from_words ? ` · <b>${esc(it.from_words)}</b>` : ''}</div>
        <h2>${esc(it.label || '')}</h2>
        <div class="gmembers">${ms.map(m => groupRowHtml(m, entry)).join('')}</div>
        ${recHtml(entry)}
        <div class="rvbar">${rvnavHtml(v)}<div class="big ${ka ? 'two' : 'one'}">${big}</div></div>
        ${sayHtml(entry)}
      </div>
      <div class="note">Keep all keeps every task here not yet decided, each as its own staged change (Undo takes back one). Done, Drop and Later decide one task; Open takes it out of the group to look at it alone; One by one puts every task in the group's place.</div></div>`;
  }
  // One task of a group: its name and chips, then what is staged for it (drawn at the click from the tray) with Undo, or
  // its small decisions. Later opens the server's three days for that task.
  function groupRowHtml(m, entry) {
    const t = m.task || {}, id = t.id, d = fmtDue(t.due), sd = id != null ? staged.get(id) : null;
    const chips = `<span class="chip proj">${esc(t.project || '—')}</span>${d ? `<span class="chip due ${d.days < 0 ? 'crit' : ''} ${t.hard ? 'hard' : ''}">${d.label}</span>` : '<span class="chip">no date</span>'}<span class="chip eff">${esc(t.effort || '?')}</span>`;
    const head = `<div class="gm-name"><a class="code" href="/t/${id}" data-open-task="${id}">Task-${id}</a> ${esc(t.name || '')}</div><div class="sub">${chips}</div>`;
    if (m.state === 'gone') return `<div class="gm gone">${head}<div class="gm-st"><span class="hint">settled elsewhere</span></div></div>`;
    if (m.applied || sd) return `<div class="gm decided">${head}<div class="gm-st"><span class="chip new">${esc(m.applied ? m.staged || 'applied' : sd.label || sd.op || 'staged')}</span>${m.applied ? '' : `<button class="btn small" data-opt="takeback:${esc(m.key)}" ${sd.local ? 'disabled' : ''}>Undo</button>`}</div></div>`;
    const later = ui.rvMemberLater === m.key ? `<div class="gm-later"><span class="hint">Comes back on:</span>${(entry.later_choices || []).map(c => `<button class="btn small" data-opt="member:${esc(m.key)}:until:${esc(c.id)}">${esc(c.label)}</button>`).join('')}</div>` : '';
    const b = (w, words) => `<button class="btn small${w === 'later' && ui.rvMemberLater === m.key ? ' on' : ''}" data-opt="member:${esc(m.key)}:${w}">${words}</button>`;
    return `<div class="gm">${head}<div class="gm-acts">${b('done', 'Done')}${b('drop', 'Drop')}${b('later', 'Later')}${b('open', 'Open')}</div>${later}</div>`;
  }
  // An item that left the queue while it was in front (applied, closed or answered elsewhere): why, and Next.
  function settledHtml(entry, v) {
    const it = entry.item || {}, name = (it.task && it.task.name) || it.name || it.label || '';
    return `<div class="review">${navHtml(v)}<div class="card settled" data-key="${esc(entry.key)}"><div class="why ok">This one is settled</div><h2>${esc(name)}</h2><p>${esc(entry.settled)}</p>${sayHtml(entry)}`
      + `<div class="rvbar">${rvnavHtml(v)}<div class="big one"><button data-opt="next">Next ›</button></div></div></div></div>`;
  }
  // The pause after "Items per sitting": keep going, apply what is staged and stop, or finish for now.
  function checkpointHtml(v) {
    const c = v.counts || {}, n = staged.size;
    return `<div class="review">${spokenLineHtml(v)}<div class="finish rvcheck"><h2>${(v.checkpoint || {}).looked} looked at · ${c.left} left undecided</h2>`
      + `<p>Keep going, or stop here: what is left stays in Review for next time${n ? `, and Apply writes the ${n} staged change${n === 1 ? '' : 's'}` : ''}.</p>`
      + `<p class="rvacts"><button class="btn primary" data-opt="continue">Keep going</button>${n ? `<button class="btn" data-opt="apply-stop">Apply ${n} and stop</button>` : ''}<button class="btn" data-opt="end">Finish for now</button></p></div></div>`;
  }
  // Everything looked at: Apply, what was decided (Go to, Take back), look again from the start.
  function endHtml(v) {
    const list = v.list || [], shown = list.filter(r => r.state !== 'gone');
    if (v.state === 'empty' || !shown.length) return `<div class="review"><div class="finish"><h2>Nothing to review.</h2><p class="hint">Review gathers what needs a decision: soft dates that slipped, new tasks, backlog about to fade, and suggestions from the inputs you switch on.</p></div></div>`;
    const done = shown.filter(r => r.state === 'decided' || r.state === 'answered'), n = staged.size;
    return `<div class="review">${spokenLineHtml(v)}<div class="finish"><h2>All ${shown.length} looked at.</h2><p>${n ? `${n} change${n === 1 ? '' : 's'} staged. Apply writes them as one batch, and History can undo it.` : 'Nothing is staged.'}</p>`
      + `<p class="rvacts">${n ? `<button class="btn primary" data-opt="apply">Apply ${n}</button>` : ''}<button class="btn" data-opt="goto:${esc(shown[0].key)}">Look again from the start</button><button class="btn" data-opt="end">Finish for now</button></p></div>`
      + `${done.length ? `<div class="sgstaged-list"><div class="hint">Decided in this review</div>${done.map(stagedRowHtml).join('')}</div>` : ''}</div>`;
  }
  function stagedRowHtml(r) {
    return `<div class="sgstaged"><span class="chip ${r.state === 'decided' ? 'new' : ''}">${esc(r.staged || (r.state === 'answered' ? 'answered' : 'staged'))}</span><span class="nm">${esc(r.name || '')}</span>`
      + `<button class="btn small" data-opt="goto:${esc(r.key)}">Go to</button>${r.state === 'decided' && !r.applied && r.kind !== 'group' ? `<button class="btn small" data-opt="takeback:${esc(r.key)}">Take back</button>` : ''}</div>`;
  }
  // The pass ended here: applied with nothing left, or Finish for now. What is left stays in Review; the tray keeps what is staged.
  function finishedHtml() {
    const f = rp.finished || {}, n = staged.size;
    const head = f.why === 'applied' ? 'Applied. Nothing is left to decide.' : f.why === 'elsewhere' ? 'This review was finished on another device.' : 'Review finished for now.';
    const left = f.why !== 'applied' && f.left ? `${f.left} left undecided: they stay in Review for next time. ` : '';
    return `<div class="review"><div class="finish"><h2>${head}</h2><p>${left}${n ? `${n} staged change${n === 1 ? ' waits' : 's wait'} in the tray.` : ''}</p><p class="rvacts"><button class="btn" data-opt="restart">Start again</button></p></div></div>`;
  }
  // A planner create with no task behind it: one card, Create or Dismiss (the dismissal is a batch
  // change like any other, so the Log tab undoes it).
  // A suggestion card whose Create or Dismiss is staged (the tray's row `entry`): its name, what is staged, and Take back.
  function sgStagedHtml(card, entry) {
    const e = entry || {}, create = e.op === 'create_suggestion', over = ((((e.fields || {}).draft || {}).fields) || {}).name;      // a name the staged draft changed
    const name = over || (draft.sg[card.id] || sgBase(card)).name, what = create ? 'Create staged' : 'Dismissal staged';
    return `<div class="sgstaged" data-sgstaged="${card.id}"><span class="chip ${create ? 'new' : ''}">${what}</span><span class="nm">${esc(name)}</span>`
      + `${e.local ? '<span class="hint">staging…</span>' : trayFromWords('e:' + card.id) ? `<span class="hint">${esc(trayFromWords('e:' + card.id).replace(/^ · /, ''))}</span>` : ''}`
      + `<button class="btn small" data-opt="takeback:s:${card.id}" ${e.local ? 'disabled' : ''}>Take back</button></div>`;
  }
  // A follow-up on Review (task stats 1f): the question about a finished or dropped task, its answers as buttons in a grid, Not sure and
  // Skip for now in the bar. What is staged is the tray's row under the item's key; the rule on the server is the only thing that decides.
  function followItemHtml(entry, v) {
    const it = entry.item || {}, kind = it.followup === 'dropped' ? 'dropped' : 'took', about = it.about || {}, st = staged.get(entry.key);
    if (it.followup === 'tag') return followTagHtml(entry, v);
    const day = about.closed_on ? (kind === 'took' ? FOLLOW_WORD.done : FOLLOW_WORD.droppedOn).replace('{day}', dayWords(about.closed_on)) : '';
    const answers = (entry.options || []).filter(o => o.id !== 'unsure' && o.id !== 'undecide').map(o => `<button class="btn" data-opt="${esc(o.id)}">${esc(o.label)}</button>`).join('');
    const banner = st ? `<div class="rvstaged"><span class="what"><b>${esc(FOLLOW_WORD.staged.replace('{what}', st.label || st.op))}</b></span>${st.local ? '<span class="hint">staging…</span>' : ''}<button class="btn small" data-opt="undecide" ${st.local ? 'disabled' : ''}>${esc(FOLLOW_WORD.takeBack)}</button></div>` : '';
    return `<div class="review">
      ${navHtml(v)}
      <div class="card fcard" data-key="${esc(entry.key)}">
        ${banner}
        <div class="why new">${esc(FOLLOW_WORD[kind])}${about.project ? ' · ' + esc(about.project) : ''}</div>
        <h2><a href="/t/${+about.id}" data-open-task="${+about.id}">${esc(about.name || '')}</a></h2>
        ${day ? `<p class="hint">${esc(day)}</p>` : ''}
        ${followTaskToggleHtml(entry.key)}
        <p class="fq">${esc(kind === 'took' ? FOLLOW_WORD.qTook : FOLLOW_WORD.qDropped)}</p>
        <div class="fanswers">${answers}</div>
        ${followTaskHtml(entry)}
        ${sayHtml(entry)}
        <div class="rvbar">${rvnavHtml(v)}<div class="big two"><button class="btn" data-opt="unsure">${esc(TIME_WORD.unsure)}</button><button class="btn" data-opt="next">${esc(FOLLOW_WORD.skip)}</button></div></div>
      </div>
      <div class="note">${esc(FOLLOW_WORD.note)}</div>
    </div>`;
  }
  // A tag question on Review (task stats 1t): the follow-up card's frame (the head line with the project, the name as a link, the day,
  // Show the task, Not sure and Skip for now in the bar), what Factotum filed the task as, Right and Not right. On a kind of work Not right
  // is a toggle (data-fkinds: wired in wire(), no Review option, no press) that opens the kinds as chips, the filed one left out; a chip
  // is the answer. On a signal Not right is the answer. On "nothing fits" the chips and None of them show at once. Every answer is an
  // option the server offered; every name is his config's, drawn through esc.
  function followTagHtml(entry, v) {
    const it = entry.item || {}, about = it.about || {}, a = it.asks || {}, st = staged.get(entry.key), key = entry.key;
    const opts = entry.options || [], opt = id => opts.find(o => o.id === id);
    const signal = a.list === 'signal', nothing = !signal && a.key == null;
    const day = about.closed_on ? FOLLOW_WORD.done.replace('{day}', dayWords(about.closed_on)) : '';
    const filed = signal ? FOLLOW_WORD.marked.replace('{signal}', () => String(a.name || a.key || ''))
      : nothing ? FOLLOW_WORD.noKind : FOLLOW_WORD.filed.replace('{kind}', () => String(a.name || a.key || ''));
    const btn = (o, cls) => o ? `<button class="${cls}" data-opt="${esc(o.id)}">${esc(o.label)}</button>` : '';
    const chips = opts.filter(o => o && o.named && String(o.id).startsWith('kind:') && !(a.key != null && o.id === 'kind:' + a.key));
    const open = nothing || followKindsOpen(key), toggle = !signal && !nothing && chips.length > 0;
    const answers = nothing ? '' : btn(opt('right'), 'btn') + (signal ? btn(opt('not_right'), 'btn')
      : toggle ? `<button class="btn" data-fkinds="${esc(key)}" aria-expanded="${open}">${esc(FOLLOW_WORD.notRight)}</button>` : '');
    const kinds = open && (chips.length || opt('none')) ? `<div class="fkinds" role="group" aria-label="${esc(FOLLOW_WORD.qWhich)}">${nothing ? '' : `<p class="hint">${esc(FOLLOW_WORD.qWhich)}</p>`}${chips.map(o => btn(o, 'chip')).join('')}${btn(opt('none'), 'chip fnone')}</div>` : '';
    const banner = st ? `<div class="rvstaged"><span class="what"><b>${esc(FOLLOW_WORD.staged.replace('{what}', () => st.label || st.op))}</b></span>${st.local ? '<span class="hint">staging…</span>' : ''}<button class="btn small" data-opt="undecide" ${st.local ? 'disabled' : ''}>${esc(FOLLOW_WORD.takeBack)}</button></div>` : '';
    return `<div class="review">
      ${navHtml(v)}
      <div class="card fcard ftag" data-key="${esc(key)}">
        ${banner}
        <div class="why new">${esc(FOLLOW_WORD.tag)}${about.project ? ' · ' + esc(about.project) : ''}</div>
        <h2><a href="/t/${+about.id}" data-open-task="${+about.id}">${esc(about.name || '')}</a></h2>
        ${day ? `<p class="hint">${esc(day)}</p>` : ''}
        ${followTaskToggleHtml(key)}
        <p class="ffiled">${esc(filed)}</p>
        <p class="fq">${esc(nothing ? FOLLOW_WORD.qWhich : FOLLOW_WORD.qTag)}</p>
        ${answers ? `<div class="fanswers">${answers}</div>` : ''}
        ${kinds}
        ${followTaskHtml(entry)}
        ${sayHtml(entry)}
        <div class="rvbar">${rvnavHtml(v)}<div class="big two"><button class="btn" data-opt="unsure">${esc(TIME_WORD.unsure)}</button><button class="btn" data-opt="next">${esc(FOLLOW_WORD.skip)}</button></div></div>
      </div>
      <div class="note">${esc(FOLLOW_WORD.note)}</div>
    </div>`;
  }
  // A tag question's kinds are open for one item key while that item stays in front (ui.fKinds, as ui.fTask): another item drawn closes them.
  function followKindsOpen(key) {
    const f = ui.fKinds;
    return !!f && f.key === String(key) && f.at === rp.drawnAt;
  }
  // The Not right toggle's tap on a kind of work: the kinds shown or hidden, nothing sent (no Review option, never a press).
  function followKindsToggle(key) {
    ui.fKinds = followKindsOpen(key) ? null : { key: String(key), at: rp.drawnAt };
    render();
    if (ui.fKinds) followKindsReveal();
  }
  // On a phone, the opened kinds are scrolled above Review's bar at the bottom, never behind it.
  function followKindsReveal() {
    if (!PHONE()) return;
    const box = document.querySelector('#panel .review .card .fkinds'); if (!box) return;
    const big = document.querySelector('#panel .review .card .rvbar');
    const b = big && big.getClientRects().length ? big.getBoundingClientRect() : null;
    const over = box.getBoundingClientRect().bottom - ((b && b.height ? b.top : innerHeight) - 8);
    if (over > 0) window.scrollBy(0, over);
  }
  // A follow-up's task in full, read-only, inside its card (2026-11-27, the owner's request): "Show the task" under the title opens,
  // below the question and the answers, what an opened task shows (Where this stands, the task's own payload's linked tasks and
  // where it came from, the facts with its score and why, History with no Undo and no Earlier), drawn by the opened task's own
  // functions from GET /api/tasks/<id> read with `peek` (as Review's editor reads it), kept in detailCache. Nothing here writes.
  // Open for one item key while that item stays in front: ui.fTask holds the key and rp.drawnAt, so another item drawn closes it.
  function followTaskOpen(key) {
    const f = ui.fTask;
    return !!f && f.key === key && f.at === rp.drawnAt;
  }
  // The control under a follow-up's title (data-ftask: wired in wire(), never a Review option, so it is no press).
  function followTaskToggleHtml(key) {
    const open = followTaskOpen(key);
    return `<p class="ftask"><button class="linkish" data-ftask="${esc(key)}" aria-expanded="${open}">${esc(open ? FOLLOW_WORD.hideTask : FOLLOW_WORD.showTask)}</button></p>`;
  }
  // The details of the task a follow-up asks about, when open; nothing when closed.
  function followTaskHtml(entry) {
    if (!followTaskOpen(entry.key)) return '';
    const id = +((entry.item || {}).about || {}).id, d = detailCache.get(id);
    if (!Number.isInteger(id) || !d) return `<div class="fdetails" data-fdetail="${id}"><p class="hint">${esc(FOLLOW_WORD.loadingTask)}</p></div>`;
    if (d.missing || d.failed) return `<div class="fdetails" data-fdetail="${id}"><p class="hint">${esc(FOLLOW_WORD.failedTask.replace('{why}', d.missing ? '404' : d.failed))}</p></div>`;
    const hist = historyHtml(id).replace(/<button class="btn small" data-hist-(?:undo|more)="[^"]*">[^<]*<\/button>/g, '');
    return `<div class="details fdetails" data-fdetail="${id}"><div class="dgrid"><div class="dcol">${whereHtml(d)}<div data-dlinks="${id}">${detailAsyncHtml(id, true)}</div>${factsHtml(d)}</div>
      <div class="dcol">${hist}</div></div></div>`;
  }
  // The toggle's tap: open (the task read with `peek` when it is not held, or held from before a load) or close, then drawn.
  function followTaskToggle(key) {
    if (followTaskOpen(key)) { ui.fTask = null; render(); return; }
    const m = /^f:(?:took|dropped|tag):(\d+)$/.exec(String(key)); if (!m) return;
    const id = +m[1], d = detailCache.get(id);
    ui.fTask = { key, at: rp.drawnAt };
    if (d && (d.failed || d.missing)) detailCache.delete(id);      // asked again: Loading until it answers
    if ((!d || d.stale || d.failed || d.missing) && !detailBusy.has(id)) loadDetail(id, undefined, true);
    render();
  }
  function cardItemHtml(entry, v) {
    const sg = entry.item, st = staged.get('e:' + sg.id);
    const slack = sg.kind === 'slack_mention', mail = sg.mail, f = sg.fields || {}, rip = !slack && !mail && sg.by === 'ripple';
    const link = slack && f.source_link;
    const d = sgDraft(sg), edit = ui.rvEdit;
    const day = iso => new Date(iso.length > 10 && !/[zZ+]/.test(iso.slice(10)) ? iso + 'Z' : iso).toLocaleDateString([], { weekday: 'short', month: 'short', day: 'numeric' });
    return `<div class="review">
      ${navHtml(v)}
      <div class="card" data-sugg="${sg.id}" data-key="${esc(entry.key)}">
        ${st ? sgStagedHtml(sg, st) : ''}
        <div class="why ${rip ? 'chg' : 'new'}">${slack ? 'Mentioned in Slack' : mail ? 'From your mail' : rip ? 'Ripple suggests' : 'Planner suggests'}</div>
        <h2>${esc(d.name)}</h2>
        <div class="sub" data-sgsub="${sg.id}">${sgSubHtml(sg, d)}</div>
        ${edit ? '' : d.links.map(l => `<div class="sg-link">Will be ${l.kind === 'waits_on' ? 'waiting on' : 'a step of'} <a href="/t/${l.other}" data-open-task="${l.other}">Task-${l.other}</a>${l.other_name ? ' ' + esc(l.other_name) : ''}</div>`).join('')}
        ${!edit && d.context ? `<p>${esc(d.context)}</p>` : ''}
        ${sg.reason && sg.reason !== d.context ? `<p class="ctx">${esc(sg.reason)}</p>` : ''}
        ${mail ? `<p class="hint from">✉ ${esc(mail.sender || '')} · “${esc(mail.subject || '')}”${mail.at ? ' · ' + day(String(mail.at)) : ''}${mail.account ? ` · to ${esc(mail.account)}` : ''}</p>` : ''}
        <p class="hint">${sg.at && !mail ? (slack ? 'Posted ' : 'Suggested ') + new Date(sg.at).toLocaleDateString([], { month: 'short', day: 'numeric' }) : ''}${slack && d.project ? ` · files under ${esc(d.project)}` : ''}</p>
        ${link ? `<div class="links"><a href="${esc(link)}" target="_blank" rel="noopener">Open in Slack</a></div>` : ''}
        <div class="rvedit-bar"><button class="btn small" data-rv-edit aria-expanded="${edit}">${edit ? 'Close the editor' : '✎ Edit before creating'}</button>${edit ? '' : '<span class="hint">name, text, date, project, effort, who, links</span>'}</div>
        ${edit ? sgFormHtml(sg, d) : ''}
        <div data-sgstate="${sg.id}">${sgStateHtml(sg)}</div>
        ${recHtml(entry)}
        <div class="rvbar">${rvnavHtml(v)}<div class="big two"><button class="done${recRing(entry, 'create') ? ' recd' : ''}" data-opt="create">Create task</button><button class="drop${recRing(entry, 'dismiss') ? ' recd' : ''}" data-opt="dismiss">Dismiss</button></div></div>
        ${mail ? `<div class="extra"><button class="btn small" data-sugg-open="${sg.id}">✉ Show the message in Mailbird</button></div>` : ''}
        ${sgPlaceHtml(sg.id)}
        ${sayHtml(entry)}
      </div>
      <div class="note">${mail ? 'Create makes an open task (source Mail) linked to this thread, so a reply or a message you send is noticed from then on. ' : `Create makes an open task (source ${slack ? 'Slack, the message linked' : rip ? 'Ripple: suggested after a linked task changed' : 'Planner'}) that shows as New in Review; `}Create and Dismiss stage into the tray; Apply writes them, and the Log tab undoes them.</div></div>`;
  }
  // ---------- Review: a suggestion card is a draft (2026-11-18) ----------
  // No task exists until Create, so nothing here stages: the card holds a draft (draft.sg[<evidence id>]) that starts
  // as what Create would make and is changed by hand in the card's editor, or by its conversation (origin
  // `suggestion`: a reply's `create` is the revised draft, taken over with "Use on this card"). Create sends the
  // draft only when it differs from the suggestion; the server lays it over the card's own fields in the one batch.
  const sgCard = id => { const v = rp.view; for (const e of v ? [v.current, v.ahead] : []) if (e && e.kind === 'card' && e.item && e.item.id === id && e.item.fields !== undefined) return e.item; return null; };      // the card drawn (or about to be)
  function sgBase(sg) {
    const f = sg.fields || {};
    return { name: String(f.name || sg.label || '').replace(/^create:\s*/i, ''), context: String(f.context || sg.reason || ''), project: f.project || '', effort: f.effort || '',
      due: f.due ? String(f.due).slice(0, 16) : '', hard: !!(f.hard && f.due), who: String(f.waiting_on || f.counterpart || ''), kind: f.waiting_on ? 'waiting' : 'for',
      links: (sg.links || []).map(l => ({ kind: l.kind, other: l.other, other_name: l.other_name || '' })) };
  }
  function sgDraft(sg) {
    if (!draft.sg[sg.id]) { const b = sgBase(sg); draft.sg[sg.id] = Object.assign(b, { base: JSON.stringify(b) }); }
    return draft.sg[sg.id];
  }
  function sgDirty(sg) { const d = draft.sg[sg.id]; if (!d) return false; const { base, ...now } = d; return JSON.stringify(now) !== base; }
  // The draft as the server takes it: `create` for Create's body, `draft` for a turn of the card's conversation.
  function sgBody(d) {
    const who = d.who.trim() || null;
    const fields = { name: d.name.trim(), context: d.context.trim(), project: d.project || null, effort: d.effort || null, due: d.due || null, hard: !!(d.hard && d.due),
      counterpart: d.kind === 'for' ? who : null, waiting_on: d.kind === 'waiting' ? who : null };
    const links = d.links.map(l => ({ kind: l.kind, other: l.other }));
    return { create: { fields, links }, draft: Object.assign({}, fields, { links }) };
  }
  // What Create would make, as chips, so the decision is about the task and not only its title.
  function sgSubHtml(sg, d) {
    const due = d.due ? fmtDue(d.due) : null;
    return [d.who ? `<span class="chip" title="${d.kind === 'waiting' ? 'Who you are waiting on' : 'The task\'s counterpart. A task named “Reply to …” closes itself when you answer in this thread; for anything else the planner reads what you sent.'}">${d.kind === 'waiting' ? 'waiting on' : '↩'} ${esc(d.who)}</span>` : '',
      d.project ? `<span class="chip proj">${esc(d.project)}</span>` : '', due ? `<span class="chip due ${d.hard ? 'hard' : ''}">${due.label}${d.hard ? ' · hard' : ''}</span>` : (sg.mail ? '<span class="chip">no date</span>' : ''),
      d.effort ? `<span class="chip eff">${esc(d.effort)}</span>` : ''].join('');
  }
  function sgStateHtml(sg) {
    return sgDirty(sg) ? `<div class="edstaged"><span class="edwords"><b>Edited.</b> Create task makes it as it stands here.</span><button class="btn small" data-sg-reset="${sg.id}">Back to the suggestion</button></div>` : '';
  }
  function sgFormHtml(sg, d) {
    const id = sg.id, day = d.due ? d.due.slice(0, 10) : '';
    const projects = (data.projects || []).slice(); if (d.project && !projects.includes(d.project)) projects.push(d.project);
    const field = (label, inner) => `<label class="edf"><span class="edl">${label}</span>${inner}</label>`;
    const links = d.links.map((l, i) => `<div class="lkrow"><span class="sg-link">Will be ${l.kind === 'waits_on' ? 'waiting on' : 'a step of'} <a href="/t/${l.other}" data-open-task="${l.other}">Task-${l.other}</a>${l.other_name ? ' ' + esc(l.other_name) : ''}</span><button class="btn small rm" data-sg-unlink="${i}">Remove</button></div>`).join('');
    let pick = '';
    if (ui.sgLinkFor === id) {
      pick = pickerHtml('sglink', { placeholder: 'Link a task: a number, or a few words', closed: false, exclude: new Set(d.links.map(l => l.other)) });
      if (ui.sgLinkHit != null) {
        const h = sheetHitInfo(ui.sgLinkHit);
        pick += `<div class="lkhit"><span class="code">Task-${h.id}</span> <span class="nm">${esc(h.name)}</span>${statusChip(h)}</div>
          <div class="lkchoice"><span class="lkthis">The new task…</span><button class="btn small" data-sg-link-as="part_of">is a step of it</button><button class="btn small" data-sg-link-as="waits_on">waits on it</button></div>`;
      }
    }
    return `<section class="editor sgform" data-sgform="${id}">
      ${field('Name', `<input id="sg-name-${id}" class="edname" type="text" autocomplete="off" enterkeyhint="done" maxlength="80" value="${esc(d.name)}">`)}
      ${field('What it is about', `<textarea id="sg-context-${id}" class="grow" rows="3">${esc(d.context)}</textarea>`)}
      <div class="row2">
        ${field('Due', `<input id="sg-due-${id}" type="date" value="${esc(day)}">`)}
        <label class="edhard"><input type="checkbox" id="sg-hard-${id}" ${d.hard && day ? 'checked' : ''} ${day ? '' : 'disabled'}>Hard deadline: something breaks if this is late</label>
      </div>
      <div class="row2">
        ${field('Project', `<select id="sg-project-${id}"><option value="">No project</option>${projects.map(q => `<option value="${esc(q)}" ${q === d.project ? 'selected' : ''}>${esc(q)}</option>`).join('')}</select>`)}
        <div class="edf"><span class="edl" id="sg-effl-${id}">Effort</span><div class="edeff" role="group" aria-labelledby="sg-effl-${id}">${EFFORTS.map(v => `<button type="button" data-sg-effort="${id}" data-v="${v}" aria-pressed="${d.effort === v}">${v}</button>`).join('')}</div></div>
      </div>
      <div class="edf"><label class="edl" for="sg-who-${id}">Who is this for, or who are you waiting on</label>
        <div class="edwho"><select id="sg-whokind-${id}" aria-label="Is this task for them, or are you waiting on them">${[['for', 'is for'], ['waiting', 'waiting on']].map(([v, l]) => `<option value="${v}" ${v === d.kind ? 'selected' : ''}>${l}</option>`).join('')}</select><input id="sg-who-${id}" type="text" autocomplete="off" enterkeyhint="done" value="${esc(d.who)}"></div></div>
      <div class="edf sglinks"><span class="edl">Links</span>${links || '<span class="hint" style="margin:0">None: the task will stand on its own.</span>'}
        <div><button class="btn small" data-sg-link-open="${id}" aria-expanded="${ui.sgLinkFor === id}">Link a task</button></div>${pick ? `<div class="linkpick">${pick}</div>` : ''}</div>
    </section>`;
  }
  // The card's conversation, at the bottom of the card: it is told the draft as it stands at each turn.
  function sgPlaceHtml(id) {
    if (draft.askSgFor !== id) { draft.askSg = ''; draft.askSgFor = id; }
    const pl = placeOf('suggestion', id);
    if (!pl.loaded) loadPlace(pl);
    return placeHtml(pl, { decision: false, title: 'Ask Claude to change this draft', hint: 'nothing is created until you press Create task',
      box: { id: 'sg-ask', key: 'askSg', first: 'Say what to change, e.g. “a shorter name, under Personal, due Friday”', next: 'Ask for another change' } });
  }
  // A reply's `create` taken over by the card: each field it carries replaces the draft's.
  function useOnCard(pl, mid, i) {
    const pr = proposalsOf(mid)[i], sg = sgCard(pl.card_id); if (!pr || !sg) return;
    const f = pr.fields || {}, d = sgDraft(sg);
    if ('name' in f) d.name = String(f.name || '');
    if ('context' in f) d.context = String(f.context || '');
    if ('project' in f) d.project = f.project || '';
    if ('effort' in f) d.effort = f.effort || '';
    if ('due' in f) d.due = f.due ? String(f.due).slice(0, 16) : '';
    if ('hard' in f || 'due' in f) d.hard = !!(('hard' in f ? f.hard : d.hard) && d.due);
    if ('waiting_on' in f || 'counterpart' in f) { d.kind = f.waiting_on ? 'waiting' : 'for'; d.who = String(f.waiting_on || f.counterpart || ''); }
    if (Array.isArray(f.links)) d.links = f.links.filter(l => l && Number.isInteger(l.other)).map(l => ({ kind: l.kind, other: l.other, other_name: ((pl.named || {})[l.other] || nameOf(l.other) || {}).name || '' }));
    render();
    toast('The card holds this draft now · check it, then Create task');
  }
  // What shows the draft outside its fields, redrawn in place (the fields keep the focus): the name, the chips, the
  // Edited line, and the fields that follow others (hard needs a date; the effort taps).
  function sgRefresh(id) {
    const sg = sgCard(id), card = document.querySelector(`#panel .card[data-sugg="${id}"]`); if (!sg || !card) return;
    const d = sgDraft(sg), h = card.querySelector('h2'); if (h) h.textContent = d.name;
    afterPress('sg:' + id, () => {
      const sub = card.querySelector('[data-sgsub]'); if (sub) patchHtml(sub, sgSubHtml(sg, d), () => {});
      const st = card.querySelector('[data-sgstate]');
      if (st && !!st.firstChild !== sgDirty(sg)) { st.innerHTML = sgStateHtml(sg); wireSgReset(st); }
      const hard = card.querySelector(`#sg-hard-${id}`); if (hard) { hard.disabled = !d.due; hard.checked = !!(d.hard && d.due); }
      card.querySelectorAll('[data-sg-effort]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.v === d.effort)));
    });
  }
  function wireSgReset(root) {
    root.querySelectorAll('[data-sg-reset]').forEach(b => b.onclick = () => { delete draft.sg[+b.dataset.sgReset]; ui.sgLinkFor = ui.sgLinkHit = null; render(); });
  }
  function wireSuggestion(panel) {
    panel.querySelectorAll('[data-rv-edit]').forEach(b => b.onclick = () => {
      ui.rvEdit = !ui.rvEdit; try { localStorage.setItem('factotum.rvedit', ui.rvEdit ? '1' : '0'); } catch (_) {}
      if (!ui.rvEdit) ui.linkFor = ui.linkHit = ui.sgLinkFor = ui.sgLinkHit = ui.mergeFor = null;
      render();
    });
    wireSgReset(panel);
    panel.querySelectorAll('[data-sgform]').forEach(form => {
      const id = +form.dataset.sgform, sg = sgCard(id); if (!sg) return;
      const d = sgDraft(sg), $ = k => form.querySelector(`#sg-${k}-${id}`);
      for (const k of ['name', 'context', 'who']) {
        const el = $(k);
        el.oninput = () => { d[k] = el.value; if (el.tagName === 'TEXTAREA') grow(el); sgRefresh(id); };
        el.addEventListener('keydown', e => { if (e.key !== 'Escape') e.stopPropagation(); });
      }
      const due = $('due'), proj = $('project'), kind = $('whokind'), hard = $('hard');
      due.onchange = due.onblur = () => { if (d.due.slice(0, 10) === due.value) return; d.due = due.value; if (!d.due) d.hard = false; sgRefresh(id); };
      due.addEventListener('keydown', e => e.stopPropagation());
      proj.onchange = () => { d.project = proj.value; sgRefresh(id); };
      kind.onchange = () => { d.kind = kind.value; sgRefresh(id); };
      hard.onchange = () => { d.hard = hard.checked; sgRefresh(id); };
      form.querySelectorAll('[data-sg-effort]').forEach(b => b.onclick = () => { d.effort = d.effort === b.dataset.v ? '' : b.dataset.v; sgRefresh(id); });
      form.querySelectorAll('[data-sg-unlink]').forEach(b => b.onclick = () => { d.links.splice(+b.dataset.sgUnlink, 1); render(); });
      form.querySelectorAll('[data-sg-link-open]').forEach(b => b.onclick = () => {
        const open = ui.sgLinkFor !== id;
        ui.sgLinkFor = open ? id : null; ui.sgLinkHit = null; draft.picks.sglink = '';
        render();
        const el = open && document.getElementById('pick-sglink'); if (el) el.focus({ preventScroll: true });
      });
      form.querySelectorAll('[data-sg-link-as]').forEach(b => b.onclick = () => {
        const other = ui.sgLinkHit; if (other == null) return;
        d.links.push({ kind: b.dataset.sgLinkAs, other, other_name: sheetHitInfo(other).name || '' });
        ui.sgLinkFor = ui.sgLinkHit = null;
        render();
      });
    });
  }
  function stageJudge(evidenceId, taskId, verdict, label) { stageExtra('e:' + evidenceId, taskId, 'judge_evidence', { evidence_id: evidenceId, verdict }, label); }

  // ---------- ripples (stage 5): Review ----------
  // "Since you last looked": what the linked tasks did, then what the ripple did to this task's text,
  // with See what changed (before / after, as History shows a rewrite) and Undo (design §12.4).
  // The before / after block (History's `diffHtml` draws it too), for any two texts.
  function beforeAfter(before, after) {
    const val = v => textOf(v) ? linkTasks(textOf(v)) : '<span class="code">none</span>';      // escaped, then Task-N linked
    return `<div class="hdiff"><span class="bl">before</span><span class="bv">${val(before)}</span><span class="al">after</span><span class="av">${val(after)}</span></div>`;
  }
  const SINCE_WHAT = { name: 'its name', text: 'its text', due: 'its due date', hard: 'its hard deadline', outcome: 'its outcome' };
  const sentence = s => /[.!?…]$/.test(s) ? s : s + '.';
  function sinceHtml(item) {
    const s = item && item.since; if (!s) return '';
    const lines = (s.by || []).map(b => {
      const T = tref(b.id), on = monDay(b.completed_at);
      if (b.did === 'done') return `${T} finished${on ? ' ' + on : ''}.${b.outcome ? ' Outcome: ' + linkTasks(sentence(String(b.outcome).trim())) : ''}`;
      if (b.did === 'dropped') return `${T} was dropped${on ? ' ' + on : ''}.`;
      if (b.did === 'merged') return `${T} had another task merged into it.`;
      const what = (b.what || []).map(w => SINCE_WHAT[w]).filter(Boolean);
      return what.length ? `${T} changed: ${what.join(', ')}.` : `${T} changed.`;
    }).map(l => `<div class="sl">${l}</div>`);
    let said = '';
    if (s.noted) said = 'A note was added to this task\'s text.';
    else if (s.cause_undone) said = 'This task\'s text was brought up to date. Its cause was undone since; the text was kept because it changed after.';
    else if (s.text) said = 'This task\'s text was brought up to date.';
    if (s.undone) said += (said ? ' ' : '') + 'Undone.';
    const open = ui.sinceOpen === s.batch_id && s.text;
    const acts = (s.text ? `<button class="btn small" data-since-see="${s.batch_id}" aria-expanded="${!!open}">See what changed</button>` : '')
      + (s.undone ? '' : `<button class="btn small" data-since-undo="${s.batch_id}">Undo</button>`);
    const diff = open ? beforeAfter(s.text.before, s.text.after) + (s.text.note ? `<div class="sl swhy">Why: ${linkTasks(s.text.note)}</div>` : '') : '';
    return `<div class="since"><h4>Since you last looked</h4>${lines.join('')}${said || acts ? `<div class="sl said">${said ? `<span>${esc(said)}</span>` : ''}${acts}</div>` : ''}${diff}</div>`;
  }
  // A ripple's proposal on the card: Accept and Dismiss. A proposed text shows its before and after first;
  // when the text has changed since the ripple read it, the line says so and offers Dismiss only (Accept
  // would be refused by the change's `expect`).
  const normText = v => String(v == null ? '' : v).split(/\s+/).filter(Boolean).join(' ');
  function rippleLineHtml(e, tid) {
    const c = e.change || {}, f = c.fields || {};
    const text = c.op === 'set' && 'context' in f;
    const before = text ? ((c.expect || {}).context != null ? c.expect.context : null) : null;
    const t = byId(tid);
    const stale = text && t && before != null && normText(before) !== normText(t.context);
    const diff = text ? beforeAfter(before, f.context) : '';
    const note = stale ? '<span class="hint stale">This task\'s text has changed since the ripple read it, so this rewrite would write over the newer text. Dismiss it, or edit the text yourself.</span>' : '';
    return `<div class="extra rsug"><span class="chip rip">Ripple suggests</span><span class="what">${linkTasks(e.label)}${e.reason ? ` <span class="hint" style="margin:0">— ${linkTasks(e.reason)}</span>` : ''}</span>${diff}${note}`
      + `${stale ? '' : `<button class="btn small primary" data-opt="accept:${e.id}">Accept</button>`}<button class="btn small" data-opt="dismiss:${e.id}">Dismiss</button></div>`;
  }
  // The one undo-and-tell step (the Review card's Undo; the landing toast's too): the toast says what was
  // left as it is, the Log and the list are read again.
  async function undoAndSay(id) {
    let res;
    try { res = await undoBatch(id); } catch (e) { toast('Undo failed: ' + (e.detail || e.message)); return null; }
    if (res.undone === false) toast(undoSaid(res), true, { batch: id });      // not undone: the Undo stays offered
    else toast(undoSaid(res));
    logData = null;
    await load();
    return res;
  }
  // ---------- Chat (SPEC §8.3) ----------
  // A tiny Markdown renderer for reply_md: escape first, then paragraphs, lists, code, bold, links.
  function md(src) {
    const t = esc(src || '');
    const blocks = t.split(/\n{2,}/).map(b => b.trim()).filter(Boolean);
    return blocks.map(b => {
      if (/^```/.test(b)) return `<pre>${b.replace(/^```\w*\n?/, '').replace(/```$/, '')}</pre>`;
      const lines = b.split('\n');
      if (lines.every(l => /^\s*[-*] /.test(l))) return `<ul>${lines.map(l => `<li>${inline(l.replace(/^\s*[-*] /, ''))}</li>`).join('')}</ul>`;
      if (lines.every(l => /^\s*\d+\. /.test(l))) return `<ol>${lines.map(l => `<li>${inline(l.replace(/^\s*\d+\. /, ''))}</li>`).join('')}</ol>`;
      if (/^#{1,4} /.test(b)) return `<h4>${inline(b.replace(/^#+ /, ''))}</h4>`;
      return `<p>${lines.map(inline).join('<br>')}</p>`;
    }).join('');
    function inline(l) {
      return l.replace(/`([^`]+)`/g, '<code>$1</code>').replace(/\*\*([^*]+)\*\*/g, '<b>$1</b>').replace(/(^|[^*])\*([^*\n]+)\*/g, '$1<i>$2</i>')
        .replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>');
    }
  }
  async function loadChatThreads() { const r = await api('/api/chat/threads'); chat.threads = r.threads; chat.sessions = Array.isArray(r.sessions) ? r.sessions : []; if (chat.current === null && chat.threads.length) chat.current = chat.threads[0].id; if (chat.current !== null) await loadChatThread(chat.current); else render(); }
  async function loadChatThread(id) { try { const r = await api(`/api/chat/threads/${id}`); chat.current = id; chat.origin = (r.thread && r.thread.origin) || null; chat.messages = r.messages; chat.scroll = true; } catch (_) { chat.current = null; chat.origin = null; chat.messages = []; } render(); }
  const propKey = (p, mid, i) => stageKey(p, ['done', 'drop', 'reopen', 'pin_top', 'longterm'].includes(p.op) ? undefined : 'c' + mid + '-' + i);
  // An op the page cannot stage is left out (false), never turned into a `set`; the toast's count says so.
  // A new task is staged as `from_chat` (the server makes the stored proposal); a link to a new task of the
  // same reply names it by its tray ref, `m<message>-<index>`, and is labelled with its name.
  // The tray entry carries `prop` ("<message>-<index>", never sent), so Apply can remember it as applied.
  function stageProposal(p, mid, i) {
    if (!stageProposalAs(p, mid, i)) return false;
    const e = staged.get(placeKey(p, mid, i)); if (e) { e.prop = mid + '-' + i; persistStaged(); }
    return true;
  }
  // A mail thread a reply proposes to follow (`link_thread`) is a `follow_thread` change, written by Apply and taken
  // back by Undo like the rest; a thread the task follows already (`applied`) has nothing to stage.
  const threadWords = f => (f || {}).subject ? `follow the mail thread “${cut60(f.subject)}”` : 'follow a mail thread';
  function stageProposalAs(p, mid, i) {
    if (p.op === 'link_thread') {
      if (p.applied) return false;
      const f = p.fields || {};
      stageChange({ task_id: p.task_id, op: 'follow_thread', fields: { conversation_id: f.conversation_id, subject: f.subject || null, account: f.account || null, at: f.at || null } },
        threadWords(f).replace(/^follow/, 'follows'), {}, 'c' + mid + '-' + i);
      return true;
    }
    if (p.op === 'create') {
      stageExtra('new:c' + mid + '-' + i, null, 'create', p.fields || {}, 'new task: ' + cut60((p.fields || {}).name), { from_chat: { message_id: mid, index: i } });
      return true;
    }
    if (p.op === 'link' && typeof (p.fields || {}).other === 'string') {
      const f = p.fields, sib = siblingOf(proposalsOf(mid), f.other); if (!sib) return false;
      const other = 'm' + mid + '-' + sib.j;
      stageExtra(relKey(p.task_id, f.kind, other), p.task_id, 'link', Object.assign({}, f, { other }),
        `${f.kind === 'part_of' ? 'is now part of' : 'now waits on'} “${cut60(sib.name)}”`);
      return true;
    }
    const label = p.label || p.op;
    if (['done', 'drop'].includes(p.op)) stage(p.task_id, p.op, p.fields || {}, changeWords(p) || label);      // an outcome rides along
    else if (p.op === 'reopen') stage(p.task_id, 'reopen', {}, 'reopened');      // a closed task a search found
    else if (['pin_top', 'longterm'].includes(p.op)) stageExtra(propKey(p, mid, i), p.task_id, p.op, {}, label);      // "<id>:top" / "<id>:lt": beside, never the decision
    else if (p.op === 'add_reminder') stageExtra(p.task_id + ':r', p.task_id, 'add_reminder', p.fields, label);
    else if (['link', 'unlink', 'merge', 'add_note'].includes(p.op)) stageChange(p, label, {}, 'c' + mid + '-' + i);
    else if (p.op === 'set') stageExtra(propKey(p, mid, i), p.task_id, 'set', p.fields, setWords(p.fields) || label, { expect: textExpect(p.task_id, p.fields) });
    else return false;
    return true;
  }
  function proposalsHtml(m) {
    if (!m.proposals || !m.proposals.length) return '';
    const items = m.proposals.map((p, i) => {
      const key = propKey(p, m.id, i); const isStaged = staged.has(key), done = propApplied(m.id, i);
      const ev = (p.evidence || []).map(e => `<span class="chip">${esc(e.label || e.kind)}</span>`).join('');
      const fields = p.fields && Object.keys(p.fields).length && p.op !== 'link_thread' ? `<span class="code">${esc(Object.entries(p.fields).filter(([k]) => k !== 'due_is_datetime').map(([k, v]) => `${k}: ${v === null ? 'cleared' : String(v).slice(0, 60)}`).join(' · '))}</span>` : '';
      let ctl;
      if (p.op === 'create') ctl = p.applied ? `<span class="chip staged">created Task-${p.task_id}</span>` : `<button class="btn small" data-chat-create="${m.id}" data-i="${i}">Create task</button>`;
      else if (p.op === 'link_thread' && p.applied) ctl = `<span class="chip staged">linked</span>`;
      else if (done) ctl = `<span class="chip staged">applied</span>`;
      else if (isStaged) ctl = `<span class="chip staged">staged</span>`;
      else ctl = `<label><input type="checkbox" data-chat-prop="${m.id}" data-i="${i}" checked> stage</label>`;
      return `<div class="prop">${ctl}<span class="plabel">${p.task_id != null ? `<span class="code">Task-${p.task_id}</span> ` : ''}${esc(p.op === 'link_thread' ? threadWords(p.fields) : p.label || p.op)}</span>${fields}${ev}</div>`;
    }).join('');
    const stageable = m.proposals.some((p, i) => p.op !== 'create' && !(p.op === 'link_thread' && p.applied) && !propApplied(m.id, i) && !(staged.has(propKey(p, m.id, i))));
    return `<div class="props"><div class="phead">Proposals${stageable ? `<button class="btn small primary" data-chat-stage="${m.id}">Stage selected</button>` : ''}</div>${items}</div>`;
  }
  function draftsHtml(m) {
    if (!m.drafts || !m.drafts.length) return '';
    return `<div class="drafts">${m.drafts.map((d, i) => `<div class="prop"><span class="chip rem">✉ draft</span><span class="plabel">${esc(d.subject || (d.kind === 'reply' ? 'reply' : 'new message'))}${d.to && d.to.length ? ' → ' + esc(d.to.join(', ')) : ''}${d.account ? ` <span class="code">${esc(d.account)}</span>` : ''}</span>${d.warn ? `<span class="chip fade" title="${esc(d.warn)}">⚠ ${esc(d.warn)}</span>` : ''}<button class="btn small" data-chat-draft="${m.id}" data-i="${i}">Open in Mailbird</button></div>`).join('')}
      <div class="hint">Drafts are saved in Mailbird and never sent by Factotum.</div></div>`;
  }
  function messageHtml(m) {
    if (m.role === 'user') return `<div class="msg user"><div class="bubble">${esc(m.text)}</div>${m.attached && m.attached.length ? `<div class="att">${m.attached.map(id => `<span class="chip">Task-${id}</span>`).join('')}</div>` : ''}</div>`;
    const cost = (m.cost_usd != null ? `<span class="chip">$${Number(m.cost_usd).toFixed(2)}</span>` : '') + (m.duration_ms ? `<span class="chip">${Math.round(m.duration_ms / 1000)} s</span>` : '');
    if (m.error) return `<div class="msg ai bad"><div class="bubble">The run failed: ${esc(m.error)}${m.text ? `<pre>${esc(m.text.slice(0, 600))}</pre>` : ''}</div>${cost}</div>`;
    const rej = m.rejected && m.rejected.length ? `<details class="rej"><summary>${m.rejected.length} proposal${m.rejected.length === 1 ? '' : 's'} rejected by Factotum</summary>${m.rejected.map(r => `<div>${esc(r)}</div>`).join('')}</details>` : '';
    return `<div class="msg ai"><div class="bubble">${md(m.text)}</div>${proposalsHtml(m)}${draftsHtml(m)}${rej}<div class="meta">${cost}</div></div>`;
  }
  // A spoken session's message, read only and as plain text (its words may be a stranger's or the model's): what was said to the
  // voice, what it said back, and under that what was written but not said; never md(), no proposals.
  function sessionMessageHtml(m) {
    if (m.role === 'user') return `<div class="msg user"><div class="bubble">${esc(m.text)}</div></div>`;
    const quiet = Array.isArray(m.not_said) && m.not_said.length ? `<div class="hint notsaid"><span class="alabel">written, not said</span> ${m.not_said.map(t => esc(t)).join(' ')}</div>` : '';
    return `<div class="msg ai"><div class="bubble">${esc(m.text)}</div>${quiet}</div>`;
  }
  // The spoken sessions, under the threads as a group of their own (folded unless one of them is open), each tagged with its
  // device and its day; opened read only.
  function sessionsHtml(when) {
    const list = chat.sessions || []; if (!list.length) return '';
    const mine = list.some(t => t.id === chat.current), shut = !mine && folded('chat:sessions', true);
    return `<div class="tsessions"><button class="thead tfold" id="chat-sessions-fold" aria-expanded="${!shut}"><b>${shut ? '▸' : '▾'} Spoken sessions</b></button>${shut ? '' : list.map(t => `<button class="thread ${t.id === chat.current ? 'cur' : ''}" data-thread="${esc(t.id)}"><span class="t">${esc(t.title || 'A spoken session')}</span><span class="d"><span class="otag">${esc(t.device || 'a device')}</span> · ${when({ last_at: t.started_at || t.last_at, created_at: t.created_at })}</span></button>`).join('')}</div>`;
  }
  function liveHtml() {
    if (!chat.live) return '';
    return `<div class="msg ai live"><div class="bubble"><span class="spin"></span> ${esc(chat.live.status || 'Working…')}${chat.live.texts.length ? `<div class="hint">${esc(chat.live.texts[chat.live.texts.length - 1].slice(0, 300))}</div>` : ''}</div></div>`;
  }
  function renderChat() {
    if (!chat.threads) { loadChatThreads(); return '<div class="empty">Loading chat…</div>'; }
    const when = t => new Date(t.last_at || t.created_at).toLocaleDateString([], { month: 'short', day: 'numeric' });
    const spoken = chat.current !== null && (chat.origin === 'assistant' || (chat.sessions || []).some(t => t.id === chat.current));
    const cur = chat.threads.find(t => t.id === chat.current) || (chat.sessions || []).find(t => t.id === chat.current);
    const list = `<nav class="threads ${ui.chatDrawer ? 'open' : ''}" id="chat-threads" aria-label="Threads">
        <div class="thead"><b>Threads</b><button class="btn small primary" id="chat-new">+ New</button><button class="btn small close" id="chat-threads-close" aria-label="Close">×</button></div>
        ${chat.threads.length ? chat.threads.map(t => `<button class="thread ${t.id === chat.current ? 'cur' : ''}" data-thread="${t.id}"><span class="t">${esc(t.title || 'untitled')}</span><span class="d">${threadTag(t)}${when(t)}</span></button>`).join('') : '<div class="hint">No threads yet.</div>'}
        ${sessionsHtml(when)}
      </nav>`;
    const head = `<div class="chat-head"><button class="btn small" id="chat-threads-toggle" aria-label="Threads">☰ Threads</button><span class="cur">${cur ? esc(cur.title || (spoken ? 'A spoken session' : 'untitled')) : 'New thread'}</span>${cur && !spoken ? `<span class="spacer"></span><button class="btn small" id="chat-delete" ${chat.busy ? 'disabled' : ''} title="Delete this thread and its messages. Nothing it applied is undone.">Delete thread</button>` : ''}</div>`;
    const eff = settings && settings.effective;
    const noMail = !!eff && !eff['sources.mail.enabled'];      // settings not loaded yet: today's text
    const STARTERS = ['What should I work on next, and why?', 'What is overdue, and what could I drop?'].concat(noMail ? [] : ['Is there anything in my mail from this week that I have not dealt with?']);
    const intro = noMail
      ? `Ask about your tasks${eff['sources.calendar.enabled'] ? ', your calendar' : ''}. A prompt can carry tasks (＋ Attach a task below, or select rows on another tab) or none at all. Everything Claude proposes is staged into the tray; nothing changes until you Apply.`
      : 'Ask about your tasks, your mail or your calendar. A prompt can carry tasks (＋ Attach a task below, or select rows on another tab) or none at all. Everything Claude proposes is staged into the tray; nothing changes until you Apply. Drafts it writes land in Mailbird and are never sent.';
    const body = spoken ? chat.messages.map(sessionMessageHtml).join('') : chat.messages.length || chat.live ? chat.messages.map(messageHtml).join('') + liveHtml()
      : `<div class="note">${intro}</div>
         <div class="starters">${STARTERS.map((t, i) => `<button class="btn small" data-starter="${i}">${esc(t)}</button>`).join('')}</div>`;
    return `<div class="chat">${list}<div class="chat-main">${head}<div class="msgs" id="msgs">${body}</div>${spoken ? '<div class="hint readonly">A spoken session, read only. + New starts a chat.</div>' : composer()}</div><div class="backdrop ${ui.chatDrawer ? 'on' : ''}" id="chat-backdrop"></div></div>`;
  }
  // Where a thread was started (stage 6): a Review card, an opened task or the Today box; nothing for the Chat tab's own.
  function threadTag(t) {
    const tag = t.origin === 'review' && t.task_id != null ? 'Review · Task-' + t.task_id : t.origin === 'task' && t.task_id != null ? 'Task-' + t.task_id : t.origin === 'today' ? 'Today'
      : t.origin === 'search' ? 'Search' : t.origin === 'stats' ? 'Stats' : t.origin === 'suggestion' ? 'Review · a suggestion' : '';
    return tag ? `<span class="otag">${tag}</span> · ` : '';
  }
  const CANNED_SAID = { search_mail: 'Search related emails', draft_reply: 'Draft a reply', related: 'What else is related?', split: 'Split into steps' };      // a canned turn's own bubble
  // A turn's server-sent events, one `onEvent(ev)` each, until the stream ends.
  async function readTurn(resp, onEvent) {
    const reader = resp.body.getReader(); const dec = new TextDecoder(); let buf = '';
    for (;;) {
      const { value, done } = await reader.read(); if (done) break;
      buf += dec.decode(value, { stream: true });
      let i; while ((i = buf.indexOf('\n\n')) >= 0) {
        const chunk = buf.slice(0, i); buf = buf.slice(i + 2);
        const line = chunk.split('\n').find(l => l.startsWith('data:')); if (!line) continue;
        onEvent(JSON.parse(line.slice(5)));
      }
    }
  }
  // One turn of the Chat tab: POST, then read the server-sent events until done.
  async function sendChat(text, canned, attached) {
    if (chat.busy) { toast('A chat turn is already running'); return; }
    chat.busy = true; chat.live = { status: 'Starting…', texts: [] }; chat.scroll = true;
    // the threads first: go() renders, and a Chat render with no threads loads them and the current thread's messages over this turn's
    if (!chat.threads) { try { const r = await api('/api/chat/threads'); chat.threads = r.threads; } catch (_) { chat.threads = []; } }
    ui.page = null; go('chat');
    const threadId = chat.current, before = chat.messages;
    chat.messages = [...chat.messages, { role: 'user', text: text || CANNED_SAID[canned] || canned, attached }];
    render();
    let result = null, error = null;
    try {
      const resp = await fetch('/api/chat/turn', { method: 'POST', headers: { 'Content-Type': 'application/json' }, redirect: 'manual', body: JSON.stringify({ thread_id: threadId, text, attached, canned }) });
      if (expired(resp)) { signedOut(); throw new Error('signed out'); }
      if (resp.status === 409) {      // this thread answers elsewhere (a place on another device): nothing was asked, the prompt goes back in the box
        chat.busy = false; chat.live = null; chat.messages = before;
        if (text) draft.cmd = draft.cmd.trim() ? text + '\n' + draft.cmd : text;
        render(); toast('Claude is still answering in this thread'); return;
      }
      if (!resp.ok) throw new Error('HTTP ' + resp.status);
      await readTurn(resp, ev => {
        if (ev.type === 'meta') chat.current = ev.thread_id;
        else if (ev.type === 'status') { chat.live.status = ev.text; render(); }
        else if (ev.type === 'text') { chat.live.texts.push(ev.text); render(); }
        else if (ev.type === 'done') result = ev.result;
        else if (ev.type === 'error') error = ev.error;
      });
    } catch (e) { error = e.message; }
    chat.busy = false; chat.live = null;
    try { const r = await api('/api/chat/threads'); chat.threads = r.threads; } catch (_) {}
    if (chat.current !== null) { try { const r = await api(`/api/chat/threads/${chat.current}`); chat.messages = r.messages; chat.scroll = true; } catch (_) {} }
    if (result) { toast(`Answered · $${Number(result.cost_usd || 0).toFixed(2)}` + (result.drafts && result.drafts.length ? ' · draft saved in Mailbird' : '')); if ((result.proposals || []).some(p => p.applied)) load(); }
    else toast('Chat failed: ' + error);
    render();
  }

  // ---------- in place (stage 6): the conversation ----------
  // One component (design §12.6) for a Review card, the Today box and an opened task: the place's thread, what
  // Claude is doing while it answers, every proposal with a tick box (this task, other tasks, new tasks, links),
  // drafts, rejections, and a reply box that continues the same thread. One turn runs at a time on the page.
  // A text box whose text lives in `draft`: render() and swapPlace() put its focus and caret back. The second
  // form is the editor's fields and a step's line (`ed-name-12`, `step-line-12`).
  function isDraftBox(id) { return DRAFT_BOXES.includes(id) || /^(ed-(name|context|who|why)|sg-(name|context|who)|step-line|lookup-q|ho)-\d+$/.test(id || '') || /^hl-\d+$/.test(id || ''); }
  let refocusing = false;      // focus is being put back after a redraw: the phone's keyboard handling leaves the scroll alone
  function heldDraftBox(root) {
    const a = document.activeElement;
    return a && root.contains(a) && isDraftBox(a.id) ? { id: a.id, a: a.selectionStart, b: a.selectionEnd } : null;
  }
  function restoreDraftBox(held) {
    if (!held) return;
    const el = document.getElementById(held.id); if (!el) return;
    refocusing = true;
    try { el.focus({ preventScroll: true }); try { el.setSelectionRange(held.a, held.b); } catch (_) {} } finally { refocusing = false; }
  }
  const places = new Map();      // key → place; the key is origin + ':' + task id ("review:30", "task:30", "today:")
  // `id`: the task of a Review card or an opened task; the card (its evidence id) of a suggestion; nothing for a box.
  function placeOf(origin, id) {
    const key = origin + ':' + (id ?? ''), card = origin === 'suggestion';
    if (!places.has(key)) places.set(key, { key, origin, task_id: card ? null : id ?? null, card_id: card ? id ?? null : null, thread_id: null, messages: [], named: {}, live: null, loaded: false, off: new Set(), more: false, fresh: false });
    return places.get(key);
  }
  // A box on a tab (Today's, Search's): where its closed thread is remembered and where its question is typed.
  const BOX_PLACE = { today: { closed: 'factotum.todayClosed', draft: 'askToday' }, search: { closed: 'factotum.searchClosed', draft: 'askSearch' }, stats: { closed: 'factotum.statsClosed', draft: 'askStats' } };
  function closedBox(origin) { try { return +localStorage.getItem(BOX_PLACE[origin].closed) || null; } catch (_) { return null; } }
  // A second call while one loads gets the first's promise, so a sender can wait for the thread before its turn.
  function loadPlace(pl) {
    if (pl.loading) return pl.loading;
    return (pl.loading = (async () => {
      let r = null;
      try { r = await api('/api/chat/place?origin=' + pl.origin + (pl.task_id != null ? '&task_id=' + pl.task_id : '') + (pl.card_id != null ? '&card_id=' + pl.card_id : '')); }
      catch (e) { if (!(e && (e.message === 'signed out' || e.network))) console.error('Loading a conversation failed:', e); }
      pl.loading = null; pl.loaded = true;      // a failure shows the place empty rather than asking again on every redraw
      if (r && !pl.live) {      // while a turn runs its own answer is appended when it ends
        if (BOX_PLACE[pl.origin] && r.thread && r.thread.id === closedBox(pl.origin)) {      // closed here: not drawn, the next sentence starts anew
          Object.assign(pl, { thread_id: null, messages: [], named: {}, fresh: true });
        } else { pl.thread_id = r.thread ? r.thread.id : null; pl.messages = r.messages || []; pl.named = r.named || {}; }
      }
      if (typingNow()) swapPlace(pl); else render();
    })());
  }
  // The place's container alone, redrawn and wired, with the focus and caret of a box inside it kept.
  function swapPlace(pl) {
    const el = document.querySelector(`#panel [data-place="${pl.key}"]`); if (!el || !pl.opts) return;
    const held = heldDraftBox(el);
    el.outerHTML = placeHtml(pl, pl.opts);
    const fresh = document.querySelector(`#panel [data-place="${pl.key}"]`); if (!fresh) return;
    restoreDraftBox(held);
    fresh.querySelectorAll('textarea.grow').forEach(grow);
    wirePlaces(fresh);
  }
  // Every loaded place showing one of these messages reads it again (a proposal there was made into a task).
  function reloadPlacesWith(mids) { for (const pl of places.values()) if (pl.loaded && pl.messages.some(m => mids.includes(m.id))) loadPlace(pl); }
  // A turn from a place. The caller has emptied draft[draftKey]; a refused or unsent turn puts the text back
  // there, ahead of anything typed since. `attached`: the tasks it carries (a place about a task carries that
  // task; otherwise the selection, unless the caller says, as the phone sheet does with [], that none ride along).
  async function sendTurn(pl, text, canned, draftKey, attached) {
    const giveBack = () => { if (draftKey && text) draft[draftKey] = (draft[draftKey] || '').trim() ? text + '\n' + draft[draftKey] : text; };
    if (chat.busy) { giveBack(); render(); toast('Claude is still answering · your text is kept'); return; }
    chat.busy = true; chat.place = pl.key; pl.live = { status: 'Starting…', texts: [] };
    render();
    // Search carries only the ticked rows (the server adds the first results when none are) and what was searched;
    // a suggestion card carries its draft as it stands, and no task.
    const carried = pl.task_id ? [pl.task_id] : attached || (pl.origin === 'search' ? [...ui.sel] : pl.origin === 'suggestion' || pl.origin === 'stats' ? [] : attachedIds());
    const body = { thread_id: pl.thread_id, origin: pl.origin, task_id: pl.task_id, fresh: pl.fresh, text, attached: carried, canned };
    if (pl.origin === 'search') body.search = Object.assign({}, sq);
    if (pl.origin === 'stats') body.stats = Object.assign({}, stv.p);      // the Stats tab's parameters: the server runs the stats again (stage 1s)
    if (pl.origin === 'suggestion') { body.card_id = pl.card_id; const sg = sgCard(pl.card_id); if (sg) body.draft = sgBody(sgDraft(sg)).draft; }
    let result = null, error = null, refused = null, started = false;
    try {
      const resp = await fetch('/api/chat/turn', { method: 'POST', headers: { 'Content-Type': 'application/json' }, redirect: 'manual', body: JSON.stringify(body) });
      noteBuild(resp);
      if (expired(resp)) { signedOut(); refused = ''; }      // the sign-in screen says it; its reload keeps nothing but the command box
      else if (resp.status === 409) refused = 'Claude is still answering in this conversation · your text is kept';
      else if (!resp.ok) refused = `Not sent (HTTP ${resp.status}) · your text is kept`;
      else await readTurn(resp, ev => {
        if (ev.type === 'meta') { started = true; if (ev.thread_id) pl.thread_id = ev.thread_id; }
        else if (ev.type === 'status') { pl.live.status = ev.text; render(); }
        else if (ev.type === 'text') { pl.live.texts.push(ev.text); render(); }
        else if (ev.type === 'done') result = ev.result;
        else if (ev.type === 'error') { error = ev.error || 'run failed'; if (ev.result && ev.result.thread_id) pl.thread_id = ev.result.thread_id; }
      });
    } catch (e) {
      if (started) error = e.message;      // the question reached the server: the thread holds it
      else refused = 'Not sent: the server did not answer · your text is kept';
    }
    if (refused === null && !result && !error) error = 'the answer ended before Claude finished';
    chat.busy = false; chat.place = null; pl.live = null;
    if (refused !== null) { giveBack(); render(); if (refused) toast(refused); return; }
    const said = text || CANNED_SAID[canned] || canned || '';
    if (result) {
      pl.messages.push({ role: 'user', text: said },
        { id: result.message_id, role: 'assistant', text: result.reply_md, proposals: result.proposals || [], drafts: result.drafts || [], rejected: result.rejected || [], read: result.read || [], cost_usd: result.cost_usd, duration_ms: result.duration_ms });
      pl.thread_id = result.thread_id; Object.assign(pl.named, result.named || {}); pl.fresh = false;
      toast(`Answered · $${Number(result.cost_usd || 0).toFixed(2)}`);
    } else {
      pl.messages.push({ role: 'user', text: said }, { role: 'assistant', error });
      toast('Claude failed: ' + error);
    }
    chat.threads = null;      // the Chat tab lists this thread too; read the list again there
    render();
  }
  // The words of a proposal: `main` (what it does), `sub` (where it hangs, and whether it is another task).
  const cut40 = s => { s = String(s == null ? '' : s); return s.length > 40 ? s.slice(0, 40) + '…' : s; };
  const PLACE_OPS = new Set(['create', 'set', 'done', 'drop', 'reopen', 'pin_top', 'longterm', 'add_reminder', 'add_note', 'link', 'unlink', 'merge', 'link_thread']);      // what stageProposal stages
  function proposalsOf(mid) {
    for (const pl of places.values()) { const m = pl.messages.find(x => x.id === mid); if (m) return m.proposals || []; }
    const m = chat.messages.find(x => x.id === mid); return (m && m.proposals) || [];
  }
  function siblingOf(props, ref) {
    const j = (props || []).findIndex(q => q && q.op === 'create' && (q.fields || {}).ref === ref);
    return j < 0 ? null : { j, name: String(props[j].fields.name || '') };
  }
  const dayWords = iso => { const d = new Date(String(iso).slice(0, 10) + 'T12:00:00'); return isNaN(d) ? String(iso) : d.toLocaleDateString([], { weekday: 'short' }) + ' ' + d.toLocaleDateString([], { month: 'short', day: 'numeric' }); };
  // ---------- the planned day (stage 1, design 2026-11-28 §5): the mark, Plan for… and its picker, the editor's field ----------
  // A plan is staged under "<id>:plan" (op `plan`, fields {day}: an ISO day, or null to clear) and decides nothing. Its words are
  // PLAN_WORD's; a day is said with dayWords (the line above: "Thu Dec 3"). Stage 2's pop-up reuses planPickHtml, wirePlan,
  // stagePlan and planRefusal.
  // '' or why `day` cannot be planned (C5), in the server's own sentences: before today, or more than PLAN_AHEAD days after it. A
  // clear (null) is never refused, and a day not written YYYY-MM-DD has no sentence here ('': stagePlan refuses it without one).
  // The op checks again at Apply; this only says it sooner.
  function planRefusal(day) {
    if (day === null || day === undefined || !PLAN_DAY.test(String(day))) return '';
    const d = String(day);
    if (d < data.today) return PLAN_WORD.past;
    if (d > isoPlus(PLAN_AHEAD)) return PLAN_WORD.far;
    return '';
  }
  // A plan's day on its mark: '▸ today'; '▸ Thu' 1 to 6 days ahead; '▸ Dec 10' from 7; a passed one '▸ planned Tue' within 6 days
  // back, else '▸ planned Nov 20' (`passed`: drawn as planned earlier).
  function planWords(day) {
    const n = daysTo(String(day).slice(0, 10)), d = new Date(String(day).slice(0, 10) + 'T12:00:00');
    const wd = d.toLocaleDateString([], { weekday: 'short' }), md = d.toLocaleDateString([], { month: 'short', day: 'numeric' });
    if (n === 0) return { text: '▸ ' + PLAN_WORD.today.toLowerCase(), passed: false };
    if (n > 0) return { text: '▸ ' + (n < 7 ? wd : md), passed: false };
    return { text: '▸ ' + PLAN_WORD.earlier.replace('{day}', () => (n >= -6 ? wd : md)), passed: true };
  }
  // The mark beside the due chip (chipsHtml): a teal tint, a passed plan a dashed outline, a staged one the staged fill. Not a
  // control: nothing wires it.
  function planChipHtml(x) {
    if (!x || !x.planned || !PLAN_DAY.test(String(x.planned))) return '';
    const w = planWords(x.planned), st = staged.has(x.id + ':plan'), said = PLAN_WORD.plannedFor.replace('{day}', () => dayWords(x.planned));
    return `<span class="chip plan${w.passed ? ' past' : ''}${st ? ' staged' : ''}" title="${esc(said.charAt(0).toUpperCase() + said.slice(1))}">${esc(w.text)}</span>`;
  }
  // Stages the plan (null clears it), or says why not and stages nothing. `quiet` (the editor, the command): no render, no toast
  // but a refusal's. True when it staged.
  function stagePlan(id, day, quiet = false) {
    if (day !== null && day !== undefined && !PLAN_DAY.test(String(day))) return false;      // never a day the server would not read as one
    const why = planRefusal(day);
    if (why) { toast(why); return false; }
    if (ui.planOpen === id) ui.planOpen = null;
    stageExtra(id + ':plan', id, 'plan', { day: day || null }, day ? PLAN_WORD.plannedFor.replace('{day}', () => dayWords(day)) : PLAN_WORD.cleared, {}, quiet);
    if (!quiet) toast(PLAN_WORD.staged);
    return true;
  }
  // The picker: Today, Tomorrow, the next five days by name, a date box (today to a year ahead) with Set, and Cancel.
  function planPickHtml(id) {
    const name = n => n === 0 ? PLAN_WORD.today : n === 1 ? PLAN_WORD.tomorrow : new Date(isoPlus(n) + 'T12:00:00').toLocaleDateString([], { weekday: 'short' });
    const days = [0, 1, 2, 3, 4, 5, 6].map(n => `<button type="button" class="btn small" data-plan-day="${isoPlus(n)}" data-plan-for="${id}">${esc(name(n))}</button>`).join('');
    return `<span class="remform planpick" data-plan-pick="${id}"><span class="planlbl">${PLAN_WORD.planFor}</span>${days}<span class="planbox"><input type="date" data-plan-box="${id}" min="${esc(data.today)}" max="${isoPlus(PLAN_AHEAD)}" aria-label="${PLAN_WORD.planned}"><button type="button" class="btn small" data-plan-set="${id}">Set</button></span><button type="button" class="btn small" data-plan-cancel="${id}">Cancel</button></span>`;
  }
  // Plan for… on an opened row and a Review card: the staged plan with Undo; the picker while open; else one button, "Plan for…",
  // or "▸ Thu · Move plan…" for a task with a plan. Nothing here clears a plan (D12: the editor's Clear plan does).
  function planFormHtml(id, current) {
    const st = staged.get(id + ':plan');
    if (st) return `<span class="chip plan staged">${esc(st.label)}</span><button type="button" class="btn small" data-plan-undo="${id}">Undo</button>`;
    if (ui.planOpen === id) return planPickHtml(id);
    const has = !!current && PLAN_DAY.test(String(current));
    return `<button type="button" class="btn small" data-plan-open="${id}">${has ? esc(planWords(current).text) + ' · ' + PLAN_WORD.move : PLAN_WORD.planFor}</button>`;
  }
  // Plan for… only opens the picker; a day pressed within PLAN_TAP_MS of that is the press's second tap and stages nothing. The
  // date box is used on Set (or Enter), never on its own change (a phone's wheel fires it while still turning).
  function wirePlan(root) {
    const setFrom = id => { const box = root.querySelector(`[data-plan-box="${id}"]`), v = box ? box.value : ''; if (!v) { toast('Pick a date'); return; } stagePlan(id, v); };
    root.querySelectorAll('[data-plan-open]').forEach(b => b.onclick = () => { ui.planOpen = +b.dataset.planOpen; planOpenedAt = Date.now(); render(); });
    root.querySelectorAll('[data-plan-cancel]').forEach(b => b.onclick = () => { ui.planOpen = null; render(); });
    root.querySelectorAll('[data-plan-day]').forEach(b => b.onclick = () => { if (Date.now() - planOpenedAt < PLAN_TAP_MS) return; stagePlan(+b.dataset.planFor, b.dataset.planDay); });
    root.querySelectorAll('[data-plan-set]').forEach(b => b.onclick = () => setFrom(+b.dataset.planSet));
    root.querySelectorAll('[data-plan-box]').forEach(el => el.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); setFrom(+el.dataset.planBox); } e.stopPropagation(); }));
    root.querySelectorAll('[data-plan-undo]').forEach(b => b.onclick = () => { staged.delete(+b.dataset.planUndo + ':plan'); syncTray(); render(); });
  }
  // The editor's Planned field, as edDue: a day is staged quietly, the server's day again takes the key out. An emptied box clears
  // nothing (D12: Clear plan is the one control that clears) and shows the day again; a refused day is said and put back.
  function edPlan(id, el) {
    const t = byId(id); if (!t) return;
    const v = el.value || null, server = t.planned || null, key = id + ':plan';
    const was = staged.has(key) ? (staged.get(key).fields || {}).day || null : server;
    if (v === was) return;      // the change and the blur that follows it
    if (!v) { el.value = was || ''; return; }
    if (v === server) { staged.delete(key); persistStaged(); }
    else if (!stagePlan(id, v, true)) { el.value = was || ''; return; }
    editRefresh(id);
  }
  // Clear plan, beside the editor's Planned field while the task has a plan (its own or a staged one).
  function edPlanClearHtml(id, planned) {
    return planned ? `<button type="button" class="btn small" data-ed-plan-clear="${id}">${PLAN_WORD.clear}</button>` : '';
  }
  // Clear plan stages a clear of the server's plan; a plan only staged is just taken out of the tray.
  function wireEdPlan(root) {
    root.querySelectorAll('[data-ed-plan-clear]').forEach(b => b.onclick = () => {
      const id = +b.dataset.edPlanClear, t = byId(id); if (!t) return;
      if (t.planned) stagePlan(id, null, true); else { staged.delete(id + ':plan'); persistStaged(); }
      editRefresh(id);
    });
  }
  function setWords(f) {
    const out = [];
    for (const [k, v] of Object.entries(f || {})) {
      if (k === 'due') out.push(v ? 'due ' + dayWords(v) : 'due date removed');
      else if (k === 'name') out.push(`name “${cut60(v)}”`);
      else if (k === 'context') out.push('text rewritten');
      else if (k === 'project') out.push('project ' + (v || 'none'));
      else if (k === 'effort') out.push('effort ' + (v || 'none'));
      else if (k === 'hard') out.push(v ? 'hard deadline' : 'soft date');
      else if (k === 'waiting_on') out.push(v ? 'waiting on ' + v : 'no longer waiting');
      else if (k === 'counterpart') out.push(v ? 'for ' + v : 'for nobody named');
      else if (k === 'snoozed_until') out.push(v ? 'later, back ' + dayWords(v) : 'back now');
      else if (k === 'why_now') out.push(v ? `why now “${cut60(v)}”` : 'why now cleared');
      else if (k !== 'due_is_datetime') out.push(`${k} ${v == null ? 'cleared' : cut60(v)}`);
    }
    return out.join(', ');
  }
  function proposalText(p, m, pl) {
    const f = p.fields || {}, props = (m && m.proposals) || [], T = 'Task-' + p.task_id, sub = [];
    let main;
    if (p.op === 'create') {
      main = (cardDraft(pl, p) ? 'Revised draft: ' : 'New task: ') + (f.name || '');
      for (const l of f.links || []) {
        const word = l.kind === 'part_of' ? 'part of' : 'waits on';
        if (typeof l.other === 'string') { const s = siblingOf(props, l.other); sub.push(`${word} “${cut40(s ? s.name : l.other)}”`); }
        else sub.push(`${word} Task-${l.other}`);
      }
    } else if (p.op === 'link' && typeof f.other === 'string') {
      const s = siblingOf(props, f.other);
      main = `${T} ${f.kind === 'part_of' ? 'is now part of' : 'now waits on'}: ${s ? s.name : f.other}`;
    } else if (REL_OPS.includes(p.op)) main = `${T} ${changeWords(p)}`;
    else if (p.op === 'link_thread') main = `${T}: ${threadWords(f)}`;
    else if (p.op === 'set') main = `${T}: ${setWords(f)}`;
    else if (p.op === 'reopen') main = `${T}: reopen it`;
    else main = (p.task_id != null ? T + ': ' : '') + (changeWords(p) || p.label || p.op);
    // Only a place about a task has another task; a create's task_id, once made, is the new task itself.
    if (pl.task_id != null && p.task_id != null && p.task_id !== pl.task_id && p.op !== 'create') sub.push('a change to another task, staged from here');
    return { main, sub: sub.join(', ') };
  }
  // The tray key stageProposal puts a proposal under: a link to a new task by its tray ref, the rest as propKey.
  function placeKey(p, mid, i) {
    const f = p.fields || {};
    if (p.op === 'create') return 'new:c' + mid + '-' + i;
    if (p.op === 'link' && typeof f.other === 'string') { const s = siblingOf(proposalsOf(mid), f.other); return relKey(p.task_id, f.kind, 'm' + mid + '-' + (s ? s.j : f.other)); }
    return propKey(p, mid, i);
  }
  // A proposal is staged when its tray key is, or when a row staged from it carries its `prop` (a Review card's decision
  // staged by the rule sits under the task's own key: a Later under "<id>", not "<id>:c<message>-<index>").
  const propStaged = (p, mid, i) => staged.has(placeKey(p, mid, i)) || [...staged.values()].some(e => e && e.prop === mid + '-' + i);
  // A decision a reply on a Review card proposes about the card's own task, which the rule stages (review_decide.from_proposal):
  // done, drop, pin_top, longterm, or a set that sends it away until a later day. What is drawn at the click, under the
  // rule's key, until the server's rows arrive.
  const cardDecision = p => ['done', 'drop', 'pin_top', 'longterm'].includes(p.op) || (p.op === 'set' && String((p.fields || {}).snoozed_until || '').slice(0, 10) > data.today);
  const cardDecisionKey = p => p.op === 'pin_top' ? p.task_id + ':top' : p.op === 'longterm' ? p.task_id + ':lt' : p.task_id;
  function cardDecisionEntry(p, mid, i) {
    const f = p.fields || {}, prop = mid + '-' + i, id = p.task_id;
    if (p.op === 'pin_top') return { task_id: id, op: 'pin_top', fields: {}, label: 'pinned', prop };
    if (p.op === 'longterm') return { task_id: id, op: 'set', fields: { longterm: 1 }, label: 'long-term', prop };
    if (p.op === 'set') return { task_id: id, op: 'set', fields: { snoozed_until: String(f.snoozed_until).slice(0, 10) }, label: 'later · back ' + String(f.snoozed_until).slice(0, 10), prop };
    return { task_id: id, op: p.op, fields: f.outcome ? { outcome: f.outcome } : {}, label: changeWords(p) || (p.op === 'done' ? 'done' : 'dropped'), prop };
  }
  // A Pin or Long-term proposed for a task that is already so (with what is staged): nothing to stage (review 2026-11-19).
  const propNoop = p => { const t = p.task_id != null && byId(p.task_id); if (!t) return false; const v = view(t); return (p.op === 'pin_top' && !!v.top_rank) || (p.op === 'longterm' && !!v.longterm); };
  // Not staged, not made or applied yet: what the stage button stages (when ticked).
  const placeOpen = (p, mid, i) => PLACE_OPS.has(p.op) && !p.applied && !propApplied(mid, i) && !propStaged(p, mid, i) && !propNoop(p);
  // On a suggestion card a proposed `create` is the card's revised draft: "Use on this card" takes it over.
  const cardDraft = (pl, p) => pl.origin === 'suggestion' && p.op === 'create';
  const andList = a => a.length < 2 ? a.join('') : a.slice(0, -1).join(', ') + ' and ' + a[a.length - 1];
  function placeMsgHtml(pl, m, newest) {
    const via = m.via === 'aloud' ? ' <span class="chip aloud-via">Said aloud</span>' : '';      // an exchange of Review aloud
    if (m.role === 'user') return `<div class="pmsg user">${esc(m.text)}${via}</div>`;
    if (m.error) return `<div class="pmsg ai bad">The run failed: ${esc(m.error)}</div>`;
    const read = (m.read || []).length ? `<div class="pread">Read ${andList(m.read.map(tref))}.</div>` : '';
    const props = m.proposals || [];
    let list = '';
    if (props.length) {
      const row = (p, i) => {
        const k = `${pl.key}|${m.id}|${i}`, t = proposalText(p, m, pl);
        const out = placeTicked(pl, p, m.id, i) ? placeLeftOut(pl, props, p, m.id) : null;
        if (out !== null) t.sub = (t.sub ? t.sub + ', ' : '') + `left out while “${cut40(out)}” is not ticked`;
        const words = `<span class="pw"><span class="pm">${linkTasks(t.main)}</span>${t.sub ? ` <span class="ps">${linkTasks(t.sub)}</span>` : ''}</span>`;
        if (p.applied) return `<div class="pprop"><span></span>${words}<span class="chip staged">${p.op === 'create' && p.task_id ? 'created ' + tref(p.task_id) : 'linked'}</span></div>`;
        if (propApplied(m.id, i)) return `<div class="pprop"><span></span>${words}<span class="chip staged">applied</span></div>`;
        if (propStaged(p, m.id, i)) return `<div class="pprop"><span></span>${words}<span class="chip staged">staged</span></div>`;
        if (propNoop(p)) return `<div class="pprop"><span></span>${words}<span class="chip">${p.op === 'pin_top' ? 'already on Top' : 'already long-term'}</span></div>`;
        if (!PLACE_OPS.has(p.op)) return `<div class="pprop"><span></span>${words}<span></span></div>`;
        if (cardDraft(pl, p)) return `<div class="pprop"><span></span>${words}<span class="pbtns"><button class="btn small primary" data-sg-use="${esc(k)}">Use on this card</button></span></div>`;
        return `<label class="pprop"><input type="checkbox" data-pprop="${esc(k)}" ${pl.off.has(k) ? '' : 'checked'} aria-label="Stage this">${words}${p.op === 'create' ? `<span class="pbtns"><button class="btn small" data-place-create="${esc(k)}">Create</button><button class="btn small" data-edit-first="${esc(k)}">Edit first</button></span>` : '<span></span>'}</label>`;
      };
      const short = PHONE() && !pl.more && props.length > 2;
      const rows = (short ? props.slice(0, 2) : props).map((p, i) => row(p, i)).join('')
        + (short ? `<div class="pmore">and ${props.length - 2} more · <button class="linkish" data-place-more="${esc(pl.key)}">Show</button></div>` : '');
      let foot = '';
      if (newest && props.some((p, i) => placeOpen(p, m.id, i) && !cardDraft(pl, p))) {
        const n = props.filter((p, i) => placeTicked(pl, p, m.id, i) && placeLeftOut(pl, props, p, m.id) === null).length;
        const what = pl.opts.decision ? `Stage ${n > 1 ? 'all ' : ''}${n} with this decision` : `Stage ${n}`;
        foot = `<div class="pfoot"><button class="btn primary" data-place-stage="${esc(pl.key)}|${m.id}" ${n ? '' : 'disabled'}>${what}</button><span class="hint">One Apply, one Undo.</span></div>`;
      }
      list = `<div class="pprops"><div class="pphead"><span>Proposals</span><span class="hint">${props.some((p, i) => placeOpen(p, m.id, i) && !cardDraft(pl, p)) ? 'untick any you do not want' : ''}</span></div>${rows}${foot}</div>`;
    }
    const drafts = (m.drafts || []).length ? `<div class="pdrafts">${m.drafts.map((d, i) => `<div class="pdraft"><span>✉ draft ${esc(d.subject || (d.kind === 'reply' ? 'reply' : 'new message'))}${d.to && d.to.length ? ' → ' + esc(d.to.join(', ')) : ''}</span><button class="btn small" data-pdraft="${esc(pl.key)}|${m.id}|${i}">Open in Mailbird</button></div>`).join('')}</div>` : '';
    const rej = (m.rejected || []).length ? `<details class="prej"><summary>${m.rejected.length} proposal${m.rejected.length === 1 ? '' : 's'} rejected by Factotum</summary>${m.rejected.map(r => `<div>${esc(r)}</div>`).join('')}</details>` : '';
    return `<div class="pmsg ai">${md(m.text)}${via}</div>${read}${list}${drafts}${rej}`;
  }
  // opts: {decision, title, hint, box: {id, key, first, next}}: the stage button's words (with a Review decision or
  // alone), the head, and the reply box (its id, its `draft` key, its placeholder before and after the first answer).
  function placeHtml(pl, opts) {
    pl.opts = opts;
    const msgs = pl.messages, lastAi = msgs.map(m => m.role).lastIndexOf('assistant'), ai = lastAi >= 0 ? msgs[lastAi] : null;
    const body = msgs.map((m, i) => placeMsgHtml(pl, m, i === lastAi)).join('');
    const live = pl.live ? `<div class="plive"><span class="spin"></span> ${esc(pl.live.status || 'Working…')}${pl.live.texts.length ? `<div class="hint">${esc(String(pl.live.texts[pl.live.texts.length - 1]).slice(0, 300))}</div>` : ''}</div>` : '';
    const b = opts.box;
    const chips = ai ? `<div class="pchips">${ai.cost_usd != null ? `<span class="chip">$${Number(ai.cost_usd).toFixed(2)}</span>` : ''}${ai.duration_ms ? `<span class="chip">${Math.round(ai.duration_ms / 1000)} s</span>` : ''}${pl.thread_id ? `<a href="/chat" data-goto-chat="${pl.thread_id}">Also kept as a thread in Chat</a>` : ''}</div>` : '';
    return `<div class="place" data-place="${esc(pl.key)}">
      <div class="phead"><span>${esc(opts.title)}</span><span class="spacer"></span><span class="phint">${esc(opts.hint)}</span></div>
      ${body}${live}
      <div class="preply"><textarea id="${b.id}" class="grow" rows="1" placeholder="${esc(msgs.length ? b.next : b.first)}" aria-label="${esc(opts.title)}">${esc(draft[b.key] || '')}</textarea><button class="btn" data-place-ask="${esc(pl.key)}" ${chat.busy ? 'disabled' : ''}>Ask</button></div>
      ${chips}</div>`;
  }
  // Every ticked, unstaged, unmade proposal of that message, into the tray.
  // A link to a new task of the same reply is left out when that task will not be in the tray (unticked, not
  // made, not staged): Apply could only skip it. The toast says so in words.
  const placeTicked = (pl, p, mid, i) => placeOpen(p, mid, i) && !cardDraft(pl, p) && !pl.off.has(`${pl.key}|${mid}|${i}`);
  // The name of the new task a ref link waits for when that task will not be in the tray; null otherwise.
  function placeLeftOut(pl, props, p, mid) {
    const f = p.fields || {};
    if (p.op !== 'link' || typeof f.other !== 'string') return null;
    const s = siblingOf(props, f.other), q = s && props[s.j];
    return q && !q.applied && !propApplied(mid, s.j) && !propStaged(q, mid, s.j) && !placeTicked(pl, q, mid, s.j) ? s.name : null;
  }
  function stagePlace(pl, mid, decision) {
    const props = proposalsOf(mid);
    let n = 0, decided = false; const left = [];
    props.forEach((p, i) => {
      if (propNoop(p) || !placeTicked(pl, p, mid, i)) return;      // already so: not staged and not counted
      const out = placeLeftOut(pl, props, p, mid);
      if (out !== null) { left.push(out); return; }
      // A decision about the card's own task goes through the rule (the verdicts on its evidence and the review stamp
      // come with it); the server reads the proposal it stored, and one it does not take as a decision is staged here.
      if (pl.origin === 'review' && p.task_id === pl.task_id && cardDecision(p)) {
        decideOn('t:' + pl.task_id, null, null, { from_chat: { message_id: mid, index: i }, prov: [[cardDecisionKey(p), cardDecisionEntry(p, mid, i)]], quiet: true,
          fallback: () => stageProposal(p, mid, i) });
        n++; if (cardDecisionKey(p) === pl.task_id) decided = true; return;
      }
      if (stageProposal(p, mid, i)) n++;
    });
    const why = left.length ? ` · ${left.length} left out: ${left.length === 1 ? 'it links to' : 'they link to'} ${andList(left.map(x => `“${cut40(x)}”`))}, not ticked` : '';
    toast((decided ? `${n} staged · that decides this card · Apply in the tray` : decision ? `${n} staged with this decision · decide on the card, then Apply` : `${n} staged · press Apply in the tray`) + why);
    render();
  }
  async function placeCreate(mid, i) {
    try {
      const r = await api('/api/chat/create', { method: 'POST', body: JSON.stringify({ message_id: mid, index: i }) });
      toast(`Created Task-${r.task_id}` + ((r.skipped || []).length ? ` · ${r.skipped[0].why}` : ''));
      await load();
      reloadPlacesWith([mid]);
    } catch (e) { toast('Create failed: ' + (e.detail || e.message)); }
  }
  function askPlace(pl) {
    const b = pl.opts.box, v = (draft[b.key] || '').trim(); if (!v) return;
    draft[b.key] = '';
    const el = document.getElementById(b.id); if (el) { el.value = ''; grow(el); }
    sendTurn(pl, v, null, b.key);
  }
  function wirePlaces(root) {      // root: the panel, or one place's container (swapPlace)
    (root.matches('[data-place]') ? [root] : root.querySelectorAll('[data-place]')).forEach(el => {
      const pl = places.get(el.dataset.place); if (!pl || !pl.opts) return;
      const box = el.querySelector('#' + pl.opts.box.id); if (box) typing(box, pl.opts.box.key, () => askPlace(pl));
      el.querySelectorAll('[data-place-ask]').forEach(b => b.onclick = () => askPlace(pl));
      el.querySelectorAll('[data-pprop]').forEach(ck => ck.onchange = () => { const k = ck.dataset.pprop; if (ck.checked) pl.off.delete(k); else pl.off.add(k); swapPlace(pl); });
      el.querySelectorAll('[data-place-more]').forEach(b => b.onclick = e => { e.preventDefault(); pl.more = true; swapPlace(pl); });
      el.querySelectorAll('[data-place-stage]').forEach(b => b.onclick = () => stagePlace(pl, +b.dataset.placeStage.split('|')[1], !!pl.opts.decision));
      el.querySelectorAll('[data-place-create]').forEach(b => b.onclick = e => { e.preventDefault(); const [, mid, i] = b.dataset.placeCreate.split('|'); placeCreate(+mid, +i); });
      el.querySelectorAll('[data-edit-first]').forEach(b => b.onclick = e => { e.preventDefault(); const [, mid, i] = b.dataset.editFirst.split('|'); editFirst(+mid, +i); });
      el.querySelectorAll('[data-sg-use]').forEach(b => b.onclick = e => { e.preventDefault(); const [, mid, i] = b.dataset.sgUse.split('|'); useOnCard(pl, +mid, +i); });
      el.querySelectorAll('[data-pdraft]').forEach(b => b.onclick = async () => {
        const [, mid, i] = b.dataset.pdraft.split('|'); const m = pl.messages.find(x => x.id === +mid); const d = m && (m.drafts || [])[+i]; if (!d) return;
        try { await api('/api/chat/drafts/open', { method: 'POST', body: JSON.stringify({ draft: d }) }); toast('Shown in Mailbird'); }
        catch (e) { toast('Mailbird did not open it (' + e.message + '); the draft is in its Drafts folder'); }
      });
      el.querySelectorAll('[data-open-task]').forEach(a => a.onclick = e => { e.preventDefault(); goFromPage(+a.dataset.openTask); });
      el.querySelectorAll('[data-goto-chat]').forEach(a => a.onclick = e => { e.preventDefault(); chat.current = +a.dataset.gotoChat; chat.threads = null; go('chat'); });
    });
  }
  // Review: the card's conversation, at the bottom of the card (frame 4). A new card starts with an empty box.
  function reviewPlaceHtml(id) {
    if (draft.askFor !== id) { draft.ask = ''; draft.askFor = id; }
    const pl = placeOf('review', id);
    if (!pl.loaded) loadPlace(pl);
    return placeHtml(pl, { decision: true, title: 'Ask Claude about this task', hint: 'the conversation stays on this card',
      box: { id: 'rv-ask', key: 'ask', first: 'Ask Claude about this task, e.g. “which steps are left?”; what it proposes stages with your decision', next: 'Ask a follow-up, or say what to change' } });
  }
  // Today, Timeline and Projects: the Today box's conversation, under the box, once it has a message or a turn
  // runs. Loaded once per page load, so a conversation of the last 12 hours is there after a reload. Close
  // empties it here; the next sentence starts a new thread (`fresh`), the closed one stays in Chat. The closed
  // thread's id is remembered in this browser, so a reload does not draw it again; a newer thread is drawn.
  function todayPlaceHtml() {
    const pl = placeOf('today', null);
    if (!pl.loaded) loadPlace(pl);
    if (!pl.messages.length && !pl.live) return '';
    return `<div class="ptoday">${placeHtml(pl, { decision: false, title: 'Claude', hint: 'also kept as a thread in Chat',
      box: { id: 'today-ask', key: 'askToday', first: 'Ask a follow-up', next: 'Ask a follow-up' } })}<button class="btn small pclose" data-place-close="today:" ${pl.live ? 'disabled' : ''}>Close</button></div>`;
  }
  // An opened task (its row, or the task page): the conversation about it, once Ask Claude or a canned button
  // was pressed there. One task at a time; it shares the thread of the task's Review card.
  const taskPlacesDrawn = new Set();      // a row Timeline lists twice (a section and Recently added) draws it once
  function taskPlaceHtml(id) {
    if (ui.askTask !== id || taskPlacesDrawn.has(id)) return '';
    taskPlacesDrawn.add(id);
    if (draft.askTaskFor !== id) { draft.askTask = ''; draft.askTaskFor = id; }
    const pl = placeOf('task', id);
    if (!pl.loaded) loadPlace(pl);
    return placeHtml(pl, { decision: false, title: 'Ask Claude about Task-' + id, hint: 'the conversation stays on this task',
      box: { id: 'task-ask', key: 'askTask', first: 'Ask about this task', next: 'Ask a follow-up' } });
  }
  // The phone's keyboard: --kb is its height (what the visual viewport lost at the bottom), so a sheet or the Review
  // card can pad for it; while a text box in the panel or the sheet has focus, nothing pinned covers it (kb-open).
  function fitKeyboard() {
    const vv = window.visualViewport; if (!vv) return;
    document.documentElement.style.setProperty('--kb', Math.max(0, Math.round(innerHeight - vv.height - vv.offsetTop)) + 'px');
    const a = document.activeElement;
    if (document.body.classList.contains('kb-open') && a && a.matches('input, textarea') && !a.closest('#aloud')) {      // a smaller window: the box stays in view (the sticky bar's is)
      const r = a.getBoundingClientRect(), big = document.body.classList.contains('kb-note') && document.querySelector('#panel .review .card .rvbar');
      if (r.top < 0 || r.bottom > vv.height - (big ? big.offsetHeight : 0)) showBox(a, false);      // above Review's decisions too
    }
  }
  // A box into view: a box in the New task sheet scrolls the sheet alone (scrollIntoView would also scroll the list
  // under the fixed sheet, which the user then finds moved when it closes); any other box is centred on the page.
  function showBox(t, smooth) {
    const sh = t.closest('#sheet');
    if (!sh) { t.scrollIntoView({ block: 'center', behavior: smooth ? 'smooth' : 'auto' }); return; }
    const r = t.getBoundingClientRect(), s = sh.getBoundingClientRect(), vv = window.visualViewport, bottom = Math.min(s.bottom, vv ? vv.offsetTop + vv.height : innerHeight);
    if (r.top < s.top) sh.scrollTop -= s.top - r.top + 12; else if (r.bottom > bottom) sh.scrollTop += r.bottom - bottom + 12;
  }
  if (window.visualViewport) { visualViewport.addEventListener('resize', fitKeyboard); visualViewport.addEventListener('scroll', fitKeyboard); }
  // Review aloud's typed answer (#aloud) is a box too: the bottom bars hide while it has focus. The bar it sits in is sticky
  // at the top, so it is never scrolled into view (that would move the card under it).
  const typesText = el => el && el.matches && el.matches('textarea, input:not([type=checkbox]):not([type=radio]):not([type=button]):not([type=submit])') && !!el.closest('#panel, #sheet, #aloud');
  document.addEventListener('focusin', e => {
    if (!PHONE() || !typesText(e.target)) return;
    document.body.classList.add('kb-open');
    // Review's note box keeps the four decisions (the note is Done's outcome); they sit just above the keyboard. The
    // class outlives the box's blur by the same moment as kb-open, so the tap that blurred it lands on Done.
    document.body.classList.toggle('kb-note', e.target.id === 'rv-note');
    if (refocusing) return;      // a redraw put the focus back: the box is where it was
    if (e.target.closest('#aloud')) return;      // the sticky bar is in view already
    const t = e.target;
    setTimeout(() => { if (document.activeElement === t) showBox(t, !window.matchMedia('(prefers-reduced-motion: reduce)').matches); }, 300);
  });
  // A moment later, and only when no text box took the focus: a tap that blurs a box near the bottom (a picker's hit
  // under a phone task page's More) must land on what was under the finger before the pinned bars come back (stage 6).
  document.addEventListener('focusout', () => setTimeout(() => { if (!typesText(document.activeElement)) document.body.classList.remove('kb-open', 'kb-note'); }, 300));
  let logData = null;
  // The Usage view's summary (GET /api/usage): kept while a newer one loads; a reload of the Log marks it stale.
  let usageData = null, usageLoading = 0, usageErr = '';
  async function loadLog() { logData = await api('/api/log?limit=' + logLimit); if (usageData) usageData.stale = true; usageErr = ''; render(); }
  // The Log has four views of the same two lists (SPEC §9): Timeline merges changes and runs by time,
  // newest first; Changes and Runs show one list; All stacks both. The choice is remembered.
  const RUN_NAMES = { 'notion_mirror': 'mirror', 'sync-file': 'recording', 'chat-turn': 'chat', 'planner-morning': 'planner', 'today-summary': 'summary', 'today_summary': 'summary',
    'mail-triage': 'mail triage', 'mail_triage': 'mail triage', 'mail_sweep': 'mail sweep', 'canvas_sweep': 'canvas sweep', 'slack_sweep': 'slack sweep', 'calendar_sweep': 'calendar sweep',
    'morning_brief': 'brief', 'review_push': 'review nudge', 'reminder': 'reminder', 'refresh': 'refresh', 'expire': 'expire',
    'ripple': 'ripple', 'filing': 'filing', 'check': 'check', 'aloud-turn': 'review aloud', 'stats_snapshot': 'snapshot', 'followups': 'follow-up questions', 'tagging': 'tagging', 'tags': 'tagging',
    'highlight': 'highlight', 'highlights': 'highlights', 'stats_stale': 'public page reminder' };
  const ROUTINE = new Set(['notion_mirror', 'mail_sweep', 'canvas_sweep', 'slack_sweep', 'calendar_sweep', 'reminder', 'review_push', 'expire']);
  const SOURCE_NAMES = { ui: 'you', review: 'review', plaud: 'recording', planner: 'planner', canvas: 'canvas', mail: 'mail', connector: 'Claude', skill: 'Claude Code', chat: 'chat', automation: 'automation', ripple: 'ripple', ntfy: 'reminder', command: 'you', import: 'import', assistant: 'Claude, in Review aloud', said: 'you, aloud', tagging: 'tagging' };
  const logWhen = iso => iso ? new Date(iso).toLocaleString([], { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' }) : '';
  const logVal = v => v === null || v === undefined ? '—' : typeof v === 'object' ? esc(JSON.stringify(v)) : esc(String(v));
  const routine = r => r.ok && !Number(r.cost_usd) && ROUTINE.has(r.kind);
  const shownRuns = () => logData.runs.filter(r => !(logQuiet && routine(r)));
  // A link change in words, without the task code every Log surface prints first; null for the `in` row
  // (the other task's row of the same relation says it).
  // A merged task reopened: its batch also removes the task's same_as, and the two read as one thing.
  const reopenedIn = (b, id) => !!b && b.changes.some(x => x.task_id === id && x.field === 'status' && x.new === 'open');
  const unmerge = c => !!c && c.field === 'link' && c.new == null && !!c.old && c.old.kind === 'same_as' && c.old.dir !== 'in';
  function logLinkWords(c, b) {
    if (!c || c.field !== 'link') return null;
    const v = c.new != null ? c.new : c.old;
    if (!v || v.dir === 'in') return null;
    if (unmerge(c) && reopenedIn(b, c.task_id)) return `reopened (was merged into Task-${v.other})`;
    return linkPredicate(v.kind, v.other, c.new == null);
  }
  const noteAfter = c => c.note ? ` <span class="cnote">— ${esc(c.note)}</span>` : '';
  function changeLines(b) {
    return b.changes.filter(c => c.field !== 'link' || logLinkWords(c)).map(c => c.field === 'link' ? `<div class="logc"><span class="code">Task-${c.task_id}</span> <span class="name">${esc(c.task_name || '')}</span> <span class="f">${esc(logLinkWords(c, b))}</span>${noteAfter(c)}</div>`
      : c.field === 'evidence' ? `<div class="logc">${c.task_id ? `<span class="code">Task-${c.task_id}</span> <span class="name">${esc(c.task_name || '')}</span>` : '<span class="code">suggestion</span>'} <span class="f">evidence #${c.new && c.new.evidence_id}</span> ${esc((c.new || {}).verdict || '')}</div>`
      : c.field === 'created' ? `<div class="logc"><span class="code">Task-${c.task_id}</span> <span class="name">${esc(c.task_name || '')}</span> <span class="f">created</span></div>`
      : c.field === 'thread' || c.field === 'time' || c.field === 'answer' || c.field === 'planned' || (c.field === 'reminder' && (c.new || {}).snoozed) ? `<div class="logc"><span class="code">Task-${c.task_id}</span> <span class="name">${esc(c.task_name || '')}</span> <span class="f">${esc(fieldSaid(c))}</span>${noteAfter(c)}</div>`
      : `<div class="logc"><span class="code">Task-${c.task_id}</span> <span class="name">${esc(c.task_name || '')}</span> <span class="f">${esc(c.field)}</span> ${logVal(c.old)} → ${logVal(c.new)}${noteAfter(c)}</div>`).join('');
  }
  // One line for a batch: per task, the change that matters most (a status over a date over a note).
  function batchLine(b) {
    const NOISE = new Set(['completed_at', 'closed_by', 'due_is_datetime', 'last_reviewed_at', 'close_on_sent_to']);
    const RANK = { status: 5, created: 5, due: 4, snoozed_until: 3, reminder: 3, close_on_sent_since: 3, thread: 3 };
    const cause = b.cause || {}, from = Array.isArray(cause.from) && cause.from.length ? cause.from[0] : null;
    if (cause.kind === 'ripple' && from != null) {
      const k = new Set(b.changes.filter(c => c.task_id && !NOISE.has(c.field)).map(c => c.task_id)).size;
      return `Ripple from Task-${from}: ${k} task${k === 1 ? '' : 's'} updated` + (cause.cause_undone_at && !b.undone_at ? ' · cause undone, kept' : '');
    }
    if (b.source === 'tagging' && b.changes.some(c => c.field === 'tags')) return tagsTagged(b);
    const said = b.source === 'review' && saidToClaude(cause) ? ' · said to Claude' : '';      // a review staged by speech (design 7.6)
    const per = new Map();
    for (const c of b.changes) {
      if (NOISE.has(c.field)) continue;
      const v = c.new;
      if (c.field === 'link' && !logLinkWords(c)) continue;
      const label = c.field === 'link' ? logLinkWords(c, b) : c.field === 'status' ? (v === 'open' ? 'reopened' : String(v)) : c.field === 'created' ? 'created' : c.field === 'due' ? (v ? 'due ' + String(v).slice(0, 10) : 'due date removed')
        : c.field === 'snoozed_until' ? (v ? 'later, back ' + String(v).slice(0, 10) : 'back from later') : c.field === 'reminder' ? ((v || {}).snoozed ? fieldSaid(c) : 'reminder set') : c.field === 'top_rank' ? (v ? 'Top' : 'unpinned')
        : c.field === 'evidence' ? ((v || {}).verdict === 'dismissed' ? 'dismissed' : 'seen') : c.field === 'thread' || c.field === 'time' || c.field === 'answer' || c.field === 'planned' ? fieldSaid(c) : c.field === 'close_on_sent_since' ? (v ? 'closes on send' : 'watch ended') : c.field.replace(/_/g, ' ');
      const key = c.task_id || 'e' + ((v || {}).evidence_id || '');
      // an added same_as (a merge) outranks everything; a removed one only as part of a reopen, which it then says
      const r = c.field === 'link' ? ((v || {}).kind === 'same_as' ? 6 : unmerge(c) && reopenedIn(b, c.task_id) ? 5.5 : 4) : RANK[c.field] || 1, cur = per.get(key);
      if (!cur || r > cur.r) per.set(key, { r, label, id: c.task_id });
    }
    const items = [...per.values()];
    if (!items.length) return 'no changes';
    const after = from != null ? `after Task-${from} · ` : '';
    if (items.length > 2 && items.every(i => i.label === items[0].label)) return `${after}${items.length} tasks · ${items[0].label}${said}`;
    return after + items.slice(0, 3).map(i => (i.id ? `Task-${i.id} ` : 'suggestion ') + i.label).join(' · ') + (items.length > 3 ? ` · +${items.length - 3} more` : '') + said;
  }
  // One changed field in words, lower case ("due Nov 3 → Nov 5", "note added: “…”"): the Log's digest and History.
  function fieldSaid(c) {
    const short = v => { const t = String(v); return t.length > 16 && /^\d{4}-\d\d-\d\dT/.test(t) ? t.slice(0, 16).replace('T', ' ') : t; };
    const cut = (t, n) => { t = String(t).replace(/\s+/g, ' ').trim(); return t.length > n ? t.slice(0, n - 1) + '…' : t; };
    const o = c.old, v = c.new;
    if (c.field === 'status') return v === 'open' ? 'reopened' : String(v);
    if (c.field === 'created') return 'created';
    if (c.field === 'due') return v ? (o ? `due ${short(o)} → ${short(v)}` : `due ${short(v)}`) : 'due date removed';
    if (c.field === 'snoozed_until') return v ? `later, back ${short(v)}` : 'back from later';
    // a notification's Snooze is a new reminder marked `snoozed` (reminders.act)
    if (c.field === 'reminder' && v && v.snoozed && v.fire_at) return 'reminder snoozed to ' + fmtWhen(v.fire_at);
    if (c.field === 'reminder') return 'reminder ' + (v && v.fire_at ? short(v.fire_at) : 'set') + (v && v.repeat ? ' · ' + v.repeat : '');
    if (c.field === 'top_rank') return v ? (o ? `Top ${o} → ${v}` : 'pinned to Top') : 'unpinned';
    if (c.field === 'longterm') return v ? 'long-term' : 'not long-term';
    if (c.field === 'hard') return v ? 'hard deadline' : 'soft date';
    if (c.field === 'planned') return v ? PLAN_WORD.plannedFor.replace('{day}', () => dayWords(v)) : PLAN_WORD.cleared;      // the planned day: History's "Planned for Thu Dec 3."
    if (c.field === 'waiting_on') return v ? 'waiting on ' + cut(v, 50) : 'no longer waiting';
    if (c.field === 'close_on_sent_since') return v ? 'closes when the mail is sent' : 'sent-mail watch ended';
    if (c.field === 'evidence') return 'evidence #' + ((v || {}).evidence_id || '?') + ' ' + ((v || {}).verdict || '');
    // stats (stage 1a): a time answer, a start mark, why a dropped task went; never the record's JSON
    if (c.field === 'time') return v && v.kind === 'start' ? 'started working on it' : v && v.kind === 'took' ? 'your time: ' + timeSaid(v.bucket) + (o && o.kind === 'took' ? ` (was ${timeSaid(o.bucket)})` : '') : 'your time: taken back';
    // a tag answer (Check tags', Review's tag question: task stats 1t), never "why it went"
    if (c.field === 'answer' && ((v && v.kind === 'tag') || (!v && o && o.kind === 'tag'))) return 'the tag: ' + (v ? TAG_ANSWER_WORD[v.answer] || 'not sure' : 'taken back') + (v && o && o.answer ? ` (was ${TAG_ANSWER_WORD[o.answer] || 'not sure'})` : '');
    if (c.field === 'answer') return 'why it went: ' + (v ? DROP_WORD[v.answer] || 'not sure' : 'taken back') + (v && o && o.answer ? ` (was ${DROP_WORD[o.answer] || 'not sure'})` : '');
    if (c.field === 'tags') return tagsSaid(c);
    if (c.field === 'thread') return v && v.subject ? `follows the mail thread “${cut(v.subject, 80)}”` : v ? 'follows a mail thread' : 'no longer follows the mail thread';
    if (c.field === 'context' || c.field === 'why_now') { const added = o && v && String(v).startsWith(String(o)) ? String(v).slice(String(o).length) : v;
      return (c.field === 'context' ? (o && v && String(v).startsWith(String(o)) ? 'note added: ' : 'context: ') : 'why now: ') + '“' + cut(added == null ? '' : added, 180) + '”'; }
    return c.field.replace(/_/g, ' ') + ' ' + (v === null || v === undefined ? 'cleared' : '→ ' + cut(typeof v === 'object' ? JSON.stringify(v) : v, 60));
  }
  // A time answer's bucket in History's and the Log's words, lower case ("a few hours", "not sure").
  function timeSaid(b) { return String(TIME_WORD[TIME_KEYS.includes(b) ? b : 'unsure']).toLowerCase(); }
  // An opened batch in the Timeline: one line per task saying what happened to it, in words. The
  // bookkeeping that rides along (completed_at, closed_by, last_reviewed_at) is left to the Changes view.
  function batchDigest(b) {
    const QUIET = new Set(['completed_at', 'closed_by', 'due_is_datetime', 'last_reviewed_at', 'close_on_sent_to']);
    const per = new Map();
    for (const c of b.changes) {
      const k = c.task_id || 'e'; if (!per.has(k)) per.set(k, { id: c.task_id, name: c.task_name, said: [], quiet: 0, skipped: 0 }); const g = per.get(k);
      if (c.field === 'link') { const w = logLinkWords(c, b); w ? g.said.push(w + (c.note ? ' — ' + c.note : '')) : g.skipped++; continue; }
      if (c.field === 'status' && c.new === 'open' && b.changes.some(x => x.task_id === c.task_id && unmerge(x))) continue;      // said by the link: "reopened (was merged into …)"
      QUIET.has(c.field) ? g.quiet++ : g.said.push(fieldSaid(c) + (c.note ? ' — ' + c.note : ''));
    }
    const lead = b.source === 'tagging' && per.size > 1 && b.changes.some(c => c.field === 'tags') ? `<div class="logc dg"><span class="what">${esc(tagsTagged(b))}</span></div>` : '';
    return lead + [...per.values()].filter(g => g.said.length || g.quiet || !g.skipped).map(g => `<div class="logc dg">${g.id ? `<span class="code">Task-${g.id}</span> <span class="name">${esc(g.name || '')}</span>` : '<span class="code">suggestion</span>'}
      <span class="what">${g.said.length ? g.said.map(esc).join(' · ') : 'reviewed, kept as it is'}</span></div>`).join('') || '<div class="hint">No field changed.</div>';
  }
  function changesHtml() {
    return logData.batches.map(b => `<div class="logb ${b.undone_at ? 'undone' : ''}">
        <div class="loghead"><b>#${b.id}</b> <span class="chip">${esc(batchWho(b) || b.source)}</span>${b.source === 'review' && saidToClaude(b.cause) ? ' <span>said to Claude</span>' : ''} <span>${logWhen(b.applied_at || b.created_at)}</span> <span>${b.changes.length} change${b.changes.length === 1 ? '' : 's'}</span>
          ${b.undone_at ? `<span class="chip">undone ${logWhen(b.undone_at)}</span>` : b.changes.length ? `<span class="spacer"></span><button class="btn small" data-undo="${b.id}">Undo</button>` : ''}</div>
        ${changeLines(b)}</div>`).join('') || '<div class="empty">No batches yet.</div>';
  }
  // One run's tokens: all four counts together, the split in the title; blank when the run recorded none.
  function runTokensHtml(r) {
    if ([r.input_tokens, r.cache_read_tokens, r.cache_write_tokens, r.output_tokens].every(v => v == null)) return '<td></td>';
    const inn = Number(r.input_tokens) || 0, cached = (Number(r.cache_read_tokens) || 0) + (Number(r.cache_write_tokens) || 0), out = Number(r.output_tokens) || 0;
    return `<td title="${usageCount(inn)} in · ${usageCount(cached)} cached · ${usageCount(out)} out">${usageCount(inn + cached + out)}</td>`;
  }
  function runsHtml() {
    const runs = shownRuns();
    return runs.length ? `<div class="scroll"><table class="runs"><tr><th>Run</th><th>Started</th><th>Took</th><th>Cost</th><th>Tokens</th><th>Result</th></tr>${runs.map(r => `<tr class="${r.ok ? '' : 'bad'}"><td>${esc(r.kind)}</td><td>${logWhen(r.started_at)}</td><td>${r.duration_ms ? Math.round(r.duration_ms / 1000) + ' s' : ''}</td><td>${r.cost_usd != null ? '$' + Number(r.cost_usd).toFixed(2) : ''}</td>${runTokensHtml(r)}<td>${esc(r.error || r.summary || (r.ok ? 'ok' : ''))}</td></tr>`).join('')}</table></div>`
      : `<div class="note">${logData.runs.length ? 'Only routine runs in this window; untick “Hide routine runs” to see them.' : 'Nothing has run yet. Reminders, sweeps, the brief and the Claude runs with their cost land here when they do something.'}</div>`;
  }
  // Changes and runs as one list, newest first, under a heading per day. A row is one line; a click
  // opens it (a batch's field changes, a run's whole result). Where one list was cut at the limit
  // the timeline stops at that list's oldest entry, so its tail never shows one kind only.
  function timelineHtml() {
    const at = x => Date.parse(x.applied_at || x.created_at || x.started_at) || 0;
    const cut = Math.max(logData.more && logData.more.batches && logData.batches.length ? Math.min(...logData.batches.map(at)) : 0, logData.more && logData.more.runs && logData.runs.length ? Math.min(...logData.runs.map(at)) : 0);
    const items = [...logData.batches.map(b => ({ t: at(b), b })), ...shownRuns().map(r => ({ t: at(r), r }))].filter(i => i.t >= cut).sort((x, y) => y.t - x.t);
    if (!items.length) return '<div class="empty">Nothing has happened yet.</div>';
    const dayKey = t => new Date(t).toDateString(), today = new Date().toDateString(), yest = new Date(Date.now() - 86400000).toDateString();
    const dayLabel = t => { const k = dayKey(t), d = new Date(t).toLocaleDateString([], { weekday: 'long', month: 'short', day: 'numeric' }); return k === today ? 'Today · ' + d : k === yest ? 'Yesterday · ' + d : d; };
    const time = t => new Date(t).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
    let out = '', day = null;
    for (const i of items) {
      if (dayKey(i.t) !== day) { day = dayKey(i.t); const same = items.filter(x => dayKey(x.t) === day), cost = same.reduce((a, x) => a + (x.r ? Number(x.r.cost_usd) || 0 : 0), 0);
        out += `${out ? '</div>' : ''}<h4 class="tlday">${dayLabel(i.t)}<span class="n">${same.filter(x => x.b).length} change batch${same.filter(x => x.b).length === 1 ? '' : 'es'} · ${same.filter(x => x.r).length} run${same.filter(x => x.r).length === 1 ? '' : 's'}${cost ? ' · $' + cost.toFixed(2) : ''}</span></h4><div class="tlist">`; }
      if (i.b) {
        const b = i.b, key = 'b' + b.id, open = logOpen.has(key);
        out += `<div class="tl change ${b.undone_at ? 'undone' : ''} ${open ? 'open' : ''}" data-tl="${key}"><span class="t">${time(i.t)}</span><span class="chip k">${esc(batchWho(b, true) || SOURCE_NAMES[b.source] || b.source)}</span>
          <span class="m"><span class="code">#${b.id}</span> ${esc(batchLine(b))}</span><span class="x">${b.undone_at ? 'undone' : `${b.changes.length} change${b.changes.length === 1 ? '' : 's'}`}</span>
          ${b.undone_at || !b.changes.length ? '<span class="nobtn"></span>' : `<button class="btn small" data-undo="${b.id}">Undo</button>`}<span class="car" aria-hidden="true"></span>
          ${open ? `<div class="more">${batchDigest(b)}<div class="hint">Every field, old → new, is in the Changes view (#${b.id}).</div></div>` : ''}</div>`;
      } else {
        const r = i.r, key = 'r' + r.id, open = logOpen.has(key), text = r.error || r.summary || (r.ok ? 'ok' : 'failed');
        const claude = r.claude != null ? Number(r.claude) === 1 : Number(r.cost_usd) > 0;     // the flag; an older row without one: a cost
        out += `<div class="tl run ${r.ok ? '' : 'bad'} ${claude ? 'claude' : ''} ${open ? 'open' : ''}" data-tl="${key}"><span class="t">${time(i.t)}</span><span class="chip k">${esc(RUN_NAMES[r.kind] || r.kind)}</span>
          <span class="m">${esc(text)}</span><span class="x">${Number(r.cost_usd) ? '$' + Number(r.cost_usd).toFixed(2) + ' · ' : ''}${r.duration_ms >= 1000 ? Math.round(r.duration_ms / 1000) + ' s' : ''}</span><span class="nobtn"></span><span class="car" aria-hidden="true"></span></div>`;
      }
    }
    return out + '</div>';
  }
  // The Usage view (Review aloud plan 1.5): what each Claude feature ran and would cost at API prices, over the
  // last 7 or 30 of the owner's days. It is loaded when first shown and when the window changes.
  async function loadUsage() {
    const d = usageDays; usageLoading = d;
    try { const u = await api('/api/usage?days=' + d); if (d === usageDays) { usageData = u; usageErr = ''; } }
    catch (e) { if (d === usageDays) usageErr = e.detail || e.message || 'failed'; }
    finally { usageLoading = 0; }
    render();
  }
  // $ and two decimals; below one cent four, so a run of a tenth of a cent is not $0.00.
  function usageMoney(n) {
    n = Number(n) || 0;
    return n === 0 ? '$0.00' : '$' + n.toFixed(Math.abs(n) < 0.01 ? 4 : 2);
  }
  function usageCount(n) {
    n = Number(n) || 0;
    return n < 10000 ? String(Math.round(n)).replace(/\B(?=(\d{3})+(?!\d))/g, ',') : n < 999950 ? (n / 1000).toFixed(1) + 'k' : (n / 1e6).toFixed(1) + 'M';
  }
  function usageTime(s) {
    s = Number(s) || 0;
    return s < 100 ? Math.round(s) + ' s' : Math.round(s / 60) + ' min';
  }
  // "2026-11-19" as "Thu Nov 19": the day as the server counted it, whatever this browser's zone.
  function usageDay(iso) {
    const m = /^(\d{4})-(\d\d)-(\d\d)/.exec(String(iso || ''));
    if (!m) return String(iso || '');
    const d = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3]));
    return ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'][d.getUTCDay()] + ' ' + ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'][d.getUTCMonth()] + ' ' + d.getUTCDate();
  }
  function usageSwitchHtml(days) {
    return `<div class="seg useg" role="group" aria-label="Window">${[7, 30].map(d => `<button data-usagedays="${d}" aria-pressed="${days === d}">${d} days</button>`).join('')}</div>`;
  }
  // A cost with + : some runs ended without reporting one (a timeout, a crash), so the sum is at least this.
  function usageCost(f) {
    const k = Number(f.unknown_cost) || 0;
    return k ? `<span title="${k} run${k === 1 ? '' : 's'} ended without reporting a cost">${usageMoney(f.cost_usd)}+</span>` : usageMoney(f.cost_usd);
  }
  // Review aloud's sessions of the window, newest first: a row each, also one that never needed Claude; nothing at all with none.
  // Sentences count only turns that reached Claude; one handed off that never ran (no program, a failed start) is "(N did not
  // run)" beside it (B8). The last column is the Claude turns' own seconds, not the session's length.
  function usageSessionsHtml(u) {
    const list = (u || {}).sessions || [], more = Number((u || {}).sessions_more) || 0;
    if (!list.length) return '';
    const row = x => {
      const n = Number(x.sentences) || 0, sh = Number(x.short) || 0, nr = Number(x.not_run) || 0;
      const nrw = nr ? `(${nr} did not run)` : '', didnt = nr ? ` <span class="unrun" title="Handed to Claude, but no Claude run started">${nrw}</span>` : '';
      // on a phone the figure's name follows it (data-l) and the "did not run" after that; the span is the table's
      return `<tr><td>${esc(usageDay(x.day || x.started_at))}${x.clock ? ' ' + esc(x.clock) : ''}</td><td data-l="">${x.device ? esc(x.device) : '—'}</td><td class="num" data-l="${n === 1 ? 'sentence' : 'sentences'}${nr ? ' ' + nrw : ''}">${n}${didnt}</td><td class="num" data-l="short">${sh}</td><td class="num cost">${usageCost(x)}</td><td class="num">${usageTime(x.seconds)}</td></tr>`;
    };
    return `<h3 class="usub">Review aloud sessions</h3><div class="scroll"><table class="utable usess"><thead><tr><th>Started</th><th>Device</th><th class="num">Sentences</th><th class="num">Short answers</th><th class="num">At API prices</th><th class="num">Claude time</th></tr></thead>
      <tbody>${list.map(row).join('')}</tbody></table></div>${more ? `<p class="hint umore">and ${more} more in this window</p>` : ''}`;
  }
  // The route's answer drawn: one line, a bar per day, a row per feature with the window's total, the note.
  function usageHtml(u) {
    u = u || {};
    const t = u.total || {}, feats = u.features || [], days = u.by_day || [], n = Number(t.runs) || 0, span = Number(u.days) || days.length;
    const sw = usageSwitchHtml(span);
    if (!n && !feats.length) return `<div class="uview"><div class="uhead">${sw}</div><div class="empty">No Claude runs in this window.</div>${usageSessionsHtml(u)}</div>`;
    const runs = k => `${k} run${k === 1 ? '' : 's'}`;
    const line = `<p class="uline">Today ${usageMoney((u.today || {}).cost_usd)} · last ${span} days ${usageMoney(t.cost_usd)} · ${runs(n)}</p>`;
    const max = Math.max(0, ...days.map(d => Number(d.cost_usd) || 0));
    const bars = days.map(d => {
      const c = Number(d.cost_usd) || 0, k = Number(d.runs) || 0;
      const h = c > 0 && max > 0 ? Math.max(4, Math.round(c / max * 100)) : k ? 4 : 0;
      return `<span class="ubar" title="${esc(usageDay(d.day))}: ${usageMoney(c)}, ${runs(k)}"><i style="height:${h}%"></i></span>`;
    }).join('');
    const strip = days.length ? `<div class="ustrip" role="img" aria-label="Cost per day">${bars}</div><div class="uaxis"><span>${esc(usageDay(days[0].day))}</span><span>${esc(usageDay(days[days.length - 1].day))}</span></div>` : '';
    // Tokens in counts what was read from and written to the cache too; a row whose runs never reported tokens is —, some of them +.
    const tok = (f, v, title) => {
      const r = Number(f.runs) || 0, un = Number(f.untracked) || 0;
      if (r && un >= r) return '<span class="untracked" title="No tokens were recorded for these runs">—</span>';
      const why = [title, un ? `${un} of ${r} runs recorded no tokens` : ''].filter(Boolean).join('; ');
      return `<span${why ? ` title="${esc(why)}"` : ''}>${usageCount(v)}${un ? '+' : ''}</span>`;
    };
    const row = (f, name, cls) => {
      const inn = (Number(f.input_tokens) || 0) + (Number(f.cache_read_tokens) || 0) + (Number(f.cache_write_tokens) || 0), bad = Number(f.failed) || 0;
      const split = `${usageCount(f.input_tokens)} new, ${usageCount(f.cache_read_tokens)} read from the cache, ${usageCount(f.cache_write_tokens)} written to it`;
      // data-l names a figure where a phone draws the row as a line instead of a table row (app.css)
      return `<tr${cls ? ` class="${cls}"` : ''}><td>${name}</td><td class="num" data-l="${Number(f.runs) === 1 ? 'run' : 'runs'}">${Number(f.runs) || 0}</td><td class="num${bad ? '' : ' nofail'}" data-l="failed">${bad ? `<span class="bad">${bad}</span>` : '<span class="zero">0</span>'}</td>
        <td class="num" data-l="in">${tok(f, inn, split)}</td><td class="num" data-l="out">${tok(f, f.output_tokens)}</td><td class="num cost">${usageCost(f)}</td><td class="num">${usageTime(f.seconds)}</td></tr>`;
    };
    const table = `<div class="scroll"><table class="utable"><thead><tr><th>Feature</th><th class="num">Runs</th><th class="num">Failed</th><th class="num">Tokens in</th><th class="num">Tokens out</th><th class="num">At API prices</th><th class="num">Time</th></tr></thead>
      <tbody>${feats.map(f => row(f, esc(f.feature))).join('')}</tbody>${feats.length > 1 ? `<tfoot>${row(t, 'All', 'total')}</tfoot>` : ''}</table></div>`;
    const cs = String(u.complete_since || '').slice(0, 10), inside = cs && days.length && cs >= String(days[0].day) && cs <= String(days[days.length - 1].day);
    // what + and — mean, said once for a phone, where there are no titles to hover
    const legend = feats.some(f => Number(f.untracked) || Number(f.unknown_cost)) ? '<p class="hint ulegend">+ some of these runs recorded no tokens or no cost; — none of them recorded tokens.</p>' : '';
    const note = `<p class="hint unote">What these runs would cost at API prices. On a subscription it is not a bill, and Claude does not report how much of the plan's limit a run used.${inside ? ` Tokens are recorded from ${esc(usageDay(cs))}; earlier runs show only the cost logged at the time.` : ''}</p>`;
    // Stage 4: the web lookups' searches and pages read, and that a search's own fee may not be inside the figure.
    const web = feats.find(f => f && f.note === 'search_fee_unknown');
    const webLine = web ? '<p class="hint ulookups">' + esc(LOOKUP_WORD.usage.replace('{s}', () => String(Number(web.searches) || 0)).replace('{f}', () => String(Number(web.fetches) || 0))) + ' ' + esc(LOOKUP_WORD.fee) + '</p>' : '';
    return `<div class="uview"><div class="uhead">${line}${sw}</div>${strip}${table}${legend}${webLine}${usageSessionsHtml(u)}${note}</div>`;      // the legend is the feature table's (B8)
  }
  // The Usage view in the Log: the summary for the chosen window, asked for when missing, stale or for another window.
  function usageBody() {
    const have = usageData && usageData.days === usageDays;
    if ((!have || usageData.stale) && !usageLoading && !usageErr) loadUsage();
    const err = usageErr ? `<div class="note">Usage could not be read: ${esc(usageErr)}</div>` : '';
    if (have) return err + usageHtml(usageData);
    return `<div class="uview"><div class="uhead">${usageSwitchHtml(usageDays)}</div>${err || '<div class="empty">Loading usage…</div>'}</div>`;
  }
  function renderLog() {
    if (!logData) { loadLog(); egressData = null; egressErr = ''; return '<div class="empty">Loading log…</div>'; }
    const views = [['timeline', 'Timeline', ''], ['changes', 'Changes', logData.batches.length], ['runs', 'Runs', shownRuns().length], ['all', 'All', ''], ['usage', 'Usage', ''], ['left', LOOKUP_WORD.whatLeft, '']];
    const bar = `<div class="logbar"><div class="seg" role="tablist" aria-label="Log view">${views.map(([k, l, n]) => `<button role="tab" data-logview="${k}" aria-selected="${logView === k}">${l}${n !== '' ? `<span class="n">${n}</span>` : ''}</button>`).join('')}</div>
      ${logView === 'changes' || logView === 'usage' || logView === 'left' ? '' : `<label class="quiet" title="The Notion mirror, the sweeps, reminders and the review nudge when they cost nothing and did not fail"><input type="checkbox" id="log-quiet" ${logQuiet ? 'checked' : ''}> Hide routine runs</label>`}</div>`;
    const more = logView !== 'usage' && logView !== 'left' && logData.more && (logData.more.batches || logData.more.runs) && logLimit < 200 ? `<p class="logmore"><button class="btn small" id="log-more">Show older</button></p>` : '';
    const body = logView === 'timeline' ? timelineHtml() : logView === 'changes' ? changesHtml() : logView === 'runs' ? runsHtml() : logView === 'usage' ? usageBody() : logView === 'left' ? whatLeftBody()
      : `<h3>Changes</h3>${changesHtml()}<h3>Runs · automations and Claude</h3>${runsHtml()}`;
    return `<div class="log ${logView}">${bar}${body}${more}</div>`;
  }
  // Stage 4 (Task 5): Log → What left, the sixth view: what left this machine (GET /api/egress?days=7, newest first, at most
  // 500 rows): when, what kind, where to, what was sent (others' words, drawn as text), on whose word, and whether it went.
  let egressData = null, egressErr = '', egressLoading = false;
  async function loadEgress() {
    egressLoading = true;
    try { egressData = await api('/api/egress?days=7'); egressErr = ''; } catch (e) { egressErr = String((e && (e.detail || e.message)) || 'unknown'); }
    egressLoading = false;
    if (ui.tab === 'log' && logView === 'left' && !typingNow()) render();
  }
  function whatLeftBody() {
    if (!egressData && !egressLoading && !egressErr) loadEgress();
    if (egressErr) return `<div class="note">${esc(egressErr)}</div>`;
    if (!egressData) return `<div class="empty">${esc(LOOKUP_WORD.loading)}</div>`;
    return whatLeftHtml(Array.isArray(egressData.rows) ? egressData.rows : [], LOOKUP_WORD, LOOKUP_SAY, 7);
  }
  // The rows, pure: every string through esc; `what` (a question, a call's arguments) as others' words; nothing a link.
  function whatLeftHtml(rows, words, say, days) {
    if (!rows.length) return `<div class="empty">${esc(words.empty.replace('{n}', () => String(days)))}</div>`;
    const when = iso => { const d = new Date(iso || ''); return isNaN(d) ? String(iso || '') : d.toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }); };
    const row = r => {
      const ok = r.ok === 1 || r.ok === true ? words.sent : r.ok === 0 || r.ok === false ? words.notSent : words.unknown;
      const kind = r.kind === 'lookup' ? words.lookup : r.kind === 'source_call' ? words.source : r.kind === 'publish' ? words.publish : r.kind === 'handoff' ? words.handoff : String(r.kind || '');
      const who = Object.prototype.hasOwnProperty.call(say, r.confirmed_by) ? say[r.confirmed_by] : String(r.confirmed_by || '');
      return `<tr><td>${esc(when(r.at))}</td><td>${esc(kind)}</td><td>${esc(r.dest)}</td><td class="ewhat" data-others="what">${esc(r.what)}</td><td>${esc(who)}</td><td class="${r.ok === 0 || r.ok === false ? 'bad' : ''}">${esc(ok)}</td></tr>`;
    };
    return `<div class="scroll"><table class="utable eleft"><thead><tr><th>When</th><th>Kind</th><th>To</th><th>What was sent</th><th>On whose word</th><th>Went</th></tr></thead><tbody>${rows.map(row).join('')}</tbody></table></div>`;
  }
  let rippleInfo = null;    // GET /api/ripple, fetched with the settings (Settings → Claude says when ripples wait)
  async function loadSettings() { [settings, connectors, rippleInfo] = await Promise.all([api('/api/settings'), api('/api/connectors').catch(() => null), api('/api/ripple').catch(() => null), aloudInfo()]); render(); }
  // The ripple model's choices: the three names, plus the effective value when the config names another
  // (a full model id), first, so the page never says a model other than the one the runs use.
  function rippleModels(cur) {
    const names = ['sonnet', 'haiku', 'opus'];
    return cur && !names.includes(cur) ? [String(cur), ...names] : names;
  }
  function renderSettings() {
    if (!settings) { loadSettings(); return '<div class="empty">Loading settings…</div>'; }
    if (pushInfo === null) loadPush();
    if (aloud.voices === null) aloudVoices();      // the reading voices, asked each time Settings opens
    const e = settings.effective;
    const listenOn = settingsDirty.has('review.aloud.listen') ? !!settingsDirty.get('review.aloud.listen') : !!e['review.aloud.listen'];
    const sentencesOn = settingsDirty.has('review.aloud.sentences') ? !!settingsDirty.get('review.aloud.sentences') : !!e['review.aloud.sentences'];
    const f = (key, label, sub, control) => `<div class="field"><label for="s-${key}">${label}<span class="sub">${sub}</span></label><div>${control}</div></div>`;
    const num = (key, min, max) => `<input type="number" id="s-${key}" data-key="${key}" value="${e[key] == null ? '' : e[key]}" min="${min}" max="${max}" ${Number.isInteger(min) ? '' : 'step="0.05"'}>`;
    // A switch is its box and the word On inside one label: a tap on either toggles it (the row's title is a label
    // for the same box), 44 px tall on a phone; the change handler on the box still saves only that key.
    const bool = key => `<label class="sw"><input type="checkbox" id="s-${key}" data-key="${key}" ${e[key] ? 'checked' : ''}><span>On</span></label>`;   // effective has every key, its default filled in by the server
    const text = (key, w) => `<input type="text" id="s-${key}" data-key="${key}" value="${esc(e[key] || '')}" style="width:${w || '100%'}">`;
    const time = key => `<input type="time" id="s-${key}" data-key="${key}" value="${esc(e[key] || '')}">`;
    const accounts = (settings.accounts || []).map((a, i) => `<tr><td><input type="text" id="acc-${i}-address" data-acc="${i}" data-f="address" value="${esc(a.address)}" aria-label="Address"></td><td data-l="label"><input type="text" id="acc-${i}-display" data-acc="${i}" data-f="display" value="${esc(a.display || '')}" class="w-label" aria-label="Label"></td><td data-l="roles"><input type="text" id="acc-${i}-roles" data-acc="${i}" data-f="roles" value="${esc((a.roles || []).join(','))}" class="w-roles" aria-label="Roles"></td><td class="acc-on"><label class="sw" aria-label="Account on"><input type="checkbox" id="acc-${i}-enabled" data-acc="${i}" data-f="enabled" ${a.enabled ? 'checked' : ''}></label></td><td class="acc-del"><button class="btn small" data-accdel="${i}" aria-label="Remove this account">×</button></td></tr>`).join('');
    return `<div class="settings">
      ${settings.starter ? `<div class="note starter-note"><b>These are the starter settings</b> (<code>config/factotum.starter.yaml</code>): no name, no addresses, every input and output off, no brief, no planner, no automatic summary, no notifications. Ripples and filing are on: each is a small Claude run (a few cents) after something you did, and Undo takes back what it wrote; untick them under Claude to keep them off. To make Factotum your own, copy <code>config/factotum.example.yaml</code> to <code>config/factotum.yaml</code>, fill in your projects, your addresses and the integrations you use (docs/SETUP.md), and restart Factotum. A switch changed here is stored in the database and wins over the file.</div>` : `<div class="note">Overrides are stored in the database. Defaults and everything structural (projects, weights, sources, property names) live in <code>${esc(settings.config_file)}</code>; edit that file to adapt Factotum to another workflow.</div>`}
      <h3>Review and lifecycle</h3>
      ${f('notify.review_time', 'Review reminder', 'The evening review nudge, sent where reminders go. Quiet if you already reviewed today.', time('notify.review_time'))}
      ${f('lifecycle.fade_days', 'Backlog fade', 'Undated items fade after this many quiet days. A new mention resets the clock.', num('lifecycle.fade_days', 7, 120) + ' days')}
      ${f('lifecycle.fade_warn_days', 'Fade warning', 'Shown in Review this many days before fading.', num('lifecycle.fade_warn_days', 1, 14) + ' days')}
      ${f('lifecycle.last_call_days', 'Last call', 'Hard deadlines this far past due go to Review once, then lapse.', num('lifecycle.last_call_days', 1, 30) + ' days')}
      ${f('lifecycle.top_cap', 'Top cap', 'Soft limit on the Top rail.', num('lifecycle.top_cap', 3, 15))}
      ${f('lifecycle.review_cap', 'Items per sitting', 'Review stops and asks before going on after this many.', num('lifecycle.review_cap', 5, 50))}
      ${f('review.recommend', 'Suggest an answer', 'Review offers one answer where what Factotum already knows supports it, with the reason under it (key a). Free: no Claude run. It stages nothing until you press it, and never suggests closing a task that is on Top, due firmly within two days, or linked to open work.', bool('review.recommend'))}
      ${f('review.group_alike', 'Group alike new tasks', 'The new tasks of one recording, one course or one mail thread come as one item: Keep all, or decide each, or One by one. Free. A review already begun keeps its groups when this changes.', bool('review.group_alike'))}
      ${f('review.aloud.enabled', 'Review aloud', 'Factotum reads each Review item aloud. You answer by tapping, typing or, with listening on, speaking. Needs the speech extra (docs/SETUP.md §23).', bool('review.aloud.enabled') + `<div class="hint warn aloud-why" id="aloud-why">${esc(aloudSettingsWhy())}</div><div class="hint warn aloud-why" id="aloud-error">${esc(aloudSettingsError())}</div>`)}
      ${f('review.aloud.listen', 'Listen for answers', 'While Review aloud is on, the app listens between its sentences and takes short answers (keep, done, later Friday, next, undo, apply). Off: it only reads; you answer by tapping or typing.', bool('review.aloud.listen') + `<div class="hint warn aloud-why" id="aloud-listen-why">${esc(aloudListenWhy(listenOn))}</div><div class="hint warn aloud-why" id="aloud-listen-error">${esc(aloudListenError(listenOn))}</div><div class="hint aloud-why${aloudPermText(listenOn) && aloud.perm === 'denied' ? ' warn' : ''}" id="aloud-perm">${esc(aloudPermText(listenOn))}</div>`)}
      ${f('review.aloud.sentences', 'Answer sentences with Claude', 'While Review aloud listens, anything longer than a short answer (“what did her mail say”, “move it to Friday”) goes to one Claude process kept open for the session. A change it makes is staged and read back; only you apply. About a cent a sentence at API prices, five cents for a session\'s first; see Log → Usage.', bool('review.aloud.sentences') + ' &nbsp; ' + `<select id="s-claude.aloud.model" data-key="claude.aloud.model" aria-label="Sentence model">${rippleModels(e['claude.aloud.model']).map(m => `<option value="${esc(m)}" ${(e['claude.aloud.model'] || 'sonnet') === m ? 'selected' : ''}>${esc(m)}</option>`).join('')}</select>` + `<div class="hint warn aloud-why" id="aloud-sentences-why">${esc(aloudSentencesWhy(sentencesOn))}</div>`)}
      ${f('assistant.enabled', 'Talk on every tab (the assistant)', 'Talk, in the header of Today, Timeline, Projects, Search and Review (on a phone also in a task page\'s top row), starts the voice there: ask what is overdue or what is most important, go through a list, and change a task by voice or by typing. It uses Review aloud\'s voice and listening, and its sentences go to Claude only with the switch above on: about a cent a sentence at API prices once warm, seven cents for a session\'s first, never more than $1.00 a session (Log → Usage). Every change is staged; only you apply. Off: no Talk, and Review aloud is as it was.', bool('assistant.enabled'))}
      ${f('speech.voice', 'Reading voice', 'The voice Review aloud reads in, from every voice the installed model offers. Play says one sentence in the voice chosen here, saved or not, also while Review aloud is off.', `<span class="voicepick"><select id="s-speech.voice" data-key="speech.voice">${voiceOptionsHtml(aloud.voices && aloud.voices.list, settingsDirty.has('speech.voice') ? settingsDirty.get('speech.voice') : e['speech.voice'])}</select><button class="btn small" id="aloud-sample" data-aloud="sample" title="Play one sentence in the chosen voice" ${aloudSampleReady() ? '' : 'disabled'}>Play</button><span class="hint" id="aloud-sample-msg" role="status">${esc(aloud.sampleMsg)}</span></span>`)}
      ${aloudDeviceHtml()}
      ${aloudFieldHtml()}
      ${aloudAssistFieldHtml()}
      ${voiceGuideLinkHtml(GUIDE_WORD)}
      ${f('links.suggestions_per_review', 'Suggested links', 'At most this many suggested links a day, in Review and as dashed badges; the rest wait for another day. 0 shows none (what was suggested for a task you just added still shows as chips on it).', num('links.suggestions_per_review', 0, 20) + ' a day')}
      <h3>Notifications</h3>
      ${f('notify.provider', 'Send reminders to', 'Reminders and the evening review nudge go here. ntfy needs its app and a topic; The app needs notifications turned on below, on each device.', `<select id="s-notify.provider" data-key="notify.provider">${[['ntfy', 'ntfy'], ['app', 'The app'], ['both', 'Both']].map(([v, l]) => `<option value="${v}" ${e['notify.provider'] === v ? 'selected' : ''}>${l}</option>`).join('')}</select>`)}
      ${pushDeviceHtml()}
      <div class="push-devices"><div class="lbl">Devices with notifications on</div>${pushDevicesHtml()}</div>
      ${f('notify.app.badge', 'Count on the app icon', 'The number of Review items on the installed app’s icon. The open app keeps it current, and notifications that are sent anyway carry it, so it also moves while the app is closed; never a notification of its own. An iPhone shows it only after notifications were allowed for the app, Android and Firefox show none.', bool('notify.app.badge'))}
      ${f('notify.ntfy.enabled', 'ntfy push', 'Reminders and the review nudge through the ntfy app, when "Send reminders to" includes ntfy.', bool('notify.ntfy.enabled') + ' &nbsp; topic ' + text('notify.ntfy.topic', '220px'))}
      <h3>Inputs</h3>
      ${f('sources.plaud.enabled', 'Plaud recordings', 'IMAP trigger + plaud CLI (phase 3).', bool('sources.plaud.enabled'))}
      ${f('sources.canvas.enabled', 'Canvas', 'New items become hard-deadline tasks, submitted ones close.', bool('sources.canvas.enabled') + ' &nbsp; every ' + num('sources.canvas.sweep_minutes', 5, 1440) + ' min')}
      ${f('sources.mail.enabled', 'Email via Mailbird', 'Replies flip Waiting, sent mail closes reply tasks, invitations and confirmations feed the planner.', bool('sources.mail.enabled') + ' &nbsp; every ' + num('sources.mail.sweep_minutes', 5, 1440) + ' min')}
      ${f('sources.mail.suggest.enabled', 'Tasks from mail', 'New mail that is about none of your tasks is read by one light Claude run, and what it leaves you to do becomes a suggestion card in Review. Nothing becomes a task without your Create. The run happens only when there is new mail.', bool('sources.mail.suggest.enabled') + ' &nbsp; at most every ' + num('sources.mail.suggest.minutes', 5, 1440) + ' min')}
      ${f('sources.calendar.enabled', 'Google Calendar', 'Needs config/google-credentials.json (docs/SETUP.md §6).', bool('sources.calendar.enabled') + ' &nbsp; every ' + num('sources.calendar.sweep_minutes', 5, 1440) + ' min &nbsp; calendar id ' + text('sources.calendar.calendar_id', '160px'))}
      ${f('sources.slack.enabled', 'Slack', 'Chat can search and read the workspaces named in the config file (docs/SETUP.md §12); tokens in .env. The sweep turns @-mentions of you into Review items.', bool('sources.slack.enabled') + ' &nbsp; every ' + num('sources.slack.sweep_minutes', 5, 1440) + ' min')}
      ${f('sources.discord.enabled', 'Discord', 'Chat can list channels and read recent messages in the servers named in the config file (docs/SETUP.md §13).', bool('sources.discord.enabled'))}
      <h3>Email accounts</h3>
      <table class="accounts"><tr class="hd"><td class="code">address</td><td class="code">label</td><td class="code">roles (monitor, plaud_trigger, brief_recipient)</td><td class="code">on</td><td></td></tr>${accounts}</table>
      <button class="btn small" id="acc-add">+ account</button>
      <h3>Outputs</h3>
      ${f('sinks.notion_notes.enabled', 'Notion notes', 'One page per recording in the Plaud notes database.', bool('sinks.notion_notes.enabled'))}
      ${f('sinks.notion_tasks_mirror.enabled', 'Notion tasks mirror', 'One-way copy of every task row; never read back. Property names in the config file.', bool('sinks.notion_tasks_mirror.enabled') + ' &nbsp; every ' + num('sinks.notion_tasks_mirror.sweep_minutes', 2, 1440) + ' min')}
      ${f('notify.morning_brief.enabled', 'Morning brief', 'Email at this time: Top, due today, reminders.', bool('notify.morning_brief.enabled') + ' ' + time('notify.morning_brief.time') + ' to ' + text('notify.morning_brief.to', '240px'))}
      <h3>Claude</h3>
      ${f('claude.planner.enabled', 'Morning planner', 'One Claude run before the brief: the verdict, why-now lines and proposals. Off = the plain brief.', bool('claude.planner.enabled'))}
      ${f('claude.summary.auto', 'Today summary', 'Rewritten by one light Claude run when a task it is about changes, something becomes urgent, or the day turns. Off: the Today tab still says what changed, and Refresh rewrites it.', bool('claude.summary.auto') + ' &nbsp; at most every ' + num('claude.summary.auto_minutes', 1, 240) + ' min')}
      ${f('claude.filing.enabled', 'Filing a task you add', 'When you add a task with only a name, one small Claude run with no tools suggests its project, effort, a likely link and a likely twin, as dashed chips you accept with one tap. It never changes what you typed. About 4 cents a new task (measured 2026-11-11); each run\'s cost is in the Log.', bool('claude.filing.enabled'))}
      ${f('claude.ripple.enabled', 'Ripples', 'When a linked task is closed or changes, one light Claude run brings the tasks linked to it up to date: it may rewrite their text (each rewrite is in History with Undo) and suggests anything else on Review. About 3 cents a run (measured 2026-11-11), at most ' + esc(e['claude.ripple.hourly_cap']) + ' runs an hour.', bool('claude.ripple.enabled') + ' &nbsp; after ' + num('claude.ripple.delay_seconds', 10, 3600) + ' s of quiet · at most ' + num('claude.ripple.hourly_cap', 1, 60) + ' runs an hour · $ ' + num('claude.budgets_usd.ripple', 0.05, 2) + ' a run · ' + `<select id="s-claude.ripple.model" data-key="claude.ripple.model" aria-label="Ripple model">${rippleModels(e['claude.ripple.model']).map(m => `<option value="${esc(m)}" ${(e['claude.ripple.model'] || 'sonnet') === m ? 'selected' : ''}>${esc(m)}</option>`).join('')}</select>`)}
      ${settings.claude_unavailable && (e['claude.ripple.enabled'] || e['claude.filing.enabled'] || e['claude.tagging.enabled']) ? `<p class="hint warn">Ripples, filing and tagging wait: ${settings.claude_unavailable === 'missing' ? 'the claude program is not installed on this machine (or claude.binary does not point at it).' : 'Claude is not signed in on this machine (run claude once in a terminal and sign in).'}</p>` : ''}
      ${rippleInfo && rippleInfo.waiting_for_scheduler ? `<p class="hint warn">${rippleInfo.pending.length} ${rippleInfo.pending.length === 1 ? 'ripple' : 'ripples'} waiting: this instance runs no scheduler, so they run when the service does.</p>` : ''}
      ${f('claude.budgets_usd.chat_turn', 'Chat turn budget', 'Dollars a single chat turn may spend before Claude stops.', '$ ' + num('claude.budgets_usd.chat_turn', 0.05, 5) )}
      ${sourcesSettingsHtml(settings, srcProblem)}
      ${handoffSettingsHtml(settings, hoff.checks, HANDOFF_WORD)}
      ${statsSettingsHtml(settings, TIME_WORD)}
      <h3>Connections</h3>
      ${f('server.oauth.enabled', 'claude.ai / Claude Desktop connector', `Factotum is the OAuth server behind <code>${esc(connectors ? connectors.url : '')}</code>: add that URL as a custom connector and approve it once on the consent page (docs/SETUP.md §16). What a connector may do with tasks is the next setting.`, bool('server.oauth.enabled'))}
      ${f('server.mcp_writes', 'What Claude may do with tasks', 'For the connector and the skills in Claude Code. Stage: changes wait in the tray for your Apply. Apply: they are written at once, each call one batch you can undo in the Log.', `<select id="s-server.mcp_writes" data-key="server.mcp_writes"><option value="stage" ${e['server.mcp_writes'] === 'apply' ? '' : 'selected'}>Stage for my Apply</option><option value="apply" ${e['server.mcp_writes'] === 'apply' ? 'selected' : ''}>Apply directly</option></select>`)}
      <p class="hint" style="margin:6px 0 10px"><button class="btn small" id="conn-arm">Allow a new connector (10 min)</button> ${connectors && connectors.armed_until ? `armed until ${esc(new Date(connectors.armed_until).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }))} — approve the connector in the app that asked` : 'Tap this right before approving a connector for the first time; the consent page refuses a connector nobody is expecting.'}</p>
      ${connectors && connectors.connectors.length ? `<table class="conns"><tr class="hd"><td class="code">connector</td><td class="code">registered</td><td class="code">last used</td><td class="code">live tokens</td><td></td></tr>${connectors.connectors.map(c => `<tr class="${c.revoked_at ? 'muted' : ''}"><td>${esc(c.name || c.client_id)}</td><td data-l="registered">${esc((c.created_at || '').slice(0, 10))}</td><td data-l="last used">${esc((c.last_used_at || '—').slice(0, 16).replace('T', ' '))}</td><td data-l="live tokens">${c.revoked_at ? 'revoked ' + esc(c.revoked_at.slice(0, 10)) : c.tokens}</td><td>${c.revoked_at ? '' : `<button class="btn small" data-conn-revoke="${esc(c.client_id)}">Revoke</button>`}</td></tr>`).join('')}</table>` : '<p class="hint">No connector has registered yet.</p>'}
      <p style="margin-top:16px" class="hint">Every control saves when it changes. <button class="btn small" id="settings-save">Save now</button> <span id="settings-state"></span></p>
    </div>`;
  }
  // Stats (stage 1a): Settings → Stats, one switch (stats.time.ask), saved alone by the page's saver as Hand-off's is. Stage 1s: after it,
  // "Read what Canvas still knows": the span (stv.canvasDays, a page variable, never a Settings key), Read now (statsSettingsClick through
  // the Settings click path) and the read's state as GET /api/settings' `stats_canvas` says it, in STATS_WORD's words. Stage 1b: the
  // "Tag new tasks" switch, then the tags section (tagsSettingsHtml) between it and the Canvas read. The switch's sentence takes a run's
  // cents (`run_cents`) and the day's two bounds (`day_usd`, `day_failures`) from the server's view, and the month at his last 30 days'
  // rate (`month`) from the full view once it has arrived; each clause is left out without its numbers (the 1b fix pass and its follow-up).
  function statsSettingsHtml(st, w) {
    const e = (st && st.effective) || {}, sw = STATS_WORD, c = st && st.stats_canvas;
    const off = !c || c.scheduler === false || c.token === false || !!c.requested, line = statsCanvasLine(c, sw);
    const opts = sw.canvasDays.map(([d, l]) => `<option value="${d}"${d === stv.canvasDays ? ' selected' : ''}>${esc(l)}</option>`).join('');
    const ts = tagsState(st && st.stats_tags), fv = ts.view && typeof ts.view === 'object' && ts.view.full !== false ? ts.view : null;
    const tv = (st && st.stats_tags) || fv || {}, tw = TAG_WORD, du = Number(tv.day_usd), df = Number(tv.day_failures);
    const bounds = du > 0 && Number.isInteger(df) && df > 0 ? statsFill(df === 1 ? tw.switchBoundsOne : tw.switchBounds, { usd: du < 1 ? statsFill(tw.cents, { n: Math.round(du * 100) }) : '$' + du.toFixed(2), n: tw.nums[df] || String(df) }) : '';
    const rc = Array.isArray(tv.run_cents) && tv.run_cents.length === 2 && tv.run_cents.every(c => Number(c) > 0) ? tv.run_cents.map(Number) : null;
    const run = rc ? statsFill(tw.switchRun, { c_lo: rc[0], c_hi: rc[1] }) : '';
    const mo = fv && fv.month && typeof fv.month === 'object' && Number(fv.month.origins) > 0 && Array.isArray(fv.month.usd) ? fv.month : null;
    const month = mo ? statsFill(Number(mo.origins) === 1 ? tw.switchMonthOne : tw.switchMonth, { lo: '$' + (Number(mo.usd[0]) || 0).toFixed(2), hi: '$' + (Number(mo.usd[1]) || 0).toFixed(2), n: Number(mo.origins) }) : '';
    return `<h3>${esc(w.head)}</h3>`
      + `<div class="field"><label for="s-stats.time.ask">${esc(w.askLabel)}<span class="sub">${esc(w.askSub)}</span></label><div><label class="sw"><input type="checkbox" id="s-stats.time.ask" data-key="stats.time.ask" ${e['stats.time.ask'] === true ? 'checked' : ''}><span>On</span></label></div></div>`
      + `<div class="field"><label for="s-claude.tagging.enabled">${esc(tw.switch)}<span class="sub">${esc(statsFill(tw.switchSub, { run, month, bounds }))}</span></label><div><label class="sw"><input type="checkbox" id="s-claude.tagging.enabled" data-key="claude.tagging.enabled" ${e['claude.tagging.enabled'] === true ? 'checked' : ''}><span>On</span></label></div></div>`
      + tagsSettingsHtml(st && st.stats_tags, TAG_WORD, ts)
      + `<div class="field"><label for="st-canvas-days">${esc(sw.canvasLabel)}<span class="sub">${esc(sw.canvasSub)}</span></label><div class="stcanvas"><select id="st-canvas-days">${opts}</select> <button class="btn small" data-st-canvas${off ? ' disabled' : ''}>${esc(sw.canvasRead)}</button>${line ? `<p class="hint">${esc(line)}</p>` : ''}</div></div>`
      + ('claude.highlights.enabled' in e || (st && st.stats_public) ? publicSettingsHtml(st, PUBLIC_WORD) : '');      // stats stage 2: drawn once the server has its keys
  }
  // Stage 4 (Task 5): Settings → Web lookups and your sources. The two web switches (Read whole pages under Web lookups), one
  // lookup's budget and the reader's model (Settings keys, saved by the page's saver, one changed control at a time); then each
  // source the config file declares (GET /api/settings' `assistant_sources`, drawn as the server gives it: never a value of
  // the page's own), with its on switch, the read tools source-check found ticked or not (a tool not found yet cannot be
  // ticked), its cap in characters (1,000 to 20,000) and the server's sentence when it cannot be on. A source's controls save
  // `assistant.allowed` whole through sourcesSave; a refusal's sentence (400) is shown here (`problem`).
  let srcProblem = '';
  function sourcesSettingsHtml(st, problem) {
    const e = (st && st.effective) || {}, list = Array.isArray(st && st.assistant_sources) ? st.assistant_sources : [];
    const allowed = e['assistant.allowed'] && typeof e['assistant.allowed'] === 'object' ? e['assistant.allowed'] : {};
    const f = (key, label, sub, control) => `<div class="field"><label for="s-${key}">${label}<span class="sub">${sub}</span></label><div>${control}</div></div>`;
    const bool = key => `<label class="sw"><input type="checkbox" id="s-${key}" data-key="${key}" ${e[key] ? 'checked' : ''}><span>On</span></label>`;
    const num = (key, min, max) => `<input type="number" id="s-${key}" data-key="${key}" value="${e[key] == null ? '' : esc(e[key])}" min="${min}" max="${max}" step="0.05">`;
    const models = ['sonnet', 'haiku', 'opus'], cur = e['claude.lookup.model'] || 'sonnet';
    if (!models.includes(String(cur))) models.unshift(String(cur));
    const src = x => {
      const a = allowed[x.id] && typeof allowed[x.id] === 'object' ? allowed[x.id] : {}, id = esc(x.id), found = Array.isArray(x.found) ? x.found : [];
      const ticked = Array.isArray(a.tools) ? a.tools : [], cap = Number.isInteger(a.cap) ? a.cap : 4000;
      const tools = (Array.isArray(x.read_tools) ? x.read_tools : []).map(t => {
        const has = found.includes(t);
        return `<label class="srctool${has ? '' : ' muted'}"><input type="checkbox" data-src="${id}" data-src-tool="${esc(t)}"${ticked.includes(t) && has ? ' checked' : ''}${has ? '' : ' disabled'}> ${esc(t)}</label>`;
      }).join(' ');
      return `<div class="srcrow" data-src-row="${id}"><div class="srchead"><b>${esc(x.label)}</b> <span class="code">${esc(x.host)}</span>`
        + ` <label class="sw"><input type="checkbox" data-src="${id}" data-src-on ${a.enabled ? 'checked' : ''}><span>On</span></label></div>`
        + `<div class="srctools">${tools || ''}</div>`
        + `<div class="srccap"><label>Cap <input type="number" data-src="${id}" data-src-cap min="1000" max="20000" step="500" value="${esc(cap)}"> characters a read</label></div>`
        + (x.problem ? `<p class="hint warn">${esc(x.problem)}</p>` : '') + '</div>';
    };
    return `<h3>Web lookups and your sources</h3>`
      + f('assistant.web.enabled', 'Web lookups', 'Talk may look a question up on the web: it asks you first, unless the question is in your own words, and sends only the question. One small Claude run with web search; each lookup is in Log → What left and its cost in Log → Usage.', bool('assistant.web.enabled'))
      + `<div class="subfield">` + f('assistant.web.fetch', 'Read whole pages', 'Beside the search, the lookup may open the pages it found (public addresses only). Off: search results only.', bool('assistant.web.fetch')) + `</div>`
      + f('claude.budgets_usd.lookup', 'Lookup budget and model', 'The most one lookup may spend, and the model that reads.', '$ ' + num('claude.budgets_usd.lookup', 0.05, 2) + ' a lookup · ' + `<select id="s-claude.lookup.model" data-key="claude.lookup.model" aria-label="Lookup model">${models.map(m => `<option value="${esc(m)}" ${String(cur) === m ? 'selected' : ''}>${esc(m)}</option>`).join('')}</select>`)
      + `<div class="sources"><div class="lbl">Your sources (read only)</div>${list.length ? list.map(src).join('') : `<p class="hint">${esc(LOOKUP_WORD.noSources)}</p>`}${problem ? `<p class="hint warn" id="src-problem" role="status">${esc(problem)}</p>` : ''}</div>`;
  }
  // A source's control changed: `assistant.allowed` built again from what this source's controls show (the others as they
  // were) and saved alone (PUT /api/settings); a refusal's sentence stays under the sources until the next save.
  function sourcesAllowedFrom(root, st, sid) {
    const e = (st && st.effective) || {}, was = e['assistant.allowed'] && typeof e['assistant.allowed'] === 'object' ? e['assistant.allowed'] : {};
    const next = JSON.parse(JSON.stringify(was)), q = sel => [...root.querySelectorAll(sel)].filter(el => el.dataset.src === sid);
    const on = q('[data-src-on]')[0], cap = q('[data-src-cap]')[0];
    next[sid] = { enabled: !!(on && on.checked), tools: q('[data-src-tool]').filter(el => el.checked).map(el => el.dataset.srcTool), cap: cap ? Number(cap.value) : 4000 };
    return next;
  }
  async function sourcesSave(next) {
    try {
      settings = await api('/api/settings', { method: 'PUT', body: JSON.stringify({ values: { 'assistant.allowed': next } }) });
      srcProblem = '';
      toast('Settings saved');
    } catch (e) {
      srcProblem = e && e.status === 400 ? String(e.detail || e.message) : 'Save failed: ' + String((e && e.message) || 'unknown');
    }
    if (ui.tab === 'settings') { const held = heldSettingsBox(); render(); restoreSettingsBox(held); }
  }
  // The tray bar's count, with "not saved yet" when a change did not reach the server, and Apply held while an old
  // tray waits to be handed over. Changed only when its text changes (it sits inside the bar's button).
  function trayBar() {
    const el = document.getElementById('tray-count'); if (!el) return;
    const n = staged.size;
    const why = tray.carryFailed ? 'not in the shared tray yet' : tray.failed && trayUnsent() ? (tray.failed === 'signed out' ? 'not saved yet · sign in again' : 'not saved yet') : '';
    const html = `${n} change${n === 1 ? '' : 's'}` + (why ? ` <span class="unsent">· ${esc(why)}</span>` : '');
    if (el.innerHTML !== html) el.innerHTML = html;
    const ap = document.getElementById('tray-apply');
    if (ap) { ap.disabled = !!tray.carryFailed; ap.title = tray.carryFailed ? 'The changes this browser kept before could not be handed over yet: ' + tray.carryFailed : ''; }
  }
  // Who staged a row, when not this browser: another device, or Claude (a connector, a skill or an aloud session's assistant).
  function trayFromWords(k) {
    const s = staged.get(k), m = tray.meta.get(k) || {};
    if (s && s.local) return s.deciding ? ' · staging…' : ' · kept in this browser, not handed over yet';      // a decision on its way, or an old tray not carried
    if (CLAUDE_ORIGINS.includes(m.origin)) return ' · through Claude';
    return m.device && m.device !== deviceLabel() ? ' · from ' + m.device : '';
  }
  // A row Claude staged (a connector or a skill, spoken Review stage 3; an aloud session's assistant): a small "through Claude" chip.
  const trayClaude = k => { const m = tray.meta.get(k) || {}, s = staged.get(k); return !(s && s.local) && CLAUDE_ORIGINS.includes(m.origin); };
  function renderTray() {
    const n = staged.size;
    document.getElementById('tray').classList.toggle('on', n > 0);
    document.body.classList.toggle('tray-on', n > 0);
    trayBar();
    document.getElementById('tray-list').textContent = [...staged.values()].map(s => (s.task_id ? `Task-${s.task_id} ` : '') + s.label).join(' · ');
    const open = ui.trayOpen && n > 0;
    const tg = document.getElementById('tray-toggle'); tg.setAttribute('aria-expanded', open); tg.querySelector('.caret').textContent = open ? '▾' : '▴';
    const panel = document.getElementById('tray-panel'); panel.hidden = !open;
    document.body.classList.toggle('tray-open', open);
    if (!open) { panel.innerHTML = ''; return; }
    const picked = [...staged].filter(([k]) => !ui.trayOff.has(String(k))).length;
    panel.innerHTML = `<div class="rows">${[...staged].map(([k, s]) => `<label><input type="checkbox" data-tray-key="${esc(String(k))}" ${ui.trayOff.has(String(k)) ? '' : 'checked'}><span>${s.task_id ? `<span class="code">Task-${s.task_id}</span> ${esc((byId(s.task_id) || {}).name || '')}` : ''}</span><span class="what">${esc(s.label)}${trayClaude(k) ? '<span class="chip claude">through Claude</span>' : `<span class="from">${esc(trayFromWords(k))}</span>`}</span></label>`).join('')}</div>
      ${tray.carryFailed ? `<p class="hint bad">The changes this browser kept before the tray moved to the server could not be handed over (${esc(tray.carryFailed)}). Apply waits; they are tried again on the next return.</p>` : ''}
      <div class="acts"><span class="hint">${picked} of ${n} selected</span><button class="btn small" id="tray-discard-sel" ${picked ? '' : 'disabled'}>Discard selected</button><button class="btn small primary" id="tray-apply-sel" ${picked && !tray.carryFailed ? '' : 'disabled'}>Apply selected</button></div>`;
    panel.querySelectorAll('[data-tray-key]').forEach(ck => ck.onchange = () => { if (ck.checked) ui.trayOff.delete(ck.dataset.trayKey); else ui.trayOff.add(ck.dataset.trayKey); renderTray(); });
    const sel = () => new Set([...staged.keys()].map(String).filter(k => !ui.trayOff.has(k)));
    document.getElementById('tray-apply-sel').onclick = () => applyAll(sel());
    document.getElementById('tray-discard-sel').onclick = () => discardStaged(sel());
  }

  // ---------- by hand (stage 6): finding any task ----------
  // GET /api/search over every status. Answers are cached per query until the next load(); a query is asked
  // 250 ms after the last keystroke. Find any task (`/`, or the button) lists the rows; the task picker (pickerHtml)
  // is the box other places use to choose a task, open ones first and closed ones when the place allows.
  const find = { cache: new Map(), found: null, timer: null, want: '' };
  function searchTasks(q) {
    q = q.trim();
    if (!find.cache.has(q)) {
      const p = api('/api/search?q=' + encodeURIComponent(q));
      p.catch(() => { if (find.cache.get(q) === p) find.cache.delete(q); });      // a failed answer is never kept: the same words ask again
      find.cache.set(q, p);
    }
    return find.cache.get(q);
  }
  // Ask for q after a pause; the answer is kept (for the picker, by query; for the finder, as `found`) and the page redrawn.
  function wantSearch(q, asFound) {
    q = q.trim(); clearTimeout(find.timer);
    if (!q) { if (asFound) find.found = null; return; }
    find.timer = setTimeout(async () => {
      let res;
      // The server's own words when it gave a reason (`detail`), not only the status
      try { res = await searchTasks(q); } catch (e) { res = { results: [], more: false, error: (e && (e.detail || (e.network ? 'the server did not answer' : e.message))) || 'no answer' }; }
      find.done = find.done || new Map(); find.done.set(q, res);
      if (asFound) { if (q !== draft.findQ.trim()) return; find.found = { q, res }; }
      render();
    }, 250);
  }
  const monthDay = iso => iso ? new Date(String(iso).length > 10 ? iso : iso + 'T12:00:00').toLocaleDateString([], { month: 'short', day: 'numeric' }) : '';
  function statusChip(r) {
    if (r.status === 'open') { const d = fmtDue(r.due); return `<span class="chip">open</span>${d ? `<span class="chip">${esc(d.label)}</span>` : ''}`; }
    if (r.merged_into) return `<span class="chip">merged into Task-${r.merged_into}</span>`;
    const when = monthDay(r.completed_at);
    return `<span class="chip">${esc(r.status)}${when ? ' ' + esc(when) : ''}</span>`;
  }
  function findHtml() {
    if (!ui.findOpen || !LIST_TABS.includes(ui.tab)) return '';
    const f = find.found, q = draft.findQ.trim();
    let rows = '';
    if (q && f && f.q === q) {
      rows = f.res.error ? `<div class="hint">Search failed: ${esc(f.res.error)}</div>` : f.res.results.map(r => {
        const closed = r.status !== 'open', st = staged.get(r.id);
        const reopen = !closed ? '' : st && st.op === 'reopen' ? '<span class="chip staged">reopen staged</span>' : `<button class="btn small" data-find-reopen="${r.id}">Reopen</button>`;
        return `<div class="hit${closed ? ' closed' : ''}"><span class="code">Task-${r.id}</span><span class="nm">${esc(r.name)}</span><span class="chips">${statusChip(r)}</span>
          <span class="acts"><button class="btn small" data-find-open="${r.id}">Open</button>${reopen}</span>
          ${closed && r.outcome ? `<div class="outcome">Outcome: ${esc(r.outcome)}</div>` : ''}</div>`;
      }).join('') || '<div class="hint">No task matches.</div>';
      if (f.res.more && !f.res.error) rows += '<div class="hint">More match; add a word.</div>';
      rows += '<div class="hint"><button class="linkish" data-find-search>Search the text too, with dates and filters</button></div>';
    }
    return `<div class="find"><input id="find-q" placeholder="A task number, or words from its name, open or closed" autocomplete="off" aria-label="Find any task" value="${esc(draft.findQ)}">${rows ? `<div class="hits">${rows}</div>` : ''}</div>`;
  }
  function openFind() {
    ui.findOpen = true;
    if (ui.page !== null || !LIST_TABS.includes(ui.tab)) go(LIST_TABS.includes(ui.tab) ? ui.tab : 'today'); else render();
    const el = document.getElementById('find-q'); if (el) { el.focus({ preventScroll: true }); el.setSelectionRange(el.value.length, el.value.length); }
  }
  function closeFind() { ui.findOpen = false; render(); }
  function wireFind(panel) {
    const open = document.getElementById('find-open');
    if (open) open.onclick = () => { if (ui.findOpen) closeFind(); else openFind(); };
    const fq = document.getElementById('find-q');
    if (fq) {
      fq.oninput = () => { draft.findQ = fq.value; wantSearch(fq.value, true); };
      fq.addEventListener('keydown', e => { if (e.key === 'Escape') { e.preventDefault(); closeFind(); } e.stopPropagation(); });
      if (draft.findQ.trim() && !(find.found && find.found.q === draft.findQ.trim())) wantSearch(draft.findQ, true);      // a return to the list with text typed
    }
    panel.querySelectorAll('[data-find-open]').forEach(b => b.onclick = () => {
      const id = +b.dataset.findOpen, r = ((find.found || { res: { results: [] } }).res.results.find(x => x.id === id));
      if (r && r.status !== 'open') openPage(id); else goTask(id);
    });
    panel.querySelectorAll('[data-find-reopen]').forEach(b => b.onclick = () => act(+b.dataset.findReopen, 'reopen'));
    panel.querySelectorAll('[data-find-search]').forEach(b => b.onclick = () => { const q = draft.findQ.trim(); ui.findOpen = false; draft.findQ = ''; find.found = null; openSearch(q); });
    panel.querySelectorAll('input[id^="pick-"]').forEach(inp => {
      const slot = inp.id.slice(5);
      inp.oninput = e => { draft.picks[slot] = inp.value; if (pickOpts[slot] && pickOpts[slot].closed) wantSearch(inp.value, false); if (!e.isComposing) render(); };
      inp.addEventListener('keydown', e => {
        if (e.key === 'Enter' && !e.isComposing && e.keyCode !== 229) { e.preventDefault(); const h = pickHits(slot)[0]; if (h) takePick(slot, h.id); }
        e.stopPropagation();
      });
    });
    panel.querySelectorAll('[data-picker]').forEach(b => b.onclick = () => takePick(b.dataset.picker, +b.dataset.hit));
  }
  // The shared task picker: a box and at most 8 hits, open tasks first and then (when `closed`) closed ones. The
  // caller sets pickers[slot] = (id) => …, run on a hit or on Enter (the first hit).
  const pickers = {}, pickOpts = {};
  function pickHits(slot) {
    const o = pickOpts[slot] || { exclude: new Set() }, q = (draft.picks[slot] || '').trim(); if (!q) return [];
    const open = matchOpen(q, o.exclude).map(x => ({ id: x.id, name: x.name, status: 'open', due: x.due }));
    const have = new Set(open.map(x => x.id)), out = open.slice();
    if (o.closed) {
      const res = find.done && find.done.get(q);
      if (res) for (const r of res.results) if (r.status !== 'open' && !o.exclude.has(r.id) && !have.has(r.id)) out.push(r);
    }
    return out.slice(0, 8);
  }
  function takePick(slot, id) { draft.picks[slot] = ''; if (pickers[slot]) pickers[slot](id); }
  function pickerHtml(slot, opts) {
    pickOpts[slot] = opts;
    const q = (draft.picks[slot] || '').trim();
    if (q && opts.closed && !(find.done && find.done.has(q))) wantSearch(q, false);
    const hits = pickHits(slot), dr = opts.closed && find.done && find.done.get(q), closedErr = dr && dr.error;
    return `<div class="picker"><input id="pick-${slot}" value="${esc(draft.picks[slot] || '')}" placeholder="${esc(opts.placeholder)}" aria-label="${esc(opts.placeholder)}" autocomplete="off">
      <div class="hits">${hits.map(x => `<button data-picker="${slot}" data-hit="${x.id}"><span class="code">Task-${x.id}</span> <span class="nm">${esc(x.name)}</span>${statusChip(x)}</button>`).join('') || (q ? `<div class="hint">${closedErr ? 'Search failed: ' + esc(closedErr) : 'No ' + (opts.closed ? '' : 'open ') + 'task matches.'}</div>` : '')}</div></div>`;
  }

  // ---------- search (2026-11-18): the Search tab ----------
  // GET /api/search/advanced over every task, open or closed (factotum/search.py). What is searched lives in `sq`
  // (kept in this browser), the box's text in draft.searchQ; a change asks again (the words 250 ms after the last
  // key) and only the newest answer is kept (`srch.res`). Open results are the ordinary rows, so ticking, opening,
  // editing, linking, the bulk bar and j / k work as on the lists; a closed one is a read-only line with Open and
  // Reopen. Under the box is the tab's conversation (origin `search`): it carries the ticked rows, else the first
  // results, and the server tells the run what was searched.
  const SEARCH_BLANK = { q: '', mode: 'match', within: 'all', status: [], project: [], source: [], effort: [], date_field: 'due', date_from: '', date_to: '', flags: [], sort: 'relevance' };
  const SEARCH_PAGE = 50, SEARCH_MOST = 200;
  let sq = Object.assign({}, SEARCH_BLANK);
  try {
    const kept = JSON.parse(localStorage.getItem('factotum.search') || 'null');
    if (kept && typeof kept === 'object') for (const k of Object.keys(SEARCH_BLANK)) {
      const v = kept[k], want = SEARCH_BLANK[k];
      if (Array.isArray(want) ? Array.isArray(v) && v.every(x => typeof x === 'string') : typeof v === 'string') sq[k] = v;
    }
  } catch (_) {}
  draft.searchQ = sq.q;
  const srch = { res: null, error: '', loading: false, seq: 0, timer: null, limit: SEARCH_PAGE, stale: false };
  const SEARCH_STATUS = [['open', 'Open'], ['done', 'Done'], ['dropped', 'Dropped'], ['faded', 'Faded'], ['lapsed', 'Lapsed']];
  const SEARCH_FLAGS = [['hard', 'Hard deadline'], ['undated', 'No date'], ['waiting', 'Waiting on someone'], ['top', 'On Top'], ['longterm', 'Long-term'], ['linked', 'Linked'], ['later', 'Set for later'], ['reminder', 'Reminder set']];
  const SEARCH_DATES = [['due', 'Due'], ['created', 'Created'], ['closed', 'Closed'], ['changed', 'Last changed']];
  const SEARCH_SORTS = [['relevance', 'Best match'], ['due', 'Due date'], ['created', 'Newest'], ['closed', 'Recently closed'], ['changed', 'Recently changed']];
  const SEARCH_WITHIN = [['all', 'Everything'], ['name', 'Names only'], ['text', 'Text and outcome'], ['people', 'People']];
  const NO_VALUE = '(none)';      // a filter's value for rows with no project / source / effort (search.NONE)
  function saveSearch() { try { localStorage.setItem('factotum.search', JSON.stringify(sq)); } catch (_) {} }
  function searchQuery() {
    const p = new URLSearchParams();
    for (const [k, v] of Object.entries(sq)) { if (Array.isArray(v)) v.forEach(x => p.append(k, x)); else if (v) p.set(k, v); }
    p.set('limit', srch.limit);
    return p.toString();
  }
  async function runSearch() {
    clearTimeout(srch.timer);
    const n = ++srch.seq; srch.loading = true; srch.stale = false;
    let r = null, err = '';
    try { r = await api('/api/search/advanced?' + searchQuery()); }
    catch (e) { if (e && e.message === 'signed out') { if (n === srch.seq) srch.loading = false; return; } err = (e && (e.detail || (e.network ? 'the server did not answer' : e.message))) || 'no answer'; }
    if (n !== srch.seq) return;      // a newer search was asked: its answer wins
    srch.loading = false; srch.error = err; if (r) srch.res = r;
    if (ui.tab === 'search' && ui.page === null) render();
  }
  // A filter changed: ask at once, from the first page.
  function setSearch(patch) { Object.assign(sq, patch); srch.limit = SEARCH_PAGE; saveSearch(); runSearch(); render(); }
  // The Search tab with these words in its box (Find any task's "Search the text too").
  function openSearch(q) { sq.q = draft.searchQ = q; srch.limit = SEARCH_PAGE; saveSearch(); srch.stale = true; go('search'); }
  const toggled = (list, v) => list.includes(v) ? list.filter(x => x !== v) : list.concat(v);
  const searchFilterCount = () => sq.status.length + sq.project.length + sq.source.length + sq.effort.length + sq.flags.length + (sq.date_from || sq.date_to ? 1 : 0) + (sq.within !== 'all' ? 1 : 0);
  // Ranges offered beside From / To: ahead for a due date, back for the dates of things that happened.
  function datePresets() {
    const t = data.today;
    if (sq.date_field === 'due') return [['Overdue', '', isoPlus(-1)], ['Today', t, t], ['Next 7 days', t, isoPlus(7)], ['Next 30 days', t, isoPlus(30)]];
    return [['Today', t, t], ['Last 7 days', isoPlus(-7), t], ['Last 30 days', isoPlus(-30), t], ['Last 90 days', isoPlus(-90), t]];
  }
  // The matched words marked in a text: `spans` are [start, end) pairs in order (the server's).
  function markHtml(text, spans) {
    text = String(text == null ? '' : text);
    let out = '', at = 0;
    for (const [a, b] of spans || []) { if (!(a >= at && b > a && b <= text.length)) continue; out += esc(text.slice(at, a)) + '<mark>' + esc(text.slice(a, b)) + '</mark>'; at = b; }
    return out + esc(text.slice(at));
  }
  const SNIP_SAID = { context: '', why_now: 'Why now: ', outcome: 'Outcome: ' };
  const snipHtml = r => r.snippet ? `<span class="snip">${esc(SNIP_SAID[r.snippet.field] || '')}${markHtml(r.snippet.text, r.snippet.spans)}</span>` : '';
  function searchRowHtml(r) {
    const t = byId(r.id);
    if (t) {      // an open task the lists hold: its ordinary row, with what is staged drawn in
      const x = view(t);
      return row(x, '', { nameHtml: x.name === r.name && (r.name_spans || []).length ? markHtml(r.name, r.name_spans) : '', under: snipHtml(r) });
    }
    const st = staged.get(r.id), closed = r.status !== 'open';
    const reopen = !closed ? '' : st && st.op === 'reopen' ? '<span class="chip staged">reopen staged</span>' : `<button class="btn small" data-find-reopen="${r.id}">Reopen</button>`;
    return `<div class="hit${closed ? ' closed' : ''}"><span class="code">Task-${r.id}</span><span class="nm">${markHtml(r.name, r.name_spans)}</span><span class="chips">${statusChip(r)}${r.project ? `<span class="chip proj">${esc(r.project)}</span>` : ''}</span>
      <span class="acts"><button class="btn small" data-sres-open="${r.id}">Open</button>${reopen}</span>
      ${closed && r.outcome && !(r.snippet && r.snippet.field === 'outcome') ? `<div class="outcome">Outcome: ${esc(r.outcome)}</div>` : ''}${r.snippet ? `<div class="outcome">${snipHtml(r)}</div>` : ''}</div>`;
  }
  // One filter with many values (project, source): what is chosen as chips, the rest in a list with their counts.
  function facetPick(dim, label, counts) {
    const chosen = sq[dim], low = label.toLowerCase();
    const said = v => v === NO_VALUE ? 'No ' + low : v, n = v => counts[v === NO_VALUE ? '' : v] || 0;
    const all = [...new Set(Object.keys(counts).map(k => k === '' ? NO_VALUE : k).concat(chosen))];
    const rest = all.filter(v => !chosen.includes(v)).sort((a, b) => n(b) - n(a) || a.localeCompare(b));
    return `<div class="sf"><span class="sfl">${label}</span><div class="sfv">${chosen.map(v => `<button class="schip on" data-sf-toggle="${dim}" data-v="${esc(v)}" aria-pressed="true" title="Remove this filter">${esc(said(v))}<span class="n">${n(v)}</span><span aria-hidden="true">×</span></button>`).join('')}
      ${rest.length ? `<select data-sf-add="${dim}" aria-label="${chosen.length ? 'Add another ' + low : label}"><option value="">${chosen.length ? 'or…' : 'Any ' + low}</option>${rest.map(v => `<option value="${esc(v)}">${esc(said(v))} (${n(v)})</option>`).join('')}</select>` : ''}</div></div>`;
  }
  function searchFiltersHtml() {
    const fc = (srch.res && srch.res.facets) || { status: {}, project: {}, source: {}, effort: {} };
    const chip = (dim, v, label, n) => `<button class="schip${sq[dim].includes(v) ? ' on' : ''}" data-sf-toggle="${dim}" data-v="${esc(v)}" aria-pressed="${sq[dim].includes(v)}">${esc(label)}${n == null ? '' : `<span class="n">${n}</span>`}</button>`;
    const statuses = SEARCH_STATUS.filter(([k], i) => i < 3 || fc.status[k] || sq.status.includes(k));
    const efforts = [...new Set(EFFORTS.concat(Object.keys(fc.effort).filter(Boolean), sq.effort.filter(v => v !== NO_VALUE)))];
    const dated = sq.date_from || sq.date_to;
    const opts = (pairs, cur) => pairs.map(([v, l]) => `<option value="${v}" ${v === cur ? 'selected' : ''}>${l}</option>`).join('');
    return `<div class="sfilters">
      <div class="sf"><span class="sfl">Status</span><div class="sfv">${statuses.map(([k, l]) => chip('status', k, l, fc.status[k] || 0)).join('')}</div></div>
      ${facetPick('project', 'Project', fc.project)}
      ${facetPick('source', 'Source', fc.source)}
      <div class="sf"><span class="sfl">Effort</span><div class="sfv">${efforts.map(k => chip('effort', k, k, fc.effort[k] || 0)).join('')}${chip('effort', NO_VALUE, 'not set', fc.effort[''] || 0)}</div></div>
      <div class="sf"><span class="sfl">Dates</span><div class="sfv sdates"><select id="sf-datefield" aria-label="Which date">${opts(SEARCH_DATES, sq.date_field)}</select>
        <label>from <input type="date" id="sf-from" value="${esc(sq.date_from)}"></label><label>to <input type="date" id="sf-to" value="${esc(sq.date_to)}"></label>
        ${datePresets().map(([l, a, b]) => `<button class="schip${sq.date_from === a && sq.date_to === b ? ' on' : ''}" data-sf-preset="${a}|${b}" aria-pressed="${sq.date_from === a && sq.date_to === b}">${l}</button>`).join('')}
        ${dated ? '<button class="btn small" data-sf-nodates>Any date</button>' : ''}</div></div>
      <div class="sf"><span class="sfl">Only</span><div class="sfv">${SEARCH_FLAGS.map(([k, l]) => chip('flags', k, l)).join('')}</div></div>
      <div class="sf"><span class="sfl">Search in</span><div class="sfv"><select id="sf-within" aria-label="Search in">${opts(SEARCH_WITHIN, sq.within)}</select></div></div>
    </div>`;
  }
  function searchPlaceHtml() {
    const pl = placeOf('search', null);
    if (!pl.loaded) loadPlace(pl);
    const n = [...ui.sel].length;
    return `<div class="ptoday psearch">${placeHtml(pl, { decision: false, title: 'Ask Claude about these results', hint: n ? `about the ${n} you ticked` : 'about the first results · tick rows to ask about just those',
      box: { id: 'search-ask', key: 'askSearch', first: PHONE() ? 'Ask about these, or ask it to look' : 'Ask about what you found, or ask it to look: “what did I promise Reza in October?”', next: 'Ask a follow-up' } })}${pl.messages.length || pl.live ? `<button class="btn small pclose" data-place-close="search:" ${pl.live ? 'disabled' : ''}>Close</button>` : ''}</div>`;
  }
  function renderSearch() {
    const r = srch.res;
    if ((!r || srch.stale) && !srch.loading && !(srch.error && !srch.stale)) runSearch();
    const n = searchFilterCount(), phone = PHONE();
    const opts = (pairs, cur) => pairs.map(([v, l]) => `<option value="${v}" ${v === cur ? 'selected' : ''}>${l}</option>`).join('');
    const head = `<div class="sbar"><input id="search-q" type="search" enterkeyhint="search" autocomplete="off" placeholder="${phone ? 'Search every task' : 'Search every task, open or closed: words, &quot;a phrase&quot;, -not this, or a task number'}" aria-label="Search tasks" value="${esc(draft.searchQ)}">
        <div class="seg" role="group" aria-label="How the words match"><button data-smode="match" aria-pressed="${sq.mode === 'match'}" title="Every word, as written">Match</button><button data-smode="fuzzy" aria-pressed="${sq.mode === 'fuzzy'}" title="Close spellings and words with the same stem too">Fuzzy</button></div></div>
      <div class="stools">${phone ? `<button class="btn small" data-sfilters aria-expanded="${ui.searchFilters}">Filters${n ? ` (${n})` : ''}</button>` : ''}
        <label class="ssort">Sort <select id="sf-sort" aria-label="Sort">${opts(SEARCH_SORTS, sq.sort)}</select></label>
        <span class="spacer"></span>${n || sq.q ? '<button class="btn small" data-sf-clear>Clear the search</button>' : ''}</div>`;
    let body;
    if (!r) body = srch.error ? `<div class="empty">Search failed: ${esc(srch.error)} <button class="btn small" data-search-retry>Try again</button></div>` : '<div class="empty">Searching…</div>';
    else {
      const line = `<div class="sline"><span><b>${r.total}</b> task${r.total === 1 ? '' : 's'} · ${esc(r.said)}</span>${r.fell_back ? '<span class="chip fade">nothing matches as written · these are close</span>' : ''}${srch.error ? `<span class="hint warn" style="margin:0">not refreshed: ${esc(srch.error)}</span>` : ''}</div>`;
      const none = sq.q && sq.mode === 'match' ? 'No task matches, not even a close spelling.' : 'No task matches.';
      body = line + (r.results.length ? `<div class="rows sres">${r.results.map(searchRowHtml).join('')}</div>` : `<div class="empty">${none}${n ? ' Fewer filters may find it.' : ''}</div>`)
        + (r.more && r.results.length < SEARCH_MOST ? `<p class="smore"><button class="btn" data-search-more>Show ${Math.min(SEARCH_PAGE, r.total - r.results.length, SEARCH_MOST - r.results.length)} more of the ${r.total - r.results.length} left</button></p>`
          : r.more ? `<p class="hint">The first ${SEARCH_MOST} are shown; add a word or a filter for the rest.</p>` : '');
    }
    return `<div class="search">${head}${!phone || ui.searchFilters ? searchFiltersHtml() : ''}${searchPlaceHtml()}${bulkBarHtml()}${body}</div>`;
  }
  function wireSearch(panel) {
    const q = document.getElementById('search-q');
    if (q) {
      q.oninput = () => { draft.searchQ = q.value; sq.q = q.value.trim(); srch.limit = SEARCH_PAGE; saveSearch(); clearTimeout(srch.timer); srch.timer = setTimeout(runSearch, 250); };
      q.addEventListener('keydown', e => { if (e.key === 'Escape') return; if (enterKey(e)) { e.preventDefault(); runSearch(); } e.stopPropagation(); });
    }
    panel.querySelectorAll('[data-smode]').forEach(b => b.onclick = () => setSearch({ mode: b.dataset.smode }));
    panel.querySelectorAll('[data-sf-toggle]').forEach(b => b.onclick = () => { const d = b.dataset.sfToggle; setSearch({ [d]: toggled(sq[d], b.dataset.v) }); });
    panel.querySelectorAll('[data-sf-add]').forEach(el => el.onchange = () => { const d = el.dataset.sfAdd; if (el.value && !sq[d].includes(el.value)) setSearch({ [d]: sq[d].concat(el.value) }); });
    for (const [id, key] of [['sf-datefield', 'date_field'], ['sf-from', 'date_from'], ['sf-to', 'date_to'], ['sf-within', 'within'], ['sf-sort', 'sort']]) {
      const el = document.getElementById(id); if (!el) continue;
      el.onchange = () => setSearch({ [key]: el.value });
      el.addEventListener('keydown', e => { if (e.key !== 'Escape') e.stopPropagation(); });
    }
    panel.querySelectorAll('[data-sf-preset]').forEach(b => b.onclick = () => {
      const [a, z] = b.dataset.sfPreset.split('|'), on = sq.date_from === a && sq.date_to === z;
      setSearch(on ? { date_from: '', date_to: '' } : { date_from: a, date_to: z });
    });
    panel.querySelectorAll('[data-sf-nodates]').forEach(b => b.onclick = () => setSearch({ date_from: '', date_to: '' }));
    panel.querySelectorAll('[data-sf-clear]').forEach(b => b.onclick = () => { draft.searchQ = ''; setSearch(Object.assign({}, SEARCH_BLANK, { mode: sq.mode, sort: sq.sort })); const el = document.getElementById('search-q'); if (el) el.focus(); });
    panel.querySelectorAll('[data-sfilters]').forEach(b => b.onclick = () => { ui.searchFilters = !ui.searchFilters; render(); });
    panel.querySelectorAll('[data-search-more]').forEach(b => b.onclick = () => { b.disabled = true; srch.limit = Math.min(SEARCH_MOST, srch.limit + SEARCH_PAGE); runSearch(); });
    panel.querySelectorAll('[data-search-retry]').forEach(b => b.onclick = () => { srch.error = ''; runSearch(); render(); });
    panel.querySelectorAll('[data-sres-open]').forEach(b => b.onclick = () => openPage(+b.dataset.sresOpen));
  }

  // ---------- stats (stage 1s): the Stats tab ----------
  // The Stats tab (design 2026-11-25-task-stats §9, the mockup the owner approved): pickers, the request in words, the eleven panels in
  // STATS_PANELS' order, "How long did these take?", then the box. Every figure is the engine's (GET /api/stats/panels), every sentence about one
  // is Python's (its `words`), drawn through esc; the page draws bars and numbers and words nothing. Nothing here names the voice controller.
  // The parameters as kept in this browser, each checked (anything else is the default's).
  function statsClean(o) {
    const out = {}, x = o && typeof o === 'object' ? o : {};
    if (STATS_WORD.periods.some(([k]) => k === x.period)) out.period = x.period;
    if (STATS_WORD.splits.some(([k]) => k === x.split)) out.split = x.split;
    for (const k of ['from', 'to']) if (typeof x[k] === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(x[k])) out[k] = x[k];
    if (typeof x.compare === 'boolean') out.compare = x.compare;
    return out;
  }
  // A word with its {slots} filled (pure).
  function statsFill(s, o) { return String(s).replace(/\{(\w+)\}/g, (m, k) => Object.prototype.hasOwnProperty.call(o || {}, k) ? String(o[k]) : m); }
  // A day as the panels write it: "1 November 2026" (full), "26 October" (long) or "26 Oct"; the day of the month alone for a week's column.
  function statsDay(iso, form) {
    const d = new Date(String(iso || '').slice(0, 10) + 'T12:00:00');
    if (isNaN(d)) return '';
    if (form === 'day') return String(d.getDate());
    return d.toLocaleDateString('en-GB', Object.assign({ day: 'numeric', month: form === 'short' || !form ? 'short' : 'long' }, form === 'full' ? { year: 'numeric' } : {}));
  }
  // The days from one day to another, both counted (a compare's span; nothing about a task).
  function statsSpanDays(a, b) {
    const x = new Date(String(a || '') + 'T12:00:00'), y = new Date(String(b || '') + 'T12:00:00');
    return isNaN(x) || isNaN(y) || y < x ? null : Math.round((y - x) / 86400000) + 1;
  }
  // The picker row (pure): Period, the custom range's two days only for `custom`, Compare (not for all time), Split. `days`: the period's
  // length for "Compare with the N days before". `set`: the result's `tags_set` (1b): a tag split is offered only for a list some counted
  // task has set, or while it is the split chosen.
  function statsBarHtml(p, w, days, set, resumeOpen) {
    const opt = (pairs, cur) => pairs.map(([v, l]) => `<option value="${esc(v)}"${v === cur ? ' selected' : ''}>${esc(l)}</option>`).join('');
    const rng = p.period === 'custom' ? `<span class="strange"><input type="date" id="st-from" value="${esc(p.from)}" aria-label="${esc(w.from)}"> ${esc(w.to)} <input type="date" id="st-to" value="${esc(p.to)}" aria-label="${esc(w.to)}"></span>` : '';
    const cw = /_week$/.test(p.period) ? w.compareWeek : /_month$/.test(p.period) ? w.compareMonth : days ? statsFill(w.compareDays, { n: days }) : '';
    const cmp = p.period !== 'all' && cw ? `<label class="stcmp"><input type="checkbox" id="st-compare"${p.compare ? ' checked' : ''}> ${esc(cw)}</label>` : '';
    return `<div class="stbar"><label class="stl per">${esc(w.period)} <select id="st-period" class="stperiod">${opt(w.periods, p.period)}</select></label>${rng}${cmp}`
      + `<label class="stl spl">${esc(w.split)} <select id="st-split">${opt(w.splits.filter(([k]) => !['type', 'skill', 'signal'].includes(k) || k === p.split || !!(set && set[k] === true)), p.split)}</select></label>`
      + `<button class="btn small stresume" id="st-resume" data-st-resume aria-expanded="${!!resumeOpen}">${esc(resumeOpen ? RESUME_WORD.hide : RESUME_WORD.open)}</button></div>`;
  }
  // One panel (pure): the folding heading with its base and era, the folded line (Python's head), the body only when open.
  function statsPanelHtml(key, title, base, era, head, body, folded) {
    return `<section class="stp${folded ? ' folded' : ''}" data-panel="${esc(key)}"><h3><button class="fold" data-stfold="${esc(key)}" aria-expanded="${!folded}">${esc(title)}</button>`
      + `${base ? `<span class="base">${esc(base)}</span>` : ''}${era ? `<span class="era">${esc(era)}</span>` : ''}</h3>`
      + `<div class="fhead">${esc(head)}</div>${folded ? '' : `<div class="stbody">${body}</div>`}</section>`;
  }
  // Headline figures (pure): each {n, l, vs, quiet}, the number first, its words, "against N" under it with compare.
  function statsFigsHtml(figs) {
    return `<div class="stfigs">${figs.map(f => `<div class="stfig${f.quiet ? ' quiet' : ''}"><span class="n">${esc(f.n)}</span><span class="l">${esc(f.l)}</span>${f.vs ? `<span class="vs">${esc(f.vs)}</span>` : ''}</div>`).join('')}</div>`;
  }
  // Columns over time (pure): values with their labels under them; opts {part: indexes hatched, before / beforeLabels: the period before,
  // muted, left of a rule, label: the chart's name, titles / beforeTitles: each column's whole name for the aria-label}.
  function statsColsHtml(values, labels, opts) {
    const o = opts || {}, before = o.before || null, part = o.part || [], bpart = o.beforePart || [];
    const top = Math.max(1, ...values.map(Number), ...(before || []).map(Number));
    const col = (v, cls) => { const h = v ? Math.max(2, Math.round(v / top * 100)) : 0; return `<span class="stcol${cls}"><i style="height:${h}%"></i><span class="v" style="bottom:${h}%">${esc(v)}</span></span>`; };
    const cols = [], ax = [];
    if (before) {
      before.forEach((v, j) => { cols.push(col(v, ' before' + (bpart.includes(j) ? ' part' : ''))); ax.push(`<span>${esc((o.beforeLabels || [])[j])}</span>`); });
      cols.push('<span class="stcol sep"></span>'); ax.push('<span class="sep"></span>');
    }
    values.forEach((v, i) => { cols.push(col(v, part.includes(i) ? ' part' : '')); ax.push(`<span>${esc(labels[i])}</span>`); });
    const names = o.titles || labels;
    let said = values.map((v, i) => `${names[i]} ${v}`).join(', ');
    if (before) said = (o.beforeTitles || o.beforeLabels || []).map((l, j) => `${l} ${before[j]}`).join(', ') + '; ' + said;
    return `<div class="stcols" role="img" aria-label="${esc((o.label || '') + ': ' + said)}">${cols.join('')}</div><div class="staxis" aria-hidden="true">${ax.join('')}</div>`;
  }
  // A bar list (pure): each row {name, frac 0..1, val, x (beside the value, muted), bfrac, bval (the period before)}; opts {label, compare}.
  function statsBarsHtml(rows, opts) {
    const o = opts || {}, pc = f => Math.max(0, Math.min(100, Math.round((Number(f) || 0) * 100)));
    const out = rows.map(r => {
      const two = o.compare && r.bfrac != null;
      const tr = two ? `<span class="tr two"><span><i style="width:${pc(r.frac)}%"></i></span><span><i style="width:${pc(r.bfrac)}%;background:var(--line)"></i></span></span>`
        : `<span class="tr"><i style="width:${pc(r.frac)}%"></i></span>`;
      return `<span class="lb2">${esc(r.name)}</span>${tr}<span class="val">${esc(r.val)}${r.x ? `<span class="x"> ${esc(r.x)}</span>` : ''}${two && r.bval != null ? ` <span class="vs">${esc(r.bval)}</span>` : ''}</span>`;
    });
    const said = rows.map(r => `${r.name} ${r.val}${r.x ? ' ' + r.x : ''}`).join('; ');
    return `<div class="stbars" role="img" aria-label="${esc((o.label || '') + ': ' + said)}">${out.join('')}</div>`;
  }
  // A share of one base, segmented (pure): parts [class, name, n] (a zero is left out), each count named beside its swatch; `width` 0..1
  // draws it shorter, by its size.
  function statsShareHtml(parts, label, width) {
    const shown = parts.filter(([, , n]) => n);
    const seg = shown.map(([c, , n]) => `<i class="${esc(c)}" style="flex:${Number(n)} 1 0"></i>`).join('');
    const keys = shown.map(([c, name, n]) => `<li><i class="${esc(c)}"></i>${esc(name)} <b>${esc(n)}</b></li>`).join('');
    const tot = shown.reduce((a, [, , n]) => a + Number(n), 0);
    const w = width != null ? ` style="width:${Math.round(Math.max(width, 0.04) * 100)}%"` : '';
    return `<div class="stseg"${w} role="img" aria-label="${esc(label + ': ' + shown.map(([, name, n]) => `${name} ${n}`).join(', ') + ', of ' + tot)}">${seg}</div><ul class="stkeys">${keys}</ul>`;
  }
  // Ranges of days (pure): each row {label, median, p80}: the median a dot, the bar from it to where four in five had finished; one axis.
  function statsRangeRowsHtml(rows, w) {
    const top = Math.max(1, ...rows.map(r => Number(r.p80 != null ? r.p80 : r.median) || 0));
    const at = v => (Math.min(v, top) / top * 100).toFixed(1);
    const ax = `<span></span><span class="tk" aria-hidden="true"><span style="left:0">0</span>${top >= 2 ? `<span style="left:${(Math.round(top / 2) / top * 100).toFixed(1)}%">${esc(Math.round(top / 2))}</span>` : ''}<span style="left:100%">${esc(top)} ${esc(w.days)}</span></span><span></span>`;
    const tr = rows.map(r => `<span>${esc(r.label)}</span><span class="tr">${r.p80 != null ? `<span class="r" style="left:${at(r.median)}%;width:${(at(r.p80) - at(r.median)).toFixed(1)}%"></span>` : ''}<span class="d" style="left:${at(r.median)}%"></span></span>`
      + `<span class="val"><b>${esc(r.median)}</b> · <b>${esc(r.p80 != null ? r.p80 : '—')}</b></span>`).join('');
    const said = rows.map(r => `${r.label} ${r.median} and ${r.p80 != null ? r.p80 : '—'}`).join('; ');
    return `<div class="strange-rows" role="img" aria-label="${esc(w.titles.days + ': ' + said)}">${ax}${tr}</div>`
      + `<p class="stcap"><span class="key"><i style="border-radius:50%"></i>${esc(w.half)}</span><span class="key"><i style="background:var(--accent-soft);border:1px solid var(--accent)"></i>${esc(w.fourInFive)}</span></p>`;
  }
  // Tasks with steps (pure): a row each, the task's number and name (a link to its page), how many of its steps are closed, reached.
  function statsMsHtml(rows, w) {
    return `<div class="stms">${rows.map(r => {
      const n = Number(r.steps) || 0, d = Number(r.closed) || 0, pct = n ? Math.round(d / n * 100) : 0, reached = r.reached_on != null;
      return `<div class="ms${reached ? ' reached' : ''}"><span class="nm"><a class="code" href="/t/${Number(r.id)}" data-st-task="${Number(r.id)}">Task-${Number(r.id)}</a>${esc(r.name)}${r.longterm ? ` <span class="chip lt">${esc(w.longterm)}</span>` : ''}</span>`
        + `<span class="pr"><span class="bar"><span style="width:${pct}%"></span></span>${esc(statsFill(w.steps, { d, n }))}${reached ? ' · ' + esc(w.reached) : ''}</span></div>`;
    }).join('')}</div>`;
  }
  // The figures of a chart as a table (pure): `cols` the heads, `rows` arrays of cells (the first a name, the others numbers).
  function statsTableHtml(cols, rows) {
    return `<div class="stscroll"><table class="utable"><thead><tr>${cols.map((c, i) => `<th${i ? ' class="num"' : ''}>${esc(c)}</th>`).join('')}</tr></thead>`
      + `<tbody>${rows.map(r => `<tr>${r.map((v, i) => i ? `<td class="num" data-l="${esc(String(cols[i]).toLowerCase())}">${esc(v)}</td>` : `<td>${esc(v)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
  }
  // A chart with "Show the figures as a table" under it; the table under the chart once asked for (`tables` holds the chart keys open).
  function statsChartHtml(key, chart, cols, rows, tables, w) {
    const on = tables.has(key);
    return `${chart}${on ? statsTableHtml(cols, rows) : ''}<button class="btn small sttable" data-sttable="${esc(key)}" aria-expanded="${on}">${esc(on ? w.tableHide : w.table)}</button>`;
  }
  // Python's sentences, each a note.
  function statsNotesHtml(lines, cls) { return (lines || []).map(s => `<p class="${cls || 'stnote'}">${esc(s)}</p>`).join(''); }
  // A split's key as drawn: (none) has no name of its own. A tag split's keys (1b, `r` the result) by the owner's names (statsTagName).
  function statsKey(k, split, w, r) {
    if (r && ['type', 'skill', 'signal'].includes(split)) return statsTagName(r, split, k, w);
    if (k === '(none)' || k === '' || k == null) return split === 'project' || split === 'none' ? w.noProject : '—';
    return split === 'source' && w.sources[k] ? w.sources[k] : String(k);
  }
  // A tag key as drawn (1b): "(none)" (a list set empty) and "(untagged)" (a list never set) in Python's words (stats_words.TAG_NONE,
  // UNTAGGED), else the owner's configured name from the result's `tag_names`, else the key itself.
  function statsTagName(r, list, k, w) {
    if (k === '(none)') return (w.tagNone || {})[list] || '—';
    if (k === '(untagged)') return w.untagged;
    const n = (((r && r.tag_names) || {})[list] || {})[k];
    return n == null || n === '' ? String(k == null ? '' : k) : String(n);
  }
  // A capital first letter (a column's or a strip's title from a word of the table).
  function statsCap(s) { s = String(s || ''); return s.charAt(0).toUpperCase() + s.slice(1); }
  // A split's name as the picker says it (a tag split, kept for 1b, has none here).
  function statsSplitName(split, w) { return (w.splits.find(([k]) => k === split) || ['', ''])[1]; }
  // Flow (pure): the figures, the three weekly strips (came in, finished, dropped) with the period before muted left of a rule, a split's
  // table, the age of what is open, then Python's sentences.
  function statsFlowHtml(r, w, o) {
    const p = r.panels.flow, f = p.figures || {}, b = p.before && p.before.figures, cmp = !!b, split = r.params.split;
    const vs = k => (cmp && b[k] != null ? statsFill(w.against, { n: b[k] }) : '');
    const st = f.open_start;
    const figs = [{ n: f.came, l: w.came, vs: vs('came') }, { n: f.finished, l: w.finished, vs: vs('finished') }, { n: f.dropped, l: w.dropped, vs: vs('dropped') },
      { n: f.let_go, l: w.letGo, vs: vs('let_go') }, { n: f.open_now, l: w.openNow }];
    if (st) figs.push({ n: (st.exact ? '' : '~') + st.n, l: statsFill(w.openOn, { day: statsDay(st.day) }), vs: cmp && b.open_start ? statsFill(w.against, { n: (b.open_start.exact ? '' : '~') + b.open_start.n }) : '' });
    const weeks = p.weeks || [], bw = (cmp && p.before.weeks) || [];
    const labels = weeks.map(x => statsDay(x.start, 'day')), titles = weeks.map(x => statsDay(x.start, 'long'));
    const part = weeks.map((x, i) => (x.part ? i : -1)).filter(i => i >= 0), bpart = bw.map((x, i) => (x.part ? i : -1)).filter(i => i >= 0);
    let strips = '';
    if (weeks.length) {
      strips = '<div class="stmult">' + [['came', w.came], ['finished', w.finished], ['dropped', w.dropped]].map(([k, t]) => `<div><p class="sth">${esc(statsCap(t))} <b>${esc(f[k])}</b>${cmp && b[k] != null ? `<span>${esc(statsFill(w.against, { n: b[k] }))}</span>` : ''}</p>`
        + statsColsHtml(weeks.map(x => x[k]), labels, { part, before: cmp && bw.length ? bw.map(x => x[k]) : null, beforePart: bpart, beforeLabels: bw.map(x => statsDay(x.start, 'day')), beforeTitles: bw.map(x => statsDay(x.start, 'long')), titles, label: statsCap(t) }) + '</div>').join('') + '</div>';
      const first = (bw.length ? bw : weeks)[0].start, last = weeks[weeks.length - 1].start, bd = cmp && r.range.before ? statsSpanDays(r.range.before[0], r.range.before[1]) : null;
      strips += `<p class="stcap">${esc(statsFill(w.weeksOf, { from: statsDay(first, 'long'), to: statsDay(last, 'long') }))} <span class="key"><i></i>${esc(w.week)}</span>${part.length || bpart.length ? `<span class="key"><i class="part"></i>${esc(w.partWeek)}</span>` : ''}${bd ? `<span class="key"><i class="before"></i>${esc(statsFill(w.before, { n: bd }))}</span>` : ''}</p>`;
      const cols = [w.week].concat([w.came, w.finished, w.dropped].map(statsCap));
      strips = statsChartHtml('flow:weeks', strips, cols, bw.concat(weeks).map(x => [statsDay(x.start, 'long'), x.came, x.finished, x.dropped]), o.tables, w);
    }
    let spl = '';
    if (p.split_rows) {
      const cols = [statsSplitName(split, w)].concat([w.came, w.finished, w.dropped, w.openNow].map(statsCap));
      spl = statsTableHtml(cols, p.split_rows.map(x => [statsKey(x.key, split, w, r), x.came, x.finished, x.dropped, x.open_now]));
    }
    const a = p.ages || {}, ak = ['week', 'month', 'quarter', 'older'], amax = Math.max(1, ...ak.map(k => Number(a[k]) || 0)), aN = ak.reduce((s, k) => s + (Number(a[k]) || 0), 0);
    const ageRows = ak.map((k, i) => ({ name: w.ageRows[i], frac: (Number(a[k]) || 0) / amax, val: String(a[k] || 0) }));
    const ages = aN ? `<div><p class="sub">${esc(w.ages)}</p>${statsChartHtml('flow:ages', statsBarsHtml(ageRows, { label: w.ages }), ['', w.openNow], ageRows.map(x => [x.name, x.val]), o.tables, w)}</div>` : '';
    return statsFigsHtml(figs) + strips + spl + ages + statsNotesHtml(o.lines);
  }
  // Follow-through (pure): the two classes side by side, never one bar and never added: each its own count of its own base (on time of
  // resolved, the engine's percentage beside it only when it gave one), its outcomes as one segmented bar; a class the record does not
  // cover yet says so. Python's sentences under them, its last `lesser` (Python's count: dates moved, dates heard, undated commitments,
  // why dropped) behind one line, open while `o.more`.
  function statsFollowHtml(r, w, o) {
    const p = r.panels.follow, to = r.range.to, b = p.before;
    const box = (which, title) => {
      const c = p[which] || {};
      if (c.since && to && c.since > to) return `<div><div class="stshare"><div class="sth"><b>${esc(title)}</b></div><p class="stnone">${esc(statsFill(w.notKept, { day: statsDay(c.since, 'full') }))}</p></div></div>`;
      const big = c.resolved ? `<span class="big">${esc(statsFill(w.ofN, { a: c.on_time, b: c.resolved }))}</span><span class="base">${esc(w.outcomes.on_time)}${c.pct != null ? ' ' + esc(statsFill(w.pct, { n: c.pct })) : ''}</span>` : '';
      const ks = [['c-ok', 'on_time'], ['c-day', 'within_day'], ['c-late', 'late'], ['c-miss', 'missed'], ['c-aside', 'aside'], ['c-after', 'dropped_after'], ['c-let', 'lapsed']];
      const parts = ks.map(([cl, k]) => [cl, w.outcomes[k], Number(c[k]) || 0]);
      const share = parts.some(x => x[2]) ? statsChartHtml('follow:' + which, statsShareHtml(parts, title), ['', title], parts.map(x => [x[1], x[2]]), o.tables, w) : '';
      const bc = b && b[which];
      const vs = bc && bc.resolved ? `<p class="stvs">${esc(statsFill(w.before, { n: statsSpanDays(r.range.before[0], r.range.before[1]) || '' }))}: ${esc(statsFill(w.ofN, { a: bc.on_time, b: bc.resolved }))} ${esc(w.outcomes.on_time)}${bc.pct != null ? ' ' + esc(statsFill(w.pct, { n: bc.pct })) : ''}</p>` : '';
      return `<div><div class="stshare"><div class="sth"><b>${esc(title)}</b>${big}</div>${share}${vs}</div></div>`;
    };
    let spl = '';
    if (p.split_rows) {
      const cell = c => (c && c.came ? statsFill(w.ofN, { a: c.on_time, b: c.resolved }) + (c.pct != null ? ' ' + statsFill(w.pct, { n: c.pct }) : '') : '—');
      spl = statsTableHtml([statsSplitName(r.params.split, w), w.outside, w.own], p.split_rows.map(x => [statsKey(x.key, r.params.split, w, r), cell(x.outside), cell(x.own)]));
    }
    const lines = o.lines || [], tail = Math.max(0, Math.min(lines.length, Number(o.lesser) || 0));
    const main = lines.slice(0, lines.length - tail), more = lines.slice(lines.length - tail);
    return `<div class="sttwo">${box('outside', w.outside)}${box('own', w.own)}</div>${spl}${statsNotesHtml(main)}`
      + (more.length ? `<details class="stmore" data-stmore${o.more ? ' open' : ''}><summary>${esc(w.more)}</summary><div>${statsNotesHtml(more)}</div></details>` : '');
  }
  // Where it went (pure): each share with its base and the large tasks beside it, the size mix in one hue, then Python's sentences.
  function statsWhereHtml(r, w, o) {
    const p = r.panels.where, split = r.params.split, rows = p.rows || [];
    const head = split === 'area' ? w.byArea : split === 'source' ? w.bySource : (w.byTag || {})[split] || w.byProject;
    const bars = rows.map(x => ({ name: statsKey(x.key, split === 'none' ? 'project' : split, w, r), frac: (Number(x.share) || 0) / 100, val: x.share != null ? statsFill(w.whereRow, { share: x.share, n: x.tasks }) : '', x: x.large ? statsFill(w.plusLarge, { n: x.large }) : '' }));
    const list = rows.length ? `<div><p class="sub">${esc(head)}</p>${statsChartHtml('where:rows', statsBarsHtml(bars, { label: head }), [w.key, '%', 'L'], rows.map((x, i) => [bars[i].name, x.share != null ? x.share : '—', x.large || 0]), o.tables, w)}<p class="stcap">${esc(p.large_counted ? w.whereCapAll : w.whereCap)}</p></div>` : '';
    const s = p.sizes || {}, sz = [['sz1', 'XS'], ['sz2', 'S'], ['sz3', 'M'], ['sz4', 'L']].map(([c, k]) => [c, k, Number(s[k]) || 0]);
    const mix = sz.some(x => x[2]) ? `<div><p class="sub">${esc(w.bySize)}</p>${statsChartHtml('where:sizes', statsShareHtml(sz, w.bySize), [w.size, ''], sz.map(x => [x[1], x[2]]), o.tables, w)}</div>` : '';
    return statsNotesHtml((o.lines || []).slice(0, 1)) + list + mix + statsNotesHtml((o.lines || []).slice(1));
  }
  // Multi-step work (pure): Python's counts, then a row per task with steps.
  function statsMultiHtml(r, w, o) {
    const p = r.panels.multi;
    return statsNotesHtml((o.lines || []).slice(0, 1)) + ((p.rows || []).length ? statsMsHtml(p.rows, w) : '') + statsNotesHtml((o.lines || []).slice(1));
  }
  // Sources (pure): each group's endings as one bar scaled to the largest group, then Python's sentences.
  function statsSourcesHtml(r, w, o) {
    const p = r.panels.sources, rows = (p.rows || []).slice().sort((a, b) => b.tasks - a.tasks || String(a.key).localeCompare(String(b.key)));
    const top = Math.max(1, ...rows.map(x => Number(x.tasks) || 0));
    const one = x => {
      const name = statsKey(x.key, 'source', w), parts = [['c-ok', w.finished, x.finished], ['c-aside', w.dropped, x.dropped], ['c-let', w.letGo, x.let_go], ['c-open', w.outcomes.open, x.open]];
      return `<div><div class="stshare"><div class="sth"><b>${esc(name)}</b><span class="base">${esc(statsCount(w.bases.sources, x.tasks))}</span></div>${statsShareHtml(parts, name, (Number(x.tasks) || 0) / top)}</div></div>`;
    };
    const cols = [w.split, w.finished, w.dropped, w.letGo, w.outcomes.open].map(statsCap);
    const chart = rows.length ? statsChartHtml('sources:rows', rows.map(one).join(''), cols, rows.map(x => [statsKey(x.key, 'source', w), x.finished, x.dropped, x.let_go, x.open]), o.tables, w) : '';
    return chart + statsNotesHtml(o.lines);
  }
  // Days from asked to finished (pure): a range per size (half by the dot, four in five by the bar's end), in days only, then Python's sentences.
  function statsDaysHtml(r, w, o) {
    const s = r.panels.days.sizes || {};
    const rows = ['XS', 'S', 'M', 'L', 'none'].filter(k => s[k] && s[k].n && s[k].median != null).map(k => ({ label: k === 'none' ? w.noSize : k, median: s[k].median, p80: s[k].p80 }));
    const chart = rows.length ? statsChartHtml('days:sizes', statsRangeRowsHtml(rows, w), [w.size, '½', '⅘'], rows.map(x => [x.label, x.median, x.p80 != null ? x.p80 : '—']), o.tables, w) : '';
    return statsNotesHtml((o.lines || []).slice(0, 1)) + chart + statsNotesHtml((o.lines || []).slice(1));
  }
  // Rhythm (pure): when closes were recorded by weekday and by hour, when recordings happened, then Python's sentences (sittings, voice,
  // Applies, follow-up questions).
  function statsRhythmHtml(r, w, o) {
    const p = r.panels.rhythm, c = p.closes || {}, rec = p.recordings || {}, out = [];
    if (c.n && Array.isArray(c.weekdays)) out.push(`<div><p class="sub">${esc(w.closesByDay)} · ${esc(c.n)}</p>${statsChartHtml('rhythm:closes', statsColsHtml(c.weekdays, w.weekdays, { label: w.closesByDay }), ['', w.closesByDay], w.weekdays.map((d, i) => [d, c.weekdays[i]]), o.tables, w)}</div>`);
    if (c.n && Array.isArray(c.hours)) {
      const top = Math.max(1, ...c.hours);
      const strip = `<div class="sthours" role="img" aria-label="${esc(w.byHour + ': ' + c.hours.map((v, h) => `${h} ${v}`).join(', '))}">${c.hours.map(v => `<i style="height:${Math.round(v / top * 100)}%"></i>`).join('')}</div>`
        + '<div class="sthaxis" aria-hidden="true"><span>0</span><span>6</span><span>12</span><span>18</span><span>24</span></div>';
      out.push(`<div><p class="sub">${esc(w.byHour)}</p>${statsChartHtml('rhythm:hours', strip, ['', w.byHour], c.hours.map((v, h) => [String(h), v]), o.tables, w)}</div>`);
    }
    if (rec.n && Array.isArray(rec.weekdays)) out.push(`<div><p class="sub">${esc(w.recordingsByDay)} · ${esc(rec.n)}</p>${statsChartHtml('rhythm:recordings', statsColsHtml(rec.weekdays, w.weekdays, { label: w.recordingsByDay }), ['', w.recordingsByDay], w.weekdays.map((d, i) => [d, rec.weekdays[i]]), o.tables, w)}</div>`);
    return out.join('') + statsNotesHtml(o.lines);
  }
  // People (pure): Python's sentences, and the people most tasks are owed to (names as the records wrote them).
  function statsPeopleHtml(r, w, o) {
    const rows = r.panels.people.rows || [], top = Math.max(1, ...rows.map(x => Number(x.tasks) || 0));
    const bars = rows.map(x => ({ name: x.name == null ? '—' : x.name, frac: (Number(x.tasks) || 0) / top, val: statsFill(w.owedRow, { n: x.tasks, f: x.finished }) }));
    const list = rows.length ? `<div><p class="sub">${esc(w.mostOwed)}</p>${statsChartHtml('people:rows', statsBarsHtml(bars, { label: w.mostOwed }), [w.key, w.cols[1], statsCap(w.finished)], rows.map((x, i) => [bars[i].name, x.tasks, x.finished]), o.tables, w)}</div>` : '';
    const lines = o.lines || [];
    return statsNotesHtml(lines.slice(0, -1)) + list + statsNotesHtml(lines.slice(-1));
  }
  // What Claude proposed (pure): one table of the kinds offered, then Python's sentences (the assistant's among them).
  function statsClaudeHtml(r, w, o) {
    const rows = r.panels.claude.rows || {}, keys = ['mail', 'recording', 'planner', 'links', 'filing', 'ripple', 'other'];
    const got = keys.map((k, i) => [w.kinds[i], rows[k] || {}]).filter(([, x]) => x.offered || x.accepted || x.dismissed || x.undone);
    const table = got.length ? statsTableHtml(w.cols, got.map(([n, x]) => [n, x.offered || 0, x.accepted || 0, x.dismissed || 0, x.undone || 0])) : '';
    return table + statsNotesHtml(o.lines);
  }
  // Kinds and skills (1b, pure): Python's first sentence, the finished tasks by kind of work and by skill as bar lists (names from the
  // result's `tag_names`, "(none)" and "(untagged)" in Python's words), the skills by project as a table, then Python's other sentences.
  // The kinds' bars hold only kinds with a finished task (the table keeps every row), and a share that rounds to 0 of a row with
  // finished tasks reads "under 1%" (the 1b fix pass, P1 and P2).
  function statsKindsHtml(r, w, o) {
    const p = r.panels.kinds || {}, lines = o.lines || [], types = (p.types || []).filter(x => x && (x.finished || x.dropped)), skills = p.skills || [];
    const top = rows => Math.max(1, ...rows.map(x => Number(x.finished) || 0)), tT = top(types), sT = top(skills);
    const ex = x => (x.share_effort == null ? '' : statsFill(Number(x.share_effort) === 0 && Number(x.finished) > 0 ? w.effortUnder : w.effortX, { n: x.share_effort }));
    const tb = types.map(x => ({ name: statsTagName(r, 'type', x.key, w), frac: (Number(x.finished) || 0) / tT, val: String(Number(x.finished) || 0), x: ex(x) }));
    const sb = skills.map(x => ({ name: statsTagName(r, 'skill', x.key, w), frac: (Number(x.finished) || 0) / sT, val: String(Number(x.finished) || 0), x: ex(x) }));
    const dash = v => (v == null ? '—' : v);
    const tc = types.length ? `<div><p class="sub">${esc(w.kindsBy)}</p>${statsChartHtml('kinds:types', statsBarsHtml(tb.filter((b, i) => Number(types[i].finished) > 0), { label: w.kindsBy }), [statsSplitName('type', w), statsCap(w.finished), statsCap(w.dropped), w.shareTasks, w.shareEffort], types.map((x, i) => [tb[i].name, x.finished || 0, x.dropped || 0, dash(x.share_tasks), dash(x.share_effort)]), o.tables, w)}</div>` : '';
    const sc = skills.length ? `<div><p class="sub">${esc(w.skillsBy)}</p>${statsChartHtml('kinds:skills', statsBarsHtml(sb, { label: w.skillsBy }), [statsSplitName('skill', w), statsCap(w.finished), w.shareEffort], skills.map((x, i) => [sb[i].name, x.finished || 0, dash(x.share_effort)]), o.tables, w)}</div>` : '';
    const g = p.grid || {}, gp = Array.isArray(g.projects) ? g.projects : [], gr = Array.isArray(g.rows) ? g.rows : [];
    const grid = gp.length && gr.length ? `<div><p class="sub">${esc(w.skillsGrid)}</p>${statsTableHtml([statsSplitName('skill', w)].concat(gp.map(x => statsKey(x, 'project', w))), gr.map(x => [statsTagName(r, 'skill', x.key, w)].concat(gp.map(c => Number((x.cells || {})[c]) || 0))))}</div>` : '';
    return statsNotesHtml(lines.slice(0, 1)) + tc + sc + grid + statsNotesHtml(lines.slice(1));
  }
  // Signals (1b, pure): Python's first sentence, the signals read by the model and the counted signals (TAG_WORD.counted, the words of
  // stats_words.SIGNAL_WORDS) as two bar lists, the lead share when the engine gives one, then Python's other sentences. A share that
  // rounds to 0 of a row with finished tasks reads "under 1%" (the 1b fix pass, P2).
  function statsSignalsHtml(r, w, o) {
    const p = r.panels.signals || {}, lines = o.lines || [], rows = p.rows || [];
    const model = rows.filter(x => x && x.kind === 'model'), counted = rows.filter(x => x && x.kind === 'counted');
    const t = Math.max(1, ...rows.map(x => Number((x || {}).finished) || 0));
    const ex = x => (x.share_effort == null ? '' : statsFill(Number(x.share_effort) === 0 && Number(x.finished) > 0 ? w.effortUnder : w.effortX, { n: x.share_effort }));
    const one = (list, label, key, name) => {
      if (!list.length) return '';
      const b = list.map(x => ({ name: name(x.key), frac: (Number(x.finished) || 0) / t, val: String(Number(x.finished) || 0), x: ex(x) }));
      return `<div><p class="sub">${esc(label)}</p>${statsChartHtml(key, statsBarsHtml(b, { label }), [w.key, statsCap(w.finished), w.shareEffort], list.map((x, i) => [b[i].name, x.finished || 0, x.share_effort == null ? '—' : x.share_effort]), o.tables, w)}</div>`;
    };
    const lead = p.lead_share != null ? statsNotesHtml([statsFill(w.leadShare, { n: p.lead_share })]) : '';
    return statsNotesHtml(lines.slice(0, 1)) + one(model, w.sigModel, 'signals:model', k => statsTagName(r, 'signal', k, w))
      + one(counted, w.sigCounted, 'signals:counted', k => String(((TAG_WORD.counted || {})[k]) || k)) + lead + statsNotesHtml(lines.slice(1));
  }
  // Your estimates (pure): Python's sentences, one a line, as the answers arrive.
  function statsEstimatesHtml(r, w, o) { return statsNotesHtml((o.lines || []).slice(0, 1)) + `<ul class="stlist">${(o.lines || []).slice(1).map(s => `<li>${esc(s)}</li>`).join('')}</ul>`; }
  // Curiosities (pure): Python's sentences, one a line.
  function statsCurioHtml(r, w, o) { return `<ul class="stlist">${(o.lines || []).map(s => `<li>${esc(s)}</li>`).join('')}</ul>`; }
  // The number a panel's heading says, the thing its words name (STATS_WORD.bases): what came in, the tasks below large in the hours,
  // tasks with steps, tasks by source, tasks learned of, closes, tasks owed, offers, answers, tasks finished. Follow-through has none.
  function statsHeadCount(k, p) {
    const v = { flow: (p.figures || {}).came, where: p.base, multi: p.tasks, sources: p.base, days: p.base, rhythm: (p.closes || {}).n,
      people: (p.owed || {}).tasks, claude: p.offered, estimates: p.answers, curio: p.base, kinds: p.named, signals: p.base }[k];
    return Number.isInteger(v) ? v : null;
  }
  // A count with its noun, one of them in the singular ("1 task", "1 close", "1 answer").
  function statsCount(tpl, n) { return statsFill(n === 1 ? String(tpl).replace(/\{n\} (task|close|answer)s\b/, '{n} $1') : tpl, { n }); }
  // The panels (pure): `o` {folded(key, i): whether it starts folded (i: its place in STATS_PANELS), tables, more}. A panel the record does not cover draws Python's "Not enough
  // records yet" in its place; one with nothing to say (no sentence, no base) is left out.
  function statsPanelsHtml(r, w, o) {
    const words = (r.words && r.words.panels) || {};
    return STATS_PANELS.filter(k => r.panels && r.panels[k]).map(k => {
      const p = r.panels[k], wd = words[k] || { head: '', lines: [], none: null }, n = statsHeadCount(k, p);
      if (!wd.none && !wd.head && !(wd.lines || []).length && !p.base) return '';
      const tpl = k === 'where' && p.large_counted ? w.bases.whereAll : w.bases[k];
      const base = n != null && tpl ? statsCount(tpl, n) : '';
      const era = p.era === 'lived' && p.since ? statsFill(w.since, { day: statsDay(p.since, 'long') }) : '';
      const shut = o.folded(k, STATS_PANELS.indexOf(k));
      const several = k !== 'kinds' && k !== 'signals' && (p.notes || []).includes('several_each') ? statsNotesHtml([w.severalEach]) : '';      // 1b: a split by skill or signal counts a task under each key (Python's lines say it only for the two tag panels)
      const body = shut ? '' : wd.none ? `<p class="stnone">${esc(wd.none)}</p>` : ({ flow: statsFlowHtml, follow: statsFollowHtml, where: statsWhereHtml, kinds: statsKindsHtml, signals: statsSignalsHtml, multi: statsMultiHtml, sources: statsSourcesHtml, days: statsDaysHtml, rhythm: statsRhythmHtml, people: statsPeopleHtml, claude: statsClaudeHtml, estimates: statsEstimatesHtml, curio: statsCurioHtml })[k](r, w, { lines: wd.lines || [], tables: o.tables, lesser: wd.lesser, more: o.more }) + several;
      return statsPanelHtml(k, w.titles[k], wd.none ? '' : base, era, wd.head || '', body, shut);
    }).join('');
  }
  // "How long did these take?" (pure): the head (Python's), the waiting rows largest first, `o.max` of them unless `o.all`, then "N more";
  // "Answers you gave (N)" opens the answered rows with their answer marked, to change one. `tw` TIME_WORD (the six answers and Not sure).
  function statsTimeHtml(list, w, tw, o) {
    if (!list) return '';
    const keys = ['under_30', 'hour', 'few_hours', 'day', 'few_days', 'week_plus', 'unsure'];
    const row = (t, mark) => `<div class="sttask"><div class="tt"><a class="name" href="/t/${Number(t.id)}" data-st-task="${Number(t.id)}"><span class="code">Task-${Number(t.id)}</span> ${esc(t.name)}</a>${t.closed_on ? `<span class="when">${esc(w.finished)} ${esc(statsDay(t.closed_on))}</span>` : ''}</div>`
      + `<div class="stans" role="group" aria-label="${esc(statsFill(tw.q, { n: Number(t.id) }))}">${keys.map(k => `<button class="schip${k === 'unsure' ? ' ns' : ''}${mark === k ? ' on' : ''}" data-stans="${Number(t.id)}" data-bucket="${k}" aria-pressed="${mark === k}">${esc(tw[k])}</button>`).join('')}</div></div>`;
    const waiting = list.waiting || [], answered = list.answered || [], shown = o.all ? waiting : waiting.slice(0, o.max);
    const rest = (Number(list.total_waiting) || waiting.length) - shown.length;
    const more = rest > 0 && shown.length < waiting.length ? `<button class="linkish" data-stlist="all">${esc(statsFill(w.listMore, { n: rest }))}</button>` : '';
    const nA = Number(list.total_answered) || answered.length;
    const ans = nA ? `<button class="linkish" data-stlist="answered" aria-expanded="${!!o.answered}">${esc(statsFill(w.listAnswered, { n: nA }))}</button>` : '';
    return `<section class="sttime"><h3>${esc(w.list)}</h3><p class="hint">${esc(list.head || '')}</p>${shown.map(t => row(t, null)).join('')}`
      + (more || ans ? `<p class="stnote stmorel">${more}${more && ans ? ' · ' : ''}${ans}</p>` : '')
      + (o.answered && answered.length ? `<div class="stanswered"><p class="stnote">${esc(w.listChange)}</p>${answered.map(t => row(t, t.bucket)).join('')}</div>` : '') + '</section>';
  }
  // The query of a load: the parameters as GET /api/stats/panels reads them (from and to only for a custom range).
  function statsQuery(p, withSplit) {
    const q = new URLSearchParams({ period: p.period });
    if (p.period === 'custom') { if (p.from) q.set('from', p.from); if (p.to) q.set('to', p.to); }
    if (withSplit) { q.set('compare', p.compare ? 'true' : 'false'); q.set('split', p.split); }
    return q.toString();
  }
  // The panels and the list, read together under one number: an older answer is dropped. A custom range waits for its two days.
  async function loadStats() {
    if (stv.p.period === 'custom' && !(stv.p.from && stv.p.to)) return;
    const seq = ++stv.seq;
    stv.loading = true;
    let res, list;
    try { [res, list] = await Promise.all([api('/api/stats/panels?' + statsQuery(stv.p, true)), api('/api/stats/time/waiting?' + statsQuery(stv.p, false))]); }
    catch (e) {
      if (seq !== stv.seq) return;
      stv.loading = false;
      if (e.message === 'signed out') return;
      stv.error = e.detail || e.message || 'no answer';
      if (ui.tab === 'stats' && ui.page === null) render();
      return;
    }
    if (seq !== stv.seq) return;
    Object.assign(stv, { res, list, loading: false, error: '', at: Date.now() });
    if (ui.tab === 'stats' && ui.page === null) render();
  }
  // The resume context's address (pure): the tab's own answer's range as `from` / `to`, none for all time; `format` only for the download.
  function resumeQuery(res, p, format) {
    const q = new URLSearchParams(), r = res && res.range;
    if (p && p.period !== 'all' && r && r.from && r.to) { q.set('from', String(r.from).slice(0, 10)); q.set('to', String(r.to).slice(0, 10)); }
    if (format) q.set('format', format);
    return q.toString();
  }
  // The one place that reads the route's keys (pure, over its JSON): state, from, to, text, file, reasons, private.conflicts.
  function resumeFields(v) {
    const o = v && typeof v === 'object' ? v : {}, pr = o.private && typeof o.private === 'object' ? o.private : {};
    return { state: o.state, from: o.from, to: o.to, text: typeof o.text === 'string' ? o.text : '', file: typeof o.file === 'string' && o.file ? o.file : 'resume-context.md',
      reasons: Array.isArray(o.reasons) ? o.reasons : [], conflicts: Array.isArray(pr.conflicts) ? pr.conflicts : [] };
  }
  // The section (pure): `v` is stv.resume, `w` RESUME_WORD. Nothing when closed. The server's text is drawn through esc and never changed.
  function resumeHtml(v, w) {
    if (!v || !v.open) return '';
    const shell = (state, body) => `<section class="stresumebox" id="st-resume-box" data-rs-state="${state}">${body}</section>`;
    const retry = `<button class="btn small" id="rs-retry" data-rs="retry">${esc(w.retry)}</button>`;
    const msg = v.msg === 'copyFailed' ? `<p class="hint warn" role="status" data-rs-msg>${esc(w.copyFailed)}</p>` : '';
    const err = v.error ? `<p class="hint warn" role="status" data-rs-error>${esc(statsFill(w.failed, { why: v.error }))} ${retry}</p>` : '';
    if (!v.res) return v.error ? shell('failed', err) : shell('loading', `<div class="empty">${esc(w.loading)}</div>`);
    const f = resumeFields(v.res);
    if (f.state === 'nothing_visible') return shell('nothing_visible', err + `<p class="pubnote" data-rs-nothing>${esc(f.text)}</p>`);
    if (f.state === 'refused') {
      const rs = f.reasons.map(x => `<li>${esc(x)}</li>`).join('');
      const cs = f.conflicts.filter(c => c && typeof c === 'object' && c.name != null && String(c.name) !== '');
      return shell('refused', err + `<p class="pubnote">${esc(w.refused)}</p><ul class="pubreasons">${rs}</ul>`
        + (cs.length ? `<div data-rs-conflicts><p class="hint warn">${esc(w.conflicts)}</p><ul>${cs.map(c => `<li><b>${esc(c.name)}</b></li>`).join('')}</ul></div>` : ''));
    }
    if (f.state !== 'ok') return shell('loading', err + `<div class="empty">${esc(w.loading)}</div>`);
    const span = f.from && f.to ? `${statsDay(f.from, 'full')} to ${statsDay(f.to, 'full')}` : '';
    return shell('ok', `<h3>${esc(span ? statsFill(w.head, { span }) : w.open)}</h3><p class="hint">${esc(w.sub)}</p>` + err
      + `<pre class="resumetext" id="rs-text">${esc(f.text)}</pre>`
      + `<div class="resumeacts"><button class="btn small" id="rs-copy" data-rs="copy" aria-live="polite">${esc(v.msg === 'copied' ? w.copied : w.copy)}</button> <button class="btn small" id="rs-download" data-rs="download"${v.busy ? ' disabled' : ''}>${esc(w.download)}</button></div>${msg}`
      + `<p class="hint">${esc(w.highlights)} <a href="/stats/publish" id="rs-preview" data-pub="open">${esc(w.previewLink)}</a></p>`);
  }
  // The section opened or closed; opened, it reads at the next draw (resumeSync) and its heading is scrolled into view once, here
  // after the draw that shows it (on a phone it opens far below the bar's button); never on a redraw or a period's new read.
  function resumeToggle() {
    const rs = stv.resume;
    rs.open = !rs.open; rs.msg = ''; render();
    const box = rs.open ? document.getElementById('st-resume-box') : null;
    if (box && typeof box.scrollIntoView === 'function') box.scrollIntoView({ block: 'start' });
  }
  // Called by renderStats: while open, read the route when the tab's period is not the one held (a period changed while open reads
  // again; an older answer is dropped by its number). Waits for the tab's own answer, which holds the range.
  function resumeSync(r) {
    const rs = stv.resume;
    if (!rs.open || (!r && stv.p.period !== 'all')) return;
    const q = resumeQuery(r, stv.p, '');
    if (q === rs.key) return;
    resumeRead(q);
  }
  // The read: GET /api/stats/resume with the span, kept in stv.resume; a bad span or a failure is said in place with Try again.
  async function resumeRead(q) {
    const rs = stv.resume, seq = ++rs.seq;
    Object.assign(rs, { key: q, q, loading: true, error: '', msg: '', res: null });
    let res;
    try { res = await api('/api/stats/resume' + (q ? '?' + q : '')); }
    catch (e) {
      if (seq !== rs.seq) return;
      rs.loading = false;
      if (e.message === 'signed out') return;
      rs.error = e.detail || e.message || 'no answer';
      if (ui.tab === 'stats' && ui.page === null) render();
      return;
    }
    if (seq !== rs.seq) return;
    Object.assign(rs, { res, loading: false, error: '' });
    if (ui.tab === 'stats' && ui.page === null) render();
  }
  // A tap in the section: Copy, Download or Try again.
  function resumeTap(act) {
    if (act === 'copy') return resumeCopy();
    if (act === 'download') return resumeDownload();
    if (act === 'retry') { stv.resume.key = null; stv.resume.error = ''; stv.resume.res = null; render(); }
  }
  // Copy: exactly the server's text, written to the clipboard first thing in the tap; nothing is sent anywhere.
  function resumeCopy() {
    const rs = stv.resume, f = resumeFields(rs.res);
    let p = null;
    try { p = navigator.clipboard && typeof navigator.clipboard.writeText === 'function' ? navigator.clipboard.writeText(f.text) : null; } catch (_) { p = null; }
    if (!p) { resumeSaid('copyFailed'); return; }
    Promise.resolve(p).then(() => resumeSaid('copied'), () => resumeSaid('copyFailed'));
  }
  // Copy's answer, said without losing the text box's scroll: "Copied." on the button for a moment, set in place; a refusal drawn
  // under the buttons with the box's scroll put back after the draw.
  function resumeSaid(key) {
    const rs = stv.resume, btn = document.getElementById('rs-copy');
    rs.msg = key;
    if (key === 'copied') {
      if (btn) btn.textContent = RESUME_WORD.copied;
      setTimeout(() => { if (rs.msg === 'copied') rs.msg = ''; const b = document.getElementById('rs-copy'); if (b) b.textContent = RESUME_WORD.copy; }, 1500);
      return;
    }
    const pre = document.getElementById('rs-text'), top = pre ? pre.scrollTop : 0;
    render();
    const again = document.getElementById('rs-text');
    if (again && top) again.scrollTop = top;
  }
  // Download: the server's own bytes (format=md for the span held) saved under the server's file name; nothing else is sent.
  async function resumeDownload() {
    const rs = stv.resume;
    if (rs.busy) return;
    const name = resumeFields(rs.res).file, q = new URLSearchParams(rs.q || '');
    q.set('format', 'md');
    rs.busy = true; rs.msg = '';
    let r;
    try { r = await fetch('/api/stats/resume?' + q.toString(), { redirect: 'manual' }); }
    catch (e) { rs.busy = false; rs.error = String((e && e.message) || e); render(); return; }
    noteBuild(r);
    if (expired(r)) { rs.busy = false; signedOut(); return; }
    if (!r.ok) {
      const j = await r.json().catch(() => null);
      rs.busy = false; rs.error = j && typeof j.detail === 'string' ? j.detail : String(r.status); render(); return;
    }
    const blob = await r.blob(), url = URL.createObjectURL(blob), a = document.createElement('a');
    a.href = url; a.download = name; a.style.display = 'none';
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    rs.busy = false; render();
  }
  // The box under the panels: a question about these stats is a chat turn of origin `stats` (the server runs the stats again from the
  // parameters it is sent); paid, so it runs only on the owner's send. Close as the Search box's.
  function statsPlaceHtml() {
    const pl = placeOf('stats', null);
    if (!pl.loaded) loadPlace(pl);
    return `<div class="ptoday pstats">${placeHtml(pl, { decision: false, title: STATS_WORD.ask, hint: STATS_WORD.askHint,
      box: { id: 'stats-ask', key: 'askStats', first: PHONE() ? STATS_WORD.askFirstPhone : STATS_WORD.askFirst, next: STATS_WORD.askNext } })}${pl.messages.length || pl.live ? `<button class="btn small pclose" data-place-close="stats:" ${pl.live ? 'disabled' : ''}>${esc(STATS_WORD.close)}</button>` : ''}</div>`;
  }
  // Whether a panel starts folded: on a phone all but the first two, on a desktop none; a tap is remembered as every fold is.
  function statsFolded(key, i) { return folded('stats:' + key, PHONE() && i >= 2); }
  // A panel's heading tapped: folded or unfolded, and remembered.
  function statsFold(key) { const i = STATS_PANELS.indexOf(key); setFold('stats:' + key, !statsFolded(key, i)); render(); }
  // The Stats tab: the pickers, the request in words, the panels, "How long did these take?" and the box. Read again when drawn with no result
  // or one older than a minute (never while a load is out, never by itself after a failure: Try again).
  function renderStats() {
    if (stv.publish && location.pathname !== '/stats/publish') stv.publish = false;      // stats stage 2: a tab tap or a link left the preview
    if (stv.publish) return publicPreviewHtml(pub.view, PUBLIC_WORD, publicState());
    if ((!stv.res || Date.now() - stv.at > 60000) && !stv.loading && !stv.error) loadStats();
    const w = STATS_WORD, r = stv.res, p = stv.p;
    const days = p.period === 'custom' ? statsSpanDays(p.from, p.to) : r && r.range && r.params && r.params.period === p.period ? statsSpanDays(r.range.from, r.range.to) : null;
    let body;
    if (!r) body = stv.error ? `<div class="empty">${esc(statsFill(w.failed, { why: stv.error }))} <button class="btn small" data-st-retry>${esc(w.retry)}</button></div>` : `<div class="empty">${esc(w.loading)}</div>`;
    else {
      const sp = r.params && r.params.split, later = ['type', 'skill', 'signal'].includes(sp) && !((r.tags_set || {})[sp]) ? statsNotesHtml([w.tagsLater]) : '';      // 1b: a tag split asked before any task has that list
      body = `<p class="stsaid">${esc((r.words && r.words.request) || '')}${stv.error ? ` <span class="hint warn">${esc(statsFill(w.failed, { why: stv.error }))}</span> <button class="btn small" data-st-retry>${esc(w.retry)}</button>` : ''}</p>` + later
        + statsPanelsHtml(r, w, { folded: statsFolded, tables: stv.tables, more: stv.more })
        + statsTimeHtml(stv.list, w, TIME_WORD, { max: PHONE() ? 2 : 3, all: stv.listAll, answered: stv.listAnswered });
    }
    resumeSync(r);
    return `<div class="stats">${statsBarHtml(p, w, days, r && r.tags_set, stv.resume.open)}${body}${resumeHtml(stv.resume, RESUME_WORD)}${statsPlaceHtml()}</div>`;
  }
  // A picker changed: the parameters kept in this browser, and the stats read again (a custom range once both its days are set).
  function statsSet(ch) {
    const r = stv.res && stv.res.range;
    if (ch.period === 'custom' && r && !(stv.p.from && stv.p.to)) Object.assign(ch, { from: r.from, to: r.to });      // Custom range starts at the range drawn
    Object.assign(stv.p, ch);
    try { localStorage.setItem('factotum.stats', JSON.stringify(stv.p)); } catch (_) {}
    stv.error = ''; stv.listAll = false;
    loadStats(); render();
  }
  // The tab's controls (wire() calls it beside wireSearch): the pickers, a panel's fold, a chart's table, an answer, the list's two buttons,
  // a task's link, Try again.
  function wireStats(panel) {
    if (stv.publish || document.getElementById('pub-host')) publicHostSync();      // stats stage 2: the preview's frames, outside #panel
    const sel =(id, f) => { const el = document.getElementById(id); if (el) { el.onchange = () => f(el); el.addEventListener('keydown', e => { if (e.key !== 'Escape') e.stopPropagation(); }); } };
    sel('st-period', el => statsSet({ period: el.value }));
    sel('st-split', el => statsSet({ split: el.value }));
    sel('st-compare', el => statsSet({ compare: !!el.checked }));
    sel('st-from', el => statsSet({ from: el.value }));
    sel('st-to', el => statsSet({ to: el.value }));
    panel.querySelectorAll('[data-stfold]').forEach(b => b.onclick = () => statsFold(b.dataset.stfold));
    panel.querySelectorAll('[data-sttable]').forEach(b => b.onclick = () => { const k = b.dataset.sttable; if (stv.tables.has(k)) stv.tables.delete(k); else stv.tables.add(k); render(); });
    panel.querySelectorAll('[data-stans]').forEach(b => b.onclick = () => statsAnswer(+b.dataset.stans, b.dataset.bucket));
    panel.querySelectorAll('[data-stlist]').forEach(b => b.onclick = () => { if (b.dataset.stlist === 'all') stv.listAll = true; else stv.listAnswered = !stv.listAnswered; render(); });
    panel.querySelectorAll('[data-st-task]').forEach(a => a.onclick = e => { e.preventDefault(); openPage(+a.dataset.stTask); });
    panel.querySelectorAll('[data-st-retry]').forEach(b => b.onclick = () => { stv.error = ''; loadStats(); render(); });
    panel.querySelectorAll('[data-st-resume]').forEach(b => b.onclick = () => resumeToggle());
    panel.querySelectorAll('[data-rs]').forEach(b => b.onclick = () => resumeTap(b.dataset.rs));
    panel.querySelectorAll('[data-stmore]').forEach(d => d.addEventListener('toggle', () => { stv.more = d.open; }));
  }
  // An answer from the list: one batch through the task's time route ({bucket, how: 'later'}), said "Saved" with an Undo that names that
  // batch (the Apply's Undo, lastBatch, is left as it was); a 409 is a task not finished any more. Then the list and the panels read again.
  async function statsAnswer(id, bucket) {
    if (statsAnswer.busy) return;
    statsAnswer.busy = true;
    let res;
    try { res = await api(`/api/tasks/${id}/time`, { method: 'POST', body: JSON.stringify({ bucket, how: 'later' }) }); }
    catch (e) {
      statsAnswer.busy = false;
      if (e.message === 'signed out') return;
      toast(e.status === 409 ? TIME_WORD.gone.replace('{n}', id) : 'Not saved: ' + (e.detail || e.message));
      stv.at = 0; loadStats();
      return;
    }
    statsAnswer.busy = false;
    logData = null;
    const d = detailCache.get(id); if (d) d.stale = true;
    if (res && res.batch_id != null) toast(TIME_WORD.saved, true, { batch: res.batch_id });
    else toast(TIME_WORD.saved);
    stv.at = 0; loadStats();
  }
  // Settings → Stats' Canvas line (pure): which of the states the server reports (GET /api/settings' `stats_canvas`), as a sentence.
  function statsCanvasLine(c, w) {
    if (!c) return '';
    if (c.scheduler === false) return w.canvasNoScheduler;
    if (c.token === false) return w.canvasNoToken;
    if (c.requested) return w.canvasAsked;
    if (c.last && c.last.ok) return statsFill(w.canvasLast, { when: new Date(c.last.at).toLocaleString([], { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' }), line: c.last.line || '' });
    if (c.last) return w.canvasFailed;
    return '';
  }
  // Settings → Stats' Read now: the read asked for (POST /api/stats/canvas/states, the span chosen), then GET /api/settings read every
  // 5 s until the scheduler has taken it (at most two minutes). The route's refusal is said as it is.
  async function statsCanvasRead() {
    let r;
    try { r = await api('/api/stats/canvas/states', { method: 'POST', body: JSON.stringify({ days_back: stv.canvasDays }) }); }
    catch (e) { if (e.message !== 'signed out') toast(e.detail || e.message); return; }
    if (r && r.asked && settings) settings.stats_canvas = Object.assign({}, settings.stats_canvas, { requested: true });
    if (ui.tab === 'settings') render();
    statsCanvasPoll(24);
  }
  // One look at the Canvas read's state, and another in 5 s while it is still asked.
  function statsCanvasPoll(n) {
    if (n <= 0) return;
    setTimeout(async () => {
      let r;
      try { r = await api('/api/settings'); } catch (_) { return; }
      if (!settings || !r) return;
      settings.stats_canvas = r.stats_canvas;
      if (ui.tab === 'settings' && ui.page === null && !typingNow()) render();
      if (r.stats_canvas && r.stats_canvas.requested) statsCanvasPoll(n - 1);
    }, 5000);
  }
  // A click on Settings → Stats' controls (handoffClick hands it on after Hand-off's): Read now. True when it was one.
  function statsSettingsClick(t) {
    if (!t.closest('[data-st-canvas]')) return false;
    statsCanvasRead();
    return true;
  }
  // The span chosen for the Canvas read, kept in this page (a document change listener: the select is no Settings key).
  function statsSettingsChange(e) {
    const t = e && e.target;
    if (t && t.id === 'st-canvas-days') { const n = +t.value; if (STATS_WORD.canvasDays.some(([d]) => d === n)) stv.canvasDays = n; }
  }
  // ---------- stats (stage 1b, Task 6): Settings → Stats' tags section and Check tags ----------
  // A count's sentence with "tasks" said once in the singular for one ("Tag your 1 earlier task").
  function tagsN(tpl, o) { const s = statsFill(tpl, o); return o && Number(o.n) === 1 ? s.replace(/\b1 (\w+ )?tasks\b/, (m, a) => '1 ' + (a || '') + 'task') : s; }
  // An offer's estimate in the server's numbers (`tagging.estimate`: runs, usd [lo, hi], hours), never worked out here.
  function tagsEst(e, w) {
    if (!e || typeof e !== 'object') return '';
    const u = Array.isArray(e.usd) ? e.usd : [], usd = x => (Number(x) || 0).toFixed(2);
    return statsFill(Number(e.runs) === 1 ? w.estOne : w.est, { runs: Number(e.runs) || 0, lo: usd(u[0]), hi: usd(u[1]), hours: e.hours == null ? 0 : e.hours });
  }
  // The section (pure): `v` GET /api/settings' `stats_tags` (nothing without it; a key missing draws nothing), `w` TAG_WORD, `s` tagsState().
  // The no-scheduler and off sentences and the day's rest (the server's own sentence); then either the running request (what is left, that it
  // goes on by itself, Stop) or the offers, each with its estimate before the tap (Suggest skills; Tag your N earlier tasks and each list's
  // re-tag, the two ways as radios, one origin chosen until he picks); suggestion cards (the model's name through esc, Accept opening the box
  // with the name and an empty description); set-aside tasks with Try again; Check tags. A refusal's words stand under the control that met it.
  function tagsSettingsHtml(v, w, s) {
    s = s || {};
    if (s.view && typeof s.view === 'object') v = s.view;
    if (!v || typeof v !== 'object') return '';
    const full = v.full !== false;
    const msgs = s.msg || {}, busy = s.busy || '', can = v.scheduler !== false;
    const msg = k => (msgs[k] && msgs[k].t ? `<p class="hint${msgs[k].warn ? ' warn' : ''}" role="status" data-tg-msg="${esc(k)}">${esc(msgs[k].t)}</p>` : '');
    const listWord = l => (w.lists || {})[l] || String(l || '');
    const btn = (act, label, extra, off) => `<button class="btn small" data-tg="${act}"${extra || ''}${off || busy ? ' disabled' : ''}>${esc(label)}</button>`;
    const ways = (key, o) => {
      const way = (s.way || {})[key] === 'mixed' ? 'mixed' : 'one';
      return `<div class="tgways" role="radiogroup">${[['one', w.oneOrigin, o.one_origin], ['mixed', w.mixed, o.mixed]].map(([k, l, e]) => `<label class="tgway"><input type="radio" name="tgway-${esc(key)}" data-tg-way="${esc(key)}" value="${k}"${way === k ? ' checked' : ''}> <span>${esc(l)}<span class="sub">${esc(tagsEst(e, w))}</span></span></label>`).join('')}<p class="hint">${esc(w.mixedWarn)}</p></div>`;
    };
    const out = [];
    if (!can) out.push(`<p class="hint warn" data-tg-state="no-scheduler">${esc(w.noScheduler)}</p>`);
    if (v.enabled === false) out.push(`<p class="hint" data-tg-state="off">${esc(w.off)}</p>`);
    if (v.rest && typeof v.rest === 'object' && v.rest.line) out.push(`<p class="hint warn" data-tg-state="rest">${esc(v.rest.line)}</p>`);
    const req = v.request && typeof v.request === 'object' ? v.request : null;
    const stopped = !req && v.stopped ? (typeof v.stopped === 'object' ? v.stopped.line : v.stopped) : '';
    if (stopped) out.push(`<p class="hint warn" role="status" data-tg-stopped>${esc(stopped)}</p>`);
    if (req) {
      const left = Number(req.left) || 0, counted = req.left != null;
      const line = req.kind === 'seed' ? w.runningSeed : req.kind === 'retag' ? statsFill(counted ? w.runningRetag : w.runningRetagBare, { list: listWord(req.list).toLowerCase(), left }) : counted ? statsFill(w.running, { left }) : w.runningBare;
      const on = req.kind !== 'seed' && left > 0 ? `<span class="sub">${esc(statsFill(w.goesOn, { runs: Number(req.runs_left) || 0, hours: req.hours_left == null ? 0 : req.hours_left }))}</span>` : '';
      out.push(`<div class="tgoffer tgrun" data-tg-request="${esc(req.kind)}"><p><b>${esc(line)}</b>${on}</p>${btn('stop', w.stop)}${msg('stop')}</div>`);
    }
    if (!full) {
      if (msgs.stop && msgs.stop.t && !req) out.push(msg('stop'));
      const ns = Number(v.suggestions_offered) || 0, na = Number(v.aside_count) || 0;
      if (ns) out.push(`<p class="hint" data-tg-count="suggestions">${esc(statsFill(ns === 1 ? w.suggestionsOne : w.suggestionsN, { n: ns }))}</p>`);
      if (na) out.push(`<p class="hint" data-tg-count="aside">${esc(tagsN(w.asideN, { n: na }))}</p>`);
      out.push(s.readErr ? `<p class="hint warn" role="status" data-tg-read="failed">${esc(statsFill(w.readFailed, { why: s.readErr }))} <button class="btn small" data-tg="reread">${esc(w.tryAgain)}</button></p>`
        : `<p class="hint" data-tg-read="reading">${esc(w.reading)}</p>`);
      return `<div class="tgset" id="tg-set">${out.join('')}</div>`;
    }
    if (s.readErr) out.push(`<p class="hint warn" role="status" data-tg-read="failed">${esc(statsFill(w.readFailed, { why: s.readErr }))} <button class="btn small" data-tg="reread">${esc(w.tryAgain)}</button></p>`);
    if (!req) {
      if (v.seed && Number(v.seed.finished) > 0) {
        const u = Array.isArray(v.seed.usd) ? v.seed.usd : [];
        out.push(`<div class="tgoffer" data-tg-offer="seed"><p>${esc(statsFill(w.seed, { lo: (Number(u[0]) || 0).toFixed(2), hi: (Number(u[1]) || 0).toFixed(2) }))}</p>${btn('seed', w.start, '', !can)}${msg('seed')}</div>`);
      }
      if (v.earlier && Number(v.earlier.tasks) > 0) {
        out.push(`<div class="tgoffer" data-tg-offer="backfill"><p><b>${esc(tagsN(w.backfill, { n: Number(v.earlier.tasks) }))}</b></p>${ways('backfill', v.earlier)}${btn('backfill', w.start, '', !can)}${msg('backfill')}</div>`);
      }
      for (const l of ['type', 'skill', 'signal']) {
        const o = (v.older || {})[l];
        if (!o || !(Number(o.tasks) > 0)) continue;
        const n = Number(o.tasks), said = n === 1 ? statsFill(w.olderOne, { list: listWord(l).toLowerCase() }) : statsFill(w.older, { n, list: listWord(l).toLowerCase() });
        out.push(`<div class="tgoffer" data-tg-offer="retag:${l}"><p>${esc(said)}</p>${ways('retag:' + l, o)}${btn('retag', w.retag, ` data-tg-list="${l}"`, !can)}${msg('retag:' + l)}</div>`);
      }
    }
    if (!req && msgs.stop && msgs.stop.t) out.push(msg('stop'));
    const sugs = Array.isArray(v.suggestions) ? v.suggestions : [];
    if (sugs.length) {
      out.push(`<div class="tgsugs"><p class="lbl">${esc(w.suggestions)}</p>${sugs.map(g => {
        const id = Number(g.id), projects = (Array.isArray(g.projects) ? g.projects : []).map(String);
        const said = statsFill(projects.length ? w.suggested : w.suggestedPlain, { list: listWord(g.list), n: Number(g.tasks) || 0, o: Number(g.origins) || 0, projects: projects.join(', ') });
        const box = s.box === id ? `<div class="tgbox"><label class="tgfld"><span class="holbl">${esc(w.name)}</span><input type="text" id="tg-name" data-tg-text="name" maxlength="60" autocomplete="off" value="${esc(s.name || '')}"></label>`
          + `<label class="tgfld"><span class="holbl">${esc(w.description)}</span><textarea id="tg-desc" data-tg-text="desc" rows="2" maxlength="300">${esc(s.desc || '')}</textarea></label><p class="hint">${esc(w.acceptSay)}</p>`
          + `<p class="tgbtns">${btn('accept-go', w.accept, ` data-tg-id="${id}"`)} ${btn('accept-cancel', w.cancel)}</p>${msg('sug:' + id)}</div>`
          : `<p class="tgbtns">${btn('accept', w.accept, ` data-tg-id="${id}"`)} ${btn('dismiss', w.dismiss, ` data-tg-id="${id}"`)}</p>${msg('sug:' + id)}`;
        return `<div class="tgcard" data-tg-sug="${id}"><p><b class="tgname">${esc(g.name)}</b> <span class="chip">${esc(listWord(g.list))}</span></p><p class="hint">${esc(said)}${g.not_shown ? ' ' + esc(w.notShown) : ''}</p>${box}</div>`;
      }).join('')}</div>`);
    }
    const aside = Array.isArray(v.aside) ? v.aside : [];
    if (aside.length) {
      out.push(`<div class="tgaside"><p class="lbl">${esc(w.aside)}</p>${aside.map(a => { const id = Number(a.task_id); return `<div class="tgrow"><span class="tgtask"><a class="code" href="/t/${id}" data-tg="open" data-tg-id="${id}">Task-${id}</a> ${esc(a.name)}</span>${btn('aside', w.tryAgain, ` data-tg-id="${id}"`)}${msg('aside:' + id)}</div>`; }).join('')}</div>`);
    }
    const ck = v.check && typeof v.check === 'object' ? v.check : null;
    if (s.check) out.push(tagsCheckHtml(s.check, v, w, s));
    else if (ck) {
      const last = ck.last && typeof ck.last === 'object' ? ck.last : null;
      const when = last ? statsDay(last.at, 'long') : '';
      out.push(`<div class="tgoffer" data-tg-offer="check"><p>${btn('check', w.check, '', !(Number(ck.unchecked) > 0))}</p><p class="hint">${esc(w.checkSub)}</p>`
        + (s.done ? `<p class="hint" role="status" data-tg-done>${esc(s.done)}</p>` : '')
        + (last ? `<p class="hint" data-tg-last>${esc(statsFill(w.lastCheck, { when, a: Number(last.type_right) || 0, n: Number(last.type_asked != null ? last.type_asked : last.n) || 0 }))}</p>` : '') + msg('check') + '</div>');
    }
    return out.length ? `<div class="tgset" id="tg-set">${out.join('')}</div>` : '';
  }
  // Check tags (pure): a card per task of the sample (its number, name and project through esc), each list's chips; his own lists shown,
  // never asked; a list never set says so; an asked list has Right and, folded, a picker of the list's entries. The answers live in
  // `c.answers` ({task id: {list: keys}}) until Save posts them once.
  function tagsCheckHtml(c, v, w, s) {
    const names = l => { const o = {}; for (const e of (((v.lists || {})[l] || {}).entries || [])) if (e && e.key != null) o[e.key] = e.name || e.key; return o; };
    const N = { type: names('type'), skill: names('skill'), signal: names('signal') }, busy = (s || {}).busy || '';
    const tasks = Array.isArray(c.tasks) ? c.tasks : [], answers = c.answers || {};
    const judged = Object.values(answers).reduce((n, a) => n + Object.keys(a || {}).length, 0);
    const cards = tasks.map(t => {
      const tid = Number(t.task_id), mine = answers[tid] || {};
      const rows = ['type', 'skill', 'signal'].map(l => {
        const L = (t.lists || {})[l] || {}, keys = Array.isArray(L.keys) ? L.keys.map(String) : [];
        const chip = ks => ks.length ? ks.map(k => `<span class="chip tagchip ${l === 'type' ? 'tagtype' : 'tagsmall'}">${esc(N[l][k] || k)}</span>`).join('') : `<span class="hint">${esc(TAG_WORD.staged.none)}</span>`;
        const head = `<b>${esc(TAG_WORD[l])}</b>`;
        if (L.owner) return `<div class="tagrow" data-tgc-list="${l}"><div class="taghead">${head} <span class="hint">${esc(TAG_WORD.byYou)}</span></div><div class="tagchips">${chip(keys)}</div></div>`;
        if (!L.asked) return `<div class="tagrow" data-tgc-list="${l}"><div class="taghead">${head} <span class="hint">${esc(TAG_WORD.notYet)}</span></div></div>`;
        const ans = Array.isArray(mine[l]) ? mine[l] : null, right = !!ans && tagSame(ans, keys), cur = ans || keys;
        const entries = Object.keys(N[l]);
        const pick = l === 'type'
          ? `<select data-tgc-pick="${tid}|type" aria-label="${esc(TAG_WORD.type)}"><option value=""${cur.length ? '' : ' selected'}>${esc(TAG_WORD.noneFits)}</option>${entries.map(k => `<option value="${esc(k)}"${cur.includes(k) ? ' selected' : ''}>${esc(N.type[k])}</option>`).join('')}</select>`
          : `<div class="tagpick">${entries.map(k => `<label class="tagopt"><input type="checkbox" data-tgc-pick="${tid}|${l}" value="${esc(k)}"${cur.includes(k) ? ' checked' : ''}> ${esc(N[l][k])}</label>`).join('')}</div>`;
        return `<div class="tagrow" data-tgc-list="${l}"><div class="taghead">${head} <button class="schip${right ? ' on' : ''}" data-tg="c-right" data-tg-id="${tid}" data-tg-list="${l}" aria-pressed="${right}">${esc(w.right)}</button></div>`
          + `<div class="tagchips">${chip(ans || keys)}</div><details class="tgfix"${ans && !right ? ' open' : ''}><summary>${esc(w.fix)}</summary>${pick}</details></div>`;
      }).join('');
      return `<div class="tgcc" data-tgc="${tid}"><p class="tt"><span class="code">Task-${tid}</span> ${esc(t.name)}${t.project ? ` <span class="hint">· ${esc(t.project)}</span>` : ''}</p>${rows}</div>`;
    }).join('');
    return `<div class="tgcheck" id="tg-check"><p class="lbl">${esc(w.check)}</p><p class="hint">${esc(w.checkSub)}</p>${cards}`
      + `<p class="tgbtns"><button class="btn" data-tg="c-save"${judged && !busy ? '' : ' disabled'}>${esc(w.save)}</button> <button class="btn small" data-tg="c-close">${esc(w.close)}</button></p>${(s && s.msg && s.msg.check && s.msg.check.t) ? `<p class="hint warn" role="status" data-tg-msg="check">${esc(s.msg.check.t)}</p>` : ''}</div>`;
  }
  // What the section draws besides GET /api/settings' cheap part `v`: the full view (`view`, GET /api/stats/tags), read when the section is
  // drawn with none held or one older than 15 s (never again by itself after a failed read: Try again), the read's state, the page's choices
  // and the accept box's text (from `draft`); while a request runs the view is read again every 30 s (tagsPoll), so a request asked on
  // another device is followed too.
  function tagsState(v) {
    if (v && typeof v === 'object' && !tgs.reading && !tgs.readErr && (!tgs.view || Date.now() - tgs.readAt > 15000)) tagsRead();
    const shown = tgs.view || v;
    if (shown && shown.request && !tgs.poll && typeof setTimeout === 'function') tgs.poll = setTimeout(tagsPoll, 30000);
    return { way: tgs.way, box: tgs.box, name: draft.tagName, desc: draft.tagDesc, msg: tgs.msg, busy: tgs.busy, check: tgs.check, done: tgs.done,
      view: tgs.view, reading: tgs.reading, readErr: tgs.readErr };
  }
  // The full view read (GET /api/stats/tags, `full: true`): held in tgs.view and drawn unless something is typed; a failure is kept as one
  // line with Try again. One read at a time.
  async function tagsRead() {
    if (tgs.reading) return;
    tgs.reading = true;
    let v;
    try { v = await api('/api/stats/tags'); }
    catch (e) {
      tgs.reading = false; tgs.readAt = Date.now();
      if (e.message === 'signed out') return;
      tgs.readErr = e.detail || e.message || 'no answer';
      tagsDrawSoft();
      return;
    }
    tgs.reading = false; tgs.readAt = Date.now(); tgs.readErr = '';
    if (v && typeof v === 'object' && v.full === true) tgs.view = v;
    tagsDrawSoft();
  }
  // Drawn after a read the owner did not tap for: never under something typed (then the poll goes on while a request runs).
  function tagsDrawSoft() {
    if (ui.tab === 'settings' && ui.page === null && !typingNow() && !tagsTyping()) render();
    else if (tgs.view && tgs.view.request && !tgs.poll && typeof setTimeout === 'function') tgs.poll = setTimeout(tagsPoll, 30000);
  }
  // The accept box is open and drawn: a poll does not redraw under it (its text is in `draft`, so a redraw would lose nothing but the caret).
  function tagsTyping() { return tgs.box != null && !!document.getElementById('tg-name'); }
  // Settings drawn again after a tap, when it is in front.
  function tagsDraw() { if (ui.tab === 'settings' && ui.page === null) render(); }
  // While a request runs: GET /api/stats/tags (the same view), drawn unless something is typed; stops when Settings is left or nothing runs.
  function tagsPoll() {
    tgs.poll = 0;
    if (ui.tab !== 'settings' || !settings) return;
    tagsRead();
  }
  // One tap's POST (Content-Type: application/json, through api()): the view the answer carries replaces the one held; a refusal's words
  // (400, 409) are kept for the place `key` and drawn there. One tap at a time.
  async function tagsPost(key, path, body) {
    if (tgs.busy) return null;
    tgs.busy = key; delete tgs.msg[key];
    let r;
    try { r = await api(path, { method: 'POST', body: JSON.stringify(body || {}) }); }
    catch (e) {
      tgs.busy = '';
      if (e.message === 'signed out') return null;
      tgs.msg[key] = { t: e.detail || ('Not done: ' + e.message), warn: true };
      tagsDraw();
      return null;
    }
    tgs.busy = '';
    if (r && typeof r === 'object' && 'stats_tags' in r) {
      if (r.stats_tags && typeof r.stats_tags === 'object' && r.stats_tags.full === true) { tgs.view = r.stats_tags; tgs.readAt = Date.now(); tgs.readErr = ''; }
      else { tgs.readErr = ''; tagsRead(); }      // done, but the view could not be read with it: read it again
    }
    return r;
  }
  // Tags changed under the page (an accept, Check tags' answers): the stats, the Log and the opened tasks read again when next drawn.
  function tagsChanged() { stv.at = 0; logData = null; for (const d of detailCache.values()) if (d) d.stale = true; }
  // The section's taps (a document click listener, registered at load): the offers, Stop, a card's Accept / Dismiss and its box, Try again,
  // a set-aside task's link, Check tags and its Right, Save and Close. True when the tap was one of them.
  function tagsSettingsClick(e) {
    const t = e && e.target, b = t && t.closest ? t.closest('[data-tg]') : null;
    if (!b || b.disabled) return false;
    const act = b.dataset.tg, id = Number(b.dataset.tgId), list = b.dataset.tgList, v = tgs.view || (settings && settings.stats_tags) || {};
    if (act === 'open') { if (e.preventDefault) e.preventDefault(); if (Number.isInteger(id)) openPage(id); return true; }
    if (act === 'reread') { tgs.readErr = ''; tagsRead(); tagsDraw(); return true; }
    if (act === 'seed' || act === 'backfill' || act === 'retag') {
      const key = act === 'retag' ? 'retag:' + list : act, mixed = tgs.way[key] === 'mixed';
      const body = act === 'seed' ? {} : act === 'backfill' ? { mixed } : { list, mixed };
      tagsPost(key, '/api/stats/tags/' + act, body).then(r => { if (r) { tgs.done = ''; delete tgs.msg.stop; } tagsDraw(); });
      return true;
    }
    if (act === 'stop') { tagsPost('stop', '/api/stats/tags/stop', {}).then(r => { if (r && r.line) tgs.msg.stop = { t: String(r.line), warn: false }; tagsDraw(); }); return true; }
    if (act === 'accept') {
      const g = (Array.isArray(v.suggestions) ? v.suggestions : []).find(x => Number(x.id) === id);
      tgs.box = Number.isInteger(id) ? id : null; draft.tagName = g ? String(g.name || '') : ''; draft.tagDesc = ''; delete tgs.msg['sug:' + id];
      tagsDraw();
      return true;
    }
    if (act === 'accept-cancel') { tgs.box = null; draft.tagName = ''; draft.tagDesc = ''; tagsDraw(); return true; }
    if (act === 'accept-go') {
      tagsPost('sug:' + id, `/api/stats/tags/suggestions/${id}/accept`, { name: draft.tagName, description: draft.tagDesc }).then(r => {
        if (r && r.accepted) {
          tgs.box = null; draft.tagName = ''; draft.tagDesc = ''; tagsChanged();
          const a = r.accepted;
          if (a.batch_id != null) toast(tagsN(TAG_WORD.accepted, { n: Number(a.tagged) || 0 }), true, { batch: a.batch_id });
          else toast(tagsN(TAG_WORD.accepted, { n: Number(a.tagged) || 0 }));
        }
        tagsDraw();
      });
      return true;
    }
    if (act === 'dismiss') { tagsPost('sug:' + id, `/api/stats/tags/suggestions/${id}/dismiss`, {}).then(() => tagsDraw()); return true; }
    if (act === 'aside') { tagsPost('aside:' + id, `/api/stats/tags/aside/${id}/clear`, {}).then(() => tagsDraw()); return true; }
    if (act === 'check') { tagsCheckOpen(); return true; }
    if (act === 'c-close') { tgs.check = null; delete tgs.msg.check; tagsDraw(); return true; }
    if (act === 'c-right' && tgs.check) {
      const task = (tgs.check.tasks || []).find(x => Number(x.task_id) === id), L = task && (task.lists || {})[list];
      if (L && L.asked && !L.owner) { tgs.check.answers[id] = Object.assign({}, tgs.check.answers[id], { [list]: (L.keys || []).map(String) }); tagsDraw(); }
      return true;
    }
    if (act === 'c-save' && tgs.check) { tagsCheckSave(); return true; }
    return false;
  }
  // Check tags opened: GET /api/stats/tags/check (the sample, read only); nothing to check is said in place.
  async function tagsCheckOpen() {
    if (tgs.busy) return;
    tgs.busy = 'check'; delete tgs.msg.check; tgs.done = '';
    let r;
    try { r = await api('/api/stats/tags/check'); }
    catch (e) { tgs.busy = ''; if (e.message !== 'signed out') { tgs.msg.check = { t: e.detail || ('Not read: ' + e.message), warn: true }; tagsDraw(); } return; }
    tgs.busy = '';
    const tasks = r && Array.isArray(r.tasks) ? r.tasks : [];
    if (!tasks.length) tgs.msg.check = { t: TAG_WORD.checkNone, warn: false };
    else tgs.check = { tasks, answers: {} };
    tagsDraw();
  }
  // Save these answers: ONE POST of every list he judged ({answers: {task id: {list: keys}}}); the server writes one change History undoes
  // and answers with its counts, said in its numbers; the answers are kept on a refusal.
  async function tagsCheckSave() {
    const c = tgs.check; if (!c) return;
    const answers = {};
    for (const [tid, a] of Object.entries(c.answers || {})) if (a && Object.keys(a).length) answers[tid] = a;
    if (!Object.keys(answers).length) return;
    const r = await tagsPost('check', '/api/stats/tags/check', { answers });
    if (r && r.checked) {
      tgs.check = null; tagsChanged();
      tgs.done = tagsN(TAG_WORD.checkDone, { n: Number(r.checked.checked) || 0 });
      if (r.checked.batch_id != null) toast(tgs.done, true, { batch: r.checked.batch_id });
    }
    tagsDraw();
  }
  // What is typed in the accept box (into `draft`), a way chosen, and a Check tags picker (the list's keys as now chosen, read from its
  // select or its checkboxes): a document input and change listener, registered at load.
  function tagsSettingsInput(e) {
    const t = e && e.target; if (!t || !t.dataset) return;
    if (t.dataset.tgText === 'name') { draft.tagName = t.value; return; }
    if (t.dataset.tgText === 'desc') { draft.tagDesc = t.value; return; }
    if (e.type !== 'change') return;
    if (t.dataset.tgWay != null) { tgs.way[t.dataset.tgWay] = t.value === 'mixed' ? 'mixed' : 'one'; return; }
    if (t.dataset.tgcPick != null && tgs.check) {
      const [ids, list] = String(t.dataset.tgcPick).split('|'), tid = Number(ids);
      if (!['type', 'skill', 'signal'].includes(list) || !Number.isInteger(tid)) return;
      const task = (tgs.check.tasks || []).find(x => Number(x.task_id) === tid), L = task && (task.lists || {})[list];
      if (!L || !L.asked || L.owner) return;
      const keys = t.tagName === 'SELECT' ? (t.value ? [t.value] : []) : [...document.querySelectorAll(`[data-tgc-pick="${ids}|${list}"]`)].filter(x => x.checked).map(x => x.value);
      tgs.check.answers[tid] = Object.assign({}, tgs.check.answers[tid], { [list]: keys });
      tagsDraw();
    }
  }

  // ---------- stats (stage 2, Task 5): the public work record's preview (/stats/publish), Publish, Download and highlights ----------
  // The page builds, filters and decides nothing here: it draws what the server sends and sends a tap. Project names, labels, reasons, drafts,
  // flagged words and the server's sentences are data, drawn through esc. The bundle itself is shown only in sandboxed frames from the server's
  // preview address; nothing of it is put into this page. The lists of projects (named, counted without a name, not counted) are his private view:
  // drawn only inside the preview, never into the address, a title, a toast or the tray.
  // What the preview draws besides the preview itself: the overview, the highlights' listing and the page's own state (the token never: only
  // whether one is held). Read when drawn with none held or one older than a minute (never again by itself after a failed read: Try again).
  function publicState() {
    if ((!pub.view || Date.now() - pub.readAt > 60000) && !pub.reading && !pub.readErr) publicRead();
    const c = pub.confirm;
    return { over: pub.over, hl: pub.hl, reading: pub.reading, readErr: pub.readErr, busy: pub.busy, msg: pub.msg, answer: pub.answer,
      confirm: c ? { how: c.how, words: c.words, ready: !!c.token } : null, tick: pub.tick, aud: pub.aud, flags: pub.flags, texts: draft.hl };
  }
  // The three reads together (GET /api/stats/public/preview, GET /api/stats/public, GET /api/stats/highlights), one at a time; a read asked while
  // one is out runs after it. A failed preview is one line with Try again; a failed overview or listing leaves its part as it was.
  async function publicRead() {
    if (pub.reading) { pub.again = true; return; }
    pub.reading = true; pub.again = false;
    const get = p => api(p).then(r => [r, null], e => [null, e]);
    const [[v, ve], [o], [h]] = await Promise.all([get('/api/stats/public/preview'), get('/api/stats/public'), get('/api/stats/highlights')]);
    pub.reading = false; pub.readAt = Date.now();
    if (ve) { if (ve.message === 'signed out') return; pub.readErr = ve.detail || ve.message || 'no answer'; }
    else { pub.readErr = ''; pub.view = v && typeof v === 'object' ? v : null; }
    if (o && typeof o === 'object') pub.over = o;
    if (h && typeof h === 'object') pub.hl = h;      // the rows come from the listing only: the preview's and the overview's `highlights` are counts
    if (pub.again) { publicRead(); return; }
    publicDrawSoft();
  }
  // Drawn after a read he did not tap for: never while a highlight's sentence has the focus (its text is in draft.hl either way).
  function publicDrawSoft() { if (ui.tab === 'stats' && stv.publish && ui.page === null && !publicTyping()) render(); }
  // A highlight's sentence has the focus.
  function publicTyping() { const a = document.activeElement; return !!(a && /^hl-\d+$/.test(a.id || '')); }
  // Drawn after a tap, wherever it was made (the preview, Settings, an opened task): what is typed lives in `draft`.
  function publicDraw() { render(); }
  // Go to the preview (Settings → Stats' link, the opened task's line): the Stats tab drawn as the preview, its address pushed, read afresh.
  function publicGo() {
    ui.tab = 'stats'; ui.laterOpen = false; ui.card = null; stv.publish = true;
    pub.readErr = ''; pub.readAt = 0; pub.confirm = null; pub.answer = null; pub.msg = {};
    setAddress('/stats/publish');
    if (ui.page !== null) { closeTask(); return; }
    render();
  }
  // Leave the preview for the Stats tab (/stats).
  function publicLeave() { stv.publish = false; setAddress('/stats'); render(); }
  // A refusal's words as the server said them (400, 409: `{detail, why}`), the page branching only on the code `why`: a confirmation used,
  // lapsed or made for numbers that changed (`token`, `lapsed`, `stale`) offers Confirm again; `busy` and the rest are said in place.
  function publicRefusal(e) {
    const b = e && e.body && typeof e.body === 'object' ? e.body : {}, why = typeof b.why === 'string' ? b.why : '';
    return { t: (e && e.detail) || statsFill(PUBLIC_WORD.notDone, { why: (e && e.message) || 'no answer' }), warn: true, why, again: ['stale', 'lapsed', 'token'].includes(why) };
  }
  // One POST (Content-Type: application/json, through api()): [answer, null] or [null, the error].
  function publicCall(path, body) {
    return api(path, { method: 'POST', body: JSON.stringify(body || {}) }).then(r => [r, null], e => [null, e]);
  }
  // The preview's head: back to the Stats tab, and the title.
  function publicHeadHtml(w) { return `<p class="pubback"><a href="/stats" data-pub="back">‹ ${esc(w.back)}</a></p><h2 class="pubtitle">${esc(w.title)}</h2>`; }
  // A build's hash as the server makes it (64 hex): the only thing the page puts into a frame's address.
  function publicSha(s) { return typeof s === 'string' && /^[0-9a-f]{64}$/.test(s); }
  // The preview in #panel (pure): `v` GET /api/stats/public/preview, `w` PUBLIC_WORD, `s` publicState(). Each state has its root #pub-view
  // with data-pub-state: loading, failed, nothing_visible, refused, ok. In the ok state the head and the frames stand in #pub-host above
  // the panel (publicHostSync), so a redraw of the panel never loads the frames again.
  function publicPreviewHtml(v, w, s) {
    s = s || {};
    const hosted = !!(v && typeof v === 'object' && v.state === 'ok' && publicSha(v.sha));
    const shell = (state, body) => `<div class="stats pubview" id="pub-view" data-pub-state="${state}">${hosted ? '' : publicHeadHtml(w)}${publicStaleHtml(s.over, w, s)}${body}</div>`;
    const retry = `<button class="btn small" data-pub="reread">${esc(w.retry)}</button>`;
    if (!v || typeof v !== 'object') return s.readErr ? shell('failed', `<div class="empty">${esc(statsFill(w.failed, { why: s.readErr }))} ${retry}</div>`) : shell('loading', `<div class="empty">${esc(w.loading)}</div>`);
    const err = s.readErr ? `<p class="hint warn" role="status">${esc(statsFill(w.failed, { why: s.readErr }))} ${retry}</p>` : '';
    if (v.state === 'nothing_visible') return shell('nothing_visible', err + `<p class="pubnote" data-pub-nothing>${esc(w.nothing)}</p>` + publicHighlightsHtml(s.hl, w, s));
    if (v.state === 'refused') {
      const rs = (Array.isArray(v.reasons) ? v.reasons : []).map(r => `<li>${esc(r)}</li>`).join('');
      return shell('refused', err + `<p class="pubnote">${esc(w.refused)}</p><ul class="pubreasons">${rs}</ul>` + publicConflictsHtml(v.private, w) + publicHighlightsHtml(s.hl, w, s));
    }
    if (v.state !== 'ok') return shell('loading', err + `<div class="empty">${esc(w.loading)}</div>`);
    return shell('ok', err + (hosted ? '' : `<p class="hint warn" data-pub-noframes>${esc(w.noFrames)}</p>`) + publicListsHtml(v.private, w) + publicNotesHtml(v, w) + publicHighlightsHtml(s.hl, w, s) + publicActsHtml(v, w, s));
  }
  // A refused build's name slots that held a hidden name (pure; the preview's `private.conflicts` [{slot, name}], his own view): under the
  // fixed line, each name through esc with its slot in words. Nothing when there is none.
  function publicConflictsHtml(p, w) {
    const cs = (p && typeof p === 'object' && Array.isArray(p.conflicts) ? p.conflicts : []).filter(c => c && typeof c === 'object' && c.name != null && String(c.name) !== '');
    if (!cs.length) return '';
    const slot = c => Object.prototype.hasOwnProperty.call(w.conflictSlot, c.slot) ? ` <span class="sub">${esc(w.conflictSlot[c.slot])}</span>` : '';
    return `<section class="pubsec pubmine" data-pub-conflicts><p class="hint warn">${esc(w.conflicts)}</p><ul>${cs.map(c => `<li><b>${esc(c.name)}</b>${slot(c)}</li>`).join('')}</ul></section>`;
  }
  // The bundle in three sandboxed frames (no allow- token: an opaque origin, no script) from the server's preview address only: the page at
  // full width on a row of its own, then the page at 390 px and the card at 320 × 260 side by side below it, then the files' sizes. A hash
  // that is not the server's draws no frame.
  function publicFramesHtml(v, w) {
    const sha = v && v.sha;
    if (!publicSha(sha)) return `<p class="hint warn" data-pub-noframes>${esc(w.noFrames)}</p>`;
    const frame = (f, cls, title) => `<iframe sandbox src="/stats/preview/${sha}/${f}" class="${cls}" id="pub-frame-${cls.slice(3)}" title="${esc(title)}" referrerpolicy="no-referrer"></iframe>`;
    const sizes = v.sizes && typeof v.sizes === 'object' ? Object.keys(v.sizes).map(f => statsFill(w.kb, { f, n: Math.max(1, Math.round((Number(v.sizes[f]) || 0) / 1024)) })).join(' · ') : '';
    return `<div class="pubframes"><figure class="pubfig pubwidefig"><figcaption>${esc(w.wide)}</figcaption>${frame('index.html', 'pubwide', w.frameWide)}</figure>`
      + `<div class="pubsmall"><figure class="pubfig pubphonefig"><figcaption>${esc(w.phone)}</figcaption>${frame('index.html', 'pubphone', w.framePhone)}</figure>`
      + `<figure class="pubfig pubcardfig"><figcaption>${esc(w.card)}</figcaption>${frame('card.html', 'pubcard', w.frameCard)}</figure></div></div>`
      + (sizes ? `<p class="hint">${esc(statsFill(w.sizes, { list: sizes }))}</p>` : '');
  }
  // What #pub-host holds (pure): the head and the frames of one build.
  function publicHostHtml(v, w) { return `<div class="pubview pubhosthead" id="pub-hosted">${publicHeadHtml(w)}${publicFramesHtml(v, w)}</div>`; }
  // The frames live outside #panel: render() rebuilds the panel on every draw, a frame drawn again loads again, and each load rebuilds the
  // bundle on the server. One section #pub-host before #panel (made once, as #assist stands outside it) holds the head and the frames of
  // one build: its markup is set only when the hash changes, and it is shown only while the preview is drawn in the ok state; hidden, its
  // frames are kept. wireStats calls this after every draw.
  function publicHostSync() {
    const v = pub.view, sha = v && typeof v === 'object' && v.state === 'ok' && publicSha(v.sha) ? v.sha : '';
    const want = ui.tab === 'stats' && stv.publish && ui.page === null && ui.card === null ? sha : '';
    let host = document.getElementById('pub-host');
    if (!host) {
      const panel = document.getElementById('panel');
      if (!want || !panel || !panel.parentNode) return;
      host = document.createElement('section'); host.id = 'pub-host'; host.className = 'pubhost'; host.hidden = true;
      panel.parentNode.insertBefore(host, panel);
    }
    if (want && host.dataset.sha !== want) { host.innerHTML = publicHostHtml(v, PUBLIC_WORD); host.dataset.sha = want; }
    host.hidden = !want;
    document.body.classList.toggle('pub-on', !!want);
  }
  // His private lists (pure; the preview's `private` key, its internal names): shown by name (with the public label), counted without a name
  // (each with how to keep it out of every figure), not counted.
  function publicListsHtml(p, w) {
    if (!p || typeof p !== 'object') return '';
    const arr = x => Array.isArray(x) ? x : [];
    const named = arr(p.named).map(x => x && typeof x === 'object' ? `<li><b>${esc(x.project)}</b> <span class="sub">${esc(statsFill(w.asLabel, { label: String(x.label == null ? '' : x.label) }))}</span></li>` : `<li><b>${esc(x)}</b></li>`).join('');
    const unnamed = arr(p.unnamed).map(x => `<li><b>${esc(x)}</b> <span class="sub">${esc(w.keepOut)}</span></li>`).join('');
    const none = arr(p.not_counted).map(x => `<li>${esc(x)}</li>`).join('');
    const list = (k, head, items) => `<div class="publist" data-pub-list="${k}"><h4>${esc(head)}</h4>${items ? `<ul>${items}</ul>` : `<p class="hint">${esc(w.noneHere)}</p>`}</div>`;
    return `<section class="pubsec pubmine"><p class="hint">${esc(w.mine)}</p><div class="publists">${list('named', w.named, named)}${list('unnamed', w.unnamed, unnamed)}${list('not_counted', w.notCounted, none)}</div></section>`;
  }
  // What is held back this time and why, each project whose setting changed since the last Publish in one line, and what is new (pure).
  function publicNotesHtml(v, w) {
    const out = [], strs = x => (Array.isArray(x) ? x : []).filter(y => y != null && y !== '').map(String), has = (o, k) => Object.prototype.hasOwnProperty.call(o, k);
    const codes = strs(v.withheld);
    if (v.data_file === false && !codes.includes('data_file')) codes.push('data_file');
    if (codes.length) out.push(`<section class="pubsec" data-pub-withheld><h4>${esc(w.withheldHead)}</h4><ul>${codes.map(c => `<li data-pub-code="${esc(c)}">${esc(has(w.withheld, c) ? w.withheld[c] : statsFill(w.withheldCode, { code: c }))}</li>`).join('')}</ul></section>`);
    const ch = (Array.isArray(v.changed) ? v.changed : []).filter(c => c && typeof c === 'object');
    const said = c => {
      const to = String(c.to || ''), from = String(c.from || ''), k = to === 'detail' ? 'named' : to === 'none' ? 'none' : from === 'detail' ? 'unnamed' : 'counted';
      return statsFill(w.changed[k], { project: String(c.project == null ? '' : c.project) });
    };
    if (ch.length) out.push(`<section class="pubsec" data-pub-changed><h4>${esc(w.changedHead)}</h4><ul>${ch.map(c => `<li>${esc(said(c))}</li>`).join('')}</ul></section>`);
    const n = v.new && typeof v.new === 'object' ? v.new : null;
    if (n) {
      const lines = [], panels = strs(n.panels).map(p => has(w.panels, p) ? w.panels[p] : p);
      if (strs(n.named).length) lines.push(statsFill(w.newNamed, { list: strs(n.named).join(', ') }));
      if (strs(n.tag_names).length) lines.push(statsFill(w.newTags, { list: strs(n.tag_names).join(', ') }));
      if (Number(n.highlights_added) > 0) lines.push(statsFill(w.newAdded, { n: Number(n.highlights_added) }));
      if (Number(n.highlights_withdrawn) > 0) lines.push(statsFill(w.newWithdrawn, { n: Number(n.highlights_withdrawn) }));
      if (panels.length) lines.push(statsFill(w.newPanels, { list: panels.join(', ') }));
      out.push(`<section class="pubsec" data-pub-new><h4>${esc(w.newHead)}</h4>${lines.length ? `<ul>${lines.map(l => `<li>${esc(l)}</li>`).join('')}</ul>` : `<p class="hint">${esc(w.newNone)}</p>`}</section>`);
    }
    return out.join('');
  }
  // The published page gone stale (the overview's `stale` {days, why}): one line and Remind me later (pure); its answer said in place.
  function publicStaleHtml(o, w, s) {
    const st = o && typeof o === 'object' && o.stale && typeof o.stale === 'object' ? o.stale : null, m = s && s.msg && s.msg.later;
    const said = m && m.t ? `<p class="hint${m.warn ? ' warn' : ''}" role="status" data-pub-msg="later">${esc(m.t)}</p>` : '';
    if (!st) return said;
    const why = Object.prototype.hasOwnProperty.call(w.stale, st.why) ? st.why : 'changed', days = Number(st.days);
    const line = why === 'changed' && !(days > 0) ? w.staleBare : statsFill(w.stale[why], { days });
    return `<div class="pubstale" data-pub-stale="${esc(why)}"><p>${esc(line)}</p><button class="btn small" id="pub-later" data-pub="later"${s.busy ? ' disabled' : ''}>${esc(w.later)}</button>${said}</div>`;
  }
  // Publish and Download (pure): the title's and the folder's state, then either the two first taps (#pub-confirm-folder, #pub-confirm-download),
  // or the confirmation in force with the server's words exactly as sent and its one tap (#pub-publish or #pub-download) and Cancel; a refusal
  // (stale, busy) in place; Publish's answer above.
  function publicActsHtml(v, w, s) {
    const f = v.folder && typeof v.folder === 'object' ? v.folder : {}, busy = !!s.busy, msgs = s.msg || {};
    const msg = k => msgs[k] && msgs[k].t ? `<p class="hint${msgs[k].warn ? ' warn' : ''}" role="status" data-pub-msg="${k}">${esc(msgs[k].t)}</p>${msgs[k].again ? `<p><button class="btn small" id="pub-again-${k}" data-pub="confirm" data-pub-how="${k}"${busy || s.reading ? ' disabled' : ''}>${esc(w.confirmAgain)}</button></p>` : ''}` : '';
    const out = [`<section class="pubsec pubacts" id="pub-acts"><h3>${esc(w.actsHead)}</h3>`];
    if (s.answer) out.push(publicAnswerHtml(s.answer, w));
    const noTitle = v.title_set === false;
    if (noTitle) out.push(`<p class="hint warn" data-pub-why="title">${esc(w.noTitle)}</p>`);
    const c = s.confirm;
    if (c) {
      const zip = c.how === 'download', words = Array.isArray(c.words) ? c.words : typeof c.words === 'string' ? c.words.split('\n') : [];
      const go = zip ? `<button class="btn primary" id="pub-download" data-pub="download"${c.ready && !busy ? '' : ' disabled'}>${esc(w.downloadNow)}</button>`
        : `<button class="btn primary" id="pub-publish" data-pub="publish"${c.ready && !busy ? '' : ' disabled'}>${esc(w.publishNow)}</button>`;
      const doing = s.busy === 'publish' ? w.publishing : s.busy === 'download' ? w.zipping : '';
      out.push(`<div class="pubconfirm" id="pub-confirm" data-pub-confirm="${zip ? 'download' : 'folder'}"><h4>${esc(zip ? w.confirmZip : w.confirmFolder)}</h4>`
        + words.filter(x => String(x).trim()).map(x => `<p>${esc(x)}</p>`).join('')
        + `<p class="pubbtns">${go} <button class="btn" id="pub-cancel" data-pub="cancel"${busy ? ' disabled' : ''}>${esc(w.cancel)}</button></p>`
        + (doing ? `<p class="hint" role="status">${esc(doing)}</p>` : '') + msg(zip ? 'download' : 'folder') + '</div>');
    } else {
      if (f.set === false) out.push(`<p class="hint" data-pub-why="folder">${esc(w.noFolder)}</p>`);
      else if (f.problem) out.push(`<p class="hint warn" data-pub-why="folder">${esc(f.problem)}</p>`);
      const offF = busy || noTitle || f.set === false || !!f.problem, offZ = busy || noTitle;
      const label = f.label != null && String(f.label).trim() ? statsFill(w.toFolder, { label: String(f.label) }) : w.toFolderBare;
      out.push(`<p class="pubbtns"><button class="btn primary" id="pub-confirm-folder" data-pub="confirm" data-pub-how="folder"${offF ? ' disabled' : ''}>${esc(label)}</button>`
        + ` <button class="btn" id="pub-confirm-download" data-pub="confirm" data-pub-how="download"${offZ ? ' disabled' : ''}>${esc(w.toZip)}</button></p>`
        + (s.busy === 'confirm' ? `<p class="hint" role="status">${esc(w.confirming)}</p>` : '') + msg('folder') + msg('download'));
    }
    return out.join('') + '</section>';
  }
  // Publish's answer (pure): what changed panel by panel (`panels` {panel: new | same | changed | added | gone}, the same ones left out),
  // the server's sentences (the files written and removed, the next steps, and on the first Publish "Paste this once…"), the files left
  // unchanged, and the snippet (null after the first Publish) in a <pre>; every string through esc.
  function publicAnswerHtml(a, w) {
    const strs = x => (Array.isArray(x) ? x : []).filter(y => typeof y === 'string' && y.trim()), out = [], has = (o, k) => Object.prototype.hasOwnProperty.call(o, k);
    const ps = a.panels && typeof a.panels === 'object' && !Array.isArray(a.panels) ? Object.keys(a.panels).filter(k => a.panels[k] !== 'same' && has(w.panelState, a.panels[k])) : [];
    if (ps.length) out.push(`<ul class="pubpanels">${ps.map(k => `<li data-pub-panel="${esc(k)}">${esc(statsFill(w.panelState[a.panels[k]], { panel: has(w.panels, k) ? w.panels[k] : k }))}</li>`).join('')}</ul>`);
    const words = strs(a.words);
    for (const x of words) out.push(`<p>${esc(x)}</p>`);
    if (!words.length) for (const [k, t] of [['written', w.written], ['removed', w.removed]]) if (strs(a[k]).length) out.push(`<p class="hint" data-pub-files="${k}">${esc(statsFill(t, { list: strs(a[k]).join(', ') }))}</p>`);
    if (strs(a.unchanged).length) out.push(`<p class="hint" data-pub-files="unchanged">${esc(statsFill(w.unchanged, { list: strs(a.unchanged).join(', ') }))}</p>`);
    if (typeof a.snippet === 'string' && a.snippet.trim()) out.push(`<pre class="pubsnippet" id="pub-snippet">${esc(a.snippet)}</pre>`);
    return `<div class="pubanswer" id="pub-answer" role="status">${out.join('')}</div>`;
  }
  // A flag's word is still in the sentence: whole word, any case (the server compares case-folded and decides).
  function publicHas(text, word) {
    const k = String(word).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    return new RegExp('(^|[^\\p{L}\\p{N}_])' + k + '(?=$|[^\\p{L}\\p{N}_])', 'iu').test(String(text || ''));
  }
  // The flags of the CURRENT sentence (pure): each flagged word once (case-folded), only while it is still in the text.
  function publicFlagsNow(text, flags) {
    const seen = new Set();
    return (Array.isArray(flags) ? flags : []).filter(f => f && typeof f === 'object' && typeof f.word === 'string' && f.word.trim()).filter(f => {
      const k = f.word.toLowerCase(); if (seen.has(k)) return false; seen.add(k); return publicHas(text, f.word);
    });
  }
  // Approve may be tapped (pure): a sentence, an audience, and every flag of the current text ticked (the server decides again).
  function publicHlReady(text, flags, ticked, auds) {
    const t = Array.isArray(ticked) ? ticked : [];
    return String(text || '').trim().length > 0 && Array.isArray(auds) && auds.length > 0 && flags.every(f => t.includes(f.word.toLowerCase()));
  }
  // A highlight that waits for his approval, from the listing held: a draft, or one approved for the resume only whose project is now public.
  function publicHlItem(id) {
    const l = pub.hl || {}, find = k => (Array.isArray(l[k]) ? l[k] : []).find(x => x && Number(x.id) === id);
    const d = find('drafts'); if (d) return { it: d, kind: 'draft' };
    const n = find('needs_public'); return n ? { it: n, kind: 'needs' } : null;
  }
  // Its sentence as the server holds it (the model's draft, or the approved text), its flags (the listing's and a 409's) and its audiences.
  function publicHlBase(x) { const t = x.kind === 'needs' ? x.it.text : x.it.draft; return String(t == null ? '' : t); }
  // The listing's flags of a highlight with those a 409 returned for it.
  function publicHlFlags(it, extra) { return [].concat(Array.isArray(it.flags) ? it.flags : [], Array.isArray(extra) ? extra : []); }
  // The audiences a highlight may be approved for: the public page alone for one approved for the resume only, else the draft's own.
  function publicHlAuds(x) { return x.kind === 'needs' ? ['public'] : (Array.isArray(x.it.audiences) ? x.it.audiences : []).filter(a => a === 'public' || a === 'resume'); }
  // The highlights section (pure): `l` the listing, `w` PUBLIC_WORD, `s` publicState(). Off and resting in the server's words; Draft highlights
  // for reached goals with how many wait and, after a tap, how many were queued; each draft and each needing the public page as a card; the
  // queued, the failed (Draft again), the approved (Withdraw per audience) and the withdrawn as rows.
  function publicHighlightsHtml(l, w, s) {
    if (!l || typeof l !== 'object') return '';
    s = s || {};
    const arr = x => (Array.isArray(x) ? x : []).filter(y => y && typeof y === 'object'), busy = !!s.busy, msgs = s.msg || {};
    const msg = k => msgs[k] && msgs[k].t ? `<p class="hint${msgs[k].warn ? ' warn' : ''}" role="status" data-pub-msg="${esc(k)}">${esc(msgs[k].t)}</p>` : '';
    const taskRef = x => { const id = Number(x.task_id); return (Number.isInteger(id) && id > 0 ? `<a class="code" href="/t/${id}" data-pub="task" data-pub-id="${id}">Task-${id}</a> ` : '') + `<span class="pubtask">${esc(x.task)}</span>`; };
    const out = [`<section class="pubsec pubhl" id="pub-hl"><h3>${esc(w.hlHead)}</h3><p class="hint">${esc(w.hlSub)}</p>`];
    if (l.enabled === false) out.push(`<p class="hint" data-pub-hl-state="off">${esc(w.hlOff)}</p>`);
    if (l.resting) out.push(`<p class="hint warn" data-pub-hl-state="rest">${esc(l.resting)}</p>`);
    const rw = Number(l.reached_waiting) || 0;
    out.push(`<div class="pubreached">${rw > 0 ? `<p class="hint" data-pub-reached="${rw}">${esc(rw === 1 ? w.reachedOne : statsFill(w.reachedN, { n: rw }))}</p>` : ''}`
      + `<button class="btn small" id="pub-hl-reached" data-pub="hl-reached"${busy || l.enabled === false ? ' disabled' : ''}>${esc(w.reached)}</button>${msg('reached')}</div>`);
    const cards = arr(l.drafts).map(x => publicHlItemHtml(x, 'draft', w, s)).concat(arr(l.needs_public).map(x => publicHlItemHtml(x, 'needs', w, s))).join('');
    const queued = arr(l.queued).map(x => `<li class="pubhlrow" data-hl-kind="queued">${taskRef(x)} <span class="hint">${esc(w.queued)}</span></li>`).join('');
    const failed = arr(l.failed).map(x => { const tid = Number(x.task_id); return `<li class="pubhlrow" data-hl-kind="failed">${taskRef(x)} <span class="hint">${esc(w.failedDraft)}</span> <button class="btn small" id="hl-again-${Number(x.id)}" data-pub="hl-again" data-pub-task="${tid}"${busy ? ' disabled' : ''}>${esc(w.draftAgain)}</button>${msg('task:' + tid)}</li>`; }).join('');
    if (!cards && !queued && !failed) out.push(`<p class="hint" data-pub-hl-none>${esc(w.hlNone)}</p>`);
    if (cards || queued || failed) out.push(`<h4>${esc(w.drafts)}</h4>${cards}${queued || failed ? `<ul class="pubhlrows">${queued}${failed}</ul>` : ''}`);
    const appr = arr(l.approved).map(x => {
      const id = Number(x.id), on = ['public', 'resume'].filter(a => x[a + '_at']);
      return `<li class="pubhlrow" data-hl-card="${id}" data-hl-kind="approved">${taskRef(x)}<p class="pubhltext">“${esc(x.text)}”</p>`
        + (on.length ? `<p class="hint">${esc(statsFill(w.approvedFor, { list: on.map(a => w.aud[a]).join(', ') }))}</p>` : '')
        + `<p class="pubbtns">${on.map(a => `<button class="btn small" id="hl-withdraw-${a}-${id}" data-pub="hl-withdraw" data-hl-id="${id}" data-hl-aud="${a}"${busy ? ' disabled' : ''}>${esc(w.withdraw[a])}</button>`).join(' ')}</p>${msg('hl:' + id)}</li>`;
    }).join('');
    if (appr) out.push(`<h4>${esc(w.approved)}</h4><ul class="pubhlrows">${appr}</ul>`);
    const gone = arr(l.withdrawn).map(x => `<li class="pubhlrow" data-hl-kind="withdrawn">${taskRef(x)}<p class="pubhltext">“${esc(x.text)}”</p><p class="hint">${esc(w.withdrawn)}</p></li>`).join('');
    if (gone) out.push(`<details class="pubgone"><summary>${esc(w.withdrawnHead)}</summary><ul class="pubhlrows">${gone}</ul></details>`);
    return out.join('') + '</section>';
  }
  // One highlight waiting for him (pure): the task, "needs your approval for the public page", the sentence's box (#hl-<id>, its text in
  // draft.hl), the flags of the current text as checkboxes, the audiences as checkboxes, Approve (disabled until every flag is ticked or edited
  // away), Discard for a draft; a refusal's words under it.
  function publicHlItemHtml(it, kind, w, s) {
    const id = Number(it.id);
    if (!Number.isInteger(id)) return '';
    const x = { it, kind }, texts = s.texts || {}, msgs = s.msg || {}, busy = !!s.busy;
    const text = Object.prototype.hasOwnProperty.call(texts, id) ? String(texts[id]) : publicHlBase(x);
    const flags = publicFlagsNow(text, publicHlFlags(it, (s.flags || {})[id])), ticked = (s.tick || {})[id] || [];
    const auds = publicHlAuds(x), chosen = (s.aud || {})[id] || auds, ready = publicHlReady(text, flags, ticked, chosen) && !busy;
    const tid = Number(it.task_id), ref = (Number.isInteger(tid) && tid > 0 ? `<a class="code" href="/t/${tid}" data-pub="task" data-pub-id="${tid}">Task-${tid}</a> ` : '') + `<span class="pubtask">${esc(it.task)}</span>`;
    const fl = flags.length ? `<div class="pubflags"><p class="hint">${esc(w.flagsHead)}</p>${flags.map(f => `<label class="pubflag" data-hl-flagrow="${id}" data-word="${esc(f.word)}"><input type="checkbox" data-hl-flag="${id}" value="${esc(f.word)}"${ticked.includes(f.word.toLowerCase()) ? ' checked' : ''}> <b>${esc(f.word)}</b>${Object.prototype.hasOwnProperty.call(w.flags, f.code) ? ` <span class="sub">${esc(w.flags[f.code])}</span>` : ''}</label>`).join('')}</div>` : '';
    const au = auds.map(a => `<label class="pubaud"><input type="checkbox" data-hl-aud="${id}" value="${a}"${chosen.includes(a) ? ' checked' : ''}> ${esc(w.aud[a])}</label>`).join('');
    const m = msgs['hl:' + id];
    return `<div class="pubhlcard" data-hl-card="${id}" data-hl-kind="${kind}"><p>${ref} <span class="pubneeds">${esc(auds.includes('public') ? w.needs : w.needsOther)}</span></p>`
      + `<label class="tgfld"><span class="holbl">${esc(w.sentence)}</span><textarea id="hl-${id}" data-hl-text="${id}" rows="2" maxlength="400">${esc(text)}</textarea></label>`
      + fl + `<div class="pubauds"><span class="lbl">${esc(w.audHead)}</span> ${au}</div>`
      + `<p class="pubbtns"><button class="btn primary" id="hl-approve-${id}" data-pub="hl-approve" data-hl-id="${id}"${ready ? '' : ' disabled'}>${esc(w.approve)}</button>`
      + (kind === 'draft' ? ` <button class="btn" id="hl-discard-${id}" data-pub="hl-discard" data-hl-id="${id}"${busy ? ' disabled' : ''}>${esc(w.discard)}</button>` : '') + '</p>'
      + (m && m.t ? `<p class="hint${m.warn ? ' warn' : ''}" role="status" data-pub-msg="hl:${id}">${esc(m.t)}</p>` : '') + '</div>';
  }
  // After typing, a tick or an audience: Approve enabled or not in place; the card drawn again when the flags of the current text changed
  // (the sentence's box is a draft box, so its text, focus and caret come back).
  function publicHlSync(id) {
    const x = publicHlItem(id); if (!x) return;
    const text = draft.hl[id] != null ? String(draft.hl[id]) : publicHlBase(x), flags = publicFlagsNow(text, publicHlFlags(x.it, pub.flags[id]));
    const shown = [...document.querySelectorAll(`[data-hl-flagrow="${id}"]`)].map(el => String(el.dataset.word || '').toLowerCase()).sort().join('\n');
    if (shown !== flags.map(f => f.word.toLowerCase()).sort().join('\n')) { render(); return; }
    const b = document.getElementById('hl-approve-' + id);
    if (b) b.disabled = !!pub.busy || !publicHlReady(text, flags, pub.tick[id] || [], pub.aud[id] || publicHlAuds(x));
  }
  // A highlight changed on the server: the listing its answer carries, the page's edits of it forgotten, the confirmation dropped (the build
  // changed), and the preview read again.
  function publicHlDone(id, r) {
    if (r && r.highlights && typeof r.highlights === 'object') pub.hl = r.highlights;
    delete draft.hl[id]; delete pub.tick[id]; delete pub.aud[id]; delete pub.flags[id];
    pub.confirm = null; pub.answer = null;
    publicRead();
  }
  // Approve: {text, rev, ticked, audiences}; a 409 with flags draws those flags of this text as checkboxes; a stale highlight is read again.
  async function publicHlApprove(id) {
    const x = publicHlItem(id); if (!x || pub.busy) return;
    const text = draft.hl[id] != null ? String(draft.hl[id]) : publicHlBase(x), flags = publicFlagsNow(text, publicHlFlags(x.it, pub.flags[id]));
    const tick = pub.tick[id] || [], auds = pub.aud[id] || publicHlAuds(x);
    pub.busy = 'hl:' + id; delete pub.msg['hl:' + id]; publicDraw();
    const [r, e] = await publicCall(`/api/stats/highlights/${id}/approve`, { text, rev: Number(x.it.rev), ticked: flags.filter(f => tick.includes(f.word.toLowerCase())).map(f => f.word), audiences: auds });
    pub.busy = '';
    if (e) {
      if (e.message === 'signed out') return;
      const fl = e.body && Array.isArray(e.body.flags) ? e.body.flags.filter(f => f && typeof f === 'object' && typeof f.word === 'string') : null;
      if (fl) pub.flags[id] = fl;
      pub.msg['hl:' + id] = publicRefusal(e);
      if (e.status === 409 && !fl && pub.msg['hl:' + id].why !== 'hidden') publicRead();
    } else publicHlDone(id, r);
    publicDraw();
  }
  // Discard ({rev}) and Withdraw for one audience ({audiences: [a], rev}) of a highlight: the listing answers; a refusal under the highlight.
  async function publicHlAct(id, act, aud) {
    if (pub.busy) return;
    const l = pub.hl || {}, it = ['drafts', 'needs_public', 'approved'].map(k => (Array.isArray(l[k]) ? l[k] : []).find(x => x && Number(x.id) === id)).find(Boolean);
    if (!it) return;
    pub.busy = 'hl:' + id; delete pub.msg['hl:' + id]; publicDraw();
    const body = act === 'withdraw' ? { audiences: [aud], rev: Number(it.rev) } : { rev: Number(it.rev) };
    const [r, e] = await publicCall(`/api/stats/highlights/${id}/${act}`, body);
    pub.busy = '';
    if (e) { if (e.message === 'signed out') return; pub.msg['hl:' + id] = publicRefusal(e); if (e.status === 409) publicRead(); }
    else publicHlDone(id, r);
    publicDraw();
  }
  // Draft a highlight for one finished task (the opened task's line, a failed draft's Draft again): {task_id}; the scheduler drafts it.
  async function publicHlDraft(tid) {
    if (!Number.isInteger(tid) || tid <= 0 || pub.busy) return;
    pub.busy = 'task:' + tid; delete pub.msg['task:' + tid]; publicDraw();
    const [r, e] = await publicCall('/api/stats/highlights/draft', { task_id: tid });
    pub.busy = '';
    if (e) { if (e.message !== 'signed out') pub.msg['task:' + tid] = publicRefusal(e); }
    else {
      if (r && r.highlights && typeof r.highlights === 'object') pub.hl = r.highlights;
      pub.msg['task:' + tid] = { t: PUBLIC_WORD.asked, warn: false };
      const d = detailCache.get(tid);
      if (d && d.highlight && typeof d.highlight === 'object') d.highlight = Object.assign({}, d.highlight, { can: false, row: r && r.row ? r.row : d.highlight.row });
    }
    publicDraw();
  }
  // Draft highlights for reached goals: {}; the answer's `queued` said, since one tap can queue many drafts that run over several days.
  async function publicHlReached() {
    if (pub.busy) return;
    pub.busy = 'reached'; delete pub.msg.reached; publicDraw();
    const [r, e] = await publicCall('/api/stats/highlights/reached', {});
    pub.busy = '';
    if (e) { if (e.message !== 'signed out') pub.msg.reached = publicRefusal(e); }
    else {
      if (r && r.highlights && typeof r.highlights === 'object') pub.hl = r.highlights;
      const n = Number(r && r.queued) || 0;
      pub.msg.reached = { t: n === 1 ? PUBLIC_WORD.askedOne : statsFill(PUBLIC_WORD.askedN, { n }), warn: false };
    }
    publicDraw();
  }
  // Confirm (the first tap): {sha, how} for the build drawn; the answer's token is kept in memory only, its words drawn as sent.
  async function publicConfirm(how) {
    const v = pub.view; if (!v || v.state !== 'ok' || pub.busy) return;
    pub.busy = 'confirm'; pub.confirm = null; pub.answer = null; delete pub.msg.folder; delete pub.msg.download; publicDraw();
    const [r, e] = await publicCall('/api/stats/public/confirm', { sha: v.sha, how });
    pub.busy = '';
    if (e) { if (e.message !== 'signed out') publicRefused(how, e); }
    else if (r && typeof r.token === 'string' && r.token) pub.confirm = { how, sha: v.sha, words: r.words, token: r.token };
    else pub.msg[how] = { t: statsFill(PUBLIC_WORD.notDone, { why: 'no confirmation' }), warn: true };
    publicDraw();
  }
  // Publish (the second tap): {token}, the token dropped at its one use; the answer drawn and the preview read again; stale or busy in place.
  async function publicPublish() {
    const c = pub.confirm; if (!c || c.how !== 'folder' || !c.token || pub.busy) return;
    const token = c.token; c.token = ''; pub.busy = 'publish'; delete pub.msg.folder; publicDraw();
    const [r, e] = await publicCall('/api/stats/public/publish', { token });
    pub.busy = ''; pub.confirm = null;
    if (e) { if (e.message !== 'signed out') publicRefused('folder', e); }
    else { pub.answer = r && typeof r === 'object' ? r : {}; publicRead(); }
    publicDraw();
  }
  // Download (the second tap): {token} through fetch, the zip taken as a blob and handed to the browser by a link clicked in code
  // (download="work-record.zip", the server's own file name), its object address revoked; a refusal's words in place.
  async function publicDownload() {
    const c = pub.confirm; if (!c || c.how !== 'download' || !c.token || pub.busy) return;
    const token = c.token; c.token = ''; pub.busy = 'download'; delete pub.msg.download; publicDraw();
    let r;
    try { r = await fetch('/api/stats/public/download', { method: 'POST', headers: { 'Content-Type': 'application/json' }, redirect: 'manual', body: JSON.stringify({ token }) }); }
    catch (e) { pub.busy = ''; pub.confirm = null; pub.msg.download = { t: statsFill(PUBLIC_WORD.notDone, { why: String((e && e.message) || e) }), warn: true }; publicDraw(); return; }
    noteBuild(r);
    if (expired(r)) { pub.busy = ''; pub.confirm = null; signedOut(); return; }
    if (!r.ok) {
      const j = await r.json().catch(() => null);
      pub.busy = ''; pub.confirm = null;
      publicRefused('download', { status: r.status, message: String(r.status), detail: j && typeof j.detail === 'string' ? j.detail : '', body: j });
      publicDraw(); return;
    }
    const blob = await r.blob(), url = URL.createObjectURL(blob), a = document.createElement('a');
    a.href = url; a.download = 'work-record.zip'; a.style.display = 'none';
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    pub.busy = ''; pub.confirm = null;
    pub.msg.download = { t: PUBLIC_WORD.downloaded, warn: false };
    publicRead(); publicDraw();
  }
  // A refusal of Confirm, Publish or Download kept for its place (`folder` or `download`); numbers that changed read the preview again, so
  // Confirm again confirms the build now drawn.
  function publicRefused(key, e) {
    const m = publicRefusal(e);
    pub.msg[key] = m;
    if (m.why === 'stale') publicRead();
  }
  // Remind me later: {}; the reminder put off by the server, said in place; its answer carries the overview ({later, public}), held as read.
  async function publicLater() {
    if (pub.busy) return;
    pub.busy = 'later'; delete pub.msg.later; publicDraw();
    const [r, e] = await publicCall('/api/stats/public/later', {});
    pub.busy = '';
    if (e) { if (e.message !== 'signed out') pub.msg.later = publicRefusal(e); }
    else {
      pub.msg.later = { t: PUBLIC_WORD.laterDone, warn: false };
      if (r && r.public && typeof r.public === 'object') { pub.over = r.public; if (settings) settings.stats_public = r.public; }
    }
    publicDraw();
  }
  // The opened task's line (pure; get_one's `highlight` {can, audiences, row}): its row's state in words; "Draft a highlight" when the server
  // says it can (Draft again over a discarded row); a drafted one links to the preview; a tap's words under it.
  function taskHighlightHtml(d, w, m) {
    const h = d.highlight, id = Number(d.id), row = h.row && typeof h.row === 'object' ? h.row : null, st = row ? String(row.state || '') : '';
    let body = '';
    if (row && Object.prototype.hasOwnProperty.call(w.taskSaid, st)) body += `<p class="hint" data-hl-task-state="${esc(st)}">${esc(w.taskSaid[st])}</p>`;
    if (h.can === true) body += `<p><button class="btn small" id="hl-task-${id}" data-pub="task-draft" data-pub-task="${id}">${esc(row ? w.draftAgain : w.taskDraft)}</button></p>`;
    else if (st === 'draft') body += `<p><a href="/stats/publish" class="linkish" id="hl-task-open-${id}" data-pub="open">${esc(w.taskOpen)}</a></p>`;
    if (m && m.t) body += `<p class="hint${m.warn ? ' warn' : ''}" role="status" data-pub-msg="task:${id}">${esc(m.t)}</p>`;
    return body ? `<section class="dsec dhl" data-hl-task="${id}"><h4>${esc(w.hlHead)}</h4>${body}</section>` : '';
  }
  // The highlights switch's cost clause (pure), from the overview's `highlights` {run_cents: [lo, hi], day_usd} (highlights.run_cents,
  // highlights.day_bound): the page holds no figure of its own, and a clause is left out without its numbers.
  function publicSwitchCost(h, w) {
    const rc = h && Array.isArray(h.run_cents) && h.run_cents.length === 2 && h.run_cents.every(c => Number(c) > 0) ? h.run_cents.map(Number) : null;
    const du = h ? Number(h.day_usd) : NaN, usd = du > 0 ? (du < 1 ? statsFill(w.cents, { n: Math.round(du * 100) }) : '$' + du.toFixed(2)) : '';
    if (rc && usd) return statsFill(w.switchBoth, { lo: rc[0], hi: rc[1], usd });
    if (rc) return statsFill(w.switchRun, { lo: rc[0], hi: rc[1] });
    return usd ? statsFill(w.switchDay, { usd }) : '';
  }
  // Settings → Stats' public work record (pure): the two switches and the number (Settings keys, saved by the page's saver), then what each
  // project shows as GET /api/settings' `stats_public` says it (read only: set in the config file), the title, the folder, the last Publish
  // and the link to the preview.
  function publicSettingsHtml(st, w) {
    const e = (st && st.effective) || {}, o = st && st.stats_public && typeof st.stats_public === 'object' ? st.stats_public : null;
    const sw = (key, label, sub) => `<div class="field"><label for="s-${key}">${esc(label)}<span class="sub">${esc(sub)}</span></label><div><label class="sw"><input type="checkbox" id="s-${key}" data-key="${key}" ${e[key] === true ? 'checked' : ''}><span>On</span></label></div></div>`;
    const num = (key, min, max) => `<div class="field"><label for="s-${key}">${esc(w.staleDays)}<span class="sub">${esc(w.staleDaysSub)}</span></label><div><input type="number" id="s-${key}" data-key="${key}" value="${e[key] == null ? '' : esc(e[key])}" min="${min}" max="${max}" step="1"></div></div>`;
    const vis = v => esc(Object.prototype.hasOwnProperty.call(w.vis, v) ? w.vis[v] : w.vis.none);
    const projs = o && Array.isArray(o.visibility) ? o.visibility.filter(p => p && typeof p === 'object') : [];
    const table = projs.length ? `<div class="scroll"><table class="utable pubvis" id="pub-vis"><thead><tr>${w.visCols.map(c => `<th>${esc(c)}</th>`).join('')}</tr></thead><tbody>${projs.map(p => `<tr><td>${esc(p.project)}</td><td>${vis(p.public)}</td><td>${vis(p.resume)}</td></tr>`).join('')}</tbody></table></div>` : `<p class="hint">${esc(w.visNone)}</p>`;
    const lines = [], cost = publicSwitchCost(o && o.highlights, w);
    if (o) {
      const f = o.folder && typeof o.folder === 'object' ? o.folder : {}, last = o.last && typeof o.last === 'object' ? o.last : null;
      lines.push(o.title_set === false ? w.noTitle : o.title_set === true ? w.titleSet : '');
      if (f.set === false) lines.push(w.noFolder); else if (f.problem) lines.push(String(f.problem));
      if (last && last.at) {
        const d = new Date(last.at), when = isNaN(d) ? String(last.at) : d.toLocaleString([], { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' });
        const how = last.how === 'download' ? w.hows.download : statsFill(w.hows.folder, { label: String(last.label == null ? '' : last.label) });
        lines.push(statsFill(w.lastPub, { when, how }));
      }
      const s = o.stale && typeof o.stale === 'object' ? o.stale : null;
      if (s) lines.push(Object.prototype.hasOwnProperty.call(w.stale, s.why) && !(s.why === 'changed' && !(Number(s.days) > 0)) ? statsFill(w.stale[s.why], { days: Number(s.days) }) : w.staleBare);
    }
    return `<h4 class="setsub">${esc(w.setHead)}</h4>`
      + sw('claude.highlights.enabled', w.switch, statsFill(w.switchSub, { cost })) + sw('stats.publish.remind', w.remind, w.remindSub) + num('stats.publish.stale_days', 7, 365)
      + `<div class="field pubset"><label>${esc(w.visHead)}<span class="sub">${esc(w.visSub)}</span></label><div>${table}`
      + lines.filter(Boolean).map(l => `<p class="hint">${esc(l)}</p>`).join('')
      + `<p><a href="/stats/publish" class="btn small" id="pub-open" data-pub="open">${esc(w.open)}</a></p></div></div>`;
  }
  // The taps of the preview, its highlights, Settings → Stats' link and the opened task's line (a document click listener, registered at load).
  // True when the tap was one of them.
  function publicClick(e) {
    const t = e && e.target, b = t && t.closest ? t.closest('[data-pub]') : null;
    if (!b || b.disabled) return false;
    const act = b.dataset.pub, id = Number(b.dataset.hlId), stop = () => { if (e.preventDefault) e.preventDefault(); };
    if (act === 'open') { stop(); publicGo(); return true; }
    if (act === 'back') { stop(); publicLeave(); return true; }
    if (act === 'task') { stop(); const tid = Number(b.dataset.pubId); if (Number.isInteger(tid)) openPage(tid); return true; }
    if (act === 'reread') { pub.readErr = ''; pub.confirm = null; delete pub.msg.folder; delete pub.msg.download; publicRead(); publicDraw(); return true; }
    if (act === 'confirm') { publicConfirm(b.dataset.pubHow === 'download' ? 'download' : 'folder'); return true; }
    if (act === 'publish') { publicPublish(); return true; }
    if (act === 'download') { publicDownload(); return true; }
    if (act === 'cancel') { pub.confirm = null; publicDraw(); return true; }
    if (act === 'later') { publicLater(); return true; }
    if (act === 'hl-approve' && Number.isInteger(id)) { publicHlApprove(id); return true; }
    if (act === 'hl-discard' && Number.isInteger(id)) { publicHlAct(id, 'discard'); return true; }
    if (act === 'hl-withdraw' && Number.isInteger(id) && ['public', 'resume'].includes(b.dataset.hlAud)) { publicHlAct(id, 'withdraw', b.dataset.hlAud); return true; }
    if (act === 'hl-reached') { publicHlReached(); return true; }
    if (act === 'hl-again' || act === 'task-draft') { publicHlDraft(Number(b.dataset.pubTask)); return true; }
    return false;
  }
  // A highlight's sentence typed (into draft.hl), a flag ticked, an audience chosen (a document input and change listener, registered at load).
  function publicInput(e) {
    const t = e && e.target; if (!t || !t.dataset) return;
    if (t.dataset.hlText != null) { const id = Number(t.dataset.hlText); if (Number.isInteger(id)) { draft.hl[id] = t.value; publicHlSync(id); } return; }
    if (e.type !== 'change') return;
    if (t.dataset.hlFlag != null) {
      const id = Number(t.dataset.hlFlag), k = String(t.value).toLowerCase(), s = new Set(pub.tick[id] || []);
      if (t.checked) s.add(k); else s.delete(k);
      pub.tick[id] = [...s]; publicHlSync(id); return;
    }
    if (t.dataset.hlAud != null) {
      const id = Number(t.dataset.hlAud), x = publicHlItem(id), s = new Set(pub.aud[id] || (x ? publicHlAuds(x) : []));
      if (t.checked) s.add(t.value); else s.delete(t.value);
      pub.aud[id] = [...s].filter(a => a === 'public' || a === 'resume'); publicHlSync(id);
    }
  }

  // ---------- by hand (stage 6): New task ----------
  // One line (design §12.7, frame 6): `n` or New task opens it on a desktop's list tabs; a preview says how the line
  // will be filed and what each word means; Enter makes the task at once (POST /api/add, one batch: Undo drops it).
  // The line is sent as typed (nothing stripped); the Today command box takes `add …` / `new …` / `+ …` too, and
  // only there is the verb stripped (`verb: true`). A key rides with every add: two Enters with nothing typed
  // between them carry the same key, so the server makes one task; an edited line gets a new key. Each box has
  // its own key (`line`, `cmd`, `sheet`, `step:<id>`), so a response lost in one box never makes an add from
  // another box the same task; Duplicate has no box and takes a fresh key every time.
  // The same pattern as the server's (commands.ADD_RE): a bare `add` / `new` / `+` is an add line with no name, so it
  // is refused as one ("a task needs a name") and never sent to /api/commands or to Claude as a sentence.
  const ADD_RE = /^\s*(?:(?:add|new)(?:\s+|$)|\+\s*)/i;
  const BARE_ADD_RE = /^\s*(?:add|new|\+)\s*$/i;
  function newKey() {
    const b = new Uint8Array(12); crypto.getRandomValues(b);
    return Array.from(b, x => (x % 36).toString(36)).join('');
  }
  const addKeys = {};      // box → the key its next add carries
  const addKeyOf = box => addKeys[box] || (addKeys[box] = newKey());
  const renewKey = box => { addKeys[box] = newKey(); };
  const LIST_TABS = ['today', 'timeline', 'projects'];
  function handBarHtml() {
    const phone = PHONE(), findBtn = `<button class="btn small" id="find-open" aria-expanded="${ui.findOpen}">Find any task${phone ? '' : ' <kbd>/</kbd>'}</button>`;
    if (phone) return `<div class="handbar">${findBtn}</div>`;      // a phone has the round button for New task, and no key to press
    return `<div class="handbar"><button class="btn small" id="new-open" aria-expanded="${ui.newOpen}">+ New task <kbd>n</kbd></button>${findBtn}</div>`;
  }
  function newLineHtml() {
    return `<div class="newline"><label class="lbl" for="new-line">New task</label>
      <input id="new-line" autocomplete="off" placeholder="Email the lab the dataset fri #project ~S after 120" value="${esc(draft.newLine)}">
      <div data-add-prev="new">${addPreviewHtml('new')}</div>
      <div class="nlact"><button class="btn primary" id="new-add">Add</button><button class="btn" id="new-add-open">Add and open</button><span class="hint">The task exists the moment you press Enter. Undo removes it.</span></div></div>`;
  }
  // The last preview each box was answered with: {text, res}; drawn only while its box holds exactly that text
  // (never an answer about other words: after Edit first, between a keystroke and its answer, after a failed preview).
  const addPrev = { new: null, cmd: null }, addPrevT = {};
  const addText = slot => slot === 'cmd' ? draft.cmd : draft.newLine;
  function addPreviewHtml(slot) {
    const cur = addText(slot) || '', p = addPrev[slot];
    if (!cur.trim() || (slot === 'cmd' && !ADD_RE.test(cur)) || !p || p.text !== cur || !p.res || !p.res.is_add) return '';
    const r = p.res, parts = r.parts || [], refused = r.refused || [];
    if (!r.name) return `<div class="addprev"><div class="lbl">Not added yet</div>
      <div class="refused">${refused.map(x => `<div>${x.words ? `<span class="code">${esc(x.words)}</span> ` : ''}${esc(x.why)}</div>`).join('')}</div></div>`;
    const chip = x => x.kind === 'waits_on' || x.kind === 'part_of' ? `<span class="lb ${x.kind === 'waits_on' ? 'wait' : 'ok'}">${linkTasks(x.label)}</span>`
      : `<span class="chip${x.kind === 'project' ? ' proj' : x.kind === 'due' || x.kind === 'effort' ? ' mono' : x.kind === 'plan' ? ' plan' : ''}">${esc(x.label)}</span>`;
    return `<div class="addprev"><div class="lbl">Will be added as</div>
      <div class="aprow"><div class="apname"><span class="newtag">new</span> <span class="nm">${esc(r.name)}</span></div><div class="apchips">${parts.map(chip).join('')}</div></div>
      ${parts.length ? `<div class="legend">${parts.map(x => `<span><span class="code">${esc(x.words)}</span> ${esc(x.legend)}</span>`).join('')}</div>` : ''}
      ${refused.length ? `<div class="refused">${refused.map(x => `<div>${x.words ? `<span class="code">${esc(x.words)}</span> ` : ''}${esc(x.why)}</div>`).join('')}</div>` : ''}</div>`;
  }
  // Only the preview's container is redrawn: the box being typed in is left alone.
  function swapAddPrev(slot) {
    const el = document.querySelector(`#panel [data-add-prev="${slot}"]`); if (!el) return;
    el.innerHTML = addPreviewHtml(slot); wireDetail(el);
  }
  // 250 ms after the last keystroke; an answer for text that has changed since is dropped. A preview about other
  // words goes at once (swapAddPrev draws nothing for them), and a failed one leaves none.
  function previewAdd(slot, text) {
    clearTimeout(addPrevT[slot]);
    swapAddPrev(slot);
    if (!text.trim() || (slot === 'cmd' && !ADD_RE.test(text))) return;
    addPrevT[slot] = setTimeout(async () => {
      let res;
      try { res = await api('/api/add/preview?text=' + encodeURIComponent(text) + (slot === 'cmd' ? '&verb=1' : '')); }
      catch (_) { if (text === addText(slot)) { addPrev[slot] = null; swapAddPrev(slot); } return; }
      if (text !== addText(slot)) return;
      addPrev[slot] = { text, res }; swapAddPrev(slot);
    }, 250);
  }
  // Makes the task now. input: {text, verb?} (a line) or {fields}; opts: {box, open, clear, said}: the box it came
  // from (its key; none: a fresh key), and what to do once made. Returns its id, or null when it was not made (the
  // caller's text stays) or another add is still in flight (the call is ignored).
  let adding = false;
  const addedBy = new Map();      // an add's batch → the task it made, so its Undo can let go of that task
  const cardMade = new Map();     // a suggestion card's Create batch → its task: its Undo lets go of the task and reads Review again
  async function addTask(input, opts = {}) {
    if (adding) return null;
    adding = true;
    try {
      let res;
      const key = opts.box ? addKeyOf(opts.box) : newKey();
      try { res = await api('/api/add', { method: 'POST', body: JSON.stringify(Object.assign({}, input, { key })) }); }
      catch (e) {
        if (!(e && e.message === 'signed out')) toast('Not added: ' + (e.detail || (e.network ? 'the server did not answer' : e.message)));
        return null;
      }
      const id = res.task_id;
      if (opts.clear) opts.clear();
      if (opts.box && addKeys[opts.box] === key) renewKey(opts.box);
      lastBatch = res.batch_id;
      if (res.batch_id != null && !res.already) addedBy.set(res.batch_id, id);
      try { await load(); } catch (_) {}      // the task is made either way; the lists catch up on the next load
      // Adding never changes the tab and never focuses or attaches the new task (the next sentence to Claude would
      // carry it); the box being typed in keeps the focus, so a second task can be typed at once. Where the row is
      // drawn in this view it flashes. The toast's Open goes to it; Add and open opens it.
      if (opts.open) openTask(id);
      else { const el = document.querySelector(`#panel .row[data-id="${id}"]`); if (el) { el.classList.remove('flash'); void el.offsetWidth; el.classList.add('flash'); } }
      toast((opts.said ? opts.said(id) : `Added Task-${id}`) + (res.already ? ' (already added)' : '')
        + ((res.refused || []).length ? ' · ' + res.refused.map(r => (r.words ? r.words + ': ' : '') + r.why).join(' · ') : '')
        + ((res.skipped || []).length ? ' · ' + res.skipped[0].why : ''), true, { buttons: [{ text: 'Open', run: () => goTask(id) }] });
      return id;
    } finally { adding = false; }
  }
  function focusNewLine() {
    const el = document.getElementById('new-line'); if (!el) return;
    el.focus({ preventScroll: true }); el.setSelectionRange(el.value.length, el.value.length);
  }
  // `n`, the New task button, Edit first: the line opens on this list tab (Today from any other tab or a task page).
  function openNewLine() {
    ui.newOpen = true;
    if (ui.page !== null || !LIST_TABS.includes(ui.tab)) go(LIST_TABS.includes(ui.tab) ? ui.tab : 'today'); else render();
    focusNewLine();
  }
  function addFromLine(open) {
    const sent = draft.newLine;
    if (!sent.trim()) { focusNewLine(); return; }
    // A line typed further while the add was in flight is kept (it got a new key, so Enter makes it too).
    addTask({ text: sent }, { box: 'line', open, clear: () => { if (draft.newLine === sent) draft.newLine = ''; } }).then(id => { if (id != null && !open) focusNewLine(); });
  }
  // A proposed new task as an add line: name, date (with ! when hard), #project, ~effort, under N, after N.
  const compact = s => String(s || '').replace(/[^A-Za-z0-9]/g, '');      // the server compares projects the same way
  function addLineOf(f) {
    const ln = [String(f.name || '').trim()], links = f.links || [];
    if (f.due) ln.push(String(f.due).slice(0, 10) + (f.hard ? '!' : ''));
    if (f.project && compact(f.project)) ln.push('#' + compact(f.project));
    if (f.effort) ln.push('~' + f.effort);
    const n = kind => { const l = links.find(l => l && l.kind === kind && Number.isInteger(l.other)); return l ? l.other : null; };
    if (n('part_of') != null) ln.push('under ' + n('part_of'));
    if (n('waits_on') != null) ln.push('after ' + n('waits_on'));
    return ln.filter(Boolean).join(' ');
  }
  // Edit first on a proposed new task: its line goes into the New task line, to be changed and added with Enter.
  // On a phone it fills the New task sheet instead (sheetOf).
  function editFirst(mid, i) {
    const p = proposalsOf(mid)[i]; if (!p || p.op !== 'create') return;
    const f = p.fields || {};
    if (PHONE()) {
      draft.newName = String(f.name || '').trim(); renewKey('sheet');
      openSheet(sheetOf(f));
      if ((f.links || []).some(l => l && typeof l.other === 'string')) toast('A link to another new task is left out');
      return;
    }
    draft.newLine = addLineOf(f); renewKey('line');
    openNewLine();
    previewAdd('new', draft.newLine);
    if ((f.links || []).some(l => l && typeof l.other === 'string')) toast('A link to another new task is left out');
  }
  function wireNew(panel) {
    const open = document.getElementById('new-open');
    if (open) open.onclick = () => { if (ui.newOpen) { ui.newOpen = false; render(); } else openNewLine(); };
    const nl = document.getElementById('new-line');
    if (nl) {
      nl.oninput = () => { draft.newLine = nl.value; previewAdd('new', nl.value); };
      nl.addEventListener('keydown', e => {
        if (e.key === 'Escape') { e.preventDefault(); ui.newOpen = false; render(); }      // the text stays in draft
        else if (e.key === 'Enter' && !e.isComposing && e.keyCode !== 229) { e.preventDefault(); addFromLine(false); }
        e.stopPropagation();      // no key typed here acts on the list
      });
    }
    const add = document.getElementById('new-add'); if (add) add.onclick = () => addFromLine(false);
    const addOpen = document.getElementById('new-add-open'); if (addOpen) addOpen.onclick = () => addFromLine(true);
  }
  // A changed line is a new add: a new key (the New task line, the Today box holding an add line, the phone
  // sheet's name, a step's line). The Today box's preview follows what is typed there.
  document.addEventListener('input', e => {
    const id = (e.target && e.target.id) || '';
    const box = id === 'new-line' ? 'line' : id === 'new-name' ? 'sheet' : /^step-line-\d+$/.test(id) ? 'step:' + id.slice(10)
      : id === 'cmd' && ADD_RE.test(e.target.value) ? 'cmd' : null;
    if (box) renewKey(box);
    if (id === 'cmd' && ui.tab !== 'chat') previewAdd('cmd', e.target.value);
  });

  // ---------- by hand (stage 6): New task on a phone ----------
  // A round button at the bottom (when nothing else is there, bottomRule) opens a sheet (frame 11): the name, then
  // taps for the date, project, effort and one link of each kind, since typed shorthand is awkward on a phone
  // keyboard. Add task makes it at once like the desktop line (POST /api/add with {fields}, nothing stripped from
  // the name); Let Claude file it sends the name as a sentence to the Today box's conversation. `ui.sheet` holds the
  // taps, `draft.newName` the name, so a redraw or a Cancel loses nothing typed.
  const SHEET_EFFORTS = ['XS', 'S', 'M', 'L'];
  const sheetDays = () => [['Today', data.today], ['Tomorrow', isoPlus(1)], ['Fri', nextFri()]];
  const freshSheet = () => ({ due: null, hard: false, pick: false, project: '', effort: '', links: [], hit: null, linking: false });
  // A proposed new task's fields as the sheet's taps: a day that is not one of the three shows under Pick a date;
  // a link to a task number becomes a chip (the last of each kind), a link to another new task's ref is left out.
  function sheetOf(f) {
    const due = f.due ? String(f.due).slice(0, 10) : null, links = [];
    for (const l of f.links || []) {
      if (!l || !Number.isInteger(l.other) || !['part_of', 'waits_on'].includes(l.kind)) continue;
      const j = links.findIndex(x => x.kind === l.kind); if (j >= 0) links.splice(j, 1);
      links.push({ kind: l.kind, other: l.other });
    }
    return Object.assign(freshSheet(), { due, hard: !!(f.hard && due), pick: !!due && !sheetDays().some(([, d]) => d === due),
      project: (data.projects || []).includes(f.project) ? f.project : '', effort: f.effort || '', links });
  }
  // A task the link picker found: an open one from the lists, a closed one from the search answers.
  function sheetHitInfo(id) {
    const t = byId(id); if (t) return { id, name: t.name, status: 'open', due: t.due };
    for (const res of (find.done || new Map()).values()) { const r = (res.results || []).find(x => x.id === id); if (r) return r; }
    return { id, name: '', status: 'open' };
  }
  const SHEET_X = '<svg aria-hidden="true" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round"><path d="M6 6l12 12"></path><path d="M18 6L6 18"></path></svg>';
  function sheetHtml() {
    const s = ui.sheet, tog = (attrs, on, label) => `<button type="button" class="stog" ${attrs} aria-pressed="${on}">${label}</button>`;
    const dayOn = s.pick ? null : (sheetDays().find(([, d]) => d === s.due) || [])[0];      // Tomorrow and Fri may be one day: the first lights
    const due = sheetDays().map(([l, d]) => tog(`data-sheet-due="${d}"`, l === dayOn, l)).join('') + tog('data-sheet-pick', s.pick, 'Pick a date');
    const chips = s.links.map(l => `<span class="lchip ${l.kind === 'waits_on' ? 'wait' : 'ok'}">${l.kind === 'waits_on' ? 'waits on' : 'part of'} <span class="code">Task-${l.other}</span><button type="button" data-sheet-unlink="${l.kind}" aria-label="Remove link to Task-${l.other}">${SHEET_X}</button></span>`).join('');
    let linking = '';
    if (s.linking) {
      linking = pickerHtml('sheet', { closed: true, exclude: new Set(s.links.map(l => l.other)), placeholder: 'A task number, or words from its name' });
      if (s.hit !== null) {
        const h = sheetHitInfo(s.hit), closed = h.status !== 'open';
        linking += `<div class="shit"><div class="shname"><span class="code">Task-${h.id}</span> <span class="nm">${esc(h.name)}</span>${statusChip(h)}</div>
          <div class="sbtns"><button type="button" class="stog" data-sheet-link="waits_on" ${closed ? `disabled title="Task-${h.id} is ${esc(h.status)}: nothing can wait on it"` : ''}>waits on it</button><button type="button" class="stog" data-sheet-link="part_of">is a step of it</button></div></div>`;
      }
    }
    return `<span class="handle" aria-hidden="true"></span>
      <div class="shead"><span class="stitle">New task</span><button type="button" class="slink-plain" data-sheet-cancel>Cancel</button></div>
      <label class="sfield">What needs doing<input id="new-name" type="text" autocomplete="off" enterkeyhint="done" value="${esc(draft.newName)}"></label>
      <div class="sfield"><span>Due</span><div class="stogs">${due}</div>${s.pick ? `<input type="date" id="sheet-date" value="${esc(s.due || '')}" aria-label="Due date">` : ''}${s.due || s.pick ? `<div class="stogs softhard" role="group" aria-label="${PLAN_WORD.softDate} or ${PLAN_WORD.hardDeadline.toLowerCase()}">${tog('data-sheet-hard="0"', !s.hard, PLAN_WORD.soft)}${tog('data-sheet-hard="1"', !!s.hard, PLAN_WORD.hard)}</div>` : ''}</div>
      <div class="sgrid"><label class="sfield">Project<select id="sheet-project"><option value="">No project</option>${(data.projects || []).map(p => `<option value="${esc(p)}" ${p === s.project ? 'selected' : ''}>${esc(p)}</option>`).join('')}</select></label>
        <div class="sfield"><span>Effort</span><div class="seffort">${SHEET_EFFORTS.map(v => tog(`data-sheet-effort="${v}"`, s.effort === v, v)).join('')}</div></div></div>
      <div class="sfield"><span>Linked to</span><div class="slinks">${chips}<button type="button" class="stog slink" data-sheet-linking aria-expanded="${s.linking}">Link a task</button></div>${linking}</div>
      <button type="button" class="btn primary sadd" id="sheet-add">Add task</button>
      <div class="sclaude"><button type="button" class="btn" id="sheet-claude">Let Claude file it</button><div class="hint">Type or dictate a whole sentence. Claude names it, files it and links it.</div></div>`;
  }
  // Drawn by render() (and alone by the sheet's own taps), with the focus, caret and scroll inside it kept.
  function renderSheet() {
    const el = document.getElementById('sheet'), back = document.getElementById('sheet-back');
    document.body.classList.toggle('sheet-on', !!ui.sheet);
    el.hidden = back.hidden = !ui.sheet;
    if (!ui.sheet) { el.innerHTML = ''; return; }
    const held = heldDraftBox(el), top = el.scrollTop;
    el.innerHTML = sheetHtml();
    el.scrollTop = top;
    restoreDraftBox(held);
    wireSheet(el);
  }
  function focusSheetBox(id) {
    const el = document.getElementById(id); if (!el) return;
    el.focus({ preventScroll: true }); try { el.setSelectionRange(el.value.length, el.value.length); } catch (_) {}
  }
  // `n` on a phone, the round button, Edit first (with the proposal's taps): on this list tab, Today from any other.
  function openSheet(fill) {
    ui.sheet = fill || ui.sheet || freshSheet();
    if (ui.page !== null || !LIST_TABS.includes(ui.tab)) go(LIST_TABS.includes(ui.tab) ? ui.tab : 'today'); else render();
    focusSheetBox('new-name');
  }
  // New task on this device: the sheet on a phone, the line on a desktop. The `n` key and /new (stage 8) share it.
  function openNew() { if (PHONE()) openSheet(); else openNewLine(); }
  // The taps go; the name stays in draft.newName for the next time the sheet opens.
  function closeSheet() {
    const a = document.activeElement; if (a && a.closest && a.closest('#sheet')) a.blur();      // a removed box would leave kb-open on
    ui.sheet = null; draft.picks.sheet = '';
    render();
  }
  function sheetAdd() {
    const s = ui.sheet; if (!s) return;
    if (!draft.newName.trim()) { toast('Type what needs doing first'); focusSheetBox('new-name'); return; }
    const link = kind => (s.links.find(l => l.kind === kind) || {}).other ?? null;
    addTask({ fields: { name: draft.newName, due: s.due, hard: s.due && s.hard ? 1 : null, project: s.project || null, effort: s.effort || null, after: link('waits_on'), under: link('part_of') } },
      { box: 'sheet', clear: () => { draft.newName = ''; } }).then(id => { if (id != null && ui.sheet) closeSheet(); });
  }
  // The name, as a sentence, to the Today box's conversation: the sheet closes and the tab becomes Today first.
  async function sheetToClaude() {
    const text = draft.newName.trim();
    if (!text) { toast('Type or dictate a sentence first'); focusSheetBox('new-name'); return; }
    if (chat.busy) { toast('Claude is still answering · your text is kept'); return; }
    draft.newName = '';
    closeSheet();
    if (ui.tab !== 'today' || ui.page !== null) go('today');
    const pl = placeOf('today', null);
    if (!pl.loaded) await loadPlace(pl);
    sendTurn(pl, text, null, 'newName', []);      // a sentence typed in the sheet is about nothing on the list
  }
  pickers.sheet = id => { if (ui.sheet) { ui.sheet.hit = id; renderSheet(); } };
  function wireSheet(el) {
    const s = ui.sheet, again = () => renderSheet();
    const nm = el.querySelector('#new-name');
    nm.oninput = () => { draft.newName = nm.value; };
    // On a touch keyboard Enter is its Done key, tapped to put the keyboard away and reach the taps under the name:
    // it only does that. Add task adds. A hardware keyboard's Enter adds, as the desktop line does.
    nm.addEventListener('keydown', e => {
      if (e.key === 'Escape') { e.preventDefault(); closeSheet(); }
      else if (e.key === 'Enter' && !e.isComposing && e.keyCode !== 229) { e.preventDefault(); if (TOUCH()) nm.blur(); else sheetAdd(); }
      e.stopPropagation();      // no key typed here acts on the list
    });
    el.querySelector('[data-sheet-cancel]').onclick = closeSheet;
    el.querySelectorAll('[data-sheet-due]').forEach(b => b.onclick = () => { const d = b.dataset.sheetDue; s.due = b.getAttribute('aria-pressed') === 'true' ? null : d; s.pick = false; again(); });
    el.querySelector('[data-sheet-pick]').onclick = () => {
      s.pick = !s.pick; if (!s.pick) s.due = null;
      again();
      const di = document.getElementById('sheet-date'); if (di) { di.focus({ preventScroll: true }); try { di.showPicker(); } catch (_) {} }
    };
    const di = el.querySelector('#sheet-date'); if (di) di.onchange = () => { s.due = di.value || null; };
    const sp = el.querySelector('#sheet-project'); sp.onchange = () => { s.project = sp.value; };
    el.querySelectorAll('[data-sheet-hard]').forEach(b => b.onclick = () => { s.hard = b.dataset.sheetHard === '1'; again(); });      // Soft / Hard once a day is chosen (the planned day, §5.7)
    el.querySelectorAll('[data-sheet-effort]').forEach(b => b.onclick = () => { const v = b.dataset.sheetEffort; s.effort = s.effort === v ? '' : v; again(); });
    el.querySelectorAll('[data-sheet-unlink]').forEach(b => b.onclick = () => { s.links = s.links.filter(l => l.kind !== b.dataset.sheetUnlink); again(); });
    el.querySelector('[data-sheet-linking]').onclick = () => { s.linking = !s.linking; s.hit = null; draft.picks.sheet = ''; again(); if (s.linking) focusSheetBox('pick-sheet'); };
    el.querySelectorAll('[data-sheet-link]').forEach(b => b.onclick = () => {
      const kind = b.dataset.sheetLink;      // one link of each kind: a second replaces the first
      s.links = s.links.filter(l => l.kind !== kind).concat({ kind, other: s.hit });
      s.hit = null; s.linking = false; again();
    });
    const pk = el.querySelector('#pick-sheet');
    if (pk) {
      pk.oninput = e => { draft.picks.sheet = pk.value; wantSearch(pk.value, false); if (!e.isComposing) again(); };
      pk.addEventListener('keydown', e => {
        if (e.key === 'Enter' && !e.isComposing && e.keyCode !== 229) { e.preventDefault(); const h = pickHits('sheet')[0]; if (h) takePick('sheet', h.id); }
        else if (e.key === 'Escape') { e.preventDefault(); s.linking = false; s.hit = null; draft.picks.sheet = ''; again(); }
        e.stopPropagation();
      });
    }
    el.querySelectorAll('[data-picker="sheet"]').forEach(b => b.onclick = () => takePick('sheet', +b.dataset.hit));
    el.querySelector('#sheet-add').onclick = sheetAdd;
    el.querySelector('#sheet-claude').onclick = sheetToClaude;
  }
  document.getElementById('fab-new').onclick = () => openSheet();
  document.getElementById('sheet-back').onclick = closeSheet;

  // ---------- by hand (stage 6): editing in place ----------
  // The opened task is its editor (design §12.8, frame 7): name, where it stands, due and hard deadline, project,
  // effort, and who it is for or who is awaited. Each field stages under its own key (`<id>:edit-<field>`; the date
  // under 4b's `<id>:due`), so edits sit beside the task's decision and each other and show on the row before Apply
  // (view); a text edit carries the text it started from (textExpect), so a newer text is never written over. Typed
  // text lives in draft.edit until it is staged, on Enter (Ctrl+Enter in the text) or on leaving the field; a value
  // equal to the server's removes its key instead. Staging redraws what is around the fields (editRefresh), never
  // the fields, so the focus moving on to the next field is kept. A closed task stays read-only (whereHtml).
  const EDIT_FIELDS = ['name', 'context', 'why_now', 'project', 'effort', 'hard', 'who'];
  const EFFORTS = ['XS', 'S', 'M', 'L'];
  function editKey(id, f) { return `${id}:edit-${f}`; }
  const isOpenRow = id => { const t = byId(id); return !!(t && t.status === 'open'); };      // the server's word, as on the task page
  const editorsDrawn = new Set();      // a row Timeline lists twice (a section and Recently added) gets one editor; the other copy reads
  // Every staged key that names the task: its decision, `<id>:…`, a link at either end, a verdict on its evidence.
  function keysFor(id) {
    const out = new Set(), sid = String(id);
    for (const [k, s] of staged) {
      const ks = String(k);
      if (ks === sid || ks.startsWith(sid + ':')) out.add(ks);
      else if (ks.startsWith('rel:')) { const p = ks.split(':'); if (p[1] === sid || p[3] === sid) out.add(ks); }
      else if (ks.startsWith('e:') && s && s.task_id === id) out.add(ks);
    }
    return out;
  }
  // The row's "N changes staged", when something besides its decision is staged (N counts them all).
  // How many changes are staged for a task, when a chip does not already name every one of them (the decision, and Pin and
  // Long-term beside it, each have their own chip: chipsHtml).
  function stagedCountHtml(id) {
    const ks = keysFor(id);
    if ([String(id), ...BESIDE.map(sfx => id + sfx)].filter(k => ks.has(k)).length === ks.size) return '';
    return `<span class="chip staged">${ks.size} change${ks.size === 1 ? '' : 's'} staged</span>`;
  }
  // Who: one field and a choice; "is for" writes `counterpart`, "waiting on" writes `waiting_on`.
  const WHO_COL = { for: 'counterpart', waiting: 'waiting_on' };
  const whoKindOf = x => x.waiting_on ? 'waiting' : 'for';
  const edKind = x => ui.edWho[x.id] || whoKindOf(x);
  const edDraft = id => (draft.edit[id] = draft.edit[id] || {});
  const edHas = (id, f) => !!(draft.edit[id] && f in draft.edit[id]);
  function edForget(id, f) { const d = draft.edit[id]; if (!d) return; delete d[f]; if (!Object.keys(d).length) delete draft.edit[id]; }
  // What a field shows: the text typed, else the value with the staged edits laid over (x is view(t)).
  function edValue(x, f) {
    if (edHas(x.id, f)) return draft.edit[x.id][f];
    const v = f === 'who' ? x[WHO_COL[edKind(x)]] : x[f];
    return v == null ? '' : String(v);
  }
  // The server's value of a typed field (who: of the column the choice names).
  function edServer(id, f) {
    const t = byId(id); if (!t) return '';
    const v = f === 'who' ? t[WHO_COL[edKind(view(t))]] : t[f];
    return v == null ? '' : String(v);
  }
  // Something typed in an editor field differs from the server's value (typingNow).
  function edTyped(id) {
    const d = draft.edit[id]; if (!d || !byId(id)) return false;
    return Object.keys(d).some(f => d[f] !== edServer(id, f));
  }
  function editorHtml(x) {
    const id = x.id, kind = edKind(x), due = x.due ? String(x.due).slice(0, 10) : '';
    editorsDrawn.add(id);
    const projects = (data.projects || []).slice(); if (x.project && !projects.includes(x.project)) projects.push(x.project);      // a project the config no longer lists still shows
    const field = (label, inner) => `<label class="edf"><span class="edl">${label}</span>${inner}</label>`;
    return `<section class="editor" data-editor="${id}">
      ${field('Name', `<input id="ed-name-${id}" class="edname" type="text" autocomplete="off" enterkeyhint="done" value="${esc(edValue(x, 'name'))}">`)}
      ${field('Where this stands', `<textarea id="ed-context-${id}" class="grow" rows="4">${esc(edValue(x, 'context'))}</textarea>`)}
      ${field('Why now', `<input id="ed-why-${id}" type="text" autocomplete="off" enterkeyhint="done" maxlength="300" placeholder="One line on why this matters now" value="${esc(edValue(x, 'why_now'))}">`)}
      <div class="row2 rowdue">
        ${field('Due', `<input id="ed-due-${id}" type="date" value="${esc(due)}">`)}
        <label class="edhard"${due ? '' : ' title="Set a due date first"'}><input type="checkbox" id="ed-hard-${id}" ${x.hard && due ? 'checked' : ''} ${due ? '' : 'disabled'}>Hard deadline: something breaks if this is late</label>
        <div class="edf edplan"><label class="edl" for="ed-plan-${id}">${PLAN_WORD.planned}</label><div class="edplanrow"><input id="ed-plan-${id}" type="date" min="${esc(data.today)}" max="${isoPlus(PLAN_AHEAD)}" value="${esc(x.planned || '')}"><span data-ed-plan-slot="${id}">${edPlanClearHtml(id, x.planned)}</span></div></div>
      </div>
      <div class="row2">
        ${field('Project', `<select id="ed-project-${id}"><option value="">No project</option>${projects.map(p => `<option value="${esc(p)}" ${p === x.project ? 'selected' : ''}>${esc(p)}</option>`).join('')}</select>`)}
        <div class="edf"><span class="edl" id="ed-effl-${id}">Effort</span><div class="edeff" role="group" aria-labelledby="ed-effl-${id}">${EFFORTS.map(v => `<button type="button" data-ed-effort="${id}" data-v="${v}" aria-pressed="${x.effort === v}">${v}</button>`).join('')}</div></div>
      </div>
      <div class="edf"><label class="edl" for="ed-who-${id}">Who is this for, or who are you waiting on</label>
        <div class="edwho"><select id="ed-whokind-${id}" aria-label="Is this task for them, or are you waiting on them">${[['for', 'is for'], ['waiting', 'waiting on']].map(([v, l]) => `<option value="${v}" ${v === kind ? 'selected' : ''}>${l}</option>`).join('')}</select><input id="ed-who-${id}" type="text" autocomplete="off" enterkeyhint="done" value="${esc(edValue(x, 'who'))}"></div></div>
      <div data-edstaged="${id}">${edStagedHtml(id)}</div>
    </section>`;
  }
  // The task's own staged line: everything staged that names it, with Discard and Apply for just those.
  function edWordsHtml(id) {
    const ks = keysFor(id), labels = [...staged].filter(([k]) => ks.has(String(k))).map(([, s]) => s.label);
    return `<b>Staged:</b> ${esc(labels.join(', '))}.`;
  }
  function edStagedHtml(id) {
    if (!keysFor(id).size) return '';
    return `<div class="edstaged"><span class="edwords">${edWordsHtml(id)}</span><button class="btn small" data-ed-discard="${id}">Discard</button><button class="btn small primary" data-ed-apply="${id}">Apply</button></div>`;
  }
  // null, '', 0 and false are all "nothing"; true is 1 (hard).
  const edNorm = v => v == null || v === '' || v === 0 || v === false ? null : v === true ? 1 : v;
  // One edit into the tray, or out of it when every value is the server's again; then the page around the fields.
  function stageEdit(id, f, fields, label, extra) {
    const t = byId(id); if (!t) return;
    const key = editKey(id, f);
    if (Object.entries(fields).every(([k, v]) => edNorm(t[k]) === edNorm(v))) { const e = staged.get(key); staged.delete(key); chipLeft(e, false); persistStaged(); }
    else stageExtra(key, id, 'set', fields, label, extra, true);
    editRefresh(id);
  }
  function edName(id, el) {
    if (!edHas(id, 'name')) return;      // nothing typed since it was last staged
    edForget(id, 'name');
    const v = el.value.trim(), t = byId(id);
    if (!v) { el.value = t ? view(t).name : ''; toast('A task needs a name · the name is as it was'); return; }
    if (el.value !== v) el.value = v;
    stageEdit(id, 'name', { name: v }, `name “${cut60(v)}”`, { expect: textExpect(id, { name: v }) });
  }
  function edContext(id, el) {
    if (!edHas(id, 'context')) return;
    edForget(id, 'context');
    const v = el.value.trim();
    if (el.value !== v) { el.value = v; grow(el); }
    stageEdit(id, 'context', { context: v }, 'text rewritten', { expect: textExpect(id, { context: v }) });
  }
  function edWhy(id, el) {
    if (!edHas(id, 'why_now')) return;
    edForget(id, 'why_now');
    const v = el.value.trim();
    if (el.value !== v) el.value = v;
    stageEdit(id, 'why_now', { why_now: v || null }, v ? `why now “${cut60(v)}”` : 'why now cleared');
  }
  // A choice that differs from where the server keeps the name moves the text: the other column is emptied.
  function edWho(id, text, kind) {
    const t = byId(id); if (!t) return;
    edForget(id, 'who'); delete ui.edWho[id];
    const v = String(text || '').trim() || null, waiting = kind === 'waiting';
    const fields = { [WHO_COL[kind]]: v };
    if (kind !== whoKindOf(t)) fields[WHO_COL[waiting ? 'for' : 'waiting']] = null;
    stageEdit(id, 'who', fields, v ? (waiting ? 'waiting on ' + v : 'for ' + v) : (waiting ? 'no longer waiting' : 'for nobody named'));
  }
  // The date through 4b's stageDue; the server's date again takes the key out. No date means no hard deadline.
  // A Soft / Hard choice staged with the date ("<id>:due" carrying `hard`: the due form, the bulk bar) is kept: carried to the new
  // date, or, when the date goes back to the server's, staged the editor's way ("<id>:edit-hard") when it differs from the server's.
  function edDue(id, el) {
    const t = byId(id); if (!t) return;
    const v = el.value || null, server = t.due ? String(t.due).slice(0, 10) : null, key = id + ':due';
    const prev = staged.get(key), was = prev ? (prev.fields || {}).due || null : server;
    if (v === was) return;      // the change and the blur that follows it
    const carried = prev && prev.fields && 'hard' in prev.fields ? prev.fields.hard : undefined;
    if (v === server) {
      staged.delete(key); persistStaged();
      if (v && carried !== undefined) stageEdit(id, 'hard', { hard: carried ? 1 : 0 }, carried ? 'hard deadline' : 'soft date');      // removed again when it is the server's
    } else stageDue(id, v, true, carried);
    if (!v) { staged.delete(editKey(id, 'hard')); persistStaged(); }
    editRefresh(id);
  }
  // The editor's Hard deadline box. When "<id>:due" carries a Soft / Hard choice, the box changes that choice there (taken out of
  // it when it is the server's again), so the box last touched is what Apply writes; otherwise it stages "<id>:edit-hard" as before.
  function edHard(id, on) {
    const t = byId(id); if (!t) return;
    const prev = staged.get(id + ':due');
    if (prev && prev.fields && 'hard' in prev.fields && prev.fields.due) {
      staged.delete(editKey(id, 'hard'));
      stageDue(id, prev.fields.due, true, edNorm(on) === edNorm(t.hard) ? undefined : on);
      editRefresh(id);
      return;
    }
    stageEdit(id, 'hard', { hard: on }, on ? 'hard deadline' : 'soft date');
  }
  // The parts of the page that show the task, redrawn in place: the tray, the Top list, the row's name and chips (or the
  // task page's), the editor's staged line (its buttons kept when it only changes words, so a press on one that set off
  // this redraw still lands), and the fields that follow others (hard needs a date; the effort taps).
  function editRefresh(id) {
    renderTray(); bottomRule(); placePageBar();
    renderRail(); wireRail();
    const t = byId(id); if (!t) return;
    const x = view(t);
    document.querySelectorAll(`#panel .row[data-id="${id}"] > .main .name, #panel .taskpage[data-id="${id}"] > h2`).forEach(el => { el.textContent = x.name; });
    afterPress('meta:' + id, () => {
      const t2 = byId(id); if (!t2) return;
      const x2 = view(t2);
      // Review's card: its name, why-now line and chips stand above the editor, so a line more or less there moves the
      // fields; they change only once the press that left a field has landed (the effort tap after typing was lost).
      document.querySelectorAll(`#panel .review .card[data-id="${id}"] > h2`).forEach(el => { el.textContent = x2.name; });
      document.querySelectorAll(`#panel [data-rvwhy="${id}"]`).forEach(el => { el.textContent = x2.why_now || (x2.score_reasons || []).join(' · '); });
      document.querySelectorAll(`#panel [data-rvsub="${id}"]`).forEach(el => patchHtml(el, reviewSubHtml(x2), () => {}));
      document.querySelectorAll(`#panel .row[data-id="${id}"] > .main > .meta, #panel .taskpage[data-id="${id}"] > .meta`).forEach(el => {
        patchHtml(el, chipsHtml(x2, el.dataset.extra || ''), r => { wireBadges(r); wireDueChips(r); wireFilingChips(r); });
      });
    });
    document.querySelectorAll(`#panel [data-edstaged="${id}"]`).forEach(el => {
      const words = el.querySelector('.edwords');
      if (words && keysFor(id).size) words.innerHTML = edWordsHtml(id);
      else { el.innerHTML = edStagedHtml(id); wireEdStaged(el); }
    });
    const due = !!x.due;
    document.querySelectorAll(`#panel #ed-hard-${id}`).forEach(h => { h.disabled = !due; h.checked = !!(x.hard && due); h.parentElement.title = due ? '' : 'Set a due date first'; });
    document.querySelectorAll(`#panel [data-ed-effort="${id}"]`).forEach(b => b.setAttribute('aria-pressed', String(b.dataset.v === x.effort)));
    // The planned day: Clear plan shows while there is a plan (the server's or a staged one); the box follows it unless it has the focus.
    // Redrawn only when it comes or goes: a button rebuilt under the pointer by the blur of a field loses its press (2026-11-11, `.edwords`).
    document.querySelectorAll(`#panel [data-ed-plan-slot="${id}"]`).forEach(el => { if (!!el.firstElementChild !== !!x.planned) { el.innerHTML = edPlanClearHtml(id, x.planned); wireEdPlan(el); } });
    document.querySelectorAll(`#panel #ed-plan-${id}`).forEach(el => { if (el !== document.activeElement) el.value = x.planned || ''; });
  }
  // A press in progress, from its pointerdown until just after its click: a redraw that would move what is under
  // the pointer waits until then (`afterPress`, one per key, the latest kept). The blur of a typed field stages it
  // in the middle of the press; the "1 change staged" chip that adds slid a desktop row's right-aligned chips away
  // from the pointer, and on a phone it wrapped to a new line and pushed the editor's buttons down, so the click
  // went elsewhere (2026-11-11). A finger's mouse events come after its pointerup, so a touch lasts until its click
  // (or half a second, for a tap that makes none).
  let pressing = false;
  const pressWaiting = new Map();
  function afterPress(key, f) { if (pressing) pressWaiting.set(key, f); else f(); }
  const pressOver = () => setTimeout(() => { pressing = false; const fs = [...pressWaiting.values()]; pressWaiting.clear(); fs.forEach(f => f()); }, 0);
  document.addEventListener('pointerdown', e => { pressing = true; aloudPress(e); }, true);
  document.addEventListener('keydown', e => { if (ui.tab === 'review') aloudPress(e); }, true);      // Review's keys stop the reading too (aloudPress)
  document.addEventListener('keydown', e => { if (ui.tab !== 'review' && aloudMode() === 'assist') aloudKeyElsewhere(e); }, true);      // off Review, a session in Assist mode: the keys that act there do too
  document.addEventListener('pointerup', e => { if (e.pointerType === 'touch') setTimeout(pressOver, 500); else pressOver(); }, true);
  document.addEventListener('pointercancel', pressOver, true);
  document.addEventListener('click', pressOver, true);
  // Redraw a box from new markup in place: a child whose markup did not change stays the same node, the rest
  // is wired (`wire(root)`) before it goes in. Leaving a typed field stages it and calls editRefresh between the
  // mousedown and the click of the press that blurred it; a chip replaced there lost that click (a filing chip's
  // first tap after typing did nothing, 2026-11-11).
  function patchHtml(el, html, wire) {
    const tmp = document.createElement('div'); tmp.innerHTML = html; wire(tmp);
    const sig = n => n.nodeType === 1 ? n.outerHTML : n.nodeType + ':' + n.textContent;
    const old = [...el.childNodes], sigs = old.map(sig);
    let i = 0;
    for (const f of [...tmp.childNodes]) {
      const k = sigs.indexOf(sig(f), i);
      if (k < 0) { el.insertBefore(f, old[i] || null); continue; }
      for (; i < k; i++) old[i].remove();      // gone from the new markup
      i = k + 1;                                // old[k] stays as it is
    }
    for (; i < old.length; i++) old[i].remove();
  }
  function wireEdStaged(root) {
    root.querySelectorAll('[data-ed-discard]').forEach(b => b.onclick = () => { const id = +b.dataset.edDiscard; delete ui.edWho[id]; discardStaged(keysFor(id)); });
    root.querySelectorAll('[data-ed-apply]').forEach(b => b.onclick = () => applyAll(keysFor(+b.dataset.edApply)));
  }
  const enterKey = e => e.key === 'Enter' && !e.isComposing && e.keyCode !== 229;
  function wireEditors(root) {
    root.querySelectorAll('[data-editor]').forEach(ed => {
      const id = +ed.dataset.editor, $ = s => ed.querySelector(`#ed-${s}-${id}`);
      const nm = $('name'), cx = $('context'), why = $('why'), who = $('who'), kind = $('whokind'), due = $('due'), proj = $('project'), hard = $('hard');
      // Text boxes: typed text into draft.edit; staged on Enter (Ctrl+Enter in the text) and on leaving the box. A box
      // redrawn with its typed text fires no `change` on leaving, so `blur` stages too (each is a no-op once staged).
      const box = (el, f, commit, enter) => {
        el.oninput = () => { edDraft(id)[f] = el.value; if (el.tagName === 'TEXTAREA') grow(el); };
        el.addEventListener('keydown', e => { if (e.key === 'Escape') return; if (enter(e)) { e.preventDefault(); commit(); } e.stopPropagation(); });
        el.onchange = el.onblur = commit;
      };
      box(nm, 'name', () => edName(id, nm), enterKey);
      box(cx, 'context', () => edContext(id, cx), e => enterKey(e) && (e.ctrlKey || e.metaKey));
      box(why, 'why_now', () => edWhy(id, why), enterKey);
      box(who, 'who', () => { if (edHas(id, 'who')) edWho(id, who.value, kind.value); }, enterKey);
      kind.onchange = () => { if (who.value.trim()) edWho(id, who.value, kind.value); else ui.edWho[id] = kind.value; };
      due.onchange = due.onblur = () => edDue(id, due);
      due.addEventListener('keydown', e => e.stopPropagation());
      const plan = $('plan');      // the planned day: staged as the date is (edPlan); Clear plan beside it (wireEdPlan)
      if (plan) { plan.onchange = plan.onblur = () => edPlan(id, plan); plan.addEventListener('keydown', e => e.stopPropagation()); }
      wireEdPlan(ed);
      proj.onchange = () => { const v = proj.value || null; stageEdit(id, 'project', { project: v }, v ? 'project ' + v : 'no project'); };
      hard.onchange = () => edHard(id, hard.checked ? 1 : 0);      // the planned day's fix round: a Soft / Hard staged with the date is changed there
      ed.querySelectorAll('[data-ed-effort]').forEach(b => b.onclick = () => stageEdit(id, 'effort', { effort: b.dataset.v }, 'effort ' + b.dataset.v));
      wireEdStaged(ed);
    });
  }

  // ---------- by hand (stage 6): linking and More ----------
  // Under Linked tasks an open task has Link a task (the shared picker, closed tasks included; then this task is a step
  // of it, waits on it, or is the same task) and, when it is not itself a step, Add a step (made at once, already linked,
  // in the goal's project). More, in the actions, has Split into steps (a `split` turn in the task's own conversation),
  // Duplicate (made at once and opened) and Merge into another. Two selected rows offer Link in the bulk bar, and a goal
  // in the Linked view whose text lists steps offers Make them tasks. Every link, removal and merge stages in the tray.
  const STEP_LINE = /^\s*(?:[-*•]|\d+[.)])\s+\S/;
  const listsSteps = text => String(text || '').split('\n').filter(l => STEP_LINE.test(l)).length >= 2;
  function linkByHandHtml(x) {
    const id = x.id, open = ui.linkFor === id;
    let pick = '';
    if (open) {
      pick = pickerHtml('link', { placeholder: 'Link a task: a number, or a few words', closed: true, exclude: new Set([id]) });
      if (ui.linkHit != null) {
        const h = sheetHitInfo(ui.linkHit), closed = h.status !== 'open';
        pick += `<div class="lkhit"><span class="code">Task-${h.id}</span> <span class="nm">${esc(h.name)}</span>${statusChip(h)}</div>
          <div class="lkchoice"><span class="lkthis">This task…</span><button class="btn small" data-link-as="part_of">is a step of it</button><button class="btn small" data-link-as="waits_on" ${closed ? `disabled title="Task-${h.id} is ${esc(h.status)}: nothing can wait on it"` : ''}>waits on it</button><button class="btn small" data-link-as="same_as">is the same task</button></div>`;
      }
    }
    const step = x.rel && x.rel.goal_id != null ? '' : `<div class="stepline"><input id="step-line-${id}" type="text" autocomplete="off" enterkeyhint="done" placeholder="Add a step" aria-label="Add a step to Task-${id}" value="${esc(draft.step[id] || '')}"><button class="btn small primary" data-step-add="${id}">Add step</button></div>
      <p class="hint stephint">The step is created already linked, in the goal's project.</p>`;
    return `<section class="dsec byhand"><div><button class="btn small" data-link-open="${id}" aria-expanded="${open}">Link a task</button></div>${open ? `<div class="linkpick">${pick}</div>` : ''}${step}</section>`;
  }
  // More's line under an opened task's actions; Merge into another opens its picker there.
  function moreHtml(x, always = false) {      // `always`: Review's editor draws the line without a More button
    if (!always && ui.moreFor !== x.id) return '';
    const id = x.id;
    return `<div class="more-row"><button class="btn small" data-more-split="${id}" title="A chat turn: Claude drafts the steps; one Apply creates and links them">Split into steps</button><button class="btn small" data-more-dup="${id}">Duplicate</button><button class="btn small" data-more-merge="${id}" aria-expanded="${ui.mergeFor === id}">Merge into another</button>
      ${ui.mergeFor === id ? pickerHtml('merge', { placeholder: 'Merge into: a number, or a few words', closed: true, exclude: new Set([id]) }) : ''}</div>`;
  }
  // The two selected rows in tick order, or swapped by ⇄.
  function bulkPair() { const [a, b] = [...ui.sel]; return ui.bulkSwap ? [b, a] : [a, b]; }
  function bulkLinkHtml() {
    if (!ui.bulkLink || ui.sel.size !== 2) return '';
    const [a, b] = bulkPair();
    return `<div class="linkline"><span class="code">Task-${a}</span><button class="btn small" data-bulk-link="part_of">is a step of</button><button class="btn small" data-bulk-link="waits_on">waits on</button><button class="btn small" data-bulk-link="same_as">is the same task as</button><span class="code">Task-${b}</span><button class="btn small" data-bulk-swap aria-label="Swap the two tasks" title="Swap the two tasks">⇄</button></div>`;
  }
  // a is this task, b the other: a is a step of b, waits on b, or the two are one task (a closed b is the one kept).
  function stageLinkChoice(a, b, kind, bClosed) {
    let c;
    if (kind === 'same_as') { const keep = bClosed ? b : defaultKeep(a, b); c = { task_id: keep === a ? b : a, op: 'merge', fields: { into: keep } }; }
    else c = { task_id: a, op: 'link', fields: { kind, other: b } };
    stageChange(c, '');
    toast('Link staged · press Apply in the tray');
  }
  pickers.link = id => { ui.linkHit = id; render(); };
  pickers.sglink = id => { ui.sgLinkHit = id; render(); };      // a suggestion card's Link a task (Review)
  pickers.merge = id => {
    const from = ui.mergeFor; if (from == null) return;
    ui.mergeFor = ui.moreFor = null;
    stageChange({ task_id: from, op: 'merge', fields: { into: id } }, '');
    toast(`Merge staged: Task-${from} goes, Task-${id} stays`);
  };
  function addStep(id) {
    const t = byId(id), sent = draft.step[id] || '', name = sent.trim();
    if (!t) return;
    if (!name) { const el = document.getElementById('step-line-' + id); if (el) el.focus(); return; }
    addTask({ fields: { name, project: t.project, under: id } },
      { box: 'step:' + id, clear: () => { if ((draft.step[id] || '') === sent) delete draft.step[id]; }, said: n => 'Added Task-' + n + ' as a step of Task-' + id });
  }
  // A copy of what the server holds (not what is staged), under the same goal; opened in its editor. `/api/add` takes a
  // date, so a timed due is cut to its day (a refused one would take `hard` with it).
  function duplicateTask(id, open = true) {
    const t = byId(id); if (!t) return;
    const due = t.due ? String(t.due).slice(0, 10) : null;
    const f = { name: t.name, project: t.project, effort: t.effort, due, hard: due && t.hard ? 1 : null, context: t.context,
      counterpart: t.counterpart, waiting_on: t.waiting_on, under: t.rel ? t.rel.goal_id : null };
    ui.moreFor = null;
    addTask({ fields: Object.fromEntries(Object.entries(f).filter(([, v]) => v != null && v !== '')) }, { open });
  }
  // The task's conversation, shown in it, with its earlier messages loaded (so a `split` answer lands under them).
  async function taskConversation(id) {
    const pl = placeOf('task', id);
    if (!pl.loaded) await loadPlace(pl);
    ui.askTask = id;
    return pl;
  }
  function wireByHand(panel) {
    panel.querySelectorAll('[data-link-open]').forEach(b => b.onclick = () => {
      const id = +b.dataset.linkOpen, open = ui.linkFor !== id;
      ui.linkFor = open ? id : null; ui.linkHit = null; draft.picks.link = '';
      render();
      const el = open && document.getElementById('pick-link'); if (el) el.focus({ preventScroll: true });
    });
    panel.querySelectorAll('[data-link-as]').forEach(b => b.onclick = () => {
      const id = ui.linkFor, n = ui.linkHit; if (id == null || n == null) return;
      const closed = sheetHitInfo(n).status !== 'open';
      ui.linkFor = ui.linkHit = null;
      stageLinkChoice(id, n, b.dataset.linkAs, closed);
    });
    panel.querySelectorAll('input[id^="step-line-"]').forEach(inp => {
      const id = +inp.id.slice('step-line-'.length);
      inp.oninput = () => { draft.step[id] = inp.value; };
      inp.addEventListener('keydown', e => { if (enterKey(e)) { e.preventDefault(); addStep(id); } e.stopPropagation(); });
    });
    panel.querySelectorAll('[data-step-add]').forEach(b => b.onclick = () => addStep(+b.dataset.stepAdd));
    panel.querySelectorAll('[data-more]').forEach(b => b.onclick = () => { const id = +b.dataset.more; ui.moreFor = ui.moreFor === id ? null : id; ui.mergeFor = null; draft.picks.merge = ''; render(); });
    panel.querySelectorAll('[data-more-split]').forEach(b => b.onclick = async () => {
      const id = +b.dataset.moreSplit; ui.moreFor = null;
      if (b.closest('.review')) {      // on a Review card the answer lands in the card's own conversation
        const pl = placeOf('review', id);
        if (!pl.loaded) await loadPlace(pl);
        sendTurn(pl, '', 'split', 'ask'); return;
      }
      sendTurn(await taskConversation(id), '', 'split', 'askTask');
    });
    panel.querySelectorAll('[data-more-dup]').forEach(b => b.onclick = () => duplicateTask(+b.dataset.moreDup, !b.closest('.review')));      // Review stays on its card
    panel.querySelectorAll('[data-more-merge]').forEach(b => b.onclick = () => {
      const id = +b.dataset.moreMerge; ui.mergeFor = ui.mergeFor === id ? null : id; draft.picks.merge = '';
      render();
      const el = ui.mergeFor != null && document.getElementById('pick-merge'); if (el) el.focus({ preventScroll: true });
    });
    panel.querySelectorAll('[data-bulk-link]').forEach(b => b.onclick = () => {
      const [a, z] = bulkPair();
      ui.sel.clear(); ui.bulkLink = ui.bulkSwap = false;
      stageLinkChoice(a, z, b.dataset.bulkLink, false);
    });
    panel.querySelectorAll('[data-bulk-swap]').forEach(b => b.onclick = () => { ui.bulkSwap = !ui.bulkSwap; render(); });
    // The goal opens (its row on a desktop, its page on a phone) with its conversation, and the turn starts there.
    panel.querySelectorAll('[data-make-steps]').forEach(b => b.onclick = async () => {
      const goal = +b.dataset.makeSteps, pl = await taskConversation(goal);
      openTask(goal);
      sendTurn(pl, 'Make them tasks', 'split', 'askTask');
    });
  }

  // ---------- wiring ----------
  // A text box that grows: Enter sends (Shift+Enter is a new line); on a touch keyboard Enter is a new line and the button sends.
  function typing(el, key, send) {
    el.oninput = () => { draft[key] = el.value; grow(el); };
    el.addEventListener('keydown', e => { if (e.key === 'Escape') return; if (e.key === 'Enter' && !e.shiftKey && !e.isComposing && e.keyCode !== 229 && !TOUCH()) { e.preventDefault(); send(); } e.stopPropagation(); });      // 229: Safari's Enter that commits an IME candidate
  }
  // On a phone Review's decisions are pinned at the bottom (app.css), above the tray when it shows, as the page bar is.
  // On a phone Later is pinned at the bottom while its menu is in the card: the page scrolls so the menu (and Pick a
  // date under it) ends just above the pinned decisions, where the finger is, whether the card was scrolled to its
  // top or its end. Again once a note box's keyboard has gone (kb-open is cleared 300 ms after the blur).
  function revealLaterMenu(again) {
    if (!PHONE()) return;
    const menu = document.querySelector('#panel .review .card .later-menu.on'); if (!menu) return;
    const last = document.querySelector('#panel .review .card .datepick') || menu;
    const big = document.querySelector('#panel .review .card .rvbar');
    const b = big && big.getClientRects().length ? big.getBoundingClientRect() : null;
    const limit = (b && b.height ? b.top : innerHeight) - 8;
    const head = document.querySelector('header.bar'), top = head && getComputedStyle(head).position !== 'static' ? head.getBoundingClientRect().bottom + 8 : 8;
    // the menu's end on the bar's edge, unless that would push its start under the top bar
    window.scrollBy(0, Math.min(last.getBoundingClientRect().bottom - limit, menu.getBoundingClientRect().top - top));
    if (!again && document.body.classList.contains('kb-open')) setTimeout(() => revealLaterMenu(true), 350);
  }
  function placeReviewBar() {
    const big = document.querySelector('#panel .review .card .rvbar');      // the moves and the decisions, one fixed element
    document.body.classList.toggle('rvbar-on', !!big && PHONE());
    if (!big) return;
    const trayEl = document.getElementById('tray');
    big.style.bottom = PHONE() && trayEl.classList.contains('on') ? trayEl.offsetHeight + 'px' : '';
    // A toast stands above the bar, never over a decision it would take the tap of.
    if (PHONE() && big.getClientRects().length) document.documentElement.style.setProperty('--rvbar', Math.max(0, Math.round(innerHeight - big.getBoundingClientRect().top)) + 'px');
  }
  // A due chip's click cycles the date: tomorrow, Friday, in a week, none (the panel's, and a row's chips redrawn in place).
  function wireDueChips(root) {
    root.querySelectorAll('[data-due]').forEach(c => c.addEventListener('click', () => {
      const id = +c.dataset.due; if (!byId(id)) return;      // a closed task's page: its date is not for changing
      const x = view(byId(id));
      const order = [isoPlus(1), nextFri(), isoPlus(7), null];
      const i = order.indexOf(x.due ? x.due.slice(0, 10) : null);
      act(id, 'due', order[(i + 1) % order.length]);
    }));
  }
  function wire() {
    const panel = document.getElementById('panel');
    panel.querySelectorAll('.row').forEach(r => {
      const id = +r.dataset.id;
      // A plain tap selects (phones have no shift); the checkbox is the same selection. Keyboard
      // focus follows the last tap so j/k keep working.
      const toggleSel = () => { ui.sel.has(id) ? ui.sel.delete(id) : ui.sel.add(id); ui.focus = id; ui.focusAt = [...panel.querySelectorAll('.row')].indexOf(r); render(); };
      // Two taps on the same row within 400 ms are a double-click: the first tap's selection flip
      // is undone and the details open. Tracked by hand because render() replaces the DOM node
      // between the two clicks, so the browser's dblclick event would not fire.
      // On a phone a tap opens the task page and only the tick box selects.
      r.querySelector('.main').addEventListener('click', e => {
        if (e.target.closest('input, button, a, .chip.due')) return;
        if (PHONE()) { openTask(id); return; }
        const now = Date.now();
        if (lastTap.id === id && now - lastTap.at < 400) { lastTap = { id: null, at: 0 }; ui.sel.has(id) ? ui.sel.delete(id) : ui.sel.add(id); ui.open.has(id) ? ui.open.delete(id) : ui.open.add(id); render(); if (ui.open.has(id)) taskOpened(id); return; }
        lastTap = { id, at: now }; toggleSel();
      });
      r.querySelector('input[type=checkbox]').addEventListener('change', toggleSel);
      r.querySelector('[data-chev]').addEventListener('click', () => { if (PHONE()) { openTask(id); return; } ui.open.has(id) ? ui.open.delete(id) : ui.open.add(id); render(); if (ui.open.has(id)) taskOpened(id); });
      r.querySelector('.main').setAttribute('draggable', 'true');
      r.querySelector('.main').addEventListener('dragstart', e => e.dataTransfer.setData('text/plain', String(id)));
    });
    const pb = document.getElementById('page-back'); if (pb) pb.onclick = () => history.back();
    panel.querySelectorAll('[data-page]').forEach(b => b.onclick = () => {
      const k = b.dataset.page;
      if (k === 'done') { ui.pageLater = false; act(ui.page, 'done'); }
      else if (k === 'later') { ui.pageLater = !ui.pageLater; render(); }
      else if (k === 'more') { ui.pageMore = !ui.pageMore; render(); }
    });
    panel.querySelectorAll('[data-page-later]').forEach(b => b.onclick = () => pageLater(b.dataset.pageLater));
    placePageBar();
    wireBadges(panel);
    wireFilingChips(panel);
    wireCards(panel);
    panel.querySelectorAll('[data-act]').forEach(b => b.addEventListener('click', () => act(+b.dataset.id, b.dataset.act)));
    panel.querySelectorAll('[data-start]').forEach(b => b.addEventListener('click', () => startMark(+b.dataset.start)));      // stats (stage 1a): Working on it, never a data-act
    wireDueChips(panel);
    panel.querySelectorAll('[data-bulk]').forEach(b => b.addEventListener('click', () => {
      const k = b.dataset.bulk; if (k === 'clear') { ui.sel.clear(); render(); return; }
      if (k === 'link') { ui.bulkLink = !ui.bulkLink; ui.bulkSwap = false; render(); return; }      // opens the Link line (stage 6)
      const d = k === 'setdue' ? (document.getElementById('bulk-date') || {}).value : null;
      if (k === 'setdue' && !d) { toast('Pick a date'); return; }
      [...ui.sel].forEach(id => act(id, k, d)); ui.sel.clear(); render();
    }));
    const bm = document.getElementById('bulk-more'); if (bm) bm.onclick = () => { ui.bulkMore = !ui.bulkMore; render(); };
    if (!ui.sel.size) ui.bulkMore = false;      // the next selection starts with the short bar on one line
    if (ui.sel.size !== 2) ui.bulkLink = ui.bulkSwap = false;      // Link is for exactly two rows
    const bulk = document.getElementById('bulk');
    if (bulk) {
      bulk.classList.toggle('on', ui.sel.size > 0); const n = document.getElementById('bulk-n'); if (n) n.textContent = ui.sel.size;
      // On a phone the tray slides away while rows are selected (app.css), so the bar sits at the bottom edge.
      const trayEl = document.getElementById('tray'); bulk.style.bottom = !PHONE() && trayEl.classList.contains('on') ? (trayEl.offsetHeight + 8) + 'px' : '';
    }
    document.body.classList.toggle('bulk-on', ui.sel.size > 0 && !!bulk);      // Chat has no bulk bar: what is selected there is what a prompt carries
    panel.querySelectorAll('[data-proj]').forEach(b => b.addEventListener('click', () => { const k = 'projects:' + b.dataset.proj; setFold(k, !folded(k, true)); render(); }));
    panel.querySelectorAll('[data-fold]').forEach(b => b.addEventListener('click', () => { setFold(b.dataset.fold, !folded(b.dataset.fold)); render(); }));
    wireSummary();
    // Review (spoken Review 2a, design 6.11): every decision, answer and move is one option id, [data-opt], and reviewRun is
    // the one dispatcher; nothing on Review is a closure here any more.
    // A decision tapped just after a new item came in front is dropped: the bar stays put but its buttons change (four on a
    // task, two on a card), so a second quick tap would land on a control that was not there when it began.
    panel.querySelectorAll('[data-opt]').forEach(b => b.onclick = () => { if (rvSettles(b.dataset.opt, !!b.closest('.review .card')) && Date.now() - rp.drawnAt < RV_SETTLE_MS) return; reviewRun(b.dataset.opt); });
    panel.querySelectorAll('[data-ftask]').forEach(b => b.onclick = () => followTaskToggle(b.dataset.ftask));      // a follow-up's task shown in its card (2026-11-27)
    panel.querySelectorAll('[data-fkinds]').forEach(b => b.onclick = () => followKindsToggle(b.dataset.fkinds));      // a tag question's kinds shown (task stats 1t)
    panel.querySelectorAll('[data-aloud="start"]').forEach(b => b.onclick = () => aloudStart());      // Review aloud: the tap starts it (audio is allowed only inside one)
    panel.querySelectorAll('[data-aloud="review"]').forEach(b => b.onclick = () => aloudToReview());      // in Assist mode the slot takes the session back to Review
    panel.querySelectorAll('[data-ctx-more]').forEach(b => b.onclick = () => { ui.ctxOpen = ui.ctxOpen === +b.dataset.ctxMore ? null : +b.dataset.ctxMore; render(); });
    panel.querySelectorAll('[data-since-see]').forEach(b => b.onclick = () => { const id = +b.dataset.sinceSee; ui.sinceOpen = ui.sinceOpen === id ? null : id; render(); });
    panel.querySelectorAll('[data-since-undo]').forEach(b => b.onclick = async () => {
      b.disabled = true;
      if (!await undoAndSay(+b.dataset.sinceUndo)) { b.disabled = false; return; }
      reviewStale(); await loadPass().catch(() => {}); render();      // the pass resumed with what came back; a failed load says so in the panel
    });
    panel.querySelectorAll('[data-pending-apply]').forEach(b => b.onclick = async () => {
      try { const r = await api(`/api/proposals/${b.dataset.pendingApply}/apply`, { method: 'POST' }); lastBatch = r.batch_id; reviewStale(); logData = null; await load(); toast(`${r.applied} change${r.applied === 1 ? '' : 's'} applied` + (r.skipped.length ? ` · ${r.skipped.length} skipped` : ''), true); if ((r.ripple_queued || []).length) watchRipple(r.batch_id); }
      catch (e) { toast('Apply failed: ' + e.message); }
    });
    panel.querySelectorAll('[data-pending-dismiss]').forEach(b => b.onclick = async () => {
      try { await api(`/api/proposals/${b.dataset.pendingDismiss}/dismiss`, { method: 'POST' }); await load(); toast('Dismissed'); } catch (e) { toast('Dismiss failed: ' + e.message); }
    });
    // The date is used only on its button (or Enter): a date input's own change event fires while the phone's
    // wheel is still moving, which once staged a date nobody chose.
    const rd = document.getElementById('rv-date'); if (rd) rd.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); if (rd.value) reviewRun('until-date'); } e.stopPropagation(); });
    const rn = document.getElementById('rv-note'); if (rn) rn.oninput = () => { ui.rvNotes[rn.closest('.card').dataset.key] = rn.value; };
    // A new item in front is shown from its top (a press near the bottom would otherwise leave the next card scrolled down).
    if (ui.tab === 'review' && ui.page === null && rp.drawing !== rp.drawn) { const first = rp.drawn === null; rp.drawn = rp.drawing; rp.drawnAt = Date.now(); aloudFront(rp.drawn); if (!first) window.scrollTo(0, 0); }
    wireReminders(panel); wireDue(panel); wirePlan(panel);
    panel.querySelectorAll('[data-undo]').forEach(b => b.onclick = async () => {
      b.disabled = true;
      let res;
      try { res = await undoBatch(+b.dataset.undo); } catch (e) { b.disabled = false; toast('Undo failed: ' + e.message); return; }
      await load(); logData = null; toast(undoSaid(res)); render();
    });
    // An opened task's canned buttons and Ask Claude: the conversation shows in that task (it used to switch to Chat).
    panel.querySelectorAll('[data-chat-canned]').forEach(b => b.onclick = async () => {
      const id = +b.dataset.id, pl = placeOf('task', id);
      if (!pl.loaded) await loadPlace(pl);      // the thread's earlier messages first, so the answer lands under them
      ui.askTask = id; sendTurn(pl, '', b.dataset.chatCanned, 'askTask');
    });
    panel.querySelectorAll('[data-ask-task]').forEach(b => b.onclick = () => {
      ui.askTask = +b.dataset.askTask; render();
      const el = document.getElementById('task-ask'); if (el) el.focus();
    });
    panel.querySelectorAll('[data-place-close]').forEach(b => b.onclick = () => {
      const pl = places.get(b.dataset.placeClose); if (!pl || pl.live) return;
      const box = BOX_PLACE[pl.origin];
      if (box && pl.thread_id) { try { localStorage.setItem(box.closed, String(pl.thread_id)); } catch (_) {} }
      Object.assign(pl, { thread_id: null, messages: [], named: {}, fresh: true, more: false }); pl.off.clear();
      if (box) draft[box.draft] = '';
      render();
    });
    wireDetail(panel);
    panel.querySelectorAll('[data-chat-stage]').forEach(b => b.onclick = () => {
      const mid = +b.dataset.chatStage; const m = chat.messages.find(x => x.id === mid); if (!m) return;
      let n = 0; panel.querySelectorAll(`[data-chat-prop="${mid}"]`).forEach(ck => { if (ck.checked && stageProposal(m.proposals[+ck.dataset.i], mid, +ck.dataset.i)) n++; });
      toast(n ? `${n} proposal${n === 1 ? '' : 's'} staged · press Apply in the tray` : 'Nothing selected'); render();
    });
    panel.querySelectorAll('[data-chat-create]').forEach(b => b.onclick = async () => {
      try { const r = await api('/api/chat/create', { method: 'POST', body: JSON.stringify({ message_id: +b.dataset.chatCreate, index: +b.dataset.i }) }); toast(`Created Task-${r.task_id}`); await load(); if (chat.current !== null) await loadChatThread(chat.current); }
      catch (e) { toast('Create failed: ' + e.message); }
    });
    panel.querySelectorAll('[data-chat-draft]').forEach(b => b.onclick = async () => {
      const m = chat.messages.find(x => x.id === +b.dataset.chatDraft); const d = m && m.drafts[+b.dataset.i]; if (!d) return;
      try { await api('/api/chat/drafts/open', { method: 'POST', body: JSON.stringify({ draft: d }) }); toast('Shown in Mailbird'); }
      catch (e) { toast('Mailbird did not open it (' + e.message + '); the draft is in its Drafts folder'); }
    });
    panel.querySelectorAll('[data-thread]').forEach(b => b.onclick = () => { ui.chatDrawer = false; loadChatThread(+b.dataset.thread); });
    const cs = document.getElementById('chat-sessions-fold'); if (cs) cs.onclick = () => { setFold('chat:sessions', !folded('chat:sessions', true)); render(); };
    const cn = document.getElementById('chat-new'); if (cn) cn.onclick = () => { chat.current = null; chat.messages = []; ui.chatDrawer = false; render(); };
    const tt = document.getElementById('chat-threads-toggle'); if (tt) tt.onclick = () => { ui.chatDrawer = !ui.chatDrawer; render(); };
    ['chat-threads-close', 'chat-backdrop'].forEach(id => { const el = document.getElementById(id); if (el) el.onclick = () => { ui.chatDrawer = false; render(); }; });
    if (ui.tab === 'chat' && chat.scroll) { chat.scroll = false; window.scrollTo({ top: document.documentElement.scrollHeight }); }
    wirePlaces(panel);
    wireNew(panel);
    wireFind(panel);
    wireEditors(panel);
    wireByHand(panel);
    wireSearch(panel);
    wireStats(panel);
    wireSuggestion(panel);
    placeReviewBar();
    const po = document.getElementById('chat-pick-open'); if (po) po.onclick = () => { ui.pickOpen = !ui.pickOpen; draft.pick = ''; render(); const el = document.getElementById('chat-pick'); if (el) el.focus(); };
    const pk = document.getElementById('chat-pick');
    if (pk) {
      pk.oninput = e => { draft.pick = pk.value; if (!e.isComposing) render(); };      // a re-render mid-composition would break an IME
      pk.addEventListener('compositionend', () => { draft.pick = pk.value; render(); });
      pk.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); const m = pickMatches()[0]; if (m) { ui.sel.add(m.id); draft.pick = ''; render(); } } else if (e.key === 'Escape') { ui.pickOpen = false; render(); const c = document.getElementById('cmd'); if (c) c.focus(); } e.stopPropagation(); });
    }
    panel.querySelectorAll('[data-pick]').forEach(b => b.onclick = () => { ui.sel.add(+b.dataset.pick); draft.pick = ''; render(); const el = document.getElementById('chat-pick'); if (el) el.focus(); });
    panel.querySelectorAll('[data-detach]').forEach(b => b.onclick = () => { ui.sel.delete(+b.dataset.detach); render(); });
    const da = document.getElementById('chat-detach-all'); if (da) da.onclick = () => { ui.sel.clear(); render(); };
    panel.querySelectorAll('[data-starter-help]').forEach(b => b.onclick = () => document.querySelector('#tabs button[data-tab="settings"]').click());
    panel.querySelectorAll('[data-starter]').forEach(b => b.onclick = () => { draft.cmd = b.textContent; render(); const el = document.getElementById('cmd'); if (el) { el.focus(); el.setSelectionRange(el.value.length, el.value.length); } });
    const cd = document.getElementById('chat-delete'); if (cd) cd.onclick = async () => {
      if (!confirm('Delete this thread and its messages? What it applied to your tasks stays as it is.')) return;
      try { await api(`/api/chat/threads/${chat.current}`, { method: 'DELETE' }); chat.current = null; chat.messages = []; chat.threads = null; toast('Thread deleted'); render(); } catch (e) { toast('Delete failed: ' + e.message); }
    };
    panel.querySelectorAll('[data-sugg-open]').forEach(b => b.onclick = async () => {
      try { await api(`/api/review/suggestions/${b.dataset.suggOpen}/open`, { method: 'POST' }); toast('Shown in Mailbird'); } catch (e) { toast('Mailbird could not show it (' + e.message + '); it may have been moved'); }
    });
    panel.querySelectorAll('[data-linkview]').forEach(b => b.onclick = () => { setLinkView(b.dataset.linkview); render(); });
    panel.querySelectorAll('[data-twin-merge]').forEach(b => b.onclick = () => {
      const [goes, keep, eid] = b.dataset.twinMerge.split(':').map(Number);
      stageChange({ task_id: goes, op: 'merge', fields: { into: keep } }, '', { ev: eid });
      toast('Merge staged · press Apply in the tray');
    });
    panel.querySelectorAll('[data-twin-not]').forEach(b => b.onclick = () => {
      const [eid, goes, keep] = b.dataset.twinNot.split(':').map(Number);
      stageJudge(eid, goes, 'dismissed', `not the same as Task-${keep}`);
    });
    panel.querySelectorAll('[data-logview]').forEach(b => b.onclick = () => { logView = b.dataset.logview; try { localStorage.setItem('factotum.logview', logView); } catch (_) {} render(); });
    panel.querySelectorAll('[data-usagedays]').forEach(b => b.onclick = () => { const d = b.dataset.usagedays === '30' ? 30 : 7; if (d === usageDays) return; usageDays = d; usageErr = ''; try { localStorage.setItem('factotum.usagedays', String(d)); } catch (_) {} render(); });
    const lq = document.getElementById('log-quiet'); if (lq) lq.onchange = () => { logQuiet = lq.checked; try { localStorage.setItem('factotum.logquiet', logQuiet ? '1' : '0'); } catch (_) {} render(); };
    const lm = document.getElementById('log-more'); if (lm) lm.onclick = () => { logLimit = Math.min(200, logLimit + 70); loadLog(); };
    panel.querySelectorAll('[data-tl]').forEach(r => r.addEventListener('click', e => { if (e.target.closest('button, a')) return; const k = r.dataset.tl; logOpen.has(k) ? logOpen.delete(k) : logOpen.add(k); render(); }));
    panel.querySelectorAll('[data-goto-chat]').forEach(a => a.onclick = e => { e.preventDefault(); chat.current = +a.dataset.gotoChat; chat.threads = null; go('chat'); });
    const cmd = document.getElementById('cmd'), cmdGo = document.getElementById('cmd-go');
    const cmdSend = () => {
      const v = draft.cmd.trim(); if (!v) return;
      // A bare add / new / + names no task: nothing is sent (not as a command, not to Claude), the text stays.
      if (ui.tab !== 'chat' && BARE_ADD_RE.test(v)) { toast('Not added: a task needs a name'); previewAdd('cmd', draft.cmd); if (cmd) cmd.focus(); return; }
      if (chat.busy && ui.tab === 'chat') { toast('Claude is still answering · your prompt is kept in the box'); return; }      // never clear what cannot be sent
      draft.cmd = ''; if (cmd) { cmd.value = ''; grow(cmd); } sendPrompt(v);
    };
    if (cmdGo) cmdGo.onclick = cmdSend;
    if (cmd) typing(cmd, 'cmd', cmdSend);
    document.getElementById('tray-apply').onclick = () => applyAll();
    document.getElementById('tray-discard').onclick = () => discardStaged();
    document.getElementById('tray-toggle').onclick = () => { ui.trayOpen = !ui.trayOpen; renderTray(); placePageBar(); placeReviewBar(); if (ui.trayOpen) trayPoll(); };
    const save = document.getElementById('settings-save'); if (save) save.onclick = saveSettings;
    const arm = document.getElementById('conn-arm'); if (arm) arm.onclick = async () => { try { await api('/api/connectors/arm', { method: 'POST' }); await loadSettings(); toast('A new connector may be approved for 10 minutes'); } catch (e) { toast('Failed: ' + e.message); } };
    panel.querySelectorAll('[data-conn-revoke]').forEach(b => b.onclick = async () => {
      if (!confirm('Revoke this connector? Its tokens stop working at once; it can connect again through the consent page.')) return;
      try { await api(`/api/connectors/${encodeURIComponent(b.dataset.connRevoke)}/revoke`, { method: 'POST' }); await loadSettings(); toast('Connector revoked'); } catch (e) { toast('Revoke failed: ' + e.message); }
    });
    if (ui.tab === 'settings') {
      // A change is captured at once (the map, not the DOM, is what a save reads), so leaving the tab
      // inside the 300 ms still saves it, and a control nobody touched is never sent.
      const later = () => { clearTimeout(saveSettings.t); saveSettings.t = setTimeout(saveSettings, 300); };
      panel.querySelectorAll('[data-key]').forEach(el => el.addEventListener('change', () => {
        const v = controlValue(el); if (v === undefined) return;
        settingsDirty.set(el.dataset.key, v); later();
      }));
      panel.querySelectorAll('[data-acc]').forEach(el => el.addEventListener('change', () => {
        const a = settings.accounts[+el.dataset.acc]; const f = el.dataset.f; if (!a) return;
        if (f === 'roles') a.roles = el.value.split(',').map(s => s.trim()).filter(Boolean);
        else if (f === 'enabled') a.enabled = el.checked; else a[f] = el.value;
        settingsDirty.set('#accounts', true); later();
      }));
      panel.querySelectorAll('[data-accdel]').forEach(b => b.onclick = () => { settings.accounts.splice(+b.dataset.accdel, 1); settingsDirty.set('#accounts', true); render(); later(); });
      const pOn = document.getElementById('push-on'); if (pOn) pOn.onclick = pushOn;      // pushOn asks the permission before its first await
      const pOff = document.getElementById('push-off'); if (pOff) pOff.onclick = pushOff;
      const pTest = document.getElementById('push-test'); if (pTest) pTest.onclick = pushTest;
      panel.querySelectorAll('[data-push-remove]').forEach(b => b.onclick = () => pushRemove(+b.dataset.pushRemove));
      // Play: the picker's voice as it stands, saved or not; aloudSample unlocks the audio before its first await.
      panel.querySelectorAll('[data-aloud="sample"]').forEach(b => b.onclick = () => aloudSample((document.getElementById('s-speech.voice') || {}).value));
      // This device's two Review aloud switches: browser storage, never settingsDirty (aloudDeviceHtml).
      panel.querySelectorAll('[data-aloud-dev]').forEach(el => el.addEventListener('change', () => aloudDeviceSet(el.dataset.aloudDev, el.checked)));
    }
    // Stage 4: a source's controls (Settings → Web lookups and your sources) save assistant.allowed whole, alone.
    if (ui.tab === 'settings') panel.querySelectorAll('[data-src]').forEach(el => el.addEventListener('change', () => sourcesSave(sourcesAllowedFrom(panel, settings, el.dataset.src))));
    const accAdd = document.getElementById('acc-add'); if (accAdd) accAdd.onclick = () => { settings.accounts.push({ address: '', display: '', roles: ['monitor'], enabled: true }); render(); };
    wireRail();
  }
  function wireRail() {
    const list = document.getElementById('rail-list'); const drop = document.getElementById('rail-drop');
    list.querySelectorAll('li').forEach(li => {
      // A click goes to the task's row; two in a row open its details as well. The first waits 260 ms
      // for the second instead of acting at once: the jump scrolls the page, and on a phone the second
      // tap of a double-tap would land on whatever had moved under the finger.
      li.addEventListener('click', () => {
        const id = +li.dataset.id;
        if (railTap.timer && railTap.id === id) { clearTimeout(railTap.timer); railTap = { id: null, timer: null }; jumpTo(id, true); taskOpened(id); return; }
        clearTimeout(railTap.timer);
        railTap = { id, timer: setTimeout(() => { railTap = { id: null, timer: null }; jumpTo(id, false); }, 260) };
      });
      li.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); e.stopPropagation(); jumpTo(+li.dataset.id, e.key === 'Enter'); if (e.key === 'Enter') taskOpened(+li.dataset.id); } });
      li.addEventListener('dragstart', e => e.dataTransfer.setData('text/plain', li.dataset.id));
      li.addEventListener('dragover', e => { e.preventDefault(); li.classList.add('over'); });
      li.addEventListener('dragleave', () => li.classList.remove('over'));
      li.addEventListener('drop', e => { e.preventDefault(); li.classList.remove('over'); reorderTop(+e.dataTransfer.getData('text/plain'), +li.dataset.id); });
    });
    drop.addEventListener('dragover', e => { e.preventDefault(); drop.classList.add('over'); });
    drop.addEventListener('dragleave', () => drop.classList.remove('over'));
    drop.addEventListener('drop', e => { e.preventDefault(); drop.classList.remove('over'); const id = +e.dataTransfer.getData('text/plain'); if (!view(byId(id)).top_rank) act(id, 'top'); });
  }
  function reorderTop(fromId, toId) {
    if (fromId === toId) return;
    const top = openOnes().filter(x => x.top_rank).sort((a, b) => a.top_rank - b.top_rank).map(x => x.id);
    let from = top.indexOf(fromId); if (from < 0) { top.push(fromId); from = top.length - 1; }
    const [m] = top.splice(from, 1); top.splice(top.indexOf(toId), 0, m);
    top.forEach((id, i) => stageExtra(id + ':top', id, 'set', { top_rank: i + 1 }, 'Top ' + (i + 1)));
  }
  // What a decision draws at the click, under the task's own key, until the rule's rows arrive (the card moves on at once).
  function decisionProv(id, kind, dateStr) {
    if (kind === 'done' || kind === 'drop' || kind === 'keep') return { task_id: id, op: kind, fields: {}, label: { done: 'done', drop: 'dropped', keep: 'kept' }[kind] };
    const day = kind === 'tomorrow' ? isoPlus(1) : kind === 'fri' ? nextFri() : kind === 'nextweek' ? isoPlus(7 - ((TODAY().getDay() + 6) % 7)) : dateStr;
    return { task_id: id, op: 'set', fields: { snoozed_until: day, last_reviewed_at: data.today }, label: 'later · back ' + ({ tomorrow: 'tomorrow', fri: 'Friday', nextweek: 'next week' }[kind] || dateStr) };
  }
  // Pin or Long-term as the rule will stage it: the opposite of what the card shows, or nothing when that is what the task is.
  function besideProv(x, kind) {
    const s = byId(x.id) || {}, t = view(x);
    if (kind === 'top') { const want = !t.top_rank; return [x.id + ':top', want === !!s.top_rank ? null : { task_id: x.id, op: want ? 'pin_top' : 'unpin', fields: {}, label: want ? 'pinned' : 'unpinned' }]; }
    const want = !t.longterm; return [x.id + ':lt', want === !!s.longterm ? null : { task_id: x.id, op: 'set', fields: { longterm: want ? 1 : 0 }, label: want ? 'long-term' : 'not long-term' }];
  }
  async function sendPrompt(text) {
    if (!text) return;
    // An add line makes the task at once (stage 6), never a tray command. The Chat tab's box keeps its behaviour.
    // The Send handler has emptied the box: what is there now was typed since, so the clear leaves it, and a line
    // not added goes back ahead of it.
    if (ui.tab !== 'chat' && ADD_RE.test(text)) {
      const id = await addTask({ text, verb: true }, { box: 'cmd', clear: () => {} });
      if (id == null) { draft.cmd = draft.cmd.trim() ? text + '\n' + draft.cmd : text; render(); }
      return;
    }
    let res;
    try { res = await api('/api/commands', { method: 'POST', body: JSON.stringify({ text }) }); }
    catch (e) {
      // Not sent (a restarting server, no network, a sign-out): the text goes back in the box, ahead of
      // anything typed since, so nothing is lost. A sign-out has its own screen; its reload keeps the box.
      draft.cmd = draft.cmd.trim() ? text + '\n' + draft.cmd : text;
      render();
      if (!(e && e.message === 'signed out')) toast('Not sent: the server did not answer');
      return;
    }
    if (res.is_command) {
      // A plan (`plan 212 fri`, `plan 212 none`) goes through stagePlan, which says a refused day in the server's words and stages nothing.
      // A refusal is said after the count, as an add line's are (" · "); with nothing staged it stands alone (stagePlan's toast).
      let n = 0, planned = false, refused = '';
      res.changes.forEach(c => {
        if (c.op === 'plan') { const day = (c.fields || {}).day; refused = planRefusal(day) || refused; if (stagePlan(c.task_id, day, true)) { n++; planned = true; } }
        else { stageChange(c, c.op === 'set' ? Object.entries(c.fields).map(([k, v]) => `${k} ${v || 'cleared'}`).join(', ') : c.op); n++; }
      });
      if (planned) render();
      if (n || !res.changes.some(c => c.op === 'plan')) toast(`Staged ${n} change${n === 1 ? '' : 's'}` + (refused ? ' · ' + refused : ''));
    } else if (ui.tab !== 'chat') {      // plain words under the box, on this tab (stage 6); sendTurn gives them back if a turn runs
      const pl = placeOf('today', null);
      if (!pl.loaded) await loadPlace(pl);
      sendTurn(pl, text, null, 'cmd');
    } else if (chat.busy) {      // not a command, and a turn is running: give the text back instead of dropping it
      draft.cmd = text; toast('A chat turn is still running · your prompt is kept in the box'); render();
    } else {
      sendChat(text, null, attachedIds());
    }
  }
  // A Settings control's value as it would be saved; undefined for a number box that holds no number.
  function controlValue(el) {
    if (el.type === 'checkbox') return el.checked;
    if (el.type === 'number') { const n = Number(el.value); return el.value === '' || Number.isNaN(n) ? undefined : n; }
    return el.value;
  }
  // The save's render() rebuilds the panel from settings, and a change event comes only on blur, so the box
  // being typed in next (Tab from one field to the next) would lose its text and focus: take them before the
  // render, put them back after. Read just before the render, since typing goes on while the request runs.
  function heldSettingsBox() {
    const a = document.activeElement, panel = document.getElementById('panel');
    if (!a || !a.id || !panel.contains(a) || !a.matches('input, textarea, select')) return null;
    let s = null, e = null; try { s = a.selectionStart; e = a.selectionEnd; } catch (_) {}
    return { id: a.id, value: a.value, typed: a.matches('textarea, input:not([type=checkbox]):not([type=radio])'), s, e };
  }
  function restoreSettingsBox(held) {
    if (!held) return;
    const el = document.getElementById(held.id); if (!el) return;
    el.focus({ preventScroll: true });
    // Focus first, then the text: set while focused, the box still counts it as changed, so leaving it fires change.
    if (held.typed && el.value !== held.value) el.value = held.value;
    if (held.s !== null) try { el.setSelectionRange(held.s, held.e); } catch (_) {}
  }
  // Sends what changed and nothing else: the dirty keys, and the accounts table only when an account changed.
  async function saveSettings() {
    clearTimeout(saveSettings.t);
    if (!settingsDirty.size) { toast('Nothing to save'); return; }
    const snap = new Map(settingsDirty); settingsDirty.clear();
    const values = {};
    for (const [k, v] of snap) if (k !== '#accounts') values[k] = v;
    const body = { values };
    let waiting = false;      // a row still being typed: the server's table stays until it has an address
    if (snap.has('#accounts')) {
      if (settings.accounts.some(a => !String(a.address || '').trim())) { waiting = true; settingsDirty.set('#accounts', true); }
      else body.accounts = settings.accounts.map(a => ({ address: a.address, display: a.display, roles: a.roles, enabled: a.enabled }));
    }
    try {
      const kept = settings.accounts;
      settings = await api('/api/settings', { method: 'PUT', body: JSON.stringify(body) });
      // The page's rows, a half-typed one included, over the server's; also when an account changed during the request.
      if (!body.accounts || settingsDirty.has('#accounts')) settings.accounts = kept;
      toast(waiting ? 'Settings saved · the new account row needs an address' : 'Settings saved');
      const held = heldSettingsBox();
      render(); restoreSettingsBox(held);
      // A switch or the voice changed: GET /api/aloud again, so the sentences here, Review's start button and listening follow it.
      if (snap.has('review.aloud.enabled') || snap.has('review.aloud.listen') || snap.has('speech.voice') || snap.has('review.aloud.sentences') || snap.has('claude.aloud.model') || snap.has('assistant.enabled')) aloudInfo().then(aloudSettingsDrawn);
    } catch (e) {
      for (const [k, v] of snap) if (!settingsDirty.has(k)) settingsDirty.set(k, v);      // a newer change made meanwhile wins
      toast('Save failed: ' + e.message);
    }
  }

  // Stage 5 (Task 5): the hand-off's controls wherever they are drawn take their clicks, typing and choices here; any press but
  // the sheet's Send, and any key, dismiss an open sheet before anything else acts (capture).
  document.addEventListener('click', handoffClick);
  document.addEventListener('input', handoffInput);
  document.addEventListener('change', handoffInput);
  document.addEventListener('pointerdown', handoffDismiss, true);
  document.addEventListener('keydown', handoffKey, true);
  // Stats (stage 1s): the span Settings → Stats' Canvas read will ask for, kept in a page variable (the select is no Settings key).
  document.addEventListener('change', statsSettingsChange);
  // Stats (stage 1b, Task 6): Settings → Stats' tags section: its taps, the accept box's typing, a way chosen, Check tags' pickers.
  document.addEventListener('click', tagsSettingsClick);
  document.addEventListener('input', tagsSettingsInput);
  document.addEventListener('change', tagsSettingsInput);
  // Stats (stage 2, Task 5): the public work record's preview, its highlights, Settings → Stats' link and the opened task's line: taps, a
  // highlight's sentence typed, a flag ticked, an audience chosen.
  document.addEventListener('click', publicClick);
  document.addEventListener('input', publicInput);
  document.addEventListener('change', publicInput);
  // A tab entered by a tap on the tab row shows its top (2026-11-26: the window's scroll carried over from the tab left, so Today
  // came back drawn at its bottom after a long tab was scrolled). Scrolled after go() put the new address, so the browser keeps
  // the place of the tab left for Back; Chat scrolls itself to its newest message.
  document.getElementById('tabs').addEventListener('click', e => { const b = e.target.closest('button'); if (!b) return; go(b.dataset.tab); if (b.dataset.tab !== 'chat') window.scrollTo(0, 0); });
  window.addEventListener('popstate', applyAddress);
  // The voice guide (stage 5, Task 7): its links and buttons; at the window, its presses and, while open, the keys.
  document.addEventListener('click', voiceGuideClick);
  window.addEventListener('pointerdown', voiceGuideCapture, true);
  window.addEventListener('keydown', voiceGuideCapture, true);
  // The section menus (2026-11-26): the sections on the screen marked as the page or the guide's body scrolls (one frame at a
  // time), a tap on a name, and the voice bar's height for Settings' sticky menu.
  window.addEventListener('scroll', secNavSoon, { passive: true });
  window.addEventListener('resize', secNavSoon);
  document.getElementById('voice-guide').addEventListener('scroll', secNavSoon, { capture: true, passive: true });
  document.addEventListener('click', secNavClick);
  if (window.ResizeObserver) new ResizeObserver(secNavBars).observe(document.getElementById('aloud'));
  document.addEventListener('keydown', e => {
    if (!document.getElementById('signedout').hidden) return;      // signed out: no key acts on the app behind the screen
    if (e.key === 'Escape') {   // Esc: deselect everything; in Chat the selection is what a prompt carries, so it only closes the task picker
      lastTap = { id: null, at: 0 };
      if (ui.sheet) { closeSheet(); return; }      // the New task sheet closes first; what is under it stays as it was
      if (ui.page !== null) history.back();      // the task page closes like the phone's Back
      else if (ui.findOpen && LIST_TABS.includes(ui.tab)) { ui.findOpen = false; render(); }
      else if (ui.tab === 'chat') { if (ui.pickOpen) { ui.pickOpen = false; render(); } }
      else if (ui.sel.size) { ui.sel.clear(); render(); }
      if (e.target.matches('input, select, textarea')) e.target.blur(); return;
    }
    if (e.target.matches('input, select, textarea')) return;
    if (ui.sheet) return;      // the sheet covers the list: no key acts on what is under it
    if (e.key === '/' && !e.ctrlKey && !e.metaKey && !e.altKey && ui.page === null && ui.tab === 'search') { e.preventDefault(); const el = document.getElementById('search-q'); if (el) { el.focus(); el.select(); } return; }
    if (e.key === '/' && !e.ctrlKey && !e.metaKey && !e.altKey && ui.page === null && LIST_TABS.includes(ui.tab)) { e.preventDefault(); openFind(); return; }
    if (ui.page !== null) return;      // the task page covers the tab: no key acts on what is under it
    // Before the returns below: Review has its own keys, and an empty list has no rows (and says "Press n").
    if (e.key === 'n' && !e.ctrlKey && !e.metaKey && !e.altKey) { e.preventDefault(); openNew(); return; }      // a phone's hardware keyboard opens the sheet
    // Review: → or ] Next, ← or [ Back, and on a task in front d k s x the decisions, t l Pin and Long-term, a the suggested answer (j stays free).
    if (ui.tab === 'review') {
      const c = reviewCurrent(), map = { d: 'done', k: 'keep', s: 'later', x: 'drop', t: 'pin', l: 'longterm' };
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      if (e.key === 'ArrowRight' || e.key === ']') { e.preventDefault(); reviewRun('next'); }
      else if (e.key === 'ArrowLeft' || e.key === '[') { e.preventDefault(); reviewRun('back'); }
      else if (map[e.key] && c.state === 'item' && c.kind === 'task' && !c.entry.settled) { e.preventDefault(); reviewRun(map[e.key]); }
      else if (e.key === 'k' && c.state === 'item' && c.kind === 'group' && !c.entry.settled) { e.preventDefault(); reviewRun('keep_all'); }      // on a group k is Keep all; d x s do nothing
      else if (e.key === 'a' && c.state === 'item' && !c.entry.settled && c.entry.recommendation) { e.preventDefault(); reviewRun('rec'); }      // the suggested answer
      return; }
    const visible = [...document.querySelectorAll('#panel .row')].map(r => +r.dataset.id); if (!visible.length) return;
    const i = visible.indexOf(ui.focus);
    // j / k walk the rows as drawn: a task drawn twice (the Linked view, Timeline's sections) has two places, and
    // the cursor is the place (focusAt), so it moves past the first copy; d, x, s, e act on the focused task.
    const at = ui.focusAt != null && visible[ui.focusAt] === ui.focus ? ui.focusAt : i;
    const step = n => { ui.focusAt = n; ui.focus = visible[n]; render(); };
    if (e.key === 'j') step(Math.min(visible.length - 1, at + 1));
    else if (e.key === 'k') step(Math.max(0, at - 1));
    // i < 0: the focused row is in a folded section or on another tab; a key must never act on a row that is not on screen
    else if (e.key === 'e' && i >= 0) { ui.open.has(ui.focus) ? ui.open.delete(ui.focus) : ui.open.add(ui.focus); render(); if (ui.open.has(ui.focus)) taskOpened(ui.focus); }
    else if (i >= 0 && { d: 'done', x: 'drop', s: 'snooze', t: 'top', l: 'longterm' }[e.key]) { act(ui.focus, { d: 'done', x: 'drop', s: 'snooze', t: 'top', l: 'longterm' }[e.key]); }
    else return;
    e.preventDefault();
  });
  window.addEventListener('resize', () => { const bar = document.querySelector('header.bar'); if (bar) document.documentElement.style.setProperty('--bar-h', bar.offsetHeight + 'px'); bottomRule(); });
  document.addEventListener('visibilitychange', onReturn);
  // Review aloud: the background pauses it (coming back waits for Resume); closing the page ends it; the bar's buttons.
  document.addEventListener('visibilitychange', () => aloudHidden(document.hidden));
  window.addEventListener('pagehide', () => aloudStop('closed'));
  document.getElementById('aloud').addEventListener('click', e => {
    const b = e.target.closest('[data-aloud]'); if (!b) return;
    const k = b.dataset.aloud;
    if (k === 'start') aloudTakeOver();
    else if (k === 'pause') aloudPause('pause');
    else if (k === 'resume') aloudResume();
    else if (k === 'again') aloudReadFront();
    else if (k === 'stop') { aloudStop('stopped'); aloudRedraw(); }
    else if (k === 'dismiss') aloudClose();
    else if (k === 'mic') aloudMicPress();
    else if (k === 'type') aloudType();
    else if (k === 'yes' || k === 'no') aloudAnswerTap(k === 'yes');
    else if (k === 'focus') aloudGoFocus();
    else if (k === 'talk') aloudTalk();
    else if (k === 'review') aloudToReview();
  });
  // The typed answer (task 10): its text in draft as it is typed; Enter (the form's submit, also a phone's send key) sends
  // it and never submits the page; Escape closes the row with the text kept; focus and blur deafen and listen again.
  const aloudBox = document.getElementById('aloud-type');
  aloudBox.addEventListener('input', () => { draft.aloudType = aloudBox.value; aloudTypeInput(); });
  aloudBox.addEventListener('focus', aloudTypeFocus);
  aloudBox.addEventListener('blur', aloudTypeBlur);
  aloudBox.addEventListener('keydown', aloudTypeKey);
  document.getElementById('aloud-typed').addEventListener('submit', e => { e.preventDefault(); aloudTypedSend(); });      // a keyboard whose send key fires no keydown
  load().then(() => { applyAddress(); registerWorker(); return loadSettings(); }).then(loadPush).catch(e => { document.getElementById('panel').innerHTML = `<div class="empty">Could not load /api/tasks: ${esc(e.message)}</div>`; });
})();
