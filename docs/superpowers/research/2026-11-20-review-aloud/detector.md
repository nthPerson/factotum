# The detector (task 0.3)

Source: `npm pack @ricky0123/vad-web@0.0.31 onnxruntime-web@1.22.0`, unpacked and read on 2026-11-20. Paths below are inside the tarballs
(`vad/` = `package/` of vad-web, `ort/` = `package/` of onnxruntime-web). Line numbers are of the unminified `dist/*.js` or `lib/*.ts`.
Nothing is vendored into the repository.

## 1. The run-time files

For model v5 with the AudioWorklet path, the page fetches exactly five files from one folder:

| File as fetched | From (package, path in tarball) | Bytes | Licence | Triggered by |
|---|---|---|---|---|
| `bundle.min.js` | vad-web `dist/bundle.min.js` | 69,345 | ISC (vad-web `package.json:16`); contains an inlined copy of ORT's wasm-only JS (banner in `dist/bundle.min.js.LICENSE.txt`: "ONNX Runtime Web v1.22.0 ... MIT") | a `<script src>` tag the page adds; defines `window.vad` |
| `vad.worklet.bundle.min.js` | vad-web `dist/` | 2,480 | ISC | `audioContext.audioWorklet.addModule(baseAssetPath + "vad.worklet.bundle.min.js")` (`real-time-vad.js:36`, `:104`, `:240`) |
| `silero_vad_v5.onnx` | vad-web `dist/` | 2,327,524 | not stated in either package (Silero VAD is MIT upstream; see section 6) | `fetch(baseAssetPath + "silero_vad_v5.onnx")` then `.arrayBuffer()` (`real-time-vad.js:355`, `default-model-fetcher.js:5`) |
| `ort-wasm-simd-threaded.mjs` | onnxruntime-web `dist/` | 20,856 | MIT (`ort/package.json:2`) | ORT's `import(url)` of the Emscripten glue, url = `onnxWASMBasePath + "ort-wasm-simd-threaded.mjs"` (`ort/lib/wasm/wasm-utils-import.ts:242-259`; minified: `ye=async e=>(await import(e)).default`, `Se` with `o="ort-wasm-simd-threaded.mjs"`) |
| `ort-wasm-simd-threaded.wasm` | onnxruntime-web `dist/` | 11,210,254 | MIT | the glue's own `fetch(url, {credentials:"same-origin"})` then `WebAssembly.instantiateStreaming`, url from ORT's `locateFile = fileName => wasmPrefixOverride + fileName` (`ort/lib/wasm/wasm-factory.ts:190`) |

Total: 5 files, 13,630,459 bytes (13.0 MiB; about 5.2 MB gzipped: wasm 2.87 MB, onnx 1.94 MB, the rest 0.04 MB, measured with `gzip -9`).

Notes on which files are really needed:

- `bundle.min.js` already contains ORT's `onnxruntime-web/wasm` build: `real-time-vad.js:27` requires it, and in the bundle
  `const a=s(r(647))` is the inlined module (the `ort.wasm` flavour, with strings `ort-wasm-simd-threaded.mjs` and `crossOriginIsolated`).
  The UMD wrapper's external `onnxruntime-web` is not used by it. So the test page's separate `ort.wasm.min.js` script (48,327 bytes) is **not needed**
  and nothing of `onnxruntime-web/dist` is served except the `.mjs` and `.wasm` pair. (From reading the bundle, not from a run.)
- The `.mjs`/`.wasm` pair is the plain wasm (no WebGPU) build. The `ort-wasm-simd-threaded.jsep.mjs` (44,677) and `.jsep.wasm` (21,872,216) are for
  the WebGPU/WebNN build and are never requested by the wasm-only build (`DISABLE_JSEP`, `wasm-utils-import.ts:241-243`). Do not serve them.
- The `.mjs`/`.wasm` pair carries the name "threaded" but is the one used with a single thread too.
- Alternatives that need not be served: `silero_vad_v6.onnx` (2,327,524, different weights, same interface, `silero.js:6-12`), `silero_vad_legacy.onnx`
  (1,807,522, the v4 model, the **default** if `model` is not given: `real-time-vad.js:34`), `bundle.dev.js`, `vad.worklet.bundle.dev.js`, every `.map`,
  every `ort*.js` / `ort*.mjs` bundle.
- Only if `processorType` is forced to `"ScriptProcessor"` is the worklet file not fetched (`real-time-vad.js:97-102`; "auto" picks AudioWorklet when
  `audioContext.audioWorklet` and `AudioWorkletNode` exist). It is a fallback; serving the worklet is cheap, so serve it.

## 2. Options that make everything load from one folder

```js
vad.MicVAD.new({
  model: 'v5',                                  // default is 'legacy' (real-time-vad.js:34, :60)
  baseAssetPath: '/vendor/vad/0.0.31/',         // worklet + .onnx: baseAssetPath + file (real-time-vad.js:240, :355)
  onnxWASMBasePath: '/vendor/vad/0.0.31/',      // ORT: wasmPaths (real-time-vad.js:351), used as a string prefix
  ...
})
```

- Both defaults are `"./"` (`real-time-vad.js:58-59`), resolved against the **page's** URL, not the script's. On a page at `/t/12` that is `/t/`. Always pass an absolute path.
- Both are concatenated with the file name (`baseAssetPath + workletFile`, `s + e` in ORT's `locateFile`), so each needs a **trailing slash**.
- `ort.env.wasm.wasmPaths = onnxWASMBasePath` is a string, so it acts as a prefix for both `ort-wasm-simd-threaded.mjs` and `.wasm`
  (`wasm-factory.ts:146-150, :190`). `ortConfig(ort)` (default sets `ort.env.logLevel = "error"`, `real-time-vad.js:89-91`) can set more.
- The exported `baseAssetPath` in `asset-path.js` (derived from `document.currentScript.src`) is not used by `MicVAD`; only the two options matter.

Cross-origin isolation and threads: **not needed**. `numThreads` is left unset by the VAD, and ORT sets it to 1 when `self.crossOriginIsolated` is false
(`ort/lib/backend-wasm.ts:37-50`; if a caller asks for more it warns "env.wasm.numThreads is set to N, but this will not work unless you enable crossOriginIsolated mode ... Falling back to single-threading", `wasm-factory.ts:126-143`).
With isolation (COOP/COEP) ORT would use up to 4 threads and spawn workers from the same `.mjs` (`new Worker(new URL(import.meta.url), {type:"module"})` in the glue). A 512-sample v5 frame is tiny; one thread is plenty, and COOP/COEP would break
embedding of cross-origin resources behind Access. Do not set the headers. SIMD must be supported by the browser (ORT throws "WebAssembly SIMD is not supported" otherwise; `wasm-factory.ts` simd check); iOS 16.4+ and current Chrome have it.

## 3. Detection options (defaults in 0.0.31)

`frame-processor.js:10-17` (`defaultFrameProcessorOptions`), spread into the MicVAD defaults at `real-time-vad.js:43-44`. All of them are the same for v5 and legacy.

| Option | Default | Unit | Meaning |
|---|---|---|---|
| `minSpeechMs` | **400** | ms | minimum speech: the number of frames inside the finished segment that scored >= positive threshold must reach `floor(minSpeechMs / msPerFrame)` or the segment is a `onVADMisfire`, no audio (`frame-processor.js:53, :150-156`). Counts speech frames in the whole buffer (pad and tail included), not a contiguous run. |
| `redemptionMs` | **1400** | ms | silence that ends speech: after speech, frames with probability < negative threshold are counted; at `floor(redemptionMs / msPerFrame)` of them in a row (a speech frame resets the counter, `:124-127`) the segment ends (`:138-141`) |
| `preSpeechPadMs` | **800** | ms | audio kept before the first speech frame: while not speaking the buffer is trimmed to `floor(preSpeechPadMs / msPerFrame)` frames (`:158-161`) and these frames lead the segment |
| `positiveSpeechThreshold` | **0.3** | probability 0..1 | a frame is "speech" at `isSpeech >= 0.3` (`:118`) |
| `negativeSpeechThreshold` | **0.25** | probability 0..1 | a frame counts toward the end of speech at `isSpeech < 0.25` (`:138`); validated to be between 0 and the positive one (`:23-26`) |
| `submitUserSpeechOnPause` | false | boolean | on `pause()`, finish the open segment instead of discarding it (`:84-87`) |

Frame size: not an option. `frameSamples = model === "legacy" ? 1536 : 512` (`real-time-vad.js:366`), `msPerFrame = frameSamples / 16`
(`:367`). For v5 (and v6) one frame is **512 samples at 16 kHz = 32 ms**; legacy is 1536 samples = 96 ms. The worklet resamples the microphone's native rate to 16 kHz in frames of `frameSamples` (`worklet.js:17-21`).

At v5 the defaults work out as: minSpeech floor(400/32) = 12 frames (384 ms), redemption floor(1400/32) = 43 frames (1376 ms), pre-speech pad floor(800/32) = 25 frames (800 ms).
Quantisation: every value is rounded down to whole frames of 32 ms.

Why a one-word "done" was lost: the word is likely under 12 frames at probability >= 0.3, so with `minSpeechMs: 400` the segment is a misfire. This is read from the code; it is not measured here. A starting point to try on the phone (untested, to be tuned in stage 4):
`minSpeechMs: 96` (3 frames) to 160, `redemptionMs: 500` to 700, `preSpeechPadMs: 320` to 480. Options can be changed while running with `vad.setOptions({...})`
(`real-time-vad.js:319-321`; takes the frame-processor options only).

## 4. Pause, resume, and the audio of an utterance

- `await vad.pause()` / `await vad.start()` (`real-time-vad.js:294-303`, `:267-279`). `pause()` calls `options.pauseStream(stream)`, disconnects the source node and tells the frame processor to pause, which **resets** state and discards a half-finished segment unless `submitUserSpeechOnPause: true`. `start()` when already initialised calls `options.resumeStream(stream)` and connects a **new** `MediaStreamAudioSourceNode` made from the stream it returns.
- The default `pauseStream` **stops the microphone tracks** (`:73-77`) and the default `resumeStream` asks `getUserMedia` again (`:78-88`). To keep the stream open (as the test page did): pass `pauseStream: async () => {}` and `resumeStream: async () => stream` (the same live stream), and `getStream: async () => stream`. With `audioContext: ctx` given, the detector uses that context and does not close it (`:219-222`, `:315-317`).
- `new` with `startOnLoad: false` loads everything but does not start; `start()` the first time runs `getStream`, `addModule`, creates the nodes (`:201-261`). While paused the worklet keeps posting frames but `FrameProcessor.process` returns at once when not active (`frame-processor.js:114-116`), so there is no model work.
- `await vad.destroy()` (`:304-318`): the worklet is told to stop, the model is released, the context closed only if the detector created it. It does not stop the stream's tracks when `pauseStream` is a no-op, so the page must stop them.
- Finished utterance: `onSpeechEnd(audio)` with `audio` a `Float32Array`, mono, **16,000 Hz**, samples in -1..1 (`real-time-vad.d.ts:13-17`), made by concatenating all frames in the buffer: pre-speech pad, the speech, and the whole redemption silence at the end (`frame-processor.js:150-152`), so the clip is about `preSpeechPadMs + speech + redemptionMs` long. Other callbacks: `onSpeechStart`, `onSpeechRealStart` (after `minSpeechFrames` speech frames), `onVADMisfire`, `onFrameProcessed(probs, frame)`. `vad.utils.encodeWAV(audio, format = 3, 16000, 1, 32)` writes a WAV (32-bit float by default; `format = 1`, bit depth 16 gives PCM16; `utils.js:25-72`) and `vad.utils.arrayBufferToBase64`.

## 5. What a server with `Cache-Control: no-cache, must-revalidate`, `application/wasm` for `.wasm` and `application/octet-stream` for `.onnx` would get wrong

- **Nothing breaks.** `.wasm` with `application/wasm` is what `WebAssembly.instantiateStreaming` requires (the glue falls back to ArrayBuffer instantiation with a console warning otherwise, so a wrong type is slow, not fatal). `.onnx` is read with `fetch().arrayBuffer()`, so its type is irrelevant.
- **The `.mjs` and the worklet must be served as a JavaScript type** (`text/javascript`). The glue is loaded with `import(url)`, and `addModule` loads the worklet as a module; both refuse `application/octet-stream` or `text/plain`. Python's `mimetypes` (3.12, the machine's, and Starlette 1.10 on the venv) gives `text/javascript` for `.mjs` and `.js` and `application/wasm` for `.wasm`, and nothing for `.onnx`, so `StaticFiles` would send `.onnx` as a default type, which is harmless. If the stage serves through a custom route, set the types by hand.
- With `no-cache, must-revalidate` the browser revalidates each file on every voice session start: 5 conditional requests. If the server answers an ETag/Last-Modified 304 this costs a round trip each and no download; if it answers 200 with no validators the whole 13.6 MB is fetched every time (about 5 MB if compressed). Make sure these files carry validators, or give them a longer cache time inside the versioned folder (`/vendor/vad/0.0.31/`), which is what the version in the path is for.
- The library adds no `?v=` stamp to these URLs (it concatenates names), so the page's build stamp (`api.STAMPED`) cannot reach them: the folder name is the version.
- All fetches use same-origin credentials (`fetch(..., {credentials: "same-origin"})` in the glue, default for `fetch` and `addModule`, same-origin module import), so the Access cookie goes along. The main app sets no Content-Security-Policy and no COOP/COEP (grep of `factotum/api.py`; only the OAuth consent page has a CSP), so `'wasm-unsafe-eval'` is not an issue today.
- Do not compress `.wasm` twice or serve `.wasm` with `Content-Encoding` and a wrong `Content-Length`; gzip transport encoding by a proxy is fine.

## 6. What could not be established from the packages alone

- Whether the five files actually load and run on the owner's iPhone with these paths: this is read from source, not run. (The test page loaded from jsDelivr with an extra `ort.wasm.min.js`; that the extra script is redundant follows from the bundle, but no run confirmed it.)
- Licence of the Silero model weights: neither tarball has a LICENSE file or names one for the `.onnx` (only `"license": "ISC"` / `"MIT"` in the two `package.json`; vad-web README does not mention it). Upstream Silero VAD is MIT, from memory, not verified here.
- Good values for `minSpeechMs`, `redemptionMs`, `preSpeechPadMs` and the thresholds for the owner's voice and phone: only defaults and arithmetic are known.
- v5 versus v6 quality: they differ only in weights (`silero.js:6-12`); the page's test used v5, nothing here says which is better.
- Whether iOS Safari accepts `addModule` for the worklet on the audio context shared with other audio and whether SIMD is available on the target iOS: not answerable from the packages.
- The gzip sizes are from `gzip -9` locally; what Cloudflare would serve (brotli) is not measured.
