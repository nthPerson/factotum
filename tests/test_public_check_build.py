"""Task stats stage 2, Task 2: `python -m factotum stats --bundle DIR`, the marked check build of the public page, and the
folder rules it shares with Publish (`stats_public.folder_problem`). Every folder is under `tmp_path`; nothing runs git."""
import json
import os
import sqlite3
from html.parser import HTMLParser
from pathlib import Path

import pytest
import yaml

import public_world as PW
from factotum import config as C, stats_public as SP

FIXTURE = Path(__file__).parent / "fixtures" / "factotum.fixture.yaml"


@pytest.fixture
def pcfg(cfg):
    return PW.public_cfg(cfg)


def _copy(conn, path: Path) -> Path:
    """A backup-API copy in a folder of its own (a check build may not go inside the database's directory)."""
    path = path.parent / "dbs" / path.name
    path.parent.mkdir(exist_ok=True)
    dst = sqlite3.connect(path)
    conn.backup(dst)
    dst.close()
    return path


def _cli(monkeypatch, capsys, db, cfg_path, *argv):
    from factotum import __main__ as M
    monkeypatch.setenv("FACTOTUM_DB", str(db))
    monkeypatch.setenv("FACTOTUM_CONFIG", str(cfg_path))
    code = M.main(["stats", *argv])
    out = capsys.readouterr()
    return code, out.out, out.err


def _cfg_file(tmp_path, cfg) -> Path:
    p = tmp_path / "public.yaml"
    p.write_text(yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False))
    return p


class _First(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.in_body, self.first = False, None

    def handle_starttag(self, tag, attrs):
        self.in_body = self.in_body or tag == "body"

    def handle_data(self, data):
        if self.in_body and self.first is None and data.strip():
            self.first = data.strip()


def test_the_check_build_is_marked(conn, pcfg, tmp_path, monkeypatch, capsys):
    """Its first output line is WORDS["check_says"]; each page's body opens with WORDS["check"]; the JSON and the manifest
    carry "check": true; the four files and nothing else are written into the empty folder."""
    PW.build(conn, pcfg)
    db = _copy(conn, tmp_path / "copy.db")
    out = tmp_path / "out"
    out.mkdir()
    code, said, err = _cli(monkeypatch, capsys, db, _cfg_file(tmp_path, pcfg), "--bundle", str(out))
    assert code == 0, (said, err)
    assert said.splitlines()[0] == SP.WORDS["check_says"]
    assert sorted(p.name for p in out.iterdir()) == sorted(["index.html", "card.html", "stats.json", ".factotum-publish.json"])
    for name in ("index.html", "card.html"):
        p = _First()
        p.feed((out / name).read_text())
        assert p.first == SP.WORDS["check"], name
    assert json.loads((out / "stats.json").read_text())["check"] is True
    man = json.loads((out / ".factotum-publish.json").read_text())
    assert man["check"] is True and set(man["files"]) == {"index.html", "card.html", "stats.json"}
    assert all(not (out / n).is_symlink() for n in man["files"])
    # a build that is refused writes nothing
    bad = PW.set_public(pcfg, PW.A, "detail", public_name=None)
    out2 = tmp_path / "out2"
    out2.mkdir()
    code, said, _ = _cli(monkeypatch, capsys, db, _cfg_file(tmp_path, bad), "--bundle", str(out2))
    assert code == 1 and list(out2.iterdir()) == [] and said.strip()


def test_it_is_refused_in_a_git_tree_the_repo_the_folder_and_the_checkout(conn, pcfg, tmp_path, monkeypatch, capsys):
    """A folder inside a work tree (a `.git` entry above it; git is never run), not empty, a link, the publish folder or the
    site's repository, inside the checkout or the database's directory, relative or missing: each refused with its reason."""
    monkeypatch.setenv("FACTOTUM_DB", str(tmp_path / "db" / "t.db"))
    (tmp_path / "db").mkdir()
    repo = tmp_path / "site"
    (repo / ".git").mkdir(parents=True)
    (repo / "public" / "stats").mkdir(parents=True)
    full = tmp_path / "full"
    full.mkdir()
    (full / "x.txt").write_text("x")
    target = tmp_path / "target"
    target.mkdir()
    link = tmp_path / "link"
    link.symlink_to(target)
    pub, other = tmp_path / "pub", tmp_path / "elsewhere"
    pub.mkdir()
    other.mkdir()
    cfg = dict(pcfg)
    cfg["stats"] = dict(pcfg["stats"], publish=dict(pcfg["stats"]["publish"], folder=str(pub), repo=str(tmp_path / "repo2")))
    (tmp_path / "repo2" / "x").mkdir(parents=True)
    fp = lambda p: SP.folder_problem(p, cfg, check=True)
    assert fp(repo / "public" / "stats") == SP.WORDS["folder_git"]
    assert fp(full) == SP.WORDS["folder_not_empty"]
    assert fp(link) == SP.WORDS["folder_link"]
    assert fp(pub) == SP.WORDS["folder_publish"] and fp(tmp_path / "repo2" / "x") == SP.WORDS["folder_publish"]
    assert fp(C.ROOT / "tests") == SP.WORDS["folder_checkout"]
    assert fp(tmp_path / "db") == SP.WORDS["folder_db"]
    assert fp("relative/out") == SP.WORDS["folder_not_absolute"] and fp(tmp_path / "missing") == SP.WORDS["folder_missing"]
    assert fp("/") in (SP.WORDS["folder_root"], SP.WORDS["folder_checkout"])
    assert fp(Path.home()) == SP.WORDS["folder_home"]
    assert fp(other) is None and fp(target) is None
    assert SP.folder_problem(full, cfg, check=False) is None                  # Publish's own rules (Task 4) differ
    # the command: refused with the reason, exit 2, nothing written
    PW.build(conn, pcfg)
    db = _copy(conn, tmp_path / "copy.db")
    for folder, why in ((repo / "public" / "stats", "folder_git"), (full, "folder_not_empty"), (link, "folder_link")):
        code, said, err = _cli(monkeypatch, capsys, db, _cfg_file(tmp_path, pcfg), "--bundle", str(folder))
        assert code == 2 and err.strip() == f"stats --bundle: {SP.WORDS[why]}" and not said
    assert list((repo / "public" / "stats").iterdir()) == [] and list(target.iterdir()) == []


def test_it_reads_only_and_never_migrates(conn, pcfg, tmp_path, monkeypatch, capsys):
    """As `stats` itself: no database, exit 2 and none made; a copy keeps its version and tables; an older file is refused."""
    cfg_path = _cfg_file(tmp_path, pcfg)
    out = tmp_path / "out"
    out.mkdir()
    (tmp_path / "dbs").mkdir()
    code, _, err = _cli(monkeypatch, capsys, tmp_path / "dbs" / "none.db", cfg_path, "--bundle", str(out))
    assert code == 2 and "stats: no database at" in err and not (tmp_path / "dbs" / "none.db").exists()
    PW.build(conn, pcfg)
    copy = _copy(conn, tmp_path / "copy.db")

    def shape(p):
        c = sqlite3.connect(p)
        try:
            return c.execute("PRAGMA user_version").fetchone()[0], sorted(r[0] for r in c.execute("SELECT name FROM sqlite_master"))
        finally:
            c.close()
    before = shape(copy)
    code, _, _ = _cli(monkeypatch, capsys, copy, cfg_path, "--bundle", str(out))
    assert code == 0 and shape(copy) == before
    assert not Path(str(copy) + "-wal").exists() or os.path.getsize(str(copy) + "-wal") == 0
    old = _copy(conn, tmp_path / "old.db")
    c = sqlite3.connect(old)
    c.execute("DROP TABLE recordings")
    c.commit()
    c.close()
    out2 = tmp_path / "out2"
    out2.mkdir()
    code, said, _ = _cli(monkeypatch, capsys, old, cfg_path, "--bundle", str(out2))
    assert code == 1 and said.startswith("stats reads only and this database is older than this code") and not list(out2.iterdir())
