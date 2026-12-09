"""Native Paperclip behaviour Mandate relies on, checked on the pinned build (ADR-006, ADR-012).

These need no agent run: every issue is unassigned, so nothing wakes and no tokens are spent.
Each test builds a throwaway initiative tree (root, lane, step) in the configured company and
cancels it with a tree hold at the end. The checks that need a Mandate connection and agent
runs (the gateway timeout, ask-first executed on approve, a nested ask) come with G3's
connections.
"""

import asyncio
import uuid
from collections.abc import AsyncGenerator
from dataclasses import dataclass

import pytest

from src.configs.base_settings import BaseSettings
from src.infra_services.paperclip_service import PaperclipService
from tests._helpers.agent_runs import agent_run
from src.models.paperclip_models import (
    Issue,
    IssueDraft,
    IssueStatusType,
    TreeControlModeType,
    TreeHoldStatusType,
)

_QUIET_SECONDS = 20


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
async def test_a_lane_watchdog_does_not_fire_between_steps(
    paperclip: PaperclipService, tree: Tree
) -> None:
    watcher = (await paperclip.agents())[0]
    await paperclip.set_watchdog(tree.lane.id, watcher.id, "native check: lane watchdog")
    try:
        await paperclip.set_issue_status(tree.step.id, IssueStatusType.DONE)
        await asyncio.sleep(_QUIET_SECONDS)
        watchdog = await paperclip.watchdog(tree.lane.id)
        assert watchdog is not None and watchdog.trigger_count == 0
        assert not await paperclip.has_active_run(tree.lane.id)
    finally:
        await paperclip.remove_watchdog(tree.lane.id)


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
