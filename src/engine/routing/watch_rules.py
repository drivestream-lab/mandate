"""A step's watchdog and when its step is at rest (WCH-01, ADR-006, D26). Pure.

At rest, as Paperclip's watchdog reads it on the pinned build (MAN-611, 9 Dec 2026): no agent turn
is in progress on the step. A run whose provider turn has completed without the agent finishing
or blocking the step is at rest even while its run record is still open: Paperclip keeps the run
open for its same-run disposition recovery, and the watchdog may fire in that window. A turn in
progress (submitted, started or accepted, and not yet completed or cancelled) is live, and the
watchdog never fires then.
"""

from collections.abc import Iterable
from datetime import datetime

from src.models.paperclip_models import RunEvent

_TURN_OPEN = frozenset({"turn.submitted", "turn.started", "turn.accepted"})
_TURN_CLOSED = frozenset({"turn.completed", "turn.cancelled", "turn.failed"})


def turn_in_progress(events: Iterable[RunEvent], at: datetime | None = None) -> bool:
    """Whether a turn of the run was in progress at `at` (now, when None)."""
    state = False
    for event in sorted(events, key=lambda e: e.seq):
        if at is not None and event.created_at > at:
            break
        if event.event_type in _TURN_OPEN:
            state = True
        elif event.event_type in _TURN_CLOSED:
            state = False
    return state


def watchdog_instructions(initiative: str, node: str, identifier: str) -> str:
    return "\n".join(
        [
            f"Watch step {identifier} ({node}) of {initiative}. When it is at rest, neither "
            "handed off nor blocked, read its last comments and runs and wake its assignee once "
            "with a comment that names what is missing: the handoff, a block on its questions, "
            "or a plain statement of what blocks it.",
            "Never do the step's work, never answer for an owner and never finish or cancel the "
            "step: Mandate closes it after the handoff.",
        ]
    )
