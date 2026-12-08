"""Journeys: the desk holds another branch's leftover work (real git). Within the wait the item
waits on the workflow's timer and, once the desk is freed, the walk carries on; past the limit the
item stops with the named reason for a person. The limit is shortened for the run through the
lane's own settings (one block attempt, a short block timeout and margin)."""

import asyncio
import base64
import os
import re
import subprocess
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
import pytest_asyncio

from src.models.lane_models import LaneStatusType
from tests.journeys.assignment_watch.support import META_REPO
from tests.journeys.journey_support import AppCredentials
from tests.journeys.walk_the_pm_lane.assembly import make_worker
from tests.journeys.walk_the_pm_lane.conftest import BUSY_TIMES, Lane
from tests.journeys.walk_the_pm_lane.support import start, stored, until

pytestmark = [pytest.mark.req("REQ-23"), pytest.mark.gate_app_only]


@pytest_asyncio.fixture
async def busy_desk(busy_lane: Lane) -> AsyncIterator[Path]:
    """The path of the meta desk; whatever the journey left on it is cleaned afterwards."""
    path = busy_lane.desk_root / busy_lane.slug / META_REPO
    try:
        yield path
    finally:
        _free(path)


def _git(cwd: Path, *args: str, token: str | None = None) -> None:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    if token:
        basic = base64.b64encode(f"x-access-token:{token}".encode()).decode()
        env.update(
            GIT_CONFIG_COUNT="1",
            GIT_CONFIG_KEY_0="http.extraHeader",
            GIT_CONFIG_VALUE_0=f"Authorization: Basic {basic}",
        )
    subprocess.run(["git", *args], cwd=cwd, env=env, check=True, capture_output=True, timeout=120)


def _make_busy(desk_path: Path, token: str) -> None:
    """The desk holds leftover work on a branch that is not the item's: real git, real files."""
    if not (desk_path / ".git").exists():
        desk_path.mkdir(parents=True, exist_ok=True)
        url = f"https://github.com/drivestream-lab/{META_REPO}.git"
        _git(desk_path.parent, "clone", url, desk_path.name, token=token)
    _git(desk_path, "checkout", "-B", "leftover-from-another-step")
    (desk_path / "leftover.txt").write_text("another step's work, not yet committed\n")


def _free(desk_path: Path) -> None:
    if (desk_path / ".git").exists():
        _git(desk_path, "clean", "-fdx")


async def _a_block_came_back_busy(lane: Lane, item: str) -> None:
    """The workflow's own history holds a LANE_RUN_BLOCK result with `desk_busy` set: a busy wait
    really happened before the desk is freed. Fails when none shows within a bounded time."""
    handle = lane.client.get_workflow_handle(f"lane-{item}")
    deadline = asyncio.get_running_loop().time() + 60
    while asyncio.get_running_loop().time() < deadline:
        history = await handle.fetch_history()
        for event in history.events:
            if not event.HasField("activity_task_completed_event_attributes"):
                continue
            for payload in event.activity_task_completed_event_attributes.result.payloads:
                if re.search(rb'"desk_busy"\s*:\s*"', payload.data):
                    return
        await asyncio.sleep(2)
    raise AssertionError("no LANE_RUN_BLOCK result with desk_busy set appeared in 60 s")


async def test_a_desk_freed_within_the_wait_lets_the_walk_carry_on(
    busy_lane: Lane, busy_desk: Path, test_app_credentials: AppCredentials
) -> None:
    desk_path = busy_desk
    _make_busy(desk_path, test_app_credentials.installation_token((META_REPO,)))
    async with make_worker(busy_lane.client, busy_lane.queue, busy_lane.service):
        item = await start(busy_lane)
        await asyncio.sleep(20)  # several busy retries (the pause doubles from 2 s to 4 s)
        waiting = await stored(busy_lane, item)
        assert waiting is not None and waiting.status is LaneStatusType.RUNNING, waiting
        assert waiting.visits == {} and waiting.node == "write-outline", waiting
        await _a_block_came_back_busy(busy_lane, item)
        _free(desk_path)
        deadline = asyncio.get_running_loop().time() + 240
        node = None
        while asyncio.get_running_loop().time() < deadline:
            state = await stored(busy_lane, item)
            assert state is not None and state.status is LaneStatusType.RUNNING, state
            if state.visits.get("write-outline"):
                node = state.node
                break
            await asyncio.sleep(2)
    assert node is not None, "the walk never ran write-outline once the desk was free"


async def test_a_desk_that_stays_busy_past_the_limit_stops_the_item_with_the_named_reason(
    busy_lane: Lane, busy_desk: Path, test_app_credentials: AppCredentials
) -> None:
    desk_path = busy_desk
    _make_busy(desk_path, test_app_credentials.installation_token((META_REPO,)))
    async with make_worker(busy_lane.client, busy_lane.queue, busy_lane.service):
        item = await start(busy_lane)
        done = await until(
            busy_lane, item, {LaneStatusType.FAILED, LaneStatusType.WAITING_FOR_HUMAN}, seconds=300
        )
    assert done.status is LaneStatusType.FAILED, (done.waiting_reason, done.history)
    reason = done.waiting_reason or ""
    assert "the desk stayed busy for" in reason and "a person must look at it" in reason, reason
    assert "leftover" in reason or "untracked" in reason, reason  # the desk's own finding
    assert done.visits == {}, "no step ran while the desk was busy"
    waited = int(reason.split("the desk stayed busy for ", 1)[1].split(" ", 1)[0])
    limit = BUSY_TIMES["block_timeout_seconds"] * BUSY_TIMES["block_attempts"]
    assert waited >= limit + BUSY_TIMES["desk_margin_seconds"], (waited, reason)
