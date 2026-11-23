"""The fixture world the screen's parity tests stand on (stage 0 of the assistant, Tasks 3 to 8), and the node runner for
the page's grouping and overlay frozen at db5dfbc (`tests/js/screen_db5dfbc.js`).

`build_world` writes one small database that reaches every Today and Timeline group, every kind of staged change the
tray holds and every link arrangement the page draws; `run_old` runs the frozen page code over what the API answers.
Deterministic: the owner's day is the fixed `D`, every stamp is written out, and project names come from the tests'
fixture config, never typed here."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from factotum import config as C
from factotum import relations, reminders, tray
from factotum.db import upsert_task

D = date(2026, 11, 22)
NODE = shutil.which("node")
JS_DIR = Path(__file__).parent / "js"
FROZEN = JS_DIR / "screen_db5dfbc.js"
FROZEN_COMMIT = "db5dfbc"
FROZEN_SOURCE = "factotum/web/app.js"
# What the frozen copy holds, in the page's order at db5dfbc: the overlay (`view`, `overlayRel` and what they read) and the
# grouping (`todayGroups`, `timelineGroups`, `arrangeToday`, `nestWaiting`, `readyRow`, `topList`).
FROZEN_NAMES = ("TODAY", "esc", "byId", "BESIDE", "view", "openOnes", "topList", "fmtDue", "startOfDay", "daysTo",
                "suggestionStaged", "nameOf", "isOpenTask", "REL_OPS", "emptyRel", "overlayRel", "isWaiting", "hasLinks",
                "effectiveLinkView", "readyRow", "under", "nestWaiting", "arrangeToday", "dueDays", "todayGroups",
                "RECENT_CAP", "timelineGroups", "EDIT_FIELDS", "editKey")
_OPEN = "{[("
_CLOSE = "}])"


def cut(src: str, name: str) -> str:
    """One top-level declaration of the page script (`  const name =`, `  let name =` or `  function name(`), from the
    start of its first line to the end of the line on which its brackets close: `{[(` counted against `}])` over whole
    lines, so a one-line const is its one line. The declaration must be unique in `src`."""
    found = list(re.finditer(rf"^  (?:(?:const|let) {re.escape(name)} =|(?:async )?function {re.escape(name)}\()", src, re.M))
    assert len(found) == 1, f"{name}: {len(found)} declarations"
    lines = src[found[0].start():].split("\n")
    depth, out = 0, []
    for line in lines:
        out.append(line)
        depth += sum(line.count(c) for c in _OPEN) - sum(line.count(c) for c in _CLOSE)
        if depth <= 0:
            break
    assert depth == 0, f"{name}: brackets never close"
    return "\n".join(out)


def frozen_body(src: str) -> str:
    """The frozen copy's code: every name of FROZEN_NAMES cut from `src`, in the order they stand there, one per line."""
    pieces = sorted(((src.index(cut(src, n)), cut(src, n)) for n in FROZEN_NAMES))
    return "\n".join(p for _, p in pieces) + "\n"


def frozen_code() -> str:
    """The frozen file without its header (the comment lines before the first blank line)."""
    return FROZEN.read_text(encoding="utf-8").split("\n\n", 1)[1]


# --- the world ----------------------------------------------------------------------------------------------------

def _iso(n: int) -> str:
    return (D + timedelta(days=n)).isoformat()


def _projects(cfg: dict) -> dict[str, str]:
    """From the fixture config: `heavy` a high-weight project that fades, `never` one that never fades, `plain` and
    `other` two that are neither high nor never fading (undated rows in them are backlog, not long-term)."""
    ps = C.get(cfg, "taxonomy.projects", []) or []
    heavy = next(p["name"] for p in ps if p.get("weight") == "high" and not p.get("never_fade"))
    never = next(p["name"] for p in ps if p.get("never_fade"))
    plain = [p["name"] for p in ps if p.get("weight") != "high" and not p.get("never_fade")]
    assert len(plain) >= 2, "the fixture config needs two plain projects"
    return {"heavy": heavy, "never": never, "plain": plain[0], "other": plain[1]}


def build_world(conn, cfg) -> dict[str, int]:
    """The fixture world (Task 3's table): case name → task id, plus `suggested` → the link suggestion's evidence id.
    The tray's rows are written with `tray.write` (origin "page") and everything is committed."""
    P = _projects(cfg)
    ids: dict[str, int] = {}
    seq = [0]

    def add(case: str, *, due: int | str | None = None, hard: int = 0, project: str | None = None, **kw) -> int:
        seq[0] += 1
        n = seq[0]
        stamp = (datetime(2026, 10, 1, 8, 0) + timedelta(hours=n)).isoformat() + "+00:00"
        row = dict(name=kw.pop("name", case.replace("_", " ").capitalize()), project=project or P["plain"], status="open",
                   hard=hard, mentions=1, created_at=stamp, edited_at=stamp, last_mention_at="2026-11-20",
                   due=_iso(due) if isinstance(due, int) else due)
        row.update(kw)
        ids[case] = upsert_task(conn, row)
        return ids[case]

    def remind(case: str, fire_at: str) -> None:
        conn.execute("INSERT INTO reminders (task_id, fire_at, label, status, created_at) VALUES (?, ?, ?, 'pending', ?)",
                     (ids[case], fire_at, "reminder", "2026-11-20T08:00:00+00:00"))

    def link(src: str, kind: str, dst: str) -> None:
        relations.add(conn, ids[src], ids[dst], kind, None, "ui", None, at="2026-11-15T08:00:00+00:00")

    add("firm_yesterday", due=-1, hard=1)
    add("soft_yesterday", due=-1)
    add("firm_old_top", due=-5, hard=1, top_rank=2)
    add("reminded_overdue", due=-2, hard=1)
    remind("reminded_overdue", f"{_iso(0)}T10:00")
    add("soft_today_heavy", due=0, project=P["heavy"])
    add("firm_today_at_five", due=f"{_iso(0)}T17:00", hard=1, due_is_datetime=1)
    add("reminded_today", due=0)
    remind("reminded_today", f"{_iso(0)}T09:00")
    add("soft_tomorrow", due=1)
    add("firm_tomorrow_waiting", due=1, hard=1, waiting_on="Dana Lee")
    add("puller", due=4)
    add("firm_needed", due=1, hard=1)
    link("firm_needed", "waits_on", "puller")
    for n in (3, 7, 8, 14, 15):
        add(f"soft_day{n}", due=n)
    add("later_today", due=0, snoozed_until=_iso(3))
    add("waiting_parent", due=4)
    add("waiting_child", due=4)
    link("waiting_child", "waits_on", "waiting_parent")
    add("undated_parent")
    add("firm_waiting_child", due=5, hard=1)
    link("firm_waiting_child", "waits_on", "undated_parent")
    add("top_undated", top_rank=1)
    add("longterm_undated", longterm=1)
    add("never_fade_undated", project=P["never"])
    add("reminded_undated")
    remind("reminded_undated", f"{_iso(1)}T09:00")
    add("closed_done", status="done", completed_at="2026-11-21T10:00:00+00:00", closed_by="ui")
    add("freed", due=2)
    link("freed", "waits_on", "closed_done")
    add("staged_date")
    add("staged_done", due=0)
    add("staged_drop", due=-1, hard=1)
    add("staged_merge", due=2)
    add("merge_target", due=2)
    add("staged_link_a", due=3)
    add("staged_link_b", due=3)
    add("staged_later", due=0)
    add("staged_pin", due=1)
    add("staged_edit", due=3)
    for i in range(1, 25):
        add(f"filler_{i}", mentions=1 + (i - 1) % 5)
    eid = relations.suggest(conn, "waits_on", ids["soft_day3"], ids["soft_day8"], "named in its text", "text")
    assert eid is not None
    conn.execute("UPDATE evidence SET at = ? WHERE id = ?", ("2026-11-21T08:00:00+00:00", eid))
    ids["suggested"] = eid

    def put(key: str, task_id: int | None, op: str, fields: dict, label: str) -> dict:
        return {"put": key, "entry": {"task_id": task_id, "op": op, "fields": fields, "label": label}}

    i = ids
    tray.write(conn, [
        put(f"{i['staged_date']}:due", i["staged_date"], "set", {"due": _iso(7)}, "due"),
        put(str(i["staged_done"]), i["staged_done"], "done", {}, "done"),
        put(str(i["staged_drop"]), i["staged_drop"], "drop", {}, "drop"),
        put(f"rel:{i['staged_merge']}:same_as:{i['merge_target']}", i["staged_merge"], "merge", {"into": i["merge_target"]}, "merge"),
        put(f"rel:{i['staged_link_a']}:waits_on:{i['staged_link_b']}", i["staged_link_a"], "link",
            {"kind": "waits_on", "other": i["staged_link_b"]}, "link"),
        put(str(i["staged_later"]), i["staged_later"], "set", {"snoozed_until": _iso(2)}, "later"),
        put(f"{i['staged_pin']}:top", i["staged_pin"], "pin_top", {}, "pin to top"),
        put(f"{i['staged_edit']}:edit-project", i["staged_edit"], "set", {"project": P["other"]}, "project"),
        put(f"{i['staged_edit']}:edit-effort", i["staged_edit"], "set", {"effort": "XS"}, "effort"),
        put(f"e:{eid}", i["soft_day3"], "judge_evidence", {"evidence_id": eid, "verdict": "dismissed"}, "dismissed"),
    ], "page")
    conn.commit()
    return ids


def page_input(client) -> tuple[dict, list[list]]:
    """What the page loads: GET /api/tasks?status=open and GET /api/tray's entries ([key, entry, meta] each)."""
    data = client.get("/api/tasks", params={"status": "open"}).json()
    entries = client.get("/api/tray").json()["entries"]
    return data, entries


def _tray_key(k: str):
    """The page's `trayKey`: a task's bare id is a number in `staged`."""
    return int(k) if re.fullmatch(r"\d+", str(k)) else str(k)


def world_zone() -> str:
    """The zone the world's config names (`owner.timezone` of the tests' fixture config): where the owner's browser runs."""
    return str(C.get(C.load(Path(__file__).parent / "fixtures" / "factotum.fixture.yaml"), "owner.timezone"))


def run_old(data: dict, entries: list, body: str, tz: str | None = None) -> dict:
    """Run the frozen page code in node over `data` (GET /api/tasks) and the tray's `entries`, then `body`, which prints
    one JSON line (the last line of stdout is read). Supplies `let data, staged, linkView` ('all') and nothing else.
    Node runs in `tz`, by default the world's own zone (`world_zone`), as the owner's browser does: the page reads a due
    with a time and an offset in its own zone (`new Date(...)`), so the zone is part of what the frozen page answers."""
    assert NODE, "node is not installed"
    pairs = [[_tray_key(e[0]), e[1]] for e in entries]
    script = (f"let data = {json.dumps(data)};\nlet staged = new Map({json.dumps(pairs)});\nlet linkView = 'all';\n"
              + frozen_code() + "\n" + body + "\n")
    out = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=30, env={"PATH": "", "TZ": tz or world_zone()})
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])


# --- pytest fixtures (imported by the modules that use them) ---------------------------------------------------

@pytest.fixture
def world(conn, cfg, monkeypatch) -> dict[str, int]:
    """`build_world` on the `conn` fixture's database, with the owner's day fixed to D (reminders.local_now → D 09:00)."""
    monkeypatch.setattr(reminders, "local_now", lambda c: datetime(D.year, D.month, D.day, 9, 0))
    return build_world(conn, cfg)


@pytest.fixture
def world_client(world, cfg, tmp_path):
    """(a TestClient on the world's database, the world): the `conn` fixture's file, tmp_path / "t.db"."""
    from fastapi.testclient import TestClient
    from factotum.api import create_app
    return TestClient(create_app(cfg, db_path=str(tmp_path / "t.db"))), world
