"""What is asked before it is staged (the assistant, stage 2, design §6.3, "Confirmation, graded by what can be taken
back"): one pure function of its arguments, `needs_ask`. Reading, listing and moving a cursor are never asked; a staged
change on a heard focus is staged at once and read back ("undo" takes it back); a change on a focus not yet heard is not
staged: the line is read and the change asked; a close (done, drop, dismiss, merge) is asked first when it was heard
loosely or quietly, and always when the focus came by a name, by the model or by a choice. A compound "<change> the <nth>
one" always asks, whatever the change (design §5.5's Change row: "A compound ("drop the second one") moves the focus to the
second, reads its line and asks the change"; decision 6: "A compound "<change> the <nth> one" always asks"). A change this
table does not know is refused loudly (ValueError), never staged at once."""
from __future__ import annotations

from .focus import HOWS

CLOSES = ("done", "drop", "dismiss", "merge")
# Every other change a voice may stage on the focus: the fast path's (`match.CHANGES`), the session walks' options
# (`session_walks.OFFERS`) and the editor's keys through `focus_edit` ("edit", "waiting_on"); since the plan by voice (stage 3,
# 2026-11-28) the fast path's plan ("plan it for Friday") and its clear ("clear the plan"), asked as any change that is no close.
OTHERS = ("keep", "later", "move", "meant", "firm", "not_firm", "pin", "unpin", "remind", "project", "note", "reopen",
          "longterm", "not_longterm", "undecide", "edit", "waiting_on", "plan", "clear_plan")
CHANGES = CLOSES + OTHERS
ASKED_HOWS = ("named", "model", "choice")        # a focus that came by a name, by the model or by a choice: a close is asked
ASKS = ("unheard", "close")


def needs_ask(change: str, focus_how: str | None, heard: bool, loose_or_quiet: bool, *, compound: bool = False) -> str | None:
    """"unheard" when the focus's line was not heard (read it, then ask the change), and for EVERY change said as a
    compound ("drop the second one", "pin the second one": the focus moves to that task, its line is read and the change
    asked, whatever `heard`, `focus_how` and `loose_or_quiet` are; design §5.5, decision 6); "close" for a close (CLOSES)
    heard loosely or quietly, or on a focus that came `named`, by the `model` or by a `choice`; None: stage at once. `focus_how` is one of `focus.HOWS` or None (no recorded how); `heard`, `loose_or_quiet` and `compound` are
    bools. ValueError for a change not in CHANGES, a how not in HOWS, or a flag that is not a bool."""
    if not isinstance(change, str) or change not in CHANGES:
        raise ValueError(f"unknown change {str(change)[:20]!r}")
    if focus_how is not None and focus_how not in HOWS:
        raise ValueError(f"unknown focus how {str(focus_how)[:20]!r}")
    for name, v in (("heard", heard), ("loose_or_quiet", loose_or_quiet), ("compound", compound)):
        if type(v) is not bool:
            raise ValueError(f"{name} is True or False")
    if compound or not heard:
        return "unheard"
    if change in CLOSES and (loose_or_quiet or focus_how in ASKED_HOWS):
        return "close"
    return None
