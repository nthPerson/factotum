"""Vendor Review aloud's in-browser voice detector into factotum/web/vendor/vad/<VERSION>/ (factotum/aloud/detector.py).

    python tools/vendor_vad.py <ricky0123-vad-web-0.0.31.tgz> <onnxruntime-web-1.22.0.tgz>

The two tarballs come from `npm pack @ricky0123/vad-web@0.0.31 onnxruntime-web@1.22.0` in an empty directory (the only
network step, and not this script's). Each tarball must have the sha256 in `detector.TARBALLS`; the five files are read
from them with `tarfile` (regular members only: never extracted to disk, never a link followed), each must have the size
and sha256 in `detector.FILES`, and only then are they written, with NOTICE.txt beside them (the licences the packages
state, with each licence's text: a package's own licence file verbatim, else the standard text of the licence it
declares, said so). Nothing is written when any check fails. Prints the five checksums."""
from __future__ import annotations

import hashlib
import json
import sys
import tarfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from factotum.aloud import detector  # noqa: E402

LICENCE_TXT = "package/dist/bundle.min.js.LICENSE.txt"     # vad-web's: the banner of the ONNX Runtime Web build inlined in bundle.min.js
LICENCE_FILES = ("package/LICENSE", "package/LICENSE.md", "package/LICENSE.txt", "package/LICENCE", "package/license", "package/COPYING")

# The standard texts of the two licences the packages declare, used where a package ships no licence file of its own
# (neither 0.0.31 nor 1.22.0 does). The notice says so beside each.
ISC_TEXT = """ISC License

Copyright (c) {holder}

Permission to use, copy, modify, and/or distribute this software for any
purpose with or without fee is hereby granted, provided that the above
copyright notice and this permission notice appear in all copies.

THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES
WITH REGARD TO THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF
MERCHANTABILITY AND FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR
ANY SPECIAL, DIRECT, INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES
WHATSOEVER RESULTING FROM LOSS OF USE, DATA OR PROFITS, WHETHER IN AN
ACTION OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION, ARISING OUT OF
OR IN CONNECTION WITH THE USE OR PERFORMANCE OF THIS SOFTWARE."""

MIT_TEXT = """MIT License

Copyright (c) {holder}

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE."""

STANDARD = {"ISC": ISC_TEXT, "MIT": MIT_TEXT}
# Who each package's copyright line names when it ships no licence file: vad-web's package.json names no author, so its
# publisher (the npm scope and the GitHub account of its homepage); onnxruntime-web's files all say Microsoft Corporation
# (its package.json's author is a person at Microsoft). Silero's weights are neither package's: MIT upstream.
HOLDERS = {"@ricky0123/vad-web": "ricky0123 (https://github.com/ricky0123/vad)",
           "onnxruntime-web": "Microsoft Corporation"}
SILERO_HOLDER = "2020-present Silero Team (https://github.com/snakers4/silero-vad)"


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _member(tar: tarfile.TarFile, name: str) -> bytes:
    """The bytes of the regular member `name`; a link, a directory or a missing member is an error."""
    try:
        m = tar.getmember(name)
    except KeyError:
        raise SystemExit(f"{name} is not in the tarball") from None
    if not m.isreg():
        raise SystemExit(f"{name} is not a regular file in the tarball")
    f = tar.extractfile(m)
    if f is None:
        raise SystemExit(f"{name} cannot be read from the tarball")
    return f.read()


def licence_file(tar: tarfile.TarFile) -> str | None:
    """The package's own licence file, verbatim, when it ships one (a regular member only), else None."""
    names = set(tar.getnames())
    for n in LICENCE_FILES:
        if n in names:
            return _member(tar, n).decode("utf-8", "replace")
    return None


def _licence_block(pkg: dict, own: str | None) -> list[str]:
    name, lic = pkg.get("name"), str(pkg.get("license") or "")
    if own:
        return [f"{name} {pkg.get('version')} ships its own licence file; verbatim:", "", own.rstrip("\n")]
    text = STANDARD.get(lic)
    if text is None:
        return [f"{name} {pkg.get('version')} declares the licence {lic!r} and ships no licence file."]
    return [f"{name} {pkg.get('version')} ships no licence file; its package.json declares {lic}. The text below is the standard "
            f"{lic} text, with the copyright holder as the package names it:", "", text.format(holder=HOLDERS.get(name, name))]


def notice(vad_pkg: dict, ort_pkg: dict, banner: str, vad_own: str | None = None, ort_own: str | None = None) -> str:
    ort_repo = (ort_pkg.get("repository") or {}).get("url") if isinstance(ort_pkg.get("repository"), dict) else ort_pkg.get("repository")
    rule = "-" * 78
    return "\n".join([
        f"Review aloud's voice detector, vendored by tools/vendor_vad.py (factotum/aloud/detector.py, version {detector.VERSION}).",
        "",
        "bundle.min.js, vad.worklet.bundle.min.js, silero_vad_v5.onnx",
        f"  from {vad_pkg.get('name')} {vad_pkg.get('version')}: licence {vad_pkg.get('license')} (its package.json); {vad_pkg.get('homepage')}",
        "",
        "ort-wasm-simd-threaded.mjs, ort-wasm-simd-threaded.wasm",
        f"  from {ort_pkg.get('name')} {ort_pkg.get('version')}: licence {ort_pkg.get('license')} (its package.json, author {ort_pkg.get('author')}); {ort_repo}",
        "",
        "bundle.min.js inlines ONNX Runtime Web's wasm build; its licence banner, vad-web's dist/bundle.min.js.LICENSE.txt, verbatim:",
        "",
        banner.rstrip("\n"),
        "",
        rule,
        *_licence_block(vad_pkg, vad_own),
        "",
        rule,
        *_licence_block(ort_pkg, ort_own),
        "",
        rule,
        "Silero VAD v5 weights (silero_vad_v5.onnx), shipped inside @ricky0123/vad-web: neither package states their licence; they are",
        "MIT upstream (snakers4/silero-vad). The standard MIT text, with the holder as the upstream project names it:",
        "",
        MIT_TEXT.format(holder=SILERO_HOLDER),
        "",
    ])


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__.strip().splitlines()[2].strip(), file=sys.stderr)
        return 2
    tars = {}
    for which, p in zip(("vad-web", "onnxruntime-web"), argv):
        data = Path(p).read_bytes()
        want = detector.TARBALLS[which][1]
        if _sha(data) != want:
            raise SystemExit(f"{p}: sha256 {_sha(data)} is not {detector.TARBALLS[which][0]}'s {want}")
        tars[which] = p
    out: dict[str, bytes] = {}
    pkgs: dict[str, dict] = {}
    banner = ""
    own: dict[str, str | None] = {}
    for which, p in tars.items():
        with tarfile.open(p, "r:gz") as tar:
            pkgs[which] = json.loads(_member(tar, "package/package.json"))
            own[which] = licence_file(tar)
            if which == "vad-web":
                banner = _member(tar, LICENCE_TXT).decode("utf-8")
            for name, (src, member) in detector.SOURCES.items():
                if src != which:
                    continue
                data = _member(tar, member)
                _type, sha, size = detector.FILES[name]
                if len(data) != size or _sha(data) != sha:
                    raise SystemExit(f"{name}: {len(data)} bytes, sha256 {_sha(data)}; expected {size} bytes, {sha}")
                out[name] = data
    if set(out) != set(detector.FILES):
        raise SystemExit(f"missing: {', '.join(sorted(set(detector.FILES) - set(out)))}")
    detector.DIR.mkdir(parents=True, exist_ok=True)
    for name, data in out.items():
        (detector.DIR / name).write_bytes(data)
        print(f"{_sha(data)}  {len(data):>10}  {name}")
    (detector.DIR / "NOTICE.txt").write_text(notice(pkgs["vad-web"], pkgs["onnxruntime-web"], banner, own["vad-web"], own["onnxruntime-web"]), encoding="utf-8")
    print(f"wrote {len(out)} files and NOTICE.txt to {detector.DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
