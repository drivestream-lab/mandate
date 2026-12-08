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
from src.infra_services.github_app_service import GitHubAppService
from src.engine.lane.lane_rules import LaneRefusedError
from src.models.lane_models import LaneStatusType, NewWorkItemRequest
from tests.journeys.assignment_watch.support import META_REPO
from tests.journeys.journey_support import AppCredentials
from tests.journeys.walk_the_pm_lane.assembly import make_worker
from tests.journeys.walk_the_pm_lane.conftest import Lane
from tests.journeys.walk_the_pm_lane.support import (
    assert_nothing_twice,
    github_get,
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
                "on_failure": lane.on_failure,
                "desk_root": str(lane.desk_root),
                "pin_tree": lane.pin_tree.model_dump(mode="json"),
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


async def test_a_worker_killed_after_the_signing_entry_resumes_the_sign_with_one_approve(
    lane: Lane, test_app_credentials: AppCredentials, tmp_path: Path, github_app: GitHubAppService
) -> None:
    """The gate's sign is a ledger-led resume: killed hard as soon as the `signing` entry is
    written (before or just after the Approve is posted), the next worker adopts or posts the one
    Approve and the gate merges. Exactly one gate Approve stands and one `signing` entry exists."""
    first = _spawn_worker(lane, tmp_path / "spec.json")
    item = await start(lane)
    deadline = time.monotonic() + 540
    try:
        while time.monotonic() < deadline:
            written = [str(e.payload.get("step")) for e in await lane.services.gate_steps()]
            if "signing" in written:
                break
            await asyncio.sleep(0.05)
        else:
            raise AssertionError("the walk never wrote a signing entry")
    finally:
        first.kill()  # SIGKILL: the sign in flight is simply gone
        first.wait()
    second = _spawn_worker(lane, tmp_path / "spec2.json")
    try:
        done = await until(lane, item, _STOPPED)
    finally:
        second.kill()
        second.wait()
    assert done.status is LaneStatusType.COMPLETE, (done.waiting_reason, done.history)
    token = test_app_credentials.installation_token((META_REPO,))
    reviews = github_get(
        token, f"/repos/drivestream-lab/{META_REPO}/pulls/{done.pr_number}/reviews"
    ).json()
    gate_login = await github_app.app_login()
    approves = [
        r for r in reviews
        if r["state"] == "APPROVED" and r["user"]["login"].casefold() == gate_login.casefold()
    ]  # fmt: skip
    assert len(approves) == 1, [(r["state"], r["commit_id"]) for r in reviews]
    steps = [str(e.payload.get("step")) for e in await lane.services.gate_steps()]
    assert steps.count("signing") == 1 and steps.count("signed") == 1, steps
    await assert_nothing_twice(lane, item, done, token)
    assert (await lane.services.ledger.verify()).is_intact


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


def _pinned_max_attempts() -> int:
    """defaults.max-attempts as the rc.7 pin states it, from the pinned workflow the lane fixture
    copies, so the assertion never names the number."""
    pinned = Path(__file__).resolve().parents[2] / "fixtures" / "lane-rc7" / "workflow.yaml"
    raw = cast("dict[str, object]", yaml.safe_load(pinned.read_text("utf-8")))
    defaults = cast("dict[str, object]", raw["defaults"])
    attempts = defaults.get("max-attempts")
    if isinstance(attempts, int):
        return attempts
    raise AssertionError("the pin states no max-attempts")


async def test_readiness_that_never_passes_the_pins_check_stops_at_escalate(
    stuck_lane: Lane,
) -> None:
    """The pin's judge refuses a loop at its cap that would go round again without the owner's
    escalation (`unescalated-exhaustion`); the findings go back to the member, and the run that
    is the pin's max-attempts-th ends at a person. (A needs-input every round is not capped by the
    pin: it is bounded only by visit_cap until the conversation, W2-R5, reads `looping`.)"""
    lane = stuck_lane
    async with make_worker(lane.client, lane.queue, lane.service):
        item = await start(lane)
        done = await until(lane, item, _STOPPED, 540)
    seen = await _comments(lane, done.item_issue_id)
    assert done.status is LaneStatusType.WAITING_FOR_HUMAN, (done.history, seen)
    limit = _pinned_max_attempts()
    reason = done.waiting_reason or ""
    assert f"run-readiness did not pass in {limit} runs" in reason, (reason, seen)
    # Exactly the pin's number of runs happened, each a fresh visit of the step.
    assert done.visits.get("run-readiness") == limit, (limit, done.visits)
    # The finding the pin's check.py gave went back to the member on the retry, as quoted data.
    retries = [
        (await lane.paperclip.get_issue(i.id)).description or ""
        for i in await lane.paperclip.list_issues()
        if f"Work item: {item}\n" in (i.description or "")
        and "Step: run-readiness visit 2 " in (i.description or "")
    ]
    assert retries and "unescalated-exhaustion" in retries[0], retries
    assert retries[0].rstrip().endswith("```"), "nothing follows the findings block"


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
