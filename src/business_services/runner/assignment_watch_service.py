"""Watches Paperclip's assignments against the ledger, and steps that never start.

Mandate assigns a step only to the agent the ledger shows hired into its role, and records the
assignment, with the Paperclip issue it is made on, first. Each sweep reads every issue of the
company and examines the ones Mandate's agent filed and the ones assigned to a hired role agent.
For each such issue it reads the activity log: every entry that set an assignee must have been
made by Mandate's agent and match a ledger record of the same step, agent and issue (the
description only says which step to look up). Anything else is escalated, once per change, so a
change back and forth between two sweeps is still seen. An explained assignment whose agent has
no started run on the issue within the policy time is escalated as stalled (J-21). Each
escalation is logged and recorded as a decision of Mandate's typed rule; the channel that carries
escalations to a person is built in W5. Mandate compares typed facts and judges nothing.
"""

from datetime import UTC, datetime

from injector import inject

from src.business_services.base_business_service import BaseBusinessService
from src.business_services.ledger.ledger_append_service import LedgerAppendService
from src.business_services.roles.role_service import RoleService
from src.business_services.runner.step_runner_service import (
    ASSIGN_OPTION,
    ASSIGNMENT_ROLE,
    ISSUE_EVIDENCE,
    StepWiring,
)
from src.engine.workflows.assignment_rules import (
    assignment_changes,
    current_assignee_cause,
    is_stalled,
    step_of,
    unexplained_cause,
)
from src.infra_services.paperclip_service import PaperclipService
from src.logging import get_logger
from src.models.assignment_watch_models import (
    AssignmentEscalation,
    AssignmentSweepReport,
    RecordedAssignment,
    StallPolicy,
)
from src.models.ledger_models import DecisionOption, DecisionRecord, RungType
from src.models.paperclip_models import PaperclipIssue
from src.models.signoff_models import MANDATE_ACTOR

logger = get_logger()

UNEXPLAINED_ROLE = "assignment-escalation"
STALLED_ROLE = "stall-escalation"
ESCALATE_OPTION = "escalate"
_WORKFLOW_VERSION = "assignment-watch/1"
_AGENT_EVIDENCE = "assigned-agent"


class AssignmentWatchService(BaseBusinessService):
    """Escalates assignments the ledger cannot explain and assigned steps that do not start."""

    @inject
    def __init__(
        self,
        paperclip: PaperclipService,
        ledger: LedgerAppendService,
        roles: RoleService,
        wiring: StepWiring,
        policy: StallPolicy,
    ) -> None:
        super().__init__()
        self._paperclip = paperclip
        self._ledger = ledger
        self._roles = roles
        self._wiring = wiring
        self._policy = policy

    async def sweep(self, now: datetime | None = None) -> AssignmentSweepReport:
        """One pass over every issue Mandate filed or that is assigned to a hired role agent."""
        moment = now or datetime.now(UTC)
        own = self._paperclip.agent_id
        hired = {a.agent_id for a in await self._roles.assignments(self._wiring.holders)}
        issues = [
            issue
            for issue in await self._paperclip.list_issues()
            if issue.assignee_agent_id is not None
            and (issue.created_by_agent_id == own or issue.assignee_agent_id in hired)
        ]
        unexplained: list[AssignmentEscalation] = []
        stalled: list[AssignmentEscalation] = []
        for issue in issues:
            step = step_of(issue)
            recorded = await self._recorded(step, issue.id)
            changes = assignment_changes(await self._paperclip.list_issue_activity(issue.id))
            last = changes[-1].id if changes else "none"
            mismatch = current_assignee_cause(issue, changes)
            if mismatch is not None and await self._escalate(
                UNEXPLAINED_ROLE,
                f"{issue.id}:current:{issue.assignee_agent_id}:{last}",
                issue,
                mismatch,
            ):
                unexplained.append(
                    AssignmentEscalation(
                        issue_id=issue.id, agent_id=str(issue.assignee_agent_id), reason=mismatch
                    )
                )
            for change in changes:
                cause = unexplained_cause(issue.id, change, step, recorded, own)
                if cause is not None and await self._escalate(
                    UNEXPLAINED_ROLE, f"{issue.id}:{change.id}", issue, cause
                ):
                    unexplained.append(
                        AssignmentEscalation(
                            issue_id=issue.id, agent_id=change.agent_id, reason=cause
                        )
                    )
            current = [r for r in recorded if r.agent_id == issue.assignee_agent_id]
            if (
                not changes
                or not current
                or unexplained_cause(issue.id, changes[-1], step, recorded, own)
            ):
                continue
            latest = max(current, key=lambda item: item.recorded_at)
            if not is_stalled(issue, latest, [], moment, self._policy):
                continue  # too young or over: no need to read its runs
            runs = await self._paperclip.list_issue_runs(issue.id)
            if is_stalled(issue, latest, runs, moment, self._policy):
                reason = (
                    f"{latest.step} was assigned to {latest.agent_id} at "
                    f"{latest.recorded_at.isoformat()} and has no started run after "
                    f"{self._policy.after}"
                )
                if await self._escalate(
                    STALLED_ROLE, f"{latest.step}:{latest.agent_id}", issue, reason
                ):
                    stalled.append(
                        AssignmentEscalation(
                            issue_id=issue.id, agent_id=latest.agent_id, reason=reason
                        )
                    )
        return AssignmentSweepReport(
            checked=len(issues), unexplained=tuple(unexplained), stalled=tuple(stalled)
        )

    async def _recorded(self, step: str | None, issue_id: str) -> list[RecordedAssignment]:
        """Every assignment the ledger records for the step, corrections included."""
        if step is None:
            return []
        found: list[RecordedAssignment] = []
        for record in await self._ledger.decision_records(MANDATE_ACTOR, ASSIGNMENT_ROLE, step):
            if not record.choice.startswith(f"{ASSIGN_OPTION}:"):
                continue
            agents = [e.reference for e in record.evidence if e.kind == _AGENT_EVIDENCE]
            issues = [e.reference for e in record.evidence if e.kind == ISSUE_EVIDENCE]
            if len(agents) == 1 and len(issues) == 1:
                found.append(
                    RecordedAssignment(
                        step=step,
                        agent_id=agents[0],
                        issue_id=issues[0],
                        recorded_at=record.decided_at,
                    )
                )
        return found

    async def _escalate(self, role: str, target: str, issue: PaperclipIssue, reason: str) -> bool:
        """Log and record the escalation. False when the ledger already holds it."""
        written = await self._ledger.record_decision_once(
            DecisionRecord(
                actor=MANDATE_ACTOR,
                role=role,
                rung=RungType.L0,
                options_offered=(
                    DecisionOption(option_id=ESCALATE_OPTION, description="Escalate to a person"),
                ),
                choice=ESCALATE_OPTION,
                reasons=(reason,),
                evidence=(),
                target_version=target,
                workflow_version=_WORKFLOW_VERSION,
                model_version="typed-rule",
                decided_at=datetime.now(UTC),
            ),
            self._wiring.stamp,
            f"the escalation on {target} changed",
        )
        if written is None:
            return False
        logger.warning(f"escalated ({role}): issue {issue.id}: {reason}")
        return True
