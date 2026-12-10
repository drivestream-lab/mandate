"""Recovery of a stuck step on the pinned build (WCH-02, first part; ADR-010): a step that is
blocked with no open question and no live run is woken once through Paperclip's native comment
wake, and a step still stuck after that is escalated to the lane's owner by the contract's
escalation kind, as an issue under the step; each act is in the ledger.

The stuck step is produced through the API: a step created blocked and assigned to the
product-manager, with nothing it waits on; Paperclip runs the assignment wake once, and the step
then rests open with no run. The wake starts one real agent run (a one-line comment); the
escalation issue is cancelled as soon as it is checked. The tree is cancelled at the end.
"""

import asyncio
import time
import uuid
from datetime import UTC, datetime

import pytest

from src.business_services.ledger.ledger_service import LedgerService
from src.business_services.routing.step_recovery_service import StepRecoveryService
from src.configs.github_settings import GitHubSettings
from src.configs.paperclip_settings import PINNED_PAPERCLIP_COMMIT
from src.configs.programme_settings import ProgrammeSettings
from src.engine.hiring.agent_rules import agent_name
from src.engine.routing.recovery_rules import run_pending
from src.infra_services.paperclip_service import PaperclipService
from src.models.initiative_models import (
    DeliverableKindType,
    InitiativeTree,
    IssueRef,
    LaneIssue,
    OpenStep,
    RecoveryActionType,
    StepRecoveryStageType,
)
from src.models.paperclip_models import IssueDraft, IssueStatusType, TreeControlModeType
from src.models.workflow_models import InitiativeInput, StepRecoveryRequest
from tests._helpers.agent_runs import agent_run
from tests._helpers.live_container import live_container

_REST_SECONDS = 240
_WAKE_SECONDS = 15
_CLOSED = (IssueStatusType.DONE, IssueStatusType.CANCELLED)
_STEP_BRIEF = (
    "This is Mandate's native check of step recovery. When you are woken, post one comment "
    "saying `woken`, then end the turn. Do not finish, block or change this issue."
)


@agent_run
@pytest.mark.req("WCH-02")
async def test_a_stuck_step_is_woken_once_then_escalated_to_its_owner() -> None:
    async with live_container() as container:
        paperclip = container.get(PaperclipService)
        recovery = container.get(StepRecoveryService)
        ledger = container.get(LedgerService)
        programme = ProgrammeSettings.get_instance()
        initiative = InitiativeInput(
            programme=programme.name,
            initiative=f"INIT-RECOVER-{uuid.uuid4().hex[:6].upper()}",
            pin=programme.pin,
            paperclip_build=PINNED_PAPERCLIP_COMMIT,
            owner=GitHubSettings.get_instance().owner,
            meta_repo=programme.meta_repo,
            base_branch=programme.base_branch,
        )
        agents = {a.name: a for a in await paperclip.agents()}
        worker = agents[agent_name(programme.name, "product-manager")]
        owner = agents[agent_name(programme.name, "senior-product-manager")]
        root = await paperclip.create_issue(
            IssueDraft(title=f"{initiative.initiative}: recovery check")
        )
        try:
            lane = await paperclip.create_child_issue(root.id, IssueDraft(title="pm-lane"))
            step = await paperclip.create_child_issue(
                lane.id,
                IssueDraft(
                    title="write-outline (recovery check)",
                    description=_STEP_BRIEF,
                    status=IssueStatusType.BLOCKED,
                    assignee_agent_id=worker.id,
                ),
            )
            tree = InitiativeTree(
                root=IssueRef(issue_id=root.id, identifier=root.identifier),
                lane=LaneIssue(
                    issue_id=lane.id,
                    identifier=lane.identifier,
                    lane="pm",
                    owner="senior-product-manager",
                ),
                repo=programme.meta_repo,
                branch=f"initiative/{initiative.initiative}",
                desk="/desk/recovery-check",
            )
            open_step = OpenStep(
                issue_id=step.id,
                identifier=step.identifier,
                node="write-outline",
                round=1,
                persona="product-manager",
                agent_id=worker.id,
                deliverable=DeliverableKindType.FILE,
            )
            # Assigning the step queues a wake of its assignee even while it is blocked: let that
            # run end. The step stays open with nothing it waits on and no run: stuck.
            await asyncio.sleep(_WAKE_SECONDS)
            await _at_rest(paperclip, step.id)
            assert (await paperclip.issue(step.id)).status not in _CLOSED
            runs_before = {run.run_id for run in await paperclip.issue_runs(step.id)}

            woken = await recovery.recover(
                StepRecoveryRequest(
                    initiative=initiative,
                    tree=tree,
                    step=open_step,
                    stage=StepRecoveryStageType.WATCHING,
                )
            )
            assert woken.action is RecoveryActionType.WAKE, woken.cause
            comments = [c.body for c in await paperclip.comments(step.id)]
            assert any(body.startswith("Mandate is waking this step") for body in comments)
            await _new_run(paperclip, step.id, runs_before)
            await asyncio.sleep(_WAKE_SECONDS)
            await _at_rest(paperclip, step.id)

            assert (await paperclip.issue(step.id)).status not in _CLOSED
            escalated = await recovery.recover(
                StepRecoveryRequest(
                    initiative=initiative,
                    tree=tree,
                    step=open_step,
                    stage=StepRecoveryStageType.WOKEN,
                )
            )
            assert escalated.action is RecoveryActionType.ESCALATE, escalated.cause
            escalations = [
                child
                for child in await paperclip.children(step.id)
                if child.title.startswith(f"Stuck step {step.identifier}")
            ]
            assert len(escalations) == 1
            await paperclip.set_issue_status(escalations[0].id, IssueStatusType.CANCELLED)
            assert escalations[0].assignee_agent_id == owner.id, "the lane's owner decides"

            entries = await ledger.entries(initiative.initiative)
            kinds = [str(entry.entry_type) for entry in entries]
            assert kinds.count("step-woken") == 1 and kinds.count("step-escalated") == 1
            for entry in entries:
                assert entry.payload.get("step_issue_id") == step.id
                assert entry.payload.get("root_issue_id") == root.id
        finally:
            await paperclip.hold_tree(root.id, TreeControlModeType.CANCEL, "recovery check cleanup")


async def _at_rest(paperclip: PaperclipService, issue_id: str) -> None:
    deadline = time.monotonic() + _REST_SECONDS
    while time.monotonic() < deadline:
        runs = await paperclip.issue_runs(issue_id)
        if not await paperclip.has_active_run(issue_id) and not run_pending(
            runs, datetime.now(UTC)
        ):
            return
        await asyncio.sleep(5)
    raise AssertionError(f"the step's run did not end within {_REST_SECONDS} s")


async def _new_run(paperclip: PaperclipService, issue_id: str, before: set[str]) -> None:
    deadline = time.monotonic() + _REST_SECONDS
    while time.monotonic() < deadline:
        if any(run.run_id not in before for run in await paperclip.issue_runs(issue_id)):
            return
        await asyncio.sleep(5)
    raise AssertionError(f"no run woke on the step within {_REST_SECONDS} s")
