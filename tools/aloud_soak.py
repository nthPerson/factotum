"""Twenty minutes of Review aloud, run by a machine (part 5, task 9): run by hand, never by a test (tests/test_aloud_soak_tool.py
reads only its pure checks, by `ast`, and imports nothing of it).

    python tools/aloud_soak.py --copy-of DB [--port 8751] [--minutes 20] [--sentences 0] [--out DIR]
                               [--config PATH] [--app-root DIR] [--real-audio-out] [--dry-sentences] [--check-gate]
                               [--heap-snapshots] [--playwright DIR] [--chromium PATH] [--node PATH]

FREE BY DEFAULT: --sentences is 0 unless asked for; `--sentences N` (1 to 5) is a paid run (real Claude turns, under the
tool's $0.30 ceiling, enforced before every sentence; see "The dollar gate" below).

It makes a COPY of DB (SQLite's backup API, the source opened read-only) under DIR and, on the copy only, clears
`last_reviewed_at` on every open task so each is New on Review (the live queue holds a handful of items; a twenty-minute
session needs about forty). It writes a config copy under DIR (never printed) that differs from --config only in
`claude.budgets_usd.aloud_turn`, set to at most $0.30, the paid check's ceiling, which the assistant sums per session in
Python. The clips are made first by the real reading voice (`speech.voice_for(cfg)`, af_heart at speed 1.0): the answers
keep, next, done, later friday, drop, undo, yes, no, keep going, one by one and the one spoken sentence "What does the latest mail on
this say?"; the tool's speech worker is stopped before the server starts. Then a second server on the copy (`python -m
factotum serve --port PORT --no-scheduler`, its own session, its PID recorded), Review aloud and listening switched on in the
copy's Settings and sentences on exactly when --sentences is above 0, and tools/aloud_soak.mjs drives a phone-sized Chromium
through the timeline (see that file): answers by spoken words, the sentences at minute 4 (four typed, the fifth spoken: real
Claude turns), each sent only with an item in front and no question standing (since 2026-11-24: the driver first answers, as
the owner would, the checkpoint with "keep going" (with --sentences above 0 the one word "yes", which the checkpoint takes the
same way and which never reaches Claude), a group with the matcher's "one by one" and then "next", a settled item with "next", a
question with "no", and waits up to 90 s; a sentence with no item in front is a failed check and is never sent, and when no
single item was ever drawn, only groups, the checkpoint or the end, the report names it a tool limitation, not a page
fault), Pause for 70 s at 7, hidden for 20 s at 10, the microphone lost at 12, silence for 130 s at
14, answers to the end, Stop. Nothing is ever applied. The page plays to Chromium's fake audio output (a clock, no device):
on this WSL2 machine the real one, once in about fifteen Resumes, froze an <audio> element's clock mid-clip with no event at
all, and the soak's own microphone with it; `--real-audio-out` keeps the device. `--dry-sentences` types and says the
sentences with sentences switched off, so the matcher answers them and no Claude turn starts (a free check of the tool): each
sentence's check is then that the server answered it as a turn without Claude and the bar came back (never Answering), and a
further check that no run row of kind aloud-turn was written to the copy (the two --check-gate puts in left out).

From outside the page it samples, every 5 s, the server's descendants (`ps`, recorded by PID and start time) and the RSS of
the reading voice, the ear and the Claude process (`/proc/<pid>/status` VmRSS). After Stop it ends the browser and the server
(SIGTERM, then SIGKILL), ends by PID whatever it recorded that is still alive, runs `python -m factotum aloud-report --session
<id>` on the copy and reads the copy's `runs` rows written during the run.

The dollar gate. A thread rewrites DIR/spend.json every 2 s from the copy's `runs` above the id the copy started with: the
sum of their costs, a Claude row with no cost (a killed turn) counted at the product's floor, $0.25 (`KILLED_TURN_USD`), and
the model turns they show. The driver reads it for every sentence just before sending it (after the item is brought in front,
nothing done on the page between the read and the send; fix round 1, 2026-11-24), counts each say it saw handed to Claude that
the file does not show yet as a turn still running at one turn's worst case, and sends nothing once that sum plus one turn's
worst case ($0.08: the largest turn
measured is a session's first, $0.0648 cold on 2026-11-24 with the stage-2 prompt and 30 tools) would pass $0.30, or when the
file is missing, unreadable, carries an error or is over 30 s old; a refusal is a finding, so the run fails. With --sentences above 0 the gate is also read before every spoken answer
of the answering loop that has at least `turns.MIN_WORDS` words (the server's `review.aloud.tune.min_words`, read here from the
config copy with `tune.server` and passed to the driver: only an unmatched voice turn of that many words goes to Claude, so a
one-word answer needs no gate); a refused answer is not said, a one-word one the screen offers is said instead, and the finding
is recorded once. With --sentences 0 the gate is never read. If the spend file cannot be written, its writer stops, the gate
refuses on the stale file, and the report says when the writer stopped. The same floor counts in the final sum, and the floored
rows are named. `--check-gate` (with --sentences above 0 and --dry-sentences, so it costs nothing) puts two rows into the copy
once the server has migrated it, $0.04 and one with no cost, and makes the first answer "later friday", to show the gate
refusing that answer and then the first sentence: such a run therefore reports FAIL and exits 1 BY DESIGN (the refusals are
findings, the sentences are not sent, and "every sentence was sent with an item in front" fails with "none sent"). The report's
gate lines say for each record whether it was admitted or refused and whether it was then sent.

DIR/soak.md and DIR/soak.json (a warning on the first line of each: they hold task names from the owner's database and must
never be committed; --out inside the repository is refused): stuck states (starting, hearing or thinking held over 30 s,
Reading over 60 s; Answering over 95 s), each scheduled check, timers and listeners at the baseline, after Stop and the
difference by the line that set them, the JS heap and Chromium's own counts (after a forced GC) at the baseline, the session's
start, a quarter of the run and after Stop, the workers' RSS, the turns, the findings, the tool's own limitations, the
session's aloud-report and the runs rows. Pass: no finding at all (a reply that says "Nothing to add" is one, since
2026-11-24); no stuck state; every scheduled check; at least max(2, answering seconds / 30) turns answered by matched words
(the timeline's answering windows, the scheduled checks left out; about one turn in 12 to 15 s was measured);
with sentences, each one answered (by Claude, or with --dry-sentences without it) and every one sent with an item in front;
after Stop no more timers than the baseline but one outstanding timer at most of each page poller named in POLLERS, and no
more listeners than the baseline (the init script's count, leaving out what #panel draws since fix round 2: a group's screen
has no note box, a task's card has one with its keydown listener; #panel itself is counted, fix round 3) nor, outside #panel, more than the quarter-run figure plus 10 %
(Chromium's JSEventListeners less the listeners on what #panel draws (its descendants: #panel's own count outside, fix round 3)
and on nodes no longer in the page, read through the
DevTools protocol after the forced GC: since 2026-11-24, because the panel is rebuilt by every render and the whole-page
figure follows which Review card is drawn, 129 against 76 on two cards in stage 2A; the whole-page comparison stays in the
report as information; the outside figure's line names the microphone's reopens after the quarter, about 4.6 listeners each
on the page as deployed, without changing its verdict); the listeners on nodes no longer in the page after Stop no more than the
quarter's plus the largest #panel figure sampled (fix round 1: what the outside check subtracts, a detached-DOM leak, is held
here); the heap after Stop within 20 % of the quarter-run figure (the session-start figure and the fresh baseline
are reported beside it, as information); the reading voice's and the ear's RSS within 15 %, the same process from the first
sample to the last (a worker that exited or was replaced fails, said as such); and the runs' counted total within $0.30. Exit
1 on a fail, 2 when the run could not be made. Never the live database but to read it once, never port 8750, no Claude run
but the --sentences ones; everything it started is ended by PID on any exit (Ctrl-C and SIGTERM too)."""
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

from aloud_restart import Procs, Server, copy_db, one, port_free, wait_gone  # noqa: E402
from factotum import speech  # noqa: E402
from factotum.aloud import tune  # noqa: E402

GATE_FIRST_WORD = "later friday"        # --check-gate: the driver's first answer, two words, so the answering loop's gate is tried

VOICE, SPEED = "af_heart", 1.0
CLIPS = {"keep": "Keep.", "next": "Next.", "done": "Done.", "later friday": "Later friday.", "drop": "Drop.", "undo": "Undo.",
         "yes": "Yes.", "no": "No.", "keep going": "Keep going.", "one by one": "One by one.",
         "sentence": "What does the latest mail on this say?"}
CEILING_USD = 0.30
TURN_WORST_USD = 0.08                   # one more turn's worst case for the gate: the largest measured is a session's first turn, $0.0648 cold
                                        # (2026-11-24, the stage-2 prompt and 30 tools; $0.022 to $0.024 with a warm prompt cache)
NULL_COST_FLOOR_USD = 0.25              # a Claude row with no cost: the product's KILLED_TURN_USD (factotum/aloud/assistant.py)
SPEND_EVERY_S = 2
SAMPLE_S = 5
STUCK_S = {"starting": 30, "hearing": 30, "thinking": 30, "speaking": 60}     # the brief's three, and Reading (no item takes a minute)
ANSWERING_S = 95
HEAP_PCT, RSS_PCT, LISTENERS_PCT = 20, 15, 10
TURN_EVERY_S = 30                       # at least one matched turn per this many seconds of answering time, and at least 2
WORKER_START_S = 60                     # the workers' "start" figure: the first sample this long after the session began
# The page's own pollers, exactly as observed (fix round 1): the two timers outstanding at the baseline of every run, by the
# function that set them. One outstanding timer of each is excused after Stop; any other line, or a second timer of one, is not.
POLLERS = ("followPass", "watchSummary")
STOP_WAIT_S = 20
WARNING = ("WARNING: this file holds task names and text from the owner's database (a copy); keep it out of the repository "
           "and never commit it.")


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
    path.unlink(missing_ok=True)                     # a rerun into the same --out: made again, never opened as it was
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)      # 0600 from its first byte; never printed
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(yaml.safe_dump(cfg, sort_keys=False))
    return path, cfg


def repo_roots() -> list[Path]:
    """This checkout and the repository it belongs to (a worktree's main checkout holds every worktree): --out may be in neither."""
    roots = [ROOT.resolve()]
    try:
        common = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--path-format=absolute", "--git-common-dir"],
                                capture_output=True, text=True, timeout=10).stdout.strip()
        if common:
            roots.append(Path(common).resolve().parent)
    except (OSError, subprocess.TimeoutExpired):
        pass
    return roots


def inside(path: Path, roots: list[Path]) -> Path | None:
    p = path.resolve()
    return next((r for r in roots if p == r or r in p.parents), None)


SPEND_COLS = "id, kind, cost_usd, input_tokens, cache_read_tokens, cache_write_tokens, output_tokens, duration_ms, claude"


def counted(rows: list) -> tuple[float, list]:
    """The rows' cost as the gate and the final sum count it (rows in SPEND_COLS order): a reported cost as it is, a Claude row
    (claude = 1, or an aloud-turn) with none at NULL_COST_FLOOR_USD. Returns (sum, the floored rows' ids)."""
    total, floored = 0.0, []
    for r in rows:
        cost, kind, claude = r[2], r[1], r[8]
        if cost is not None:
            total += float(cost)
        elif claude == 1 or kind == "aloud-turn":
            total += NULL_COST_FLOOR_USD
            floored.append(r[0])
    return round(total, 6), floored


def claude_turns(rows: list, put_in: set) -> int:
    """The model turns the copy's runs show (rows in SPEND_COLS order: a Claude row or an aloud-turn), those --check-gate put in
    itself left out (pure; fix round 1). The driver's gate counts every say it saw handed to Claude beyond this number as a turn
    still running, at one turn's worst case each, so two model turns never share one admission."""
    return sum(1 for r in rows if (r[8] == 1 or r[1] == "aloud-turn") and r[0] not in put_in)


class Spend:
    """DIR/spend.json, rewritten every SPEND_EVERY_S from the copy's runs above `since`, for the driver's gate. On any error the
    file says so (the gate refuses). When the file itself cannot be written (a disk error), the writer stops and keeps why and
    when (`died`); the file then goes stale, so the gate refuses (fails closed), and the report says the writer stopped."""

    def __init__(self, db: Path, since: int, path: Path, put_in: set | None = None):
        self.db, self.since, self.path, self.stop = db, since, path, threading.Event()
        self.put_in = set(put_in or ())
        self.t = threading.Thread(target=self._run, daemon=True)
        self.writes, self.died, self.t0 = 0, None, time.monotonic()

    def write_once(self) -> dict:
        try:
            rows = one(self.db, f"SELECT {SPEND_COLS} FROM runs WHERE id > ? ORDER BY id", (self.since,))
            total, floored = counted(rows)
            d = {"counted_usd": total, "rows": len(rows), "floored": floored, "ceiling": CEILING_USD,
                 "turns": claude_turns(rows, self.put_in)}
        except Exception as e:  # noqa: BLE001 - the gate refuses on it
            d = {"error": f"{type(e).__name__}: {e}"[:200]}
        d["written_ms"] = int(time.time() * 1000)
        try:
            tmp = self.path.with_name(self.path.name + ".tmp")
            tmp.write_text(json.dumps(d))
            os.replace(tmp, self.path)
            self.writes += 1
        except Exception as e:  # noqa: BLE001 - the writer stops, says why; the gate refuses on the stale file
            self.died = {"after_s": round(time.monotonic() - self.t0, 1), "why": f"{type(e).__name__}: {e}"[:200]}
            print(f"aloud_soak: the spend writer stopped: {self.died['why']}", file=sys.stderr)
        return d

    def _run(self):
        while not self.stop.is_set() and self.died is None:
            self.write_once()
            self.stop.wait(SPEND_EVERY_S)

    def start(self):
        self.write_once()
        self.t.start()

    def state(self) -> str:
        return (f"stopped after {self.died['after_s']} s ({self.died['why']}); {self.writes} writes" if self.died
                else f"ran to the end; {self.writes} writes")

    def end(self):
        self.stop.set()
        self.t.join(timeout=SPEND_EVERY_S + 5)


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
        cmd += ["--spend", str(out / "spend.json"), "--ceiling", str(CEILING_USD), "--turn-worst", str(TURN_WORST_USD),
                "--min-words", str(a.min_words)]
        if a.check_gate:
            cmd += ["--first-word", GATE_FIRST_WORD]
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
    """A timer line set by exactly one of POLLERS (its function's name, not a substring of it)."""
    return site.startswith("timeout ") and site_name(site.split(" ", 1)[1]) in POLLERS


def extra_timers(tdiff: list) -> list:
    """The timer lines that make "after Stop" more than the baseline: any line that grew, except a poller's that stayed at one."""
    return [r for r in tdiff if r[3] > 0 and not (is_poller(r[0]) and r[2] <= 1)]


def worker_rss(samples: list, t_session: float | None, t_stop: float | None) -> dict:
    """Per kind, from the first sample WORKER_START_S after the session's start to the last before Stop: the RSS at both ends of
    the SAME process. A worker missing from the last sample is `exited at N s` (after the session's start); another PID than the
    first one is `restarted`; either way `pct` is None (not measured), which the check fails."""
    out = {}
    for kind in ("voice", "ear", "claude", "mcp"):
        window = [s for s in samples if t_session is not None and s["t"] >= t_session + WORKER_START_S
                  and (t_stop is None or s["t"] <= t_stop)]
        seen = [(s, {p: v for p, v in s["kinds"].get(kind, [])}) for s in window]
        first = next(((s, d) for s, d in seen if d), None)
        status, start, end = "not seen", None, None
        if first:
            pids0 = set(first[1])
            start = sum(v for v in first[1].values() if v) or None
            last_s, last_d = seen[-1]
            if not last_d:
                gone = next(s for s, d in reversed(seen) if d)
                status = f"exited at {round(gone['t'] - t_session)} s"
            elif set(last_d) != pids0:
                status = f"restarted ({sorted(pids0)} → {sorted(last_d)})"
            else:
                status = "same process"
                end = sum(v for v in last_d.values() if v) or None
        peak = max((sum(v for _, v in s["kinds"].get(kind, []) if v) for s in samples), default=0)
        pids = sorted({p for s in samples for p, _ in s["kinds"].get(kind, [])})
        out[kind] = {"start_kb": start, "end_kb": end, "peak_kb": peak, "pids": pids, "status": status,
                     "pct": round(100 * (end - start) / start, 1) if start and end and status == "same process" else None}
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


def _outside(m: dict):
    """One sample's listeners outside #panel on live targets: JSEventListeners less those on what #panel draws (its descendants;
    since fix round 3 a listener on #panel itself counts here, render() never replaces it) and those on
    nodes no longer in the page (a sample without the detached count counts none; one whose count could not be read, None)."""
    t, p, d = m.get("listeners"), m.get("panel_listeners"), m.get("detached_listeners", 0)
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (t, p, d)):
        return None
    return t - p - d


MIC_LISTENERS = 4.6        # listeners each microphone the page opens and lets go leaves alive on the page as deployed (the review's run M)


def listener_checks(met: dict, reopens: int | None = None) -> list[dict]:
    """The three listener checks from the metrics by label (pure; 2026-11-24, the third in fix round 1). The first passes or fails: Chromium's
    JSEventListeners outside #panel after Stop within LISTENERS_PCT % of the quarter-run figure, both read as the total less the
    panel's subtree less the nodes no longer in the page (the panel is rebuilt by every render and a replaced panel's nodes
    stay alive a while, so neither says anything about a leak; measured flat at 76 over two cards, a group, a suggestion card,
    the checkpoint, Today, Timeline, the list view and after 50 item changes). The second is the old whole-page comparison,
    kept as information and always ok: on stage 2A's data one card carried 53 listeners more than another. The third passes or
    fails: the listeners on nodes no longer in the page after Stop within the quarter's figure plus the largest #panel figure
    sampled (what one replaced panel can leave), so a detached-DOM leak the first check subtracts is still seen (the review's D2:
    482 → 795 fails it; the real page holds 32 → 32). `reopens` (the microphone opened again between the quarter and Stop, from
    the init script's getUserMedia count) is named beside the first check's figure, without changing its verdict: the page as
    deployed leaves about MIC_LISTENERS listeners alive per reopen."""
    def m(label):
        return met.get(label) or {}
    q, e = m("quarter"), m("after_stop")
    oq, oe = _outside(q), _outside(e)
    ok = oq is not None and oe is not None and oe <= oq * (1 + LISTENERS_PCT / 100)
    seen = ", ".join(f"{k} {_outside(m(k))}" for k in ("baseline", "start") if met.get(k))
    lq, l1 = q.get("listeners"), e.get("listeners")
    within = lq is not None and l1 is not None and l1 <= lq * (1 + LISTENERS_PCT / 100)
    mic = (f"; microphone reopens after the quarter: {reopens}, about {MIC_LISTENERS} listeners each on the page as deployed"
           if isinstance(reopens, int) and not isinstance(reopens, bool) and reopens > 0 else "")
    num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)      # noqa: E731
    dq, de = q.get("detached_listeners"), e.get("detached_listeners")
    panels = [v.get("panel_listeners") for v in met.values() if isinstance(v, dict) and num(v.get("panel_listeners"))]
    room = max(panels) if panels else None
    dok = num(dq) and num(de) and room is not None and de <= dq + room
    return [{"name": f"Chromium's JSEventListeners outside #panel after Stop ≤ the quarter-run figure outside #panel + {LISTENERS_PCT} %",
             "ok": ok,
             "detail": f"{oq} → {oe} (the total less #panel's content less nodes no longer in the page: quarter {lq} − {q.get('panel_listeners')} − "
                       f"{q.get('detached_listeners', 0)}, after Stop {l1} − {e.get('panel_listeners')} − {e.get('detached_listeners', 0)})"
                       + (f"; {seen}" if seen else "") + mic},
            {"name": f"Chromium's JSEventListeners after Stop, the whole page, against the quarter-run figure + {LISTENERS_PCT} % (information)",
             "ok": True,
             "detail": f"{lq} → {l1}, {'within' if within else 'over'}; information: the count follows which Review card is drawn"},
            {"name": "listeners on nodes no longer in the page after Stop ≤ the quarter's + the largest #panel figure sampled",
             "ok": bool(dok),
             "detail": f"{dq} → {de} (allowed {dq + room if num(dq) and room is not None else None}: the quarter's + {room}, the largest #panel figure)"}]


def gate_line(g: dict) -> str:
    """One record of the dollar gate as the report says it (pure; fix round 1): a sentence of the minute-4 loop or an answer,
    admitted or refused, and whether it was then SENT; a record that never says whether it was sent is "sent: not recorded",
    never "sent"."""
    usd = "-" if g.get("spent") is None else f"${g['spent']}"
    what = f"sentence {g['sentence']}" if g.get("sentence") else f"answer \"{g.get('answer')}\""
    sent = {True: "sent", False: "NOT sent"}.get(g.get("sent"), "sent: not recorded")
    if g.get("ok"):
        return f"{what}: admitted, counted {usd}, {sent}"
    instead = f"; \"{g['instead']}\" said instead" if g.get("instead") else ""
    return f"{what}: refused, counted {usd}, not sent: {g.get('why', '')}{instead}"


def dry_run_check(rows: list, put_in: set) -> dict:
    """--dry-sentences: no run row of kind aloud-turn was written to the copy during the run (pure; rows in SPEND_COLS order,
    the ones --check-gate put in itself left out)."""
    turns = [r[0] for r in rows if r[1] == "aloud-turn" and r[0] not in put_in]
    return {"name": "--dry-sentences: no run row of kind aloud-turn written to the copy", "ok": not turns,
            "detail": f"aloud-turn rows {turns}" if turns else f"none among {len(rows)} rows written during the run"
                      + (f" (the {len(put_in)} put in by --check-gate left out)" if put_in else "")}


def mb(kb):
    return f"{kb / 1024:.0f} MB" if kb else "-"


def report(a, out: Path, page: dict, mon: Monitor, marks: dict, rep_text: str, rows: list, prepared: int, end_checks: list,
           spend_state: str | None = None, put_in: set | None = None) -> int:
    checks = list(page.get("checks", []))
    trans = page.get("trans", [])
    stuck, longest = stuck_states(trans, page.get("perf_at_end"))
    sn = page.get("snaps", {})
    base, after = sn.get("baseline") or {}, sn.get("after_stop") or {}
    tdiff = diff_sites(base.get("bySite", {}), after.get("bySite", {}))
    ldiff = diff_sites(base.get("byKind", {}), after.get("byKind", {}))
    extra_t = extra_timers(tdiff)
    extra_l = [r for r in ldiff if r[3] > 0]
    heap = page.get("heap", {})
    hq, h1, hs = heap.get("quarter"), heap.get("after_stop"), heap.get("start")
    hpct = round(100 * (h1 - hq) / hq, 1) if hq and h1 else None
    hspct = round(100 * (h1 - hs) / hs, 1) if hs and h1 else None
    met = {m.get("label"): m for m in page.get("metrics", []) if m.get("label")}
    rss = worker_rss(mon.samples, marks.get("session"), marks.get("stop"))
    spent, floored = counted(rows)
    turns = page.get("turns", [])
    acted = [t for t in turns if t.get("how") in ("matched", "answered")]
    answer_s = float(page.get("answer_s") or 0)
    need = max(2, int(answer_s // TURN_EVERY_S))
    findings = page.get("findings", [])
    checks.append({"name": "no finding during the run", "ok": not findings and "findings" in page,
                   "detail": "; ".join(f"{f['what']} {f['detail']}"[:90] for f in findings[:4]) + (f" (+{len(findings) - 4} more)" if len(findings) > 4 else "")})
    checks.append({"name": f"at least max(2, answering s / {TURN_EVERY_S}) turns answered by matched words", "ok": len(acted) >= need,
                   "detail": f"{len(acted)} of {len(turns)} turns matched or answered; {round(answer_s)} s of answering: at least {need}"})
    checks.append({"name": "no stuck state", "ok": not stuck, "detail": "; ".join(f"{s['state']} {s['held_s']} s" for s in stuck) or f"longest: {longest}"})
    checks.append({"name": "timers after Stop ≤ baseline (one outstanding timer each of followPass, watchSummary excused)", "ok": bool(after) and not extra_t,
                   "detail": f"timeouts {base.get('timeouts')}→{after.get('timeouts')}, intervals {base.get('intervals')}→{after.get('intervals')}"
                             + (f"; more: {extra_t[:4]}" if extra_t else "")})
    checks.append({"name": "listeners after Stop ≤ baseline (the init script's count, outside #panel)", "ok": bool(after) and not extra_l,
                   "detail": f"{base.get('listeners')}→{after.get('listeners')}; on detached nodes {base.get('detached')}→{after.get('detached')}; "
                             f"inside #panel {base.get('panel')}→{after.get('panel')} (not compared: the panel follows the screen)"
                             + (f"; up: {extra_l[:6]}" if extra_l else "")})
    sq, sa = sn.get("quarter") or {}, after
    reopens = sa.get("gum") - sq.get("gum") if isinstance(sq.get("gum"), int) and isinstance(sa.get("gum"), int) else None
    checks += listener_checks(met, reopens)
    checks.append({"name": f"JS heap after Stop within {HEAP_PCT} % of the quarter-run sample (after a forced GC)", "ok": hpct is not None and hpct <= HEAP_PCT,
                   "detail": f"{hq and round(hq / 1048576, 2)} MB → {h1 and round(h1 / 1048576, 2)} MB ({hpct} %); from the session's start "
                             f"{hs and round(hs / 1048576, 2)} MB ({hspct} %, information), fresh baseline {heap.get('baseline') and round(heap['baseline'] / 1048576, 2)} MB"})
    for k in ("voice", "ear"):
        r = rss[k]
        checks.append({"name": f"the {k} worker's RSS within {RSS_PCT} %, the same process throughout", "ok": r["pct"] is not None and abs(r["pct"]) <= RSS_PCT,
                       "detail": f"{r['status']}: {mb(r['start_kb'])} → {mb(r['end_kb'])} ({r['pct']} %), peak {mb(r['peak_kb'])}, pids {r['pids']}"})
    checks.append({"name": f"the runs' counted total within ${CEILING_USD:.2f} (a Claude row with no cost at ${NULL_COST_FLOOR_USD})", "ok": spent <= CEILING_USD,
                   "detail": f"${spent} over {len(rows)} rows" + (f"; floored rows {floored}" if floored else "")})
    gate = page.get("gate", [])

    if gate:
        checks.append({"name": "the dollar gate let every sentence and two-word answer go", "ok": all(g.get("ok") for g in gate),
                       "detail": "; ".join(gate_line(g) for g in gate)[:220]})
    if a.dry_sentences and a.sentences > 0:
        checks.append(dry_run_check(rows, put_in or set()))
    if spend_state is not None and a.sentences > 0:
        checks.append({"name": "the spend writer ran to the end (the gate's figures)", "ok": spend_state.startswith("ran to the end"), "detail": spend_state})
    checks += end_checks
    if page.get("fatal"):
        checks.append({"name": "the driver ran to the end", "ok": False, "detail": page["fatal"][:200]})
    ok = all(c["ok"] for c in checks)

    lines = [WARNING, "", f"# Review aloud soak, {datetime.now():%Y-%m-%d %H:%M}", "",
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
    lines += ["", "## Memory", "", "After a forced GC (the check compares the quarter-run sample with after Stop; the session's start is information):", "",
              "| moment | screen | JS heap | DOM nodes | JS event listeners | on #panel | on nodes no longer in the page | outside #panel (the check) |",
              "|---|---|---|---|---|---|---|---|"]
    lines += [f"| {m.get('label')} | {m.get('screen')} | {m.get('heap') and round(m['heap'] / 1048576, 2)} MB | {m.get('nodes')} | {m.get('listeners')} | "
              f"{m.get('panel_listeners')} | {m.get('detached_listeners')} | {_outside(m)} |" for m in page.get("metrics", [])]
    lines += ["", "Listeners on targets that are not nodes, by kind (information, part of the outside figure):", ""] + \
        [f"- {m.get('label')}: {m.get('other_targets')}" for m in page.get("metrics", [])]
    lines += ["", "| process | status | start | end | change | peak | pids |", "|---|---|---|---|---|---|---|"]
    for k, r in rss.items():
        lines.append(f"| {k} | {r['status']} | {mb(r['start_kb'])} | {mb(r['end_kb'])} | {r['pct']} % | {mb(r['peak_kb'])} | {r['pids']} |")
    lines += heap_diff(out)
    lines += ["", "## Turns", "", "| at (s) | said | screen | heard | how | what | ms |", "|---|---|---|---|---|---|---|"]
    w0 = page.get("wall_start") or 0
    for t in turns:
        lines.append(f"| {round((t['t'] - w0) / 1000)} | {t['word']} | {t.get('screen')} | {t.get('heard')} | {t.get('how')} | {t.get('what')} | {t.get('ms') or t.get('back_ms')} |")
    lines += ["", "## Findings", ""] + ([f"- {round((f['t'] - w0) / 1000)} s: {f['what']} {f['detail']}" for f in page.get("findings", [])] or ["- none"])
    lines += ["", "## Console errors", ""] + ([f"- {round((e['t'] - w0) / 1000)} s: {e['e']}" for e in page.get("errors", [])] or ["- none"])
    lines += ["", "## Events", ""] + [f"- {round((e['t'] - w0) / 1000)} s: {e['what']}" for e in page.get("events", [])]
    lines += ["", "## Tool limitations (not faults of the page)", ""] + ([f"- {round((x['t'] - w0) / 1000)} s: {x['what']}" for x in page.get("limits", [])] or ["- none"])
    lines += ["", "## Recoveries (each also a finding)", ""] + ([f"- {round((r['t'] - w0) / 1000)} s: {r['what']}{'' if r['pressed'] else ' (not there to press)'}"
                                                              for r in page.get("recoveries", [])] or ["- none"])
    lines += ["", "## The dollar gate", ""] + ([f"- {gate_line(g)}" for g in gate]
                                                 or ["- not read: no sentence was asked for" if a.sentences == 0 else "- nothing reached it"])
    if spend_state is not None:
        lines += [f"- the spend writer {spend_state}"]
    lines += ["", "## aloud-report --session", "", "```", rep_text.rstrip(), "```", "",
              f"## runs rows ({SPEND_COLS})", ""] + ([f"- {list(r)}" for r in rows] or ["- none"])
    lines += ["", f"Total counted: ${spent}" + (f" (rows {floored} had no cost and count ${NULL_COST_FLOOR_USD} each)" if floored else "")]
    (out / "soak.md").write_text("\n".join(lines) + "\n")
    (out / "soak.json").write_text(json.dumps({"warning": WARNING, "ok": ok, "checks": checks, "stuck": stuck, "longest": longest, "timers_diff": tdiff,
                                               "listeners_diff": ldiff, "heap": heap, "rss": rss, "runs": [list(r) for r in rows],
                                               "spent": spent, "floored": floored, "page": page, "samples": mon.samples[-3:]}, indent=1, default=str))
    print("\n".join(lines[:len(checks) + 10]))
    return 0 if ok else 1


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="aloud_soak.py", description=__doc__.split("\n\n")[0])
    p.add_argument("--copy-of", required=True)
    p.add_argument("--port", type=int, default=8751)
    p.add_argument("--minutes", type=float, default=20)
    p.add_argument("--sentences", type=int, default=0, choices=range(0, 6),
                   help="0 (the default) is free; 1 to 5 is a PAID run: that many real Claude turns at minute 4 (four typed, the fifth "
                        "spoken), each sent with an item in front and let go only while the copy's counted runs stay under the $0.30 "
                        "ceiling; free with --dry-sentences")
    p.add_argument("--out", default="", help="where the copy, the clips and soak.md go (a new temporary folder when absent); "
                                             "never inside the repository, since they hold the owner's task names")
    p.add_argument("--config", default=os.environ.get("FACTOTUM_CONFIG") or str(ROOT / "config" / "factotum.yaml"))
    p.add_argument("--app-root", default=str(ROOT))
    p.add_argument("--python", default=sys.executable)
    p.add_argument("--playwright", default=os.environ.get("PLAYWRIGHT_CORE", ""))
    p.add_argument("--chromium", default=os.environ.get("CHROMIUM", ""))
    p.add_argument("--node", default="")
    p.add_argument("--dry-sentences", action="store_true", help="type and say the sentences with sentences off (no Claude turn): a check of the "
                                                                "tool; each must be answered without Claude, and no aloud-turn run row may be written")
    p.add_argument("--heap-snapshots", action="store_true", help="V8 heap snapshots at the session's start and after Stop, diffed by constructor in soak.md")
    p.add_argument("--real-audio-out", action="store_true", help="the page plays to the machine's audio device, not Chromium's fake output")
    p.add_argument("--check-gate", action="store_true", help="a check of the dollar gate: with --sentences above 0 and --dry-sentences, two "
                                                             "rows ($0.04 and one with no cost) go into the copy's runs first, so the first answer "
                                                             "of two words and the first sentence are refused; the run then reports FAIL and exits "
                                                             "1 by design")
    a = p.parse_args(argv)
    if a.port == 8750:
        print("aloud_soak: never port 8750 (the live service)", file=sys.stderr)
        return 2
    if a.out:
        hit = inside(Path(a.out), repo_roots())
        if hit:
            print(f"aloud_soak: --out must not be inside the repository ({hit}): its files hold the owner's task names", file=sys.stderr)
            return 2
    if a.check_gate and not (a.sentences > 0 and a.dry_sentences):
        print("aloud_soak: --check-gate needs --sentences above 0 and --dry-sentences (so no Claude turn can start)", file=sys.stderr)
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
    srv = drv = mon = spend = None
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
        a.min_words = tune.server(cfg, "min_words")     # turns.MIN_WORDS as the server will read it from this config copy (file-only)
        srv = Server(argparse.Namespace(port=a.port, python=a.python, app_root=a.app_root), db, cfg_path, out / "server.log", procs, "server")
        if not srv.ready():
            log("the server did not start")
            return 2
        put_in: set = set()
        if a.check_gate:
            # After srv.ready(): the server answers GET /api/aloud only once create_app has run init_db, so the copy is migrated
            # (the runs table has `claude` and `started_at`) before these rows go in; the server writes no runs row meanwhile.
            c = sqlite3.connect(str(db))
            try:
                for cost in (0.04, None):
                    c.execute("INSERT INTO runs (kind, started_at, cost_usd, ok, summary, claude) VALUES ('aloud-turn', ?, ?, 0, ?, 1)",
                              (datetime.now().isoformat(timespec="seconds"), cost, "soak --check-gate: a row put in by the tool"))
                c.commit()
                put_in = {r[0] for r in c.execute("SELECT id FROM runs WHERE id > ? AND summary LIKE 'soak --check-gate:%'", (runs_before,))}
            finally:
                c.close()
            log("--check-gate: two aloud-turn rows put into the copy's runs ($0.04 and one with no cost)")
        spend = Spend(db, runs_before, out / "spend.json", put_in)
        spend.start()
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
        rows = one(db, f"SELECT {SPEND_COLS} FROM runs WHERE id > ? ORDER BY id", (runs_before,))
        spend.end()                                     # stopped before the report, so its state is final
        code = report(a, out, page, mon, marks, rep_text, rows, prepared, end_checks, spend.state(), put_in)
    except Exception as e:  # noqa: BLE001 - the clean-up still comes
        print(f"aloud_soak: the run could not be made: {type(e).__name__}: {e}", file=sys.stderr)
        code = 2
    finally:
        if mon is not None:
            mon.end()
        if spend is not None:
            spend.end()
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
        fresh = not (out / "soak.md").is_file()
        with open(out / "soak.md", "a") as f:
            f.write((WARNING + "\n" if fresh else "") + f"\n## The end\n\n{msg}\n")
        if alive or not port_free(a.port):
            code = code or 1
    print(f"output under {out}")
    return code


if __name__ == "__main__":
    sys.exit(main())
