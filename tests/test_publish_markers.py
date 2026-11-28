"""Task stats 2, Task 4, ADVERSARIAL (class test 1 on every surface of what leaves). On the marker world (tests/public_world.py,
grown and with highlights, a check, a draft) and after a confirm, a Publish, a Download, a stale push and a brief: no marker in
any byte of the preview route's three files, the preview's JSON less `private` and `changed`, the confirmation, the Publish's
answer, the written folder, the zip, the `egress` row, the `stats_publishes` row's bundle and files, the push's payload, the
job's Log line and the brief's line; `private` holds only internal project names, labels and settings. Every name is made up."""
import html
import io
import json
import sqlite3
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import public_world as PW
from factotum import config as C, definitions, stats_publish as SPub
from factotum.api import create_app
from factotum.db import get_settings, set_setting
from test_public_scrub import DRAFT, check_row, grow, highlight
from test_publish_routes import setup_cfg

A_TEXT = "Raised beds finished on schedule"


def hidden() -> list[str]:
    return list(PW.MARKERS.values()) + [str(PW.GOAL_ID), PW.B_SKILL, DRAFT]


def assert_clean(what: str, text: str):
    for t in (text, html.unescape(text)):
        for h in hidden():
            assert h not in t, (what, h)
        assert "zqmark" not in t.lower(), what


def dump(v) -> str:
    return json.dumps(v, ensure_ascii=False, sort_keys=True)


@pytest.fixture
def world(conn, cfg, tmp_path):
    c = setup_cfg(cfg, tmp_path, indexable=True)
    C.set_(c, "notify.provider", "both")
    ids = PW.build(conn, c)
    grow(conn, c)
    check_row(conn, {"decided": [5, 5], "deliverable": [6, 6]})
    tid = ids["a_step_a"]
    highlight(conn, tid, A_TEXT)                                           # a detail project's finished task: shown
    highlight(conn, ids["b_only"], PW.MARKERS["name_b_goal"] + " was reached")   # an aggregate project's: never
    highlight(conn, ids["c_task"], "Shadow work " + PW.MARKERS["counterpart_b"])
    conn.execute("INSERT INTO highlights (task_id, state, draft, flags_json, rev) VALUES (?, 'draft', ?, '[]', 1)",
                 (ids["a_step_b"], DRAFT + " " + PW.MARKERS["name_a_step_b"]))
    conn.commit()
    client = TestClient(create_app(c, db_path=str(tmp_path / "t.db")))
    return client, c, ids


def test_no_marker_on_any_surface_of_what_leaves(conn, world, tmp_path):
    client, c, ids = world
    p = client.get("/api/stats/public/preview").json()
    assert p["state"] == "ok", p
    rest = {k: v for k, v in p.items() if k not in ("private", "changed")}
    assert_clean("preview", dump(rest))
    assert p["new"]["named"] == [PW.LABEL_A] and p["new"]["highlights_added"] >= 1
    for name in ("index.html", "card.html", "stats.json"):
        r = client.get(f"/stats/preview/{p['sha']}/{name}")
        assert r.status_code == 200
        assert_clean(name, r.content.decode("utf-8"))
    assert A_TEXT in client.get(f"/stats/preview/{p['sha']}/index.html").text

    # private: internal project names, their labels and settings only
    names = {pp["name"] for pp in c["taxonomy"]["projects"]} | {r[0] for r in conn.execute("SELECT DISTINCT project FROM tasks WHERE project IS NOT NULL")}
    priv = p["private"]
    assert set(priv) == {"named", "unnamed", "not_counted"}
    assert priv["named"] == [{"project": PW.A, "label": PW.LABEL_A}] and PW.B in priv["unnamed"] and PW.C in priv["not_counted"]
    for s in [x["project"] for x in priv["named"]] + priv["unnamed"] + priv["not_counted"]:
        assert s in names, s
    flat = dump(priv)
    for k, h in PW.MARKERS.items():
        if k not in ("project_a", "project_b", "project_c"):
            assert h not in flat, k
    assert DRAFT not in flat and "zqmark" not in flat.lower()

    # the confirmation (both hows), the Publish, the folder
    for how in ("download", "folder"):
        r = client.post("/api/stats/public/confirm", json={"sha": p["sha"], "how": how})
        assert r.status_code == 200, r.text
        conf = r.json()
        assert_clean(f"confirm {how}", dump({k: v for k, v in conf.items() if k != "token"}))
        assert "Counted without a name: 1 project." in conf["words"]
        tok = conf["token"]
    pub = client.post("/api/stats/public/publish", json={"token": tok})
    assert pub.status_code == 200, pub.text
    assert_clean("publish", dump(pub.json()))
    folder = Path(C.get(c, "stats.publish.folder"))
    assert sorted(f.name for f in folder.iterdir()) == [".factotum-publish.json", "card.html", "index.html", "stats.json"]
    for f in folder.iterdir():
        assert_clean(f.name, f.read_bytes().decode("utf-8"))

    # the zip
    tok = client.post("/api/stats/public/confirm", json={"sha": p["sha"], "how": "download"}).json()["token"]
    z = client.post("/api/stats/public/download", json={"token": tok}).content
    assert_clean("zip raw", z.decode("latin-1"))
    zf = zipfile.ZipFile(io.BytesIO(z))
    assert len(zf.namelist()) == 4
    for n in zf.namelist():
        assert_clean(f"zip {n}", n + zf.read(n).decode("utf-8"))

    # the egress rows and the stats_publishes rows
    db = sqlite3.connect(tmp_path / "t.db")
    try:
        rows = db.execute("SELECT at, kind, dest, what, confirmed_by, session_id, ref, ok FROM egress").fetchall()
        pubs = db.execute("SELECT how, label, files_json, bundle_json FROM stats_publishes").fetchall()
    finally:
        db.close()
    assert [r[1] for r in rows] == ["publish", "publish"] and {r[2] for r in rows} == {"my site", "download"}
    assert_clean("egress", dump([list(r) for r in rows]))
    assert len(pubs) == 2
    assert_clean("stats_publishes", dump([list(r) for r in pubs]))

    # the stale push and the brief's line
    published = get_settings(conn)[SPub.PUBLISHED_KEY]
    assert set(published) == {"at", "sha", "fp", "label"}
    published["at"] = (datetime.now(timezone.utc) - timedelta(days=40)).replace(microsecond=0).isoformat()
    published["fp"] = "0" * 64
    set_setting(conn, SPub.PUBLISHED_KEY, published)
    conn.commit()
    sent = []
    t = definitions.today(c)
    line = SPub.stale_job(conn, c, t, device_push=lambda cn, cf, n: sent.append(("app", n)) or {"sent": 1},
                          push=lambda cf, title, body, **kw: sent.append(("ntfy", title, body, kw)) or "m1")
    assert len(sent) == 2 and line
    assert_clean("push", dump(sent) + line)
    brief_line = SPub.brief_line(conn, c, t)
    assert brief_line and "40 days" in brief_line
    assert_clean("brief", brief_line)
    assert_clean("published key", dump(get_settings(conn)[SPub.PUBLISHED_KEY]) + dump(get_settings(conn)[SPub.TOLD_KEY]))

    # a setting changed since: `changed` names it to him, nothing else does
    C.set_(c, "taxonomy.projects", [dict(pp, public="none") if pp.get("name") == PW.B else pp for pp in c["taxonomy"]["projects"]])
    p2 = client.get("/api/stats/public/preview").json()
    assert p2["changed"] == [{"project": PW.B, "from": "aggregate", "to": "none"}]
    assert_clean("preview after", dump({k: v for k, v in p2.items() if k not in ("private", "changed")}))
    conf = client.post("/api/stats/public/confirm", json={"sha": p2["sha"], "how": "folder"}).json()
    assert_clean("confirm after", dump({k: v for k, v in conf.items() if k != "token"}))
    assert "Not counted: " in " ".join(conf["words"])


def test_a_refused_previews_conflicts_are_his_only(conn, world, tmp_path):
    """The fix pass, item 1: a skill's public name holding Project B's alias refuses the build; the refused preview carries
    the label in `private.conflicts` ({slot, name}) and nothing of it anywhere else: not in its reasons, not in Confirm's
    refusal, not in the Settings overview; no egress row is written."""
    client, c, ids = world
    label = "Soil work for " + PW.MARKERS["b_alias"]
    c["taxonomy"]["skills"] = [dict(s, public_name=label) if s["key"] == PW.B_SKILL else s for s in c["taxonomy"]["skills"]]
    p = client.get("/api/stats/public/preview").json()
    assert p["state"] == "refused" and set(p) == {"state", "reasons", "private"}
    assert p["private"] == {"conflicts": [{"slot": "skill", "name": label}]}
    assert_clean("refused preview", dump({k: v for k, v in p.items() if k != "private"}))
    r = client.post("/api/stats/public/confirm", json={"sha": "a" * 64, "how": "download"})
    assert r.status_code == 409 and r.json()["why"] == "refused"
    assert_clean("confirm refused", r.text)
    over = client.get("/api/stats/public").text                          # his Settings: internal project names, never the label
    assert label not in over and PW.MARKERS["b_alias"] not in over
    db = sqlite3.connect(tmp_path / "t.db")
    try:
        assert db.execute("SELECT COUNT(*) FROM egress").fetchone()[0] == 0
    finally:
        db.close()
    # a visibility problem: refused with no conflicts
    c["taxonomy"]["skills"] = [dict(s, public_name=PW.B_SKILL_PUBLIC) if s["key"] == PW.B_SKILL else s for s in c["taxonomy"]["skills"]]
    C.set_(c, "taxonomy.projects", [dict(pp, public_name=None) if pp.get("name") == PW.A else pp for pp in c["taxonomy"]["projects"]])
    p = client.get("/api/stats/public/preview").json()
    assert p["state"] == "refused" and p["private"] == {"conflicts": []}
