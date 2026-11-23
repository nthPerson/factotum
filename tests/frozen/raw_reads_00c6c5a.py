# The three reads of Review's pass tables outside review_pass, as they were at 00c6c5a: review_mcp's `_waiting` and `_arrived` and
# aloud/turns.py's `group_ids`, before stage 1 of the assistant moved them onto the walk. Frozen: never edited (each function below is
# checked against git by tests/test_review_walk_parity.py). `as_old` points the live names at them, so the old world reads its own tables.
"""The functions are copied verbatim; the names they read are bound at the end of the file to today's modules, looked up at
call time (`review_pass` is whatever `factotum.review_pass` is then: the frozen pass under `as_old`)."""
import json
import sys


def _waiting(w, v: dict) -> dict:
    """What waits besides this review: tray rows staged before the pass began, and batches from Claude (`proposals`)
    not applied or dismissed, which a spoken Apply never applies."""
    started = (w.execute("SELECT started_at FROM review_passes WHERE id = ?", (v["id"],)).fetchone() or [""])[0] or ""
    entries = sum(1 for _, _, m in tray.read(w)["entries"] if str((m or {}).get("updated_at") or "") <= started)
    props = w.execute("SELECT COUNT(*) FROM proposals WHERE applied_at IS NULL AND dismissed_at IS NULL").fetchone()[0]
    says = []
    if entries:
        says.append(SAID["waiting_entries_one"] if entries == 1 else SAID["waiting_entries_n"].format(N=_N(entries)))
    if props:
        says.append(SAID["waiting_props_one"] if props == 1 else SAID["waiting_props_n"].format(N=_N(props)))
    return {"entries": entries, "proposals": props, "say": _join(*says)}


def _arrived(w, pass_id: int, key: str, driver: str) -> bool:
    """Whether the item came in front in this pass and this driver read it out (`review_pass.seen`'s `said`)."""
    r = w.execute("SELECT arrived_at FROM review_pass_items WHERE pass_id = ? AND key = ?", (pass_id, key)).fetchone()
    return bool(r and r[0]) and key in review_pass.said_by(review_pass.live(w) or {}, driver)


def group_ids(conn, front) -> list[int]:
    """The task ids of the group `front` names, as the live pass holds them (`review_pass_items.members_json`); [] for any other
    front, no live pass or unreadable members. The one reading of "a member of the group in front" (the aloud server's front
    check, the claim check's tray read). Reads only."""
    if not (isinstance(front, str) and front.startswith("g:")):
        return []
    p = review_pass.live(conn)
    r = conn.execute("SELECT members_json FROM review_pass_items WHERE pass_id = ? AND key = ?", (p["id"], front)).fetchone() if p else None
    try:
        ids = json.loads(r[0] or "[]") if r else []
    except ValueError:
        return []
    return [i for i in ids if type(i) is int] if isinstance(ids, list) else []


# --- the names the functions read (not frozen text): today's modules, at call time ---------------------------------

class _Late:
    """A module looked up in sys.modules at each attribute read."""

    def __init__(self, name):
        self._name = name

    def __getattr__(self, attr):
        return getattr(sys.modules[self._name], attr)


review_pass = _Late("factotum.review_pass")
tray = _Late("factotum.tray")
_review_mcp = _Late("factotum.review_mcp")


class _Said(dict):
    """review_mcp.SAID, read at call time."""

    def __getitem__(self, k):
        return _review_mcp.SAID[k]


SAID = _Said()


def _N(n):
    return _review_mcp._N(n)


def _join(*says):
    return _review_mcp._join(*says)


FROZEN = ("_waiting", "_arrived", "group_ids")
