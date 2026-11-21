"""Vendor Review aloud's in-browser voice detector into factotum/web/vendor/vad/<VERSION>/ (factotum/aloud/detector.py).

    python tools/vendor_vad.py <ricky0123-vad-web-0.0.31.tgz> <onnxruntime-web-1.22.0.tgz>

The two tarballs come from `npm pack @ricky0123/vad-web@0.0.31 onnxruntime-web@1.22.0` in an empty directory (the only
network step, and not this script's). Each tarball must have the sha256 in `detector.TARBALLS`; the five files are read
from them with `tarfile` (regular members only: never extracted to disk, never a link followed), each must have the size
and sha256 in `detector.FILES`, and only then are they written, with NOTICE.txt beside them (the licences the packages
state). Nothing is written when any check fails. Prints the five checksums."""
from __future__ import annotations

import hashlib
import json
import sys
import tarfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from factotum.aloud import detector  # noqa: E402

LICENCE_TXT = "package/dist/bundle.min.js.LICENSE.txt"     # vad-web's: the banner of the ONNX Runtime Web build inlined in bundle.min.js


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


def notice(vad_pkg: dict, ort_pkg: dict, banner: str) -> str:
    ort_repo = (ort_pkg.get("repository") or {}).get("url") if isinstance(ort_pkg.get("repository"), dict) else ort_pkg.get("repository")
    return "\n".join([
        f"Review aloud's voice detector, vendored by tools/vendor_vad.py (factotum/aloud/detector.py, version {detector.VERSION}).",
        "",
        "bundle.min.js, vad.worklet.bundle.min.js, silero_vad_v5.onnx",
        f"  from {vad_pkg.get('name')} {vad_pkg.get('version')}: licence {vad_pkg.get('license')} (its package.json); {vad_pkg.get('homepage')}",
        "",
        "ort-wasm-simd-threaded.mjs, ort-wasm-simd-threaded.wasm",
        f"  from {ort_pkg.get('name')} {ort_pkg.get('version')}: licence {ort_pkg.get('license')} (its package.json); {ort_repo}",
        "",
        "bundle.min.js inlines ONNX Runtime Web's wasm build; its licence banner, vad-web's dist/bundle.min.js.LICENSE.txt, verbatim:",
        "",
        banner.rstrip("\n"),
        "",
        "Silero VAD v5 weights (silero_vad_v5.onnx): MIT upstream (snakers4/silero-vad); neither package states it.",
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
    for which, p in tars.items():
        with tarfile.open(p, "r:gz") as tar:
            pkgs[which] = json.loads(_member(tar, "package/package.json"))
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
    (detector.DIR / "NOTICE.txt").write_text(notice(pkgs["vad-web"], pkgs["onnxruntime-web"], banner), encoding="utf-8")
    print(f"wrote {len(out)} files and NOTICE.txt to {detector.DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
