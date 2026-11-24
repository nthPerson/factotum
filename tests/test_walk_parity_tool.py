"""tools/walk_parity.py (the assistant, stage 1, Task 6): the hand-run tool that serves the old build and the new one on two
backup-API copies of a database and compares them. It is never imported here: every test runs it as a subprocess, and none
of them starts a server. They pin what it refuses, and that a refusal leaves nothing behind: no process on its ports and no
folder made beyond what the refusal needed."""
import os
import socket
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
TOOL = ROOT / "tools" / "walk_parity.py"


def run(*args, timeout=60) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(TOOL), *map(str, args)], capture_output=True, text=True, timeout=timeout, cwd=str(ROOT))


def listening(port: int) -> bool:
    s = socket.socket()
    s.settimeout(0.5)
    try:
        s.connect(("127.0.0.1", port))
        return True
    except OSError:
        return False
    finally:
        s.close()


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def old_db(path: Path, version: int = 2, tasks: bool = True) -> Path:
    c = sqlite3.connect(str(path))
    if tasks:
        c.execute("CREATE TABLE tasks (id INTEGER PRIMARY KEY, name TEXT)")
    c.execute(f"PRAGMA user_version = {version}")
    c.commit()
    c.close()
    return path


@pytest.fixture
def ports():
    """Two ports nothing listens on, and a check afterwards that the tool left nothing listening there."""
    a, b = free_port(), free_port()
    while b == a:
        b = free_port()
    yield a, b
    assert not listening(a) and not listening(b)


def test_the_tool_refuses_the_live_port_an_out_inside_the_repository_and_a_missing_db(tmp_path):
    before = {p: listening(p) for p in (8752, 8753)}
    db = old_db(tmp_path / "src.db")
    r = run("--copy-of", db, "--port-new", 8750, "--out", tmp_path / "o1")
    assert r.returncode == 2 and "never port 8750" in r.stderr
    r = run("--copy-of", db, "--port-old", 8750, "--out", tmp_path / "o2")
    assert r.returncode == 2 and "never port 8750" in r.stderr
    inside = ROOT / "walk-parity-out-test"
    r = run("--copy-of", db, "--out", inside)
    assert r.returncode == 2 and "inside" in r.stderr and not inside.exists()
    r = run("--copy-of", "/nope/not-there.db", "--out", tmp_path / "o3")
    assert r.returncode == 2 and "does not exist" in r.stderr
    for d in ("o1", "o2", "o3"):
        assert not (tmp_path / d).exists()
    assert {p: listening(p) for p in (8752, 8753)} == before        # nothing was started


def test_the_tool_says_what_it_does_in_its_help():
    r = run("--help")
    assert r.returncode == 0
    for word in ("--copy-of", "--old", "--new", "free"):
        assert word in r.stdout


def test_the_same_port_twice_is_refused(tmp_path, ports):
    a, _ = ports
    r = run("--copy-of", old_db(tmp_path / "src.db"), "--port-old", a, "--port-new", a, "--out", tmp_path / "out")
    assert r.returncode == 2 and "two different ports" in r.stderr
    assert not (tmp_path / "out").exists()


def test_a_port_in_use_is_refused_before_anything_is_copied_or_started(tmp_path, ports):
    a, b = ports
    s = socket.socket()
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(("127.0.0.1", 0))
    s.listen(1)
    busy = s.getsockname()[1]
    db = old_db(tmp_path / "src.db")
    try:
        for args in (("--port-old", busy, "--port-new", b), ("--port-old", a, "--port-new", busy)):
            r = run("--copy-of", db, *args, "--out", tmp_path / "out")
            assert r.returncode == 2 and f"port {busy} is in use" in r.stderr
            assert not (tmp_path / "out").exists()
    finally:
        s.close()


def test_an_out_inside_any_working_tree_of_the_repository_is_refused(tmp_path, ports):
    a, b = ports
    db = old_db(tmp_path / "src.db")
    common = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--path-format=absolute", "--git-common-dir"],
                            capture_output=True, text=True, timeout=10).stdout.strip()
    main = Path(common).resolve().parent
    for out in (ROOT / "tools" / "deep" / "x", main / "walk-parity-out-test", ROOT):
        existed = out.exists()
        r = run("--copy-of", db, "--port-old", a, "--port-new", b, "--out", out)
        assert r.returncode == 2 and "inside" in r.stderr, out
        assert out.exists() == existed
    # a folder whose ancestor holds a .git entry is a working tree too, whatever git says
    fake = tmp_path / "other"
    (fake / ".git").mkdir(parents=True)
    r = run("--copy-of", db, "--port-old", a, "--port-new", b, "--out", fake / "o")
    assert r.returncode == 2 and "inside" in r.stderr and not (fake / "o").exists()


def test_a_copy_of_that_is_not_a_database_to_compare_is_exit_2_and_makes_nothing(tmp_path, ports):
    a, b = ports
    text = tmp_path / "notes.txt"
    text.write_text("not a database at all, just some words\n" * 20)
    cases = [(text, "not an SQLite database"), (old_db(tmp_path / "bare.db", tasks=False), "not a Factotum database"),
             (old_db(tmp_path / "v3.db", version=3), "user_version 3"), (tmp_path, "not a file")]
    for i, (src, said) in enumerate(cases):
        out = tmp_path / f"out{i}"
        r = run("--copy-of", src, "--port-old", a, "--port-new", b, "--out", out)
        assert r.returncode == 2 and said in r.stderr, (src, r.stderr)
        assert not out.exists()


def test_an_out_that_already_holds_files_is_refused(tmp_path, ports):
    a, b = ports
    out = tmp_path / "out"
    out.mkdir()
    (out / "keep.txt").write_text("x")
    r = run("--copy-of", old_db(tmp_path / "src.db"), "--port-old", a, "--port-new", b, "--out", out)
    assert r.returncode == 2 and "not empty" in r.stderr
    assert sorted(p.name for p in out.iterdir()) == ["keep.txt"]


def test_a_prepared_new_tree_inside_a_working_tree_is_refused(tmp_path, ports):
    a, b = ports
    r = run("--copy-of", old_db(tmp_path / "src.db"), "--port-old", a, "--port-new", b, "--out", tmp_path / "out", "--new-tree", ROOT)
    assert r.returncode == 2 and "--new-tree" in r.stderr
    assert not (tmp_path / "out").exists()


def test_what_keeps_the_servers_free_is_in_the_tool_as_written():
    """Read as text (the tool is never imported): the server command carries --no-scheduler and checks it, the servers' PATH is
    /usr/bin:/bin, their environment is built rather than inherited, and nothing on the allowlist applies, adds, chats or runs
    a command."""
    src = TOOL.read_text()
    assert '"--port", str(port), "--no-scheduler"]' in src and 'if "--no-scheduler" not in cmd' in src
    assert 'SERVER_PATH = "/usr/bin:/bin"' in src and '"PATH": SERVER_PATH' in src
    assert "os.environ" not in src.split("def server_env", 1)[1].split("\ndef ", 1)[0]
    allow = src.split("ALLOW = (", 1)[1].split("\nMOVES_SENT", 1)[0]
    for forbidden in ("apply", "/api/add", "chat", "commands", "batches", "aloud", "suggestions", "finish", "carry", "ops"):
        assert forbidden not in allow, forbidden


def test_an_error_before_the_comparison_begins_is_exit_2_not_the_1_that_reads_as_different(tmp_path, ports):
    """An --out that passes every check but cannot be made (here: below a plain file) fails after the refusals and before the
    comparison's own try: it is 2 (could not run), never 1 (DIFFERENT), and no server was started."""
    a, b = ports
    blocker = tmp_path / "a-file"
    blocker.write_text("x")
    r = run("--copy-of", old_db(tmp_path / "src.db"), "--port-old", a, "--port-new", b, "--out", blocker / "out")
    assert r.returncode == 2, (r.returncode, r.stderr[-500:])
    assert "could not run" in r.stderr and "COULD NOT RUN; exit 2" in r.stdout
    assert "Traceback" not in r.stderr


def test_with_no_out_a_temporary_folder_inside_a_working_tree_is_refused(tmp_path, ports):
    """The default --out is a new temporary folder; it is checked against working trees as a given --out is (a TMPDIR inside
    one would put the owner's data there), before anything is made."""
    a, b = ports
    fake = tmp_path / "repo"
    (fake / ".git").mkdir(parents=True)
    tmp = fake / "tmp"
    tmp.mkdir()
    env = {**os.environ, "TMPDIR": str(tmp)}
    r = subprocess.run([sys.executable, str(TOOL), "--copy-of", str(old_db(tmp_path / "src.db")), "--port-old", str(a), "--port-new", str(b)],
                       capture_output=True, text=True, timeout=60, cwd=str(ROOT), env=env)
    assert r.returncode == 2 and "TMPDIR" in r.stderr and "inside a git working tree" in r.stderr, r.stderr
    assert list(tmp.iterdir()) == []


def test_every_request_goes_through_an_opener_with_no_proxy():
    """Read as text (carried item 18): the one opener is built with an empty ProxyHandler, so a caller's http_proxy is never
    used, not even for 127.0.0.1, and no request bypasses it through urllib's module-level urlopen (which honours the proxy
    variables)."""
    src = TOOL.read_text()
    assert "OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())" in src
    assert src.count("build_opener(") == 1
    assert "urlopen(" not in src and "install_opener(" not in src
    assert src.count("OPENER.open(") >= 2
