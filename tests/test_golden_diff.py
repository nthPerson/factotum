"""The mechanical diff of two golden recordings (tests/golden_diff.py): every kind of difference named with its step and
path, the SAME markers of a golden file put back as review_parity.load_golden does, and the real golden files against
themselves and against a copy with one value changed."""
import copy
import json

import pytest

from golden_diff import MISSING, SAME, diff, lines_of, outside

import review_parity
import review_said


def _s(n, call="say typed 'keep'", **kw) -> dict:
    return dict({"n": n, "call": call, "status": 200, "answer": {"row": {"id": 1, "name": "Sort"}, "reply": ["Kept."]}}, **kw)


def test_diff_names_every_path_and_outside_keeps_what_no_rule_allows():
    old = [_s(1), _s(2, call="consumer fetch_item"), _s(3)]
    new = copy.deepcopy(old)
    new[1]["call"] = "consumer item"                                    # a renamed call (made-up names)
    new[0]["answer"]["row"]["walk_id"] = 7                              # a key added under answer.row
    new[2]["answer"]["reply"][0] = "Kept it."                           # a changed reply text
    d = diff(old, new)
    assert sorted(d) == sorted([(1, "say typed 'keep'", "answer.row.walk_id", MISSING, 7),
                                (2, "consumer fetch_item", "call", "consumer fetch_item", "consumer item"),
                                (3, "say typed 'keep'", "answer.reply[0]", "Kept.", "Kept it.")])

    def allow_rename_and_row(n, call, path, a, b):
        return (path == "call" and a.replace("fetch_", "") == b) or (path.startswith("answer.row.") and a == MISSING)
    assert outside(d, allow_rename_and_row) == [(3, "say typed 'keep'", "answer.reply[0]", "Kept.", "Kept it.")]
    assert outside(d, lambda *x: True) == [] and outside(d, lambda *x: False) == d


@pytest.mark.parametrize("change, want", [
    (lambda s: s["answer"]["row"].pop("name"), [("answer.row.name", "Sort", MISSING)]),                          # removed
    (lambda s: s["answer"]["row"].update(name="Sorted"), [("answer.row.name", "Sort", "Sorted")]),                # changed at depth
    (lambda s: s["answer"]["row"].update(name={"a": [1, 2]}), [("answer.row.name", "Sort", {"a": [1, 2]})]),      # a leaf made a tree
    (lambda s: s["answer"]["reply"].append("More."), [("answer.reply[1]", MISSING, "More.")]),                    # a list longer
    (lambda s: s["answer"]["reply"].clear(), [("answer.reply[0]", "Kept.", MISSING)]),                            # a list shorter
    (lambda s: s["answer"].update(reply=["Two.", "Kept."]), [("answer.reply[0]", "Kept.", "Two."), ("answer.reply[1]", MISSING, "Kept.")]),
    (lambda s: s.update(status=True), [("status", 200, True)]),                                                   # a type, not a value
    (lambda s: s["answer"]["row"].update(id=1.0), [("answer.row.id", 1, 1.0)]),
    (lambda s: s.update(answer=None), [("answer", {"row": {"id": 1, "name": "Sort"}, "reply": ["Kept."]}, None)]),
])
def test_each_kind_of_difference_has_its_path(change, want):
    old = [_s(1), _s(2)]
    new = copy.deepcopy(old)
    change(new[1])
    assert diff(old, new) == [(2, "say typed 'keep'", p, a, b) for p, a, b in want]


def test_paths_are_written_as_the_docstring_says():
    old = [{"n": 1, "call": "x", "claude": {"sentences": ["a", "b", "c"]}, "tables": {"tray": [{"entry": {"op": "keep"}}]}}]
    new = [{"n": 1, "call": "y", "claude": {"sentences": ["a", "b", "C"]}, "tables": {"tray": [{"entry": {"op": "drop"}}]}}]
    assert [d[2] for d in diff(old, new)] == ["call", "claude.sentences[2]", "tables.tray[0].entry.op"]
    assert all(not d[2].startswith(".") for d in diff(old, new)) and all(d[:2] == (1, "x") for d in diff(old, new))


def test_a_reordered_list_differs_at_each_place_it_moved():
    old = [_s(1, answer={"reply": ["a", "b", "c"]})]
    new = [_s(1, answer={"reply": ["c", "a", "b"]})]
    assert [x[2:] for x in diff(old, new)] == [("answer.reply[0]", "a", "c"), ("answer.reply[1]", "b", "a"), ("answer.reply[2]", "c", "b")]


def test_a_step_only_in_one_recording():
    a, b, c = _s(1), _s(2), _s(3, call="stop")
    assert diff([a, b, c], [a, b]) == [(3, "stop", "<step>", c, MISSING)]
    assert diff([a, b], [a, b, c]) == [(3, "stop", "<step>", MISSING, c)]
    assert diff([], []) == [] and diff([a], [a]) == []


def _file(steps) -> str:
    return "\n".join(json.dumps(x) for x in [{"recorded_at": "x", "steps": len(steps)}] + steps) + "\n"


def test_lines_of_puts_the_same_markers_back():
    """A SAME at the top of a step (review_said.json's tray) or inside its tables (review_walk.json, as load_golden reads it)
    is the step before's value; a run of them reaches back to the last value written."""
    steps = [{"n": 1, "tray": [["1", "keep"]], "tables": {"tray": [1], "tasks": [{"id": 1}]}},
             {"n": 2, "tray": SAME, "tables": {"tray": SAME, "tasks": [{"id": 2}]}},
             {"n": 3, "tray": SAME, "tables": {"tray": [3], "tasks": SAME}}]
    got = lines_of(_file(steps))
    assert got == [{"n": 1, "tray": [["1", "keep"]], "tables": {"tray": [1], "tasks": [{"id": 1}]}},
                   {"n": 2, "tray": [["1", "keep"]], "tables": {"tray": [1], "tasks": [{"id": 2}]}},
                   {"n": 3, "tray": [["1", "keep"]], "tables": {"tray": [3], "tasks": [{"id": 2}]}}]
    assert diff(got, lines_of(_file(steps))) == []


def _deep_str(x, path=""):
    """(container, key, path) of the first string leaf at least three levels down in `x`, keys in sorted order, or None."""
    items = sorted(x.items()) if isinstance(x, dict) else list(enumerate(x)) if isinstance(x, list) else []
    for k, v in items:
        p = f"{path}[{k}]" if isinstance(k, int) else (f"{path}.{k}" if path else k)
        if isinstance(v, str) and p.count(".") + p.count("[") >= 3:
            return x, k, p
        r = _deep_str(v, p)
        if r:
            return r
    return None


@pytest.mark.parametrize("path", [review_parity.GOLDEN, review_said.GOLDEN_SAID], ids=["review_walk", "review_said"])
def test_the_real_golden_files(path):
    """Each real golden file against itself: no difference; against a copy with one string changed deep inside a step in
    its second half: exactly that one, with the step's number and call and the value's whole path."""
    text = path.read_text(encoding="utf-8")
    lines = lines_of(text)
    assert len(lines) == json.loads(text.split("\n", 1)[0])["steps"] and SAME not in json.dumps(lines)
    assert lines == (review_parity.load_golden() if path == review_parity.GOLDEN else review_said.load_said())["lines"]
    assert diff(lines, lines_of(text)) == []
    other = [copy.deepcopy(x) for x in lines]                          # step by step: a SAME put back is the step before's object
    k = next(i for i in range(len(other) // 2, len(other)) if _deep_str(other[i]))
    box, key, where = _deep_str(other[k])
    was = box[key]
    box[key] = was + " (changed)"
    assert diff(lines, other) == [(lines[k]["n"], lines[k]["call"], where, was, was + " (changed)")]
