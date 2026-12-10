"""Recovery of a stuck open step (WCH-02, the first part of G5-06), run when the workflow's durable
timer on the open step runs out.

Mandate reads the step in Paperclip and applies the pure rule. A first stuck look wakes the
step's assignee once, natively: a comment on the step naming the cause (the last failed run and
its error code), with a blocked step set back to todo in the same change; Paperclip wakes the
assignee on it. A second stuck look escalates to the lane's owner by the contract's escalation
decision kind, as an issue under the step. Each wake and escalation is recorded (LED-02).
Mandate never accepts work and never closes a step on a timeout.
"""

from datetime import UTC, datetime

from injector import inject

from src.business_services.base_business_service import BaseBusinessService
from src.business_services.ledger.initiative_recorder import InitiativeRecorder
from src.business_services.pin.pin_service import PinService
from src.engine.hiring.agent_rules import agent_name, find_agent
from src.engine.routing.recovery_rules import (
    escalation_body,
    escalation_kind,
    escalation_title,
    failure_cause,
    open_questions,
    recovery_action,
    run_pending,
    step_stuck,
    wake_comment,
)
from src.engine.routing.step_rules import decision_owner
from src.infra_services.paperclip_service import PaperclipService
from src.models.initiative_models import RecoveryActionType, StepRecovery
from src.models.ledger_models import LedgerEntryType
from src.models.paperclip_models import IssueDraft, IssueStatusType
from src.models.workflow_models import StepRecoveryRequest


class StepRecoveryError(RuntimeError):
    """The step cannot be escalated: no hired owner for the lane's escalation kind."""


class StepRecoveryService(BaseBusinessService):
    @inject
    def __init__(
        self, paperclip: PaperclipService, pins: PinService, recorder: InitiativeRecorder
    ) -> None:
        super().__init__()
        self._paperclip = paperclip
        self._pins = pins
        self._recorder = recorder

    async def recover(self, request: StepRecoveryRequest) -> StepRecovery:
        step = request.step
        issue = await self._paperclip.issue(step.issue_id)
        questions = open_questions(await self._paperclip.children(step.issue_id), step.identifier)
        runs = await self._paperclip.issue_runs(step.issue_id)
        active = await self._paperclip.has_active_run(step.issue_id)
        stuck = step_stuck(
            issue.status, len(questions), active, run_pending(runs, datetime.now(UTC))
        )
        cause = failure_cause(issue.status, runs)
        action = recovery_action(stuck, request.stage)
        if action is RecoveryActionType.WAKE:
            comment = wake_comment(step.node, cause)
            if issue.status is IssueStatusType.BLOCKED:
                await self._paperclip.set_issue_status_with_comment(
                    step.issue_id, IssueStatusType.TODO, comment
                )
            else:
                await self._paperclip.add_comment(step.issue_id, comment)
            await self._recorded(request, LedgerEntryType.STEP_WOKEN, "step-woken", cause, None)
            return StepRecovery(action=action, cause=cause)
        if action is RecoveryActionType.ESCALATE:
            escalation = await self._escalate(request, cause)
            await self._recorded(
                request, LedgerEntryType.STEP_ESCALATED, "step-escalated", cause, escalation
            )
            return StepRecovery(action=action, cause=cause)
        return StepRecovery(
            action=action, cause=cause if stuck else "the step is moving or waits on a question"
        )

    async def _escalate(self, request: StepRecoveryRequest, cause: str) -> str:
        step = request.step
        manifest = self._pins.manifest.manifest
        kind = escalation_kind(self._pins.pin, request.tree.lane.lane)
        persona = decision_owner(self._pins.pin, manifest, kind)
        owner = find_agent(
            await self._paperclip.agents(), agent_name(request.initiative.programme, persona)
        )
        if owner is None:
            raise StepRecoveryError(f"no hired agent for {persona}, the owner of {kind}")
        escalation = await self._paperclip.child_titled(
            step.issue_id,
            IssueDraft(
                title=escalation_title(step.identifier, step.node),
                description=escalation_body(
                    request.initiative.initiative, step.identifier, step.node, cause
                ),
                assignee_agent_id=owner.id,
            ),
        )
        return escalation.id

    async def _recorded(
        self,
        request: StepRecoveryRequest,
        entry_type: LedgerEntryType,
        act: str,
        cause: str,
        escalation: str | None,
    ) -> None:
        step = request.step
        await self._recorder.record(
            request.initiative,
            request.tree,
            entry_type,
            act,
            "mandate",
            {
                "step_issue_id": step.issue_id,
                "step_identifier": step.identifier,
                "assignee": step.agent_id,
                "cause": cause,
                "escalation_issue_id": escalation,
            },
            step=step.node,
            attempt=step.round,
        )
