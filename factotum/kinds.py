"""Every kind of walk, registered (the assistant, stage 2; carried item 6). `import factotum.walk` alone registers no
kind, so a process that reads a walk row of a kind nobody imported got `UnknownKind`. Importing this module registers
Review's (`review_pass.REVIEW`) and a session's two (`session_walks.LIST`, `ONE`), and every entry point imports it: the
API, the MCP server, the aloud session, turns and assistant, and the command line.

`register` is idempotent for the same object and refuses another object under a taken name, so importing this module
twice, or `review_pass` before it, is safe. Nothing imports this module but the entry points and `stats.py`, whose Rhythm panel reads the walks table in SQL (no cycle: it imports
`review_pass` and `session_walks`, and neither of them, nor anything they import, imports it)."""
from __future__ import annotations

from . import review_pass, session_walks, walk

NAMES = ("review", "list", "one")
_OWN = {"review": review_pass.REVIEW, "list": session_walks.LIST, "one": session_walks.ONE}

for _name in NAMES:
    walk.register(_OWN[_name])


def loaded() -> tuple[str, ...]:
    """The names of the kinds this module registers that are registered now as these very objects, in NAMES' order."""
    return tuple(n for n in NAMES if walk.KINDS.get(n) is _OWN[n])
