"""When a step is at rest for its watchdog (WCH-01, MAN-611): no turn in progress, even while the
run record stays open for Paperclip's same-run disposition recovery."""

from datetime import UTC, datetime, timedelta

import pytest

from src.engine.routing.watch_rules import turn_in_progress, watchdog_instructions
from src.models.paperclip_models import RunEvent

_T0 = datetime(2026, 12, 9, 13, 23, 52, tzinfo=UTC)


def _event(seq: int, seconds: float, kind: str) -> RunEvent:
    return RunEvent(seq=seq, event_type=kind, created_at=_T0 + timedelta(seconds=seconds))


# The run on MAN-611: a turn, its completion, recovery, then a second turn (13:24:35).
_RUN = [
    _event(2, 0.1, "lifecycle"),
    _event(35, 2.3, "turn.submitted"),
    _event(39, 2.3, "turn.started"),
    _event(43, 2.3, "turn.accepted"),
    _event(117, 11.4, "turn.completed"),
    _event(124, 12.7, "lifecycle"),
    _event(159, 43.8, "turn.submitted"),
    _event(164, 45.2, "turn.started"),
    _event(176, 50.8, "turn.cancelled"),
]


@pytest.mark.req("WCH-01")
def test_a_completed_turn_is_at_rest_though_the_run_is_open() -> None:
    assert turn_in_progress(_RUN, _T0 + timedelta(seconds=5))
    assert not turn_in_progress(_RUN, _T0 + timedelta(seconds=28.5)), "MAN-611's trigger"
    assert turn_in_progress(_RUN, _T0 + timedelta(seconds=46))
    assert not turn_in_progress(_RUN)
    assert not turn_in_progress([])


def test_the_watchdog_wakes_the_assignee_and_never_does_the_work() -> None:
    text = watchdog_instructions("INIT-X-1", "write-outline", "MAN-9")
    assert "MAN-9" in text and "Never do the step's work" in text
