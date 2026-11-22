// Review aloud's detector on a timeline of words, in Chromium (run by tools/aloud_words.py; by hand only for a check).
//
//   node tools/aloud_words.mjs --timeline T.wav --duration-ms N --tune '{"minSpeechMs":128,…}' --out D.json
//                              [--playwright DIR] [--chromium PATH]
//
// Chromium's microphone is the WAV (`--use-file-for-fake-audio-capture=<wav>%noloop`: 16-bit PCM, played once, in real
// time from the moment the page opens the microphone). tools/aloud_words.html and the five files of
// factotum/web/vendor/vad/<version>/ (under the folder the app uses, with the media types factotum/aloud/detector.py names)
// are served from disk by a server of this script's own on 127.0.0.1 (a secure context, so getUserMedia works); every
// other request is aborted, so nothing touches the network.
// The short-answer cut measured is the page's own: `const ALOUD_EAR`, `aloudFrame` and `aloudPcm16` are cut out of
// factotum/web/app.js by the brace rule of tests/test_aloud_page.py::_fn and served as /cut.js, with --tune laid over
// ALOUD_EAR as the page's aloudTune does. The JSON written holds each utterance (its start and end in ms since the
// microphone opened, the frames over the positive threshold, its PCM16 at 16 kHz as base64), each misfire, and the
// options in force. It writes nothing else.
import { readFileSync, writeFileSync, existsSync } from 'node:fs';
import { createServer } from 'node:http';
import { createRequire } from 'node:module';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = resolve(HERE, '..');

function args(argv) {
  const a = {};
  for (let i = 0; i < argv.length; i++) {
    if (!argv[i].startsWith('--')) throw new Error(`unexpected ${argv[i]}`);
    a[argv[i].slice(2)] = argv[i + 1];
    i++;
  }
  for (const k of ['timeline', 'duration-ms', 'out']) if (!a[k]) throw new Error(`--${k} is required`);
  return a;
}

// tests/test_aloud_page.py::_fn: from "\n  (async )?function NAME(" to the first "\n  function ", "\n  async function ",
// "\n  window." or "\n  // " after it.
function cutFn(js, name) {
  const m = new RegExp(`\\n  (async )?function ${name}\\(`).exec(js);
  if (!m) throw new Error(`app.js has no function ${name}`);
  const i = m.index + 1;
  const ends = ['\n  function ', '\n  async function ', '\n  window.', '\n  // '].map(s => js.indexOf(s, i + 1)).filter(x => x > 0);
  return js.slice(i, Math.min(...ends));
}

function cutJs() {
  const js = readFileSync(join(ROOT, 'factotum/web/app.js'), 'utf8');
  const ear = /\n  const ALOUD_EAR = .*/.exec(js);
  if (!ear) throw new Error('app.js has no const ALOUD_EAR');
  // What tools/aloud_words.html copies from the page must still be what the page says.
  for (const s of ["getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 } })",
                   "model: 'v5'", 'getStream: async () => stream, resumeStream: async () => stream, pauseStream: async () => {}',
                   'startOnLoad: false, submitUserSpeechOnPause: true', 'onFrameProcessed: aloudFrame']) {
    if (!js.includes(s)) throw new Error(`app.js no longer says ${s}: bring tools/aloud_words.html up to date`);
  }
  return [ear[0].trim(), cutFn(js, 'aloudFrame'), cutFn(js, 'aloudPcm16')].join('\n');
}

function detectorFiles() {
  const py = readFileSync(join(ROOT, 'factotum/aloud/detector.py'), 'utf8');
  const version = /\nVERSION = "([^"]+)"/.exec(py)[1];
  const files = {};
  for (const m of py.matchAll(/\n    "([^"]+)": \("([a-z]+\/[a-z-]+)", "[0-9a-f]{64}", [0-9_]+\),/g)) files[m[1]] = m[2];
  if (Object.keys(files).length !== 5) throw new Error('could not read the five files of factotum/aloud/detector.py');
  return { version, files, dir: join(ROOT, 'factotum/web/vendor/vad', version) };
}

async function main() {
  const a = args(process.argv.slice(2));
  const timeline = resolve(a.timeline);
  if (!existsSync(timeline)) throw new Error(`no timeline at ${timeline}`);
  const req = createRequire(import.meta.url);
  const pw = a.playwright ? req(resolve(a.playwright)) : req('playwright-core');
  const det = detectorFiles();
  const html = readFileSync(join(HERE, 'aloud_words.html'), 'utf8');
  if (!html.includes(`/vendor/vad/${det.version}/`)) throw new Error(`tools/aloud_words.html does not load /vendor/vad/${det.version}/`);
  const cut = cutJs();
  const tune = a.tune ? JSON.parse(a.tune) : {};
  // The files from disk, on 127.0.0.1 (a secure context, so getUserMedia works). Not page.route: the worklet's
  // addModule request never reaches a route handler (seen 2026-11-21: v.start() waited for ever on it).
  const pre = `/vendor/vad/${det.version}/`;
  const server = createServer((rq, rs) => {
    const path = new URL(rq.url, 'http://x').pathname;
    const name = path.startsWith(pre) ? path.slice(pre.length) : null;
    const [type, body] = path === '/aloud_words.html' ? ['text/html', html] : path === '/cut.js' ? ['text/javascript', cut]
      : name && det.files[name] ? [det.files[name], readFileSync(join(det.dir, name))] : [null, null];
    if (!type) { rs.writeHead(404); rs.end(); return; }
    rs.writeHead(200, { 'Content-Type': type, 'Cache-Control': 'no-store' });
    rs.end(body);
  });
  await new Promise(ok => server.listen(0, '127.0.0.1', ok));
  const origin = `http://127.0.0.1:${server.address().port}`;
  const browser = await pw.chromium.launch({
    executablePath: a.chromium || undefined, headless: true,
    args: ['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream',
           `--use-file-for-fake-audio-capture=${timeline}%noloop`, '--autoplay-policy=no-user-gesture-required'],
  });
  let result;
  try {
    const page = await browser.newPage();
    const logs = [];
    const say = s => { logs.push(s); process.stderr.write(`aloud_words.mjs: page: ${s}\n`); };
    page.on('console', m => { if (m.type() === 'error' || m.type() === 'warning') say(`${m.type()}: ${m.text()}`.slice(0, 300)); });
    page.on('pageerror', e => say(`pageerror: ${String(e)}`.slice(0, 300)));
    page.on('requestfailed', r => say(`request failed: ${r.url()} ${r.failure() && r.failure().errorText}`.slice(0, 300)));
    await page.route('**/*', route => (new URL(route.request().url()).origin === origin ? route.continue() : route.abort()));
    await page.goto(`${origin}/aloud_words.html`);
    await page.waitForFunction(() => typeof window.aloudWordsRun === 'function' && window.vad && window.vad.MicVAD);
    const ms = Number(a['duration-ms']);
    result = await page.evaluate(o => window.aloudWordsRun(o), { tune, durationMs: ms });
    result.console = logs.slice(0, 50);
  } finally {
    await browser.close();
    server.close();
  }
  writeFileSync(a.out, JSON.stringify(result));
  process.stderr.write(`aloud_words.mjs: ${result.utterances.length} utterances, ${result.misfires.length} misfires, ${result.cuts} cuts, ${result.errors.length} errors\n`);
}

main().catch(e => { process.stderr.write(`aloud_words.mjs: ${e && e.stack || e}\n`); process.exit(1); });
