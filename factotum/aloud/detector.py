"""The in-browser voice detector Review aloud listens through (design 2026-11-20-review-aloud §5.1; research
docs/superpowers/research/2026-11-20-review-aloud/detector.md): `@ricky0123/vad-web` 0.0.31 with Silero VAD v5, and the
plain wasm build of `onnxruntime-web` 1.22.0 it loads. Five files, vendored into `factotum/web/vendor/vad/<VERSION>/` by
`tools/vendor_vad.py` from the two npm tarballs (checked against TARBALLS, each file against FILES) and served by
`GET /vendor/vad/<VERSION>/{name}` with the media type the browser demands (a module script, a worklet and
`WebAssembly.instantiateStreaming` refuse anything else) and a year's cache: the folder name is the version, so a new
version is a new folder and the page's build stamp (`api.STAMPED`) never reaches these."""
from __future__ import annotations

from pathlib import Path

VERSION = "0.0.31"
DIR = Path(__file__).resolve().parent.parent / "web" / "vendor" / "vad" / VERSION
CACHE = "private, max-age=31536000, immutable"

# The npm tarballs (`npm pack @ricky0123/vad-web@0.0.31 onnxruntime-web@1.22.0`): {which: (package@version, sha256)}.
TARBALLS = {
    "vad-web": ("@ricky0123/vad-web@0.0.31", "d1a211cf1a2ed26297da52cc08de79e75d79838a274bfc6de546feb1f828c940"),
    "onnxruntime-web": ("onnxruntime-web@1.22.0", "e293551f9d36d003e293d0f2937fee7b3dfdcef76d71d1449b55e2d4157c7aea"),
}

# {served name: (media type, sha256, bytes)}; the page asks for exactly these five, all from one folder.
FILES = {
    "bundle.min.js": ("text/javascript", "4b3f72db78dc5f65c0ba9047a9033581e15fe57810a3ac5742aca274d1702e1f", 69_345),
    "vad.worklet.bundle.min.js": ("text/javascript", "8a48fdc7429948a2fde3d29a84bb1a64c1f67b4ba578ccaa7548b7f989f06a74", 2_480),
    "silero_vad_v5.onnx": ("application/octet-stream", "2623a2953f6ff3d2c1e61740c6cdb7168133479b267dfef114a4a3cc5bdd788f", 2_327_524),
    "ort-wasm-simd-threaded.mjs": ("text/javascript", "30dd851d9c00622940500f71ddd2ff8820c5cb65270816080175b958705385a8", 20_856),
    "ort-wasm-simd-threaded.wasm": ("application/wasm", "71aef04959c5c1b6de461b6538e2058e306610034a85aad2742d0c7fd4533fe4", 11_210_254),
}

# {served name: (tarball, member path)}: where tools/vendor_vad.py takes each file from.
SOURCES = {
    "bundle.min.js": ("vad-web", "package/dist/bundle.min.js"),
    "vad.worklet.bundle.min.js": ("vad-web", "package/dist/vad.worklet.bundle.min.js"),
    "silero_vad_v5.onnx": ("vad-web", "package/dist/silero_vad_v5.onnx"),
    "ort-wasm-simd-threaded.mjs": ("onnxruntime-web", "package/dist/ort-wasm-simd-threaded.mjs"),
    "ort-wasm-simd-threaded.wasm": ("onnxruntime-web", "package/dist/ort-wasm-simd-threaded.wasm"),
}


def path(name: str) -> Path | None:
    """The vendored file served as `name`, or None for any name that is not one of FILES (a path, `..`, anything else)."""
    return DIR / name if name in FILES else None
