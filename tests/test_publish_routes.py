"""Task stats 2, Task 4: the preview, Confirm, Publish, Download and their routes (stats_publish.py). The token is single use,
bound and short-lived; the egress row is committed before the first file; one Publish at a time; Confirm, take, write_folder
and zip_bytes have their routes as their only callers. Every folder is under tmp_path; a "repository" is a folder holding a
`.git` directory made by mkdir; nothing runs git. Every name is made up."""
import copy
import hashlib
import io
import json
import re
import sqlite3
import zipfile
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import lookup_helpers as SURF
import public_world as PW
from factotum import api, config as C, egress, stats_public as SP, stats_publish as SPub
from factotum.api import create_app

ROOT = Path(__file__).resolve().parents[1]
TITLE = "A made-up work record"


def site(tmp_path) -> tuple[Path, Path]:
    repo = tmp_path / "site"
    (repo / ".git").mkdir(parents=True)
    folder = repo / "stats"
    folder.mkdir()
    return repo, folder


def setup_cfg(cfg, tmp_path, *, title=True, folder=True, indexable=False) -> dict:
    c = PW.public_cfg(cfg)
    if title:
        C.set_(c, "stats.public.title", TITLE)
    if folder:
        repo, f = site(tmp_path)
        C.set_(c, "stats.publish.folder", str(f))
        C.set_(c, "stats.publish.repo", str(repo))
        C.set_(c, "stats.publish.label", "my site")
    C.set_(c, "stats.public.indexable", indexable)
    return c


def make(conn, cfg, tmp_path, **kw):
    c = setup_cfg(cfg, tmp_path, **kw)
    PW.build(conn, c)
    app = create_app(c, db_path=str(tmp_path / "t.db"))
    return app, TestClient(app), c


@pytest.fixture
def world(conn, cfg, tmp_path):
    return make(conn, cfg, tmp_path)


def folder_of(c) -> Path:
    return Path(C.get(c, "stats.publish.folder"))


def preview(client) -> dict:
    r = client.get("/api/stats/public/preview")
    assert r.status_code == 200, r.text
    return r.json()


def confirm(client, how="folder", sha=None):
    sha = sha or preview(client)["sha"]
    return client.post("/api/stats/public/confirm", json={"sha": sha, "how": how})


def token(client, how="folder") -> str:
    r = confirm(client, how)
    assert r.status_code == 200, r.text
    return r.json()["token"]


def publish(client, tok):
    return client.post("/api/stats/public/publish", json={"token": tok})


def download(client, tok):
    return client.post("/api/stats/public/download", json={"token": tok})


def egress_rows(tmp_path) -> list[dict]:
    c = sqlite3.connect(tmp_path / "t.db")
    c.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in c.execute("SELECT * FROM egress ORDER BY id")]
    finally:
        c.close()


def grow_more(conn, c, n=12):
    """More made-up finished work in Project A: the figures, and so the bundle's hash, change."""
    import stats_world as W
    res = W._act(conn, c, [{"op": "create", "fields": {"name": f"More work {i}", "project": PW.A, "effort": "S"}} for i in range(n)],
                 "ui", "2026-11-25", hh=9)
    W._act(conn, c, [{"op": "done", "task_id": t} for t in res["created"]], "ui", "2026-11-25", hh=10)
    conn.commit()


def test_the_token_is_bound_single_use_and_lapses(world, monkeypatch, tmp_path):
    app, client, c = world
    p = preview(client)
    other = "0" * 64
    assert (confirm(client, sha=other).status_code, confirm(client, sha=other).json()["why"]) == (409, "stale")
    tok = token(client, "folder")
    r = download(client, tok)                                                  # another how
    assert (r.status_code, r.json()["why"]) == (409, "stale")
    tok = token(client, "folder")
    newer = token(client, "folder")                                            # a newer confirm replaces it
    assert (publish(client, tok).status_code, publish(client, tok).json()["why"]) == (409, "token")
    assert publish(client, newer).status_code == 200
    r = publish(client, newer)                                                 # a used token
    assert (r.status_code, r.json()["why"]) == (409, "token")
    tok = token(client, "folder")
    later = SPub._utcnow() + timedelta(seconds=SPub.TOKEN_S + 1)
    monkeypatch.setattr(SPub, "_utcnow", lambda: later)                       # past five minutes
    r = publish(client, tok)
    assert (r.status_code, r.json()["why"]) == (409, "lapsed")
    assert p["state"] == "ok"
    assert [e["kind"] for e in egress_rows(tmp_path)] == ["publish"]           # only the one Publish wrote a row


def test_a_changed_bundle_is_stale(conn, world):
    app, client, c = world
    sha = preview(client)["sha"]
    tok = token(client)
    grow_more(conn, c)
    assert preview(client)["sha"] != sha
    r = publish(client, tok)
    assert (r.status_code, r.json()) == (409, {"detail": "The numbers changed since your preview.", "why": "stale"})
    r = confirm(client, sha=sha)
    assert (r.status_code, r.json()["detail"]) == (409, SPub.WORDS["stale"])
    assert not any(folder_of(c).iterdir())


def test_the_egress_row_comes_before_the_first_file(world, monkeypatch, tmp_path):
    app, client, c = world
    real = SPub.write_folder
    seen = []

    def checked(cfg, b):
        rows = egress_rows(tmp_path)                                         # another connection: only what was committed
        assert [(r["kind"], r["ok"], r["confirmed_by"], r["ref"]) for r in rows] == [("publish", None, "page_tap", b.sha)]
        assert not any(folder_of(c).iterdir())
        seen.append(1)
        return real(cfg, b)

    monkeypatch.setattr(SPub, "write_folder", checked)
    assert publish(client, token(client)).status_code == 200 and seen
    row = egress_rows(tmp_path)[-1]
    assert (row["ok"], row["dest"]) == (1, "my site")
    assert re.fullmatch(r"stats bundle [0-9a-f]{12}, 3 files, panels: glance, effort, kinds, skills, follow_through, goals, signals, "
                        r"months, projects", row["what"])
    # a failing egress.write writes no file
    for f in list(folder_of(c).iterdir()):
        f.unlink()
    tok = token(client)

    def broken(*a, **k):
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(egress, "write", broken)
    monkeypatch.setattr(SPub, "write_folder", lambda cfg, b: pytest.fail("a file was written"))
    with pytest.raises(sqlite3.OperationalError):
        publish(client, tok)
    assert not any(folder_of(c).iterdir())


def test_a_second_publish_while_one_writes_answers_409_busy(world, monkeypatch):
    app, client, c = world
    real = SPub.write_folder
    second = {}

    def slow(cfg, b):
        second["publish"] = publish(client, "x" * 20)
        second["download"] = download(client, "x" * 20)
        return real(cfg, b)

    monkeypatch.setattr(SPub, "write_folder", slow)
    assert publish(client, token(client)).status_code == 200
    for k in ("publish", "download"):
        assert (second[k].status_code, second[k].json()) == (409, {"detail": SPub.WORDS["busy"], "why": "busy"}), k
    with SPub.held():
        with pytest.raises(SPub.Busy):
            with SPub.held():
                pass
    monkeypatch.setattr(SPub, "write_folder", real)
    with SPub.held():
        tok = "y" * 20
        assert publish(client, tok).json()["why"] == "busy"


def test_confirm_take_write_and_zip_have_their_callers_and_no_surface_names_them():
    assert SURF.callers("confirm", module="stats_publish") == {("api.py", "stats_public_confirm")}
    assert SURF.callers("take", module="stats_publish") == {("api.py", "stats_public_publish"), ("api.py", "stats_public_download")}
    assert SURF.callers("write_folder", module="stats_publish") == {("api.py", "stats_public_publish")}
    assert SURF.callers("zip_bytes", module="stats_publish") == {("api.py", "stats_public_download")}
    assert SURF.callers("later", module="stats_publish") == {("api.py", "stats_public_later")}
    f = ROOT / "factotum"
    files = sorted((f / "aloud").rglob("*.py")) + sorted(f.glob("chat*.py")) + [f / "mcp_server.py", f / "review_mcp.py"]
    assert len(files) > 6
    for p in files:
        text = p.read_text(encoding="utf-8")
        assert not re.search(r"\bstats_publish\b|/api/stats/public", text), p.name
    src = (f / "stats_publish.py").read_text(encoding="utf-8")
    assert not re.search(r"\bsubprocess\b|os\.system|os\.exec|os\.spawn|os\.popen|posix_spawn", src)


def test_the_preview_route_headers_and_404(world):
    app, client, c = world
    p = preview(client)
    for name in ("index.html", "card.html", "stats.json"):
        r = client.get(f"/stats/preview/{p['sha']}/{name}")
        assert r.status_code == 200, name
        assert r.headers["content-security-policy"] == "sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src data:"
        assert r.headers["x-content-type-options"] == "nosniff" and r.headers["cache-control"] == "no-store"
        assert "x-factotum-build" not in r.headers                           # outside /api: no build stamp
    assert client.get(f"/stats/preview/{p['sha']}/index.html").content.startswith(b"<!doctype html>")
    for bad in (f"/stats/preview/{'0' * 64}/index.html", f"/stats/preview/{p['sha']}/.factotum-publish.json",
                f"/stats/preview/{p['sha']}/other.html", f"/stats/preview/{p['sha']}/..", f"/stats/preview/{p['sha']}/%2e%2e",
                f"/stats/preview/{p['sha'][:12]}/index.html", f"/stats/preview/{p['sha']}/..%2fstats.json"):
        assert client.get(bad).status_code == 404, bad
    r = client.get("/stats/publish")
    assert r.status_code == 200 and "text/html" in r.headers["content-type"]
    assert "stats/publish" not in api.SHORTCUT_PATHS and "stats" in api.PAGE_TABS
    assert not any("preview" in s for s in api.STAMPED)


def test_nothing_visible_says_so_and_builds_nothing(conn, cfg, tmp_path, monkeypatch):
    c = setup_cfg(cfg, tmp_path)
    for p in (PW.A, PW.B):
        c = PW.set_public(c, p, None)
    PW.build(conn, c)
    client = TestClient(create_app(c, db_path=str(tmp_path / "t.db")))
    monkeypatch.setattr(SP, "bundle", lambda *a, **k: pytest.fail("built"))
    assert preview(client) == {"state": "nothing_visible"}
    r = client.post("/api/stats/public/confirm", json={"sha": "a" * 64, "how": "folder"})
    assert (r.status_code, r.json()["why"]) == (409, "nothing_visible")
    assert client.get(f"/stats/preview/{'a' * 64}/index.html").status_code == 404
    assert client.get("/api/stats/public").status_code == 200


def test_without_a_title_or_a_folder(conn, cfg, tmp_path):
    app, client, c = make(conn, cfg, tmp_path, title=False, folder=False)
    p = preview(client)
    assert p["state"] == "ok" and p["title_set"] is False and p["folder"] == {"set": False, "label": "publish folder", "problem": None}
    for how in ("folder", "download"):
        r = confirm(client, how)
        assert (r.status_code, r.json()["why"], r.json()["detail"]) == (409, "no_title", SPub.WORDS["no_title"]), how
    C.set_(c, "stats.public.title", TITLE)                                     # the app reads this very dict
    r = confirm(client, "folder")
    assert (r.status_code, r.json()["why"]) == (409, "no_folder")
    r = confirm(client, "download")
    assert r.status_code == 200
    words = r.json()["words"]
    assert "Download hands a zip to this browser holding .factotum-publish.json, card.html, index.html and stats.json." in words
    z = download(client, r.json()["token"])
    assert z.status_code == 200 and z.headers["content-type"] == "application/zip"
    assert sorted(zipfile.ZipFile(io.BytesIO(z.content)).namelist()) == [".factotum-publish.json", "card.html", "index.html", "stats.json"]
    assert egress_rows(tmp_path)[-1]["dest"] == "download"


def test_a_publishes_row_reads_whole_after_its_egress_row_was_pruned(conn, world, tmp_path):
    app, client, c = world
    assert publish(client, token(client)).status_code == 200
    w = sqlite3.connect(tmp_path / "t.db")
    w.execute("DELETE FROM egress")
    w.commit()
    w.row_factory = sqlite3.Row
    row = dict(w.execute("SELECT * FROM stats_publishes").fetchone())
    w.close()
    assert row["how"] == "folder" and row["label"] == "my site" and row["format"] == SP.FORMAT and row["egress_id"] is not None
    tree = json.loads(row["bundle_json"])
    assert tree["named"] == {PW.SLUG: {"label": PW.LABEL_A, "description": PW.DESC_A}}
    vis = json.loads(row["visibility_json"])
    assert vis[PW.A] == {"public": "detail", "resume": "none"} and vis[PW.B]["public"] == "aggregate" and vis[PW.C]["public"] == "none"
    files = json.loads(row["files_json"])
    assert sorted(files["files"]) == [".factotum-publish.json", "card.html", "index.html"]
    o = client.get("/api/stats/public").json()
    assert o["last"]["how"] == "folder" and o["last"]["label"] == "my site"
    C.set_(c, "taxonomy.projects", [dict(p, public="none") if p.get("name") == PW.B else p for p in c["taxonomy"]["projects"]])
    assert preview(client)["changed"] == [{"project": PW.B, "from": "aggregate", "to": "none"}]


def test_every_route_is_classified():
    want = {("POST", "/api/stats/public/confirm"): "Stats: a confirmation for a Publish is made; no task or item changes.",
            ("POST", "/api/stats/public/publish"): "Stats: the public bundle written into the owner's folder; no task or item changes.",
            ("POST", "/api/stats/public/download"): "Stats: the public bundle handed to this browser; no task or item changes.",
            ("POST", "/api/stats/public/later"): "Stats: the stale reminder put off; no task or item changes."}
    for k, v in want.items():
        assert api.NOT_PRESS.get(k) == v and k not in api.PRESS_ROUTES, k
    app = create_app(C.load(Path(__file__).parent / "fixtures" / "factotum.fixture.yaml"), db_path=":memory:")
    writes = {(m, r.path) for r in app.routes for m in getattr(r, "methods", ()) or () if m in ("POST", "PUT", "DELETE")
              and r.path.startswith("/api/stats/public")}
    assert writes == set(want)


def test_identical_input_gives_identical_bytes_and_nothing_to_commit(world):
    app, client, c = world
    first = publish(client, token(client)).json()
    assert first["written"] == ["index.html", "card.html", ".factotum-publish.json"] and first["snippet"] == SPub.SNIPPET
    assert set(first["panels"].values()) == {"new"}
    snap = {f.name: f.read_bytes() for f in folder_of(c).iterdir()}
    again = publish(client, token(client)).json()
    assert again["written"] == [] and again["removed"] == [] and sorted(again["unchanged"]) == sorted(snap)
    assert SPub.WORDS["nothing"] in again["words"] and again["snippet"] is None
    assert set(again["panels"].values()) == {"same"}
    assert {f.name: f.read_bytes() for f in folder_of(c).iterdir()} == snap
    z1, z2 = download(client, token(client, "download")).content, download(client, token(client, "download")).content
    assert z1 == z2 and hashlib.sha256(z1).hexdigest()


def test_no_folder_read_runs_under_the_write_lock(world, monkeypatch):
    """Fix round 1: confirm and take get the folder's problem read by the route BEFORE commit_lock."""
    app, client, c = world
    lock, real, seen = app.state.commit_lock, SPub._folder_problem, []

    def watched(cfg):
        seen.append(lock._is_owned())
        return real(cfg)

    monkeypatch.setattr(SPub, "_folder_problem", watched)
    assert publish(client, token(client)).status_code == 200
    assert seen and not any(seen)
