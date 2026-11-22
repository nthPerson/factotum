// Review aloud's page in Chromium for tools/aloud_restart.py (run by it; by hand only for a check).
//
//   node tools/aloud_restart.mjs --base http://127.0.0.1:8751 --wav MIC.wav --shots DIR [--playwright DIR] [--chromium PATH]
//
// One phone-sized page (390×844, touch) on /review, its microphone the WAV (Chromium's fake capture device). The script
// takes one JSON command per stdin line and answers each with one JSON line on stdout; what it notes goes to stderr:
//   {"cmd": "open"}             go to /review and wait for Review aloud's start button
//   {"cmd": "start"}            tap Review aloud's start; wait until the item has been read and it is the owner's turn
//                               (with "nowait": true, answer at once after the tap)
//   {"cmd": "type", "text": T}  open the typed box, type T, Enter; wait until the bar's word is "Answering" (Claude's reply said)
//   {"cmd": "lost", "ms": N}    wait at most N ms for the stopped bar's sentence; answer it and how long it took
//   {"cmd": "again"}            tap Start again; wait until a speak is answered and a clip of the voice plays
//   {"cmd": "bar"}              the bar as it is now
//   {"cmd": "stop"}             tap the bar's Stop when there is one
//   {"cmd": "shot", "name": S}  a screenshot under --shots
//   {"cmd": "close"}            close the browser and end
// Every answer carries `ok`, `ms` and `bar` (the bar's state class, its word and its text). The page talks only to --base;
// any other request is aborted, so nothing touches the network.
import { createRequire } from 'node:module';
import { createInterface } from 'node:readline';
import { join, resolve } from 'node:path';

function args(argv) {
  const a = {};
  for (let i = 0; i < argv.length; i += 2) {
    if (!argv[i].startsWith('--')) throw new Error(`unexpected ${argv[i]}`);
    a[argv[i].slice(2)] = argv[i + 1];
  }
  for (const k of ['base', 'wav', 'shots']) if (!a[k]) throw new Error(`--${k} is required`);
  return a;
}

const note = s => process.stderr.write(`aloud_restart.mjs: ${s}\n`);
const answer = o => process.stdout.write(JSON.stringify(o) + '\n');

// Audio events of the page's <audio id="aloud-audio"> (media events do not bubble: a capture listener on the document sees them).
const INIT = `window.__ev = [];
document.addEventListener('playing', e => { if (e.target && e.target.id === 'aloud-audio') window.__ev.push({ k: 'playing', blob: String(e.target.src).startsWith('blob:'), t: performance.now() }); }, true);
document.addEventListener('ended', e => { if (e.target && e.target.id === 'aloud-audio') window.__ev.push({ k: 'ended', t: performance.now() }); }, true);`;

async function main() {
  const a = args(process.argv.slice(2));
  const req = createRequire(import.meta.url);
  const pw = a.playwright ? req(resolve(a.playwright)) : req('playwright-core');
  const origin = new URL(a.base).origin;
  const browser = await pw.chromium.launch({
    executablePath: a.chromium || undefined, headless: true,
    args: ['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream', `--use-file-for-fake-audio-capture=${resolve(a.wav)}`,
           '--autoplay-policy=no-user-gesture-required'],
  });
  const errors = [], speaks = [];
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, deviceScaleFactor: 2 });
  await ctx.addInitScript(INIT);
  const page = await ctx.newPage();
  page.on('pageerror', e => errors.push(`pageerror: ${String(e)}`.slice(0, 300)));
  page.on('console', m => { if (m.type() === 'error') errors.push(`console: ${m.text()}`.slice(0, 300)); });
  page.on('response', r => { if (new URL(r.url()).pathname === '/api/aloud/speak') speaks.push(r.status()); });
  await page.route('**/*', route => (new URL(route.request().url()).origin === origin ? route.continue() : route.abort()));
  const bar = async () => ({ bar: await page.evaluate(() => { const el = document.getElementById('aloud'); const w = el && el.querySelector('.aword');
    return { cls: el ? el.className : '', word: w ? w.textContent : '', text: el && !el.hidden ? el.innerText.replace(/\s+/g, ' ').trim() : '' }; }) });
  const hasClass = (c, ms) => page.waitForFunction(cs => { const el = document.getElementById('aloud'); return !!el && cs.some(x => el.classList.contains(x)); },
    c, { timeout: ms, polling: 100 });
  const rl = createInterface({ input: process.stdin });
  for await (const line of rl) {
    let c;
    try { c = JSON.parse(line); } catch (_) { answer({ ok: false, error: 'not JSON' }); continue; }
    const t0 = Date.now();
    try {
      if (c.cmd === 'open') {
        await page.goto(`${origin}/review`);
        await page.waitForSelector('[data-aloud="start"]', { timeout: 60000 });
        answer({ ok: true, ms: Date.now() - t0, ...(await bar()) });
      } else if (c.cmd === 'start') {
        await page.click('[data-aloud="start"]');
        if (c.nowait) { answer({ ok: true, ms: Date.now() - t0, ...(await bar()) }); continue; }
        await hasClass(['st-speaking'], 90000);
        await hasClass(['st-listening', 'st-waiting', 'st-asking'], 120000);
        answer({ ok: true, ms: Date.now() - t0, ...(await bar()) });
      } else if (c.cmd === 'type') {
        await page.click('[data-aloud="type"]');
        await page.waitForSelector('#aloud-type', { state: 'visible', timeout: 10000 });
        await page.fill('#aloud-type', String(c.text));
        await page.press('#aloud-type', 'Enter');
        await page.waitForFunction(() => { const w = document.querySelector('#aloud .aword'); return !!w && w.textContent === 'Answering'; }, null,
          { timeout: 90000, polling: 50 });
        answer({ ok: true, ms: Date.now() - t0, ...(await bar()) });
      } else if (c.cmd === 'lost') {
        const ms = Number(c.ms) || 6000;
        let ok = true;
        try {
          await page.waitForFunction(() => { const t = document.querySelector('#aloud .atext.lost'); return !!t && t.textContent.length > 0; }, null,
            { timeout: ms, polling: 50 });
        } catch (_) { ok = false; }
        const lost = await page.evaluate(() => { const t = document.querySelector('#aloud .atext.lost'); return t ? t.textContent : null; });
        const again = await page.$('#aloud [data-aloud="start"]');
        answer({ ok, ms: Date.now() - t0, lost, start_again: !!again, ...(await bar()) });
      } else if (c.cmd === 'again') {
        // An item's clip: a speak answered, then a clip of the voice (a blob, not the silent sound the tap plays to unlock audio) playing.
        const n = await page.evaluate(() => window.__ev.length), s = speaks.length;
        await page.click('#aloud [data-aloud="start"]');
        const until = Date.now() + 90000;
        while (speaks.length === s && Date.now() < until) await page.waitForTimeout(50);
        await page.waitForFunction(n => window.__ev.slice(n).some(e => e.k === 'playing' && e.blob), n, { timeout: Math.max(until - Date.now(), 1), polling: 100 });
        answer({ ok: true, ms: Date.now() - t0, speak: speaks.slice(s), ...(await bar()) });
      } else if (c.cmd === 'bar') {
        answer({ ok: true, ...(await bar()) });
      } else if (c.cmd === 'stop') {
        const b = await page.$('#aloud [data-aloud="stop"]');
        if (b) { await b.click(); await page.waitForTimeout(500); }
        answer({ ok: true, stopped: !!b, ...(await bar()) });
      } else if (c.cmd === 'shot') {
        await page.screenshot({ path: join(a.shots, `${String(c.name).replace(/[^\w.-]/g, '_')}.png`) });
        answer({ ok: true });
      } else if (c.cmd === 'close') {
        answer({ ok: true, errors });
        break;
      } else {
        answer({ ok: false, error: `unknown command ${c.cmd}` });
      }
    } catch (e) {
      let b = {};
      try { b = await bar(); } catch (_) {}
      note(`${c.cmd}: ${e && e.message || e}`);
      answer({ ok: false, error: String(e && e.message || e).split('\n')[0].slice(0, 200), ms: Date.now() - t0, ...b });
    }
  }
  await browser.close();
}

main().then(() => process.exit(0), e => { note(e && e.stack || e); answer({ ok: false, error: String(e && e.message || e).slice(0, 200) }); process.exit(1); });
