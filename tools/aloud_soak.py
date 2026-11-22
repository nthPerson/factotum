"""Twenty minutes of Review aloud, run by a machine (part 5, task 9): run by hand, never by a test.

    python tools/aloud_soak.py --copy-of DB --port 8751 --minutes 20 --sentences 5 --out DIR
                               [--config PATH] [--app-root DIR] [--real-audio-out] [--playwright DIR] [--chromium PATH] [--node PATH]

It makes a COPY of DB (SQLite's backup API, the source opened read-only) under DIR and, on the copy only, clears
`last_reviewed_at` on every open task so each is New on Review (the live queue holds a handful of items; a twenty-minute
session needs about forty). It writes a config copy under DIR (never printed) that differs from --config only in
`claude.budgets_usd.aloud_turn`, set to at most $0.30, the paid check's ceiling, which the assistant sums per session in
Python. The clips are made first by the real reading voice (`speech.voice_for(cfg)`, af_heart at speed 1.0): the answers
keep, next, done, later friday, drop, undo, yes, no, keep going and the one spoken sentence "What does the latest mail on
this say?"; the tool's speech worker is stopped before the server starts. Then a second server on the copy (`python -m
factotum serve --port PORT --no-scheduler`, its own session, its PID recorded), Review aloud and listening switched on in the
copy's Settings and sentences on exactly when --sentences is above 0, and tools/aloud_soak.mjs drives a phone-sized Chromium
through the timeline (see that file): answers by spoken words, the sentences at minute 4 (four typed, the fifth spoken: real
Claude turns, information only), Pause for 70 s at 7, hidden for 20 s at 10, the microphone lost at 12, silence for 130 s at
14, answers to the end, Stop. Nothing is ever applied. The page plays to Chromium's fake audio output (a clock, no device):
on this WSL2 machine the real one, once in about fifteen Resumes, froze an <audio> element's clock mid-clip with no event at
all, and the soak's own microphone with it; `--real-audio-out` keeps the device. `--dry-sentences` types and says the
sentences with sentences switched off, so the matcher answers them and no Claude turn starts (a free check of the tool).

From outside the page it samples, every 5 s, the server's descendants (`ps`, recorded by PID and start time) and the RSS of
the reading voice, the ear and the Claude process (`/proc/<pid>/status` VmRSS). After Stop it ends the browser and the server
(SIGTERM, then SIGKILL), ends by PID whatever it recorded that is still alive, runs `python -m factotum aloud-report --session
<id>` on the copy and reads the copy's `runs` rows written during the run.

DIR/soak.md and DIR/soak.json: stuck states (starting, hearing or thinking held over 30 s; Answering over 95 s), each
scheduled check, timers and listeners at the baseline, after Stop and the difference by the line that set them, the JS heap
(after a forced GC) and the workers' RSS at start and end, the turns, the session's aloud-report and the runs rows. Pass: no
stuck state, every check, after Stop no more timers and listeners than the baseline except the page's own pollers (POLLERS),
the heap at the end within 20 % of the start, each worker's RSS within 15 %, and the runs' total under $0.30. Exit 1 on a
fail, 2 when the run could not be made. Never the live database but to read it once, never port 8750, no Claude run but the
--sentences ones; everything it started is ended by PID on any exit (Ctrl-C and SIGTERM too)."""
from __future__ import annotations

import argparse
import base64
import json
import os
import queue
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import yaml  # noqa: E402

from aloud_restart import RUN_COLS, Procs, Server, copy_db, one, port_free, wait_gone  # noqa: E402
from factotum import speech  # noqa: E402

VOICE, SPEED = "af_heart", 1.0
CLIPS = {"keep": "Keep.", "next": "Next.", "done": "Done.", "later friday": "Later friday.", "drop": "Drop.", "undo": "Undo.",
         "yes": "Yes.", "no": "No.", "keep going": "Keep going.", "sentence": "What does the latest mail on this say?"}
CEILING_USD = 0.30
SAMPLE_S = 5
STUCK_S = {"starting": 30, "hearing": 30, "thinking": 30, "speaking": 60}     # the brief's three, and Reading (no item takes a minute)
ANSWERING_S = 95
HEAP_PCT, RSS_PCT = 20, 15
WORKER_START_S = 60                     # the workers' "start" figure: the first sample this long after the session began
# The page's own pollers: lines that keep one timer outstanding whether or not a session ran (named in the report when they
# account for a difference after Stop).
POLLERS = ("followPass", "followCheck", "trayPoll", "pollSummary", "syncBadge", "reviewPoll", "showCount", "tick")
STOP_WAIT_S = 20


def now() -> str:
    return datetime.now().strftime("%H:%M:%S")


def rss_kb(pid: int) -> int | None:
    try:
        with open(f"/proc/{pid}/status") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1])
    except (OSError, ValueError, IndexError):
        return None
    return None


def prepare_copy(src: str, db: Path) -> int:
    copy_db(src, db)
    c = sqlite3.connect(str(db))
    try:
        n = c.execute("UPDATE tasks SET last_reviewed_at = NULL WHERE status = 'open'").rowcount
        c.commit()
        return n
    finally:
        c.close()


def config_copy(owner_cfg: Path, out: Path) -> tuple[Path, dict]:
    with open(owner_cfg, encoding="utf-8") as f:
        cfg = yaml.safe_load(f) or {}
    b = cfg.setdefault("claude", {}).setdefault("budgets_usd", {})
    have = b.get("aloud_turn")
    b["aloud_turn"] = min(float(have), CEILING_USD) if isinstance(have, (int, float)) else CEILING_USD
    path = out / "factotum.soak.yaml"
    path.write_text(yaml.safe_dump(cfg, sort_keys=False))
    path.chmod(0o600)
    return path, cfg


def make_clips(cfg: dict, out: Path, log) -> Path:
    v = speech.voice_for(cfg)
    clips = {}
    try:
        for name, text in CLIPS.items():
            clips[name] = base64.b64encode(v.speak(text, VOICE, speed=SPEED)).decode()
    finally:
        v.stop()
    path = out / "clips.json"
    path.write_text(json.dumps(clips))
    log(f"{len(clips)} clips made in {VOICE} at {SPEED}x; the tool's voice worker stopped")
    return path


class Monitor:
    """The server's descendants every SAMPLE_S, recorded by PID, with the RSS of each; the driver's too (the browser)."""

    def __init__(self, procs: Procs, roots: dict):
        self.procs, self.roots, self.samples, self.stop = procs, roots, [], threading.Event()
        self.t = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self.t.start()

    def sample(self) -> dict:
        s = {"t": time.monotonic(), "kinds": {}}
        for role, pid in list(self.roots.items()):
            if pid is None:
                continue
            for r in self.procs.tree(pid, f"child of {role}"):
                k = r["kind"] if role == "server" else "browser"
                s["kinds"].setdefault(k, []).append([r["pid"], rss_kb(r["pid"])])
        self.samples.append(s)
        return s

    def _run(self):
        while not self.stop.is_set():
            try:
                self.sample()
            except Exception as e:  # noqa: BLE001 - a missed sample is not a failed run
                print(f"aloud_soak: sample: {e}", file=sys.stderr)
            self.stop.wait(SAMPLE_S)

    def end(self):
        self.stop.set()
        self.t.join(timeout=SAMPLE_S + 5)


class Driver:
    def __init__(self, a, base: str, clips: Path, out: Path, procs: Procs):
        node = a.node or shutil.which("node")
        if not node:
            raise RuntimeError("no node program (give --node)")
        self.page_json = out / "page.json"
        cmd = [node, str(ROOT / "tools" / "aloud_soak.mjs"), "--base", base, "--clips", str(clips), "--minutes", str(a.minutes),
               "--sentences", str(a.sentences), "--out", str(self.page_json), "--shots", str(out / "shots")]
        if a.playwright:
            cmd += ["--playwright", a.playwright]
        if a.chromium:
            cmd += ["--chromium", a.chromium]
        if a.real_audio_out:
            cmd += ["--real-audio", "1"]
        if a.dry_sentences:
            cmd += ["--dry-sentences", "1"]
        if a.heap_snapshots:
            cmd += ["--heap-snapshots", str(out)]
        self.errf = open(out / "driver.log", "a")
        self.p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=self.errf, text=True, start_new_session=True)
        procs.add(self.p.pid, "driver", "node aloud_soak.mjs")
        self.pid = self.p.pid
        self.marks: queue.Queue = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.p.stdout:
            try:
                m = json.loads(line)
            except ValueError:
                continue
            m["_t"] = time.monotonic()
            self.marks.put(m)
        self.marks.put(None)

    def end(self):
        if self.p.poll() is None:
            try:
                os.killpg(self.pid, signal.SIGTERM)
                self.p.wait(timeout=15)
            except (ProcessLookupError, subprocess.TimeoutExpired):
                pass
        if self.p.poll() is None:
            try:
                os.killpg(self.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            self.p.wait(timeout=5)
        self.errf.close()


# --- the figures ---------------------------------------------------------------------------------------------------------

def stuck_states(trans: list, end_t: float | None) -> tuple[list, dict]:
    """Each run of one bar state (by its word) and how long it held; those held past their bound."""
    runs, out, longest = [], [], {}
    for i, x in enumerate(trans):
        nxt = trans[i + 1]["t"] if i + 1 < len(trans) else end_t
        if nxt is None:
            continue
        held = (nxt - x["t"]) / 1000
        key = "answering" if x["word"] == "Answering" else x["st"]
        longest[key] = max(longest.get(key, 0), held)
        runs.append((key, held, x))
    for key, held, x in runs:
        bound = ANSWERING_S if key == "answering" else STUCK_S.get(key)
        if bound and held > bound:
            out.append({"state": key, "word": x["word"], "held_s": round(held, 1), "text": x.get("text", "")})
    return out, {k: round(v, 1) for k, v in longest.items()}


def site_name(site: str) -> str:
    head = site.split(" (")[0] if " (" in site else site
    return head.split(" ")[-1]


def diff_sites(a: dict, b: dict) -> list:
    keys = set(a) | set(b)
    return sorted(([k, a.get(k, 0), b.get(k, 0), b.get(k, 0) - a.get(k, 0)] for k in keys if a.get(k, 0) != b.get(k, 0)),
                  key=lambda r: -abs(r[3]))


def is_poller(site: str) -> bool:
    return any(p in site for p in POLLERS)


def worker_rss(samples: list, t_session: float | None, t_stop: float | None) -> dict:
    out = {}
    for kind in ("voice", "ear", "claude", "mcp"):
        start = end = None
        for s in samples:
            if t_session is None or s["t"] < t_session + WORKER_START_S:
                continue
            if t_stop is not None and s["t"] > t_stop:
                break
            vals = [v for _, v in s["kinds"].get(kind, []) if v]
            if not vals:
                continue
            if start is None:
                start = sum(vals)
            end = sum(vals)
        peak = max((sum(v for _, v in s["kinds"].get(kind, []) if v) for s in samples), default=0)
        pids = sorted({p for s in samples for p, _ in s["kinds"].get(kind, [])})
        out[kind] = {"start_kb": start, "end_kb": end, "peak_kb": peak, "pids": pids,
                     "pct": round(100 * (end - start) / start, 1) if start and end else None}
    return out


def heap_by_name(path: Path) -> dict:
    """A V8 heap snapshot's self size and count per (node type, name): {key: [bytes, count]}."""
    snap = json.loads(path.read_text())
    meta = snap["snapshot"]["meta"]
    f = meta["node_fields"]
    n, it, ni, si = len(f), f.index("type"), f.index("name"), f.index("self_size")
    types, strings, nodes = meta["node_types"][0], snap["strings"], snap["nodes"]
    out: dict = {}
    for i in range(0, len(nodes), n):
        t = types[nodes[i + it]]
        name = strings[nodes[i + ni]] if t in ("object", "closure", "native", "hidden", "array", "code") else ""
        k = f"{t} {name[:60]}"
        v = out.setdefault(k, [0, 0])
        v[0] += nodes[i + si]
        v[1] += 1
    return out


def heap_diff(out: Path) -> list[str]:
    a, b = out / "start.heapsnapshot", out / "after_stop.heapsnapshot"
    if not (a.is_file() and b.is_file()):
        return []
    x, y = heap_by_name(a), heap_by_name(b)
    rows = sorted(((k, y.get(k, [0, 0])[0] - x.get(k, [0, 0])[0], y.get(k, [0, 0])[1] - x.get(k, [0, 0])[1]) for k in set(x) | set(y)),
                  key=lambda r: -r[1])
    tot = sum(v[0] for v in y.values()) - sum(v[0] for v in x.values())
    return ["", f"Heap snapshots, after Stop less session start: {tot / 1024:.0f} KB of self size; the largest growths (type name: bytes, count):", ""] + \
        [f"- {k}: {d / 1024:+.1f} KB, {c:+d}" for k, d, c in rows[:25]]


def mb(kb):
    return f"{kb / 1024:.0f} MB" if kb else "-"


def report(a, out: Path, page: dict, mon: Monitor, marks: dict, rep_text: str, rows: list, prepared: int, end_checks: list) -> int:
    checks = list(page.get("checks", []))
    trans = page.get("trans", [])
    stuck, longest = stuck_states(trans, page.get("perf_at_end"))
    sn = page.get("snaps", {})
    base, after = sn.get("baseline") or {}, sn.get("after_stop") or {}
    tdiff = diff_sites(base.get("bySite", {}), after.get("bySite", {}))
    ldiff = diff_sites(base.get("byKind", {}), after.get("byKind", {}))
    extra_t = [r for r in tdiff if r[3] > 0 and not is_poller(r[0])]
    extra_l = [r for r in ldiff if r[3] > 0]
    heap = page.get("heap", {})
    h0, h1 = heap.get("start"), heap.get("after_stop")
    hpct = round(100 * (h1 - h0) / h0, 1) if h0 and h1 else None
    rss = worker_rss(mon.samples, marks.get("session"), marks.get("stop"))
    spent = round(sum((r[2] or 0) for r in rows), 4)
    turns = page.get("turns", [])
    acted = [t for t in turns if t.get("how") in ("matched", "answered")]
    checks.append({"name": "no stuck state", "ok": not stuck, "detail": "; ".join(f"{s['state']} {s['held_s']} s" for s in stuck) or f"longest: {longest}"})
    checks.append({"name": "timers after Stop ≤ baseline (the page's pollers excepted)", "ok": bool(after) and not extra_t,
                   "detail": f"timeouts {base.get('timeouts')}→{after.get('timeouts')}, intervals {base.get('intervals')}→{after.get('intervals')}"
                             + (f"; not pollers: {extra_t[:4]}" if extra_t else "")})
    checks.append({"name": "listeners after Stop ≤ baseline", "ok": bool(after) and not extra_l,
                   "detail": f"{base.get('listeners')}→{after.get('listeners')}" + (f"; up: {extra_l[:6]}" if extra_l else "")})
    checks.append({"name": f"JS heap after Stop within {HEAP_PCT} % of the start (after a forced GC)", "ok": hpct is not None and hpct <= HEAP_PCT,
                   "detail": f"{h0 and round(h0 / 1048576, 1)} MB → {h1 and round(h1 / 1048576, 1)} MB ({hpct} %)"})
    for k in ("voice", "ear"):
        r = rss[k]
        checks.append({"name": f"the {k} worker's RSS within {RSS_PCT} %", "ok": r["pct"] is not None and abs(r["pct"]) <= RSS_PCT,
                       "detail": f"{mb(r['start_kb'])} → {mb(r['end_kb'])} ({r['pct']} %), peak {mb(r['peak_kb'])}, pids {r['pids']}"})
    checks.append({"name": f"the runs' total within ${CEILING_USD:.2f}", "ok": spent <= CEILING_USD, "detail": f"${spent} over {len(rows)} rows"})
    checks += end_checks
    if page.get("fatal"):
        checks.append({"name": "the driver ran to the end", "ok": False, "detail": page["fatal"][:200]})
    ok = all(c["ok"] for c in checks)

    lines = [f"# Review aloud soak, {datetime.now():%Y-%m-%d %H:%M}", "",
             f"--minutes {a.minutes} --sentences {a.sentences}; copy of {a.copy_of} with last_reviewed_at cleared on {prepared} open tasks; "
             f"session {page.get('session')}; {len(turns)} turns said ({len(acted)} acted on); result: **{'PASS' if ok else 'FAIL'}**", "",
             "## Checks", "", "| check | result | detail |", "|---|---|---|"]
    for c in checks:
        lines.append(f"| {c['name']} | {'pass' if c['ok'] else 'FAIL'} | {str(c['detail']).replace('|', '/')[:220]} |")
    lines += ["", "## Stuck states", "", ("none; longest per state: " + ", ".join(f"{k} {v} s" for k, v in sorted(longest.items())))
              if not stuck else "\n".join(f"- {s['state']} ({s['word']}) held {s['held_s']} s: {s['text']}" for s in stuck)]
    lines += ["", "## Timers and listeners", "",
              f"| | baseline | after Stop | difference |", "|---|---|---|---|",
              f"| timeouts outstanding | {base.get('timeouts')} | {after.get('timeouts')} | {(after.get('timeouts') or 0) - (base.get('timeouts') or 0)} |",
              f"| intervals outstanding | {base.get('intervals')} | {after.get('intervals')} | {(after.get('intervals') or 0) - (base.get('intervals') or 0)} |",
              f"| listeners | {base.get('listeners')} | {after.get('listeners')} | {(after.get('listeners') or 0) - (base.get('listeners') or 0)} |",
              f"| listeners on nodes no longer in the page (not yet collected) | {base.get('detached')} | {after.get('detached')} | |",
              f"| wake lock held | {base.get('wake', {}).get('held')} | {after.get('wake', {}).get('held')} | requests {after.get('wake', {}).get('requests')}, releases {after.get('wake', {}).get('releases')}, stubbed {after.get('wake', {}).get('stubbed')} |",
              "", "Timers that differ, by the line that set them (baseline, after Stop):", ""]
    lines += [f"- {r[0]}: {r[1]} → {r[2]}{' (a page poller)' if is_poller(r[0]) else ''}" for r in tdiff] or ["- none"]
    lines += ["", "Listeners that differ, by target and type:", ""] + ([f"- {r[0]}: {r[1]} → {r[2]}" for r in ldiff] or ["- none"])
    lines += ["", "## Memory", "", f"JS heap (forced GC): baseline {heap.get('baseline') and round(heap['baseline'] / 1048576, 1)} MB, "
              f"session start {h0 and round(h0 / 1048576, 1)} MB, after Stop {h1 and round(h1 / 1048576, 1)} MB. Chromium's counts at "
              "the same three moments (DOM nodes, JS event listeners): " + "; ".join(f"{m.get('nodes')} nodes, {m.get('listeners')} listeners"
                                                                             for m in page.get("metrics", [])) + ".", "",
              "| process | start | end | change | peak | pids |", "|---|---|---|---|---|---|"]
    for k, r in rss.items():
        lines.append(f"| {k} | {mb(r['start_kb'])} | {mb(r['end_kb'])} | {r['pct']} % | {mb(r['peak_kb'])} | {r['pids']} |")
    lines += heap_diff(out)
    lines += ["", "## Turns", "", "| at (s) | said | screen | heard | how | what | ms |", "|---|---|---|---|---|---|---|"]
    w0 = page.get("wall_start") or 0
    for t in turns:
        lines.append(f"| {round((t['t'] - w0) / 1000)} | {t['word']} | {t.get('screen')} | {t.get('heard')} | {t.get('how')} | {t.get('what')} | {t.get('ms') or t.get('back_ms')} |")
    lines += ["", "## Findings", ""] + ([f"- {round((f['t'] - w0) / 1000)} s: {f['what']} {f['detail']}" for f in page.get("findings", [])] or ["- none"])
    lines += ["", "## Console errors", ""] + ([f"- {round((e['t'] - w0) / 1000)} s: {e['e']}" for e in page.get("errors", [])] or ["- none"])
    lines += ["", "## Events", ""] + [f"- {round((e['t'] - w0) / 1000)} s: {e['what']}" for e in page.get("events", [])]
    lines += ["", "## aloud-report --session", "", "```", rep_text.rstrip(), "```", "",
              f"## runs rows ({RUN_COLS})", ""] + ([f"- {list(r)}" for r in rows] or ["- none"]) + [f"", f"Total: ${spent}"]
    (out / "soak.md").write_text("\n".join(lines) + "\n")
    (out / "soak.json").write_text(json.dumps({"ok": ok, "checks": checks, "stuck": stuck, "longest": longest, "timers_diff": tdiff,
                                               "listeners_diff": ldiff, "heap": heap, "rss": rss, "runs": [list(r) for r in rows],
                                               "spent": spent, "page": page, "samples": mon.samples[-3:]}, indent=1, default=str))
    print("\n".join(lines[:len(checks) + 8]))
    return 0 if ok else 1


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="aloud_soak.py", description=__doc__.split("\n\n")[0])
    p.add_argument("--copy-of", required=True)
    p.add_argument("--port", type=int, default=8751)
    p.add_argument("--minutes", type=float, default=20)
    p.add_argument("--sentences", type=int, default=5, choices=range(0, 6))
    p.add_argument("--out", default="")
    p.add_argument("--config", default=os.environ.get("FACTOTUM_CONFIG") or str(ROOT / "config" / "factotum.yaml"))
    p.add_argument("--app-root", default=str(ROOT))
    p.add_argument("--python", default=sys.executable)
    p.add_argument("--playwright", default=os.environ.get("PLAYWRIGHT_CORE", ""))
    p.add_argument("--chromium", default=os.environ.get("CHROMIUM", ""))
    p.add_argument("--node", default="")
    p.add_argument("--dry-sentences", action="store_true", help="type and say the sentences with sentences off (no Claude turn): a check of the tool")
    p.add_argument("--heap-snapshots", action="store_true", help="V8 heap snapshots at the session's start and after Stop, diffed by constructor in soak.md")
    p.add_argument("--real-audio-out", action="store_true", help="the page plays to the machine's audio device, not Chromium's fake output")
    a = p.parse_args(argv)
    if a.port == 8750:
        print("aloud_soak: never port 8750 (the live service)", file=sys.stderr)
        return 2
    if not Path(a.config).is_file():
        print(f"aloud_soak: no config at {a.config}", file=sys.stderr)
        return 2
    if not port_free(a.port):
        print(f"aloud_soak: port {a.port} is in use", file=sys.stderr)
        return 2
    out = Path(a.out) if a.out else Path(tempfile.mkdtemp(prefix="aloud-soak-"))
    out.mkdir(parents=True, exist_ok=True)
    (out / "shots").mkdir(exist_ok=True)

    def log(s):
        print(f"{now()} {s}", flush=True)

    def on_term(*_):
        raise SystemExit(143)
    signal.signal(signal.SIGTERM, on_term)
    procs = Procs()
    srv = drv = mon = None
    end_checks: list = []
    code = 0
    try:
        db = out / "copy.db"
        prepared = prepare_copy(a.copy_of, db)
        log(f"copy made; {prepared} open tasks made New on it")
        cfg_path, cfg = config_copy(Path(a.config), out)
        why = speech.ear_ready(cfg) or speech.ready(cfg)
        if why:
            log(f"speech not ready: {why}")
            return 2
        clips = make_clips(cfg, out, log)
        runs_before = one(db, "SELECT COALESCE(MAX(id), 0) FROM runs")[0][0]
        srv = Server(argparse.Namespace(port=a.port, python=a.python, app_root=a.app_root), db, cfg_path, out / "server.log", procs, "server")
        if not srv.ready():
            log("the server did not start")
            return 2
        on = a.sentences > 0 and not a.dry_sentences
        srv.put("/api/settings", {"values": {"review.aloud.enabled": True, "review.aloud.listen": True, "review.aloud.sentences": on}})
        info = srv.get("/api/aloud")
        log(f"Review aloud ready={info.get('ready')} listen={info.get('listen')} sentences={info.get('sentences')} "
            f"why={info.get('why')!r} listen_why={info.get('listen_why')!r}")
        if not (info.get("ready") and info.get("listen")) or bool(info.get("sentences")) != on:
            return 2
        drv = Driver(a, srv.base, clips, out, procs)
        mon = Monitor(procs, {"server": srv.pid, "driver": drv.pid})
        mon.start()
        marks = {}
        budget = a.minutes * 60 + 1800              # the timed checks add about seven minutes; a stuck driver is ended
        end_at = time.monotonic() + budget
        while time.monotonic() < end_at:
            try:
                m = drv.marks.get(timeout=5)
            except queue.Empty:
                continue
            if m is None:
                break
            marks[m["mark"]] = m["_t"]
            if m["mark"] == "session":
                marks["session_id"] = m.get("id")
            log(f"mark {m['mark']}")
            if m["mark"] == "stop":
                mon.sample()
            if m["mark"] == "done":
                break
        mon.sample()
        drv.end()
        mon.end()
        kids = procs.tree(srv.pid, "child of server")
        log("server's descendants at the end: " + ", ".join(f"{k['kind']} {k['pid']}" for k in kids))
        srv.kill(signal.SIGTERM)
        stopped = srv.wait(STOP_WAIT_S)
        end_checks.append({"name": f"the server ended on SIGTERM within {STOP_WAIT_S} s", "ok": stopped, "detail": ""})
        if not stopped:
            srv.kill(signal.SIGKILL)
            srv.wait(5)
        srv.close_log()
        left = wait_gone(procs, [k["pid"] for k in kids], 10)
        end_checks.append({"name": "the server's children gone within 10 s of it", "ok": not left, "detail": str(left)})
        page = json.loads(drv.page_json.read_text()) if drv.page_json.is_file() else {"fatal": "no page.json"}
        sid = page.get("session") or marks.get("session_id")
        env = dict(os.environ, FACTOTUM_DB=str(db), FACTOTUM_CONFIG=str(cfg_path))
        rep = subprocess.run([a.python, "-m", "factotum", "aloud-report", "--session", str(sid)], cwd=str(a.app_root), env=env,
                             capture_output=True, text=True, timeout=120) if sid else None
        rep_text = (rep.stdout + rep.stderr) if rep else "no session id"
        rows = one(db, f"SELECT {RUN_COLS} FROM runs WHERE id > ? ORDER BY id", (runs_before,))
        code = report(a, out, page, mon, marks, rep_text, rows, prepared, end_checks)
    except Exception as e:  # noqa: BLE001 - the clean-up still comes
        print(f"aloud_soak: the run could not be made: {type(e).__name__}: {e}", file=sys.stderr)
        code = 2
    finally:
        if mon is not None:
            mon.end()
        if drv is not None and drv.p.poll() is None:
            drv.end()
        if srv is not None and srv.p.poll() is None:
            srv.kill(signal.SIGKILL)
            srv.wait(5)
        if srv is not None and not srv.logf.closed:
            srv.close_log()
        left = procs.living(list(procs.rec))
        for pid in left:
            procs.end(pid)
        wait_gone(procs, left, 5)
        alive = procs.living(list(procs.rec))
        msg = (f"{len(procs.rec)} processes recorded; " + (f"ended by PID at the end: {left}; " if left else "")
               + ("none alive" if not alive else f"STILL ALIVE: {alive}") + f"; port {a.port} " + ("free" if port_free(a.port) else "IN USE"))
        log(msg)
        (out / "recorded.json").write_text(json.dumps({str(k): v for k, v in procs.rec.items()}, indent=1))
        with open(out / "soak.md", "a") as f:
            f.write(f"\n## The end\n\n{msg}\n")
        if alive or not port_free(a.port):
            code = code or 1
    print(f"output under {out}")
    return code


if __name__ == "__main__":
    sys.exit(main())
