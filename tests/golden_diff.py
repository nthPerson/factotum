"""A mechanical diff of two golden recordings (the assistant, stage 2A, Task 1): what changed between an old recording and a
new one, step by step and path by path, so a re-recording can be shown to differ only by what a rule allows (Task 4: the
tools' renames and the new columns).

A golden file is JSON Lines: a header ({"recorded_at", "steps"}), then one step per line. A value that is what it was in
the step before may be written as SAME, at the top of a step (tests/golden/review_said.json's `tray`) or inside its
`tables` (tests/golden/review_walk.json, as `review_parity.load_golden` reads it); `lines_of` puts every one back.

`diff` pairs the steps by place and walks both, dicts by key and lists by index: (n, call, path, old, new) for every leaf
that differs, MISSING for a key or an index on one side only, path "<step>" for a step only in one recording. `outside`
keeps the differences a rule does not accept. A step only in one recording shifts every later pair: a removed or added step
is seen as differences at every later place (pairing by place is right for a re-recording of the same script).

How a path is written: from the top of the step, with NO leading dot; a dict key is joined with a dot, a list index is
written in square brackets right after what holds it; the path of a top-level value is just its key. `n` and `call` are
the step's own (the old recording's), whatever the path. Three examples:
    "call"                        the step's call itself (a renamed call: old "say typed 'keep'", new "...")
    "answer.row.walk_id"          a key under answer.row (MISSING on the side that lacks it)
    "claude.sentences[2]"         the third sentence of a Claude turn's reply
and "tables.tray[0].entry.op" (a list of dicts in a dict). A rule given to `outside` compares paths in exactly this form:
`path == "call"`, `path.startswith("answer.row.")`, never ".call" or ".answer.row.<c>"."""
from __future__ import annotations

import json

SAME = "<same as the step before>"
MISSING = "<missing>"


def lines_of(text: str) -> list[dict]:
    """The steps of a golden file's text (its header line left out), every SAME put back from the step before: a top-level
    value, or a value inside the step's `tables` (as review_parity.load_golden does)."""
    rows = [x for x in text.split("\n") if x.strip()]
    out, prev = [], {}
    for x in rows[1:]:
        s = json.loads(x)
        for k, v in list(s.items()):
            if v == SAME:
                s[k] = prev[k]
        if isinstance(s.get("tables"), dict):
            pt = prev.get("tables") or {}
            s["tables"] = {k: pt[k] if v == SAME else v for k, v in s["tables"].items()}
        prev = s
        out.append(s)
    return out


def _path(base: str, key) -> str:
    if isinstance(key, int):
        return f"{base}[{key}]"
    return f"{base}.{key}" if base else str(key)


def _walk(n, call, path: str, a, b, out: list) -> None:
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b), key=str):
            _walk(n, call, _path(path, k), a[k] if k in a else MISSING, b[k] if k in b else MISSING, out)
        return
    if isinstance(a, list) and isinstance(b, list):
        for i in range(max(len(a), len(b))):
            _walk(n, call, _path(path, i), a[i] if i < len(a) else MISSING, b[i] if i < len(b) else MISSING, out)
        return
    if a != b or type(a) is not type(b):
        out.append((n, call, path, a, b))


def diff(old: list[dict], new: list[dict]) -> list[tuple[int, str, str, object, object]]:
    """Every difference between two recordings' steps: (n, call, json path, old, new), MISSING for an absent key or index,
    path "<step>" (with the whole step) for a step only in one. `n` and `call` are the old step's (the new one's when only
    it has that place)."""
    out: list = []
    for i in range(max(len(old), len(new))):
        a = old[i] if i < len(old) else None
        b = new[i] if i < len(new) else None
        ref = a if a is not None else b
        n, call = ref.get("n", i + 1), ref.get("call")
        if a is None or b is None:
            out.append((n, call, "<step>", MISSING if a is None else a, MISSING if b is None else b))
            continue
        _walk(n, call, "", a, b, out)
    return out


def outside(diffs: list, allowed) -> list:
    """The differences `allowed(n, call, path, old, new)` does not accept."""
    return [d for d in diffs if not allowed(*d)]
