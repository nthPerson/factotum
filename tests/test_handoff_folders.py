"""Hand-off approval, Task 2: the folders a hand-off may run in are the Settings value `handoff.folders` (each entry names its
machine and an absolute path there), cleaned by `handoff_machines.folder_entry`; a machine's own `folders` in the file are
no longer read; `handoff.machines_off` switches a machine off. The machine names, paths and repositories below are made
up for these tests and are no one's."""
import ast
import re
from pathlib import Path

import pytest

from factotum import config as C, handoff_machines as H

from test_handoff_machines import COPY, LOCAL, SSH, Recorder, cfg_of, folder

WRAPPER_SRC = (Path(__file__).resolve().parent.parent / "tools" / "factotum-handoff").read_text()


def wrapper_const(name):
    for node in ast.parse(WRAPPER_SRC).body:
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name) and node.targets[0].id == name:
            return ast.literal_eval(node.value)
    raise KeyError(name)


def test_folder_entry_keeps_exactly_the_listed_fields():
    cfg = cfg_of(SSH, LOCAL)
    raw = folder("boxa", path="/srv/test/app", allow=["Bash(npm test)", "Bash(make *)"], model="sonnet", projects=["Side project"],
                 look_first=["docs/notes.md"], only_here=True, where="branch", may="edits", budget_usd=2.5, hours=1.25,
                 secret="drop me", prompt="drop me too", folders=[1])
    e = H.folder_entry(raw, cfg)
    assert tuple(e) == H.FOLDER_FIELDS
    assert set(H.FOLDER_FIELDS) == {"machine", "key", "path", "repo", "default_branch", "projects", "only_here", "where", "may",
                                    "budget_usd", "hours", "look_first", "allow", "model"}
    assert e == {"machine": "boxa", "key": "app", "path": "/srv/test/app", "repo": "example-org/app", "default_branch": "main",
                 "projects": ["Side project"], "only_here": True, "where": "branch", "may": "edits", "budget_usd": 2.5, "hours": 1.25,
                 "look_first": ["docs/notes.md"], "allow": ["Bash(npm test)", "Bash(make *)"], "model": "sonnet"}
    assert H.folder_entry(dict(raw, machine="BOXA"), cfg)["machine"] == "boxa"      # the machine's own name
    d = H.folder_entry(folder("here"), cfg)
    assert (d["where"], d["may"], d["budget_usd"], d["hours"], d["allow"], d["model"], d["only_here"]) == ("worktree", "act", 5.0, 4.0, [], None, False)
    assert H.folder_entry(dict(folder("here"), budget_usd=None), cfg)["budget_usd"] is None


@pytest.mark.parametrize("change, why", [
    ({"path": "relative/app"}, "folder_path"),
    ({"path": "~/src/app"}, "folder_path"),
    ({"path": "/" + "x" * 1024}, "folder_path"),
    ({"path": "/" + "é" * 512}, "folder_path"),
    ({"path": "/srv/a\nb"}, "folder_path"),
    ({"path": "/srv/a\x1bb"}, "folder_path"),
    ({"path": "/srv/a b"}, "folder_path"),
    ({"path": 7}, "folder_path"),
    ({"machine": "nowhere"}, "folder_machine"),
    ({"machine": None}, "folder_machine"),
    ({"key": "Bad Key"}, "folder_key"),
    ({"repo": "has space"}, "folder_repo"),
    ({"default_branch": "-x"}, "folder_branch"),
    ({"default_branch": "a..b"}, "folder_branch"),
    ({"default_branch": None}, "folder_branch"),
    ({"where": "everywhere"}, "folder_where"),
    ({"may": "root"}, "folder_may"),
    ({"budget_usd": 0}, "folder_budget"),
    ({"budget_usd": 0.001}, "folder_budget"),
    ({"budget_usd": 1.005}, "folder_budget"),
    ({"budget_usd": "5"}, "folder_budget"),
    ({"hours": 0}, "folder_hours"),
    ({"hours": 100}, "folder_hours"),
    ({"look_first": ["../x"]}, "folder_look"),
    ({"projects": "Side"}, "folder_projects"),
    ({"only_here": "yes"}, "folder_only_here"),
    ({"allow": ["x" * 201]}, "folder_allow"),
    ({"allow": ["Bash(ls)"] * 33}, "folder_allow"),
    ({"allow": ["--dangerous"]}, "folder_allow"),
    ({"allow": ["a\nb"]}, "folder_allow"),
    ({"allow": "Bash(ls)"}, "folder_allow"),
    ({"allow": ["\ud800"]}, "folder_allow"),
    ({"model": "two words"}, "folder_model"),
    ({"model": "-x"}, "folder_model"),
    ({"model": "x" * 65}, "folder_model"),
    ({"model": 3}, "folder_model"),
])
def test_folder_entry_refuses(change, why):
    cfg = cfg_of(SSH, LOCAL)
    raw = dict(folder("boxa"), **change)
    assert H.folder_entry(raw, cfg) is None
    assert H.folders_problem(cfg, [raw]) == why
    assert H.WORDS[why] and "{" not in H.WORDS[why]


def test_the_limits_are_the_wrappers():
    cfg = cfg_of(SSH)
    assert H.MODEL_RE == wrapper_const("MODEL_RE") and H.FOLDER_PATH_MAX == wrapper_const("PATH_MAX") == 1024
    assert H.ALLOW_MAX <= wrapper_const("ALLOW_MAX") and H.ALLOW_ITEM_MAX == 200
    for model in ("sonnet", "claude-opus-4-1", "claude-sonnet-4-5[1m]", "x" * 64):
        assert re.fullmatch(wrapper_const("MODEL_RE"), model) and H.folder_entry(folder("boxa", model=model), cfg)["model"] == model
    assert H.folder_entry(folder("boxa", path="/" + "x" * 1023), cfg) is not None                # exactly 1,024 bytes
    assert H.folder_entry(folder("boxa", allow=["Bash(ls)"] * 32), cfg) is not None
    assert H.folder_entry(folder("boxa", allow=["y" * 200]), cfg) is not None


def test_folders_problem_refuses_a_key_twice_on_one_machine_and_what_is_not_a_list():
    cfg = cfg_of(SSH, LOCAL)
    assert H.folders_problem(cfg, [folder("boxa"), folder("here")]) is None          # one key on two machines
    assert H.folders_problem(cfg, [folder("boxa"), folder("BOXA", path="/srv/other")]) == "folder_twice"
    assert H.folders_problem(cfg, []) is None
    for bad in ({"machine": "boxa"}, "x", None, 3):
        assert H.folders_problem(cfg, bad) == "folders_list"
    assert H.folders_problem(cfg, ["not a dict"]) == "folder_bad"
    assert H.folders_problem(cfg, [folder("boxa", key=f"k{i}") for i in range(H.FOLDERS_MAX + 1)]) == "folders_many"
    assert H.machines_off_problem(cfg, ["boxa", "HERE"]) is None and H.machines_off_problem(cfg, []) is None
    assert H.machines_off_problem(cfg, ["nowhere"]) == "off_unknown"
    for bad in ("boxa", [1], None, {"boxa": True}):
        assert H.machines_off_problem(cfg, bad) == "off_list"


def test_machines_read_folders_from_settings_only():
    old = dict(SSH, folders=[{"key": "old", "repo": "example-org/old"}])
    m = H.machines(cfg_of(old, folders=[]))[0]
    assert m["folders"] == [] and m["file_folders"] is True
    m = H.machines(cfg_of(old, folders=[folder("boxa")]))[0]
    assert [f["key"] for f in m["folders"]] == ["app"] and m["file_folders"] is True
    assert H.machines(cfg_of(dict(SSH, folders=[]), folders=[]))[0]["file_folders"] is False
    assert H.WORDS["file_folders"] == "Folders in the file are no longer read. Add them in Settings."


def test_new_key_gives_app_then_app_2():
    cfg = cfg_of(SSH, LOCAL, folders=[])
    assert H.new_key(cfg, "boxa", "example-org/app") == "app"
    cfg = cfg_of(SSH, LOCAL, folders=[folder("boxa")])
    assert H.new_key(cfg, "boxa", "another-org/app.git") == "app-2"
    assert H.new_key(cfg, "here", "example-org/app") == "app"                       # unique on its machine only
    cfg = cfg_of(SSH, folders=[folder("boxa"), folder("boxa", "app-2", path="/srv/two")])
    assert H.new_key(cfg, "BOXA", "example-org/App") == "app-3"
    assert H.new_key(cfg, "boxa", "Some Org/My Great_Repo!") == "my-great_repo"
    assert H.new_key(cfg, "boxa", "") == "folder" and H.new_key(cfg, "boxa", None) == "folder" and H.new_key(cfg, "boxa", "///") == "folder"
    long = H.new_key(cfg_of(SSH, folders=[folder("boxa", "a" * 32)]), "boxa", "a" * 50)
    assert long == "a" * 30 + "-2" and re.fullmatch(H.PATTERNS["folder"], long)
    for repo in ("example-org/app", "-x", "UPPER", "ü-ber", "a" * 50):
        assert re.fullmatch(H.PATTERNS["folder"], H.new_key(cfg, "boxa", repo)), repo


def test_repo_of_reads_owner_and_name():
    for url, want in (("https://github.com/example-org/app.git", "example-org/app"), ("git@github.com:example-org/app.git", "example-org/app"),
                      ("ssh://git@host.invalid:2222/example-org/app", "example-org/app"), ("https://host.invalid/a/b/c/app/", "c/app"),
                      ("/srv/git/app.git", "app"), ("file:///srv/git/app.git", "app"), ("app", "app"), ("", None), (None, None),
                      ("https://host.invalid/", None), ("https://h.invalid/o/has space", None)):
        assert H.repo_of(url) == want, url


def test_folder_for_folder_on_and_may_run_on_read_the_settings_value():
    from conftest import FIXTURE
    fx = C.load(FIXTURE)
    fx["handoff"] = {**fx["handoff"], "enabled": True}
    names = [m["name"] for m in H.machines(fx)]
    local, ssh = names
    own = C.get(fx, "handoff.folders")
    assert H.folder_for(fx, "Side project") == [own[0]["key"]]                      # the file default (the fixture's folders)
    mine = [{"machine": local, "key": "mine", "path": "/home/you/src/mine", "repo": "example-org/mine", "default_branch": "main",
             "projects": ["Side project"]}]
    e = C.effective(fx, {"handoff.folders": mine})                                   # a Settings value replaces the file's
    assert H.folder_for(e, "Side project") == ["mine"] and [f["key"] for f in H.folders(e)] == ["mine"]
    assert H.folder_on(e, local, "example-org/mine") == "mine" and H.folder_on(e, local, own[0]["repo"]) is None
    assert H.may_run_on(e, local, "mine") == [local] and H.may_run_on(e, ssh, "mine") == []
    both = mine + [dict(mine[0], machine=ssh, path="/home/you/src/elsewhere")]
    e = C.effective(fx, {"handoff.folders": both})
    assert H.may_run_on(e, local, "mine") == [local, ssh]


def test_an_off_machine_offers_nothing_and_takes_only_status_and_stop(monkeypatch):
    rec = Recorder({"status": {"state": "unknown"}, "stop": {"stopping": False}})
    monkeypatch.setattr(H, "RUN", rec)
    fs = [folder("boxa", projects=["Side project"]), folder("here", projects=["Side project"])]
    cfg = cfg_of(SSH, LOCAL, COPY, folders=fs, machines_off=["Boxa"])
    ms = {m["name"]: m for m in H.machines(cfg)}
    assert ms["boxa"]["off"] is True and ms["here"]["off"] is False and ms["paper"]["off"] is False
    assert [f["key"] for f in ms["boxa"]["folders"]] == ["app"]                     # still listed for Settings
    assert [(f["machine"], f["key"]) for f in H.folders(cfg)] == [("here", "app")]
    assert H.folder_for(cfg, "Side project") == ["app"] and H.may_run_on(cfg, "here", "app") == ["here"]
    assert H.may_run_on(cfg, "boxa", "app") == []
    for verb, args, stdin in (("describe", [], None), ("check", [], {"path": "/x"}), ("request", ["7"], {"hid": 7}),
                              ("approve", ["7"], {"id": "x"})):
        with pytest.raises(H.MachineError) as e:
            H.call(cfg, "boxa", verb, args, stdin=stdin)
        assert e.value.why == "machine_off", verb
    assert rec.calls == []
    assert H.call(cfg, "boxa", "status", ["7"]) == {"state": "unknown"}
    assert H.call(cfg, "boxa", "stop", ["7"]) == {"stopping": False}
    assert [a[-2] for a, _ in rec.calls] == ["status", "stop"]
    r = H.ready(cfg, "boxa", fresh=True)
    assert r["ok"] is False and r["why"] == "boxa is switched off in Settings." and len(rec.calls) == 2
    assert H.machines(cfg_of(SSH, machines_off="boxa"))[0]["off"] is False           # not a list: nothing is off
