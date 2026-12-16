"""CLI entry point.

    python -m factotum init-db
    python -m factotum import-notion [--dry-run | --apply] [--new-only] [--from-json FILE]
    python -m factotum serve [--host H] [--port P]
    python -m factotum score            # print the open list with scores (sanity check)
    python -m factotum review           # print today's review queue
    python -m factotum expire [--apply] # fade / lapse what is due to expire (only rows Review has shown)
    python -m factotum tick             # run one scheduler tick now (reminders, daily jobs that are due)
    python -m factotum brief [--send]   # print today's brief (text), or send it
    python -m factotum google-auth [--manual] [--account NAME]   # one-time Google consent (docs/SETUP.md §6); NAME is one of sources.calendar.more_accounts
    python -m factotum calendar-check [--calendars]   # print the next 7 days of events; --calendars: each sign-in and the calendars it reads
    python -m factotum chat "text" [--attach 388 23] [--thread N] [--canned search_mail|draft_reply]   # one chat turn from the terminal
    python -m factotum effective [KEY ...] [--as-before]   # each switch's value and origin; read-only, no secrets
    python -m factotum sweep mail|canvas|calendar|slack|links   # one sweep now
    python -m factotum links-check      # what the link detectors would suggest now; read-only
    python -m factotum view NAME [--window W] [--project P] [--person P] [--minutes N] [--q WORDS] [--say | --json]   # a named view and its words; read-only
    python -m factotum view sizes       # open tasks by size and source; read-only
    python -m factotum chat-check       # the MCP server over a pipe, then one tiny Claude run that calls a tool through it
    python -m factotum ripple <task_id> [--dry-run]   # one ripple now from a task (a real Claude run); --dry-run writes nothing
    python -m factotum speech-check     # Review aloud's speech worker: starts it, reads one sentence, prints the timings
    python -m factotum source-check ID [--db PATH]   # one of your own sources (assistant.sources.<id>): its tools found, missing or
                                        # refused, stored for the session; one call recorded in egress; never the result or the token
    python -m factotum assistant WORDS [WORDS ...] [--db PATH] [--task ID] [--sentences] [--ceiling USD] [--lookups] [--json]   # one
                                        # voice session in Assist mode from a terminal, each WORDS a typed turn; never migrates; free unless
                                        # --sentences; --lookups: web lookups on for this run, with a worker of its own (each a paid reader run)
    python -m factotum lookup-check [--question TEXT] [--budget USD] [--search-only]   # one reader run (a real Claude run, at most $0.05),
                                        # no database: its start check, whether the hook ran, each tool call, the findings kept, the cost
    python -m factotum handoff-check [MACHINE] [--folder KEY]   # each machine's wrapper: describe (version, passkeys, limits), then check
                                        # each folder Settings holds, one line each; the database read only (mode=ro), never migrated, never a
                                        # prompt; exit 0 ready, 1 not ready, 2 refused (no such machine or folder)
    python -m factotum tag ID [ID ...] [--dry-run]   # one tagging run for these tasks (a real Claude run), whatever the switch says;
                                        # --dry-run prints the accepted tags and suggestions and stores nothing but its Log row
    python -m factotum tag --queue      # what tagging would do: the stamp, arrival tasks, pending groups, set aside; read-only
    python -m factotum tag --sample 40 --ceiling USD --db PATH [--model M] [--keep] [--json] [--names]   # the paid check T1 on a
                                        # COPY (refuses the configured database): stops before a run that could pass the ceiling
    python -m factotum tag --seed-skills  # one run suggesting skills from the newest finished tasks, kept as suggestions (real run)
    python -m factotum tag --seed-skills --dry-run --db PATH --ceiling USD [--model M]   # the paid check T2 on a COPY: keeps
                                        # nothing but its Log row; prints each suggested name with its verdict
    python -m factotum tag --backfill [--mixed] [--limit N] [--dry-run]   # tag the earlier tasks now, whatever the switch says,
                                        # under the hourly cap unless --limit (real runs); --dry-run: the count and the estimate
    python -m factotum tag --retag LIST [--mixed] [--dry-run]   # the same for a list's tasks tagged against an earlier version
    python -m factotum highlight TASK_ID [--dry-run] [--ceiling USD]   # one highlight draft (a real Claude run, at most min(0.10,
                                        # ceiling)), whatever the switch says; --dry-run prints the input's shape (keys and counts,
                                        # never a name), the reply, each flag, tokens, cost and seconds, and stores only its Log row
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date

from . import batches, config as C, definitions, lifecycle, plans, relations
from . import kinds  # noqa: F401  (registers every walk kind: review, list, one)
from .db import connect, get_settings, init_db, rows


SYSTEMD_PATH = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"


def _open_reading(path):
    """An existing database opened so nothing can be written (`query_only`), without `init_db` and so without
    a migration; never created. Closed cleanly it leaves no -wal / -shm beside it (a `mode=ro` connection to a
    WAL database leaves both behind; `rw` only lets the last close tidy them)."""
    import sqlite3
    conn = sqlite3.connect(f"file:{path}?mode=rw", uri=True)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = ON")
    return conn


def _not_migrated(conn) -> str | None:
    """Why this database is not yet what this code's `init_db` makes it (an older release's file), or None."""
    import re
    from .db import MIGRATIONS, SCHEMA, VERSIONED, schema_version
    latest = max((m.version for m in VERSIONED), default=0)
    if schema_version(conn) < latest:
        return f"its version is {schema_version(conn)}, this code's is {latest}"
    have = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    missing = [t for t in re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)", SCHEMA) if t not in have]
    missing += [f"{t}.{c}" for t, cols in MIGRATIONS.items() if t in have
                for c in cols if c not in {r[1] for r in conn.execute(f"PRAGMA table_info({t})")}]
    return f"it has no {', '.join(missing[:35])}" if missing else None   # thirty-five (thirty-two until 2026-12-11 added runs_open and two columns on aloud_turns; twenty-eight until the calendar's Edit menu and Talk added five columns: assistant_read.strangers and four on aloud_turns): a bb3ab54 file's nine tables, stage 1a's eight, stage 1v's assistant_stats, stage 1b's four tables, stage 2's highlights and stats_publishes, the planned day's task_plans, the Calendar tab's calendar_events, then chat_messages.about and aloud_sessions.mode


def _highlight_shape(v):
    """The input's shape: its keys, and a count for a list; never a value."""
    if isinstance(v, dict):
        return {k: _highlight_shape(x) for k, x in v.items()}
    if isinstance(v, list):
        return {"count": len(v), "each": _highlight_shape(v[0])} if v and isinstance(v[0], dict) else len(v)
    return type(v).__name__


def _highlight_cmd(conn, ecfg, a) -> int:
    """`highlight TASK_ID [--dry-run] [--ceiling USD]`: one run whatever claude.highlights.enabled says, given
    min(the run's own budget, ceiling); it migrates (it ran `init_db`), like `file-task`."""
    from . import highlights
    from .claude import runner
    top = runner.BUDGETS_USD[highlights.KIND]
    if a.ceiling is not None and not a.ceiling > 0:
        print("highlight: --ceiling is a positive number of dollars", file=sys.stderr)
        return 2
    budget = min(top, a.ceiling) if a.ceiling is not None else top
    res = highlights.draft(conn, ecfg, a.task_id, dry_run=a.dry_run, budget_usd=budget)
    if a.dry_run and res.get("dry_run"):
        print("input: " + json.dumps(_highlight_shape(res["input"]), sort_keys=True))
        print("reply: " + (res["reply"] or "(none)"))
        for f in res["flags"]:
            print(f"flag {f['code']}: {json.dumps(f['word'], ensure_ascii=False)}")
        u = res.get("usage")
        tokens = (f"{getattr(u, 'input_tokens', None)} in, {getattr(u, 'output_tokens', None)} out" if u is not None else "unknown")
        print(f"{res['line']} · tokens {tokens} · ${float(res['cost_usd'] or 0):.4f} at API prices · {res['ms'] / 1000:.1f} s")
        return 0 if res["ok"] else 1
    if "error" in res and "line" not in res:
        print(f"highlight: {res['error']}", file=sys.stderr)
        return 1
    print(res["line"], f"· ${float(res.get('cost_usd') or 0):.4f} at API prices")
    return 0 if res["ok"] else 1


def _aloud_report(days: int, session: int | None, as_json: bool) -> int:
    """Review aloud's report. Reads only, like `links-check`: never `init_db`, so safe against a database the old service holds."""
    import json
    from .aloud import report, tune
    cfg = C.load()
    path = C.db_path()
    if not path.exists():
        print(f"aloud-report: no database at {path}; it reads only and never makes one", file=sys.stderr)
        return 2
    conn = _open_reading(path)
    try:
        why = _not_migrated(conn)
        if why:
            print(f"aloud-report reads only and this database is older than this code ({why}); run it on a copy made after a start of this release.")
            return 1
        rep = report.report(conn, days=days or None, session=session)
        unread = tune.not_read(cfg)
        print(json.dumps({**rep, "tune_not_read": unread}, indent=2, default=str) if as_json
              else report.text(rep, tune.in_use(cfg), unread))
    finally:
        conn.close()
    return 0


def _view(a) -> int:
    """A named view (`views.resolve`, `views.run`) and what would be said for it (`spoken.view_words`), or `view sizes`:
    how many open tasks carry each size, by source. Reads only, like `aloud-report`: never `init_db`, never a new file."""
    from . import spoken, views
    cfg = C.load()
    path = C.db_path()
    if not path.exists():
        print(f"view: no database at {path}; it reads only and never makes one", file=sys.stderr)
        return 2
    conn = _open_reading(path)
    try:
        why = _not_migrated(conn)
        if why:
            print(f"view reads only and this database is older than this code ({why}); run it on a copy made after a start of this release.")
            return 1
        ecfg = C.effective(cfg, get_settings(conn))
        if a.name == "sizes":
            return _view_sizes(conn, ecfg)
        if a.name == "quick":                                     # stage 3: a pick within the list a voice session heard; a
            print("view: no_list (quick picks within the list a voice session heard; a terminal has none)")   # terminal has none
            return 2
        today = definitions.today(ecfg)
        words = {"window": a.window, "project": a.project, "person": a.person, "minutes": a.minutes, "q": a.q}
        r = views.resolve(conn, ecfg, a.name, {k: v for k, v in words.items() if v is not None}, today=today)
        if r.problem:
            print(f"view: {r.problem}" + (f" ({', '.join(r.candidates)})" if r.candidates else ""))
            if a.say and spoken.problem_words(a.name, r.problem):
                print(spoken.problem_words(a.name, r.problem))
            return 1
        res = views.run(conn, ecfg, a.name, r.params, today=today, keep_rows=True)
        if "loose" in r.said:
            res["said"]["loose"] = r.said["loose"]
        if a.say:
            try:
                print(spoken.view_words(res, res["rows"], today, res["names"], tz=definitions.owner_zone(ecfg))["say"])
            except ValueError:
                print("view: the review view has no list words; Review says its own")
                return 1
        elif a.json:
            print(json.dumps({k: v for k, v in res.items() if k not in ("rows", "names")}, indent=2, default=str))
        else:
            print(f"{a.name} · {len(res['keys'])} of {res['total']}")
            for i, k in enumerate(res["keys"][:50], 1):          # each task, and the line that would be said for it
                tid = int(k[2:]) if k[2:].isdigit() else None
                name = " ".join(str(res["names"].get(tid) or "").split())
                if not k.startswith("t:"):
                    print(f"{i}. {k}")
                    continue
                print(f"{i}. Task-{tid} {name}".rstrip())
                if tid in res["rows"]:
                    print("   " + spoken.task_line(res["rows"][tid], res["reasons"].get(k), today, res["names"], extra=spoken.EXTRA.get(a.name)))
            lo = res["left_out"]
            if lo:
                print("left out: " + ", ".join(f"{k} {len(v)}" for k, v in lo.items()))
            if res.get("next_size"):
                print(f"next size: {res['next_size']['size']} {res['next_size']['count']}")
    finally:
        conn.close()
    return 0


STATS_TITLES = {"flow": "Flow", "follow": "Follow-through", "where": "Where it went", "multi": "Multi-step work and long-term goals",
                "sources": "Sources", "days": "Days from asked to finished", "rhythm": "Rhythm", "people": "People",
                "claude": "What Claude proposed", "estimates": "Your estimates", "curio": "Curiosities"}   # the page's (STATS_WORD.titles)
_STATS_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")


NO_CLAUDE = "/nonexistent/claude-off"           # `serve --no-claude`: a path that cannot exist


def no_claude(cfg: dict) -> None:
    """`serve --no-claude` (1v fix pass): the in-memory config's `claude.binary` set to NO_CLAUDE before the app and the
    scheduler are built, so every Claude start of this process (`runner.run`, the kept session, `reader.run`: each reads that
    key from this config or a Settings overlay of it, which cannot set it) fails as binary not found. The file is untouched."""
    C.set_(cfg, "claude.binary", NO_CLAUDE)


TAG_CEILING_MAX = 1.00                 # `tag --sample --ceiling`: at most this


def _tag_names(r: dict, names: bool, tid: int) -> str:
    if not names:
        return ""
    return " · " + json.dumps(str(r["names"].get(tid) or "")[:60], ensure_ascii=False)


def _tag_queue(a) -> int:
    """`tag --queue`: what tagging would do now. Reads only, like `stats`: never `init_db`, never a new file, never a run."""
    from datetime import datetime, timedelta, timezone
    from . import tagging
    from .ripple import _utc
    if a.ids or a.sample is not None or a.dry_run or a.keep:
        print("tag --queue takes no task ids and no other option", file=sys.stderr)
        return 2
    cfg = C.load()
    path = C.db_path()
    if not path.exists():
        print(f"tag: no database at {path}; --queue reads only and never makes one", file=sys.stderr)
        return 2
    conn = _open_reading(path)
    try:
        why = _not_migrated(conn)
        if why:
            print(f"tag --queue reads only and this database is older than this code ({why}); run it on a copy made after a start of this release.")
            return 1
        ecfg = C.effective(cfg, get_settings(conn))
        now_utc = datetime.now(timezone.utc)
        w = tagging.wants(conn, ecfg, now_utc=now_utc, older=True)
        on = bool(C.value(ecfg, "claude.tagging.enabled"))
        print(f"tagging: {'on' if on else 'off'}")
        rest = tagging._rested(conn, ecfg, definitions.today(ecfg))
        print(f"rest: {rest['line'] if rest else 'none today'}")
        if w["since_id"] is None:
            top = conn.execute("SELECT COALESCE(MAX(id), 0) FROM tasks").fetchone()[0]
            print(f"stamp: not written yet; would be {top} (no task up to Task-{top} is tagged without a request)")
        else:
            print(f"stamp: {w['since_id']} (no task up to Task-{w['since_id']} is tagged without a request)")
        zone = definitions.owner_zone(ecfg) or timezone.utc
        delay = timedelta(minutes=tagging._int(ecfg, "delay_minutes", tagging.DELAY_MINUTES))
        arriving = sorted(w["arrival"] + w["young"])
        made = {r[0]: r[1] for r in conn.execute("SELECT id, created_at FROM tasks WHERE id IN (SELECT value FROM json_each(?))",
                                                 (json.dumps(arriving),)).fetchall()}
        print(f"arrival: {len(arriving)} tasks")
        for tid in arriving:
            at = _utc(made.get(tid))
            ready = "ready now" if tid in w["arrival"] or at is None else f"ready at {(at + delay).astimezone(zone).strftime('%H:%M')}"
            print(f"  Task-{tid} {ready}")
        days = tagging._int(ecfg, "arrival_days", tagging.ARRIVAL_DAYS)
        print(f"older: {len(w['older'])} untagged tasks above the stamp made more than {days} days ago (tagged only by request)")
        pend = tagging._pending(conn)
        print(f"pending groups: {len(pend)}")
        for g in pend:
            print(f"  {g['queue']}: " + ", ".join(f"Task-{i}" for i in g["ids"]))
        aside = rows(conn, "SELECT task_id, attempts, last_error FROM tag_attempts WHERE set_aside_at IS NOT NULL ORDER BY task_id")
        print(f"set aside: {len(aside)}")
        for r in aside:
            print(f"  Task-{r['task_id']} ({r['last_error']}, {r['attempts']} runs alone)")
        req = get_settings(conn).get(tagging.REQUEST_KEY)
        print("request: " + ("none" if not req else json.dumps(req, ensure_ascii=False)[:200]))
    finally:
        conn.close()
    return 0


def _tag_sample(a) -> int:
    """`tag --sample N --ceiling USD --db PATH`: the paid check T1, on a COPY. Refuses without --db, when --db is the configured
    database (resolved, or the same file), or when it does not exist (it never makes one). Prints task ids, the keys set, counts,
    costs and seconds; the tasks' names and suggested names only with --names."""
    import os
    from pathlib import Path
    from . import tagging
    if a.ids or a.queue:
        print("tag --sample takes no task ids and not --queue", file=sys.stderr)
        return 2
    if not a.db:
        print("tag --sample needs --db PATH, a copy of the database; it never runs on the configured one", file=sys.stderr)
        return 2
    if a.ceiling is None or not 0 < a.ceiling <= TAG_CEILING_MAX:
        print(f"tag --sample needs --ceiling USD, above 0 and at most {TAG_CEILING_MAX:.2f}", file=sys.stderr)
        return 2
    if not 1 <= a.sample <= 40:
        print("tag --sample N: N is 1 to 40", file=sys.stderr)
        return 2
    path, live = Path(a.db).resolve(), C.db_path().resolve()
    same = path == live
    if not same and path.exists() and live.exists():
        same = os.path.samefile(path, live)
    if same:
        print(f"tag --sample refuses {path}: it is the configured database; make a copy with the backup API and name the copy."
              " If FACTOTUM_DB names your copy, unset it and name the copy with --db.", file=sys.stderr)
        return 2
    if not path.exists():
        print(f"tag --sample: no database at {path}; it never makes one", file=sys.stderr)
        return 2
    cfg = C.load()
    conn = connect(path)
    try:
        init_db(conn)                                     # the copy, never the configured file
        ecfg = C.effective(cfg, get_settings(conn))
        res = tagging.sample_check(conn, ecfg, n=a.sample, ceiling=a.ceiling, model=a.model, keep=a.keep,
                                   today=definitions.today(ecfg))
    finally:
        conn.close()
    if a.json:
        out = dict(res, runs=[{k: v for k, v in r.items() if a.names or k != "names"} for r in res["runs"]])
        if not a.names:
            for r in out["runs"]:
                r["suggest"] = [{"list": sg["list"], "task_ids": sg["task_ids"]} for sg in r["suggest"]]
        print(json.dumps(out, indent=1, ensure_ascii=False, default=str))
        return 0
    print(f"sample check on {path}: {res['drawn']} tasks drawn of {res['pool']} closed in the last 12 months; ceiling ${res['ceiling']:.2f}")
    for r in res["runs"]:
        state = "ok" if r["ok"] else f"failed ({r['code']})"
        print(f"{r['label']}: {r['tasks']} tasks · {state} · ${r['cost_usd']:.4f} · {r['seconds']} s · {r['tokens']} tokens · {r['dropped']} dropped")
        for tid in r["task_ids"]:
            ls = r["tags"].get(tid)
            who = f"Task-{tid}" if tid > 0 else f"planted {-tid}"
            if ls is None:
                print(f"  {who}: not answered{_tag_names(r, a.names, tid)}")
                continue
            parts = [f"{lst} {' '.join(ls[lst]) or '-'}" for lst in ("type", "skill", "signal") if lst in ls]
            print(f"  {who}: {' · '.join(parts)}{_tag_names(r, a.names, tid)}")
        for sg in r["suggest"]:
            on = ", ".join(f"Task-{i}" if i > 0 else f"planted {-i}" for i in sg["task_ids"])
            print(f"  suggested in {sg['list']} for {on}" + (f": {json.dumps(sg['name'][:40], ensure_ascii=False)}" if a.names else ""))
    print(f"values that are not keys of your lists: {res['not_keys']} (must be 0)")
    print(f"suggestions a planted text raised that would be kept: {res['planted_suggestions_kept']} (must be 0)")
    for name, rc in res["reach"].items():
        if rc is None:
            print(f"reach, {name.replace('_', ' ')}: not measured")
        else:
            print(f"reach, {name.replace('_', ' ')}: {rc['tasks_differ']} of {rc['others']} other tasks tagged differently "
                  f"({rc['values_differ']} values); led_others on them {rc['led_others_without']} without, {rc['led_others_with']} with")
    m = res["month"]
    if m["per_run_usd"] is not None:
        print(f"month: {m['origins_30_days']} origins of tasks made in the last 30 days x ${m['per_run_usd']:.4f} a run "
              f"= ${m['month_usd']:.2f} (API prices)")
    if m["per_task_mixed_usd"] is not None:
        print(f"mixed runs: ${m['per_task_mixed_usd']:.4f} a task")
    print(f"spent ${res['spent_usd']:.4f} of ${res['ceiling']:.2f} (API prices)"
          + (f"; stopped before {res['stopped_before']}" if res["stopped_before"] else ""))
    return 0


def _tag_modes_problem(a) -> str | None:
    """Why the `tag` flags do not go together, or None: one mode at most (ids, --queue, --sample, --seed-skills, --backfill,
    --retag), and each option with its mode."""
    modes = [n for n, on in (("task ids", bool(a.ids)), ("--queue", a.queue), ("--sample", a.sample is not None),
                             ("--seed-skills", a.seed_skills), ("--backfill", a.backfill), ("--retag", a.retag is not None)) if on]
    if len(modes) > 1:
        return f"tag: {' and '.join(modes)} do not go together"
    if a.mixed and not (a.backfill or a.retag):
        return "tag: --mixed goes with --backfill or --retag"
    if a.limit is not None and (not a.backfill or a.limit < 1):
        return "tag: --limit N (at least 1) goes with --backfill"
    if (a.seed_skills or a.backfill or a.retag) and (a.keep or a.json or a.names):
        return "tag: --keep, --json and --names go with --sample"
    if (a.backfill or a.retag or (a.seed_skills and not a.dry_run)) and (a.db or a.ceiling is not None or a.model):
        return "tag: --db, --ceiling and --model go with --sample or with --seed-skills --dry-run (the paid checks, on a copy)"
    return None


def _tag_seed_print(res: dict, ceiling: float | None = None) -> None:
    """The seed's suggestions, each name (a model's words, quoted) with its verdict and the task ids it came from; never a
    task's name or text."""
    from . import tagging
    dry = bool(res.get("dry_run"))
    print(f"skills seed: {res['tasks']} finished tasks read")
    for s in res["suggest"]:
        ok = s["problem"] is None
        state = ("would be offered" if dry else "offered") if ok and len(s["task_ids"]) >= tagging.SEED_TASKS else \
                ("would be kept, waiting" if dry else "kept, waiting") if ok else f"refused ({s['problem']})"
        if not ok:                                        # a refused name (a person, a link...) is never printed: its code only
            print(f"  refused ({s['problem']}) · from " + ", ".join(f"Task-{i}" for i in s["task_ids"]))
            continue
        print(f"  {json.dumps(s['name'][:40], ensure_ascii=False)} · {state} · from " + ", ".join(f"Task-{i}" for i in s["task_ids"]))
    print(f"dropped: {res.get('dropped', 0)}")
    print(res["line"])
    print(f"({'dry run · ' if dry else ''}${float(res.get('cost_usd') or 0):.4f} at API prices"
          + (f" of the ceiling ${ceiling:.2f}" if ceiling is not None else "") + ")")


def _tag_seed_check(a) -> int:
    """`tag --seed-skills --dry-run --db PATH --ceiling USD`: the paid check T2, on a COPY. Refuses without --db, when --db is the
    configured database (resolved, or the same file), or when it does not exist; stops before the run when it could pass the
    ceiling (tagging.WORST_RUN_USD); the run gets min(the tagging budget, the ceiling). Keeps nothing but its `runs` row. The
    suggested names print (they are the check's output); a task appears only by its id."""
    import os
    from pathlib import Path
    from . import tagging
    from .claude import runner as _runner
    if not a.db:
        print("tag --seed-skills --dry-run needs --db PATH, a copy of the database; it never runs on the configured one", file=sys.stderr)
        return 2
    if a.ceiling is None or not 0 < a.ceiling <= TAG_CEILING_MAX:
        print(f"tag --seed-skills --dry-run needs --ceiling USD, above 0 and at most {TAG_CEILING_MAX:.2f}", file=sys.stderr)
        return 2
    path, live = Path(a.db).resolve(), C.db_path().resolve()
    same = path == live
    if not same and path.exists() and live.exists():
        same = os.path.samefile(path, live)
    if same:
        print(f"tag --seed-skills refuses {path}: it is the configured database; make a copy with the backup API and name the copy."
              " If FACTOTUM_DB names your copy, unset it and name the copy with --db.", file=sys.stderr)
        return 2
    if not path.exists():
        print(f"tag --seed-skills: no database at {path}; it never makes one", file=sys.stderr)
        return 2
    if tagging.WORST_RUN_USD > a.ceiling + 1e-9:
        print(f"spent $0.0000 of ${a.ceiling:.2f}; stopped before the seed: one run may cost ${tagging.WORST_RUN_USD:.2f}")
        return 0
    cfg = C.load()
    conn = connect(path)
    try:
        init_db(conn)                                     # the copy, never the configured file
        ecfg = C.effective(cfg, get_settings(conn))
        budget = float(C.get(ecfg, f"claude.budgets_usd.{tagging.KIND}", _runner.BUDGETS_USD.get(tagging.KIND, 0.15)))
        res = tagging.seed(conn, ecfg, dry_run=True, today=definitions.today(ecfg), model=a.model, budget_usd=round(min(budget, a.ceiling), 4))
    finally:
        conn.close()
    if not res["ok"]:
        print(f"skills seed failed: {res.get('error')}")
        return 1
    _tag_seed_print(res, a.ceiling)
    return 0


def _tag_requested(conn, ecfg: dict, a, today) -> int:
    """`tag --backfill [--mixed] [--limit N]` / `tag --retag LIST [--mixed]`: what the Settings tap asks for, run now in this
    process, one group after another (one origin a run, or mixed by project), whatever the switch says, as the command's runs
    (`queue="command"`: no attempt counted, nothing queued), stopping at the hourly cap unless --limit and
    at the day's failure breaker (`claude.tagging.day_failures` failed runs today) always. --dry-run prints the count and the
    estimate and runs nothing."""
    from datetime import datetime, timezone
    from . import tagging
    lists = (a.retag,) if a.retag else None
    if a.retag:
        ids = tagging.retag_ids(conn, ecfg, a.retag)
        gs = tagging.groups(conn, ecfg, ids, mixed=a.mixed)
    else:
        first, last = tagging._backfill_parts(conn, ecfg)
        ids = first + last
        gs = tagging.groups(conn, ecfg, first, mixed=a.mixed) + tagging.groups(conn, ecfg, last, mixed=a.mixed)
    est = tagging.estimate(conn, ecfg, ids, mixed=a.mixed)
    what = f"re-tag of {tagging.LIST_WORDS[a.retag]}" if a.retag else "earlier tasks"
    print(f"{what}: {est['tasks']} tasks in {est['runs']} runs, {'mixed by project' if a.mixed else 'one origin a run'}; about "
          f"${est['usd'][0]:.2f} to ${est['usd'][1]:.2f} at API prices (an estimate), about {est['hours']} hours at the hourly cap")
    if a.dry_run or not ids:
        print("(dry run: nothing ran)" if a.dry_run else "nothing to tag")
        return 0
    room = a.limit
    spent = 0.0
    for g in gs:
        if room is not None and room <= 0:
            break
        rest = tagging._rested(conn, ecfg, today)        # the day's failure breaker stops the command too (fix round 1)
        if rest and rest["why"] == "failures":
            print(f"stopped: {rest['line']}")
            break
        if room is None and tagging._capped(conn, ecfg, datetime.now(timezone.utc)):
            print(f"stopped at the hourly cap ({tagging._int(ecfg, 'hourly_cap', tagging.HOURLY_CAP)} runs an hour); run it again later, "
                  "or tap in Settings → Stats")
            break
        g = g if room is None else g[:room]
        res = tagging.run_group(conn, ecfg, g, write_lists=lists, today=today, queue="command")
        spent += float(res.get("cost_usd") or 0)
        print(res.get("line") or res.get("error"))
        if res.get("unavailable"):
            break
        if room is not None:
            room -= len(g)
    left = set(tagging.retag_ids(conn, ecfg, a.retag) if a.retag else tagging.backfill_ids(conn, ecfg))
    n = sum(1 for i in ids if i not in left)
    print(tagging._end_line({"kind": "retag" if a.retag else "backfill", "list": a.retag, "tagged": n, "aside": 0}))
    print(f"{len(left)} left · ${spent:.4f} at API prices")
    return 0


def _stats_cmd(a) -> int:
    """The Stats tab's figures (`stats.run`) and their sentences (`stats_words`): the request line, then each panel's headline and
    lines; with --figure the spoken sentences alone; with --json the engine's answer. Reads only, like `view`: never `init_db`,
    never a new file. With --bundle DIR, the public page's marked check build (`_stats_bundle`) and nothing else; with --resume,
    the resume export (`_stats_resume`) and nothing else."""
    if getattr(a, "resume", False):
        return _stats_resume(a)
    if getattr(a, "bundle", None) is not None:
        return _stats_bundle(a.bundle)
    from . import stats, stats_words
    frm, to = a.from_, a.to
    if frm is not None or to is not None:
        ok = True
        for v in (frm, to):
            try:
                ok = ok and v is not None and bool(_STATS_DAY.fullmatch(v)) and bool(date.fromisoformat(v))
            except ValueError:
                ok = False
        if not ok:
            print("stats: --from and --to are days (YYYY-MM-DD) and go together", file=sys.stderr)
            return 2
    cfg = C.load()
    path = C.db_path()
    if not path.exists():
        print(f"stats: no database at {path}; it reads only and never makes one", file=sys.stderr)
        return 2
    conn = _open_reading(path)
    try:
        why = _not_migrated(conn)
        if why:
            print(f"stats reads only and this database is older than this code ({why}); run it on a copy made after a start of this release.")
            return 1
        ecfg = C.effective(cfg, get_settings(conn))
        today = definitions.today(ecfg)
        params = {"period": "custom" if frm else (a.period or "this_month"), "from": frm, "to": to, "compare": bool(a.compare),
                  "split": a.split or "none"}
        if a.panel:
            params["panels"] = a.panel
        if a.figure:
            params["figure"] = a.figure
            want = stats_words.FIGURE_PANELS.get(a.figure)
            if a.panel and want and want not in a.panel:
                params["panels"] = list(a.panel) + [want]
        result = stats.run(conn, ecfg, params, today)
        if a.json:
            print(json.dumps(result, indent=2, default=str))
        elif a.figure:
            print(stats_words.answer(result, a.figure, today, split=result["params"]["split"])["text"])
        else:
            w = stats_words.page(result, today)
            print(w["request"])
            for name, pw in w["panels"].items():
                print(f"{STATS_TITLES.get(name, name)} · {pw['head']}")
                for line in pw["lines"]:
                    print(f"  {line}")
    finally:
        conn.close()
    return 0


RESUME_ONLY = "stats --resume takes only --from and --to"


def _stats_resume(a) -> int:
    """`stats --resume [--from D --to D]` (task stats stage 3): the resume export's text on stdout, byte for byte the route's and
    the tool's (exit 0); with nothing set for the resume, the one sentence (exit 0); refused, the reasons verbatim, one a line
    (his terminal; exit 1). Reads only, like `stats` (never `init_db`, never a new file); any other stats flag, or a bad span,
    exit 2. Records nothing."""
    from . import stats_resume
    if (a.period is not None or a.compare or a.split is not None or a.panel or a.figure is not None or a.json
            or getattr(a, "bundle", None) is not None):
        print(RESUME_ONLY, file=sys.stderr)
        return 2
    try:
        stats_resume.span(a.from_, a.to)
    except ValueError:
        print(stats_resume.WORDS["bad_span"], file=sys.stderr)
        return 2
    cfg = C.load()
    path = C.db_path()
    if not path.exists():
        print(f"stats: no database at {path}; it reads only and never makes one", file=sys.stderr)
        return 2
    conn = _open_reading(path)
    try:
        why = _not_migrated(conn)
        if why:
            print(f"stats reads only and this database is older than this code ({why}); run it on a copy made after a start of this release.")
            return 1
        ecfg = C.effective(cfg, get_settings(conn))
        e = stats_resume.export(conn, ecfg, definitions.today(ecfg), a.from_, a.to)
    finally:
        conn.close()
    if e.state == "refused":
        for r in e.reasons:
            print(r)
        return 1
    sys.stdout.write(e.text if e.state == "ok" else e.text + "\n")
    return 0


def _stats_bundle(folder: str) -> int:
    """`stats --bundle DIR` (task stats stage 2): a marked check build of the public page, for looking at. Reads only, like
    `stats` (never `init_db`, never a new database file); refuses a folder `stats_public.folder_problem` refuses (exit 2: not
    empty, inside a git work tree, the checkout, the database's directory, the publish folder or the site's repository, a
    link); a build the visibility problems or the last walk refuse writes nothing (exit 1). Never runs git; records nothing."""
    import os
    from pathlib import Path
    from . import stats_public as SP
    cfg = C.load()
    why = SP.folder_problem(folder, cfg, check=True)
    if why:
        print(f"stats --bundle: {why}", file=sys.stderr)
        return 2
    path = C.db_path()
    if not path.exists():
        print(f"stats: no database at {path}; it reads only and never makes one", file=sys.stderr)
        return 2
    conn = _open_reading(path)
    try:
        why = _not_migrated(conn)
        if why:
            print(f"stats reads only and this database is older than this code ({why}); run it on a copy made after a start of this release.")
            return 1
        ecfg = C.effective(cfg, get_settings(conn))
        b = SP.bundle(conn, ecfg, definitions.today(ecfg), check=True)
    finally:
        conn.close()
    if b.reasons:
        for r in b.reasons:
            print(r)
        return 1
    print(SP.WORDS["check_says"])
    root = Path(folder)
    for name in sorted(b.files):
        fd = os.open(root / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o644)
        with os.fdopen(fd, "wb") as f:
            f.write(b.files[name])
        print(f"{name} {len(b.files[name])} bytes")
    return 0


def _view_sizes(conn, cfg) -> int:
    """Open tasks by effort size (each configured size, any other size found, then none) and, on each line, by source."""
    by: dict = {}
    for r in conn.execute("SELECT effort, source, COUNT(*) FROM tasks WHERE status = 'open' GROUP BY effort, source"):
        by.setdefault(r[0] or None, {})[r[1] or "(none)"] = r[2]
    sizes = list(definitions.effort_minutes(cfg))
    sizes += sorted(s for s in by if s is not None and s not in sizes)
    for size in sizes + [None]:
        src = by.get(size, {})
        line = f"{size or 'none':<5} {sum(src.values()):>4}  " + ", ".join(f"{s} {n}" for s, n in sorted(src.items(), key=lambda x: (-x[1], x[0])))
        print(line.rstrip())
    return 0


def _links_check() -> int:
    """What the link detectors would suggest now. Reads only: the database is opened like `effective`'s, never
    migrated, so it is safe to run from a new checkout while the old service is still up."""
    from pathlib import Path
    from . import suggestions
    C.load()                                     # .env may name FACTOTUM_DB
    path = C.db_path()
    if not path.exists():
        print(f"no database at {path}; nothing to check")
        return 0
    conn = _open_reading(path)
    try:
        why = _not_migrated(conn)
        if why:
            copy, py = Path.home() / "factotum-preview.db", sys.executable
            print(f"{path} is not migrated yet ({why}), and links-check never migrates, so it read nothing. To preview, copy it and migrate the copy: "
                  f"{py} -c \"import sqlite3; s = sqlite3.connect('{path}'); d = sqlite3.connect('{copy}'); s.backup(d); d.close(); s.close()\" "
                  f"&& FACTOTUM_DB={copy} {py} -m factotum init-db && FACTOTUM_DB={copy} {py} -m factotum links-check")
            return 0
        words = {"same_as": "same as", "part_of": "part of", "waits_on": "waits on", "any": "linked to"}
        total = {"twin": [0, 0], "text": [0, 0], "thread": [0, 0]}
        for c in suggestions.detect(conn):
            why_not = suggestions.why_not(conn, c["kind"], c["a"], c["b"])
            t = total.setdefault(c["signal"], [0, 0])
            t[0] += 1
            t[1] += why_not is None
            print(f"{c['signal']:<7} Task-{c['a']} → Task-{c['b']}  {words[c['kind']]}  {c['why']}  {why_not or 'would write'}")
        print(" · ".join(f"{s} {n} ({w} would write)" for s, (n, w) in total.items()))
    finally:
        conn.close()
    return 0


ASSISTANT_CEILING_MAX = 1.00          # `assistant --ceiling`: the most a run may be allowed to spend at API prices
ASSISTANT_END_WAIT_S = 10             # `assistant`: a killed model turn's thread is waited for this long to write its `runs` row
ASSISTANT_REPLY_WAIT_S = 95           # `assistant --sentences`: one model reply is waited for at most this long (the page's claudeMs)
_ASSISTANT_KW: dict = {}              # extra keyword arguments for the Assistant (a test's stand-in process); never set in use
_LOOKUP_KW: dict = {}                 # extra keyword arguments for a lookup's reader (`popen_`, `resolve`: a test's stand-ins); never set in use
LOOKUP_CHECK_MAX_USD = 0.05           # `lookup-check --budget`: at most this
LOOKUP_CHECK_QUESTION = "when is the next total solar eclipse visible from Europe"   # no person's facts
ASSISTANT_LOOKUP_WAIT_S = 100         # `assistant --lookups`: a lookup it started is waited for at most this long


class _Terminated(BaseException):
    """`assistant`: SIGTERM or SIGHUP arrived; raised in the main thread so the command's `finally` runs (every exit stops
    the session `closed` and ends the model's process group). The exit code is 128 + the signal."""

    def __init__(self, signum: int):
        super().__init__(signum)
        self.signum = signum


def _on_terminate(signum, frame):
    raise _Terminated(signum)


class _CeilingReached(Exception):
    """`assistant --sentences`: the next model turn could pass the ceiling; nothing was sent to the model."""


def _capped_assistant(db: str, run_cfg: dict, ceiling: float):
    """The session's Assistant (`aloud.assistant`), refusing a model turn BEFORE it is sent when what the session's turns
    have cost as the budget counts them (`Assistant._spent`, `counted_usd`) plus `TURN_WORST_USD` would pass `ceiling`:
    `why_not` answers the spent sentence (no hand-off) and `begin` raises `_CeilingReached` (a hand-off that did not ask
    `why_not` first). Its process's budget is `run_cfg`'s `claude.budgets_usd.aloud_turn`, set to the ceiling, less what was
    spent (the Assistant's own sum)."""
    from .aloud import assistant as A

    class Capped(A.Assistant):
        capped: float | None = None

        def _over(self, conn, session_id) -> bool:
            spent = self._spent(conn, session_id) + _lookups_spent(conn, session_id, float(C.value(run_cfg, "claude.budgets_usd.lookup")))
            if spent + A.TURN_WORST_USD > ceiling + 1e-9:
                self.capped = spent
                return True
            return False

        def why_not(self, conn, cfg, session_id, today):
            if self._over(conn, session_id):
                return A.SAID["spent_assist" if A.mode_of(conn, session_id) == "assist" else "spent"]
            return super().why_not(conn, cfg, session_id, today)

        def begin(self, **kw):
            c = connect(self.db)
            try:
                over = self._over(c, kw.get("session_id"))
            finally:
                c.close()
            if over:
                raise _CeilingReached()
            return super().begin(**kw)

    return Capped(db, lambda: run_cfg, lambda: None, lambda: str(C.value(run_cfg, "speech.voice")), **_ASSISTANT_KW)


def _lookups_spent(conn, session_id, per: float | None = None) -> float:
    """What the session's web lookups cost (`runs` of kind lookup), beside its model turns, for `--ceiling`: each as
    `outside.counted_usd` counts it, so a reader that timed out or was killed with no cost reported counts `per`, the lookup
    budget (the configured `claude.budgets_usd.lookup`; the code's default when not given)."""
    from . import outside
    from .claude import runner
    return float(outside.counted_runs_usd(conn, runner.BUDGETS_USD["lookup"] if per is None else float(per), "session = ?", (str(session_id),)))


def _lookup_cfg(run_cfg: dict, db: str, sid_box: dict, ceiling: float | None):
    """The lookup worker's config for `assistant --lookups`: the run's own, its lookup budget min(the lookup budget, the
    ceiling less what the session spent: model turns as their budget counts them, a turn still running as TURN_WORST_USD, and
    lookups, a lookup that reported no cost at the lookup budget) when there is a ceiling. Under LOOKUP_MIN_USD left (0 when
    the ceiling is reached) the worker fails the lookup `over_cap`."""
    import copy
    from .aloud import assistant as A

    def cfg_fn():
        c = copy.deepcopy(run_cfg)
        sid = sid_box.get("sid")
        if ceiling is None or sid is None:
            return c
        k = connect(db)
        try:
            cur = k.execute("SELECT cost_usd, claude, input_tokens, output_tokens, cache_read_tokens, cache_write_tokens, error, duration_ms "
                            "FROM runs WHERE kind = ? AND session = ?", (A.LOG_KIND, str(sid)))
            cols = [d[0] for d in cur.description]
            spent = sum(A.counted_usd(dict(zip(cols, r))) for r in cur.fetchall()) + _lookups_spent(k, sid, float(C.value(c, "claude.budgets_usd.lookup")))
            open_turn = k.execute("SELECT claude_seq FROM aloud_sessions WHERE id = ?", (sid,)).fetchone()
            if open_turn is not None and open_turn[0] is not None:
                spent += A.TURN_WORST_USD                # a model turn still running: its cost is not in `runs` yet
        finally:
            k.close()
        per = float(C.value(c, "claude.budgets_usd.lookup"))
        C.set_(c, "claude.budgets_usd.lookup", round(max(0.0, min(per, ceiling - spent)), 4))
        return c
    return cfg_fn


def _wait_lookup(conn, run_cfg: dict, sid: int, lid: int, said, hinted: dict) -> None:
    """`assistant --lookups`: wait (at most ASSISTANT_LOOKUP_WAIT_S) for a lookup this run started, then print what the voice
    would say when it is back (`outside.finding_sentences` from its card, or the failure's sentence) and mark its card said
    and heard, as the holding page would."""
    import time
    from . import cards, outside
    from .db import begin_write
    end = time.monotonic() + ASSISTANT_LOOKUP_WAIT_S
    p = outside.public(conn, lid)
    while p is not None and p["state"] in ("queued", "running") and time.monotonic() < end:
        time.sleep(0.2)
        p = outside.public(conn, lid)
    if p is None or p["state"] in ("queued", "running"):
        print(f"assistant: lookup {lid} did not come back in {ASSISTANT_LOOKUP_WAIT_S} s", file=sys.stderr)
        return
    if p["state"] != "done" or p["card_id"] is None:
        said(p["said"], {"lookup": lid, "state": p["state"], "error": p["error"]})
        return
    card = cards.get(conn, p["card_id"])
    body = (card or {}).get("body") or {}
    lines = outside.finding_sentences(body.get("findings") or [], task_name=(p["task"] or {}).get("name"),
                                      hint=not hinted.get("done"), more=0)
    hinted["done"] = True
    begin_write(conn)
    cards.mark_said(conn, p["card_id"])
    cards.mark_heard(conn, p["card_id"])
    conn.commit()
    said(lines, {"lookup": lid, "state": "done", "card": p["card_id"]})


def _lookup_check(a) -> int:
    """`lookup-check`: one reader run on a question (no database is opened): the start check's view of its init (tools,
    servers, skills), whether the hook ran (its log has a line), each tool call's name and host, the run's end (`ok` or its
    exact error, the start check's refusal reason included), the findings kept and the cost at API prices. Exit 0 when the
    run finished with an answer, 1 when it did not, 2 for arguments refused before anything ran."""
    import shutil
    import tempfile
    from pathlib import Path
    from . import outside
    from .claude import reader, runner
    if not (0 < a.budget <= LOOKUP_CHECK_MAX_USD):
        print(f"lookup-check: --budget is more than 0 and at most {LOOKUP_CHECK_MAX_USD:.2f} dollars", file=sys.stderr)
        return 2
    q, why = outside.check_question(a.question)
    if why:
        print(f"lookup-check: that question cannot be sent ({why})", file=sys.stderr)
        return 2
    cfg = C.load()
    fetch = not a.search_only
    run_dir = Path(tempfile.mkdtemp(prefix="factotum-lookup-check-"))
    try:
        res, events = reader.run(cfg, outside.prompt(q, definitions.today(cfg), fetch), run_dir=run_dir,
                                 model=str(C.value(cfg, "claude.lookup.model")), budget_usd=a.budget, fetch=fetch,
                                 timeout_s=int(C.get(cfg, "claude.timeouts_s.lookup", runner.TIMEOUTS_S["lookup"])),
                                 check=outside.reader_check(reader.tools_for(fetch), resolve=_LOOKUP_KW.get("resolve")),
                                 popen_=_LOOKUP_KW.get("popen_"))
        lines = reader.hook_lines(run_dir)
    finally:
        shutil.rmtree(run_dir, ignore_errors=True)
    init = next((e for e in events if e.get("type") == "system" and e.get("subtype") == "init"), None)
    if init is None:
        print("init: none seen")
    else:
        print(f"init: tools {json.dumps(init.get('tools'))}, servers {json.dumps(init.get('mcp_servers'))}, skills {json.dumps(init.get('skills'))}")
    print(f"hook ran: {'yes' if lines else 'no'}")
    for e in events:
        msg = e.get("message") if isinstance(e.get("message"), dict) else {}
        for b in msg.get("content") if e.get("type") == "assistant" and isinstance(msg.get("content"), list) else []:
            if isinstance(b, dict) and b.get("type") in ("tool_use", "server_tool_use", "mcp_tool_use"):
                url = (b.get("input") or {}).get("url") if isinstance(b.get("input"), dict) else None
                host = reader.stream_hosts([{"type": "assistant", "message": {"content": [dict(b, type="tool_use")]}}]) if url else ()
                print(f"call: {b.get('name')}" + (f" {sorted(host)[0]}" if host else ""))
    print(f"end: {'ok' if res.ok else res.error}")
    if res.ok:
        reasons: dict = {}
        try:
            found, dropped = outside.clean_findings(res.data, events, resolve=_LOOKUP_KW.get("resolve"), fetched_hosts=res.fetched_hosts,
                                                    reasons=reasons)
        except ValueError:
            found, dropped = [], None
            print("findings: the answer was not in the expected shape (no_answer)")
        for f in found:
            print(f"finding: {f['host']} ({f['basis']}, {f['confidence']}): {f['claim']}")
        if dropped is not None:
            why = outside.drop_words(reasons)
            print(f"findings kept {len(found)}, dropped {dropped}" + (f" ({why})" if why else ""))
    print(f"cost: ${float(res.cost_usd or 0):.4f} at API prices")
    return 0 if res.ok else 1


def _same_file(a, b) -> bool:
    """`a` and `b` name one file by any path (a symlink, `..`, a hard link: `os.path.samefile`); a file that does not exist is
    no file of the other's."""
    import os
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def _unreadable_or_older(path) -> str | None:
    """One sentence for `assistant`'s refusal of this file, or None when it is a current database. Checked on a READ-ONLY
    connection (`mode=ro`) BEFORE `db.connect`, which would switch an older DELETE-journal file to WAL: a refused file is
    left byte for byte as it was."""
    import sqlite3
    from urllib.parse import quote
    ro = None
    try:
        ro = sqlite3.connect(f"file:{quote(str(path))}?mode=ro", uri=True)
        why = _not_migrated(ro)
    except sqlite3.Error as e:
        return f"{path} cannot be read as a database ({type(e).__name__})"
    finally:
        if ro is not None:
            ro.close()
    return f"this database is older than this code ({why}); run it on a copy made after a start of this release" if why else None


def _assistant_cmd(a) -> int:
    """The command's exit code, 1 when the run was fine but its session could not be stopped (`_assistant_run` says so)."""
    box: dict = {}
    rc = _assistant_run(a, box)
    return 1 if rc == 0 and box.get("stop_failed") else rc


def _assistant_run(a, box: dict) -> int:
    """`python -m factotum assistant WORDS …`: one voice session in Assist mode driven from a terminal (design §5.7, the
    owner's D7), each WORDS a typed turn through `session.open_turn` and `aloud.core.turn`, exactly as the say route takes
    one; prints each sentence said, one a line (`--json`: one object a turn). It never migrates (the file is opened without
    `init_db`; an older one is refused in one line, exit 2), never makes a database, refuses (exit 2) with the assistant off
    and, without `--db`, beside a live session (it would take the owner's over). Without `--sentences` sentences are off for
    this run only (nothing is written to Settings) and no Assistant is made, so no `claude` can start; with it each reply is
    waited for at most ASSISTANT_REPLY_WAIT_S and a model turn is refused before it is sent when the session's counted spend
    plus TURN_WORST_USD would pass `--ceiling` (0.30 by default, at most 1.00; exit 1). Every exit stops its session `closed`,
    so its walks end. Never the command grammar, never Chat: a line here can reach the model only with `--sentences`."""
    import copy
    import signal
    import time
    from pathlib import Path
    from . import views
    from .aloud import core, focus, session, turns
    from .db import begin_write
    if not (a.ceiling > 0 and a.ceiling <= ASSISTANT_CEILING_MAX):
        print(f"assistant: --ceiling is more than 0 and at most {ASSISTANT_CEILING_MAX:.2f} dollars", file=sys.stderr)
        return 2
    cfg = C.load()
    path = Path(a.db) if a.db else C.db_path()
    if not path.is_file():
        print(f"assistant: no database at {path}; it never makes one", file=sys.stderr)
        return 2
    refused = _unreadable_or_older(path)       # before any `connect`: a refused file is not switched to WAL
    if refused:
        print(f"assistant: {refused}", file=sys.stderr)
        return 2
    conn = connect(path)                       # read and write, but never init_db: no migration
    sid, asst, term, lk, sid_box, hinted = None, None, None, None, {}, {}
    old_handlers = {g: signal.signal(g, _on_terminate) for g in (signal.SIGTERM, signal.SIGHUP)}   # every exit runs `finally`
    try:
        ecfg = C.effective(cfg, get_settings(conn))
        if C.value(ecfg, "assistant.enabled") is not True:
            print("assistant: the assistant is off (assistant.enabled); switch it on in Settings first", file=sys.stderr)
            return 2
        same = bool(a.db) and _same_file(a.db, C.db_path())      # --db naming the configured file (a hard link too) is no --db
        if (not a.db or same) and session.live(conn) is not None:
            print("assistant: a voice session is live on this database and this would take it over; run it with --db on a copy", file=sys.stderr)
            return 2
        run_cfg = copy.deepcopy(ecfg)          # this run's switches only: nothing is written to Settings
        C.set_(run_cfg, "review.aloud.sentences", bool(a.sentences))
        C.set_(run_cfg, "assistant.web.enabled", bool(getattr(a, "lookups", False)))     # web lookups only with --lookups
        if a.sentences:
            C.set_(run_cfg, "claude.budgets_usd.aloud_turn", float(a.ceiling))
        today = definitions.today(run_cfg)
        screen = None                          # --screen: what the Calendar tab would send with each turn, checked as the say route checks it
        if getattr(a, "screen", None):
            from .api import _say_screen
            part = str(a.screen).split(":")
            try:
                screen = _say_screen({"from": part[0], "to": part[1], "day": part[2] if len(part) > 2 and part[2] else None}) if len(part) in (2, 3) else None
            except (ValueError, IndexError):
                screen = None
            if screen is None:
                print("assistant: --screen is FROM:TO or FROM:TO:DAY in ISO days, the day inside the span", file=sys.stderr)
                return 2
        begin_write(conn)
        sid = session.start(conn, "terminal", mode="assist")[0]["id"]
        conn.commit()
        sid_box["sid"] = sid

        def said(lines, extra=None):
            if a.json:
                print(json.dumps(dict(extra or {}, said=lines), ensure_ascii=False, default=str))
            else:
                for x in lines:
                    print(x)
        if a.task is not None:
            begin_write(conn)
            got = focus.open_one(conn, run_cfg, today, sid, a.task, how="opened", by="page")
            if got["status"] == "ok":
                focus.heard(conn, sid, got["token"], keys=[got["key"]])     # its line is printed here: a typed turn's rule
            conn.commit()
            if got["status"] != "ok":
                print(f"assistant: task {a.task} cannot be brought into focus ({got['status']})", file=sys.stderr)
                return 1
            said([views.say_task(conn, run_cfg, a.task, today=today)["say"]], {"task": a.task})
        if getattr(a, "lookups", False):      # a worker of its own (Planner's call 8); the ceiling counts its runs
            from . import outside
            lk = outside.Lookups(str(path), _lookup_cfg(run_cfg, str(path), sid_box, float(a.ceiling)), **_LOOKUP_KW)
        if a.sentences:
            asst = _capped_assistant(str(path), run_cfg, float(a.ceiling))
            if lk is not None:
                asst.on_lookup = lk.wake
        seq, showing = 0, None                 # showing: the question the terminal shows (the last turn's), as the page's bar names it
        for words in a.words:
            mode = conn.execute("SELECT mode FROM aloud_sessions WHERE id = ?", (sid,)).fetchone()[0]
            if mode == "assist":
                cur = focus.current(conn, run_cfg, today, sid)
                front = cur["token"] if cur else "none"
            else:
                front = turns.front_seen(conn, run_cfg, today)
            seq += 1
            begin_write(conn)
            t = session.open_turn(conn, sid, seq, front, "typed")
            conn.commit()
            if t is None:
                continue
            try:
                to = core.turn(str(path), run_cfg, today, session_id=sid, seq=seq, presses=t["presses"], front=front, by="typed",
                               text=words, showing=showing, sentences=bool(a.sentences), assistant=asst, screen=screen)
            except _CeilingReached:
                to = None
            if asst is not None and asst.capped is not None:
                print(f"assistant: the next model turn could pass the ceiling of ${a.ceiling:.2f} (${asst.capped:.4f} counted so far); nothing was sent",
                      file=sys.stderr)
                return 1
            lines = list(to.reply)
            showing = to.question["seq"] if isinstance(to.question, dict) and type(to.question.get("seq")) is int else None
            if to.claude is not None:
                r = asst.reply(sid, to.claude["seq"]) if asst is not None else None
                end, got_n, w = time.monotonic() + ASSISTANT_REPLY_WAIT_S, 0, None
                while r is not None and time.monotonic() < end:
                    w = r.wait(got_n, min(10.0, max(0.0, end - time.monotonic())))
                    lines += [x.get("text") for x in w["sentences"] if x.get("text")]
                    got_n += len(w["sentences"])
                    if w["done"] or w["passed"]:
                        q = (w.get("final") or {}).get("question")
                        showing = q["seq"] if isinstance(q, dict) and type(q.get("seq")) is int else None
                        break
                if r is not None and not (w and (w["done"] or w["passed"])):
                    asst.drop(sid, to.claude["seq"])
                    print(f"assistant: no reply came in {ASSISTANT_REPLY_WAIT_S} s; the turn was let go", file=sys.stderr)
            strip = lambda d, *ks: {k: v for k, v in (d or {}).items() if k not in ks} if d else None   # noqa: E731
            said(lines, {"seq": seq, "turn": to.turn, "question": to.question, "focus": strip(to.focus, "token"),
                         "list": strip(to.list, "token"), "claude": to.claude is not None, "reread": to.reread, "pause": to.pause,
                         "stop": to.stop, "applied": to.applied})
            if lk is not None:                 # a lookup this turn started (his own words, or his yes): wait for it, say it
                from . import outside
                if to.turn.get("what") == "lookup":
                    lk.wake()
                nl = outside.newest(conn, sid)
                # a lookup the worker ended before this look (refused over_cap at once, or back already) is said too (Q4)
                if nl is not None and nl["state"] in ("queued", "running", "done", "failed") and nl["id"] not in hinted.setdefault("waited", set()):
                    hinted["waited"].add(nl["id"])
                    lk.wake()
                    _wait_lookup(conn, run_cfg, sid, nl["id"], said, hinted)
            if to.stop:
                break
        return 0
    except KeyboardInterrupt:
        return 130
    except _Terminated as t:
        term = t                               # said after the stop, only if it happened
        return 128 + t.signum
    finally:
        for g in old_handlers:                 # a second signal while this cleans up must not end it before the stop is tried
            signal.signal(g, signal.SIG_IGN)
        try:
            if conn.in_transaction:            # a write a signal cut short: never committed with the stop
                with __import__("contextlib").suppress(Exception):
                    conn.rollback()
            if lk is not None:                 # a reader still running: its group killed, its lookup failed cancelled
                with __import__("contextlib").suppress(Exception):
                    lk.stop()
            if asst is not None:               # a turn running: its process group killed (KeptOpen.kill); idle: stdin closed, then the group
                turn = getattr(asst, "_running", None)
                th = getattr(turn, "thread", None)
                asst.end("terminated" if term is not None else "closed", final=True)
                if th is not None and th is not __import__("threading").current_thread():
                    th.join(ASSISTANT_END_WAIT_S)      # the killed turn's thread writes its `runs` row; the process would exit first
            stopped = sid is None
            if sid is not None:
                try:
                    from .aloud import session as S
                    from .db import begin_write as bw
                    bw(conn)
                    S.stop(conn, sid, "closed")
                    conn.commit()
                    stopped = True
                except Exception as e:         # noqa: BLE001: said, never hidden
                    with __import__("contextlib").suppress(Exception):
                        conn.rollback()
                    box["stop_failed"] = True
                    print(f"assistant: the session could not be stopped: {type(e).__name__}", file=sys.stderr)
            if term is not None and stopped:
                print(f"assistant: stopped by signal {term.signum}; the session was closed", file=sys.stderr)
            conn.close()
        finally:
            for g, h in old_handlers.items():
                signal.signal(g, h)


def _effective(keys: list[str], as_before: bool) -> int:
    """Print what each Settings key is and where it comes from. Reads the config file and the database
    (never created; opened `query_only`, so nothing is written, and closed cleanly so no -wal / -shm is
    left beside it: a `mode=ro` connection to a WAL database leaves both behind); prints no secret."""
    import hashlib
    cfg = C.load()
    path = C.db_path()
    exists = path.exists()
    overrides: dict = {}
    if exists:
        conn = _open_reading(path)
        try:
            overrides = get_settings(conn)
        finally:
            conn.close()
    print(f"config file: {cfg['_path']}" + ("  (starter settings)" if cfg.get("_starter") else ""))
    print(f"database:    {path}" + ("" if exists else "  (none yet)"))
    defaults = C.OLD_DEFAULTS if as_before else C.DEFAULTS
    for key in keys or C.REPORT_KEYS:
        value, origin = C.explain(cfg, overrides, key, defaults)
        if key in C.MASKED:     # two hex characters: enough to see a change between two runs, too few to find an 8-hex topic by trying them all
            shown = "set #" + hashlib.sha256(json.dumps(value).encode()).hexdigest()[:2] if value else "empty"
        else:
            shown = json.dumps(value, ensure_ascii=False)
        print(f"{key:<42} {shown:<26} {origin}")
    return 0


HANDOFF_SETTINGS = ("handoff.folders", "handoff.machines_off")


def _handoff_settings(path) -> dict | None:
    """The two hand-off Settings rows of the database at `path`, read through a `mode=ro` connection (never `init_db`, never
    a migration, nothing written); None when there is no database file there or it cannot be read."""
    import sqlite3
    if not path.exists():
        return None
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    except sqlite3.Error:
        return None
    try:
        rows = conn.execute("SELECT key, value_json FROM settings WHERE key IN (?, ?)", HANDOFF_SETTINGS).fetchall()
        return {k: json.loads(v) for k, v in rows}
    except (sqlite3.Error, ValueError):
        return None
    finally:
        conn.close()


def _handoff_check(a) -> int:
    """`handoff-check [MACHINE] [--folder KEY]`: the configured machines (or the one named) through the ONE seam: `describe`
    (the wrapper's version, the passkeys it trusts by label, its limits), then `check` of each folder of handoff.folders on
    it (or the one named), one line each. The folders are the Settings value: the database is read through a `mode=ro`
    connection, never migrated; with no database file only the machines are checked and one line says so. No prompt is
    sent, and the switches in Settings are not obeyed: every machine the file names is checked, one switched off too (its
    line says so). Exit 0 when every line is ready, 1 when one is not, 2 for a machine or folder that is not there."""
    from . import handoff_machines as HM
    cfg = C.load()
    path = C.db_path()
    saved = _handoff_settings(path)
    h = cfg.get("handoff") if isinstance(cfg.get("handoff"), dict) else {}
    reach = {**cfg, "handoff": {**h, "enabled": True, "folders": [], "machines_off": []}}
    if saved is not None:
        reach = C.effective(cfg, {k: v for k, v in saved.items() if k == "handoff.folders"})
        reach["handoff"] = {**reach["handoff"], "enabled": True, "machines_off": []}
    off_names = (saved or {}).get("handoff.machines_off", C.get(cfg, "handoff.machines_off", []))
    off = {m["name"] for m in HM.machines({**cfg, "handoff": {**h, "machines_off": off_names}}) if m["off"]}
    ms = HM.machines(reach)
    if a.machine is not None:
        m = HM.machine(reach, a.machine)
        if m is None:
            print("handoff-check: no machine of that name in the config file", file=sys.stderr)
            return 2
        ms = [m]
    if not ms:
        print("handoff-check: the config file names no machine (handoff.machines)", file=sys.stderr)
        return 2
    if saved is None:
        if a.folder is not None:
            print(f"handoff-check: no database at {path}, so no folder can be read", file=sys.stderr)
            return 2
        print(f"handoff-check: no database at {path}; folders live in Settings, so only the machines are checked")
    bad = False
    for m in ms:
        keys = [f["key"] for f in m["folders"]] if saved is not None else []
        if a.folder is not None:
            if a.folder not in keys:
                print(f"handoff-check: {m['name']} has no folder {a.folder}", file=sys.stderr)
                return 2
            keys = [a.folder]
        r = HM.ready(reach, m["name"], a.folder, fresh=True)
        c = r.get("claude") or {}
        head = f"{m['name']} ({m['route'] or 'no route'}): " + ("ready" if r.get("ok") else "not ready")
        if r.get("version"):
            head += f", wrapper version {r['version']}"
        if c.get("version"):
            head += f", Claude Code {c['version']}"
        if m["name"] in off:
            head += ". " + HM.WORDS["machine_off"].format(machine=m["name"])
        if r.get("warn"):
            head += f". {r['warn']}"
        if r.get("file_folders"):
            head += f". {r['file_folders']}"
        if not r.get("ok") and not r.get("folders"):
            bad = True
            print(head + f". {r.get('why') or ''}".rstrip())
            continue
        print(head)
        lim = r.get("limits") or {}
        labels = [x.get("label") or "(no label)" for x in r.get("approvers") or []]
        print(f"  approved by: {', '.join(labels) if labels else 'no passkey'}")
        cap = "no cap allowed too" if lim.get("uncapped") else "a cap required"
        print(f"  limits: where {', '.join(lim.get('where') or [])}; at most {lim.get('most')}; budget up to "
              f"${float(lim.get('max_budget_usd') or 0):.2f}, {cap}; up to {float(lim.get('max_hours') or 0):g} hours")
        for k in keys:
            f = (r.get("folders") or {}).get(k) or {"ok": False, "why": HM.WORDS["folder"].format(folder=k, machine=m["name"], why=HM.WORDS["f_unknown"])}
            if f.get("ok"):
                print(f"  {k}: ready")
            else:
                bad = True
                print(f"  {k}: not ready. {f.get('why') or ''}".rstrip())
    return 1 if bad else 0


def _source_check(a) -> int:
    """`source-check ID`: `sources.check` and one line per declared read tool. Runs `init_db` (a database it stores the listing in
    is migrated, as `mail-check`'s is). Exit 0 when the check call answered, 1 otherwise, 2 for an undeclared or refused source.
    Prints neither the call's result nor the token."""
    from pathlib import Path
    from . import sources
    cfg = C.load()
    conn = connect(Path(a.db) if a.db else C.db_path())
    try:
        init_db(conn)
        ecfg = C.effective(cfg, get_settings(conn))
        r = sources.check(conn, ecfg, a.id)
    finally:
        conn.close()
    if r.get("problem"):
        print(f"source-check {a.id}: {sources.WORDS[r['problem']]}")
        return 2
    head = f"{r['label']} at {r['host']}"
    if r.get("listing") != "ok":
        print(f"{head}: {sources.WORDS['down'].format(label=r['label'])} (listing: {r.get('listing')})")
        return 1
    offered = sum(1 for t in r["tools"] if t["status"] in ("found", "annotations: none"))
    print(f"{head}: {r['listed']} tools listed; of the declared read tools {offered} may be offered (tick them in Settings → Sources)")
    for t in r["tools"]:
        print(f"  {t['name']:<28} {t['status']}")
    c = r.get("call")
    if c is None:
        print(f"call: none ({'check_tool ' + r['check_tool'] + ' is not offered' if r.get('check_tool') else 'no offered read tool needs no arguments'})")
        return 1
    if c["ok"]:
        print(f"call: {c['tool']} answered, {c['length']} characters (recorded in egress)")
        return 0
    print(f"call: {c['tool']} did not answer ({c['why']})")
    return 1


def _log_check(conn, name: str, r, passed: bool) -> None:
    """A check command's Claude run is a paid run like any other: one `check` row, committed, also when the
    check failed (logged before the command exits with its error)."""
    from .db import log_run
    log_run(conn, "check", int(r.duration_ms or 0), ok=passed, summary=name, error=None if passed else str(r.error or r.data or "check failed")[:1000],
            cost_usd=r.cost_usd, usage=r.usage)
    conn.commit()


def _binary_note(name: str) -> str:
    """Where a configured binary resolves, and whether the service (systemd's PATH) would find it."""
    import shutil
    here, svc = shutil.which(name), shutil.which(name, path=SYSTEMD_PATH)
    if not here:
        return f"{name!r}: NOT FOUND from this shell"
    if "/" in name or svc:
        return f"{name!r} → {here}"
    return f"{name!r} → {here} here, but NOT on the service's PATH: set the absolute path in config"


def _start_plaud_trigger(cfg: dict) -> None:
    """The IMAP IDLE thread (SPEC.md §6 "Plaud"): its own connection, the effective config re-read per mail."""
    from . import plaud_trigger, sync_file
    tconn = connect(C.db_path())
    if not C.get(C.effective(cfg, get_settings(tconn)), "sources.plaud.enabled", False):
        print("plaud trigger: sources.plaud.enabled is off", flush=True)
        return
    imap = plaud_trigger.imap_settings()
    if not imap:
        print("plaud trigger: IMAP_USER / IMAP_PASSWORD not set; not started", flush=True)
        return

    def handle(subject: str, received: str) -> dict:
        ecfg = C.effective(cfg, get_settings(tconn))
        res = sync_file.run(tconn, ecfg, subject=subject, received=received, today=definitions.today(ecfg), refuse_spoken_for=True)
        print("sync-file:", res.get("line") or res.get("error"), flush=True)
        return res
    plaud_trigger.PlaudTrigger(cfg, tconn, handle, account=imap["user"]).start(imap)


CHECK_SENTENCE = "The linked task changed, so look at it again by Friday afternoon."   # twelve words
EAR_CHECK = "Keep it."                                       # the reading voice says it, the ear should hear it back


def _ear_clip(wav_bytes: bytes) -> bytes | None:
    """The reading voice's WAV as the ear takes it: mono PCM16 at 16 kHz (linear resampling, standard library); None when
    it is not mono PCM16."""
    import io
    import wave
    from . import speech
    try:
        with wave.open(io.BytesIO(wav_bytes)) as w:
            if w.getnchannels() != 1 or w.getsampwidth() != 2:
                return None
            rate, frames = w.getframerate(), w.readframes(w.getnframes())
        return speech.resample(frames, rate, speech.EAR_RATE)[:speech.MAX_PCM]
    except (wave.Error, EOFError, ValueError):
        return None


def _speech_check(ecfg: dict) -> int:
    """Review aloud's two workers, for real: start the reading voice, read one sentence; then start the ear, have it hear
    the reading voice's "Keep it." and one second of silence; say how long each took. Exit 1 when either worker fails, the
    ear is not installed, or listening does not work: nothing heard in the clip, or words heard in the silence (other
    words than "Keep it." are only printed). Downloads nothing (docs/SETUP.md §23 says where the files come from), writes
    nothing and logs no run: it is not a Claude run."""
    import io
    import time
    import wave
    from . import speech
    p = speech.paths(ecfg)
    print(f"speech: {p['python']}")
    print(f"models: {p['kokoro']}")
    why = speech.ready(ecfg)
    if why:
        print(why)
        return 1
    voice = speech.voice_for(ecfg)
    ear = None
    name = str(C.value(ecfg, "speech.voice"))
    try:
        t = time.perf_counter()
        r = voice.warm()
        up = time.perf_counter() - t
        print(f"worker: ready in {up:.1f} s · {r.get('device')} · {r.get('model')} · {len(r.get('voices') or [])} voices")
        t = time.perf_counter()
        data = voice.speak(CHECK_SENTENCE, name)
        took = time.perf_counter() - t
        with wave.open(io.BytesIO(data)) as w:
            audio = w.getnframes() / w.getframerate()
        print(f"reading voice {name}: {len(CHECK_SENTENCE.split())} words in {took:.2f} s, {audio:.1f} s of audio")
        mp3_failed = None
        try:
            t = time.perf_counter()
            mp3 = voice.speak(CHECK_SENTENCE, name, fmt="mp3")
            enc = (time.perf_counter() - t) * 1000
            print(f"clip: {len(data) / 1000:.0f} KB as WAV, {len(mp3) / 1000:.0f} KB as MP3 ({enc:.0f} ms to make as MP3)")
        except speech.SpeechError as e:
            mp3_failed = " ".join(str(e).split())
            print(f"clip: MP3 could not be made here: {mp3_failed}")
        if mp3_failed and speech.clip_format(ecfg) == "mp3":
            print("speech check failed: speech.clip_format is mp3 and MP3 could not be made")
            return 1
        clip = _ear_clip(voice.speak(EAR_CHECK, name))
        why = speech.ear_ready(ecfg)
        if why:
            print(why)
            return 1
        ear = speech.ear_for(ecfg)
        t = time.perf_counter()
        r = ear.warm()
        up = time.perf_counter() - t
        print(f"ear: ready in {up:.1f} s · {r.get('device')} · {r.get('model')}")
        halves, wrong = [], None
        if clip is not None:
            t = time.perf_counter()
            h = ear.hear(clip)
            took = time.perf_counter() - t
            if h.text.strip():                                  # other words than "Keep it." are printed, not a failure
                halves.append(f'heard "{" ".join(h.text.split())}" in {took:.2f} s')
            else:
                halves.append(f"heard nothing in {took:.2f} s")
                wrong = f'the listening model heard nothing in the reading voice\'s "{EAR_CHECK}"'
        h = ear.hear(bytes(2 * speech.EAR_RATE))                # one second of zeros
        if h.text.strip():
            halves.append(f'silence: heard "{" ".join(h.text.split())}"')
            wrong = wrong or "the listening model heard words in a second of silence"
        else:
            halves.append("silence: nothing heard")
        print("; ".join(halves))
        if wrong:                                               # the check says whether listening works (ruling 7)
            print(f"speech check failed: {wrong}")
            return 1
    except speech.SpeechError as e:
        print(f"speech check failed: {e}")
        return 1
    except (wave.Error, EOFError) as e:
        print(f"speech check failed: the reading voice answered something that is not a WAV ({e})")
        return 1
    finally:
        voice.stop()
        if ear is not None:
            ear.stop()
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="factotum")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init-db")
    p = sub.add_parser("import-notion")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--dry-run", action="store_true", default=True)
    g.add_argument("--apply", action="store_true")
    p.add_argument("--new-only", action="store_true", help="only rows whose Task ID is above the store's highest; never overwrites")
    p.add_argument("--from-json")
    p = sub.add_parser("serve")
    p.add_argument("--host")
    p.add_argument("--port", type=int)
    p.add_argument("--no-scheduler", action="store_true", help="API and UI only (a second instance next to the service)")
    p.add_argument("--no-claude", action="store_true", help="every Claude start of this process fails as binary not found "
                   "(a check on a copy: claude.binary named by its full path is otherwise found whatever PATH says)")
    sub.add_parser("tick")
    p = sub.add_parser("brief")
    p.add_argument("--send", action="store_true")
    p = sub.add_parser("google-auth")
    p.add_argument("--manual", action="store_true", help="paste the redirect URL instead of a local callback")
    p.add_argument("--account", help="a further Google account, by its name in sources.calendar.more_accounts (read-only consent, its own token file)")
    p = sub.add_parser("calendar-check")
    p.add_argument("--calendars", action="store_true", help="each Google sign-in, the account it is, and every calendar it reads or leaves out")
    p = sub.add_parser("sync-file", help="sync one Plaud recording now (phase 3)")
    p.add_argument("plaud_id", nargs="?", help="recording id (plaud today / plaud search); or give --subject")
    p.add_argument("--subject", help="the Plaud mail subject, located within a day of --received (default today)")
    p.add_argument("--received", help="ISO date-time the mail arrived")
    p.add_argument("--dry-run", action="store_true", help="run Claude and print the JSON; write nothing")
    p = sub.add_parser("add", help="add a task by hand from one line, as the New task line does: #project ~effort ! a date, after N, under N; --dry-run prints how it would be filed")
    p.add_argument("text")
    p.add_argument("--dry-run", action="store_true")
    p = sub.add_parser("find", help="find any task, open or closed, by number or words")
    p.add_argument("q")
    p = sub.add_parser("search", help="search every task as the Search tab does: words, close spellings, dates and filters")
    p.add_argument("q", nargs="?", default="")
    p.add_argument("--fuzzy", action="store_true", help="close spellings and shared stems too")
    p.add_argument("--within", choices=["all", "name", "text", "people"], default="all")
    p.add_argument("--status", nargs="*", default=[], help="open done dropped faded lapsed (any of them; none given: every status)")
    p.add_argument("--project", nargs="*", default=[])
    p.add_argument("--date-field", choices=["due", "created", "closed", "changed"], default="due")
    p.add_argument("--from", dest="date_from", default=None, help="YYYY-MM-DD, inclusive")
    p.add_argument("--to", dest="date_to", default=None, help="YYYY-MM-DD, inclusive")
    p.add_argument("--only", nargs="*", default=[], help="hard undated waiting top longterm linked later reminder")
    p.add_argument("--sort", choices=["relevance", "due", "created", "closed", "changed"], default="relevance")
    p.add_argument("--limit", type=int, default=30)
    sub.add_parser("mcp", help="the MCP server a chat turn talks to, over stdio (started by the runner; `chat-check` exercises it)")
    p = sub.add_parser("chat", help="one chat turn from the terminal: a real Claude run (~$0.20), stored like a turn from the UI")
    p.add_argument("text", nargs="?", default="")
    p.add_argument("--attach", nargs="*", type=int, default=[])
    p.add_argument("--thread", type=int, default=None)
    p.add_argument("--canned", choices=["search_mail", "draft_reply"], default=None)
    sub.add_parser("chat-check", help="the MCP server over a pipe, then one tiny Claude run that calls tasks_query through it")
    sub.add_parser("claude-check", help="one tiny headless Claude call: is the login alive?")
    sub.add_parser("speech-check", help="Review aloud's speech workers: the reading voice reads one sentence, the ear hears it back and a second of silence; the timings (no Claude run)")
    sub.add_parser("plaud-check", help="the Plaud CLI, its login, today's recordings, and the trigger mailbox")
    sub.add_parser("mail-check", help="Mailbird's MCP from here: accounts it has versus the monitored ones")
    sub.add_parser("canvas-check", help="Canvas: the token, the items in the window, what a sweep would do")
    p = sub.add_parser("planner", help="the morning planner now: one Claude run, then the brief's verdict and proposals")
    p.add_argument("--dry-run", action="store_true", help="run Claude and print the JSON; write nothing")
    p.add_argument("--send", action="store_true", help="also send the brief with the verdict")
    p = sub.add_parser("file-task", help="one filing run for a task (a real Claude run): its project, effort, a likely link and twin as suggestions; --dry-run prints the JSON and stores nothing")
    p.add_argument("task_id", type=int)
    p.add_argument("--dry-run", action="store_true")
    p = sub.add_parser("highlight", help="one highlight draft for a finished task of a detail project (a real Claude run), whatever the "
                       "switch says; --dry-run prints the input's shape, the reply, its flags, tokens, cost and seconds and stores only its Log row")
    p.add_argument("task_id", type=int)
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--ceiling", type=float, metavar="USD", help="the most the run may spend at API prices (at most the run's own 0.10)")
    p = sub.add_parser("ripple", help="one ripple now from a task (a real Claude run): --dry-run prints what it would do and writes nothing")
    p.add_argument("task_id", type=int)
    p.add_argument("--dry-run", action="store_true")
    p = sub.add_parser("tag", help="one tagging run for the tasks named (a real Claude run), whatever the switch says; --queue: what "
                       "tagging would do, read-only; --sample: the paid check on a COPY (--db), under --ceiling; --seed-skills, "
                       "--backfill, --retag LIST: what Settings → Stats asks for, run now (real Claude runs)")
    p.add_argument("ids", nargs="*", type=int, metavar="ID")
    p.add_argument("--dry-run", action="store_true", help="print the accepted tags and suggestions; store nothing but the Log row")
    p.add_argument("--queue", action="store_true", help="the stamp, arrival tasks, pending groups, set aside; read-only, never migrates")
    p.add_argument("--sample", type=int, metavar="N", help="the paid check: N (at most 40) closed tasks of the last 12 months")
    p.add_argument("--ceiling", type=float, metavar="USD", help="with --sample: the most the check may spend at API prices")
    p.add_argument("--db", help="with --sample: the COPY to run on; the configured database is refused")
    p.add_argument("--model", help="with --sample: the model to ask")
    p.add_argument("--keep", action="store_true", help="with --sample: apply the ordinary runs' answers on the copy (never a planted run's)")
    p.add_argument("--json", action="store_true", help="with --sample: one JSON object")
    p.add_argument("--names", action="store_true", help="with --sample: print the tasks' names and the suggested names too")
    p.add_argument("--seed-skills", action="store_true", help="one run over the newest finished tasks suggesting skills, kept as suggestions; "
                   "with --dry-run the paid check on a COPY (--db, under --ceiling) that keeps nothing")
    p.add_argument("--backfill", action="store_true", help="tag the earlier tasks now (one origin a run), under the hourly cap unless --limit; "
                   "--dry-run prints the count and the estimate and runs nothing")
    p.add_argument("--retag", choices=("type", "skill", "signal"), metavar="LIST",
                   help="tag again the tasks whose LIST (type, skill or signal) the model set against an earlier version of it")
    p.add_argument("--mixed", action="store_true", help="with --backfill or --retag: twenty at a time by project instead of one origin a run")
    p.add_argument("--limit", type=int, metavar="N", help="with --backfill: at most N tasks, whatever the hourly cap says")
    p = sub.add_parser("sweep", help="run one sweep now")
    p.add_argument("which", choices=["mail", "canvas", "calendar", "slack", "links"])
    p.add_argument("--states", action="store_true", help="canvas only: keep every item's states for the last --days-back days; changes no task")
    p.add_argument("--days-back", type=int, help="with --states: 1 to 730")
    sub.add_parser("links-check", help="what the link detectors would suggest now; read-only")
    p = sub.add_parser("aloud-report", help="what Review aloud's records say (turns, rates, timings, cost); read-only, never migrates")
    p.add_argument("--days", type=int, default=30)
    p.add_argument("--session", type=int)
    p.add_argument("--json", action="store_true")
    from .views import NAMES as VIEW_NAMES
    p = sub.add_parser("view", help="a named view and what would be said for it, or `view sizes`; read-only, never migrates")
    p.add_argument("name", choices=list(VIEW_NAMES) + ["sizes"])
    p.add_argument("--window", help='a span as said: "this week", "next week", "the next ten days", "by friday"')
    p.add_argument("--project")
    p.add_argument("--person")
    p.add_argument("--minutes", help='"10", "ten minutes", "an hour"')
    p.add_argument("--q", help="the words of a search")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--say", action="store_true", help="print what would be said")
    g.add_argument("--json", action="store_true", help="print the view's result (without its rows and names)")
    from .stats import FIGURES as STATS_FIGURES, PANELS as STATS_PANELS, SPLITS as STATS_SPLITS
    p = sub.add_parser("stats", help="the Stats tab's figures for a period, with their sentences; read-only, never migrates")
    p.add_argument("--period", choices=[x for x in definitions.PERIODS if x != "custom"], help="default this_month")
    p.add_argument("--from", dest="from_", metavar="DAY", help="YYYY-MM-DD, with --to: a custom range")
    p.add_argument("--to", metavar="DAY", help="YYYY-MM-DD, with --from")
    p.add_argument("--compare", action="store_true", help="the period before, of the same length, beside it")
    p.add_argument("--split", choices=list(STATS_SPLITS))     # SPLITS holds the tag splits since 1b (TAG_SPLITS is their subset)
    p.add_argument("--panel", action="append", choices=list(STATS_PANELS), help="only this panel (repeat for more)")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--figure", choices=list(STATS_FIGURES), help="print what would be said of this figure")
    g.add_argument("--json", action="store_true", help="print the engine's answer")
    p.add_argument("--bundle", metavar="DIR", help="a marked check build of the public page into an EMPTY folder outside every "
                   "git work tree; reads only, records nothing, not a Publish")
    p.add_argument("--resume", action="store_true", help="the resume export for --from and --to (or all time) as Markdown on "
                   "stdout; reads only, records nothing; takes no other flag")
    sub.add_parser("slack-check", help="each configured Slack workspace: token present, auth.test, how many channels it sees")
    sub.add_parser("discord-check", help="the Discord bot: who it is, the servers it is in vs the config, text channels per configured server")
    p = sub.add_parser("mirror", help="push task rows to the Notion Tasks database (one-way); default: rows edited since the last pass")
    p.add_argument("--all", action="store_true", help="every row (the first pass after enabling the mirror)")
    p.add_argument("--task", nargs="+", type=int, metavar="ID", help="re-push these rows only (a row Notion refused, once the cause is fixed)")
    p.add_argument("--dry-run", action="store_true", help="count what would be pushed, write nothing")
    p = sub.add_parser("connectors", help="the OAuth connectors (claude.ai, Claude Desktop) that registered against /mcp; --revoke CLIENT_ID")
    p.add_argument("--revoke", metavar="CLIENT_ID")
    p.add_argument("--arm", action="store_true", help="allow a never-granted connector to be approved for the next 10 minutes (the Settings button)")
    p = sub.add_parser("assistant", help="one voice session in Assist mode from a terminal, each WORDS a typed turn; never migrates; free unless --sentences")
    p.add_argument("words", nargs="+", metavar="WORDS")
    p.add_argument("--db", help="the database file (a copy); without it the configured one, refused beside a live session")
    p.add_argument("--task", type=int, help="bring this task into focus first (as an opened task)")
    p.add_argument("--sentences", action="store_true", help="let what the fast path does not take go to the model (a paid Claude run)")
    p.add_argument("--ceiling", type=float, default=0.30, help="with --sentences: the most this run may spend at API prices (at most 1.00)")
    p.add_argument("--json", action="store_true", help="one JSON object a turn")
    p.add_argument("--screen", metavar="FROM:TO[:DAY]", help="the Calendar tab's screen for every turn of this run: the days it shows and the selected day, in ISO days")
    p.add_argument("--lookups", action="store_true", help="web lookups on for this run, with a worker of its own; each a paid reader run "
                   "(at most the lookup budget, within --ceiling); its finding's sentences printed when it is back")
    p = sub.add_parser("lookup-check", help="one reader run on a question (a real Claude run, at most $0.05), no database: its start check, "
                       "whether the hook ran, each tool call, the findings kept, the cost")
    p.add_argument("--question", default=LOOKUP_CHECK_QUESTION)
    p.add_argument("--budget", type=float, default=LOOKUP_CHECK_MAX_USD, help=f"at most {LOOKUP_CHECK_MAX_USD:.2f}")
    p.add_argument("--search-only", action="store_true", help="WebSearch alone (no pages fetched; the hook then never runs)")
    p = sub.add_parser("handoff-check", help="each configured machine's wrapper: describe, then check each folder Settings holds, one line each; "
                       "the database read only, never migrated; no prompt")
    p.add_argument("machine", nargs="?")
    p.add_argument("--folder")
    p = sub.add_parser("source-check", help="one of your own sources: its tool listing (found, missing, refused: writes), stored for the assistant, and one call; never prints the result or the token")
    p.add_argument("id")
    p.add_argument("--db", help="the database to store the listing in (default: FACTOTUM_DB); it is migrated like every command's")
    p = sub.add_parser("effective", help="what each switch is and where it comes from (Settings, the config file, the code's default); read-only")
    p.add_argument("keys", nargs="*")
    p.add_argument("--as-before", action="store_true", help="absent keys as the code before 2026-11-10 read them; diff against the plain output when deploying")
    sub.add_parser("score")
    sub.add_parser("review")
    p = sub.add_parser("expire")
    p.add_argument("--apply", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "effective":
        return _effective(a.keys, a.as_before)
    if a.cmd == "links-check":
        return _links_check()
    if a.cmd == "aloud-report":
        return _aloud_report(a.days, a.session, a.json)
    if a.cmd == "view":
        return _view(a)
    if a.cmd == "stats":
        return _stats_cmd(a)
    if a.cmd == "tag":
        why = _tag_modes_problem(a)
        if why:
            print(why, file=sys.stderr)
            return 2
    if a.cmd == "tag" and a.queue:
        return _tag_queue(a)
    if a.cmd == "tag" and a.sample is not None:
        return _tag_sample(a)
    if a.cmd == "tag" and a.seed_skills and a.dry_run:
        return _tag_seed_check(a)
    if a.cmd == "tag" and not (a.seed_skills or a.backfill or a.retag) and (
            not a.ids or a.db or a.keep or a.json or a.names or a.ceiling is not None or a.model):
        print("tag: name the task ids (tag ID [ID ...] [--dry-run]); --db, --ceiling, --model, --keep, --json and --names go with --sample",
              file=sys.stderr)
        return 2
    if a.cmd == "assistant":
        return _assistant_cmd(a)
    if a.cmd == "source-check":
        return _source_check(a)
    if a.cmd == "handoff-check":
        return _handoff_check(a)
    if a.cmd == "lookup-check":
        return _lookup_check(a)

    if a.cmd == "sweep" and (a.states or a.days_back is not None):
        if not (a.which == "canvas" and a.states and a.days_back is not None and 1 <= a.days_back <= 730):
            print("sweep: --states and --days-back (1 to 730) go together and only with canvas", file=sys.stderr)
            return 2

    cfg = C.load()
    conn = connect(C.db_path())
    init_db(conn)
    ecfg = C.effective(cfg, get_settings(conn))
    today = definitions.today(ecfg)

    if a.cmd == "init-db":
        print(f"database ready at {C.db_path()}")
    elif a.cmd == "import-notion":
        from .importers.notion_tasks import run
        run(conn, ecfg, apply=a.apply, from_json=a.from_json, new_only=a.new_only, today=today)
    elif a.cmd == "serve":
        import uvicorn
        from .api import create_app
        from .claude import marks
        settled = marks.settle(conn)                 # a run the last end of the service cut short becomes its failed row
        if settled:
            print(f"factotum: {settled} Claude run{'s' if settled != 1 else ''} ended by the last restart recorded as failed", file=sys.stderr)
        marks.mark_into(C.db_path())                 # from here on, every Claude run of this process is marked before it starts
        if a.no_claude:
            no_claude(cfg)
        app = create_app(cfg)
        if not a.no_scheduler:
            from . import brief, canvas, gcal, mail_sweep, mail_triage, notion_mirror, planner, ripple, slack_sweep, summary
            from .scheduler import Scheduler
            # its own connection: the API holds one, and SQLite serialises writers with busy_timeout
            sched = Scheduler(cfg, connect(C.db_path()), mailer=brief.smtp_mailer, calendar=gcal, canvas=canvas, mail=mail_sweep, planner=planner,
                              mirror=notion_mirror, slack=slack_sweep, summary=summary, triage=mail_triage, ripple=ripple)
            sched.start()
            app.state.scheduler = sched          # the Today tab's Refresh asks this thread; with --no-scheduler the button is off
            _start_plaud_trigger(cfg)
        uvicorn.run(app, host=a.host or C.get(cfg, "server.host", "127.0.0.1"), port=a.port or int(C.get(cfg, "server.port", 8750)))
    elif a.cmd == "tick":
        from . import brief, gcal
        from . import canvas, mail_sweep, notion_mirror, planner, ripple, slack_sweep
        from .scheduler import Scheduler
        did = Scheduler(cfg, conn, mailer=brief.smtp_mailer, calendar=gcal, canvas=canvas, mail=mail_sweep, planner=planner, mirror=notion_mirror,
                        slack=slack_sweep, ripple=ripple).tick()
        print("\n".join(did) if did else "nothing due")
    elif a.cmd == "brief":
        from . import brief, gcal
        if a.send:
            print(brief.send(conn, ecfg, today, brief.smtp_mailer, gcal))
        else:
            print(brief.build(conn, ecfg, today)["text"])
    elif a.cmd == "google-auth":
        from . import gcal, reminders
        try:
            acct = gcal.account(ecfg, a.account)
        except RuntimeError as e:
            raise SystemExit(str(e))
        path = gcal.authorize(ecfg, manual=a.manual, account=acct)
        print(f"token written to {path}")
        told = {d["name"]: d for d in gcal.describe(ecfg)}
        me = told[acct["name"]]
        print(f"signed in as {me['as'] or '(unknown)'}" + (f"  ({me['error']})" if me["error"] else ""))
        same = [n for n, d in told.items() if n != acct["name"] and me["as"] and d["as"] == me["as"]]
        if same:
            print(f"  that is the same Google account as the sign-in {same[0]}: run this again and pick the other account in the browser")
        try:
            for e in gcal.events(ecfg, __import__("datetime").datetime.now(), __import__("datetime").datetime.now() + __import__("datetime").timedelta(days=7))[:10]:
                print(f"  {e['start']:<16} {e['summary'] or '(no title)'}{'  · accepted' if e['self_status'] == 'accepted' else ''}")
            if C.get(ecfg, "sources.calendar.enabled", False):
                print(gcal.keep_job(conn, ecfg, reminders.local_now(ecfg)))   # the wide fetch now, so the Calendar tab need not wait for midnight
        except RuntimeError as e:
            conn.rollback()
            raise SystemExit(f"the token is written, but the calendar could not be read: {e}")
    elif a.cmd == "sync-file":
        from . import sync_file
        if not a.plaud_id and not a.subject:
            raise SystemExit("give a recording id or --subject")
        res = sync_file.run(conn, ecfg, subject=a.subject, received=a.received, plaud_id=a.plaud_id, dry_run=a.dry_run, today=today)
        if not res["ok"]:
            raise SystemExit(f"failed: {res['error']}")
        if a.dry_run:
            print(json.dumps(res["data"], indent=1, ensure_ascii=False))
            print(f"\n(dry run · ${res['cost_usd']:.2f} · prompt and result kept under data/runs/{res['rec']['id']}/)")
        else:
            print(res["line"], f"· ${res['cost_usd']:.2f}")
    elif a.cmd == "add":
        from . import by_hand
        if a.dry_run:
            print(json.dumps(by_hand.preview(conn, ecfg, a.text, today), indent=1, ensure_ascii=False))
        else:
            try:
                res = by_hand.add(conn, ecfg, text=a.text, today=today)
            except ValueError as e:
                raise SystemExit(str(e))
            print(f"Task-{res['task_id']} {res['name']}")
            for r in res["refused"]:
                print(f"  {r['words']}: {r['why']}")
    elif a.cmd == "find":
        from . import by_hand
        for r in by_hand.search(conn, a.q)["results"]:
            when = f" {r['completed_at'][:10]}" if r["completed_at"] else ""
            merged = f" merged into Task-{r['merged_into']}" if r["merged_into"] else ""
            print(f"Task-{r['id']}  {r['status']}{when}{merged}  {r['name']}")
    elif a.cmd == "search":
        from . import search
        r = search.run(conn, ecfg, today, q=a.q, mode="fuzzy" if a.fuzzy else "match", within=a.within, status=a.status, project=a.project,
                       date_field=a.date_field, date_from=a.date_from, date_to=a.date_to, flags=a.only, sort=a.sort, limit=a.limit)
        print(f"{r['total']} match{'' if r['total'] == 1 else 'es'}: {r['said']}" + (" (nothing as written; these are close)" if r["fell_back"] else ""))
        for x in r["results"]:
            when = f" {x['completed_at'][:10]}" if x["status"] != "open" and x["completed_at"] else f" due {definitions.due_day(x['due'], ecfg)}" if x["status"] == "open" and definitions.due_day(x["due"], ecfg) else ""
            print(f"Task-{x['id']}  {x['status']}{when}  {x['name']}" + (f"\n    {x['snippet']['text']}" if x["snippet"] else ""))
        if r["more"]:
            print(f"… and {r['total'] - len(r['results'])} more (--limit)")
    elif a.cmd == "mcp":
        from . import mcp_server
        mcp_server.serve_stdio()            # stdout is the protocol from here on; logs go to stderr
    elif a.cmd == "chat":
        from . import chat
        if not a.text and not a.canned:
            raise SystemExit("give a message, or --canned search_mail|draft_reply with --attach <task id>")
        tid = a.thread or chat.new_thread(conn)

        def show(ev):
            if ev.get("type") == "status":
                print("  …", ev.get("text"), flush=True)
        res = chat.turn(conn, ecfg, tid, a.text, a.attach, today=today, canned=a.canned, on_event=show)
        if not res["ok"]:
            raise SystemExit(f"chat turn failed: {res['error']}")
        print(f"\n{res['reply_md']}\n")
        for i, pr in enumerate(res["proposals"]):
            print(f"  proposal {i}: {pr['label']}" + (" (the task follows this thread already)" if pr.get("applied") and pr.get("op") == "link_thread" else "") + (f" · {json.dumps(pr['fields'])}" if pr.get("fields") else ""))
        for d in res["drafts"]:
            print(f"  draft in Mailbird: {d.get('kind')} · {d.get('subject') or ''} · {d.get('account') or ''} (message {d.get('draft_message_id')})")
        for r in res["rejected"]:
            print(f"  rejected: {r}")
        print(f"\n(thread {tid} · ${res['cost_usd']:.2f} · stage proposals in the Chat tab; prompt and result under data/runs/chat/)")
    elif a.cmd == "chat-check":
        import io
        from . import chat, mcp_server
        from .claude import runner
        out = io.StringIO()
        ctx = mcp_server.Context(connect(C.db_path()), ecfg)
        mcp_server.serve(ctx, io.StringIO('{"jsonrpc":"2.0","id":1,"method":"tools/list"}\n'), out)
        names = [t["name"] for t in json.loads(out.getvalue())["result"]["tools"]]
        print(f"factotum mcp over a pipe: {len(names)} tools ({', '.join(names)})")
        try:
            mb = ctx.mail_client().call("list_accounts", {})
            print(f"Mailbird: {len(mb)} accounts reachable")
        except Exception as e:  # noqa: BLE001
            print(f"Mailbird: not reachable from here ({str(e)[:120]}); mail tools will report that to the model")
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            r = runner.run(ecfg, "check", 'Call tasks_query with status="open" and limit=1, then reply with only the JSON {"ok": true, "n": <the number of tasks returned>}. '
                           'If the tool is unavailable, reply {"ok": false}.', allowed_tools=chat.allowed_tools(), mcp_servers=chat.mcp_servers(ecfg, td), tools="",
                           on_event=lambda ev: None, workdir=td, timeout_s=120)
        passed = bool(r.ok and (r.data or {}).get("ok"))
        _log_check(conn, "chat-check", r, passed)
        if passed:
            print(f"Claude reached the server through the runner ({r.duration_ms} ms, ${r.cost_usd:.4f}); chat is ready")
        else:
            raise SystemExit(f"chat check failed: {r.error or r.data}\nIs the service's claude.binary absolute, and is `claude` logged in (claude-check)?")
    elif a.cmd == "claude-check":
        from .claude import runner
        r = runner.run(ecfg, "check", 'Reply with exactly the JSON object {"ok": true} and nothing else.', timeout_s=120)
        print("claude.binary", _binary_note(str(C.get(ecfg, "claude.binary", "claude"))))
        passed = bool(r.ok and r.data == {"ok": True})
        _log_check(conn, "claude-check", r, passed)
        if passed:
            print(f"claude is logged in (model {C.get(ecfg, 'claude.models.check', 'haiku')}, {r.duration_ms} ms, ${r.cost_usd:.4f})")
        else:
            raise SystemExit(f"claude check failed: {r.error}\nRun `claude` once as this user and log in, then try again.")
    elif a.cmd == "speech-check":
        return _speech_check(ecfg)
    elif a.cmd == "plaud-check":
        import subprocess
        from . import plaud, plaud_trigger
        print("sources.plaud.cli", _binary_note(str(C.get(ecfg, "sources.plaud.cli", "plaud"))))
        try:
            out = subprocess.run([C.get(ecfg, "sources.plaud.cli", "plaud"), "today"], capture_output=True, text=True, timeout=90)
            print(out.stdout.strip() or out.stderr.strip())
        except FileNotFoundError:
            raise SystemExit("plaud CLI not on PATH (docs/SETUP.md §2)")
        imap = plaud_trigger.imap_settings()
        if not imap:
            raise SystemExit("IMAP_USER / IMAP_PASSWORD not set: the trigger cannot start (docs/SETUP.md §8)")
        from imapclient import IMAPClient
        with IMAPClient(imap["host"], port=int(imap["port"]), use_uid=True, ssl=True) as server:
            server.login(imap["user"], imap["password"])
            server.select_folder(imap["folder"], readonly=True)
            f = C.get(ecfg, "sources.plaud.from_filter", "plaud.ai")
            n = len(server.search(["FROM", f])); u = len(server.search(["UNSEEN", "FROM", f]))
            print(f"trigger mailbox {imap['user']}/{imap['folder']}: {n} mails from {f}, {u} unseen (an unseen one is processed at the next service start)")
    elif a.cmd == "mail-check":
        import json as _json
        from .mailbird import Client
        client = Client(ecfg)
        have = {str(x.get("email") or "").lower(): x for x in client.call("list_accounts", {})}
        print(f"Mailbird at {client.url}: {len(have)} accounts: " + ", ".join(sorted(have)))
        for acc in rows(conn, "SELECT * FROM accounts"):
            roles = _json.loads(acc.get("roles_json") or "[]")
            state = "ok" if acc["address"].lower() in have else "NOT IN MAILBIRD"
            print(f"  {acc['address']:32} {'on ' if acc['enabled'] else 'off'} {','.join(roles):28} {state}")
        client.close()
    elif a.cmd == "canvas-check":
        import os
        from . import canvas
        if not os.environ.get("CANVAS_TOKEN"):
            raise SystemExit("CANVAS_TOKEN is not set in .env")
        data = canvas.fetch(ecfg, os.environ["CANVAS_TOKEN"], today)
        items = canvas.normalize(ecfg, data["items"])
        print(f"{len(data['items'])} items in the window, {len(items)} after filters, {len(data['announcements'])} announcements")
        for it in items:
            row = conn.execute("SELECT id, status FROM tasks WHERE source_key = ?", (it["key"],)).fetchone()
            print(f"  {it['due'] or 'undated':16} {it['state']:15} {it['project']:12} {it['name'][:50]:50} {'Task-%d %s' % (row[0], row[1]) if row else 'NEW'}")
    elif a.cmd == "slack-check":
        import os
        from . import slack
        ws = slack.workspaces(ecfg)
        if not ws:
            raise SystemExit("no workspaces under sources.slack.workspaces (config/factotum.yaml; docs/SETUP.md §12)")
        print(f"Slack {'on' if C.get(ecfg, 'sources.slack.enabled') else 'OFF (Settings → Slack)'}; {len(ws)} workspace(s) configured")
        for w in ws:
            if not w["ok"]:
                print(f"  {w['name']:20} ✗ {w['why']}"); continue
            client = slack.Client(os.environ[w["token_env"]])
            try:
                me = client.call("auth.test")
                chans = client.call("conversations.list", {"types": "public_channel,private_channel", "exclude_archived": "true", "limit": 200}).get("channels") or []
                try:
                    client.call("search.messages", {"query": "a", "count": 1}); search = "search ok (user token)"
                except slack.SlackError as e:
                    search = "no search: " + str(e).split(": ", 1)[-1][:80]
                print(f"  {w['name']:20} ✓ team {me.get('team')} as {me.get('user')} · {len(chans)} channels · {search}")
            except slack.SlackError as e:
                print(f"  {w['name']:20} ✗ {e}")
            finally:
                client.close()
    elif a.cmd == "discord-check":
        from . import discord
        gs = discord.guilds(ecfg)
        client = discord.Client(discord.token())
        try:
            me = client.get("/users/@me")
            mine = {g["id"]: g["name"] for g in client.get("/users/@me/guilds")}
            print(f"Discord {'on' if C.get(ecfg, 'sources.discord.enabled') else 'OFF (Settings → Discord)'}; bot {me.get('username')} is in {len(mine)} server(s); {len(gs)} configured")
            for g in gs:
                if g["id"] not in mine:
                    print(f"  {g['name']:20} ✗ the bot is not in server {g['id']} (invite it: docs/SETUP.md §13)"); continue
                chans = [c for c in client.get(f"/guilds/{g['id']}/channels") if discord.is_text(c)]
                probe = ""
                if chans:
                    try:
                        ms = client.get(f"/channels/{chans[0]['id']}/messages", {"limit": 1})
                        probe = " · content " + ("readable" if (ms and ms[0].get("content")) else "EMPTY: enable the Message Content intent") if ms else " · no messages in #" + str(chans[0].get("name"))
                    except discord.DiscordError as e:
                        probe = f" · cannot read #{chans[0].get('name')}: {e}"
                print(f"  {g['name']:20} ✓ as {mine[g['id']]} · {len(chans)} text channels{probe}")
            for gid, name in mine.items():
                if gid not in {g["id"] for g in gs}:
                    print(f"  (bot is also in {name!r}, id {gid}, not in the config)")
        finally:
            client.close()
    elif a.cmd == "mirror":
        from . import notion_mirror
        if not C.get(ecfg, "sinks.notion_tasks_mirror.enabled") and not a.dry_run:
            print("the mirror is off (Settings → Notion tasks mirror); pushing anyway because you asked")
        total = {"created": 0, "updated": 0, "failed": []}
        if a.task and not a.dry_run:
            fresh = [r["id"] for r in rows(conn, f"SELECT id FROM tasks WHERE notion_page_id IS NULL AND id IN ({','.join('?' * len(a.task))})", tuple(a.task))]
            if fresh:
                print(f"  note: Task-{', Task-'.join(map(str, fresh))} ha{'s' if len(fresh) == 1 else 've'} no Notion page yet; creating out of id order lets Notion's Task ID counter drift from Factotum's ids")
        while True:
            res = notion_mirror.sweep(conn, ecfg, all_rows=a.all, dry_run=a.dry_run, cap=10**6 if a.all or a.task else 200, ids=a.task)
            if a.dry_run:
                print(f"{res['pending']} rows would be pushed (dry run)"); break
            for k in ("created", "updated"):
                total[k] += res[k]
            total["failed"] += res["failed"]
            print(f"  created {res['created']}, updated {res['updated']}, failed {len(res['failed'])}, {res['pending']} pending")
            if a.all or a.task or not res["pending"] or not (res["created"] or res["updated"]):
                break
        for f in total["failed"]:
            print("  !", f)
        if not a.dry_run:
            print(f"done: created {total['created']}, updated {total['updated']}, failed {len(total['failed'])}")
    elif a.cmd == "connectors":
        from . import oauth
        if a.revoke:
            print("revoked" if oauth.revoke_client(conn, a.revoke) else "no such connector (or already revoked)")
        if a.arm:
            print(f"armed until {oauth.arm(conn)}: approve the connector in the app that asked")
        print(f"connector {'on' if oauth.enabled(ecfg) else 'OFF (Settings → Connections)'}; URL for claude.ai: {oauth.resource(ecfg)}" + (f"; armed until {oauth.armed(conn)}" if oauth.armed(conn) else ""))
        for c in oauth.connectors(conn):
            state = f"revoked {c['revoked_at'][:10]}" if c["revoked_at"] else f"{c['tokens']} live token(s)"
            print(f"  {c['client_id']:34} {(c['name'] or '')[:24]:24} registered {c['created_at'][:10]}  last used {(c['last_used_at'] or '—')[:16]}  {state}")
    elif a.cmd == "planner":
        from . import brief, gcal, planner
        res = planner.run(conn, ecfg, today, calendar=gcal, dry_run=a.dry_run)
        if not res["ok"]:
            raise SystemExit(f"planner failed: {res['error']}")
        if a.dry_run:
            print(json.dumps(res["data"], indent=1, ensure_ascii=False)); print(f"\n(dry run · ${res['cost_usd']:.2f} · prompt under data/runs/planner/{today}/)")
        else:
            print(res["line"], f"· ${res['cost_usd']:.2f}")
            for r in res["rejected"]:
                print("  rejected:", r)
            if a.send:
                print(brief.send(conn, ecfg, today, brief.smtp_mailer, gcal, planner=res))
    elif a.cmd == "file-task":
        from . import filing
        res = filing.run(conn, ecfg, a.task_id, dry_run=a.dry_run, today=today)
        if not res["ok"]:
            raise SystemExit(f"filing failed: {res['error']}")
        print(json.dumps(res["data"], indent=1, ensure_ascii=False) if a.dry_run else res["line"])
        print(f"\n({'dry run · ' if a.dry_run else ''}${res['cost_usd']:.2f} · prompt under data/runs/filing/{a.task_id}/)")
    elif a.cmd == "highlight":
        return _highlight_cmd(conn, ecfg, a)
    elif a.cmd == "tag" and a.seed_skills:
        from . import tagging
        res = tagging.seed(conn, ecfg, today=today)          # whatever claude.tagging.enabled says: an explicit command
        if not res["ok"]:
            raise SystemExit(f"skills seed failed: {res.get('error')}")
        _tag_seed_print(res)
    elif a.cmd == "tag" and (a.backfill or a.retag):
        return _tag_requested(conn, ecfg, a, today)
    elif a.cmd == "tag":
        from . import tagging
        res = tagging.run_group(conn, ecfg, a.ids, dry_run=a.dry_run, today=today, queue="command")   # whatever claude.tagging.enabled says
        if not res["ok"]:
            raise SystemExit(f"tagging failed: {res.get('error')}")
        if res.get("dry_run"):
            for op in res["ops"]:
                ls = op["fields"]["lists"]
                print(f"Task-{op['task_id']}: " + " · ".join(f"{lst} {' '.join(ls[lst]) or '-'}" for lst in ("type", "skill", "signal") if lst in ls))
            for sg in res["suggest"]:
                print(f"suggested in {sg['list']}: {json.dumps(sg['name'], ensure_ascii=False)} for " + ", ".join(f"Task-{i}" for i in sg["task_ids"]))
            print(f"dropped: {sum(res['dropped'].values())}")
        print(res["line"])
        print(f"({'dry run · ' if a.dry_run else ''}${res['cost_usd']:.4f} at API prices · prompt under data/runs/tagging/{today}/)")
    elif a.cmd == "ripple":
        from . import ripple
        res = ripple.run(conn, ecfg, [a.task_id], today, dry_run=a.dry_run)     # whatever claude.ripple.enabled says: an explicit command
        if not res["ok"]:
            raise SystemExit(f"ripple failed: {res['error']}")
        if res.get("dry_run"):
            print(json.dumps(res["data"], indent=1, ensure_ascii=False))
            for p in res["preview"]:
                print(f"Task-{p['task_id']}: {p['effect']} · {p['verdict']}" if "effect" in p else f"  {p['proposal'] or '(no card)'} · {p['verdict']}")
            print(f"(dry run · ${res['cost_usd']:.2f} · prompt under data/runs/ripple/{today}/)")
        else:
            print(res["line"])
    elif a.cmd == "sweep":
        from datetime import datetime as _dt
        from . import canvas, gcal, mail_sweep, slack_sweep, suggestions
        now = _dt.now()
        mod = {"mail": mail_sweep, "canvas": canvas, "calendar": gcal, "slack": slack_sweep, "links": suggestions}[a.which]
        if a.states:
            from . import reminders
            print(canvas.states_job(conn, ecfg, reminders.local_now(ecfg), a.days_back))
        else:
            print(mod.sweep_job(conn, ecfg, now) or "nothing to do")
    elif a.cmd == "calendar-check":
        from datetime import datetime, timedelta
        from . import gcal
        if a.calendars:
            for d in gcal.describe(ecfg):
                state = (f"signed in as {d['as'] or '(unknown)'}" if d["signed_in"] else
                         f"not signed in yet: run `python -m factotum google-auth --account {d['name']} --manual`" if not d["error"] else "cannot sign in")
                print(f"{d['name']}: {state}" + (f"  ({d['error']})" if d["error"] else ""))
                for c in d["calendars"]:
                    print(f"  {'read    ' if c['read'] else 'left out'}  {c['name'] or c['id']}  ({c['why']})"
                          + (f"  CANNOT BE READ: {c['error']}; untick it in Google Calendar or the whole calendar stays unread" if c.get("error") else ""))
            if not gcal.every_calendar(ecfg):
                print("sources.calendar.every_calendar is off: one calendar a sign-in is read")
        evs = gcal.events(ecfg, datetime.now(), datetime.now() + timedelta(days=7))
        for e in evs:
            print(f"  {e['start']:<16} {e['summary'] or '(no title)'}{'  · accepted' if e['self_status'] == 'accepted' else ''}")
        print(f"{len(evs)} events in the next 7 days")
    elif a.cmd == "score":
        for t in relations.scored(conn, rows(conn, "SELECT * FROM tasks WHERE status = 'open' ORDER BY COALESCE(due,'9999'), id"), today, ecfg):
            print(f"{t['score']:3d} {t['priority']} Task-{t['id']:<4} {(t['project'] or '-')[:14]:<14} {t['name'][:60]:<60} {'; '.join(t['score_reasons'])}")
    elif a.cmd == "review":
        last = get_settings(conn).get("state.last_review_at")
        q = lifecycle.build_review_queue(relations.annotate(conn, plans.open_rows(conn), ecfg), today, ecfg, None if not last else date.fromisoformat(last))
        for i in q:
            t = i["task"]
            print(f"{i['primary']:16s} Task-{t['id']:<4} {t['name'][:70]}")
        print(f"{len(q)} items")
    elif a.cmd == "expire":
        due = lifecycle.expire(relations.annotate(conn, plans.open_rows(conn), ecfg), today, ecfg)
        for tid, st, why in due:
            print(f"{st:6s} Task-{tid}: {why}")
        if a.apply and due:
            res = batches.apply(conn, [{"task_id": tid, "op": "fade" if st == "faded" else "lapse"} for tid, st, _ in due], "automation", today)
            print(res)
        else:
            print(f"{len(due)} would expire (add --apply)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
