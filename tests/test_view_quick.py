"""The assistant, stage 3, Task 1: the `quick` view, the working list's tasks by size (XS, S, M, L) then importance, for
"which of these is quick" on the model's path (Planner's call 9). It needs `within_ids` (a list Python holds)."""
from zoneinfo import ZoneInfo

import pytest

from factotum import review_mcp, spoken, views
from test_views import D, mk, run
from test_spoken_views import FORBID

T = spoken.TEMPLATES


def test_quick_orders_by_size_then_importance(conn, cfg):
    big = mk(conn, cfg, "Write the long report", effort="L")
    med = mk(conn, cfg, "Sort the shelf", effort="M")
    xs_plain = mk(conn, cfg, "Text Sam back", effort="XS")
    small = mk(conn, cfg, "File the form", effort="S")
    xs_top = mk(conn, cfg, "Pay the fee", effort="XS", top_rank=1)
    outside = mk(conn, cfg, "Not in the list", effort="XS")
    conn.commit()
    ids = [big, med, xs_plain, small, xs_top]
    r = run(conn, cfg, "quick", within_ids=ids)
    assert [int(k[2:]) for k in r["keys"]] == [xs_top, xs_plain, small, med, big]
    assert outside not in [int(k[2:]) for k in r["keys"]] and r["total"] == 5 and r["left_out"] == {}
    assert views.VIEWS["quick"] == {"shape": "pick", "needs": (), "takes": ()} and "quick" in views.NAMES


def test_quick_leaves_out_the_unsized_and_counts_them(conn, cfg):
    a = mk(conn, cfg, "Sized one", effort="S")
    b = mk(conn, cfg, "No size here")
    c = mk(conn, cfg, "A size nobody configured", effort="Huge")
    conn.commit()
    r = run(conn, cfg, "quick", within_ids=[a, b, c])
    assert [int(k[2:]) for k in r["keys"]] == [a] and r["left_out"] == {"unsized": [b, c]}
    r = run(conn, cfg, "quick", within_ids=[b, c], keep_rows=True)
    assert r["keys"] == [] and r["left_out"] == {"unsized": [b, c]}
    said = spoken.view_words(r, r["rows"], D, r["names"], tz=ZoneInfo("America/Los_Angeles"))["say"]
    assert said.startswith(T["v_none_quick"]) and T["v_none_quick"] == "None of these has a size yet."


def test_quick_needs_within_ids(conn, cfg):
    with pytest.raises(ValueError, match="no_list"):
        views.run(conn, cfg, "quick", {})
    assert views.resolve(conn, cfg, "quick", {"minutes": "ten"}) == views.Resolved("quick", {}, {}, None, None)
    assert "no_list" in views.PROBLEMS
    assert spoken.problem_words("quick", "no_list") == "There is no list to pick from yet. Ask for one first."
    assert run(conn, cfg, "quick", within_ids=[])["keys"] == []


def test_the_quick_words_pass_the_spoken_checks(conn, cfg):
    new = {k: v for k, v in T.items() if k in ("v_none_quick", "v_h_quick", "v_no_list_quick")}
    assert len(new) == 3
    for k, v in list(new.items()) + [("problem", spoken.problem_words("quick", "no_list"))]:
        assert v and not spoken.FORBIDDEN.search(v) and not FORBID.search(v.format(n="Two")), k
        assert review_mcp.speakable(v.format(n="Two")) == v.format(n="Two"), k
        assert not any(m in v for m in (":", ";", " - ", "—", "“", "”", '"')), k
    ids = [mk(conn, cfg, f"Quick thing {i}", effort=e) for i, e in enumerate(("XS", "S", "M", "L", None, None))]
    conn.commit()
    r = run(conn, cfg, "quick", within_ids=ids, keep_rows=True)
    for shape in ("pick", "list"):
        for start in (0, 1, 4):
            s = spoken.view_words(r, r["rows"], D, r["names"], start=start, shape=shape, tz=ZoneInfo("America/Los_Angeles"))["say"]
            assert s and not FORBID.search(s) and review_mcp.speakable(s) == s, (shape, start, s)
