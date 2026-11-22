"""Review aloud's keeper (stage 5, task 4): while a session is live and did something in the last `speech.keep_warm_s` seconds
(a start, a reading, a `said`, a turn: what moves `aloud_sessions.last_at`), the speech workers' idle clocks are restarted
(`speech.Worker.touch`, which never starts a worker and never waits), so a pause in the middle of a session does not unload
the reading voice and the next clip does not pay its start (about 3.8 s measured).

The bound: the last touch comes at most `keep_warm_s` after the session's last activity, and a worker goes `speech.idle_s`
after its last touch or call, so a paused session holds the GPU at most `keep_warm_s + speech.idle_s` (15 + 5 minutes by
default); a session quiet `session.STALE_S` is not live any more and nothing is kept. One daemon thread, begun by a session's
start and ended when no session is live or a look fails, or for good by `stop` (the service's shutdown). Each look is on a connection of its
own, closed in `finally`; nothing here takes `commit_lock` or writes."""
from __future__ import annotations

import math
import sys
import threading
from datetime import datetime, timezone

from .. import config as C
from ..db import connect
from . import session

TICK_S = 30
KEEP_WARM_S = 900             # file-only speech.keep_warm_s: 0 = off; bounds 0 .. session.STALE_S (1800); anything else 900


def keep_warm_s(cfg) -> int:
    """The file-only `speech.keep_warm_s` in whole seconds: a number from 0 (off) to `session.STALE_S`, else KEEP_WARM_S
    (a bool, a string, NaN, a fraction, out of bounds)."""
    v = C.get(cfg or {}, "speech.keep_warm_s", KEEP_WARM_S)
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return KEEP_WARM_S
    if isinstance(v, float) and not (math.isfinite(v) and v == int(v)):
        return KEEP_WARM_S
    v = int(v)
    return v if 0 <= v <= session.STALE_S else KEEP_WARM_S


def _age_s(at) -> float | None:
    try:
        t = datetime.fromisoformat(str(at))
    except (TypeError, ValueError):
        return None
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - t).total_seconds()


class Keeper:
    """`app.state.keeper`. `workers_fn()` -> the workers as they are now ([voice or None, ear or None]); `cfg_fn()` the
    effective config, read on a connection of its own."""

    def __init__(self, db: str, workers_fn, cfg_fn, *, tick_s: float = TICK_S):
        self.db = str(db)
        self.workers_fn, self.cfg_fn = workers_fn, cfg_fn
        self.tick_s = float(tick_s)
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._kick = False

    def begin(self) -> None:
        """The thread runs (started when none does; idempotent). Nothing after `stop`."""
        with self._lock:
            if self._stop.is_set():
                return
            self._kick = True                                    # a loop about to end on "nothing live" looks once more
            if self._thread is not None and self._thread.is_alive():
                return
            self._thread = threading.Thread(target=self._loop, daemon=True, name="aloud-keeper")
            self._thread.start()

    def tick(self) -> bool:
        """One look: False when no session is live (the loop ends). When the live session's last activity is less than
        `keep_warm_s` old, each worker that exists has its idle clock restarted; none is ever started."""
        cfg = self.cfg_fn()
        c = connect(self.db)
        try:
            lv = session.live(c)
            if lv is None:
                return False
            r = c.execute("SELECT last_at FROM aloud_sessions WHERE id = ?", (lv["id"],)).fetchone()
        finally:
            c.close()
        keep = keep_warm_s(cfg)
        age = _age_s(r[0]) if r is not None else None
        if keep > 0 and age is not None and age < keep:
            for w in self.workers_fn() or []:
                touch = getattr(w, "touch", None)
                if callable(touch):
                    touch()
        return True

    def _loop(self) -> None:
        me = threading.current_thread()
        try:
            while not self._stop.is_set():
                with self._lock:
                    self._kick = False
                try:
                    on = self.tick()
                except Exception as e:                           # noqa: BLE001: a look that fails ends the loop; the next start begins it again
                    print(f"factotum: Review aloud's keeper: {type(e).__name__}: {e}", file=sys.stderr)
                    on = None
                if not on:
                    # Decide to end and clear `_thread` in ONE lock hold: a begin() after this release sees no thread and
                    # starts one; one before it set the kick, and the loop looks once more.
                    with self._lock:
                        if not self._kick:
                            if self._thread is me:
                                self._thread = None
                            return
                    continue
                self._stop.wait(self.tick_s)
        finally:
            with self._lock:
                if self._thread is me:
                    self._thread = None

    def stop(self) -> None:
        """For good: the thread ends within `tick_s` (at once unless a look is under way). Never raises."""
        try:
            self._stop.set()
            with self._lock:
                t = self._thread
            if t is not None and t is not threading.current_thread():
                t.join(min(self.tick_s, 2.0))
        except Exception as e:                                   # noqa: BLE001
            print(f"factotum: Review aloud's keeper did not stop cleanly: {e}", file=sys.stderr)
