"""Review aloud's speech environment: where it lives, whether it can run, and the client that talks to its worker.

`paths`, `ready`, `ear_ready` and `voice_names` read the file system only and start no process. A `Worker` starts a worker
process (`worker.py`) under the speech environment's own Python, never this one, with an environment of its own (no secret
of the service's), and speaks its JSON-lines protocol: one call at a time, every wait with a deadline (a long clip's write
too), a dead worker replaced by the next call, an idle one stopped. `Voice` is the reading voice's (speak), `Ear` the
listening model's (hear): two processes, so a hear never waits behind a clip being made and a crash takes only one."""
from __future__ import annotations

import base64
import collections
import json
import math
import os
import queue
import signal
import subprocess
import threading
import time
import zipfile
from pathlib import Path
from typing import NamedTuple

from .. import config as C
from .worker import EAR_RATE, MAX_PCM                           # the ear's rate and longest clip, as the worker checks them

HOME = "~/.local/share/factotum-speech"
WORKER = Path(__file__).with_name("worker.py")
MODEL_FILES = {"fp32": "kokoro-v1.0.onnx", "int8": "kokoro-v1.0.int8.onnx", "voices": "voices-v1.0.bin"}
IDLE_S, CPU_THREADS = 300, 6
FILE_DEFAULTS = {"home": "", "python": "", "models": "", "device": "auto", "cpu_threads": CPU_THREADS, "idle_s": IDLE_S,
                 "ear_model": "large-v3-turbo", "ear_cpu_model": "small.en",
                 "clip_format": "wav", "keep_warm_s": 900}
EAR_REPOS = {"large-v3-turbo": "mobiuslabsgmbh/faster-whisper-large-v3-turbo", "small.en": "Systran/faster-whisper-small.en"}
#   the file-only speech.* keys as the code reads them when absent; the three YAML files carry the same values (a test)
ENV_KEPT = ("PATH", "HOME")                                     # all the worker inherits; the rest is ENV_SET
ENV_SET = {"LANG": "C.UTF-8", "HF_HUB_OFFLINE": "1", "HF_HUB_DISABLE_TELEMETRY": "1"}
STOP_GRACE_S = 3                                                # after quit, then kill
KILL_WAIT_S = 2                                                 # for a killed worker to be reaped
JOIN_S = 1                                                      # for both reader threads to end after the kill
TAIL = 20                                                       # stderr lines kept
INLINE_WRITE = 4096                                             # a request line longer than this is written on a thread of its own
EAR_CALL_S = 15                                                 # a hear's deadline (a 30 s clip on the CPU model is the slow one)


def _key(cfg: dict, name: str, default):
    return C.get(cfg, f"speech.{name}", default)


def _text(cfg: dict, name: str) -> str:
    """A path key; anything but a string (a number, a list) is unset."""
    v = _key(cfg, name, FILE_DEFAULTS[name])
    return v if isinstance(v, str) else ""


def clip_format(cfg: dict) -> str:
    """The file-only `speech.clip_format`: "mp3", else "wav" (anything else is WAV)."""
    return "mp3" if _key(cfg, "clip_format", FILE_DEFAULTS["clip_format"]) == "mp3" else "wav"


def _positive(cfg: dict, name: str, default, kind=float):
    """A number key; anything but a positive number (a string, a bool, 0) is its default."""
    v = _key(cfg, name, default)
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v <= 0 or (kind is int and int(v) < 1):
        return default
    return kind(v)


def paths(cfg: dict) -> dict[str, Path]:
    home = Path(os.path.expanduser(_text(cfg, "home") or HOME))
    python, models = _text(cfg, "python"), _text(cfg, "models")
    return {"home": home,
            "python": Path(os.path.expanduser(python)) if python else home / "venv/bin/python",
            "kokoro": Path(os.path.expanduser(models)) if models else home / "models/kokoro"}


def ready(cfg: dict) -> str | None:
    """None when the worker can be started, else one sentence for what is missing. Never raises."""
    try:
        p = paths(cfg)
        if not (p["python"].is_file() and os.access(p["python"], os.X_OK)):
            return f"Speech is not installed: there is no Python at {p['python']} (docs/SETUP.md §23)."
        k = p["kokoro"]
        voices, fp32, int8 = (k / MODEL_FILES[n] for n in ("voices", "fp32", "int8"))
        if not voices.is_file():
            return f"The reading voice's model is missing: {voices} (docs/SETUP.md §23)."
        if not (fp32.is_file() or int8.is_file()):
            return f"The reading voice's model is missing: {fp32} (docs/SETUP.md §23)."
    except OSError as e:
        return f"Speech could not be checked: {e}."
    return None


def voice_names(cfg: dict) -> list[str]:
    """The reading voices the installed model offers, read from its voices file with no worker (2026-11-21: asking the
    worker loaded the model on every visit to Settings). The file is a zip archive of `<name>.npy` members; the names,
    sorted. Never raises: a missing or unreadable file, or one that is not a zip, gives []."""
    try:
        with zipfile.ZipFile(paths(cfg)["kokoro"] / MODEL_FILES["voices"]) as z:
            names = z.namelist()
    except (OSError, ValueError, zipfile.BadZipFile, RuntimeError):
        return []
    return sorted({n[:-4] for n in names if n.endswith(".npy") and "/" not in n and len(n) > 4})


def ear_dir(cfg: dict, name: str) -> Path:
    """Where the listening model `name` sits in the Hugging Face cache: <home>/models/hf/hub/models--<org>--<name> for a known
    name or an "org/name"; any other name is a path."""
    repo = EAR_REPOS.get(name) or (name if name.count("/") == 1 and not name.startswith(("/", ".", "~")) else None)
    if repo is None:
        return Path(os.path.expanduser(name))
    return paths(cfg)["home"] / "models/hf/hub" / ("models--" + repo.replace("/", "--"))


def ear_ready(cfg: dict) -> str | None:
    """None when the listening model can be loaded, else one sentence for what is missing. Never raises."""
    why = ready(cfg)
    if why:
        return why
    try:
        big, small = (ear_dir(cfg, _text(cfg, k) or FILE_DEFAULTS[k]) for k in ("ear_model", "ear_cpu_model"))
        if not (big.is_dir() or small.is_dir()):
            return f"The listening model is missing: {big} (docs/SETUP.md §23)."
    except OSError as e:
        return f"Speech could not be checked: {e}."
    return None


def cuda_libs(cfg: dict) -> list[str]:
    """The speech environment's nvidia/*/lib directories (the GPU libraries its pip packages bring), sorted."""
    venv = paths(cfg)["python"].parent.parent
    return sorted(str(d) for d in venv.glob("lib/python3*/site-packages/nvidia/*/lib") if d.is_dir())


def worker_command(cfg: dict, engine: str = "kokoro") -> list[str]:
    p = paths(cfg)
    cmd = [str(p["python"]), "-I", str(WORKER), "--engine", engine, "--models", str(p["kokoro"]),
           "--device", str(_key(cfg, "device", FILE_DEFAULTS["device"])),
           "--threads", str(_positive(cfg, "cpu_threads", FILE_DEFAULTS["cpu_threads"], int))]
    if engine == "whisper":
        cmd[cmd.index("--models") + 1] = str(p["home"] / "models/hf")
        cmd += ["--ear-model", _text(cfg, "ear_model") or FILE_DEFAULTS["ear_model"],
                "--cpu-ear-model", _text(cfg, "ear_cpu_model") or FILE_DEFAULTS["ear_cpu_model"]]
    return cmd


class SpeechError(Exception):
    """Why the reading voice could not answer, in one sentence."""


class Refused(SpeechError):
    """The worker is fine and refused this one request (an unknown voice, an answer without a sound): never `last_error`."""


def _secs(s: float) -> str:
    return f"{s:g}"


def worker_env(extra: dict | None = None) -> dict[str, str]:
    """The worker's whole environment: PATH and HOME, the fixed ENV_SET and `extra`. The service's secrets never reach it."""
    env = {k: os.environ[k] for k in ENV_KEPT if os.environ.get(k)}
    env.update(ENV_SET)
    env.update(extra or {})
    return env


def ear_env(cfg: dict) -> dict[str, str]:
    """The listening worker's environment: the reading one's, the model cache, and the GPU libraries when the environment has them."""
    extra = {"HF_HOME": str(paths(cfg)["home"] / "models/hf")}
    libs = cuda_libs(cfg)
    if libs:
        extra["LD_LIBRARY_PATH"] = ":".join(libs)
    return worker_env(extra)


def resample(pcm16: bytes, src: int, dst: int) -> bytes:
    """Mono PCM16 little-endian from `src` Hz to `dst` Hz, by linear interpolation; the standard library only. A last odd
    byte is dropped. ValueError for a rate that is not a positive whole number."""
    import array
    import sys
    for r in (src, dst):
        if isinstance(r, bool) or not isinstance(r, int) or r <= 0:
            raise ValueError(f"not a sample rate: {r!r}")
    a = array.array("h")
    a.frombytes(pcm16[:len(pcm16) - len(pcm16) % 2])
    if src == dst or not a:
        return bytes(a.tobytes())
    if sys.byteorder == "big":
        a.byteswap()
    n, last, step = len(a) * dst // src, len(a) - 1, src / dst
    out = array.array("h", bytes(2 * n))
    for i in range(n):
        x = i * step
        j = int(x)
        b = a[j + 1] if j < last else a[j]
        out[i] = round(a[j] + (b - a[j]) * (x - j))
    if sys.byteorder == "big":
        out.byteswap()
    return out.tobytes()


class _Worker:
    """One worker process, its stdout lines on a queue (None at the end) and the last TAIL stderr lines."""

    def __init__(self, cmd: list[str], env: dict[str, str], who: str):
        self.who = who
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     env=env, text=True, encoding="utf-8", errors="replace", bufsize=1,
                                     close_fds=True, start_new_session=True)     # its own group: a kill takes its children
        self.writer: threading.Thread | None = None                 # a long line's write, while it lasts
        self.lines: queue.Queue = queue.Queue()
        self.tail: collections.deque = collections.deque(maxlen=TAIL)
        self.readers = [threading.Thread(target=self._out, daemon=True, name="speech-out"),
                        threading.Thread(target=self._err, daemon=True, name="speech-err")]
        for t in self.readers:
            t.start()

    def _out(self) -> None:
        try:
            for line in self.proc.stdout:
                self.lines.put(line)
        except (OSError, ValueError):
            pass
        finally:
            self.lines.put(None)

    def _err(self) -> None:
        try:
            for line in self.proc.stderr:
                if line.strip():
                    self.tail.append(" ".join(line.split())[:300])
        except (OSError, ValueError):
            pass

    @property
    def alive(self) -> bool:
        return self.proc.poll() is None

    def _write(self, data: str) -> None:
        self.proc.stdin.write(data)
        self.proc.stdin.flush()

    def send(self, obj: dict, deadline: float | None = None) -> bool:
        """One request line. A short one is written here (it fits the pipe's buffer, which is empty between calls); a
        longer one (a clip: up to 1.3 MB of base64) on a thread, waited for until `deadline`: False when it passed with
        the write still blocked (a worker that does not read; the caller kills the group, which ends the write).
        OSError or ValueError when the pipe is gone."""
        data = json.dumps(obj) + "\n"
        if deadline is None or len(data) <= INLINE_WRITE:
            self._write(data)
            return True
        box: list = []

        def go():
            try:
                self._write(data)
                box.append(None)
            except BaseException as e:  # noqa: BLE001 - handed to the caller's thread
                box.append(e)
        t = threading.Thread(target=go, daemon=True, name="speech-in")
        self.writer = t
        t.start()
        t.join(timeout=max(deadline - time.monotonic(), 0.001))
        if t.is_alive():
            return False
        self.writer = None
        if box and box[0] is not None:
            raise box[0]
        return True

    def line(self, deadline: float):
        """The next stdout line as a dict; "timeout" when the deadline passes, None when the worker has ended."""
        wait = deadline - time.monotonic()
        if wait <= 0:
            return "timeout"
        try:
            raw = self.lines.get(timeout=wait)
        except queue.Empty:
            return "timeout"
        if raw is None:
            return None
        try:
            obj = json.loads(raw)
        except ValueError:
            obj = None
        return obj if isinstance(obj, dict) else {"_bad": True}

    def end(self, quit: bool, grace: float) -> None:
        """quit (when asked) and `grace` seconds to go, then kill the worker's whole process group, so a child that
        holds one of its pipes goes too. Every wait here is bounded; a pipe whose reader is still in a read is left
        to its daemon thread (closing it would wait for that read), and so is stdin while a write is blocked in it (its
        close would wait for that write; the kill comes first then, and ends it)."""
        stuck = self.writer is not None and self.writer.is_alive()
        if stuck:
            self._kill_group()                                  # the worker's end of the pipe closes: the write fails
            self.writer.join(timeout=JOIN_S)
            stuck = self.writer.is_alive()
            quit = False
        if quit and self.alive:
            try:
                self.send({"id": 0, "op": "quit"})
            except (OSError, ValueError):
                pass
        if not stuck:
            try:
                self.proc.stdin.close()
            except (OSError, ValueError):
                pass
        try:
            self.proc.wait(timeout=max(grace, 0.001))
        except subprocess.TimeoutExpired:
            pass
        self._kill_group()
        try:
            self.proc.wait(timeout=KILL_WAIT_S)                 # reaped, so no zombie
        except subprocess.TimeoutExpired:
            pass
        until = time.monotonic() + JOIN_S
        for t, f in zip(self.readers, (self.proc.stdout, self.proc.stderr)):
            t.join(timeout=max(until - time.monotonic(), 0.01))
            if t.is_alive():
                continue
            try:
                f.close()
            except (OSError, ValueError):
                pass

    def _kill_group(self) -> None:
        """SIGKILL to the group the worker leads (its pid; it may have ended and left children there), else to it."""
        try:
            os.killpg(self.proc.pid, signal.SIGKILL)
            return
        except (ProcessLookupError, PermissionError):
            pass
        if self.proc.poll() is None:
            try:
                self.proc.kill()
            except ProcessLookupError:
                pass

    def last_words(self) -> str:
        return self.tail[-1] if self.tail else f"{self.who} stopped (exit {self.proc.returncode})"


class Worker:
    """The service's side of one speech worker process: what `Voice` and `Ear` share. Safe from several threads: one lock
    serialises the calls. A call that finds no live worker starts one; a deadline that passes kills it; `idle_s` without
    a call stops it. `env` is the worker's whole environment (None: `worker_env()`, made at each start). Errors name the
    worker as `WHO` says."""

    WHO = "the speech worker"

    def __init__(self, cmd: list[str], *, env: dict | None = None, idle_s: float = IDLE_S, start_timeout_s: float = 60,
                 call_timeout_s: float = 30):
        self.cmd = list(cmd)
        self.env = dict(env) if env is not None else None
        self.idle_s, self.start_timeout_s, self.call_timeout_s = idle_s, start_timeout_s, call_timeout_s
        self.started = 0
        self.last_error: str | None = None                      # the worker's own failure (ruling 7), not a request it refused
        self._lock = threading.Lock()
        self._w: _Worker | None = None
        self._ready: dict | None = None
        self._timer: threading.Timer | None = None
        self._gen = 0                                           # which idle timer is the current one
        self.idle_at: float | None = None                       # when the idle timer stops it (time.monotonic()), None with no timer
        self._seq = 0

    @property
    def running(self) -> bool:
        w = self._w
        return w is not None and w.alive

    @property
    def pid(self) -> int | None:
        w = self._w
        return w.proc.pid if w is not None and w.alive else None

    # --- the calls --------------------------------------------------------------------------------------------

    def warm(self) -> dict:
        """Starts the worker if none runs; its ready line."""
        return self._call(lambda: dict(self._ready))

    def touch(self) -> None:
        """A live session is using this worker: its idle clock starts again, so the model is not unloaded in the middle
        of one (2026-11-21). Only a running worker; nothing is started. Never waits: a call in flight re-arms the clock
        itself when it ends."""
        if not self._lock.acquire(blocking=False):
            return
        try:
            if self.running and self._timer is not None:
                self._cancel_timer()
                self._arm_timer()
        finally:
            self._lock.release()

    def stop(self) -> None:
        """quit, then kill after STOP_GRACE_S. Waits for a call in flight; the next call starts a worker again."""
        with self._lock:
            self._cancel_timer()
            self._end("stop")

    # --- inside the lock --------------------------------------------------------------------------------------

    def _call(self, fn):
        with self._lock:
            self._cancel_timer()
            try:
                self._live()
                out = fn()
            except Refused:
                self.last_error = None                          # it started and answered: the worker is fine
                raise
            except SpeechError as e:
                self.last_error = str(e)                        # the worker itself: could not start, not ready, too slow, died
                raise
            finally:
                self._arm_timer()
            self.last_error = None
            return out

    def _live(self) -> bool:
        """A worker that said ready, started now if none lives."""
        if self._w is not None and self._w.alive:
            return True
        self._end("ended")
        try:
            w = _Worker(self.cmd, self.env if self.env is not None else worker_env(), self.WHO)
        except (OSError, ValueError) as e:
            raise SpeechError(f"{self.WHO} could not start: {e}") from None
        self._w, self.started = w, self.started + 1
        got = w.line(time.monotonic() + self.start_timeout_s)
        if got == "timeout":
            self._end("kill")
            raise SpeechError(f"{self.WHO} took longer than {_secs(self.start_timeout_s)} s")
        if got is None:
            self._end("ended")
            raise SpeechError(w.last_words())
        if got.get("ready") is not True:
            self._end("ended")
            why = got.get("error") if not got.get("_bad") else None
            raise SpeechError(str(why) if why else f"{self.WHO} did not say it was ready")
        self._ready = got
        return True

    def _ask(self, req: dict) -> dict:
        """One request and its answer, within `call_timeout_s` from the start of its write."""
        self._seq += 1
        rid = self._seq
        w = self._w
        try:
            deadline = time.monotonic() + self.call_timeout_s
            sent = w.send({"id": rid, **req}, deadline)
        except (OSError, ValueError):                           # it ended since the last call: start one, once
            self._end("ended")
            self._live()
            w = self._w
            try:
                deadline = time.monotonic() + self.call_timeout_s
                sent = w.send({"id": rid, **req}, deadline)
            except (OSError, ValueError):
                self._end("ended")
                raise SpeechError(w.last_words()) from None
        while True:
            got = w.line(deadline) if sent else "timeout"
            if got == "timeout":
                self._end("kill")
                raise SpeechError(f"{self.WHO} took longer than {_secs(self.call_timeout_s)} s")
            if got is None:
                self._end("ended")
                raise SpeechError(w.last_words())
            if got.get("id") != rid:
                continue                                        # not this call's answer
            if not got.get("ok"):
                raise Refused(str(got.get("error") or f"{self.WHO} could not answer"))
            return got

    def _end(self, how: str) -> None:
        """How: stop (quit, then kill after STOP_GRACE_S), ended (it is going by itself: a moment, then kill), kill."""
        w, self._w, self._ready = self._w, None, None
        if w is not None:
            w.end(quit=how == "stop", grace={"stop": STOP_GRACE_S, "ended": 1.0}.get(how, 0))

    def _cancel_timer(self) -> None:
        self._gen += 1
        self.idle_at = None
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None

    def _arm_timer(self) -> None:
        if not self.idle_s or self.idle_s <= 0 or self._w is None:
            return
        gen = self._gen
        self.idle_at = time.monotonic() + self.idle_s
        self._timer = threading.Timer(self.idle_s, self._idle, args=(gen,))
        self._timer.daemon = True
        self._timer.start()

    def _idle(self, gen: int) -> None:
        with self._lock:
            if gen == self._gen:                                # no call since this timer was set
                self._timer = None
                self.idle_at = None
                self._end("stop")


class Voice(Worker):
    """The reading voice: text in, a WAV out."""

    WHO = "the reading voice"

    def speak(self, text: str, voice: str, *, fmt: str = "wav", speed: float = 1.0) -> bytes:
        """A WAV (PCM16 mono) of `text` in `voice`, or with `fmt="mp3"` an MP3; `speed` (0.5 to 2.0, the worker refuses
        anything else) is the voice's pace, sent only when it is not 1.0."""
        fmt = "mp3" if fmt == "mp3" else "wav"
        req = {"op": "speak", "text": text, "voice": voice, "format": fmt}
        if speed != 1.0:
            req["speed"] = speed

        def go():
            ans = self._ask(req)
            try:
                data = base64.b64decode(ans.get(fmt) or "", validate=True)
            except (TypeError, ValueError):
                raise Refused(f"{self.WHO} answered something that is not a sound") from None
            if not data:
                raise Refused(f"{self.WHO} answered without a sound")
            return data
        return self._call(go)

    def voices(self) -> list[str]:
        """The voices the worker said it has when it came up."""
        return [str(v) for v in self.warm().get("voices") or []]


class Heard(NamedTuple):
    """What the ear made of one clip: `text` ("" when nothing was heard), the lowest segment's average log probability
    (None with no text), the milliseconds of speech its gate let through, and the milliseconds the transcription took."""
    text: str
    logprob: float | None
    speech_ms: int
    ms: int


def _count(v) -> int:
    return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v >= 0 else 0


class Ear(Worker):
    """The listening model: a clip of the owner's speech in, its text out. Always behind the worker's voice gate, with
    no hint words (speech.md §4)."""

    WHO = "the listening model"

    def hear(self, pcm16: bytes, rate: int = EAR_RATE) -> Heard:
        """`pcm16`: mono PCM16 little-endian at `rate` (the worker takes only 16 kHz), at most MAX_PCM bytes (30 s). Refused
        for an error the worker answered (a clip that is not 16 kHz, not PCM16, too long; refused here before it is sent
        when too long); SpeechError for the worker itself."""
        if len(pcm16) > MAX_PCM:
            raise Refused("audio over 30 seconds")

        def go():
            ans = self._ask({"op": "hear", "pcm": base64.b64encode(pcm16).decode("ascii"), "rate": rate})
            text = ans.get("text")
            if not isinstance(text, str):
                raise Refused(f"{self.WHO} answered something that is not text")
            lp = ans.get("logprob")
            lp = float(lp) if isinstance(lp, (int, float)) and not isinstance(lp, bool) and math.isfinite(lp) else None
            return Heard(text, lp, _count(ans.get("speech_ms")), _count(ans.get("ms")))
        return self._call(go)


def voice_for(cfg: dict) -> Voice:
    return Voice(worker_command(cfg), idle_s=_positive(cfg, "idle_s", FILE_DEFAULTS["idle_s"]))


def ear_for(cfg: dict) -> Ear:
    """The listening model's worker, as the config says (its own process beside the reading voice's)."""
    return Ear(worker_command(cfg, "whisper"), env=ear_env(cfg), idle_s=_positive(cfg, "idle_s", FILE_DEFAULTS["idle_s"]),
               call_timeout_s=EAR_CALL_S)
