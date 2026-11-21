"""Review aloud's speech environment: where it lives and whether it can run. Reads the file system only and
starts no process; the worker (`worker.py`) runs under the speech environment's own Python, never this one."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Protocol

from .. import config as C

HOME = "~/.local/share/factotum-speech"
WORKER = Path(__file__).with_name("worker.py")
MODEL_FILES = {"fp32": "kokoro-v1.0.onnx", "int8": "kokoro-v1.0.int8.onnx", "voices": "voices-v1.0.bin"}


def _key(cfg: dict, name: str, default):
    return C.get(cfg, f"speech.{name}", default)


def paths(cfg: dict) -> dict[str, Path]:
    home = Path(os.path.expanduser(_key(cfg, "home", "") or HOME))
    python = _key(cfg, "python", "")
    models = _key(cfg, "models", "")
    return {"home": home,
            "python": Path(os.path.expanduser(python)) if python else home / "venv/bin/python",
            "kokoro": Path(os.path.expanduser(models)) if models else home / "models/kokoro"}


def ready(cfg: dict) -> str | None:
    p = paths(cfg)
    if not (p["python"].is_file() and os.access(p["python"], os.X_OK)):
        return f"Speech is not installed: there is no Python at {p['python']} (docs/SETUP.md §23)."
    k = p["kokoro"]
    voices, fp32, int8 = (k / MODEL_FILES[n] for n in ("voices", "fp32", "int8"))
    if not voices.is_file():
        return f"The reading voice's model is missing: {voices} (docs/SETUP.md §23)."
    if not (fp32.is_file() or int8.is_file()):
        return f"The reading voice's model is missing: {fp32} (docs/SETUP.md §23)."
    return None


def worker_command(cfg: dict, engine: str = "kokoro") -> list[str]:
    p = paths(cfg)
    return [str(p["python"]), "-I", str(WORKER), "--engine", engine, "--models", str(p["kokoro"]),
            "--device", str(_key(cfg, "device", "auto")), "--threads", str(_key(cfg, "cpu_threads", 6))]


class Ear(Protocol):
    """Declared for stage 3; nothing implements it here."""
    def hear(self, pcm16: bytes, rate: int, hints: list[str]) -> tuple[str, dict]: ...
