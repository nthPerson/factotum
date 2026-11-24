// Review aloud's glue as it was deployed at 8fb301c: every place of the page OUTSIDE the controller that calls an aloud…
// function, names an ALOUD_ constant or reads aloud. (render's end and pause lines, wire's gate, signedOut, the follow, the
// capture listeners, the #aloud click listener, the typed box's listeners, Settings' lines). Frozen: never edit this file.
// tests/test_aloud_page_parity.py runs it beside tests/js/aloud_8fb301c.js and holds today's glue to it, step for step.
// Cut mechanically from `git show 8fb301c:factotum/web/app.js` (commit 8fb301c) by tests/aloud_frozen.py `cut_outside`, fragment
// by fragment as its OUTSIDE table says (a whole function renamed glue_<name>; the statements of a function's body that hold a
// reference, with every earlier one that can leave the function or writes what they read (cut again in fix round 2);
// the page's top-level statements that hold one), the references found by node's own acorn. Checked against git by the test.

  // glue_typingNow (whole)
  function glue_typingNow() {
    // The read-out review's typed answer counts only while its row is shown: a session alone never makes this true.
    const shown = [drawn('new-line') ? draft.newLine : '', drawn('new-name') ? draft.newName : '', drawn('task-ask') ? draft.askTask : '', ui.findOpen ? draft.findQ : '', aloudTypedOpen() ? draft.aloudType : ''];
    // The Search box's words are the search, not something half typed: they never count. Its question does, and a card's.
    if ([draft.cmd, draft.ask, draft.pick, draft.outcome, draft.askToday, draft.askSearch, draft.askSg, ...shown, ...Object.values(draft.picks), rvNoteNow()].some(s => (s || '').trim())) return true;
    if (Object.keys(draft.edit).some(id => edTyped(+id))) return true;      // an editor field typed in and not staged yet
    if (Object.values(draft.step).some(s => (s || '').trim())) return true;      // an Add a step line
    if (ui.remOpen !== null || ui.dueOpen !== null || chat.busy) return true;
    const a = document.activeElement;
    return !!(a && a.matches('input, textarea, select') && a.closest('#panel') && !isDraftBox(a.id));
  }
  // glue_onReturn (whole)
  function glue_onReturn() {
    if (document.hidden || !document.getElementById('signedout').hidden) return;
    if (newBuild) {
      if (glue_typingNow() || trayUnsent() || aloudOn()) document.getElementById('update').hidden = false;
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
    if (glue_typingNow()) { if (ui.tab === 'today') { clearTimeout(sumTimer); pollSummary(); } loadCount().then(showCount); return; }
    if (ui.tab === 'review') glue_followCheck();      // on Review: the pass read again (another device may have moved it), never begun
    if (ui.tab === 'log') logData = null;
    // The Today box's conversation is asked for again, so one gone quiet for 12 hours is let go in an app that
    // stays open (the server's rule, chat.place_thread). A closed one stays closed; one with a turn running stays.
    const tp = places.get('today:');
    if (tp && tp.loaded && !tp.live && !tp.loading && !tp.fresh) tp.loaded = false;
    // A failed reload keeps what is on screen: a sign-out shows its own screen and no network is not a
    // fault. Anything else (a server error, a bug in a redraw) is logged rather than lost.
    load().then(loadPush).catch(e => { if (!(e && (e.message === 'signed out' || e.network))) console.error('Reloading on return failed:', e); });
  }
  // glue_signedOut (whole)
  function glue_signedOut() {
    const el = document.getElementById('signedout');
    if (!el.hidden) return;
    el.hidden = false;
    for (const c of document.querySelector('.app').children) if (c !== el) c.inert = true;
    document.getElementById('signin').focus();
    syncBadge();      // signed out: the icon is cleared
    if (aloudOn()) { aloudEnd(); aloudBar(); }      // Review aloud ends here: the microphone is let go behind the sign-in screen
  }
  // render (lines)
  function glue_render() {
    if (ui.tab !== 'review') { if (aloudOn()) aloudStop('left'); aloud.lost = ''; }
    else if (ui.page !== null) aloudPause('page');
    if (ui.tab !== 'settings') { aloudSampleStop(); aloud.voices = null; aloud.sampleMsg = ''; }
    aloudBar();
  }
  // glue_followTick (whole)
  async function glue_followTick() {
    rp.follow = null;
    if (ui.tab !== 'review' || document.hidden) return;
    if (!(ui.page !== null || rp.inflight || rp.loading || pressing || aloud.turn)) await glue_followCheck(glue_typingNow());      // a spoken turn's own answer is the newer
    if (ui.tab === 'review' && !document.hidden) followPass();
  }
  // glue_followCheck (whole)
  async function glue_followCheck(typing) {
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
        if (ui.tab !== 'review' || ui.page !== null || glue_typingNow()) { showCount(); return; }
        render();
        if (who && !spoken && !(p.speaking && /^(connector|skill)/.test(who))) toast('Moved ' + movedWhere(who));      // the line says Claude moves it
      });
    } finally { rp.checking = false; }
  }
  // renderReview (lines)
  function glue_renderReview() {
    if (aloud.info === null) aloudInfo().then(i => { if (i && i.ready) aloudRedraw(); });      // the Review aloud button, where speech is ready
  }
  // glue_navHtml (whole)
  function glue_navHtml(v) {
    const c = v.counts || {};
    const where = rp.said ? `<b>${esc(rp.said)}</b>` : `${c.position ? `${c.position} of ${c.items}` : `${c.items} item${c.items === 1 ? '' : 's'}`} · ${c.left} left undecided${staged.size ? ` · ${staged.size} staged` : ''}${c.left ? ` · ~${Math.max(1, c.minutes_left || 1)} min` : ''}`;
    return `${spokenLineHtml(v)}<div class="rvtop"><button class="btn small rvb" data-opt="back" title="Back: the item before this one (← or [)">‹ Back</button><span class="rvpos">${where}</span>${aloudStartHtml()}`
      + `<button class="btn small" data-opt="list" aria-expanded="${!!ui.rvList}">List ${ui.rvList ? '▴' : '▾'}</button><button class="btn small rvn" data-opt="next" title="Next: leave this one undecided; it comes round again (→ or ])">Next ›</button></div>${aloudDeniedHtml()}${ui.rvList ? listHtml(v) : ''}`;
  }
  // glue_loadSettings (whole)
  async function glue_loadSettings() { [settings, connectors, rippleInfo] = await Promise.all([api('/api/settings'), api('/api/connectors').catch(() => null), api('/api/ripple').catch(() => null), aloudInfo()]); render(); }
  // glue_renderSettings (whole)
  function glue_renderSettings() {
    if (!settings) { glue_loadSettings(); return '<div class="empty">Loading settings…</div>'; }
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
      ${f('speech.voice', 'Reading voice', 'The voice Review aloud reads in, from every voice the installed model offers. Play says one sentence in the voice chosen here, saved or not, also while Review aloud is off.', `<span class="voicepick"><select id="s-speech.voice" data-key="speech.voice">${voiceOptionsHtml(aloud.voices && aloud.voices.list, settingsDirty.has('speech.voice') ? settingsDirty.get('speech.voice') : e['speech.voice'])}</select><button class="btn small" id="aloud-sample" data-aloud="sample" title="Play one sentence in the chosen voice" ${aloudSampleReady() ? '' : 'disabled'}>Play</button><span class="hint" id="aloud-sample-msg" role="status">${esc(aloud.sampleMsg)}</span></span>`)}
      ${aloudDeviceHtml()}
      ${aloudFieldHtml()}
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
      ${settings.claude_unavailable && (e['claude.ripple.enabled'] || e['claude.filing.enabled']) ? `<p class="hint warn">Ripples and filing wait: ${settings.claude_unavailable === 'missing' ? 'the claude program is not installed on this machine (or claude.binary does not point at it).' : 'Claude is not signed in on this machine (run claude once in a terminal and sign in).'}</p>` : ''}
      ${rippleInfo && rippleInfo.waiting_for_scheduler ? `<p class="hint warn">${rippleInfo.pending.length} ${rippleInfo.pending.length === 1 ? 'ripple' : 'ripples'} waiting: this instance runs no scheduler, so they run when the service does.</p>` : ''}
      ${f('claude.budgets_usd.chat_turn', 'Chat turn budget', 'Dollars a single chat turn may spend before Claude stops.', '$ ' + num('claude.budgets_usd.chat_turn', 0.05, 5) )}
      <h3>Connections</h3>
      ${f('server.oauth.enabled', 'claude.ai / Claude Desktop connector', `Factotum is the OAuth server behind <code>${esc(connectors ? connectors.url : '')}</code>: add that URL as a custom connector and approve it once on the consent page (docs/SETUP.md §16). What a connector may do with tasks is the next setting.`, bool('server.oauth.enabled'))}
      ${f('server.mcp_writes', 'What Claude may do with tasks', 'For the connector and the skills in Claude Code. Stage: changes wait in the tray for your Apply. Apply: they are written at once, each call one batch you can undo in the Log.', `<select id="s-server.mcp_writes" data-key="server.mcp_writes"><option value="stage" ${e['server.mcp_writes'] === 'apply' ? '' : 'selected'}>Stage for my Apply</option><option value="apply" ${e['server.mcp_writes'] === 'apply' ? 'selected' : ''}>Apply directly</option></select>`)}
      <p class="hint" style="margin:6px 0 10px"><button class="btn small" id="conn-arm">Allow a new connector (10 min)</button> ${connectors && connectors.armed_until ? `armed until ${esc(new Date(connectors.armed_until).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }))} — approve the connector in the app that asked` : 'Tap this right before approving a connector for the first time; the consent page refuses a connector nobody is expecting.'}</p>
      ${connectors && connectors.connectors.length ? `<table class="conns"><tr class="hd"><td class="code">connector</td><td class="code">registered</td><td class="code">last used</td><td class="code">live tokens</td><td></td></tr>${connectors.connectors.map(c => `<tr class="${c.revoked_at ? 'muted' : ''}"><td>${esc(c.name || c.client_id)}</td><td data-l="registered">${esc((c.created_at || '').slice(0, 10))}</td><td data-l="last used">${esc((c.last_used_at || '—').slice(0, 16).replace('T', ' '))}</td><td data-l="live tokens">${c.revoked_at ? 'revoked ' + esc(c.revoked_at.slice(0, 10)) : c.tokens}</td><td>${c.revoked_at ? '' : `<button class="btn small" data-conn-revoke="${esc(c.client_id)}">Revoke</button>`}</td></tr>`).join('')}</table>` : '<p class="hint">No connector has registered yet.</p>'}
      <p style="margin-top:16px" class="hint">Every control saves when it changes. <button class="btn small" id="settings-save">Save now</button> <span id="settings-state"></span></p>
    </div>`;
  }
  // wire (lines)
  function glue_wire() {
    const panel = document.getElementById('panel');
    panel.querySelectorAll('[data-aloud="start"]').forEach(b => b.onclick = () => aloudStart());      // Review aloud: the tap starts it (audio is allowed only inside one)
    if (ui.tab === 'review' && ui.page === null && rp.drawing !== rp.drawn) { const first = rp.drawn === null; rp.drawn = rp.drawing; rp.drawnAt = Date.now(); aloudFront(rp.drawn); if (!first) window.scrollTo(0, 0); }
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
  }
  // saveSettings (lines)
  async function glue_saveSettings() {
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
      if (snap.has('review.aloud.enabled') || snap.has('review.aloud.listen') || snap.has('speech.voice') || snap.has('review.aloud.sentences') || snap.has('claude.aloud.model')) aloudInfo().then(aloudSettingsDrawn);
    } catch (e) {
      for (const [k, v] of snap) if (!settingsDirty.has(k)) settingsDirty.set(k, v);      // a newer change made meanwhile wins
      toast('Save failed: ' + e.message);
    }
  }
  // the page's top-level statements (top)
  function glue_listeners() {
  document.addEventListener('pointerdown', e => { pressing = true; aloudPress(e); }, true);
  document.addEventListener('keydown', e => { if (ui.tab === 'review') aloudPress(e); }, true);      // Review's keys stop the reading too (aloudPress)
  document.addEventListener('visibilitychange', () => aloudHidden(document.hidden));
  window.addEventListener('pagehide', () => aloudStop('closed'));
  document.getElementById('aloud').addEventListener('click', e => {
    const b = e.target.closest('[data-aloud]'); if (!b) return;
    const k = b.dataset.aloud;
    if (k === 'start') aloudStart();
    else if (k === 'pause') aloudPause('pause');
    else if (k === 'resume') aloudResume();
    else if (k === 'again') aloudReadFront();
    else if (k === 'stop') { aloudStop('stopped'); aloudRedraw(); }
    else if (k === 'dismiss') { aloud.lost = ''; aloudBar(); }
    else if (k === 'mic') aloudMicPress();
    else if (k === 'type') aloudType();
    else if (k === 'yes' || k === 'no') aloudAnswerTap(k === 'yes');
  });
  const aloudBox = document.getElementById('aloud-type');
  aloudBox.addEventListener('input', () => { draft.aloudType = aloudBox.value; aloudTypeInput(); });
  aloudBox.addEventListener('focus', aloudTypeFocus);
  aloudBox.addEventListener('blur', aloudTypeBlur);
  aloudBox.addEventListener('keydown', aloudTypeKey);
  document.getElementById('aloud-typed').addEventListener('submit', e => { e.preventDefault(); aloudTypedSend(); });      // a keyboard whose send key fires no keydown
  }
