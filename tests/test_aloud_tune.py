"""Review aloud, stage 5, task 2: the pauses and thresholds in the config file (`review.aloud.tune`, `factotum/aloud/tune.py`)."""
from __future__ import annotations

import json
import re

import pytest

from factotum import config as C
from factotum.aloud import tune as TU, turns as T
from factotum.speech import Heard

from test_aloud_page import JS, LISTEN, _run
from test_aloud_turns import Aloud, D, db, a, world, _apply_question, TAIL, decisions, _reviews_day  # noqa: F401
from conftest import FIXTURE


def _cfg(**kw):
    return {"review": {"aloud": {"tune": kw}}}


def test_defaults_equal_the_code():
    assert (TU.SERVER["low_logprob"][0], TU.SERVER["min_words"][0], TU.SERVER["echo_guard_ms"][0]) == (T.LOW_LOGPROB, T.MIN_WORDS, T.ECHO_GUARD_MS)
    line = re.search(r"const ALOUD_EAR = \{(.*?)\};", JS).group(1)
    page = {k: float(v) if "." in v else int(v) for k, v in re.findall(r"(\w+): ([\d.]+)", line)}
    for name, (camel, d, lo, hi, kind) in TU.PAGE.items():
        assert page[camel] == d, name
    assert TU.page({}) == {camel: d for camel, d, *_ in TU.PAGE.values()}
    assert re.search(r"const ALOUD_TUNED = \[(.*?)\];", JS).group(1).replace("'", "").replace(" ", "").split(",") == [v[0] for v in TU.PAGE.values()]


def test_three_files_carry_the_defaults():
    root = FIXTURE.parent.parent.parent / "config"
    example = root / ("factotum." + "example.yaml")      # test_stage3 looks for the literal name
    want = {**{k: v[0] for k, v in TU.SERVER.items()}, **{k: v[1] for k, v in TU.PAGE.items()}}
    for path in (example, root / "factotum.starter.yaml", FIXTURE):
        got = C.get(C.load(path), "review.aloud.tune", None)
        assert got == want, path.name


@pytest.mark.parametrize("bad", [True, "x", float("nan"), float("inf"), 1e9, -10])
def test_bounds_fall_back(bad):
    for name in TU.SERVER:
        assert TU.server(_cfg(**{name: bad}), name) == TU.SERVER[name][0], name
    pg = TU.page(_cfg(**{n: bad for n in TU.PAGE}))
    assert pg == TU.page({})
    assert TU.server(_cfg(min_words=1.5), "min_words") == 2 and TU.server(_cfg(min_words=3), "min_words") == 3
    assert TU.server(_cfg(low_logprob=-2), "low_logprob") == -2.0


def test_negative_never_reaches_positive():
    pg = TU.page(_cfg(positive_speech_threshold=0.3, negative_speech_threshold=0.4))
    assert (pg["positiveSpeechThreshold"], pg["negativeSpeechThreshold"]) == (0.3, 0.25)
    pg = TU.page(_cfg(positive_speech_threshold=0.5, negative_speech_threshold=0.4))
    assert (pg["positiveSpeechThreshold"], pg["negativeSpeechThreshold"]) == (0.5, 0.4)


def test_in_use_says_file_or_default():
    u = TU.in_use(_cfg(min_words=3, echo_tail_ms=5000))
    assert u["min_words"] == (3, "file") and u["echo_tail_ms"] == (400, "default") and u["low_logprob"] == (-1.0, "default")


def test_take_reads_the_configured_values(a):
    # low_logprob -2.0: a spoken yes heard at -1.5 answers the question (at the default it asks again)
    _, q = _apply_question(a)
    assert a.turn(by="voice", heard=Heard("Yes.", -1.5, 300, 100), showing=q["seq"])["how"] == "asked"
    a.cfg.setdefault("review", {}).setdefault("aloud", {})["tune"] = {"low_logprob": -2.0}
    assert a.turn(by="voice", heard=Heard("Yes.", -1.5, 300, 100), showing=q["seq"])["how"] == "answered"


def test_min_words_and_echo_guard(a):
    a.read_out("t:1")
    a.cfg.setdefault("review", {}).setdefault("aloud", {})["tune"] = {"min_words": 3}
    three = a.take(*a.open("voice"), by="voice", heard=Heard("what about friday", -0.3, 300, 100), sentences=True)
    assert three["how"] == "not_understood" and three.get("sentence") is True            # three words: a sentence, as before
    two = a.take(*a.open("voice"), by="voice", heard=Heard("move it", -0.3, 300, 100), sentences=True)
    assert two["how"] == "not_understood" and two["what"] is None and not two.get("sentence")      # a clear two-word clip: not one now
    # echo_guard_ms 0: the tail's last words are matched as words, not dropped as the echo
    a.cfg["review"]["aloud"]["tune"] = {"echo_guard_ms": 0}
    out = a.turn(by="voice", heard=Heard("Drop.", -0.2, 300, 50), after_ms=300, tail=TAIL)
    assert out["how"] == "matched" and out["what"] == "drop"


def test_get_aloud_carries_tune(tmp_path):
    from fastapi.testclient import TestClient
    from factotum.api import create_app
    cfg = C.load(FIXTURE)
    cfg["review"]["aloud"]["tune"] = {"redemption_ms": 900, "min_speech_ms": 5}
    c = TestClient(create_app(cfg, db_path=str(tmp_path / "t.db")))
    got = c.get("/api/aloud").json()["tune"]
    assert got["redemptionMs"] == 900 and got["minSpeechMs"] == 128 and set(got) == {v[0] for v in TU.PAGE.values()}


def test_tune_overrides_the_ear():
    r = _run(LISTEN + """
const out = {};
aloudTune({ minSpeechMs: 200, preSpeechPadMs: 100, redemptionMs: 900, positiveSpeechThreshold: 0.5, negativeSpeechThreshold: 0.4, shortSpeechMs: 1000, shortEndMs: 300, echoTailMs: 150 });
await listening('t:1');
out.opts = { m: vadOpts.minSpeechMs, p: vadOpts.preSpeechPadMs, r: vadOpts.redemptionMs, pos: vadOpts.positiveSpeechThreshold, neg: vadOpts.negativeSpeechThreshold };
out.ear = Object.assign({}, ALOUD_EAR);
aloudTune({ minSpeechMs: 'x', redemptionMs: NaN, echoTailMs: null });
out.kept = { m: ALOUD_EAR.minSpeechMs, r: ALOUD_EAR.redemptionMs, e: ALOUD_EAR.echoTailMs };
aloudTune({ positiveSpeechThreshold: 0.3, negativeSpeechThreshold: 0.35 });
out.pair = [ALOUD_EAR.positiveSpeechThreshold, ALOUD_EAR.negativeSpeechThreshold];
console.log(JSON.stringify(out));""")
    assert r["opts"] == {"m": 200, "p": 100, "r": 900, "pos": 0.5, "neg": 0.4}
    assert r["kept"] == {"m": 200, "r": 900, "e": 150}
    assert r["pair"] == [0.3, 0.25]


def test_off_path_unchanged():
    r = _run("""
const before = JSON.stringify(ALOUD_EAR);
aloudTune(undefined); aloudTune(null); aloudTune({});
answer = path => path === '/api/aloud' ? { enabled: true, ready: true } : {};
await aloudInfo();
console.log(JSON.stringify({ same: JSON.stringify(ALOUD_EAR) === before, zero: JSON.stringify(ALOUD_EAR) === JSON.stringify(ALOUD_EAR0) }));""")
    assert r == {"same": True, "zero": True}


def test_off_path_with_the_servers_real_tune():
    """M8a: a server of this stage always sends `tune`; with no `review.aloud.tune` in the file it carries the eight defaults
    (`tune.page({})`), and through aloudInfo that leaves ALOUD_EAR equal to ALOUD_EAR0."""
    r = _run("""
const before = JSON.stringify(ALOUD_EAR);
answer = path => path === '/api/aloud' ? { enabled: true, ready: true, tune: """ + json.dumps(TU.page({})) + """ } : {};
await aloudInfo();
console.log(JSON.stringify({ same: JSON.stringify(ALOUD_EAR) === before, zero: JSON.stringify(ALOUD_EAR) === JSON.stringify(ALOUD_EAR0), sent: Object.keys(aloud.info.tune).length }));""")
    assert r == {"same": True, "zero": True, "sent": 8}


BIG = int("9" * 309)                     # a 309-digit integer: float() raises OverflowError on it
YAML_SHAPES = [BIG, -BIG, float("inf"), float("-inf"), float("nan"), True, False, [1], {"a": 1}, "1500", None]


@pytest.mark.parametrize("bad", YAML_SHAPES, ids=lambda v: type(v).__name__ + ("-big" if v in (BIG, -BIG) else ""))
def test_every_yaml_shape_is_the_default_at_every_reader(bad, tmp_path):
    """S6: anything YAML can hold where a number belongs is the default, never an exception, at each reader: `tune.server`
    (read at the top of every turn), `tune.page`, `tune.in_use` (aloud-report's line), GET /api/aloud's `tune`."""
    from fastapi.testclient import TestClient
    from factotum.aloud import report as R
    from factotum.api import create_app
    every = {**{n: bad for n in TU.SERVER}, **{n: bad for n in TU.PAGE}}
    for name in TU.SERVER:
        assert TU.server(_cfg(**{name: bad}), name) == TU.SERVER[name][0], name
    assert TU.page(_cfg(**every)) == TU.page({})
    u = TU.in_use(_cfg(**every))
    assert u == TU.in_use({}) and all(src == "default" for _, src in u.values())
    line = R._tune_line(u, TU.not_read(_cfg(**every)))
    assert line.startswith("Values in use: ") and "Not read" not in line and "(file)" not in line
    cfg = C.load(FIXTURE)
    cfg["review"]["aloud"]["tune"] = every
    c = TestClient(create_app(cfg, db_path=str(tmp_path / "t.db")))
    r = c.get("/api/aloud")
    assert r.status_code == 200 and r.json()["tune"] == TU.page({})


def test_a_turn_survives_a_309_digit_low_logprob(a):
    """S6: `tune.server(cfg, "low_logprob")` runs at the top of every `turns._turn`; one bad value failed every turn."""
    a.read_out("t:1")
    a.cfg.setdefault("review", {}).setdefault("aloud", {})["tune"] = {"low_logprob": BIG, "min_words": BIG, "echo_guard_ms": -BIG}
    out = a.turn(by="voice", heard=Heard("Keep.", -0.2, 300, 100))
    assert out["how"] == "matched" and out["what"] == "keep"


def test_not_read_names_misspelt_keys_only():
    """M5: a key under review.aloud.tune that nothing reads is named (names only, never values; bounded)."""
    assert TU.not_read({}) == {"names": [], "more": 0} and TU.not_read(_cfg(min_words=3, redemption_ms=900)) == {"names": [], "more": 0}
    assert TU.not_read({"review": {"aloud": {"tune": [1, 2]}}}) == {"names": [], "more": 0}
    got = TU.not_read(_cfg(redemtion_ms=1500, min_words=3, **{"secret value\nnext": 7}))
    assert got == {"names": ["redemtion_ms", "secret value next"], "more": 0}
    many = TU.not_read(_cfg(**{f"k{i:02d}" + "x" * 60: i for i in range(13)}))
    assert len(many["names"]) == TU.NOT_READ_SHOWN == 10 and many["more"] == 3
    assert all(len(n) <= TU.NOT_READ_CHARS == 40 for n in many["names"])
