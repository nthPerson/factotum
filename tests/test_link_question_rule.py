"""The suggested link's question on Review, task 1: the rule and the options (design 2026-11-29 §6.1). A suggestion
whose kind is not known (`any`) is answered in both directions: `has_step` / `frees` stage the link on the OTHER task,
as `link` does for a suggestion whose `dir` is `in`, and its options are Link…, Not related, then the five ways. The
options of a `part_of`, `waits_on` or `same_as` suggestion, and of an item with none, are as before, key for key."""
from datetime import date

import pytest

from stage4_helpers import mk

from factotum import batches, relations, review_decide as R, review_pass as P, review_queue, tray
from factotum.db import connect, init_db, now_iso

D = date(2026, 11, 19)
BY = "page · Desk"
CARD, OTHER, GOAL = 12, 34, 77
NAMES = {CARD: "Draft the talk", OTHER: "Hand in the report", GOAL: "Plan the term", 56: "Book the room",
         78: "Order the paper", 90: "Draft the talk again"}
WAYS = {"has_step": "part_of", "frees": "waits_on"}


def _quiet(c, *ids):
    """Reviewed and mentioned yesterday: on Review only for what is suggested about them."""
    for i in ids:
        c.execute("UPDATE tasks SET last_reviewed_at = '2026-11-18', last_mention_at = '2026-11-18' WHERE id = ?", (i,))
    c.commit()


def _tasks(c, *ids):
    for i in ids:
        mk(c, i, name=NAMES[i])
    _quiet(c, *ids)


def _world(c, kind="any", a=CARD, b=OTHER, extra=()):
    """Task-12 and Task-34 (and `extra`), quiet; one suggestion `kind` between a and b. Returns its evidence id."""
    _tasks(c, *dict.fromkeys((CARD, OTHER, a, b) + tuple(extra)))
    E = relations.suggest(c, kind, a, b, "one thread", "thread")
    c.commit()
    assert E is not None
    return E


def _db(tmp_path, name):
    c = connect(tmp_path / f"{name}.db")
    init_db(c)
    return c


def begin(c, cfg):
    v = P.begin_or_resume(c, cfg, D, by=BY)
    c.commit()
    return v


def view(c, cfg):
    return P.view(c, cfg, D)


def dec(c, cfg, key, option):
    v = view(c, cfg)
    out = P.decide(c, cfg, D, v["id"], key, option, origin="page", by=BY)
    c.commit()
    return out, view(c, cfg)


def states(v):
    return {r["key"]: r["state"] for r in v["list"]}


def rows(c):
    return [(k, e, m) for k, e, m in tray.read(c)["entries"]]


def rows_of(c, E):
    return [(k, e, m) for k, e, m in rows(c) if e.get("ev") == E or k == f"e:{E}"]


def verdict(c, E):
    r = c.execute("SELECT judged_at, verdict FROM evidence WHERE id = ?", (E,)).fetchone()
    return (r[0] is not None, r[1])


def on_review(c, cfg):
    return {i["key"] for i in review_queue.items(c, cfg, D)["tasks"]}


def active(c):
    return {(r[0], r[1], r[2]) for r in c.execute("SELECT src, dst, kind FROM relations WHERE removed_at IS NULL")}


# --- the rule ---------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("way,kind,label", [("has_step", "part_of", "is now part of Task-12"),
                                            ("frees", "waits_on", "now waits on Task-12")])
def test_has_step_and_frees_stage_the_row_on_the_other_task(conn, cfg, way, kind, label):
    E = _world(conn)
    begin(conn, cfg)
    before = rows(conn)
    dec(conn, cfg, "t:12", f"{way}:{E}")
    new = [r for r in rows(conn) if r not in before]
    assert len(new) == 1
    k, e, m = new[0]
    assert k == f"rel:34:{kind}:12"
    assert {x: e.get(x) for x in ("task_id", "op", "fields", "label", "ev")} == {
        "task_id": 34, "op": "link", "fields": {"kind": kind, "other": 12}, "label": label, "ev": E}
    assert m["decides"] is None


@pytest.mark.parametrize("way", ["has_step", "frees", "step", "waits"])
def test_an_answer_settles_the_one_card_that_asks(conn, cfg, way):
    """Changed on purpose (2026-12-11, the owner's one-card rule): a kind-`any` suggestion is asked only on the card of the
    task its row lives on (its `a`), so Task-34 is not on Review for it at all; any way answers that one card."""
    E = _world(conn)
    v = begin(conn, cfg)
    assert states(v) == {"t:12": "waiting"}
    _, v = dec(conn, cfg, "t:12", f"{way}:{E}")
    assert states(v) == {"t:12": "answered"}
    assert v["state"] == "end" and v["counts"]["undecided"] == 0


# --- one card for a suggestion whose kind is not known (2026-12-11) --------------------------------------------------

def test_asks_here_is_false_only_on_the_other_end_of_a_kind_any_suggestion():
    for kind in ("any", "part_of", "waits_on", "same_as"):
        assert relations.asks_here({"kind": kind, "dir": "out"}), kind
        assert relations.asks_here({"kind": kind, "dir": "in"}) is (kind != "any"), kind


def test_a_kind_any_suggestion_is_asked_on_its_own_card_only(conn, cfg):
    """The two tasks of one kind-`any` suggestion: only Task-12 (whose row holds it) is on Review for it, with the question;
    Task-34 has no reason and no question, but both still carry it in `rel` (the row badges, the opened task)."""
    E = _world(conn)
    assert on_review(conn, cfg) == {"t:12"}
    mine, other = review_queue.task_item(conn, cfg, D, CARD), review_queue.task_item(conn, cfg, D, OTHER)
    assert mine["reasons"] == ["link_suggested"] and [s["evidence_id"] for s in mine["link_suggestions"]] == [E]
    assert mine["texts"] == {"link_suggested": "Suggested: linked to Task-34?"}
    assert other["reasons"] == [] and other["link_suggestions"] == [] and other["texts"] == {}
    for t, d in ((mine, "out"), (other, "in")):
        assert [(s["evidence_id"], s["dir"]) for s in t["task"]["rel"]["suggestions"]] == [(E, d)]
    full = {t["id"]: t["rel"]["suggestions"] for t in relations.annotate(conn, [{"id": CARD}, {"id": OTHER}])}
    assert [s["evidence_id"] for s in full[CARD]] == [s["evidence_id"] for s in full[OTHER]] == [E]


def test_the_other_task_on_review_for_another_reason_shows_no_question(conn, cfg):
    E = _world(conn)
    conn.execute("UPDATE tasks SET last_reviewed_at = NULL WHERE id = ?", (OTHER,))     # Task-34 is new: on Review for that
    conn.commit()
    assert on_review(conn, cfg) == {"t:12", "t:34"}
    other = review_queue.task_item(conn, cfg, D, OTHER)
    assert other["reasons"] == ["new"] and other["link_suggestions"] == [] and "link_suggested" not in other["texts"]
    begin(conn, cfg)
    opts = P.options(R.load_item(conn, cfg, D, "t:34"), None, tray.read(conn)["entries"], D)
    assert opts == DECISIONS + BESIDE and not any(o.get("evidence") == E for o in opts)
    with pytest.raises(R.Stale):                                                    # an answer there finds no question
        R.stage(conn, cfg, "t:34", f"frees:{E}", None, D, origin="page")
    conn.rollback()


@pytest.mark.parametrize("kind", ["part_of", "waits_on", "same_as"])
def test_a_known_kinds_suggestion_is_still_asked_on_both_cards(conn, cfg, kind):
    E = _world(conn, kind)
    assert on_review(conn, cfg) == {"t:12", "t:34"}
    for tid in (CARD, OTHER):
        item = review_queue.task_item(conn, cfg, D, tid)
        assert item["reasons"] == ["link_suggested"] and [s["evidence_id"] for s in item["link_suggestions"]] == [E], tid


def test_the_reason_text_is_about_the_first_suggestion_asked_here():
    from factotum import lifecycle
    rel = {"suggestions": [{"evidence_id": 1, "kind": "any", "other": 34, "dir": "in"},
                           {"evidence_id": 2, "kind": "part_of", "other": 56, "dir": "out"}]}
    t = {"id": 12, "status": "open", "last_reviewed_at": "2026-11-18", "rel": rel}
    assert "link_suggested" in lifecycle.review_reasons(t, D, {}, None)
    assert lifecycle.reason_texts(t, ["link_suggested"]) == {"link_suggested": "Suggested: part of Task-56?"}
    t["rel"] = {"suggestions": rel["suggestions"][:1]}
    assert "link_suggested" not in lifecycle.review_reasons(t, D, {}, None)
    assert lifecycle.reason_texts(t, ["link_suggested"]) == {}


@pytest.mark.parametrize("way", ["has_step", "frees"])
def test_apply_writes_the_link_and_judges_the_suggestion_and_undo_takes_it_back(conn, cfg, way):
    """Changed on purpose (2026-12-11): the suggestion puts only Task-12, its own card, on Review, before and after the undo."""
    E = _world(conn)
    begin(conn, cfg)
    assert on_review(conn, cfg) == {"t:12"}
    dec(conn, cfg, "t:12", f"{way}:{E}")
    res = tray.apply(conn, cfg, D)
    assert res["applied"] >= 1 and not res["skipped"]
    assert active(conn) == {(34, 12, WAYS[way])}
    assert verdict(conn, E) == (True, "applied")
    assert not ({"t:12", "t:34"} & on_review(conn, cfg))
    batches.undo(conn, res["batch_id"])
    assert active(conn) == set()
    assert verdict(conn, E) == (False, None)
    assert on_review(conn, cfg) == {"t:12"}



def _not_linked(E, other=OTHER):
    return (f"e:{E}", {"task_id": CARD, "op": "judge_evidence", "fields": {"evidence_id": E, "verdict": "dismissed"},
                       "label": f"not linked to Task-{other}"}, "t:12")


KEEP = ("12", {"task_id": CARD, "op": "keep", "fields": {}, "label": "kept"}, "t:12")


def decided_rows(c):
    return [(k, e, m["decides"]) for k, e, m in rows(c)]


def test_keep_on_a_link_card_settles_the_link_as_left_unlinked(conn, cfg):
    """Changed on purpose (2026-12-11, the owner's decision; until then Keep left the link waiting and the kept card came back
    after every Apply): Keep also stages, for each kind-`any` suggested link asked on the card that nothing in the tray
    answers, the dismissal Not related makes, deciding the item. Applied, the card is not back, the pair is never suggested
    again, linking by hand still works, and the batch's Undo brings the question back."""
    other = OTHER
    E = _world(conn)
    begin(conn, cfg)
    dec(conn, cfg, "t:12", "keep")
    assert decided_rows(conn) == [KEEP, _not_linked(E, other)]
    res = tray.apply(conn, cfg, D)
    assert res["applied"] >= 1 and not res["skipped"]
    assert conn.execute("SELECT last_reviewed_at FROM tasks WHERE id = ?", (CARD,)).fetchone()[0] == D.isoformat()
    assert verdict(conn, E) == (True, "dismissed")
    assert "t:12" not in on_review(conn, cfg)
    from factotum import suggestions
    assert suggestions.why_not(conn, "any", CARD, other) == "suggested before"
    assert batches.apply(conn, [{"task_id": CARD, "op": "link", "fields": {"kind": "waits_on", "other": other}}], "ui", D)["applied"] == 1
    batches.undo(conn, conn.execute("SELECT MAX(id) FROM batches").fetchone()[0])
    batches.undo(conn, res["batch_id"])
    assert verdict(conn, E) == (False, None) and "t:12" in on_review(conn, cfg)


@pytest.mark.parametrize("kind,other", [("part_of", OTHER), ("waits_on", OTHER), ("same_as", 90)])
def test_keep_on_a_known_kinds_link_card_leaves_the_link_waiting_as_before(conn, cfg, kind, other):
    """Kept as it was on purpose (2026-12-11): a known kind's Keep is in the golden walk's recording (step 67, Keep on the
    goal end of a `part_of` suggestion), which is never re-recorded, so Keep settles only a kind-`any` link."""
    E = _world(conn, kind, CARD, other)
    begin(conn, cfg)
    dec(conn, cfg, "t:12", "keep")
    assert decided_rows(conn) == [KEEP]
    tray.apply(conn, cfg, D)
    assert verdict(conn, E) == (False, None)
    item = next(i for i in review_queue.items(conn, cfg, D)["tasks"] if i["key"] == "t:12")
    assert item["primary"] == "link_suggested" and [s["evidence_id"] for s in item["link_suggestions"]] == [E]


def test_take_back_removes_the_keep_and_its_dismissal_and_a_second_decision_replaces_both(conn, cfg):
    E = _world(conn)
    begin(conn, cfg)
    dec(conn, cfg, "t:12", "keep")
    dec(conn, cfg, "t:12", "undecide")
    assert rows(conn) == []
    dec(conn, cfg, "t:12", "keep")
    dec(conn, cfg, "t:12", "done")
    assert [k for k, _, _ in rows(conn)] == ["12"] and rows(conn)[0][1]["op"] == "done"
    dec(conn, cfg, "t:12", "keep")
    assert decided_rows(conn) == [KEEP, _not_linked(E)]
    dec(conn, cfg, "t:12", "keep")                                           # Keep again: the same two rows, once
    assert decided_rows(conn) == [KEEP, _not_linked(E)]


@pytest.mark.parametrize("option", ["done", "drop", "later"])
def test_only_keep_settles_the_link(conn, cfg, option):
    E = _world(conn)
    begin(conn, cfg)
    v = view(conn, cfg)
    P.decide(conn, cfg, D, v["id"], "t:12", option, args={"until": "tomorrow"} if option == "later" else None, origin="page", by=BY)
    conn.commit()
    assert not rows_of(conn, E)


@pytest.mark.parametrize("answer", ["step", "has_step", "not_related"])
def test_keep_after_an_answer_leaves_the_answer_alone(conn, cfg, answer):
    E = _world(conn)
    begin(conn, cfg)
    dec(conn, cfg, "t:12", f"{answer}:{E}")
    before = rows_of(conn, E)
    dec(conn, cfg, "t:12", "keep")
    assert rows_of(conn, E) == before and all(m["decides"] is None for _, _, m in before)
    assert [k for k, _, m in rows(conn) if m["decides"] == "t:12"] == ["12"]


def test_an_answer_after_keep_replaces_its_dismissal(conn, cfg):
    E = _world(conn)
    begin(conn, cfg)
    dec(conn, cfg, "t:12", "keep")
    dec(conn, cfg, "t:12", f"step:{E}")
    assert [(k, e["op"], m["decides"]) for k, e, m in rows_of(conn, E)] == [("rel:12:part_of:34", "link", None)]
    assert [k for k, _, m in rows(conn) if m["decides"] == "t:12"] == ["12"]
    res = tray.apply(conn, cfg, D)
    assert active(conn) == {(CARD, OTHER, "part_of")} and verdict(conn, E) == (True, "applied") and not res["skipped"]


def test_keep_on_the_other_card_of_a_kind_any_suggestion_settles_nothing_there(conn, cfg):
    E = _world(conn)
    conn.execute("UPDATE tasks SET last_reviewed_at = NULL WHERE id = ?", (OTHER,))
    conn.commit()
    begin(conn, cfg)
    dec(conn, cfg, "t:34", "keep")
    assert not rows_of(conn, E)

def test_a_second_way_replaces_the_first_across_tasks(conn, cfg):
    """Changed on purpose (2026-12-11): the third way used to be said from Task-34's card; a kind-`any` suggestion is now
    asked only on Task-12's, so the replacing way is said there (`waits`) and Task-34's card refuses one as Stale."""
    E = _world(conn)
    begin(conn, cfg)
    dec(conn, cfg, "t:12", f"step:{E}")
    assert [(k, e["task_id"]) for k, e, _ in rows_of(conn, E)] == [("rel:12:part_of:34", 12)]
    dec(conn, cfg, "t:12", f"has_step:{E}")
    assert [(k, e["task_id"]) for k, e, _ in rows_of(conn, E)] == [("rel:34:part_of:12", 34)]
    dec(conn, cfg, "t:12", f"waits:{E}")
    assert [(k, e["task_id"], e["fields"]) for k, e, _ in rows_of(conn, E)] == [("rel:12:waits_on:34", 12, {"kind": "waits_on", "other": 34})]
    with pytest.raises(R.Stale):
        R.stage(conn, cfg, "t:34", f"frees:{E}", None, D, origin="page")
    conn.rollback()
    assert [(k, e["task_id"]) for k, e, _ in rows_of(conn, E)] == [("rel:12:waits_on:34", 12)]


def test_not_related_after_a_way_replaces_it(conn, cfg):
    E = _world(conn)
    begin(conn, cfg)
    dec(conn, cfg, "t:12", f"has_step:{E}")
    dec(conn, cfg, "t:12", f"not_related:{E}")
    left = rows_of(conn, E)
    assert not [r for r in left if r[1].get("op") == "link"]
    assert [(k, e["op"], e["fields"]) for k, e, _ in left] == [(f"e:{E}", "judge_evidence", {"evidence_id": E, "verdict": "dismissed"})]


def test_link_on_kind_any_still_stages_nothing(conn, cfg):
    E = _world(conn)
    before = tray.read(conn)
    with pytest.raises(R.Refused, match="this suggestion names no kind of link"):
        R.stage(conn, cfg, "t:12", f"link:{E}", None, D, origin="page")
    conn.rollback()
    assert tray.read(conn) == before


@pytest.mark.parametrize("way", ["has_step", "frees", "step"])
def test_a_way_on_an_answered_suggestion_is_stale(conn, cfg, way):
    E = _world(conn)
    conn.execute("UPDATE evidence SET judged_at = ?, verdict = 'dismissed' WHERE id = ?", (now_iso(), E))
    conn.commit()
    before = tray.read(conn)
    with pytest.raises(R.Stale):
        R.stage(conn, cfg, "t:12", f"{way}:{E}", None, D, origin="page")
    conn.rollback()
    assert tray.read(conn) == before


OBSTRUCT = {                                       # made by a batch after the answer was staged, before the Apply
    "goal_elsewhere": (CARD, "part_of", GOAL),      # Task-12 became a step of Task-77
    "same_link": (CARD, "part_of", OTHER),          # the very link was made elsewhere (it judges the suggestion)
    "reverse": (OTHER, "part_of", CARD),            # the reverse link was made elsewhere
    "loop": (OTHER, "waits_on", CARD),              # Task-34 came to wait on Task-12
}


def _outcome(c, cfg, key, option, E, how):
    R.stage(c, cfg, key, option, None, D, origin="page")
    c.commit()
    staged = [(k, e["task_id"], e["fields"]) for k, e, _ in rows(c)]
    src, kind, dst = OBSTRUCT[how]
    assert batches.apply(c, [{"task_id": src, "op": "link", "fields": {"kind": kind, "other": dst}}], "ui", D)["applied"] == 1
    res = tray.apply(c, cfg, D)
    return {"staged": staged, "applied": res["applied"], "skipped": res["skipped"], "verdict": verdict(c, E),
            "links": active(c), "tray": tray.read(c)["entries"]}


@pytest.mark.parametrize("how,mine,mirror", [("goal_elsewhere", "step", "has_step"), ("same_link", "step", "has_step"),
                                             ("reverse", "step", "has_step"), ("loop", "waits", "frees")])
def test_a_reverse_way_that_cannot_be_written_behaves_as_step_does(cfg, tmp_path, how, mine, mirror):
    """The same link asked two ways: `step` / `waits` from Task-12's card and `has_step` / `frees` from Task-34's,
    each in its own copy of one world, and the link made unwritable (or made) after the answer was staged. The two
    Applies are the same: what was staged, written or left out with the same reason, and the suggestion's fate.
    Changed on purpose (2026-12-11): a kind-`any` suggestion is asked only on the card its row lives on, so in the
    second world the suggestion's row is on Task-34 (a=34, b=12)."""
    out = []
    for name, key, option, a, b in (("a", "t:12", mine, CARD, OTHER), ("b", "t:34", mirror, OTHER, CARD)):
        c = _db(tmp_path, name)
        E = _world(c, a=a, b=b, extra=(GOAL,))
        out.append(_outcome(c, cfg, key, f"{option}:{E}", E, how))
    assert out[0] == out[1]
    if how == "same_link":
        assert out[0]["applied"] == 0 and out[0]["skipped"] == [] and out[0]["verdict"] == (True, "applied")
    else:
        assert out[0]["applied"] == 0 and len(out[0]["skipped"]) == 1 and out[0]["tray"] == []
        assert out[0]["verdict"] == ((False, None) if how == "goal_elsewhere" else (True, "applied"))


# --- the options ----------------------------------------------------------------------------------------------------

def _current_options(c, cfg, key):
    v = view(c, cfg)
    e = v["current"] if v["cursor_key"] == key else next(x for x in (v.get("ahead"),) if x and x["key"] == key)
    return e["options"]


def _ways(E, n):
    return [{"id": f"link:{E}", "label": "Link…", "kind": "answer", "evidence": E},
            {"id": f"not_related:{E}", "label": "Not related", "kind": "answer", "evidence": E},
            {"id": f"step:{E}", "label": f"This task is a step of Task-{n}", "kind": "way", "evidence": E},
            {"id": f"has_step:{E}", "label": f"Task-{n} is a step of this task", "kind": "way", "evidence": E},
            {"id": f"waits:{E}", "label": f"This task waits on Task-{n}", "kind": "way", "evidence": E},
            {"id": f"frees:{E}", "label": f"Task-{n} waits on this task", "kind": "way", "evidence": E},
            {"id": f"same:{E}", "label": "They are the same task (merge)", "kind": "way", "evidence": E}]


DECISIONS = [{"id": "done", "label": "Done", "kind": "decision", "key": "d"}, {"id": "keep", "label": "Keep", "kind": "decision", "key": "k"},
             {"id": "later", "label": "Later", "kind": "decision", "key": "s"}, {"id": "drop", "label": "Drop", "kind": "decision", "key": "x"}]
BESIDE = [{"id": "pin", "label": "★ Pin to Top", "kind": "beside", "key": "t"},
          {"id": "longterm", "label": "Mark long-term (never fades)", "kind": "beside", "key": "l"}]


def test_options_of_a_kind_any_suggestion(conn, cfg):
    E = _world(conn)
    begin(conn, cfg)
    opts = _current_options(conn, cfg, "t:12")
    assert [o["id"] for o in opts] == ["done", "keep", "later", "drop", f"link:{E}", f"not_related:{E}", f"step:{E}",
                                       f"has_step:{E}", f"waits:{E}", f"frees:{E}", f"same:{E}", "pin", "longterm"]
    assert [o["kind"] for o in opts[4:11]] == ["answer", "answer", "way", "way", "way", "way", "way"]
    assert opts == DECISIONS + _ways(E, 34) + BESIDE
    other = P.options(R.load_item(conn, cfg, D, "t:34"), None, tray.read(conn)["entries"], D)   # the other card: no question (2026-12-11)
    assert other == DECISIONS + BESIDE
    dec(conn, cfg, "t:12", f"has_step:{E}")                                                  # staged: every one of the seven says so
    opts = P.options(R.load_item(conn, cfg, D, "t:12"), None, tray.read(conn)["entries"], D)
    assert opts == DECISIONS + [dict(o, staged=True) for o in _ways(E, 34)] + BESIDE
    assert P.options(R.load_item(conn, cfg, D, "t:34"), None, tray.read(conn)["entries"], D) == DECISIONS + BESIDE


# Today's options, written out (captured from the code before this change, 2026-11-29).
def _rec_link():
    return [{"id": "rec", "label": "Link it", "kind": "rec", "key": "a"}]


@pytest.mark.parametrize("kind,a,b", [("part_of", CARD, OTHER), ("part_of", 56, CARD), ("waits_on", CARD, 78), ("same_as", CARD, 90)])
def test_options_of_the_other_kinds_are_todays(conn, cfg, kind, a, b):
    E = _world(conn, kind, a, b)
    begin(conn, cfg)
    if kind == "same_as":
        want = DECISIONS + [{"id": f"merge:{E}", "label": "Merge into Task-90", "kind": "answer", "evidence": E},
                            {"id": f"not_related:{E}", "label": "Not the same", "kind": "answer", "evidence": E}] + BESIDE
    else:
        want = _rec_link() + DECISIONS + [{"id": f"link:{E}", "label": "Link", "kind": "answer", "evidence": E},
                                          {"id": f"not_related:{E}", "label": "Not related", "kind": "answer", "evidence": E}] + BESIDE
    assert _current_options(conn, cfg, "t:12") == want


def test_options_of_the_four_other_kinds_on_one_card_staged_or_not(conn, cfg):
    _tasks(conn, CARD, OTHER, 56, 78, 90)
    Es = [relations.suggest(conn, "part_of", CARD, OTHER, "w", "thread"), relations.suggest(conn, "part_of", 56, CARD, "w", "thread"),
          relations.suggest(conn, "waits_on", CARD, 78, "w", "thread"), relations.suggest(conn, "same_as", CARD, 90, "w", "thread")]
    conn.commit()
    e1, e2, e3, e4 = Es
    begin(conn, cfg)

    def want(staged):
        s = {"staged": True} if staged else {}
        return DECISIONS + [
            dict({"id": f"link:{e1}", "label": "Link", "kind": "answer", "evidence": e1}, **s),
            dict({"id": f"not_related:{e1}", "label": "Not related", "kind": "answer", "evidence": e1}, **s),
            {"id": f"link:{e2}", "label": "Link", "kind": "answer", "evidence": e2},
            {"id": f"not_related:{e2}", "label": "Not related", "kind": "answer", "evidence": e2},
            {"id": f"link:{e3}", "label": "Link", "kind": "answer", "evidence": e3},
            {"id": f"not_related:{e3}", "label": "Not related", "kind": "answer", "evidence": e3},
            {"id": f"merge:{e4}", "label": "Merge into Task-90", "kind": "answer", "evidence": e4},
            {"id": f"not_related:{e4}", "label": "Not the same", "kind": "answer", "evidence": e4}] + BESIDE
    assert _current_options(conn, cfg, "t:12") == want(False)
    dec(conn, cfg, "t:12", f"link:{e1}")
    assert _current_options(conn, cfg, "t:12") == want(True)


def test_an_item_with_no_suggestion_has_todays_options(conn, cfg):
    mk(conn, CARD, name=NAMES[CARD])                       # new and never reviewed: on Review with no suggestion
    begin(conn, cfg)
    assert _current_options(conn, cfg, "t:12") == [{"id": "rec", "label": "Keep it", "kind": "rec", "key": "a"}] + DECISIONS + BESIDE


def test_a_suggested_answer_that_links_and_keeps_never_also_dismisses(conn, cfg):
    """`recommend`'s link_keep stages the link, then Keep through `review_pass._stage_many` against the tray the link left:
    the link row answers the suggestion, so Keep puts no dismissal beside it."""
    E = _world(conn, "part_of")
    conn.execute("UPDATE tasks SET last_reviewed_at = NULL WHERE id = ?", (CARD,))      # new as well: the rest is answered Keep
    conn.commit()
    v = begin(conn, cfg)
    e = v["current"] if v["cursor_key"] == "t:12" else P.entry(conn, cfg, D, "t:12")
    rec = (e.get("item") or e).get("recommendation") if "recommendation" not in e else e["recommendation"]
    assert rec["answer"] == "link_keep" and rec["steps"] == [f"link:{E}", "keep"]
    P.decide(conn, cfg, D, view(conn, cfg)["id"], "t:12", "rec", args={"steps": rec["steps"]}, origin="page", by=BY)
    conn.commit()
    assert [(k, e["op"], m["decides"]) for k, e, m in rows_of(conn, E)] == [("rel:12:part_of:34", "link", None)]
    assert [k for k, _, m in rows(conn) if m["decides"] == "t:12"] == ["12"]
