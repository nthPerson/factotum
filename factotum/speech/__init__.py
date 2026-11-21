"""Review aloud's speech environment: where it lives, whether it can run, and the client that talks to its worker.

`paths`, `ready` and `voice_names` read the file system only and start no process. `Voice` starts the worker (`worker.py`) under the
speech environment's own Python, never this one, with an environment of its own (no secret of the service's), and
speaks its JSON-lines protocol: one call at a time, every wait with a deadline, a dead worker replaced by the next
call, an idle one stopped."""
from __future__ import annotations

import base64
import collections
import json
import os
import queue
import signal
import subprocess
import threading
import time
import zipfile
from pathlib import Path
from typing import Protocol

from .. import config as C

HOME = "~/.local/share/factotum-speech"
WORKER = Path(__file__).with_name("worker.py")
MODEL_FILES = {"fp32": "kokoro-v1.0.onnx", "int8": "kokoro-v1.0.int8.onnx", "voices": "voices-v1.0.bin"}
IDLE_S, CPU_THREADS = 300, 6
FILE_DEFAULTS = {"home": "", "python": "", "models": "", "device": "auto", "cpu_threads": CPU_THREADS, "idle_s": IDLE_S,
                 "ear_model": "large-v3-turbo", "ear_cpu_model": "small.en"}
EAR_REPOS = {"large-v3-turbo": "mobiuslabsgmbh/faster-whisper-large-v3-turbo", "small.en": "Systran/faster-whisper-small.en"}
#   the file-only speech.* keys as the code reads them when absent; the three YAML files carry the same values (a test)
ENV_KEPT = ("PATH", "HOME")                                     # all the worker inherits; the rest is ENV_SET
ENV_SET = {"LANG": "C.UTF-8", "HF_HUB_OFFLINE": "1", "HF_HUB_DISABLE_TELEMETRY": "1"}
STOP_GRACE_S = 3                                                # after quit, then kill
KILL_WAIT_S = 2                                                 # for a killed worker to be reaped
JOIN_S = 1                                                      # for both reader threads to end after the kill
TAIL = 20                                                       # stderr lines kept


def _key(cfg: dict, name: str, default):
    return C.get(cfg, f"speech.{name}", default)


def _text(cfg: dict, name: str) -> str:
    """A path key; anything but a string (a number, a list) is unset."""
    v = _key(cfg, name, FILE_DEFAULTS[name])
    return v if isinstance(v, str) else ""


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


class _Worker:
    """One worker process, its stdout lines on a queue (None at the end) and the last TAIL stderr lines."""

    def __init__(self, cmd: list[str]):
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     env=worker_env(), text=True, encoding="utf-8", errors="replace", bufsize=1,
                                     close_fds=True, start_new_session=True)     # its own group: a kill takes its children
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

    def send(self, obj: dict) -> None:
        self.proc.stdin.write(json.dumps(obj) + "\n")
        self.proc.stdin.flush()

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
        to its daemon thread (closing it would wait for that read)."""
        if quit and self.alive:
            try:
                self.send({"id": 0, "op": "quit"})
            except (OSError, ValueError):
                pass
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
        return self.tail[-1] if self.tail else f"the reading voice stopped (exit {self.proc.returncode})"


class Voice:
    """The service's side of the speech worker. Safe from several threads: one lock serialises the calls. A call
    that finds no live worker starts one; a deadline that passes kills it; `idle_s` without a call stops it."""

    def __init__(self, cmd: list[str], *, idle_s: float = IDLE_S, start_timeout_s: float = 60, call_timeout_s: float = 30):
        self.cmd = list(cmd)
        self.idle_s, self.start_timeout_s, self.call_timeout_s = idle_s, start_timeout_s, call_timeout_s
        self.started = 0
        self.last_error: str | None = None                      # the worker's own failure (ruling 7), not a request it refused
        self._lock = threading.Lock()
        self._w: _Worker | None = None
        self._ready: dict | None = None
        self._timer: threading.Timer | None = None
        self._gen = 0                                           # which idle timer is the current one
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

    def speak(self, text: str, voice: str) -> bytes:
        """A WAV (PCM16 mono) of `text` in `voice`."""
        def go():
            ans = self._ask({"op": "speak", "text": text, "voice": voice})
            try:
                data = base64.b64decode(ans.get("wav") or "", validate=True)
            except (TypeError, ValueError):
                raise Refused("the reading voice answered something that is not a sound") from None
            if not data:
                raise Refused("the reading voice answered without a sound")
            return data
        return self._call(go)

    def voices(self) -> list[str]:
        """The voices the worker said it has when it came up."""
        return [str(v) for v in self.warm().get("voices") or []]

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
            w = _Worker(self.cmd)
        except (OSError, ValueError) as e:
            raise SpeechError(f"the reading voice could not start: {e}") from None
        self._w, self.started = w, self.started + 1
        got = w.line(time.monotonic() + self.start_timeout_s)
        if got == "timeout":
            self._end("kill")
            raise SpeechError(f"the reading voice took longer than {_secs(self.start_timeout_s)} s")
        if got is None:
            self._end("ended")
            raise SpeechError(w.last_words())
        if got.get("ready") is not True:
            self._end("ended")
            why = got.get("error") if not got.get("_bad") else None
            raise SpeechError(str(why) if why else "the reading voice did not say it was ready")
        self._ready = got
        return True

    def _ask(self, req: dict) -> dict:
        self._seq += 1
        rid = self._seq
        w = self._w
        try:
            w.send({"id": rid, **req})
        except (OSError, ValueError):                           # it ended since the last call: start one, once
            self._end("ended")
            self._live()
            w = self._w
            try:
                w.send({"id": rid, **req})
            except (OSError, ValueError):
                self._end("ended")
                raise SpeechError(w.last_words()) from None
        deadline = time.monotonic() + self.call_timeout_s
        while True:
            got = w.line(deadline)
            if got == "timeout":
                self._end("kill")
                raise SpeechError(f"the reading voice took longer than {_secs(self.call_timeout_s)} s")
            if got is None:
                self._end("ended")
                raise SpeechError(w.last_words())
            if got.get("id") != rid:
                continue                                        # not this call's answer
            if not got.get("ok"):
                raise Refused(str(got.get("error") or "the reading voice could not answer"))
            return got

    def _end(self, how: str) -> None:
        """How: stop (quit, then kill after STOP_GRACE_S), ended (it is going by itself: a moment, then kill), kill."""
        w, self._w, self._ready = self._w, None, None
        if w is not None:
            w.end(quit=how == "stop", grace={"stop": STOP_GRACE_S, "ended": 1.0}.get(how, 0))

    def _cancel_timer(self) -> None:
        self._gen += 1
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None

    def _arm_timer(self) -> None:
        if not self.idle_s or self.idle_s <= 0 or self._w is None:
            return
        gen = self._gen
        self._timer = threading.Timer(self.idle_s, self._idle, args=(gen,))
        self._timer.daemon = True
        self._timer.start()

    def _idle(self, gen: int) -> None:
        with self._lock:
            if gen == self._gen:                                # no call since this timer was set
                self._timer = None
                self._end("stop")


def voice_for(cfg: dict) -> Voice:
    return Voice(worker_command(cfg), idle_s=_positive(cfg, "idle_s", FILE_DEFAULTS["idle_s"]))


class Ear(Protocol):
    """Declared for stage 3; nothing implements it here."""
    def hear(self, pcm16: bytes, rate: int, hints: list[str]) -> tuple[str, dict]: ...
