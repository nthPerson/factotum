"""The assistant, stage 2A, Task 4: the one re-recording of the golden file (tests/golden/review_walk.json).

The golden file holds every answer of Review's fixed script (the page's routes, the review tools as the connector, the skill
and Review aloud's assistant, typed Review aloud turns) with the tables each step left. Task 4 renamed the aloud mode's tools
and added columns to the session row, and the script records both: the assistant's two `review_decide` calls and the row a
Review aloud start returns. So the file was recorded again, once, on the commit that made those changes, and this test is
the proof that nothing else moved: the new recording differs from bb3ab54's (the deployed release's, itself 00c6c5a's) by
exactly the two renamed calls and the start row's new columns at their defaults, and by nothing else, step by step and path
by path (`golden_diff`).

`record_golden` records only when `factotum/` is HEAD's tree file for file (`review_parity.at_head`), and the header names
that tree (`GOLDEN_TREE`); the test below proves the refusal in a clone, whatever the index holds."""
import json
import shutil
import subprocess

import pytest

import golden_diff as G
import review_parity as R

OLD = "bb3ab54"
NEW_COLUMNS = {                                 # aloud_sessions' stage-2 columns, each at its default in a Review-only start
    "mode": "review", "assist_ok": 0, "walk_id": None, "list_walk_id": None, "list_prev_walk_id": None, "pending_walk_id": None,
    "focus_heard": None, "focus_how": None, "misses": 0, "thread_id": None, "last_act_json": None, "card_said_json": None,
    "page_token_hash": None, "walks_open": 0, "claude_focus": None, "claude_viewed": None}
RENAMED = ("assistant review_decide", "assistant focus_decide")       # the call of the assistant's two decisions, old and new
START = "aloud start"                                                  # the step whose answer is the session row a start returns


def _git(*args, cwd=R.HERE.parent) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)


def _old_text() -> str:
    if shutil.which("git") is None:
        pytest.skip("no git")
    r = _git("show", f"{OLD}:tests/golden/review_walk.json")
    if r.returncode != 0:
        pytest.skip(f"{OLD} is not in this repository")
    return r.stdout


def allowed(n, call, path, old, new) -> bool:
    """Exactly what the re-recording may change: the renamed call at the assistant's two decisions; at the start step, each new
    column of the returned row, absent before and at its default now (of its type: 0 is not False, None is not 0)."""
    if path == "call":
        return (call, old, new) == (RENAMED[0], RENAMED[0], RENAMED[1])
    if call == START and path.startswith("answer.row."):
        col = path[len("answer.row."):]
        return col in NEW_COLUMNS and old == G.MISSING and new == NEW_COLUMNS[col] and type(new) is type(NEW_COLUMNS[col])
    return False


def test_the_rerecorded_golden_differs_from_bb3ab54s_only_by_the_renames_and_the_new_columns():
    old_text = _old_text()
    new_text = R.GOLDEN.read_text(encoding="utf-8")
    old_head, new_head = json.loads(old_text.split("\n", 1)[0]), json.loads(new_text.split("\n", 1)[0])
    assert old_head == {"recorded_at": "00c6c5a", "steps": old_head["steps"]}
    assert new_head == {"recorded_at": R.GOLDEN_TREE, "steps": old_head["steps"]}
    old, new = G.lines_of(old_text), G.lines_of(new_text)
    assert len(old) == len(new) == old_head["steps"]
    d = G.diff(old, new)
    assert G.outside(d, allowed) == []
    assert len(d) == 2 + len(NEW_COLUMNS)
    calls = [x for x in d if x[2] == "call"]
    assert len(calls) == 2 and len({x[0] for x in calls}) == 2                   # two steps, each its call once
    starts = [x for x in d if x[1] == START]
    assert sorted(x[2] for x in starts) == sorted(f"answer.row.{c}" for c in NEW_COLUMNS) and len({x[0] for x in starts}) == 1
    assert [s["call"] for s in new if s["call"].startswith("assistant ")] == [RENAMED[1]] * 2


def test_the_rule_takes_nothing_else():
    """The rule is exact: a rename anywhere else, another value, another column or another step is outside it."""
    assert allowed(9, RENAMED[0], "call", *RENAMED)
    assert not allowed(9, "connector review_decide", "call", "connector review_decide", "connector focus_decide")
    assert not allowed(9, RENAMED[0], "call", RENAMED[0], "assistant review_more")
    assert not allowed(9, RENAMED[0], "answer.status", "staged", "asking")
    assert allowed(5, START, "answer.row.mode", G.MISSING, "review")
    assert not allowed(5, START, "answer.row.mode", G.MISSING, "assist")
    assert not allowed(5, START, "answer.row.assist_ok", G.MISSING, False)
    assert not allowed(5, START, "answer.row.misses", G.MISSING, None)
    assert not allowed(5, START, "answer.row.pass_id", 3, 4)
    assert not allowed(5, START, "answer.row.claude_nonce", G.MISSING, None)
    assert not allowed(5, START, "answer.row.mode", "review", "review ")
    assert not allowed(5, "aloud said", "answer.row.mode", G.MISSING, "review")
    assert not allowed(5, START, "tables.aloud_sessions[0].mode", G.MISSING, "review")


def test_golden_tree_is_a_tree_of_this_repository():
    if shutil.which("git") is None:
        pytest.skip("no git")
    r = _git("cat-file", "-t", R.GOLDEN_TREE)
    assert r.returncode == 0 and r.stdout.strip() == "tree", R.GOLDEN_TREE
    assert R.BASE == "00c6c5a"                                                   # the frozen pass's commit, unchanged


def test_a_golden_recording_is_made_only_on_heads_factotum(tmp_path, cfg, monkeypatch):
    """In a clone of this checkout: `factotum/` as HEAD has it passes `at_head`, which answers HEAD's tree id; one file
    changed, one extra file untracked, one extra file only in the index and one missing file each fail it, and
    `record_golden` then refuses before anything runs or is written; bytecode beside the files does not count."""
    if shutil.which("git") is None:
        pytest.skip("no git")
    clone = tmp_path / "clone"
    assert _git("clone", "--shared", "--quiet", str(R.HERE.parent), str(clone), cwd=tmp_path).returncode == 0
    tree = _git("rev-parse", "HEAD:factotum", cwd=clone).stdout.strip()
    pkg = clone / "factotum"
    golden = R.GOLDEN.read_bytes()

    def at_head():
        assert _git("reset", "--quiet", "--hard", "HEAD", cwd=clone).returncode == 0
        assert _git("clean", "--quiet", "-f", "-d", "--", "factotum", cwd=clone).returncode == 0

    def refused():
        with pytest.raises(RuntimeError, match="recorded only on a committed factotum/"):
            R.record_golden(tmp_path, cfg, monkeypatch, root=clone)

    at_head()
    assert R.at_head(clone) == tree and len(tree) == 40

    init = pkg / "__init__.py"                                                  # one file changed
    init.write_text(init.read_text() + "# a change\n")
    assert R.at_head(clone) is None
    refused()

    at_head()                                                                   # one extra file, untracked
    (pkg / "stray.py").write_text("")
    assert R.at_head(clone) is None
    refused()

    at_head()                                                                   # one extra file, in the index only
    (pkg / "staged.py").write_text("X = 1\n")
    assert _git("add", "factotum/staged.py", cwd=clone).returncode == 0
    assert R.at_head(clone) is None
    refused()

    at_head()                                                                   # one file missing
    (pkg / "dates.py").unlink()
    assert R.at_head(clone) is None
    refused()

    at_head()                                                                   # a change left staged in the index, undone on disk: equal
    (pkg / "dates.py").write_text((pkg / "dates.py").read_text() + "\n")
    assert _git("add", "factotum/dates.py", cwd=clone).returncode == 0
    assert _git("restore", "--source=HEAD", "--worktree", "--", "factotum/dates.py", cwd=clone).returncode == 0
    assert _git("diff", "--cached", "--quiet", "--", "factotum", cwd=clone).returncode == 1      # the index still holds the change
    (pkg / "__pycache__").mkdir(exist_ok=True)
    (pkg / "__pycache__" / "dates.cpython-312.pyc").write_bytes(b"\0")         # ignored bytecode beside it
    assert R.at_head(clone) == tree
    assert R.GOLDEN.read_bytes() == golden and not list(tmp_path.glob("record-*"))
