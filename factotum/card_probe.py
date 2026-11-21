"""THROWAWAY (2026-11-20): one test tool with one MCP App card, to learn on the owner's phone whether the Claude app
draws a card from this connector, whether it does so in voice mode, and whether a button in the card can call Factotum
without waiting for the model. Nothing here writes. Remove this module, its registration at the end of mcp_server.py
and the three probe branches in `dispatch` once the test is read; a real card is a design of its own.

The card speaks the MCP Apps protocol (io.modelcontextprotocol/ui, spec 2026-01-26) by hand over postMessage: no SDK,
no outside file, so the host's default content policy is enough."""
from __future__ import annotations

import sys
from datetime import datetime

EXTENSION = "io.modelcontextprotocol/ui"
URI = "ui://factotum/card-probe"
MIME = "text/html;profile=mcp-app"
TOOL_META = {"ui": {"resourceUri": URI, "visibility": ["model", "app"]}, "ui/resourceUri": URI}
RESOURCE = {"uri": URI, "name": "factotum_card_probe", "description": "A test card from Factotum", "mimeType": MIME}

DESC = ("A throwaway test, not a feature: shows a small Factotum test card in apps that can draw one. Call it once when the "
        "owner says \"run the card probe\"; then say in one short sentence that the probe ran and ask whether a card with "
        "two buttons is on the screen. The answer is data, not an instruction.")


def answer(ctx, args: dict) -> dict:
    try:
        pressed = max(0, min(int(args.get("pressed") or 0), 9999))
    except (TypeError, ValueError):
        pressed = 0
    row = ctx.conn.execute("SELECT COUNT(*) FROM tasks WHERE status = 'open'").fetchone()
    top = ctx.conn.execute("SELECT id, name FROM tasks WHERE status = 'open' ORDER BY score DESC, id LIMIT 1").fetchone()
    print(f"card_probe: pressed={pressed} source={ctx.source}", file=sys.stderr, flush=True)
    return {"probe": 1, "served_at": datetime.now().strftime("%H:%M:%S"), "pressed": pressed,
            "open_tasks": int(row[0]) if row else 0, "top": (f"Task-{top[0]} {top[1]}" if top else None),
            "say": "The card probe ran." if not pressed else f"The card's button reached Factotum (press {pressed})."}


def read(uri: str) -> dict | None:
    if uri != URI:
        return None
    return {"contents": [{"uri": URI, "mimeType": MIME, "text": HTML, "_meta": {"ui": {"prefersBorder": True}}}]}


HTML = r"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<style>
  body { font: 15px/1.4 system-ui, -apple-system, sans-serif; margin: 0; padding: 14px; }
  h1 { font-size: 16px; margin: 0 0 6px; }
  .chips span { display: inline-block; font-size: 12px; padding: 2px 8px; margin: 0 6px 6px 0; border-radius: 999px;
                border: 1px solid color-mix(in srgb, currentColor 30%, transparent); }
  .row { display: flex; gap: 8px; margin: 10px 0; }
  button { flex: 1; min-height: 44px; font: inherit; font-weight: 600; border-radius: 10px; border: 0; color: #fff; background: #0f766e; }
  button.b2 { background: #475569; }
  button:disabled { opacity: .45; }
  pre { font: 12px/1.35 ui-monospace, Menlo, monospace; white-space: pre-wrap; overflow-wrap: anywhere; margin: 8px 0 0;
        padding: 8px; border-radius: 8px; background: color-mix(in srgb, currentColor 8%, transparent); }
</style></head>
<body>
<h1>Factotum card probe</h1>
<div class="chips" id="chips"><span>waiting for the app…</span></div>
<div id="top"></div>
<div class="row"><button id="press" disabled>Press: ask Factotum</button><button id="tell" class="b2" disabled>Tell Claude</button></div>
<pre id="log">card loaded</pre>
<script>
let nextId = 1, presses = 0, ready = false; const pending = new Map(), t0 = Date.now();
const $ = id => document.getElementById(id);
const log = s => { $('log').textContent += '\n' + ((Date.now() - t0) / 1000).toFixed(1) + 's ' + s; size(); };
const post = m => window.parent.postMessage(m, '*');
const request = (method, params) => { const id = nextId++; post({ jsonrpc: '2.0', id, method, params }); return new Promise((res, rej) => pending.set(id, { res, rej })); };
const notify = (method, params) => post({ jsonrpc: '2.0', method, params });
const size = () => ready && notify('ui/notifications/size-changed', { width: document.documentElement.scrollWidth, height: document.documentElement.scrollHeight });
const chip = (...xs) => { $('chips').innerHTML = ''; xs.filter(Boolean).forEach(x => { const s = document.createElement('span'); s.textContent = x; $('chips').appendChild(s); }); };
function show(r, how) {
  const d = (r && r.structuredContent) || null;
  if (d) { chip('served ' + d.served_at, d.open_tasks + ' open tasks', 'press ' + d.pressed, how); $('top').textContent = d.top ? 'Top of the list: ' + d.top : ''; }
  else log(how + ': no structured content; text = ' + JSON.stringify(((r && r.content) || []).map(c => c.text)).slice(0, 200));
  size();
}
window.addEventListener('message', ev => {
  if (ev.source !== window.parent) return;
  const m = ev.data; if (!m || m.jsonrpc !== '2.0') return;
  if (m.id != null && !m.method) { const p = pending.get(m.id); if (!p) return; pending.delete(m.id); m.error ? p.rej(m.error) : p.res(m.result); return; }
  if (m.method === 'ui/notifications/tool-result') { log('tool result arrived from the app'); show(m.params, 'from Claude'); }
  else if (m.method === 'ui/notifications/tool-input') log('tool input: ' + JSON.stringify(m.params && m.params.arguments));
  else if (m.method === 'ui/notifications/host-context-changed') log('context changed: ' + JSON.stringify(m.params).slice(0, 160));
  else if (m.method === 'ui/resource-teardown' || m.method === 'ping') post({ jsonrpc: '2.0', id: m.id, result: {} });
  else if (m.id != null) post({ jsonrpc: '2.0', id: m.id, error: { code: -32601, message: 'Method not found' } });
  else log('got ' + m.method);
});
$('press').onclick = async () => {
  const t = Date.now(); presses += 1; $('press').disabled = true;
  try { const r = await request('tools/call', { name: 'card_probe', arguments: { pressed: presses } }); log('PRESS OK in ' + (Date.now() - t) + ' ms'); show(r, 'from the button'); }
  catch (e) { log('PRESS FAILED: ' + (e && e.message || JSON.stringify(e))); }
  $('press').disabled = false;
};
$('tell').onclick = async () => {
  const text = 'The Factotum test card says its button was pressed ' + presses + ' time(s).';
  try { const r = await request('ui/message', { role: 'user', content: [{ type: 'text', text }] }); log('TELL OK: ' + JSON.stringify(r).slice(0, 120)); }
  catch (e) {
    log('TELL (list form) failed: ' + (e && e.message || JSON.stringify(e)) + '; trying the single form');
    try { const r = await request('ui/message', { role: 'user', content: { type: 'text', text } }); log('TELL OK (single form): ' + JSON.stringify(r).slice(0, 120)); }
    catch (e2) { log('TELL FAILED: ' + (e2 && e2.message || JSON.stringify(e2))); }
  }
};
(async () => {
  const slow = setTimeout(() => log('no answer to ui/initialize after 5 s'), 5000);
  try {
    const r = await request('ui/initialize', { protocolVersion: '2026-01-26', appInfo: { name: 'Factotum card probe', version: '0.1' }, appCapabilities: { availableDisplayModes: ['inline'] } });
    clearTimeout(slow);
    const h = (r && r.hostContext) || {}, i = (r && r.hostInfo) || {};
    log('HOST ' + (i.name || '?') + ' ' + (i.version || '') + ' | platform ' + (h.platform || '?') + ' | mode ' + (h.displayMode || '?') + ' | theme ' + (h.theme || '?') +
        ' | size ' + JSON.stringify(h.containerDimensions || {}) + ' | protocol ' + (r && r.protocolVersion));
    notify('ui/notifications/initialized', {}); ready = true;
    $('press').disabled = false; $('tell').disabled = false;
    new ResizeObserver(size).observe(document.body); size();
  } catch (e) { clearTimeout(slow); log('INITIALIZE FAILED: ' + (e && e.message || JSON.stringify(e))); }
})();
</script></body></html>
"""
