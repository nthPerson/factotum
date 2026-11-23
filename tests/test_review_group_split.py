"""How alike new tasks of one recording are split into groups (the whole-stage fix pass of the assistant, stage 1): pinned
through Review's facade on a real database, so a change to the split in `walk.plan` (more groups than needed, smaller
ones, another order or other keys) fails here. It pins what 00c6c5a did and the walk engine still does: the fewest
groups of at most `GROUP_MAX` (`ceil(n / GROUP_MAX)`), as even as the count allows (`ceil(n / groups)` each, the last
one what is left), members in due order then by id, the first group keyed `g:rec:<id>`, the next `…:2`, `…:3`, in that
order on the list. Reads only the View, so it runs unchanged on the deployed code's tables."""
import pytest

from test_review_groups import keys, new
from test_review_pass import begin

from factotum import review_pass as P

REC = "of_big"


def groups(v):
    """(key, [member ids]) of every group on the list, in list order."""
    return [(r["key"], [int(m["key"][2:]) for m in r["members"]]) for r in v["list"] if r["key"].startswith("g:")]


def test_group_max_is_eight():
    assert (P.GROUP_MIN, P.GROUP_MAX) == (2, 8)


@pytest.mark.parametrize("n, sizes", [
    (2, [2]),            # the smallest group
    (8, [8]),            # exactly GROUP_MAX: one group, never 4 + 4
    (9, [5, 4]),         # GROUP_MAX + 1: two, as even as can be
    (11, [6, 5]),
    (16, [8, 8]),        # twice GROUP_MAX: two full groups, never 6 + 6 + 4
    (17, [6, 6, 5]),     # one more: three
], ids=lambda x: str(x) if isinstance(x, int) else "+".join(map(str, x)))
def test_alike_new_tasks_of_one_recording_split_into_the_fewest_even_groups(conn, cfg, n, sizes):
    ids = list(range(10, 10 + n))
    for i in ids:
        new(conn, i, rec=REC)
    v = begin(conn, cfg)
    want_keys = [f"g:rec:{REC}"] + [f"g:rec:{REC}:{j}" for j in range(2, len(sizes) + 1)]
    assert keys(v) == want_keys                                   # nothing but the groups, in key order
    got = groups(v)
    assert [k for k, _ in got] == want_keys
    assert [len(m) for _, m in got] == sizes
    assert [m for _, m in got] == [ids[sum(sizes[:j]):sum(sizes[:j + 1])] for j in range(len(sizes))]   # by id when no due
    assert v["cursor_key"] == want_keys[0]


def test_members_are_split_in_due_order_then_by_id(conn, cfg):
    """Nine tasks, three with a soft date ahead: the split takes them in due order (dated first, soonest first), then by id,
    so the dated ones lead the first group whatever their ids."""
    dues = {17: "2026-12-05", 12: "2026-12-10", 18: "2026-12-01"}
    for i in range(10, 19):
        new(conn, i, rec=REC, **({"due": dues[i]} if i in dues else {}))
    v = begin(conn, cfg)
    assert groups(v) == [(f"g:rec:{REC}", [18, 17, 12, 10, 11]), (f"g:rec:{REC}:2", [13, 14, 15, 16])]


def test_two_recordings_each_split_on_their_own(conn, cfg):
    """Eight of one recording and nine of another: one group of eight, and five plus four, each keyed by its own recording."""
    for i in range(10, 18):
        new(conn, i, rec="of_one")
    for i in range(30, 39):
        new(conn, i, rec="of_two")
    v = begin(conn, cfg)
    got = dict(groups(v))
    assert got == {"g:rec:of_one": list(range(10, 18)), "g:rec:of_two": list(range(30, 35)), "g:rec:of_two:2": list(range(35, 39))}
    assert set(keys(v)) == set(got)
