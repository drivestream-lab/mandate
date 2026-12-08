"""Journeys: a worker killed mid-walk resumes with nothing made twice; a person's comment stops the
walk before any agent is asked; readiness that never settles stops at escalate after the rounds the
contract allows; an agent that is not hired, and a kind the lane does not walk, are refused."""

import asyncio
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import cast
from uuid import uuid4

import pytest
import yaml

from src.business_services.roles.role_service import RefusedError
from src.engine.lane.lane_rules import LaneRefusedError
from src.models.lane_models import LaneStatusType, NewWorkItemRequest
from tests.journeys.assignment_watch.support import META_REPO
from tests.journeys.journey_support import AppCredentials
from tests.journeys.walk_the_pm_lane.assembly import make_worker
from tests.journeys.walk_the_pm_lane.conftest import Lane
from tests.journeys.walk_the_pm_lane.support import (
    assert_nothing_twice,
    start,
    stored,
    until,
)

pytestmark = [pytest.mark.req("REQ-23"), pytest.mark.gate_app_only]

_STOPPED = {LaneStatusType.COMPLETE, LaneStatusType.FAILED, LaneStatusType.WAITING_FOR_HUMAN}


def _spawn_worker(lane: Lane, spec: Path) -> subprocess.Popen[str]:
    """A lane worker in its own process, built over the same stack, for a journey to kill."""
    spec.write_text(
        json.dumps(
            {
                "paperclip": lane.paperclip_settings,
                "temporal": lane.temporal,
                "queue": lane.queue,
                "agents": {
                    f"{role}|{stance}": agent for (role, stance), agent in lane.agents.items()
                },
                "holders": sorted(lane.holders),
                "branch_prefix": lane.branch_prefix,
                "desk_root": str(lane.desk_root),
            }
        )
    )
    process = subprocess.Popen(
        [sys.executable, "-m", "tests.journeys.walk_the_pm_lane.worker_process"],
        env={**os.environ, "LANE_WORKER_SPEC": str(spec)},
        cwd=Path(__file__).resolve().parents[3],
        stdout=subprocess.PIPE,
        text=True,
    )
    assert process.stdout is not None
    ready = process.stdout.readline()
    assert "worker ready" in ready, ready
    return process


async def test_a_worker_killed_hard_mid_walk_resumes_and_makes_nothing_twice(
    lane: Lane, test_app_credentials: AppCredentials, tmp_path: Path
) -> None:
    first = _spawn_worker(lane, tmp_path / "spec.json")
    item = await start(lane)
    deadline = time.monotonic() + 240
    while time.monotonic() < deadline:
        state = await stored(lane, item)
        if state is not None and state.node == "write-prd":
            break
        await asyncio.sleep(1)
    else:
        first.kill()
        raise AssertionError("the walk never reached write-prd")
    first.kill()  # SIGKILL: no shutdown, no goodbye; the block in flight is simply gone
    first.wait()
    second = _spawn_worker(lane, tmp_path / "spec2.json")
    try:
        done = await until(lane, item, _STOPPED)
    finally:
        second.kill()
        second.wait()
    assert done.status is LaneStatusType.COMPLETE, (done.waiting_reason, done.history)
    token = test_app_credentials.installation_token((META_REPO,))
    await assert_nothing_twice(lane, item, done, token)


async def _comments(lane: Lane, issue_id: str) -> list[str]:
    """Who wrote each comment on the item's issue, and when: what a failure needs to be read."""
    return [
        f"{c.created_at} {c.author_type} agent={c.author_agent_id} {c.body[:60]!r}"
        for c in await lane.paperclip.list_comments(issue_id)
    ]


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
        # The person writes once Mandate's notice of the first step is up, inside its window.
        while time.monotonic() < deadline:
            listed = await lane.paperclip.list_comments(state.item_issue_id)
            if any(c.author_agent_id for c in listed):
                break
            await asyncio.sleep(0.5)
        lane.board_comment(state.item_issue_id, "Hold on, let me read the brief first.")
        done = await until(lane, item, _STOPPED, 180)
    seen = await _comments(lane, done.item_issue_id)
    assert done.status is LaneStatusType.WAITING_FOR_HUMAN, seen
    assert done.waiting_reason == "a person commented after the notice", seen
    assert done.node == "write-outline" and done.total_visits == 0, (done.history, seen)
    mine = [
        i
        for i in await lane.paperclip.list_issues()
        if f"Work item: {item}\n" in (i.description or "") and "\nStep: " in (i.description or "")
    ]
    assert mine == []  # no decision issue and no step issue was filed


def _pinned_max_rounds() -> int:
    """max-rounds as the rc.7 pin states it (the run-readiness node's own loop), from the pinned
    workflow the lane fixture copies, so the assertion never names the number."""
    pinned = Path(__file__).resolve().parents[2] / "fixtures" / "lane-rc7" / "workflow.yaml"
    raw = cast("dict[str, object]", yaml.safe_load(pinned.read_text("utf-8")))
    nodes = cast("dict[str, dict[str, object]]", raw["nodes"])
    loop = cast("dict[str, object]", nodes["run-readiness"].get("loop") or {})
    rounds = loop.get("max-rounds")
    if isinstance(rounds, int):
        return rounds
    raise AssertionError("the pin states no max-rounds for run-readiness")


async def test_readiness_that_never_settles_stops_at_escalate(stuck_lane: Lane) -> None:
    lane = stuck_lane
    async with make_worker(lane.client, lane.queue, lane.service):
        item = await start(lane)
        done = await until(lane, item, _STOPPED, 540)
    seen = await _comments(lane, done.item_issue_id)
    assert done.status is LaneStatusType.WAITING_FOR_HUMAN, (done.history, seen)
    # The pin's round limit stops it (the node's loop max-rounds, on-exhausted), not a guess.
    reason = done.waiting_reason or ""
    assert "round limit" in reason and "run-readiness>needs-input" in reason, (reason, seen)
    # The walk stops on the first take past the limit, so the edge was taken exactly limit + 1
    # times, and the reason names the same limit.
    limit = _pinned_max_rounds()
    edge = "run-readiness>needs-input"
    assert done.edges.get(edge, 0) == limit + 1, (limit, done.edges)
    assert f"`{edge}` {limit + 1} times" in reason and f"max-rounds is {limit}" in reason, reason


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
