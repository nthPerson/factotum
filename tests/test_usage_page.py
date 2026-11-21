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
NOTE = ("What these runs would cost at API prices. On a subscription it is not a bill, and Claude does not report how much "
        "of the plan's limit a run used.")
FNS = ("usageMoney", "usageCount", "usageTime", "usageDay", "usageSwitchHtml", "usageHtml")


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
         "cache_write_tokens": 0, "seconds": 0.0, "untracked": 0}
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
    assert "Tokens are recorded from" in h and "earlier runs show their cost only." in h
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
