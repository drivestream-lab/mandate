"""Native Paperclip behaviour Mandate relies on, checked on the pinned build (ADR-006, ADR-012).

Most need no agent run: their issues are unassigned, so nothing wakes and no tokens are spent.
Each test builds a throwaway initiative tree (root, lane, step) in the configured company and
cancels it with a tree hold at the end. The step watchdog check wakes real agents. The checks
that need Mandate's connections (the gateway timeout, ask-first, a nested ask) are in
test_gateway.py and test_nested_ask.py.
"""

import asyncio
import time
import uuid
from collections.abc import AsyncGenerator
from dataclasses import dataclass

import pytest

from src.configs.base_settings import BaseSettings
from src.engine.routing.watch_rules import turn_in_progress
from src.infra_services.paperclip_service import PaperclipService
from tests._helpers.agent_runs import agent_run
from src.models.paperclip_models import (
    Issue,
    IssueDraft,
    IssueStatusType,
    TreeControlModeType,
    TreeHoldStatusType,
    Watchdog,
)

_QUIET_SECONDS = 20
_RUN_SECONDS = 240
_STALL = (
    "This is Mandate's native check of a step watchdog. Do nothing else: post one comment "
    "saying `started`, then end the turn. Do not finish, block or change this issue."
)


@dataclass(frozen=True)
class Tree:
    root: Issue
    lane: Issue
    step: Issue


@pytest.fixture
async def paperclip() -> AsyncGenerator[PaperclipService]:
    BaseSettings.clear_instances()
    service = PaperclipService()
    await service.initialize()
    yield service
    await service.close()


@pytest.fixture
async def tree(paperclip: PaperclipService) -> AsyncGenerator[Tree]:
    tag = uuid.uuid4().hex[:6]
    root = await paperclip.create_issue(
        IssueDraft(title=f"mandate native check {tag}", status=IssueStatusType.TODO)
    )
    lane = await paperclip.create_child_issue(
        root.id, IssueDraft(title="pm-lane", status=IssueStatusType.TODO)
    )
    step = await paperclip.create_child_issue(
        lane.id, IssueDraft(title="write-outline", status=IssueStatusType.TODO)
    )
    yield Tree(root=root, lane=lane, step=step)
    await paperclip.hold_tree(root.id, TreeControlModeType.CANCEL, "native check cleanup")


async def test_a_tree_hold_pauses_a_lane_and_releasing_it_resumes(
    paperclip: PaperclipService, tree: Tree
) -> None:
    hold = await paperclip.hold_tree(tree.lane.id, TreeControlModeType.PAUSE, "native check")
    in_force = await paperclip.active_pause_hold(tree.step.id)
    assert in_force is not None and in_force.hold_id == hold.id, "the step under the lane is held"
    assert await paperclip.active_pause_hold(tree.root.id) is None, "the hold does not climb"
    released = await paperclip.release_tree_hold(tree.lane.id, hold.id, "native check")
    assert released.status is TreeHoldStatusType.RELEASED
    assert await paperclip.active_pause_hold(tree.step.id) is None


async def test_an_unassigned_lane_issue_stays_quiet(
    paperclip: PaperclipService, tree: Tree
) -> None:
    await asyncio.sleep(_QUIET_SECONDS)
    for issue in (tree.root, tree.lane, tree.step):
        assert not await paperclip.has_active_run(issue.id)
        assert (await paperclip.issue(issue.id)).status is IssueStatusType.TODO
    assert {child.id for child in await paperclip.children(tree.root.id)} == {tree.lane.id}


@agent_run
@pytest.mark.req("WCH-01")
async def test_a_step_watchdog_waits_for_rest_fires_once_and_ends_with_the_step(
    paperclip: PaperclipService, tree: Tree
) -> None:
    """D26, ADR-006 (watchdog per step): the watchdog never fires while a turn of the step's run
    is in progress; it fires once when the step stalls at rest; Mandate removes it before the
    step goes done (finding K).

    At rest, as the pinned build reads it (MAN-611): no turn in progress. A run whose provider
    turn completed without the agent finishing or blocking stays open for Paperclip's same-run
    disposition recovery, and the watchdog may fire in that window: the check allows the run
    record to be open at the trigger and asserts that no turn was in progress then."""
    agents = {a.name: a for a in await paperclip.agents()}
    worker = next(a for name, a in agents.items() if name.endswith(" product-manager"))
    watcher = next(a for name, a in agents.items() if name.endswith(" delivery-coordinator"))
    await paperclip.assign_issue(tree.step.id, worker.id, _STALL)
    await paperclip.set_watchdog(tree.step.id, watcher.id, "native check: step watchdog")
    review: str | None = None
    try:
        fired = await _await_trigger(paperclip, tree.step.id)
        review = fired.watchdog_issue_id
        assert fired.trigger_count == 1, "fires when the step stalls at rest"
        triggered = fired.last_triggered_at
        assert triggered is not None
        runs = await paperclip.issue_runs(tree.step.id)
        assert runs, "the step's run ran"
        turns = 0
        for run in runs:
            events = await paperclip.run_events(run.run_id)
            assert not turn_in_progress(events, triggered), f"fired mid-turn in {run.run_id}"
            turns += sum(
                1 for e in events if e.event_type == "turn.completed" and e.created_at < triggered
            )
        assert turns, "a turn completed before the watchdog fired"
        await asyncio.sleep(_QUIET_SECONDS)
        again = await paperclip.watchdog(tree.step.id)
        assert again is not None and again.trigger_count == 1, "fires once"

        # Paperclip's watchdog also reviews a step that goes done, so Mandate ends the watchdog
        # as it finishes the step (on the accepted handoff), before the step is done.
        await paperclip.remove_watchdog(tree.step.id)
        await paperclip.set_issue_status(tree.step.id, IssueStatusType.DONE)
        await asyncio.sleep(_QUIET_SECONDS)
        ended = await paperclip.watchdog(tree.step.id)
        assert ended is None or (ended.status != "active" and ended.trigger_count == 1)
    finally:
        await paperclip.remove_watchdog(tree.step.id)
        if review is not None:
            await paperclip.set_issue_status(review, IssueStatusType.CANCELLED)


async def _await_trigger(paperclip: PaperclipService, issue_id: str) -> Watchdog:
    deadline = time.monotonic() + _RUN_SECONDS
    while time.monotonic() < deadline:
        watchdog = await paperclip.watchdog(issue_id)
        if watchdog is not None and watchdog.trigger_count > 0:
            return watchdog
        await asyncio.sleep(5)
    raise AssertionError(f"the watchdog did not fire within {_RUN_SECONDS} s of rest")


async def test_effective_profiles_include_every_profile_bound_to_the_agent(
    paperclip: PaperclipService,
) -> None:
    profiles = await paperclip.tool_profiles()
    for agent in await paperclip.agents():
        effective = {profile.id for profile in await paperclip.effective_profiles(agent.id)}
        bound = {
            profile.id
            for profile in profiles
            if profile.status == "active"
            and any(b.target_type == "agent" and b.target_id == agent.id for b in profile.bindings)
        }
        assert bound <= effective, f"{agent.name}: bound {bound - effective} not effective"
