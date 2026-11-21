"""THROWAWAY measurement (Review aloud, stage 0, task 0.1): one `claude -p` process kept open for a whole
session with Factotum's MCP tools attached, fed one user line per turn over stream-json.

    python kept_open.py --db <a COPY of the database> --out <dir> [--idle 600]

Writes <out>/events.jsonl (every event with its time since spawn; holds task text, so keep it out of git),
<out>/turns.json (one record per turn) and <out>/first-result.json (the first `result` event as received),
and prints one line per turn. Never point --db at the live database: review_start and review_decide write.
"""
import argparse, json, queue, statistics, subprocess, sys, threading, time
from pathlib import Path

WORKTREE = Path(__file__).resolve().parents[5]
PY = "/home/robert/factotum/.venv/bin/python"
ALLOWED = ["mcp__factotum__" + t for t in ("review_start", "review_next", "review_more", "review_status", "review_decide",
                                          "review_undo", "tasks_query", "tasks_search", "task_get")]
# Defence in depth (not in the brief's command line): the writing tools are removed from the model's list
# altogether, so a denied call cannot even be attempted. The database is a copy either way.
DISALLOWED = ["mcp__factotum__" + t for t in ("review_apply", "apply_changes", "stage_changes", "mail_draft_new", "mail_draft_reply")]
OK = "Reply with only the word ok."


def command(db: str) -> list[str]:
    mcp = {"mcpServers": {"factotum": {"command": PY, "args": ["-m", "factotum", "mcp"],
                                       "env": {"FACTOTUM_DB": db, "FACTOTUM_CONFIG": "/home/robert/factotum/config/factotum.yaml",
                                               "PYTHONPATH": str(WORKTREE)}}}}
    return ["claude", "-p", "--model", "sonnet", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
            "--max-budget-usd", "1.00", "--permission-mode", "default", "--setting-sources", "", "--disable-slash-commands",
            "--strict-mcp-config", "--mcp-config", json.dumps(mcp, separators=(",", ":")), "--tools", "",
            "--allowedTools", ",".join(ALLOWED), "--disallowedTools", ",".join(DISALLOWED)]


class Proc:
    def __init__(self, cmd, log: Path, errlog: Path):
        self.t0 = time.monotonic()
        self.p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=open(errlog, "w"), text=True, bufsize=1,
                                  cwd=str(log.parent))
        self.q: queue.Queue = queue.Queue()
        self.log = open(log, "w")
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.p.stdout:
            t = time.monotonic()
            try:
                ev = json.loads(line)
            except Exception:
                ev = {"type": "_unparsed", "line": line[:300]}
            self.log.write(json.dumps({"t": round(t - self.t0, 3), "ev": ev}) + "\n"); self.log.flush()
            self.q.put((t, ev))
        self.q.put((time.monotonic(), None))         # stdout closed

    def send(self, text: str) -> float:
        t = time.monotonic()
        self.p.stdin.write(json.dumps({"type": "user", "message": {"role": "user", "content": [{"type": "text", "text": text}]}}) + "\n")
        self.p.stdin.flush()
        return t

    def until_result(self, t_sent: float, deadline: float = 180, results: int = 1) -> dict:
        """Collect events until `results` result events (or EOF / deadline). One record per turn."""
        rec = {"first_text_ms": None, "first_assistant_ms": None, "result_ms": None, "inits": 0, "tools": [], "tool_results": [],
               "texts": [], "results": [], "eof": False}
        end = time.monotonic() + deadline
        while time.monotonic() < end:
            try:
                t, ev = self.q.get(timeout=max(0.1, end - time.monotonic()))
            except queue.Empty:
                break
            if ev is None:
                rec["eof"] = True; break
            ms = round((t - t_sent) * 1000)
            typ = ev.get("type")
            if typ == "system" and ev.get("subtype") == "init":
                rec["inits"] += 1
                rec["init_mcp"] = ev.get("mcp_servers")
            elif typ == "assistant":
                if rec["first_assistant_ms"] is None:
                    rec["first_assistant_ms"] = ms
                for b in (ev.get("message") or {}).get("content") or []:
                    if b.get("type") == "text" and b.get("text"):
                        if rec["first_text_ms"] is None:
                            rec["first_text_ms"] = ms
                        rec["texts"].append({"ms": ms, "text": b["text"][:400]})
                    elif b.get("type") == "tool_use":
                        rec["tools"].append({"ms": ms, "name": b.get("name"), "input": b.get("input")})
            elif typ == "user":
                for b in (ev.get("message") or {}).get("content") or []:
                    if isinstance(b, dict) and b.get("type") == "tool_result":
                        c = b.get("content")
                        txt = c if isinstance(c, str) else " ".join(x.get("text", "") for x in (c or []) if isinstance(x, dict))
                        rec["tool_results"].append({"ms": ms, "is_error": b.get("is_error"), "text": txt[:600]})
            elif typ == "result":
                rec["results"].append({"ms": ms, "subtype": ev.get("subtype"), "is_error": ev.get("is_error"),
                                       "total_cost_usd": ev.get("total_cost_usd"), "usage": ev.get("usage"), "num_turns": ev.get("num_turns"),
                                       "duration_ms": ev.get("duration_ms"), "duration_api_ms": ev.get("duration_api_ms"),
                                       "modelUsage": ev.get("modelUsage"), "result": (ev.get("result") or "")[:400]})
                if rec["result_ms"] is None:
                    rec["result_ms"] = ms
                    self.first_result = getattr(self, "first_result", None) or ev
                if len(rec["results"]) >= results:
                    break
        return rec


def line(i, label, r):
    res = r["results"][-1] if r["results"] else {}
    u = res.get("usage") or {}
    return (f"{i:>2} {label:<14} text={r['first_text_ms']}ms result={r['result_ms']}ms cost_total={res.get('total_cost_usd')} "
            f"in={u.get('input_tokens')} cr={u.get('cache_read_input_tokens')} cw={u.get('cache_creation_input_tokens')} out={u.get('output_tokens')} "
            f"turns={res.get('num_turns')} init={r['inits']} tools={[t['name'] for t in r['tools']]} :: {(res.get('result') or '')[:80]!r}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--idle", type=int, default=600)
    a = ap.parse_args()
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    cmd = command(a.db)
    (out / "command.json").write_text(json.dumps(cmd, indent=1))
    P = Proc(cmd, out / "events.jsonl", out / "stderr.txt")
    turns = []

    def turn(label, text, **kw):
        t = P.send(text)
        r = P.until_result(t, **kw)
        r.update(n=len(turns) + 1, label=label, sent=text)
        turns.append(r)
        print(line(r["n"], label, r), flush=True)
        (out / "turns.json").write_text(json.dumps(turns, indent=1))
        res = r["results"][-1] if r["results"] else {}
        if r["eof"] or res.get("is_error") or (res.get("subtype") not in (None, "success")):
            print(f"STOP at turn {r['n']}: eof={r['eof']} subtype={res.get('subtype')} is_error={res.get('is_error')}", flush=True)
            return False
        return True

    ok = turn("first+tool", "Call review_start, then tell me in one short sentence what is in front.")
    if ok:
        (out / "first-result.json").write_text(json.dumps(P.first_result, indent=1))
    for k in range(3):
        ok = ok and turn(f"ok-{k+1}", OK)
    ok = ok and turn("more", "What else can you tell me about this one?")
    ok = ok and turn("keep", "Keep it.")
    if ok:                                          # a second message written while the first turn is running
        t1 = P.send("Count slowly from one to thirty, one number per line.")
        time.sleep(0.3)
        t2 = P.send("Stop. Reply with only the word stopped.")
        r = P.until_result(t1, deadline=180, results=2)
        # also catch a third result if one more arrives shortly (e.g. each message its own turn after a merge)
        extra = P.until_result(time.monotonic(), deadline=8, results=1)
        r["after"] = extra
        r.update(n=len(turns) + 1, label="mid-turn", sent="count (t=0) + stop (t=+300ms)", second_sent_ms=round((t2 - t1) * 1000))
        turns.append(r)
        print(line(r["n"], "mid-turn", r), "| results:", [(x["ms"], x["result"][:60]) for x in r["results"]],
              "| extra:", [(x["ms"], x["result"][:60]) for x in extra["results"]], flush=True)
        (out / "turns.json").write_text(json.dumps(turns, indent=1))
        ok = not r["eof"]
    for k in range(20):
        ok = ok and turn(f"ok-x{k+1}", OK)
    if ok:
        print(f"idle {a.idle}s with stdin open ...", flush=True)
        t_idle = time.monotonic()
        stray = []
        while time.monotonic() - t_idle < a.idle:        # anything the process says while idle
            try:
                t, ev = P.q.get(timeout=5)
                stray.append(ev)
                if ev is None:
                    break
            except queue.Empty:
                pass
        print(f"events while idle: {len(stray)} {[e.get('type') if e else 'EOF' for e in stray][:10]}", flush=True)
        ok = P.p.poll() is None and turn("after-idle", OK)
    t_close = time.monotonic()
    P.p.stdin.close()
    try:
        rc = P.p.wait(30)
    except subprocess.TimeoutExpired:
        P.p.kill(); rc = f"killed after 30s ({P.p.wait()})"
    tail = P.until_result(t_close, deadline=2)
    end = {"exit_code": rc, "ms_to_exit": round((time.monotonic() - t_close) * 1000), "events_after_close": tail}
    print("close:", json.dumps({k: v for k, v in end.items() if k != "events_after_close"}), flush=True)
    (out / "end.json").write_text(json.dumps(end, indent=1))
    plain = [r["result_ms"] for r in turns if r["label"].startswith("ok") and r["result_ms"] is not None]
    if plain:
        print(f"no-tool turns: n={len(plain)} median={statistics.median(plain)}ms min={min(plain)} max={max(plain)}", flush=True)


if __name__ == "__main__":
    sys.exit(main())
