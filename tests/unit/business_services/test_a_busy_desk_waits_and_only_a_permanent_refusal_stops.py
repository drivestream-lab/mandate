"""A busy desk or a failing git command never ends the item: the step waits for the desk and,
past the wait, the run is retried. Only a permanent refusal is a stop (ER-09)."""

import asyncio
from types import SimpleNamespace
from typing import Any, cast

import pytest

from src.business_services.lane.lane_service import DeskNotFreeError, LaneService
from src.engine.fleet.desk_rules import DeskRefusalType, DeskRefusedError
from src.infra_services.desk_service import DeskError

pytestmark = pytest.mark.req("REQ-23")

_TRANSIENT = {DeskRefusalType.DESK_BUSY}


@pytest.mark.parametrize("refusal", list(DeskRefusalType))
def test_each_refusal_is_named_transient_or_permanent(refusal: DeskRefusalType) -> None:
    assert refusal.transient is (refusal in _TRANSIENT)


def test_a_git_failure_is_transient_and_a_missing_configuration_is_not() -> None:
    assert DeskError("git fetch failed: x").transient
    assert not DeskError("desks are not configured", transient=False).transient


class _Desks:
    def __init__(self, failures: list[Exception]) -> None:
        self.failures = failures
        self.calls = 0

    async def prepare_node_desk(self, *_args: object) -> object:
        self.calls += 1
        if self.failures:
            raise self.failures.pop(0)
        return SimpleNamespace(kind=None, branch="b", path="p")


def _service(desks: _Desks, wait: int) -> LaneService:
    service = object.__new__(LaneService)
    stub = cast("Any", service)
    stub._forge_github = SimpleNamespace(installation_token=lambda: _token(), owner="o")
    stub._prepares = asyncio.Lock()
    stub._desks = desks
    stub._settings = SimpleNamespace(
        desk_wait_seconds=wait, desk_retry_seconds=0.01, base_branch="develop"
    )
    return service


async def _token() -> str:
    return "t"


def _state() -> Any:
    return SimpleNamespace(
        node="n", kind="k", initiative_id="i", programme="p", meta_repo="m", branch="b"
    )


def _pin() -> Any:
    return SimpleNamespace(contract=None, workflow=None)


async def test_a_busy_desk_is_waited_for_then_prepared() -> None:
    busy = DeskRefusedError(DeskRefusalType.DESK_BUSY, "changes")
    desks = _Desks([busy, DeskError("git fetch failed: x")])
    service = _service(desks, wait=5)
    desk = await cast("Any", service)._desk_when_free(_pin(), _state())
    assert desk is not None and desks.calls == 3


async def test_a_desk_that_stays_busy_retries_the_run_and_never_stops_the_item() -> None:
    busy = DeskRefusedError(DeskRefusalType.DESK_BUSY, "changes")
    service = _service(_Desks([busy] * 1000), wait=0)
    with pytest.raises(DeskNotFreeError):
        await cast("Any", service)._desk_when_free(_pin(), _state())


async def test_a_permanent_refusal_is_raised_at_once() -> None:
    bad = DeskRefusedError(DeskRefusalType.BAD_BRANCH, "no")
    desks = _Desks([bad])
    with pytest.raises(DeskRefusedError):
        await cast("Any", _service(desks, wait=5))._desk_when_free(_pin(), _state())
    assert desks.calls == 1
