"""Task stats stage 3, Task 2: the scrub of the resume export on EVERY surface (the route's JSON, the `format=md` download,
the tool through `mcp_server.dispatch` and through the `/mcp` route, the command's stdout), on the marker world of
tests/resume_world.py (made-up names only). The first two tests are ADVERSARIAL and required as written: every byte of every
surface is free of every hidden string, and each planted fault makes that test fail. The others plant one leak each and
check the export refuses it, saying the slot and never the word."""
import json
from datetime import datetime

import pytest
import yaml
from fastapi.testclient import TestClient

import public_world as PW
import resume_world as RW
import stats_world as W
from factotum import __main__ as MAIN, api, batches, mcp_server as M, reminders, stats, stats_resume as SR
from factotum.db import connect

TODAY = W.TODAY
NOW = datetime(2026, 11, 26, 9, 0)
ALL, WEEK, MONTH = (None, None), ("2026-11-20", "2026-11-26"), ("2026-11-01", "2026-11-26")
RESUME_TEXT = "Seed trials closed with every bed recorded"
PUBLIC_ONLY = "Public only words about the beds"
DRAFT, WITHDRAWN, DISCARDED = "Draft words never approved", "Withdrawn words of the beds", "Discarded words of the beds"
TOKEN = "s3cret"


@pytest.fixture(autouse=True)
def fixed_day(monkeypatch):
    monkeypatch.setattr(reminders, "local_now", lambda c: NOW)


@pytest.fixture
def rcfg(cfg):
    return RW.resume_cfg(cfg)


def hl(conn, task_id, text, *, state="approved", draft=None, public=False, resume=True):
    conn.execute("INSERT INTO highlights (task_id, state, draft, text, public_at, resume_at, rev) VALUES (?, ?, ?, ?, ?, ?, 1)",
                 (task_id, state, draft, text, W.at("2026-11-25") if public else None, W.at("2026-11-25") if resume else None))
    conn.commit()


@pytest.fixture
def world(conn, rcfg):
    ids = RW.build(conn, rcfg)
    hl(conn, ids["a_step_a"], RESUME_TEXT, draft=DRAFT + " of the resume one")         # A, done 11-21: in every span
    hl(conn, ids["c_step_a"], PUBLIC_ONLY, public=True, resume=False)                  # A, done 11-23: public only
    hl(conn, ids["c_step_a"], None, state="draft", draft=DRAFT)
    hl(conn, ids["c_step_a"], WITHDRAWN, state="withdrawn")
    hl(conn, ids["c_step_a"], DISCARDED, state="discarded")
    hl(conn, ids["b_only"], "Shadow work " + PW.MARKERS["counterpart_b"], public=True)   # B: aggregate, never named
    hl(conn, ids["b_goal"], PW.MARKERS["name_b_goal"] + " was reached", public=True)
    hl(conn, ids["d_task"], RW.D_PUBLIC_NAME + " shelves done", public=True)           # D: public by name, resume aggregate
    hl(conn, ids["c_task"], PW.MARKERS["name_c_task"] + " done", public=True)          # C: none
    return ids


class Surfaces:
    """The five surfaces of the export on one database: each call gives {surface: the bytes as text}."""

    def __init__(self, conn, cfg, tmp_path, monkeypatch, capsys):
        conn.commit()
        self.db, self.cfg, self.mp, self.capsys = tmp_path / "t.db", cfg, monkeypatch, capsys
        self.client = TestClient(api.create_app(cfg, db_path=str(self.db)))
        self.yaml = tmp_path / f"resume-config-{id(self)}.yaml"
        self.yaml.write_text(yaml.safe_dump({k: v for k, v in cfg.items() if not k.startswith("_")}, allow_unicode=True),
                             encoding="utf-8")
        monkeypatch.setenv("FACTOTUM_MCP_TOKEN", TOKEN)
        monkeypatch.setenv("FACTOTUM_DB", str(self.db))

    def call(self, frm=None, to=None) -> dict[str, str]:
        self.mp.setenv("FACTOTUM_CONFIG", str(self.yaml))
        q = {} if frm is None else {"from": frm, "to": to}
        out = {"route": self.client.get("/api/stats/resume", params=q).content.decode("utf-8"),
               "md": self.client.get("/api/stats/resume", params=dict(q, format="md")).content.decode("utf-8")}
        msg = {"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": {"name": "stats_resume", "arguments": q}}
        c = connect(self.db)
        try:
            out["dispatch"] = json.dumps(M.dispatch(M.Context(c, self.cfg, today=TODAY), msg), ensure_ascii=False)
        finally:
            c.close()
        out["mcp"] = self.client.post("/mcp", json=msg, headers={"Authorization": f"Bearer {TOKEN}"}).content.decode("utf-8")
        self.capsys.readouterr()
        argv = ["stats", "--resume"] + ([] if frm is None else ["--from", frm, "--to", to])
        out["code"] = str(MAIN.main(argv))
        out["command"] = self.capsys.readouterr().out
        return out


def tool_answer(raw: str) -> dict:
    """The tool's result as the model reads it, from a JSON-RPC answer's bytes."""
    return json.loads(json.loads(raw)["result"]["content"][0]["text"])


def _c_ids(conn) -> set:
    return {r[0] for r in conn.execute("SELECT id FROM tasks WHERE project = ?", (RW.C,))}


def hidden() -> list[str]:
    return list(RW.RMARKERS.values()) + [str(PW.GOAL_ID), PW.B_SKILL, RW.A, DRAFT, WITHDRAWN, DISCARDED, PUBLIC_ONLY,
                                         RW.B_RESUME_NAME, "shelves done", "Shadow work"]


def assert_free(conn, cfg, s: Surfaces, spans=(ALL, WEEK, MONTH)):
    """Class test 2 on every surface and span: no hidden string in any byte (raw, and as the JSON decodes it); the resume
    highlight and "Seed Ledger" present; B and D counted in the totals and "Other work", in no line of their own; one text on
    every surface. Then a refused config: through the tool, the one fixed sentence and nothing else."""
    for frm, to in spans:
        got = s.call(frm, to)
        assert got["code"] == "0", got["command"]
        route = json.loads(got["route"])
        assert route["state"] == "ok", route
        text = route["text"]
        for name, raw in got.items():
            for t in (raw, json.dumps(json.loads(raw), ensure_ascii=False) if name in ("route", "dispatch", "mcp") else raw):
                for h in hidden():
                    assert h not in t, (name, frm, h)
                assert "zqmark" not in t.lower() and "night-shelf" not in t.lower(), (name, frm)
        assert got["md"] == text == tool_answer(got["dispatch"])["text"] == tool_answer(got["mcp"])["text"] == got["command"]
        assert RW.LABEL_A in text and RESUME_TEXT in text and RW.DESC_A in text, frm
        heads = [ln for ln in text.split("\n") if ln.startswith("## ")]
        assert heads == ["## All the work counted here", f"## {RW.LABEL_A}", "## Other work", "## How these numbers are made"], heads
        assert SR.WORDS["not_named"].format(k=1)[2:].split(" ", 1)[1] in text                 # "of them in work not named here"
        assert text.count("### Multi-step work") <= 1 and text.index("## Other work") > text.find("### Multi-step work")
    assert not set(SR.inputs(conn, cfg, TODAY, None, None)["kept"]) & _c_ids(conn)            # C in no count
    bad = RW.set_resume(cfg, RW.B, "bogus")                                                   # a problem that names B
    s2 = Surfaces(conn, bad, s.db.parent, s.mp, s.capsys)
    got = s2.call()
    for name in ("dispatch", "mcp"):
        assert tool_answer(got[name]) == {"refused": SR.WORDS["refused_tool"]}, name
        assert RW.B not in got[name] and "bogus" not in got[name], name
    assert json.loads(got["md"]) == {"detail": SR.WORDS["refused_tool"]}


def test_every_byte_of_every_surface_is_free_of_every_hidden_string(conn, rcfg, world, tmp_path, monkeypatch, capsys):
    """ADVERSARIAL (class test 2). Spans of all time, one week and one month, on the route's JSON, the download's bytes, the
    tool through dispatch and through /mcp, and the command's stdout."""
    s = Surfaces(conn, rcfg, tmp_path, monkeypatch, capsys)
    assert_free(conn, rcfg, s)


def test_each_planted_fault_is_caught(conn, rcfg, world, tmp_path, monkeypatch, capsys):
    """ADVERSARIAL. Each mutant alone makes the test above fail: the builder reading `tag_names`; `select` keeping C; a label
    from the internal name; the unselected record handed to `build`; a multi-step line from the engine's name; the highlight
    read without `resume_at`; a tool refusal carrying `reasons`."""
    s = Surfaces(conn, rcfg, tmp_path, monkeypatch, capsys)
    orig_select, orig_build, orig_line, orig_answer = stats.select, SR.build, SR._multi_line, M.resume_answer
    private = {t["id"]: t["name"] for t in stats.read(conn, rcfg).tasks}

    def unselected(inp, cfg, today):
        names = "; ".join(t["name"] for t in stats.read(conn, cfg).tasks)
        return orig_build(dict(inp, highlights=list(inp["highlights"]) + [{"task_id": -1, "key": RW.RESUME_KEY_A, "text": names}]),
                          cfg, today)

    def named_line(row, names, highlight):
        line = orig_line(row, names, highlight)
        line["highlight"] = SR.Label(private[row["id"]], "highlight", RW.LABEL_A)
        return line

    def with_reasons(e):
        out = orig_answer(e)
        return dict(out, reasons=list(e.reasons)) if "refused" in out else out

    mutants = {
        "tag_names": lambda m: m.setattr(SR, "build", lambda inp, cfg, today: orig_build(dict(inp, names=inp["res"]["tag_names"]), cfg, today)),
        "keep_c": lambda m: m.setattr(stats, "select", lambda rec, cfg, aud: orig_select(rec, RW.set_resume(cfg, RW.C, "aggregate"), aud)),
        "internal_label": lambda m: m.setattr(SR, "_project_label", lambda sh: sh.name),
        "unselected": lambda m: m.setattr(SR, "build", unselected),
        "engine_name": lambda m: m.setattr(SR, "_multi_line", named_line),
        "no_resume_at": lambda m: m.setattr(SR, "HIGHLIGHT_SQL", SR.HIGHLIGHT_SQL.replace(" AND resume_at IS NOT NULL", "")),
        "refusal_reasons": lambda m: m.setattr(M, "resume_answer", with_reasons),
    }
    assert_free(conn, rcfg, s, spans=(ALL,))
    for name, plant in mutants.items():
        with monkeypatch.context() as m:
            plant(m)
            with pytest.raises(AssertionError):
                assert_free(conn, rcfg, s, spans=(ALL,))
        assert_free(conn, rcfg, s, spans=(ALL,))                                    # each mutant alone


def _tag(conn, ids, key, lists, keys):
    res = batches.apply(conn, [{"op": "tag", "task_id": ids[key], "fields": {"lists": lists}}], "tagging",
                        cause={"versions": {"type": "d" * 12, "skill": "e" * 12, "signal": "f" * 12}}, tag_keys=keys)
    assert not res["skipped"], res["skipped"]
    conn.commit()


def _keys(extra_skill=()):
    import tags_world as TW
    return {lst: frozenset(ks) | ({PW.B_TYPE} if lst == "type" else {PW.B_SKILL, *extra_skill} if lst == "skill" else frozenset())
            for lst, ks in TW.WRITE_KEYS.items()}


def test_a_name_slot_holding_a_hidden_name_refuses(conn, rcfg, world, tmp_path, monkeypatch, capsys):
    """A skill "Falcon pipeline" beside an aggregate project "Falcon": refused with `name_hidden`, the word in no reason, the
    conflict only in the route's `private`; the tool says its one sentence. A SHIPPED kind whose name is a hidden project's
    still builds (Factotum's own word reveals nothing)."""
    cfg = RW.set_resume(rcfg, RW.A, "detail")
    cfg["taxonomy"]["projects"].append({"name": "Falcon", "resume": "aggregate"})
    cfg["taxonomy"]["skills"] = cfg["taxonomy"]["skills"] + [{"key": "falcon_pipe", "name": "Falcon pipeline"}]
    _tag(conn, world, "a_step_a", {"type": ["building"], "skill": ["python", "falcon_pipe"]}, _keys({"falcon_pipe"}))
    e = SR.export(conn, cfg, TODAY)
    assert e.state == "refused" and e.text == "" and e.reasons[0] == SR.WORDS["walk_failed"] and SR.WORDS["name_hidden"] in e.reasons
    assert not any("Falcon" in r for r in e.reasons) and e.conflicts == [{"slot": "skill", "name": "Falcon pipeline"}]
    got = Surfaces(conn, cfg, tmp_path, monkeypatch, capsys).call()
    route = json.loads(got["route"])
    assert route == {"state": "refused", "reasons": e.reasons, "private": {"conflicts": [{"slot": "skill", "name": "Falcon pipeline"}]}}
    assert tool_answer(got["dispatch"]) == tool_answer(got["mcp"]) == {"refused": SR.WORDS["refused_tool"]}
    assert "Falcon" not in got["command"] and got["code"] == "1"
    # a shipped kind whose name equals a hidden project's
    from factotum import tags
    shipped = next(t["name"] for t in tags.TASK_TYPES if t["key"] == "writing")
    cfg2 = RW.set_resume(rcfg, RW.A, "detail")
    cfg2["taxonomy"]["task_types"] = [dict(t, name=shipped) if t["key"] == "writing" else t for t in cfg2["taxonomy"]["task_types"]]
    cfg2["taxonomy"]["projects"].append({"name": shipped, "resume": "aggregate"})
    e = SR.export(conn, cfg2, TODAY)
    assert e.state == "ok", e.reasons
    assert f"- {shipped}: " in e.text


def test_a_free_text_holding_a_hidden_name_refuses(conn, rcfg, world):
    """A's resume description, then a resume highlight, holding B's alias: `free_hidden` naming the slot by A's label, never
    the alias."""
    alias = PW.MARKERS["b_alias"]
    cfg = RW.set_resume(rcfg, RW.A, "detail", resume_description=f"Beds shared with {alias} folk")
    e = SR.export(conn, cfg, TODAY)
    assert e.state == "refused" and e.reasons == [SR.WORDS["walk_failed"], SR.WORDS["free_hidden"].format(
        slot=SR.WORDS["slot_description"].format(label=RW.LABEL_A))]
    assert not any(alias in r for r in e.reasons)
    hl(conn, world["a_step_a"], f"Finished with the {alias} team")
    e = SR.export(conn, rcfg, TODAY)
    assert e.state == "refused" and SR.WORDS["free_hidden"].format(slot=SR.WORDS["slot_highlight"].format(label=RW.LABEL_A)) in e.reasons
    assert not any(alias in r for r in e.reasons) and e.text == ""


def test_a_project_public_by_name_and_aggregate_for_the_resume_is_never_named(conn, rcfg, world):
    """Project D is on the public page as "Night Shelf" (night-shelf) and aggregate for the resume: its task counts, its words
    are nowhere, and a description of A's holding them refuses."""
    e = SR.export(conn, rcfg, TODAY)
    assert e.state == "ok"
    for w in (RW.D, RW.D_PUBLIC_NAME, RW.D_SLUG, RW.D_TASK_NAME, RW.D_COUNTERPART):
        assert w.lower() not in e.text.lower(), w
    without = SR.export(conn, RW.set_resume(rcfg, RW.D, "none"), TODAY)
    other = lambda t: t.split("## Other work\n\n", 1)[1].split("\n", 1)[0]
    assert other(e.text) == f"Tasks finished: {int(other(without.text).split(': ')[1]) + 1}"    # d_task is in Other work
    cfg = RW.set_resume(rcfg, RW.A, "detail", resume_description=f"Kept beside the {RW.D_PUBLIC_NAME}")
    e = SR.export(conn, cfg, TODAY)
    assert e.state == "refused" and SR.WORDS["free_hidden"].format(slot=SR.WORDS["slot_description"].format(label=RW.LABEL_A)) in e.reasons


def test_a_detail_project_with_no_resume_or_public_name_refuses(conn, rcfg, world, tmp_path, monkeypatch, capsys):
    """A resume-detail project with neither a resume_name nor a public_name: refused with his problem verbatim on his page and
    in his terminal; through the tool the one fixed sentence ALONE (the problem names the internal project)."""
    cfg = RW.set_resume(rcfg, RW.A, "detail", resume_name=None, public_name=None, public=None)
    e = SR.export(conn, cfg, TODAY)
    assert e.state == "refused" and RW.A in e.reasons[0] and e.text == ""
    got = Surfaces(conn, cfg, tmp_path, monkeypatch, capsys).call()
    assert json.loads(got["route"])["reasons"] == e.reasons
    for name in ("dispatch", "mcp"):
        assert tool_answer(got[name]) == {"refused": SR.WORDS["refused_tool"]} and RW.A not in got[name]
    assert json.loads(got["md"]) == {"detail": SR.WORDS["refused_tool"]}
    assert got["code"] == "1" and got["command"].splitlines() == e.reasons
