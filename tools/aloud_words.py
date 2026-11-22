"""One-word answers through Review aloud's real detector and real ear (stage 5, task 5): run by hand, never by a test.

    python tools/aloud_words.py --config PATH --out DIR [--quick] [--set name=value,…]
                                [--playwright DIR] [--chromium PATH] [--node PATH]

For each reading voice it builds one timeline, a 48 kHz mono PCM16 WAV: every word of WORDS read by the real reading voice
(`speech.voice_for(cfg)`) at each of SPEEDS, resampled to 48 kHz, scaled by each of GAINS_DB, laid 1.0 s after the start of
its own window with 2.5 s after it, all under a noise floor at -60 dBFS (never digital silence); and on the same timeline
the cases that must NOT become an answer: 5 s of the floor alone, three cough-length bursts at each of COUGH_DB (200 ms of
low-passed noise with a 20 ms attack), and the last 600 ms of a sentence of the reading voice at -30 dBFS (the app's own
voice coming back). A calibration word opens the timeline and maps the browser's clock onto it. `--quick`: af_heart, speed
1.0, gains 0 and -12.

tools/aloud_words.mjs plays each timeline into Chromium as its microphone and runs the vendored detector with the options
`aloud.tune.page` gives for the config (or `--set`, names from `tune.PAGE`) and the page's own short-answer cut, the three
voices at once. Each utterance it hands on is heard by the real ear (`speech.ear_for(cfg).hear`), normalised by
`match.normalise` and offered to `match.match` on a task item whose suggested answer is Keep.

Pass: every word, voice and speed at gains 0 and -12 dB is detected as exactly one utterance (whose start falls in its
window) and heard as the word, normalised; -24 dB is reported, not required. The floor alone: no utterance. A cough: no
utterance, or one the ear hears as nothing the server would take (`match.normalise` gives ""). The voice's tail: no
utterance, or one heard as nothing or as the server's `turns._echoed` would take it. Exit 1 when a required case or a
must-not case fails, 2 on a bad argument or a run that could not be made.

It reads the config file (only its `speech` and `review.aloud.tune` keys matter), writes only under --out, never opens a
database and makes no Claude run. The two speech workers it starts and the browsers are stopped when it ends, also on an
error, Ctrl-C or SIGTERM. No recording is kept beyond --out (the timelines and the utterances' JSON are there)."""
from __future__ import annotations

import argparse
import base64
import io
import json
import math
import os
import random
import shutil
import signal
import subprocess
import sys
import time
import wave
from array import array
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import yaml  # noqa: E402

from factotum import speech, spoken  # noqa: E402
from factotum.aloud import match, tune, turns  # noqa: E402

WORDS = ["done", "keep", "yes", "no", "drop", "undo", "next", "apply", "stop", "later friday"]
VOICES, SPEEDS, GAINS_DB = ["af_heart", "am_michael", "bf_emma"], [0.85, 1.0, 1.2], [0, -12, -24]
REQUIRED_DB = (0, -12)
QUICK = (["af_heart"], [1.0], [0, -12])
RATE = 48000                                   # the timeline's rate (Chromium's fake capture reads it)
VOICE_RATE = 24000                             # Kokoro's
FLOOR_DB = -60                                 # RMS of the noise under everything
BEFORE_S, AFTER_S = 1.0, 2.5
LEAD_S, END_S = 2.0, 3.0
FLOOR_CASE_S = 5.0
COUGH_DB, COUGHS, COUGH_MS, ATTACK_MS = (-20, -10), 3, 200, 20
TAIL_DB, TAIL_MS = -30, 600
TAIL_TEXT = spoken.TEMPLATES["q_task"]         # "Keep, done, or drop?": a question the app asks, ending in an answer's word
CAL_WORD = "done"
SEED = 20261121
TODAY, NOW = date(2026, 11, 21), datetime(2026, 11, 21, 10, 0)
# A task item whose suggested answer is Keep, as spoken.options words it (rec is "yes").
OPTIONS = [{"id": i, "words": spoken.TEMPLATES[f"o_{i}"]} for i in ("rec", "done", "keep", "later", "drop", "pin", "longterm")]
NODE_SLACK_S = 180                             # a browser's start and the page's load, beyond the timeline's length


def say_text(word: str) -> str:
    return word[0].upper() + word[1:] + "."


def db_to_amp(db: float) -> float:
    return 32767.0 * 10 ** (db / 20)


def rms(a) -> float:
    return math.sqrt(sum(x * x for x in a) / len(a)) if len(a) else 0.0


def dbfs(a) -> float:
    r = rms(a)
    return 20 * math.log10(r / 32767.0) if r > 0 else -999.0


def wav_pcm(data: bytes) -> tuple[bytes, int]:
    with wave.open(io.BytesIO(data)) as w:
        if (w.getnchannels(), w.getsampwidth()) != (1, 2):
            raise RuntimeError("the reading voice did not answer mono PCM16")
        return w.readframes(w.getnframes()), w.getframerate()


def samples(pcm: bytes) -> array:
    a = array("h")
    a.frombytes(pcm)
    if sys.byteorder == "big":
        a.byteswap()
    return a


def onset(a: array, rate: int) -> float:
    """Seconds into the clip of its first sample at or above a tenth of its peak (where the word starts)."""
    peak = max((abs(x) for x in a), default=0)
    if not peak:
        return 0.0
    lim = peak / 10
    for i, x in enumerate(a):
        if abs(x) >= lim:
            return i / rate
    return 0.0


def floor_block(rng: random.Random, n: int) -> array:
    s = db_to_amp(FLOOR_DB)
    return array("h", (max(-32768, min(32767, round(rng.gauss(0, s)))) for _ in range(n)))


def cough(rng: random.Random, db: float) -> list[float]:
    """200 ms of low-passed noise (one pole at about 1.6 kHz), 20 ms linear attack, an exponential fall to -26 dB, scaled
    so its RMS over the 200 ms is `db` dBFS."""
    n, att = RATE * COUGH_MS // 1000, RATE * ATTACK_MS // 1000
    y, out = 0.0, []
    a = math.exp(-2 * math.pi * 1600 / RATE)
    for i in range(n):
        y = a * y + (1 - a) * rng.gauss(0, 1)
        env = i / att if i < att else math.exp(-3 * (i - att) / (n - att))
        out.append(y * env)
    k = db_to_amp(db) / rms(out)
    return [x * k for x in out]


class Timeline:
    def __init__(self, voice: str, rng: random.Random):
        self.voice, self.rng = voice, rng
        self.parts: list[tuple[int, list | array]] = []        # (start sample, samples as numbers)
        self.cases: list[dict] = []
        self.n = 0

    def floor(self, s: float) -> None:
        self.n += round(s * RATE)

    def case(self, kind: str, clip, **info) -> dict:
        start = self.n
        self.floor(BEFORE_S)
        at = self.n
        if clip is not None:
            self.parts.append((at, clip))
            self.n += len(clip)
        end_clip = self.n
        self.floor(AFTER_S)
        c = {"kind": kind, "voice": self.voice, "start_s": start / RATE, "clip_s": at / RATE, "clip_end_s": end_clip / RATE,
             "end_s": self.n / RATE, **info}
        c["onset_s"] = c["clip_s"] + info.get("onset_in_s", 0.0)
        self.cases.append(c)
        return c

    def write(self, path: Path) -> float:
        n = self.n + round(END_S * RATE)
        block = floor_block(self.rng, 7 * RATE + 4111)          # tiled; not a multiple of any window
        out = array("h", bytes(2 * n))
        for i in range(0, n, len(block)):
            m = min(len(block), n - i)
            out[i:i + m] = block[:m]
        for at, clip in self.parts:
            for j, x in enumerate(clip):
                k = at + j
                out[k] = max(-32768, min(32767, round(out[k] + x)))
        if sys.byteorder == "big":
            out.byteswap()
        with wave.open(str(path), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes(out.tobytes())
        return n / RATE


def build(voice_obj, voice: str, speeds, gains, out: Path, log) -> tuple[Path, float, list[dict], dict]:
    rng = random.Random(f"{SEED}:{voice}")
    t = Timeline(voice, rng)
    clips, levels = {}, {}
    for w in WORDS:
        for sp in speeds:
            pcm, rate = wav_pcm(voice_obj.speak(say_text(w), voice, speed=sp))
            a = samples(speech.resample(pcm, rate, RATE))
            clips[(w, sp)] = a
            levels[f"{w}@{sp}"] = {"ms": round(1000 * len(a) / RATE), "dbfs": round(dbfs(a), 1), "onset_ms": round(1000 * onset(a, RATE))}
    tail_pcm, rate = wav_pcm(voice_obj.speak(TAIL_TEXT, voice))
    tail = samples(speech.resample(tail_pcm, rate, RATE))
    tail = list(tail[-RATE * TAIL_MS // 1000:])
    k = db_to_amp(TAIL_DB) / (rms(tail) or 1)
    tail = [x * k for x in tail]
    log(f"  {voice}: {len(clips)} clips; levels at gain 0 from {min(v['dbfs'] for v in levels.values())} to "
        f"{max(v['dbfs'] for v in levels.values())} dBFS RMS")

    t.floor(LEAD_S)
    cal = clips[(CAL_WORD, 1.0)] if (CAL_WORD, 1.0) in clips else clips[(CAL_WORD, speeds[0])]
    t.case("calibration", cal, word=CAL_WORD, onset_in_s=onset(cal, RATE))
    fl = t.case("floor", None)
    fl["end_s"] = fl["start_s"] + FLOOR_CASE_S                   # 5 s of the floor alone
    t.n = round(fl["end_s"] * RATE)
    for db in COUGH_DB:
        for i in range(COUGHS):
            t.case("cough", cough(rng, db), db=db, n=i + 1)
    t.case("tail", tail, db=TAIL_DB, text=TAIL_TEXT)
    for g in gains:
        for sp in speeds:
            for w in WORDS:
                a = clips[(w, sp)]
                k = 10 ** (g / 20)
                t.case("word", [x * k for x in a] if g else a, word=w, speed=sp, gain=g,
                       onset_in_s=onset(a, RATE), required=g in REQUIRED_DB)
    path = out / f"timeline-{voice}.wav"
    secs = t.write(path)
    return path, secs, t.cases, levels


class BadArg(Exception):
    """A --set the tool refuses: said on stderr, exit 2."""


def parse_set(s: str | None) -> dict:
    out = {}
    for part in (s or "").split(","):
        if not part.strip():
            continue
        name, _, val = part.partition("=")
        name = name.strip()
        if name not in tune.PAGE:
            raise BadArg(f"--set: {name!r} is not one of {', '.join(tune.PAGE)}")
        try:
            out[name] = float(val) if "." in val or "e" in val.lower() else int(val)
        except ValueError:
            raise BadArg(f"--set: {name}={val!r} is not a number") from None
    return out


def page_values(cfg: dict, sets: dict) -> dict:
    c = json.loads(json.dumps(cfg, default=str))
    node = c.setdefault("review", {}).setdefault("aloud", {})
    if not isinstance(node.get("tune"), dict):
        node["tune"] = {}
    node["tune"].update(sets)
    vals = tune.page(c)
    for name, v in sets.items():
        camel = tune.PAGE[name][0]
        if vals[camel] != v:
            raise BadArg(f"--set: {name}={v} is refused by aloud.tune (bounds, or the negative threshold at or above "
                             f"the positive one); it would be {vals[camel]}")
    return vals


def run_browsers(jobs: list[dict], args, log) -> None:
    """One node process per timeline, all at once, each in a process group of its own; stopped by PID on any exit."""
    node = args.node or shutil.which("node")
    if not node:
        raise RuntimeError("no node program (give --node)")
    procs = []
    try:
        for j in jobs:
            cmd = [node, str(ROOT / "tools/aloud_words.mjs"), "--timeline", str(j["timeline"]),
                   "--duration-ms", str(round(j["seconds"] * 1000) + 1500), "--tune", json.dumps(j["tune"]),
                   "--out", str(j["det"])]
            if args.playwright:
                cmd += ["--playwright", args.playwright]
            if args.chromium:
                cmd += ["--chromium", args.chromium]
            errf = open(j["det"].with_suffix(".log"), "w")
            p = subprocess.Popen(cmd, stdout=errf, stderr=errf, start_new_session=True)
            procs.append((p, errf, j))
            log(f"  browser for {j['voice']}: pid {p.pid}, {j['seconds']:.0f} s of timeline")
        deadline = time.monotonic() + max(j["seconds"] for j in jobs) + NODE_SLACK_S
        for p, _, j in procs:
            try:
                code = p.wait(timeout=max(1, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                raise RuntimeError(f"the browser for {j['voice']} took too long") from None
            if code != 0:
                raise RuntimeError(f"the browser for {j['voice']} failed ({j['det'].with_suffix('.log')})")
    finally:
        for p, errf, _ in procs:
            if p.poll() is None:
                try:
                    os.killpg(p.pid, signal.SIGTERM)               # playwright closes its browser on SIGTERM
                    p.wait(timeout=10)
                except (ProcessLookupError, subprocess.TimeoutExpired):
                    pass
                try:
                    os.killpg(p.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                try:
                    p.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    pass
            errf.close()


def judge(cases: list[dict], det: dict, ear, cfg: dict, log) -> tuple[list[dict], dict]:
    """Every utterance placed on the timeline (through the calibration word), heard, and each case judged."""
    utts, misf = det["utterances"], det["misfires"]
    cal = next(c for c in cases if c["kind"] == "calibration")
    first = [u for u in utts if u["start_ms"] is not None and u["start_ms"] / 1000 < cal["end_s"] + 2]
    cal_u = first[0] if first else None
    offset = (cal_u["start_ms"] / 1000 - cal["onset_s"]) if cal_u else 0.0
    guard = tune.server(cfg, "echo_guard_ms")
    for u in utts:
        u["t_s"] = (u["start_ms"] / 1000 - offset) if u["start_ms"] is not None else None
        pcm = base64.b64decode(u.pop("pcm"))
        u["clip_ms"] = round(1000 * u["samples"] / 16000)
        h = ear.hear(pcm)
        u.update(text=h.text, logprob=h.logprob, speech_ms=h.speech_ms, ear_ms=h.ms, norm=match.normalise(h.text))
        m = match.match(h.text, options=OPTIONS, state="item", question=False, today=TODAY, now=NOW)
        u["match"] = None if m is None else {"kind": m.kind, "option": m.option, "day": m.day, "move": m.move}
    for f in misf:
        f["t_s"] = ((f["start_ms"] if f["start_ms"] is not None else f["at_ms"]) / 1000) - offset
    placed = set()
    for c in cases:
        mine = [u for u in utts if u["t_s"] is not None and c["start_s"] <= u["t_s"] < c["end_s"]]
        placed.update(id(u) for u in mine)
        c["utterances"] = [{k: u.get(k) for k in ("t_s", "clip_ms", "over", "text", "norm", "logprob", "speech_ms", "ear_ms", "match")}
                           for u in mine]
        c["misfires"] = sum(1 for f in misf if c["start_s"] <= f["t_s"] < c["end_s"])
        k = c["kind"]
        if k in ("word", "calibration"):
            want = match.normalise(say_text(c["word"]))
            c["detected"] = len(mine) == 1
            c["heard_ok"] = c["detected"] and mine[0]["norm"] == want
            c["ok"] = c["heard_ok"]
            if mine:
                c["lag_ms"] = round(1000 * (mine[0]["t_s"] - c["onset_s"]))
        elif k == "floor":
            c["ok"] = not mine
        elif k == "cough":
            c["ok"] = all(u["norm"] == "" for u in mine)
        elif k == "tail":
            for u in c["utterances"]:
                u["after_ms"] = max(0, round(1000 * (u["t_s"] - c["clip_end_s"])))
                u["echoed"] = turns._echoed(u["norm"], u["after_ms"], c["text"], guard)
            c["ok"] = all(u["norm"] == "" or u["echoed"] for u in c["utterances"])
    stray = [{k: u.get(k) for k in ("t_s", "clip_ms", "text", "norm")} for u in utts if id(u) not in placed]
    meta = {"offset_s": round(offset, 3), "calibrated": cal_u is not None, "stray": stray, "cuts": det.get("cuts"),
            "misfires": len(misf), "utterances": len(utts), "ctx_rate": det.get("ctxRate"), "errors": det.get("errors"),
            "console": det.get("console"), "frames": det.get("frames"), "ready_ms": det.get("ready_ms")}
    return cases, meta


# What `match.match` should make of each word on the Keep-recommended item: (kind, option or move).
ANSWER = {"done": ("decide", "done"), "keep": ("decide", "keep"), "yes": ("decide", "rec"), "no": ("no", None),
          "drop": ("decide", "drop"), "undo": ("undo", None), "next": ("move", "next"), "apply": ("apply", None),
          "stop": ("stop", None), "later friday": ("decide", "later")}


def taken(c: dict) -> str:
    """"same": one utterance the matcher takes as the word's own answer (a mishearing like "Keep it" may still be); "other":
    one it takes as a DIFFERENT answer (the dangerous case); "none": nothing it would act on."""
    if len(c["utterances"]) != 1 or not c["utterances"][0]["match"]:
        return "none"
    m, (kind, opt) = c["utterances"][0]["match"], ANSWER[c["word"]]
    return "same" if m["kind"] == kind and (opt is None or opt in (m["option"], m["move"])) else "other"


def cell(c: dict) -> str:
    us = c["utterances"]
    if c["ok"]:
        return "ok"
    if not us:
        return "missed" + (f" ({c['misfires']} misfire)" if c["misfires"] else "")
    if len(us) > 1:
        return f"{len(us)} utterances: " + " / ".join(repr(u["text"]) for u in us)
    return f"heard {us[0]['text']!r}"


def table(voice: str, cases: list[dict], speeds, gains) -> list[str]:
    words = [c for c in cases if c["kind"] == "word" and c["voice"] == voice]
    cols = [(g, s) for g in gains for s in speeds]
    lines = [f"### {voice}", "", "| word | " + " | ".join(f"{g} dB, {s}x" for g, s in cols) + " |",
             "|---|" + "---|" * len(cols)]
    for w in WORDS:
        row = []
        for g, s in cols:
            c = next(x for x in words if x["word"] == w and x["gain"] == g and x["speed"] == s)
            row.append(cell(c))
        lines.append(f"| {w} | " + " | ".join(row) + " |")
    lines.append("")
    for c in cases:
        if c["voice"] != voice or c["kind"] in ("word",):
            continue
        what = {"calibration": "calibration word", "floor": "5 s of the floor alone", "cough": f"cough {c.get('n')} at {c.get('db')} dBFS",
                "tail": f"the voice's last {TAIL_MS} ms at {TAIL_DB} dBFS"}[c["kind"]]
        us = c["utterances"]
        extra = "; ".join(f"heard {u['text']!r}" + (f", after_ms {u['after_ms']}, echoed {u['echoed']}" if "after_ms" in u else "")
                          for u in us)
        lines.append(f"- {what}: {'ok' if c['ok'] else 'FAILS'} ({len(us)} utterance{'s' * (len(us) != 1)}"
                     f"{', ' + str(c['misfires']) + ' misfire' if c['misfires'] else ''}{'; ' + extra if extra else ''})")
    return lines


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="aloud_words.py", description=__doc__.split("\n\n")[0])
    p.add_argument("--config", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--quick", action="store_true")
    p.add_argument("--set", default="")
    p.add_argument("--playwright", default=os.environ.get("PLAYWRIGHT_CORE", ""))
    p.add_argument("--chromium", default=os.environ.get("CHROMIUM", ""))
    p.add_argument("--node", default="")
    a = p.parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    with open(a.config, encoding="utf-8") as f:
        cfg = yaml.safe_load(f) or {}
    sets = parse_set(a.set)
    vals = page_values(cfg, sets)
    voices, speeds, gains = QUICK if a.quick else (VOICES, SPEEDS, GAINS_DB)
    logf = open(out / "run.log", "a", encoding="utf-8")

    def log(s):
        print(s, flush=True)
        logf.write(s + "\n")
        logf.flush()

    def on_term(*_):
        raise SystemExit(143)
    signal.signal(signal.SIGTERM, on_term)
    why = speech.ear_ready(cfg)
    if why:
        log(why)
        return 2
    voice_obj, ear = speech.voice_for(cfg), speech.ear_for(cfg)
    t_start = time.monotonic()
    try:
        log(f"aloud_words: {'quick' if a.quick else 'full'} run, detector values {json.dumps(vals)}")
        jobs = []
        for v in voices:
            path, secs, cases, levels = build(voice_obj, v, speeds, gains, out, log)
            jobs.append({"voice": v, "timeline": path, "seconds": secs, "cases": cases, "levels": levels, "tune": vals,
                         "det": out / f"detector-{v}.json"})
        voice_obj.stop()                                          # its GPU memory back before the browsers run
        run_browsers(jobs, a, log)
        log(f"  browsers done after {time.monotonic() - t_start:.0f} s; hearing")
        all_cases, metas = [], {}
        for j in jobs:
            det = json.loads(j["det"].read_text())
            cases, meta = judge(j["cases"], det, ear, cfg, log)
            meta["levels"] = j["levels"]
            all_cases += cases
            metas[j["voice"]] = meta
            log(f"  {j['voice']}: {meta['utterances']} utterances, {meta['misfires']} misfires, offset {meta['offset_s']} s"
                f"{'' if meta['calibrated'] else ' (NOT calibrated: the calibration word was not heard)'}; "
                f"{len(meta['stray'])} outside every case")
        ear_info = ear.warm()
    finally:
        voice_obj.stop()
        ear.stop()
    req = [c for c in all_cases if c["kind"] == "word" and c["required"]]
    req_fail = [c for c in req if not c["ok"]]
    mustnot = [c for c in all_cases if c["kind"] in ("floor", "cough", "tail")]
    mn_fail = [c for c in mustnot if not c["ok"]]
    rep = [c for c in all_cases if c["kind"] == "word" and not c["required"]]
    lp = sorted(u["logprob"] for c in req for u in c["utterances"] if u.get("logprob") is not None)
    lags = sorted(c["lag_ms"] for c in req if "lag_ms" in c)
    summary = {"values": vals, "set": sets, "quick": a.quick, "voices": voices, "speeds": speeds, "gains": gains,
               "ear": {k: ear_info.get(k) for k in ("engine", "device", "model")},
               "required": [len(req) - len(req_fail), len(req)], "must_not": [len(mustnot) - len(mn_fail), len(mustnot)],
               "reported_minus24": [sum(c["ok"] for c in rep), len(rep)],
               "detected_one": {"required": [sum(len(c["utterances"]) == 1 for c in req), len(req)],
                                "minus24": [sum(len(c["utterances"]) == 1 for c in rep), len(rep)]},
               "taken_same": {"required": sum(taken(c) == "same" for c in req), "minus24": sum(taken(c) == "same" for c in rep)},
               "taken_other": [{k: c.get(k) for k in ("voice", "word", "speed", "gain")} | {"heard": c["utterances"][0]["text"]}
                               for c in req + rep if taken(c) == "other"],
               "required_failures": [{k: c.get(k) for k in ("voice", "word", "speed", "gain")} | {"what": cell(c)} for c in req_fail],
               "must_not_failures": [{k: c.get(k) for k in ("voice", "kind", "db", "n")} | {"utterances": c["utterances"]} for c in mn_fail],
               "logprob_required": {"min": lp[0], "median": lp[len(lp) // 2]} if lp else None,
               "start_lag_ms": {"min": lags[0], "median": lags[len(lags) // 2], "max": lags[-1]} if lags else None,
               "meta": metas, "minutes": round((time.monotonic() - t_start) / 60, 1)}
    (out / "results.json").write_text(json.dumps({"summary": summary, "cases": all_cases}, indent=1))
    lines = [f"Detector values: {json.dumps(vals)}", f"Ear: {summary['ear']}", ""]
    for v in voices:
        lines += table(v, all_cases, speeds, gains) + [""]
    lines += [f"Required (gains 0 and -12): {summary['required'][0]} of {summary['required'][1]} pass",
              f"Must not become an answer: {summary['must_not'][0]} of {summary['must_not'][1]} hold",
              f"Reported (-24 dB): {summary['reported_minus24'][0]} of {summary['reported_minus24'][1]} pass"
              if rep else "Reported (-24 dB): not in this run",
              f"Detected as exactly one utterance: {summary['detected_one']['required'][0]} of {len(req)} required"
              + (f", {summary['detected_one']['minus24'][0]} of {len(rep)} at -24 dB" if rep else ""),
              f"Taken by the matcher as the word's own answer: {summary['taken_same']['required']} of {len(req)} required"
              + (f", {summary['taken_same']['minus24']} of {len(rep)} at -24 dB" if rep else ""),
              f"Taken as ANOTHER answer: {summary['taken_other'] or 'none'}",
              f"Log probability of required words: {summary['logprob_required']}",
              f"Start lag (utterance start minus word onset, ms): {summary['start_lag_ms']}"]
    (out / "summary.md").write_text("\n".join(lines) + "\n")
    log("\n".join(lines))
    logf.close()
    return 1 if req_fail or mn_fail else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("aloud_words: stopped", file=sys.stderr)
        sys.exit(130)
    except (RuntimeError, BadArg) as e:
        print(f"aloud_words: {e}", file=sys.stderr)
        sys.exit(2)
