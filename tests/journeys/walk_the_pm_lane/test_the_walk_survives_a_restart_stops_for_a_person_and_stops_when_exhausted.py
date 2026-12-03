"""Journeys: a worker killed mid-walk resumes with nothing made twice; a person's comment stops the
walk before any agent is asked; readiness that never settles stops at escalate after the rounds the
contract allows; an agent that is not hired, and a kind the lane does not walk, are refused."""

import asyncio
import time
from uuid import uuid4

import pytest

from src.business_services.roles.role_service import RefusedError
from src.engine.lane.lane_rules import LaneRefusedError
from src.models.lane_models import LaneStatusType, NewWorkItemRequest
from tests.journeys.assignment_watch.support import META_REPO
from tests.journeys.journey_support import AppCredentials
from tests.journeys.walk_the_pm_lane.conftest import Lane, make_worker
from tests.journeys.walk_the_pm_lane.support import (
    assert_nothing_twice,
    start,
    stored,
    until,
)

pytestmark = [pytest.mark.req("REQ-23"), pytest.mark.gate_app_only]

_STOPPED = {LaneStatusType.COMPLETE, LaneStatusType.FAILED, LaneStatusType.WAITING_FOR_HUMAN}


async def test_a_worker_killed_mid_walk_resumes_and_makes_nothing_twice(
    lane: Lane, test_app_credentials: AppCredentials
) -> None:
    item = await start(lane)
    async with make_worker(lane.client, lane.queue, lane.service):
        deadline = time.monotonic() + 240
        while time.monotonic() < deadline:
            state = await stored(lane, item)
            if state is not None and state.node == "write-prd":
                break
            await asyncio.sleep(1)
        else:
            raise AssertionError("the walk never reached write-prd")
    # The first worker is gone, possibly in the middle of a block. A new one picks the item up.
    async with make_worker(lane.client, lane.queue, lane.service):
        done = await until(lane, item, _STOPPED)
    assert done.status is LaneStatusType.COMPLETE, (done.waiting_reason, done.history)
    token = test_app_credentials.installation_token((META_REPO,))
    await assert_nothing_twice(lane, item, done, token)


async def test_a_comment_from_a_person_stops_the_walk_before_any_agent_is_asked(
    lane: Lane,
) -> None:
    async with make_worker(lane.client, lane.queue, lane.service):
        item = await start(lane)
        deadline = time.monotonic() + 120
        state = None
        while time.monotonic() < deadline:
            state = await stored(lane, item)
            if state is not None:
                break
            await asyncio.sleep(1)
        assert state is not None
        await asyncio.sleep(2)  # the notice is up before the person writes
        lane.board_comment(state.item_issue_id, "Hold on, let me read the brief first.")
        done = await until(lane, item, _STOPPED, 180)
    assert done.status is LaneStatusType.WAITING_FOR_HUMAN
    assert done.waiting_reason == "a person commented after the notice"
    assert done.node == "write-outline" and done.total_visits == 0
    mine = [
        i
        for i in await lane.paperclip.list_issues()
        if f"Work item: {item}\n" in (i.description or "") and "\nStep: " in (i.description or "")
    ]
    assert mine == []  # no decision issue and no step issue was filed


async def test_readiness_that_never_settles_stops_at_escalate(stuck_lane: Lane) -> None:
    lane = stuck_lane
    async with make_worker(lane.client, lane.queue, lane.service):
        item = await start(lane)
        done = await until(lane, item, _STOPPED, 540)
    assert done.status is LaneStatusType.WAITING_FOR_HUMAN, done.history
    assert done.waiting_reason is not None and "decider-unsure" in done.waiting_reason
    assert done.rounds == {"1": 3}, done.rounds


async def test_an_agent_that_is_not_hired_and_a_kind_the_lane_does_not_walk_are_refused(
    lane: Lane,
) -> None:
    stranger = lane.agents[("intent-decider", "decider")]
    with pytest.raises(RefusedError):
        await lane.steps.run(
            str(uuid4()), lane.slug, "product-manager", stranger, "write-outline", 1, "t", "x", []
        )
    with pytest.raises(LaneRefusedError):
        await lane.service.intake(
            str(uuid4()),
            lane.slug,
            NewWorkItemRequest(programme=lane.slug, kind="bug", brief="a bug"),
            META_REPO,
        )
