"""Review aloud's sound clips (design 2026-11-20-review-aloud): an item of the pass as ordered sentences, each sentence in
one voice one clip, made once and kept in memory.

`parts` takes the server's own words for an item (`spoken` on the View: `say`, `basis`, `question`), each through
`review_mcp.speakable` (the last guard on anything said), and `sentences` splits `say` and `basis` so the first sound
comes after one sentence is made, not the whole item. A clip's id is the hash of the voice and the text, so one sentence
in one voice is made once and the next item's clips, asked for ahead, are found by the same id. `Clips` keeps the newest
`cap` in memory for the process's life (a clip of 15 s is about 0.7 MB) and makes them one at a time, in request order,
on one daemon thread; a failed clip is made again when it is requested again. A failure `is_fatal` says is the reading
voice's own (it hung, died, could not start) fails every clip still queued with the same sentence, so the next request
starts a fresh worker at once instead of waiting a timeout per queued clip. Nothing here touches the database."""
from __future__ import annotations

import contextlib
import collections
import hashlib
import re
import threading
import time
from typing import Callable

from ..review_mcp import speakable

MAX_CHARS = 600                          # one clip's text; the worker takes at most 1,000
ABBREV = ("dr.", "mr.", "mrs.", "ms.", "st.", "e.g.", "i.e.", "vs.")
_QUOTED = re.compile(r"“[^“”]*”")        # a quotation, its close found; an open “ with no close quotes nothing
_CLOSERS = "”\""
_IDLE_S = 1.0                            # the making thread waits this long for more before it ends
DROPPED = "Review aloud stopped before this sentence was made."


def _cut(piece: str) -> str:
    """At most MAX_CHARS, cut on a word (a single word longer than that is cut where it stands)."""
    if len(piece) <= MAX_CHARS:
        return piece
    head = piece[:MAX_CHARS]
    if piece[MAX_CHARS] != " " and " " in head:
        head = head[:head.rindex(" ")]
    return head.rstrip()


def _abbrev_before(text: str, end: int) -> bool:
    """text[:end] ends with one of ABBREV as a word of its own."""
    low = text[:end].lower()
    for a in ABBREV:
        if low.endswith(a):
            at = end - len(a)
            if at == 0 or not text[at - 1].isalnum():
                return True
    return False


def sentences(text: str) -> list[str]:
    """`text` as sentences: a break after `.`, `?` or `!` (and a closing ” or ") followed by a space, never inside “…”
    and never after a title or abbreviation (ABBREV). Spaces are made one; a piece over MAX_CHARS is cut on a word."""
    text = " ".join(str(text or "").split())
    if not text:
        return []
    inside = [False] * len(text)
    for m in _QUOTED.finditer(text):
        for i in range(m.start() + 1, m.end() - 1):
            inside[i] = True
    out, start, i, n = [], 0, 0, len(text)
    while i < n:
        if text[i] in ".?!" and not inside[i]:
            j = i + 1
            while j < n and text[j] in _CLOSERS:
                j += 1
            if j < n and text[j] == " " and not (text[i] == "." and _abbrev_before(text, i + 1)):
                out.append(text[start:j])
                start, i = j + 1, j + 1
                continue
        i += 1
    if start < n:
        out.append(text[start:])
    return [_cut(p.strip()) for p in out if p.strip()]


def parts(entry: dict | None) -> list[tuple[str, str]]:
    """[(part, text)] in the order they are said: `say`'s sentences, `basis`'s, then `question` whole. Each text has been
    through `speakable` and is at most MAX_CHARS; an empty part is left out. `say` and `basis` are cleaned with a wide cap
    (4 × MAX_CHARS) before they are split, so a long one is said to its end in pieces, not cut at MAX_CHARS."""
    sp = (entry or {}).get("spoken") or {}
    out: list[tuple[str, str]] = []
    for part in ("say", "basis"):
        out += [(part, s) for s in sentences(speakable(sp.get(part) or "", 4 * MAX_CHARS))]
    q = speakable(sp.get("question") or "", MAX_CHARS)
    if q:
        out.append(("question", q))
    return out


def reply_parts(texts: list[str]) -> list[tuple[str, str]]:
    """[("reply", sentence)] of a turn's reply (`turns.take`'s `reply`, the server's own sentences) in the order they are
    said: each text through `speakable` with the wide cap, as `parts` cleans `say`, then split into sentences of at most
    MAX_CHARS. An empty text is left out."""
    out: list[tuple[str, str]] = []
    for t in texts or []:
        if isinstance(t, str):
            out += [("reply", s) for s in sentences(speakable(t, 4 * MAX_CHARS))]
    return out


CLIP_TYPES = {"wav": "audio/wav", "mp3": "audio/mpeg"}
MP3_FELL_BACK = "MP3 could not be made here, so clips are sent as WAV: {why}"   # GET /api/aloud's `error`, once, never per clip


def clip_id(voice: str, fmt: str, text: str) -> str:
    """The hash covers the format: a clip made as WAV is never served as MP3."""
    return hashlib.sha256(f"{voice}\n{fmt}\n{text}".encode("utf-8")).hexdigest()[:24]


class ClipFailed(Exception):
    """The clip could not be made: the reading voice's sentence."""


class Clips:
    """Clips in memory, made one at a time in request order by one daemon thread. `make(text, voice) -> WAV bytes` may
    take as long as the reading voice's own deadline; `get` waits with a deadline of its own. `is_fatal(error)` is true for
    an error that is the maker's own failure rather than this clip's: it fails every clip still queued. Safe from several
    threads."""

    def __init__(self, make: Callable[..., bytes], cap: int = 64, is_fatal: Callable[[Exception], bool] | None = None,
                 fmt: Callable[[], str] | None = None):
        self._make = make
        self._fmt = fmt                     # read when a clip is requested; None: WAV, and `make(text, voice)` as before
        self._is_fatal = is_fatal
        self.cap = max(int(cap), 1)
        self._cond = threading.Condition()
        self._clips: collections.OrderedDict[str, dict] = collections.OrderedDict()   # oldest first
        self._queue: collections.deque[str] = collections.deque()
        self._front: set[str] = set()       # queued ids asked for `front` (a Claude reply's sentences), in the queue's lead
        self._thread: threading.Thread | None = None
        self.mp3_error: str | None = None   # MP3_FELL_BACK with the newest MP3 failure; cleared by the next MP3 made

    def request(self, texts: list[str], voice: str, front: bool = False) -> list[str]:
        """The ids of `texts` in `voice`, in order; the ones not made yet (or failed) queued behind what is queued, or with
        `front` (B6: a Claude reply's sentence, which he waits for) ahead of everything but the front clips queued before
        them, so an item's clips made ahead never delay a reply and a reply's sentences keep their order."""
        ids = []
        fmt = "mp3" if self._fmt is not None and self._fmt() == "mp3" else "wav"
        with self._cond:
            for t in texts:
                cid = clip_id(voice, fmt, t)
                c = self._clips.get(cid)
                if c is None or c["state"] == "failed":
                    self._clips[cid] = {"text": t, "voice": voice, "fmt": fmt, "state": "queued", "wav": None, "error": None}
                    if front:
                        self._to_front(cid)
                    else:
                        self._queue.append(cid)
                elif front and c["state"] == "queued" and cid not in self._front:
                    with contextlib.suppress(ValueError):
                        self._queue.remove(cid)
                    self._to_front(cid)
                self._clips.move_to_end(cid)
                ids.append(cid)
            self._trim()
            if self._queue and (self._thread is None or not self._thread.is_alive()):
                self._thread = threading.Thread(target=self._run, daemon=True, name="aloud-clips")
                self._thread.start()
            self._cond.notify_all()
        return ids

    def get(self, clip_id: str, timeout_s: float = 30.0) -> bytes:
        """The clip's audio (WAV or MP3, `fmt_of`) once made: KeyError for an id the store does not hold, ClipFailed when it could not be made,
        TimeoutError when it is not made within `timeout_s`."""
        deadline = time.monotonic() + timeout_s
        with self._cond:
            c = self._clips.get(clip_id)
            if c is None:
                raise KeyError(clip_id)
            while c["state"] in ("queued", "making"):
                left = deadline - time.monotonic()
                if left <= 0:
                    raise TimeoutError(clip_id)
                self._cond.wait(left)
            if c["state"] == "failed":
                raise ClipFailed(c["error"])
            return c["wav"]

    def fmt_of(self, clip_id: str) -> str:
        """The clip's format ("wav" | "mp3"): the one it was asked in, or "wav" once an MP3 that could not be made fell back
        (S5); KeyError for an id the store does not hold."""
        with self._cond:
            return self._clips[clip_id]["fmt"]

    def clear_queue(self) -> None:
        """Drop every clip that is only queued (Review aloud stopped): it leaves the store and a get waiting on it fails
        with DROPPED; the one being made is made and kept."""
        with self._cond:
            self._front.clear()
            while self._queue:
                cid = self._queue.popleft()
                c = self._clips.get(cid)
                if c is not None and c["state"] == "queued":
                    del self._clips[cid]
                    c.update(state="failed", error=DROPPED)
            self._cond.notify_all()

    def drain(self, timeout_s: float = 30.0) -> bool:
        """Wait until nothing is queued or being made: True, or False when `timeout_s` passed first."""
        deadline = time.monotonic() + timeout_s
        with self._cond:
            while self._queue or any(c["state"] == "making" for c in self._clips.values()):
                left = deadline - time.monotonic()
                if left <= 0:
                    return False
                self._cond.wait(left)
            return True

    # --- inside the condition's lock ----------------------------------------------------------------------------

    def _to_front(self, cid: str) -> None:
        at = 0
        while at < len(self._queue) and self._queue[at] in self._front:
            at += 1
        self._queue.insert(at, cid)
        self._front.add(cid)

    def _trim(self) -> None:
        """The newest `cap`: the oldest made or failed clips go; one queued or being made stays until it is done."""
        over = len(self._clips) - self.cap
        if over <= 0:
            return
        for cid in [k for k, c in self._clips.items() if c["state"] in ("ready", "failed")][:over]:
            del self._clips[cid]

    # --- the making thread ------------------------------------------------------------------------------------

    def _run(self) -> None:
        while True:
            with self._cond:
                if not self._queue:
                    self._cond.wait(_IDLE_S)
                if not self._queue:
                    if self._thread is threading.current_thread():
                        self._thread = None
                    return
                cid = self._queue.popleft()
                self._front.discard(cid)
                c = self._clips.get(cid)
                if c is None or c["state"] != "queued":
                    continue
                c["state"] = "making"
            fatal = False
            fmt = c["fmt"]
            try:
                wav, err = (self._make(c["text"], c["voice"]) if self._fmt is None
                            else self._make(c["text"], c["voice"], fmt)), None
                if not wav:
                    wav, err = None, "the reading voice answered without a sound"
            except Exception as e:                      # the reading voice's sentence, or whatever went wrong
                wav, err = None, str(e) or type(e).__name__
                fatal = bool(self._is_fatal and self._is_fatal(e))
            if fmt == "mp3" and not fatal:
                if err is None:
                    self.mp3_error = None
                else:                                   # S5: this clip falls back to WAV (its id still covers the format asked;
                    first = err                         # `fmt_of` answers what was made, so the type is right); said once
                    try:
                        wav, err = self._make(c["text"], c["voice"], "wav"), None
                        if not wav:
                            wav, err = None, "the reading voice answered without a sound"
                    except Exception as e:              # noqa: BLE001: as above
                        wav, err = None, str(e) or type(e).__name__
                        fatal = bool(self._is_fatal and self._is_fatal(e))
                    if err is None:                     # the WAV made: the fault was the MP3 encoding (N2)
                        fmt = "wav"
                        self.mp3_error = MP3_FELL_BACK.format(why=" ".join(first.split())[:200])
                    elif not fatal:
                        err = first                     # the clip's own failure, as before the fallback: mp3_error untouched
            with self._cond:
                c.update(state="ready" if err is None else "failed", wav=wav, error=err, fmt=fmt)
                if fatal:                               # the maker itself failed: what waits behind fails with it
                    self._front.clear()
                    while self._queue:
                        q = self._clips.get(self._queue.popleft())
                        if q is not None and q["state"] == "queued":
                            q.update(state="failed", error=err)
                self._trim()
                self._cond.notify_all()
