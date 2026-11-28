"""Task stats 2, Task 4, ADVERSARIAL: no file outside the owner's folder can be written, followed or removed (a link at the
folder, at a parent or at a target; `..`; a crash between files), only Factotum's own files are removed, and no program is
ever started. Every folder is under tmp_path; a "repository" is a tmp_path folder holding a `.git` directory made by mkdir."""
import copy
import hashlib
import io
import json
import os
import subprocess
import zipfile
from datetime import date
from pathlib import Path

import pytest

import public_world as PW
from factotum import config as C, stats_public as SP, stats_publish as SPub
from test_publish_routes import TITLE, make, publish, setup_cfg, token

TODAY = date(2026, 11, 27)


@pytest.fixture
def built(conn, cfg, tmp_path):
    c = setup_cfg(cfg, tmp_path)
    PW.build(conn, c)
    return c, SP.bundle(conn, c, TODAY)


def snapshot(root: Path) -> dict:
    out = {}
    for p in sorted(root.rglob("*")):
        if p.name.startswith("t.db") or "runs" in p.parts:
            continue                                                       # the database: not a file the writer may touch
        if p.is_symlink():
            out[str(p)] = ("link", os.readlink(p))
        elif p.is_file():
            out[str(p)] = p.read_bytes()
        else:
            out[str(p)] = "dir"
    return out


def refused(c, b, words: str):
    assert SPub._folder_problem(c) == words
    with pytest.raises(SPub.Refused) as e:
        SPub.write_folder(c, b)
    assert str(e.value) == words


def with_folder(c, folder, repo=None) -> dict:
    c = copy.deepcopy(c)
    C.set_(c, "stats.publish.folder", str(folder))
    if repo is not None:
        C.set_(c, "stats.publish.repo", str(repo))
    return c


def test_a_folder_that_is_a_link_holds_foreign_files_or_lies_in_the_checkout_is_refused(built, tmp_path, monkeypatch):
    c, b = built
    assert not b.reasons
    repo = Path(C.get(c, "stats.publish.repo"))
    outside = tmp_path / "outside"
    outside.mkdir()
    before = snapshot(tmp_path)
    link = repo / "linked"                                                 # the folder itself a link
    link.symlink_to(outside, target_is_directory=True)
    refused(with_folder(c, link), b, SP.WORDS["folder_link"])
    real = repo / "real"
    (real / "deep").mkdir(parents=True)
    via = repo / "via"                                                     # a parent a link
    via.symlink_to(real, target_is_directory=True)
    refused(with_folder(c, via / "deep"), b, SP.WORDS["folder_link"])
    refused(with_folder(c, repo / ".." / "outside"), b, SPub.WORDS["not_in_repo"])     # `..` out of the repository
    refused(with_folder(c, "stats"), b, SP.WORDS["folder_not_absolute"])
    foreign = repo / "foreign"
    foreign.mkdir()
    (foreign / "notes.txt").write_text("his own")                          # files and no manifest
    refused(with_folder(c, foreign), b, SPub.WORDS["foreign"])
    monkeypatch.setattr(C, "ROOT", tmp_path)                               # inside Factotum's own checkout
    refused(with_folder(c, repo / "stats"), b, SP.WORDS["folder_checkout"])
    monkeypatch.undo()
    refused(with_folder({k: v for k, v in c.items()}, repo / "stats", repo=outside), b, SPub.WORDS["not_in_repo"])
    after = snapshot(tmp_path)
    for k, v in before.items():
        assert after[k] == v, k                                            # nothing that was there changed
    assert not any((repo / "stats").iterdir()) and not any(outside.iterdir())
    assert (foreign / "notes.txt").read_text() == "his own"


def test_a_target_that_is_a_link_refuses_before_any_write(conn, cfg, tmp_path):
    app, client, c = make(conn, cfg, tmp_path, indexable=True)
    folder = Path(C.get(c, "stats.publish.folder"))
    assert publish(client, token(client)).status_code == 200
    import stats_world as W
    res = W._act(conn, c, [{"op": "create", "fields": {"name": f"More {i}", "project": PW.A, "effort": "S"}} for i in range(12)],
                 "ui", "2026-11-25", hh=9)
    W._act(conn, c, [{"op": "done", "task_id": t} for t in res["created"]], "ui", "2026-11-25", hh=10)
    conn.commit()
    secret = tmp_path / "secret.txt"
    secret.write_bytes(b"outside the folder")
    for target in ("index.html", "stats.json", "card.html"):
        saved = (folder / target).read_bytes()
        (folder / target).unlink()
        (folder / target).symlink_to(secret)
        before = snapshot(tmp_path)
        r = publish(client, token(client))
        assert (r.status_code, r.json()["detail"]) == (409, SPub.WORDS["not_plain"]), target
        assert snapshot(tmp_path) == before, target                         # nothing written anywhere
        assert secret.read_bytes() == b"outside the folder"
        (folder / target).unlink()
        (folder / target).write_bytes(saved)
    (folder / "card.html").unlink()
    (folder / "card.html").mkdir()                                         # not a regular file
    before = snapshot(tmp_path)
    r = publish(client, token(client))
    assert (r.status_code, r.json()["detail"]) == (409, SPub.WORDS["not_plain"])
    assert snapshot(tmp_path) == before
    rows = [r for r in conn.execute("SELECT ok FROM egress ORDER BY id")]
    assert [r[0] for r in rows] == [1, 0, 0, 0, 0]                         # each refused write marked, never as sent


def test_only_its_own_files_are_deleted(conn, cfg, tmp_path):
    app, client, c = make(conn, cfg, tmp_path, indexable=True)
    folder = Path(C.get(c, "stats.publish.folder"))
    assert publish(client, token(client)).status_code == 200
    (folder / "stats.json").write_text("{}\n")                             # edited by him: another hash than the manifest's
    (folder / "notes.txt").write_text("never listed")
    C.set_(c, "stats.public.indexable", False)
    r = publish(client, token(client)).json()
    assert r["removed"] == []
    assert (folder / "stats.json").read_text() == "{}\n" and (folder / "notes.txt").read_text() == "never listed"
    man = json.loads((folder / SP.MANIFEST).read_text())
    assert sorted(man["files"]) == ["card.html", "index.html"]


def test_a_crash_between_files_is_repaired(built, conn, monkeypatch):
    c, b = built
    C.set_(c, "stats.public.indexable", True)
    b = SP.bundle(conn, c, TODAY)
    folder = Path(C.get(c, "stats.publish.folder"))
    first = SP.bundle(conn, c, date(2026, 11, 26))                        # another built day: other bytes
    assert first.sha != b.sha
    SPub.write_folder(c, first)
    real, calls = os.replace, []

    def crash(src, dst, **kw):
        calls.append(dst)
        if len(calls) == 2:
            raise OSError("the machine stopped")
        return real(src, dst, **kw)

    monkeypatch.setattr(os, "replace", crash)
    with pytest.raises(OSError):
        SPub.write_folder(c, b)
    monkeypatch.setattr(os, "replace", real)
    assert calls[0] == "stats.json"
    assert (folder / "stats.json").read_bytes() == b.files["stats.json"]
    assert (folder / "index.html").read_bytes() == first.files["index.html"]
    assert not [p for p in folder.iterdir() if p.name.startswith(".factotum-tmp")]   # the temporary file was removed
    res = SPub.write_folder(c, b)
    assert "stats.json" in res["unchanged"] and {"index.html", SP.MANIFEST} <= set(res["written"]) and not res["removed"]
    for name in ("stats.json", "index.html", "card.html", SP.MANIFEST):
        assert (folder / name).read_bytes() == b.files[name], name


def test_no_git_and_no_subprocess_is_started(conn, cfg, tmp_path, monkeypatch):
    def no(*a, **k):
        raise AssertionError("a program was started")
    monkeypatch.setattr(subprocess, "Popen", no)
    for name in ("system", "popen", "execv", "execve", "execvp", "execvpe", "execl", "execlp", "spawnv", "spawnvp", "posix_spawn",
                 "posix_spawnp", "fork"):
        if hasattr(os, name):
            monkeypatch.setattr(os, name, no)
    app, client, c = make(conn, cfg, tmp_path)
    assert publish(client, token(client)).status_code == 200
    assert client.post("/api/stats/public/download", json={"token": token(client, "download")}).status_code == 200
    assert sorted(p.name for p in Path(C.get(c, "stats.publish.folder")).iterdir()) == [SP.MANIFEST, "card.html", "index.html"]
    assert list((Path(C.get(c, "stats.publish.repo")) / ".git").iterdir()) == []      # nothing touched the repository's .git


def test_a_newer_format_or_a_check_build_is_refused(built):
    c, b = built
    folder = Path(C.get(c, "stats.publish.folder"))
    for man, words in (({"format": SP.FORMAT + 1, "built": "2026-11-27", "files": {}}, SPub.WORDS["newer"]),
                       ({"format": SP.FORMAT, "built": "2026-11-27", "files": {}, "check": True}, SPub.WORDS["check_build"]),
                       ({"format": SP.FORMAT, "built": "2026-11-27", "files": {"../escape": "0" * 64}}, SPub.WORDS["bad_manifest"])):
        (folder / SP.MANIFEST).write_text(json.dumps(man))
        before = snapshot(folder)
        refused(c, b, words)
        assert snapshot(folder) == before
    (folder / SP.MANIFEST).unlink()
    (folder / SP.MANIFEST).symlink_to(folder.parent / "elsewhere.json")
    refused(c, b, SPub.WORDS["bad_manifest"])


def test_the_data_file_follows_indexable(conn, cfg, tmp_path):
    app, client, c = make(conn, cfg, tmp_path)
    folder = Path(C.get(c, "stats.publish.folder"))
    assert publish(client, token(client)).status_code == 200
    assert not (folder / "stats.json").exists()
    C.set_(c, "stats.public.indexable", True)
    r = publish(client, token(client)).json()
    assert "stats.json" in r["written"] and (folder / "stats.json").exists()
    assert "stats.json" in json.loads((folder / SP.MANIFEST).read_text())["files"]
    C.set_(c, "stats.public.indexable", False)
    r = publish(client, token(client)).json()
    assert r["removed"] == ["stats.json"] and not (folder / "stats.json").exists()
    z = client.post("/api/stats/public/download", json={"token": token(client, "download")}).content
    assert "stats.json" in zipfile.ZipFile(io.BytesIO(z)).namelist()
