"""A busy desk waits while another step can still legitimately hold it; past that bound, or on a
permanent refusal, the step stops (the rule is pure; the service only sleeps and asks again)."""

import pytest

from src.engine.fleet.desk_rules import (
    DeskRefusalType,
    DeskWaitType,
    desk_wait_decision,
)
from src.infra_services.desk_service import DeskError

pytestmark = pytest.mark.req("REQ-23")

_LIMIT = 3_900.0


@pytest.mark.parametrize("refusal", list(DeskRefusalType))
def test_each_refusal_is_named_transient_or_permanent(refusal: DeskRefusalType) -> None:
    assert refusal.transient is (refusal is DeskRefusalType.DESK_BUSY)


def test_a_git_failure_is_transient_and_a_missing_configuration_is_not() -> None:
    assert DeskError("git fetch failed: x").transient
    assert not DeskError("desks are not configured", transient=False).transient


def test_a_busy_desk_within_the_bound_waits() -> None:
    assert desk_wait_decision(True, 0, _LIMIT) is DeskWaitType.WAIT
    assert desk_wait_decision(True, _LIMIT - 1, _LIMIT) is DeskWaitType.WAIT


def test_a_transient_git_error_waits_the_same_way() -> None:
    transient = DeskError("git fetch failed: x").transient
    assert desk_wait_decision(transient, 10, _LIMIT) is DeskWaitType.WAIT


def test_a_desk_busy_past_the_bound_stops_with_the_busy_reason() -> None:
    assert desk_wait_decision(True, _LIMIT, _LIMIT) is DeskWaitType.STOP_BUSY


@pytest.mark.parametrize("waited", [0, _LIMIT * 2])
def test_a_permanent_refusal_stops_at_once(waited: float) -> None:
    permanent = DeskRefusalType.BAD_BRANCH.transient
    assert desk_wait_decision(permanent, waited, _LIMIT) is DeskWaitType.STOP_REFUSED
