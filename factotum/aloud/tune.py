"""Review aloud's pauses and thresholds, from the config file (stage 5, task 2): `review.aloud.tune.<name>`, file only, read
when the service starts (a change needs a restart, not a deploy). A value that is not a number of the kind, is out of its
bounds, or is NaN / infinite is the default, so a typo never reaches the detector. The page's defaults live in `app.js`'s
`ALOUD_EAR` too (a test pins the two together); the server's in `turns` (the same)."""
from __future__ import annotations

import math

SERVER = {"low_logprob": (-1.0, -5.0, 0.0, float), "min_words": (2, 1, 6, int), "echo_guard_ms": (1500, 0, 5000, int)}      # (default, lo, hi, kind)
PAGE = {"min_speech_ms": ("minSpeechMs", 128, 32, 1000, int), "pre_speech_pad_ms": ("preSpeechPadMs", 320, 0, 1600, int),
        "redemption_ms": ("redemptionMs", 1100, 256, 3000, int), "positive_speech_threshold": ("positiveSpeechThreshold", 0.3, 0.05, 0.95, float),
        "negative_speech_threshold": ("negativeSpeechThreshold", 0.25, 0.01, 0.9, float), "short_speech_ms": ("shortSpeechMs", 1500, 0, 5000, int),
        "short_end_ms": ("shortEndMs", 500, 128, 3000, int), "echo_tail_ms": ("echoTailMs", 400, 0, 2000, int)}


def _node(cfg, name):
    node = cfg
    for part in ("review", "aloud", "tune", name):
        node = node.get(part) if isinstance(node, dict) else None
    return node


def _value(cfg, name, default, lo, hi, kind):
    """The value, or `default` for anything else YAML can hold: a bool, a string, a list, a dict, NaN, an infinity, a
    fraction for an int, a number out of bounds, and an integer too large for a float (a 309-digit one: `float()` raises
    OverflowError). Never raises: `server(cfg, "low_logprob")` is read at the top of every turn (`turns._turn`)."""
    v = _node(cfg, name)
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return default
    try:
        if kind is int:
            if isinstance(v, float) and not (math.isfinite(v) and v == int(v)):
                return default
            v = int(v)
        else:
            v = float(v)
            if not math.isfinite(v):
                return default
        return v if lo <= v <= hi else default
    except (TypeError, ValueError, ArithmeticError):
        return default


def server(cfg, name: str):
    """The server-side value named `name`, or its default."""
    default, lo, hi, kind = SERVER[name]
    return _value(cfg, name, default, lo, hi, kind)


def page(cfg) -> dict:
    """camelCase → value for all eight page values. A negative threshold at or above the positive one would throw inside the
    detector: both go back to their defaults. The page reads them from `GET /api/aloud`, which may answer after a session's
    microphone opened: the five the detector takes when it is made (min_speech_ms, pre_speech_pad_ms, redemption_ms and the
    two thresholds) then apply only from the next microphone open; the other three at once."""
    out = {camel: _value(cfg, name, d, lo, hi, kind) for name, (camel, d, lo, hi, kind) in PAGE.items()}
    if out["negativeSpeechThreshold"] >= out["positiveSpeechThreshold"]:
        out["positiveSpeechThreshold"] = PAGE["positive_speech_threshold"][1]
        out["negativeSpeechThreshold"] = PAGE["negative_speech_threshold"][1]
    return out


def in_use(cfg) -> dict:
    """name → (value, "file" | "default"), for `aloud-report`: "file" when the file names the value in force (even one equal to
    the default), else "default" (nothing, or a value refused)."""
    out = {}
    pg = page(cfg)
    for name in SERVER:
        v = server(cfg, name)
        out[name] = (v, "file" if _used(cfg, name, v) else "default")
    for name, (camel, *_rest) in PAGE.items():
        v = pg[camel]
        out[name] = (v, "file" if _used(cfg, name, v) else "default")
    return out


def _used(cfg, name, v) -> bool:
    raw = _node(cfg, name)
    try:
        return not isinstance(raw, bool) and isinstance(raw, (int, float)) and raw == v
    except (TypeError, ValueError, ArithmeticError):
        return False


NOT_READ_SHOWN, NOT_READ_CHARS = 10, 40      # names listed, characters of each


def not_read(cfg) -> dict:
    """The names under `review.aloud.tune` that are neither in SERVER nor PAGE (a misspelt key is otherwise ignored without a
    word, M5): {"names": the first NOT_READ_SHOWN in sorted order, each one line of at most NOT_READ_CHARS characters, "more":
    how many beyond those}. Names only, never values."""
    node = cfg
    for part in ("review", "aloud", "tune"):
        node = node.get(part) if isinstance(node, dict) else None
    if not isinstance(node, dict):
        return {"names": [], "more": 0}
    bad = sorted({" ".join(str(k).split())[:NOT_READ_CHARS] for k in node if k not in SERVER and k not in PAGE})
    return {"names": bad[:NOT_READ_SHOWN], "more": max(len(bad) - NOT_READ_SHOWN, 0)}
