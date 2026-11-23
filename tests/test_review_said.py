"""Review aloud says exactly what it said at bb3ab54 (the assistant, stage 2A, Task 1).

`tests/review_said.py` drives one fixed script through Review aloud's routes (typed, tapped and spoken turns, a stand-in
Claude session through the real assistant and the aloud MCP server) and records every sentence said or shown, every
question, the flags of each turn, the message the stand-in was sent, what its turn said and what each step left in the tray
and in front. `tests/golden/review_said.json` is that recording made on bb3ab54; it is never edited and never recorded again
(FACTOTUM_RECORD_SAID=1 records it, and only on bb3ab54). A later task edits only `review_said.TOOL`."""
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

import review_said as RS
from review_said import MESSAGE_NEW, REQUIRED, SAID_BASE, TOOL, load_said, record_said, said_at_base, said_script, same_said


def test_review_mode_says_what_it_said_at_bb3ab54(tmp_path, cfg, monkeypatch):
    if os.environ.get("FACTOTUM_RECORD_SAID") == "1":
        with monkeypatch.context() as mp:
            record_said(tmp_path, cfg, mp)
    steps, _ = said_script(tmp_path, cfg, monkeypatch)
    want = load_said()
    assert want["recorded_at"] == SAID_BASE and len(steps) == want["steps"] == len(want["lines"])
    assert same_said(steps, want["lines"]) == []


def test_the_said_script_covers_every_kind_of_turn(tmp_path, cfg, monkeypatch):
    assert REQUIRED <= said_script(tmp_path, cfg, monkeypatch)[1]


def _git(*args, cwd) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)


def test_a_said_recording_is_made_only_on_its_base(tmp_path, cfg, monkeypatch):
    """In a clone of this checkout (git stash is never used), at whatever HEAD this checkout has: `factotum/` made equal to
    bb3ab54's passes the check, also with HEAD and the index left at the later commit; one file changed, one extra file
    tracked at HEAD, one extra untracked file and one missing file each fail it, and the recording is then refused naming
    bb3ab54, with FACTOTUM_RECORD_SAID set or not, before anything runs or is written; at the base it is refused without
    FACTOTUM_RECORD_SAID=1."""
    if shutil.which("git") is None or _git("cat-file", "-e", f"{SAID_BASE}^{{commit}}", cwd=RS.ROOT).returncode != 0:
        pytest.skip(f"git or {SAID_BASE} is not available here")
    clone = tmp_path / "clone"
    assert _git("clone", "--shared", "--quiet", str(RS.ROOT), str(clone), cwd=tmp_path).returncode == 0
    later = _git("rev-parse", "HEAD", cwd=clone).stdout.strip()
    monkeypatch.setattr(RS, "ROOT", clone)
    golden = RS.GOLDEN_SAID.read_bytes()
    pkg = clone / "factotum"

    def at_base():                                                     # the whole tree checked out at the base: factotum/ is its tree
        assert _git("checkout", "--quiet", "--force", "--detach", SAID_BASE, cwd=clone).returncode == 0
        assert _git("clean", "--quiet", "-f", "-d", "--", "factotum", cwd=clone).returncode == 0

    def refused():
        for env in ("1", None):
            if env:
                monkeypatch.setenv("FACTOTUM_RECORD_SAID", env)
            else:
                monkeypatch.delenv("FACTOTUM_RECORD_SAID", raising=False)
            with pytest.raises(RuntimeError, match=f"recorded only on {SAID_BASE}"):
                record_said(tmp_path, cfg, monkeypatch)

    at_base()
    assert said_at_base(clone)
    monkeypatch.delenv("FACTOTUM_RECORD_SAID", raising=False)
    with pytest.raises(RuntimeError, match="FACTOTUM_RECORD_SAID=1"):
        record_said(tmp_path, cfg, monkeypatch)

    # the base's files on disk while HEAD and the index stay at the later commit (what `git checkout <base> -- factotum`
    # leaves): equal once the files the base lacks are gone, whatever `git status` says of the index
    assert _git("checkout", "--quiet", "--force", "--detach", later, cwd=clone).returncode == 0
    assert _git("checkout", "--quiet", SAID_BASE, "--", "factotum", cwd=clone).returncode == 0
    base_files = set(_git("ls-tree", "-r", "--name-only", SAID_BASE, "--", "factotum", cwd=clone).stdout.split())
    for p in sorted(pkg.rglob("*")):
        rel = p.relative_to(clone).as_posix()
        if p.is_file() and "__pycache__" not in rel and rel not in base_files:
            p.unlink()
    assert said_at_base(clone)

    at_base()                                                          # one file changed
    init = pkg / "__init__.py"
    init.write_text(init.read_text() + "# a change\n")
    assert not said_at_base(clone)
    refused()

    at_base()                                                          # one extra file, tracked at HEAD
    (pkg / "extra_tracked.py").write_text("X = 1\n")
    assert _git("add", "factotum/extra_tracked.py", cwd=clone).returncode == 0
    assert _git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "--quiet", "-m", "extra", cwd=clone).returncode == 0
    assert not said_at_base(clone)
    refused()

    at_base()                                                          # one extra file, untracked
    (pkg / "stray.py").write_text("")
    assert not said_at_base(clone)
    refused()

    at_base()                                                          # one file missing
    (pkg / "dates.py").unlink()
    assert not said_at_base(clone)
    refused()

    at_base()                                                          # and back to the base: equal again, bytecode (ignored) beside it
    (pkg / "__pycache__").mkdir(exist_ok=True)
    (pkg / "__pycache__" / "dates.cpython-312.pyc").write_bytes(b"\0")
    assert said_at_base(clone)
    assert RS.GOLDEN_SAID.read_bytes() == golden and not list(tmp_path.glob("said-record-*"))


def _step(message, **kw) -> dict:
    return dict({"n": 1, "call": "say typed 'what is this'", "status": 200, "turn": {"how": "claude", "what": None}, "said": [], "parts": [],
                 "question": None, "flags": {"reread": False, "pause": False, "stop": False, "applied": False}, "message": message,
                 "claude": {"sentences": ["Fine."], "question": None, "done": True, "passed": False, "tools": [], "card": []},
                 "front": "t:1", "tray": []}, **kw)


def test_a_message_may_gain_only_the_stage_2_keys():
    m = {"said": "what is this", "by": "typed", "state": "item", "item": {"ref": "t:1"}, "since": [], "taps": 0}
    want = [_step(m)]
    assert same_said([_step(dict(m))], want) == []
    for k in sorted(MESSAGE_NEW):
        assert same_said([_step(dict(m, **{k: "review"}))], want) == [], k
    assert len(same_said([_step(dict(m, x=1))], want)) == 1
    assert len(same_said([_step(dict(m, item={"ref": "t:2"}))], want)) == 1
    assert len(same_said([_step(dict(m, since=None))], want)) == 1
    assert len(same_said([_step({k: v for k, v in m.items() if k != "since"})], want)) == 1
    assert len(same_said([_step(None)], want)) == 1 and len(same_said([_step(m)], [_step(None)])) == 1
    assert len(same_said([_step(m, said=["Kept."])], want)) == 1           # everything else exactly
    assert len(same_said([_step(m, extra=1)], want)) == 1
    assert len(same_said([], want)) == 1 and len(same_said(want + want, want)) == 1


def test_no_tool_is_named_outside_TOOL():
    """Every scripted tool step names its tool through TOOL, the one table a later task edits when the tools are renamed:
    no tool's literal name stands anywhere else in the harness's four files; and the stand-in calls every one of TOOL's six."""
    from factotum import mcp_server as M, review_mcp
    names = set(TOOL.values()) | set(M.ASSISTANT_TOOLS) | set(review_mcp.TOOL_FNS)
    src = Path(RS.__file__).read_text(encoding="utf-8")
    head = re.search(r"^TOOL = \{.*?\}", src, re.S | re.M)
    assert head and head.group(0).count(":") == len(TOOL)
    here = Path(__file__).parent
    others = [here / n for n in ("test_review_said.py", "golden_diff.py", "test_golden_diff.py")]
    for f, text in [(RS.__file__, src[:head.start()] + src[head.end():])] + [(str(o), o.read_text(encoding="utf-8")) for o in others]:
        found = sorted(n for n in names if re.search(rf"\b{re.escape(n)}\b", text))
        assert found == [], (f, found)
    called = {t[0] for s in load_said()["lines"] for t in ((s.get("claude") or {}).get("tools") or [])}
    assert called == set(TOOL), called


BASE_KEYS = {                                                           # the three tables' keys at bb3ab54: all Review mode says of its own
    "turns": ("not_understood", "not_understood_plain", "did_you_say", "heard_no", "decide_no", "apply_no", "nothing_asked", "lapsed",
              "stopped", "no_review", "no_undo", "day_no", "moved", "unsure", "busy_claude", "took_back_claude", "end_staged", "end_nothing"),
    "session": ("paused", "sample", "finished"),
    "assistant": ("no_claude", "spent", "no_tools", "failed", "too_long", "not_applied", "nothing_staged", "let_go", "staged", "more_on_card",
                  "a_number", "took_back", "replaced_yours", "its", "reminder", "why_missing", "why_signed_out"),
}


def test_the_recording_holds_what_the_owner_hears():
    """The recording is not thin: every fixed sentence of Review aloud's own three tables, as bb3ab54 had them (a key a later
    stage adds is not Review mode's; one it removes fails here), is in it, each fixed piece between its blanks; every kind of
    turn is there, a tap's words shown and never said, and the stand-in was sent a message in many steps."""
    from factotum.aloud import assistant as A, clips, session as S, turns as T
    lines = load_said()["lines"]
    text = json.dumps(lines, ensure_ascii=False)
    hows = {(s["turn"] or {}).get("how") for s in lines}
    assert {"matched", "answered", "asked", "noise", "not_understood", "dropped", "claude"} <= hows
    for name, table in (("turns", T.SAID), ("session", S.SAID), ("assistant", A.SAID)):
        for k in BASE_KEYS[name]:
            v = table[k]
            for part in re.split(r"\{[^}]*\}", v):                       # each fixed piece between its blanks, sentence by sentence
                for x in clips.sentences(part):
                    assert x.strip(" ,") in text, (name, k, v, x)
    assert any(s["parts"] and all(p.endswith("~") for p in s["parts"]) for s in lines)        # shown after a tap, never said
    assert sum(1 for s in lines if s["message"]) >= 20


HEADS = {                                                               # what Review aloud reads first for each kind of item, at bb3ab54
    "last_call": "Last call: ", "thread_updated": "New mail on ", "mentioned": "Mentioned in Slack: Send", "planner": "Planner suggests a change",
    "ripple": "Ripple suggests a change", "freed": "Free now: ", "blocker_gone": "A task it waited on closed: ", "steps_done": "All steps done: ",
    "link_suggested": "Suggested link: ", "snooze_over": "Back from Later: ", "new": "New: ", "slipped": "Soft date slipped: ",
    "fading": "Fading: ", "back": "Back, mentioned again: ", "group": "Six new from yesterday's project meeting",
    "card_planner": "Planner suggests a task: ", "card_mail": "From your mail: ", "card_slack": "Mentioned in Slack: Max M wrote in",
    "card_ripple": "Ripple suggests a task: ",
}


def test_the_recording_reads_every_kind_of_item():
    """Every reason Review gives (lifecycle.REVIEW_ORDER but `linked_changed`, which only a ripple's batch sets) and every kind
    of card is read out in the recording, and one item's reading is longer than a clip."""
    from factotum import lifecycle
    spoken_ = [s for s in load_said()["lines"] if s["call"].startswith("speak ") and s["status"] == 200]
    firsts = [s["said"][0] for s in spoken_ if s["said"]]
    for kind, head in HEADS.items():
        assert any(x.startswith(head) for x in firsts), kind
    assert set(lifecycle.REVIEW_ORDER) - set(HEADS) == {"linked_changed"}
    assert any(len(" ".join(s["said"])) > 600 for s in spoken_)
