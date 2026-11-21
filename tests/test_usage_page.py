"""The Log's Usage view (Review aloud plan part 1, task 1.5): what every Claude feature ran, failed, read, wrote and would
cost at API prices, drawn from GET /api/usage. `usageHtml` and its helpers are cut out of factotum/web/app.js and run in
node on a summary shaped like the route's answer, so the figures and the sentences are checked as behaviour."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from factotum import api

JS = (Path(api.__file__).parent / "web" / "app.js").read_text(encoding="utf-8")
NODE = shutil.which("node")
LEGEND = "+ some of these runs recorded no tokens or no cost; — none of them recorded tokens."
NOTE = ("What these runs would cost at API prices. On a subscription it is not a bill, and Claude does not report how much "
        "of the plan's limit a run used.")
FNS = ("usageMoney", "usageCount", "usageTime", "usageDay", "usageSwitchHtml", "usageCost", "usageSessionsHtml", "usageHtml")


def _fn(name):
    m = re.search(rf"\n  (async )?function {name}\(", JS)
    assert m, name
    i = m.start() + 1
    ends = [x for x in (JS.find("\n  function ", i + 1), JS.find("\n  async function ", i + 1), JS.find("\n  window.", i + 1)) if x > 0]
    return JS[i:min(ends)]


def _html(summary):
    if NODE is None:
        pytest.skip("node is not installed")
    esc = re.search(r"\n  const esc = .*\n", JS).group(0)
    script = f"{esc}\n" + "\n".join(_fn(n) for n in FNS) + f"\nconsole.log(JSON.stringify(usageHtml({json.dumps(summary)})));\n"
    out = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])


def _feat(name, **kw):
    f = {"feature": name, "runs": 0, "failed": 0, "cost_usd": 0.0, "input_tokens": 0, "output_tokens": 0, "cache_read_tokens": 0,
         "cache_write_tokens": 0, "seconds": 0.0, "untracked": 0, "unknown_cost": 0}
    f.update(kw)
    return f


def _days(n, last="2026-11-20"):
    from datetime import date, timedelta
    end = date.fromisoformat(last)
    return [{"day": (end - timedelta(days=n - 1 - i)).isoformat(), "runs": 0, "cost_usd": 0.0, "tokens": 0} for i in range(n)]


def _summary(features, days=7, complete_since=None):
    total = _feat("")
    del total["feature"]
    for f in features:
        for k in total:
            total[k] += f[k]
    by_day = _days(days)
    by_day[-1].update(runs=total["runs"], cost_usd=total["cost_usd"], tokens=sum(total[k] for k in ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens")))
    return {"days": days, "complete_since": complete_since, "features": features, "by_day": by_day, "total": total,
            "today": {"runs": total["runs"], "cost_usd": total["cost_usd"]}}


def test_usage_html_draws_the_features_the_total_and_the_note():
    rec = _feat("Recordings", runs=4, cost_usd=1.5, input_tokens=120, output_tokens=15400, cache_read_tokens=2_400_000, cache_write_tokens=30000, seconds=640.0)
    chat = _feat("Chat and card conversations", runs=3, failed=1, cost_usd=0.25, input_tokens=40, output_tokens=900, seconds=42.0)
    h = _html(_summary([rec, chat], complete_since="2026-11-18"))
    assert h.index("Recordings") < h.index("Chat and card conversations")
    assert "$0.25" in h and "$1.75" in h and "$1.50" in h
    assert "Today $1.75 · last 7 days $1.75 · 7 runs" in h
    for col in ("Feature", "Runs", "Failed", "Tokens in", "Tokens out", "At API prices", "Time"):
        assert f">{col}<" in h, col
    assert NOTE in h
    assert "Tokens are recorded from Wed Nov 18; earlier runs show only the cost logged at the time." in h
    assert LEGEND not in h and "+" not in h
    assert "15.4k" in h and "11 min" in h and "42 s" in h
    assert h.count('class="ubar') == 7
    assert 'data-usagedays="7"' in h and 'data-usagedays="30"' in h
    for bad in ("NaN", "undefined", "null"):
        assert bad not in h, bad


def test_usage_html_shows_a_dash_for_tokens_nobody_recorded():
    old = _feat("Planner", runs=5, cost_usd=1.2, seconds=300.0, untracked=5)
    some = _feat("Mail triage", runs=3, cost_usd=0.004, input_tokens=10, output_tokens=200, seconds=30.0, untracked=1)
    h = _html(_summary([old, some], days=30))
    row = h[h.index("Planner"):]
    row = row[:row.index("</tr>")]
    assert row.count("—") == 2
    tri = h[h.index("Mail triage"):]
    tri = tri[:tri.index("</tr>")]
    assert "10+" in tri and "200+" in tri and "$0.0040" in tri
    assert "Tokens are recorded from" not in h
    assert h.count('class="ubar') == 30
    assert h.count(LEGEND) == 1 and h.index("</table>") < h.index(LEGEND) < h.index(NOTE)
    for bad in ("NaN", "undefined", "null"):
        assert bad not in h, bad


def test_usage_html_with_nothing_says_so():
    h = _html(_summary([]))
    assert "No Claude runs in this window." in h
    assert "<table" not in h
    for bad in ("NaN", "undefined", "null"):
        assert bad not in h, bad


def test_usage_html_shows_failures_that_cost_nothing_as_failures():
    h = _html(_summary([_feat("Ripples", runs=2, failed=2, cost_usd=0.0, untracked=2)]))
    row = h[h.index("Ripples"):]
    row = row[:row.index("</tr>")]
    assert re.search(r'<span class="bad"[^>]*>2</span>', row) and "$0.00" in row


def test_the_log_offers_usage_and_remembers_it():
    assert "['usage', 'Usage'" in JS
    remembered = re.search(r"localStorage\.getItem\('factotum\.logview'\); if \((\[[^\]]*\])\.includes\(v\)\)", JS)
    assert remembered and "'usage'" in remembered.group(1)
    assert JS.count("'/api/usage?days='") == 1
    names = JS[JS.index("const RUN_NAMES = {"):]
    names = names[:names.index("};")]
    for k in ("'ripple'", "'filing'", "'check'", "'aloud-turn': 'review aloud'"):
        assert k in names, k
    runs = _fn("runsHtml")
    assert "<th>Tokens</th>" in runs
    assert "panel.querySelectorAll('[data-usagedays]')" in JS


def test_a_feature_whose_only_run_timed_out_costs_0_plus_with_a_reason():
    late = _feat("Recordings", runs=1, failed=1, cost_usd=0.0, seconds=600.0, untracked=1, unknown_cost=1)
    paid = _feat("Planner", runs=2, cost_usd=0.6, input_tokens=10, output_tokens=20, seconds=60.0)
    h = _html(_summary([late, paid]))
    row = h[h.index("Recordings"):]
    row = row[:row.index("</tr>")]
    assert re.search(r'<span title="1 run ended without reporting a cost">\$0\.00\+</span>', row), row
    total = h[h.index(">All<"):]
    total = total[:total.index("</tr>")]
    assert "$0.60+" in total and "1 run ended without reporting a cost" in total
    plan = h[h.index("Planner"):]
    assert "$0.60+" not in plan[:plan.index("</tr>")]
    assert LEGEND in h
    two = _html(_summary([_feat("Ripples", runs=2, failed=2, untracked=2, unknown_cost=2)]))
    assert "2 runs ended without reporting a cost" in two and "$0.00+" in two


def _run_js(fns, setup, expr):
    if NODE is None:
        pytest.skip("node is not installed")
    esc = re.search(r"\n  const esc = .*\n", JS).group(0)
    names = JS[JS.index("  const RUN_NAMES = {"):]
    names = names[:names.index("};") + 2]
    script = f"{esc}\n{names}\n{setup}\n" + "\n".join(_fn(n) for n in fns) + f"\nconsole.log(JSON.stringify({expr}));\n"
    out = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])


RUNS = [{"id": 3, "kind": "sync-file", "started_at": "2026-11-20T18:00:00+00:00", "duration_ms": 600000, "cost_usd": 0, "ok": 0, "error": "timeout after 600s",
         "input_tokens": None, "output_tokens": None, "cache_read_tokens": None, "cache_write_tokens": None, "claude": 1},
        {"id": 2, "kind": "chat-turn", "started_at": "2026-11-20T17:00:00+00:00", "duration_ms": 9000, "cost_usd": 0.07, "ok": 1, "summary": "thread 1",
         "input_tokens": 12, "output_tokens": 345, "cache_read_tokens": 4000, "cache_write_tokens": 600, "claude": 1},
        {"id": 1, "kind": "mail", "started_at": "2026-11-20T16:00:00+00:00", "duration_ms": 900, "cost_usd": 0, "ok": 1, "summary": "swept",
         "input_tokens": None, "output_tokens": None, "cache_read_tokens": None, "cache_write_tokens": None, "claude": 0},
        {"id": 0, "kind": "planner-morning", "started_at": "2026-11-20T15:00:00+00:00", "duration_ms": 9000, "cost_usd": 0.3, "ok": 1, "summary": "old row",
         "input_tokens": None, "output_tokens": None, "cache_read_tokens": None, "cache_write_tokens": None, "claude": None}]
LOG_SETUP = (f"const logData = {{batches: [], runs: {json.dumps(RUNS)}, more: {{}}}}; const shownRuns = () => logData.runs; const logWhen = s => s;"
             " const logOpen = new Set(); const usageCount = n => String(n);")


def test_the_runs_tokens_cell_is_all_four_counts_with_the_split_in_its_title():
    h = _run_js(["runTokensHtml", "runsHtml"], LOG_SETUP, "runsHtml()")
    rows = h.split("<tr")[2:]
    assert "<td></td>" in rows[0] and "<td></td>" in rows[2]                 # nothing recorded: blank
    assert '<td title="12 in · 4600 cached · 345 out">4957</td>' in rows[1], rows[1]


def test_the_timeline_marks_a_claude_run_by_its_flag():
    h = _run_js(["timelineHtml"], LOG_SETUP, "timelineHtml()")
    tl = {m.group(2): m.group(1) for m in re.finditer(r'<div class="tl run ([^"]*)" data-tl="(r\d+)"', h)}
    assert "claude" in tl["r3"].split()                                        # timed out, no cost: still a Claude run
    assert "claude" in tl["r2"].split() and "claude" in tl["r0"].split()        # paid; and an old row with no flag but a cost
    assert "claude" not in tl["r1"].split()


def test_a_failed_refresh_shows_its_error_above_the_figures_it_kept():
    data = _summary([_feat("Recordings", runs=1, cost_usd=0.2, input_tokens=1, output_tokens=2, seconds=10.0)])
    data["stale"] = True
    setup = f"let usageData = {json.dumps(data)}, usageDays = 7, usageLoading = 0, usageErr = 'network down'; function loadUsage() {{ throw new Error('no reload'); }}"
    h = _run_js(["usageMoney", "usageCount", "usageTime", "usageDay", "usageSwitchHtml", "usageCost", "usageSessionsHtml", "usageHtml", "usageBody"], setup, "usageBody()")
    assert "Usage could not be read: network down" in h and "Recordings" in h
    assert h.index("network down") < h.index("Recordings")


def test_a_feature_with_one_run_reads_run_and_two_read_runs():
    one = _html(_summary([_feat("Ripples", runs=1, cost_usd=0.1)]))
    two = _html(_summary([_feat("Planner", runs=2, cost_usd=0.2)]))
    assert 'data-l="run"' in one and 'data-l="runs"' not in one
    assert 'data-l="runs"' in two and 'data-l="run"' not in two


def _sessions(rows, more=0):
    base = _summary([_feat("Review aloud", runs=1, cost_usd=0.1, input_tokens=1, output_tokens=1, seconds=3.0)])
    base.update(sessions=rows, sessions_more=more)
    return base


def _sess(**kw):
    x = {"id": 1, "started_at": "2026-11-20T18:00:00+00:00", "day": "2026-11-20", "clock": "10:00", "device": "Phone", "minutes": 4.0, "sentences": 2, "short": 3,
         "items_read": 5, "cost_usd": 0.15, "unknown_cost": 0, "seconds": 12.0}
    x.update(kw)
    return x


def test_the_sessions_table():
    h = _html(_sessions([_sess(device="<b>x</b>"), _sess(id=2, device=None, sentences=0, short=1, cost_usd=0.0, seconds=0.0),
                         _sess(id=3, sentences=1, cost_usd=0.0, unknown_cost=1, seconds=9.0)], more=7))
    assert "Review aloud sessions" in h and "<th>Started</th>" in h and "<th class=\"num\">Short answers</th>" in h
    t = h[h.index("Review aloud sessions"):]
    rows = re.findall(r"<tr>(?!<th).*?</tr>", t, re.S)
    assert len(rows) == 3
    assert "Fri Nov 20 10:00" in rows[0] and "&lt;b&gt;x&lt;/b&gt;" in rows[0] and "<b>x</b>" not in h
    assert 'data-l="sentences">2<' in rows[0] and "$0.15" in rows[0] and "12 s" in rows[0]
    assert "<td data-l=\"\">—</td>" in rows[1] and "$0.00" in rows[1] and "+" not in rows[1] and 'data-l="sentences">0<' in rows[1]
    assert '<span title="1 run ended without reporting a cost">$0.00+</span>' in rows[2] and 'data-l="sentence">1<' in rows[2]
    assert "and 7 more in this window" in t
    assert h.count(NOTE) == 1


def test_no_session_draws_nothing_and_a_window_of_only_sessions_still_shows_them():
    h = _html(_sessions([]))
    assert "Review aloud sessions" not in h and "and 0 more" not in h
    only = _summary([])
    only.update(sessions=[_sess(sentences=0, cost_usd=0.0)], sessions_more=0)
    h = _html(only)
    assert "No Claude runs in this window." in h and "Review aloud sessions" in h and "more in this window" not in h



def test_the_sessions_table_after_the_fix_pass():
    """B8: the last column is "Claude time"; a sentence handed off that never ran is "(N did not run)"; the + / — legend stands
    under the feature table, before the sessions table."""
    base = _sessions([_sess(not_run=2), _sess(id=2, not_run=0)])
    base["features"][0].update(untracked=1)
    h = _html(base)
    assert '<th class="num">Claude time</th>' in h and '<th class="num">Time</th>' in h          # the feature table keeps Time
    t = h[h.index("Review aloud sessions"):]
    rows = re.findall(r"<tr>(?!<th).*?</tr>", t, re.S)
    assert "(2 did not run)" in rows[0] and "did not run" not in rows[1]
    assert h.index('class="hint ulegend"') < h.index("Review aloud sessions") < h.index(NOTE)
