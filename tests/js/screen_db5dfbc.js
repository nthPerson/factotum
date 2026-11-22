// The page's grouping and tray overlay as they were at db5dfbc, before stage 0 of the assistant moved the grouping into Python
// (factotum/views.py). Frozen: never edited. tests/test_screen_parity.py and tests/test_as_applied_parity.py compare Python with it;
// it is the only record of how the page grouped.
// Cut mechanically from `git show db5dfbc:factotum/web/app.js` (commit db5dfbc) by tests/screen_helpers.py `frozen_body`: each name
// of `FROZEN_NAMES`, from the first line of its declaration to the line on which its brackets close (`cut`), in the page's order,
// one after another; nothing retyped, nothing tidied. tests/test_as_applied_parity.py::test_the_frozen_copy_is_db5dfbc checks it
// against that commit. It runs in node after `let data, staged, linkView` (tests/screen_helpers.py `run_old`).
// NEVER EDIT THIS FILE: not a character below this header.

  const TODAY = () => new Date(data.today + 'T12:00:00');
  const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const byId = id => data.tasks.find(t => t.id === id);
  const BESIDE = [':top', ':lt'];      // the keys that stand beside a task's decision: "<id>:top", "<id>:lt"
  function view(t) {
    const st = staged.get(t.id), due = staged.get(t.id + ':due'), rel = overlayRel(t);
    const top = staged.get(t.id + ':top'), lt = staged.get(t.id + ':lt');
    const edits = EDIT_FIELDS.map(f => staged.get(editKey(t.id, f))).filter(Boolean);
    const merged = [...staged.values()].some(s => s.op === 'merge' && s.task_id === t.id);
    if (!st && !due && !rel && !merged && !edits.length && !top && !lt) return t;
    const setOf = e => e && e.op === 'set' ? e.fields : {};
    const v = Object.assign({}, t, due ? due.fields : {}, ...edits.map(e => e.fields), setOf(top), setOf(lt), st ? st.fields : {});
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
  function daysTo(iso) { return Math.round((startOfDay(new Date(iso + 'T12:00:00')) - startOfDay(TODAY())) / 86400000); }
  function suggestionStaged(eid) { return staged.has('e:' + eid) || [...staged.values()].some(s => s.ev === eid); }
  function nameOf(id) { return byId(id) || (data.neighbours || {})[String(id)] || null; }
  const isOpenTask = id => { const n = nameOf(id); return !!(n && n.status === 'open'); };
  const REL_OPS = ['link', 'unlink', 'merge'];
  const emptyRel = () => ({ links: [], waits_on_open: [], frees_open: [], goal_id: null, steps_open: 0, steps_total: 0, needed_by: null, needed_by_id: null, needed_by_via: null, changed: null, suggestions: [] });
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
  function hasLinks() {
    return openOnes().some(x => x.rel && ((x.rel.links || []).some(l => l.kind === 'part_of' || l.kind === 'waits_on') || (x.rel.suggestions || []).some(s => s.signal !== 'filing') || x.rel.changed));
  }
  const effectiveLinkView = () => hasLinks() ? linkView : 'all';
  const readyRow = x => !isWaiting(x) || !!(x.hard && x.due);
  const under = x => Object.assign({}, x, { under: true });
  function nestWaiting(rows) {
    const ids = new Set(rows.map(x => x.id)), parent = new Map(), kids = new Map();
    for (const w of rows) {
      const p = ((w.rel && w.rel.waits_on_open) || []).find(id => id !== w.id && ids.has(id));
      if (p == null) continue;
      parent.set(w.id, p);
      if (!kids.has(p)) kids.set(p, []);
      kids.get(p).push(w);
    }
    if (!parent.size) return rows;
    const out = [], seen = new Set();
    const walk = (x, child) => {
      if (seen.has(x.id)) return;
      seen.add(x.id); out.push(child ? under(x) : x);
      for (const k of kids.get(x.id) || []) walk(k, true);
    };
    rows.filter(x => !parent.has(x.id)).forEach(x => walk(x, false));
    rows.forEach(x => walk(x, false));      // rows of a loop, which no root reaches
    return out;
  }
  function arrangeToday(groups, open) {
    const gs = groups.map(g => Object.assign({}, g, { rows: g.rows.slice() }));
    const holds = (g, id) => g.rows.some(y => y.id === id);
    for (const x of open) {
      const r = x.rel;
      if (!r || !r.needed_by || r.needed_by_id == null || !['frees', 'chain'].includes(r.needed_by_via)) continue;
      if (isWaiting(x) && x.hard && x.due) continue;
      const H = r.needed_by_id, h = gs.findIndex(g => holds(g, H));
      if (h < 0 || gs.slice(0, h + 1).some(g => holds(g, x.id))) continue;
      gs.slice(h + 1).forEach(g => { g.rows = g.rows.filter(y => y.id !== x.id); });
      gs[h].rows.splice(gs[h].rows.findIndex(y => y.id === H), 0, x);
    }
    gs.forEach(g => { g.rows = nestWaiting(g.rows); });
    return gs;
  }
  const dueDays = x => x.due ? fmtDue(x.due).days : null;
  function todayGroups(lv, withLater) {
    const ready = (lv || effectiveLinkView()) === 'ready';
    const o = openOnes().filter(x => (withLater || !(x.snoozed_until && x.snoozed_until > data.today)) && (!ready || readyRow(x)));   // Later = hidden until its date
    const by = f => o.filter(f);
    const today = by(x => dueDays(x) === 0), tomorrow = by(x => dueDays(x) === 1);
    return { open: o, groups: arrangeToday([
      { key: 'today:overdue', title: 'Overdue · hard deadlines', cls: 'crit', rows: by(x => x.hard && dueDays(x) !== null && dueDays(x) < 0) },
      { key: 'today:today', title: 'Due today', cls: 'warn', rows: today },
      { key: 'today:tomorrow', title: 'Due tomorrow', rows: tomorrow },
      { key: 'today:starting', title: 'Starting soon · reminders set', rows: by(x => (x.reminders || []).some(r => daysTo(r.fire_at.slice(0, 10)) <= 1) && !today.includes(x) && !tomorrow.includes(x)) },
      { key: 'today:week', title: 'Rest of the week', rows: by(x => dueDays(x) > 1 && dueDays(x) <= 7) }], o) };
  }
  const RECENT_CAP = 30;
  function timelineGroups() {
    const ready = effectiveLinkView() === 'ready';
    const o = openOnes().filter(x => !ready || readyRow(x)), dd = dueDays;
    const sortDue = (a, b) => (a.due || '').localeCompare(b.due || '');
    return [
      { key: 'timeline:overdue', title: 'Overdue', cls: 'crit', rows: o.filter(x => dd(x) !== null && dd(x) < 0).sort(sortDue) },
      { key: 'timeline:today', title: 'Today', cls: 'warn', rows: o.filter(x => dd(x) === 0) },
      { key: 'timeline:week', title: 'This week', rows: o.filter(x => dd(x) > 0 && dd(x) <= 7).sort(sortDue) },
      { key: 'timeline:nextweek', title: 'Next week', rows: o.filter(x => dd(x) > 7 && dd(x) <= 14).sort(sortDue) },
      { key: 'timeline:later', title: 'Later', rows: o.filter(x => dd(x) > 14).sort(sortDue) },
      { key: 'timeline:longterm', title: 'Undated · long-term', rows: o.filter(x => dd(x) === null && x.longterm_effective) },
      { key: 'timeline:backlog', title: 'Undated · backlog', rows: o.filter(x => dd(x) === null && !x.longterm_effective).sort((a, b) => (b.score || 0) - (a.score || 0)) },
      // Newest first, by creation date: the place to look for what a recording or sweep just added.
      { key: 'timeline:recent', title: 'Recently added · newest first', rows: o.slice().sort((a, b) => (b.created_at || '').localeCompare(a.created_at || '')).slice(0, RECENT_CAP),
        tag: x => `<span class="chip" title="Created ${esc(x.created_at || '')}">added ${x.created_at ? new Date(x.created_at).toLocaleDateString([], { month: 'short', day: 'numeric' }) : '?'}</span>` }];
  }
  const EDIT_FIELDS = ['name', 'context', 'why_now', 'project', 'effort', 'hard', 'who'];
  function editKey(id, f) { return `${id}:edit-${f}`; }
