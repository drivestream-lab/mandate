"""Watches Paperclip's assignments against the ledger, and steps that never start.

Mandate assigns a step only to the agent the ledger shows hired into its role, and records the
assignment first. Each sweep reads the issues Mandate's own agent filed and compares who each one
is assigned to now with what the ledger recorded. An assignment the ledger cannot explain (wrong
agent, an issue that is not a recorded step, no ledger entry) is escalated. An explained
assignment whose agent has no started run on the issue within the policy time is escalated as
stalled (J-21). Each escalation is logged and recorded once, as a decision of Mandate's typed
rule; the channel that carries escalations to a person is built in W5. Mandate compares typed
facts here and judges nothing.
"""

from datetime import UTC, datetime

from injector import inject

from src.business_services.base_business_service import BaseBusinessService
from src.business_services.ledger.ledger_append_service import LedgerAppendService
from src.business_services.runner.step_runner_service import (
    ASSIGN_OPTION,
    ASSIGNMENT_ROLE,
    StepWiring,
)
from src.engine.workflows.assignment_rules import is_stalled, step_of, unexplained_cause
from src.infra_services.paperclip_service import PaperclipService
from src.logging import get_logger
from src.models.assignment_watch_models import (
    AssignmentEscalation,
    AssignmentSweepReport,
    RecordedAssignment,
    StallPolicy,
)
from src.models.ledger_models import DecisionOption, DecisionRecord, RungType
from src.models.paperclip_models import PaperclipIssue, PaperclipRunRecord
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
        wiring: StepWiring,
        policy: StallPolicy,
    ) -> None:
        super().__init__()
        self._paperclip = paperclip
        self._ledger = ledger
        self._wiring = wiring
        self._policy = policy

    async def sweep(self, now: datetime | None = None) -> AssignmentSweepReport:
        """One pass over the issues Mandate's agent filed that have an assignee."""
        moment = now or datetime.now(UTC)
        own = self._paperclip.agent_id
        issues = [
            issue
            for issue in await self._paperclip.list_issues()
            if issue.created_by_agent_id == own and issue.assignee_agent_id is not None
        ]
        runs: dict[str, list[PaperclipRunRecord]] = {}
        unexplained: list[AssignmentEscalation] = []
        stalled: list[AssignmentEscalation] = []
        for issue in issues:
            agent = str(issue.assignee_agent_id)
            recorded = await self._recorded(issue)
            cause = unexplained_cause(issue, recorded)
            if cause is not None:
                if await self._escalate(
                    UNEXPLAINED_ROLE, f"{issue.id}:{agent}", issue, agent, cause
                ):
                    unexplained.append(
                        AssignmentEscalation(issue_id=issue.id, agent_id=agent, reason=cause)
                    )
                continue
            if recorded is None:
                continue
            if agent not in runs:
                runs[agent] = await self._paperclip.list_runs(agent)
            if is_stalled(issue, recorded, runs[agent], moment, self._policy):
                reason = (
                    f"{recorded.step} was assigned to {agent} at {recorded.recorded_at.isoformat()} "
                    f"and has no run after {self._policy.after}"
                )
                if await self._escalate(
                    STALLED_ROLE, f"{recorded.step}:{agent}", issue, agent, reason
                ):
                    stalled.append(
                        AssignmentEscalation(issue_id=issue.id, agent_id=agent, reason=reason)
                    )
        return AssignmentSweepReport(
            checked=len(issues), unexplained=tuple(unexplained), stalled=tuple(stalled)
        )

    async def _recorded(self, issue: PaperclipIssue) -> RecordedAssignment | None:
        step = step_of(issue)
        if step is None:
            return None
        record = await self._ledger.latest_decision_record(MANDATE_ACTOR, ASSIGNMENT_ROLE, step)
        if record is None or not record.choice.startswith(f"{ASSIGN_OPTION}:"):
            return None
        agents = [e.reference for e in record.evidence if e.kind == _AGENT_EVIDENCE]
        if len(agents) != 1:
            return None
        return RecordedAssignment(step=step, agent_id=agents[0], recorded_at=record.decided_at)

    async def _escalate(
        self, role: str, target: str, issue: PaperclipIssue, agent: str, reason: str
    ) -> bool:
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
        logger.warning(f"escalated ({role}): issue {issue.id}, agent {agent}: {reason}")
        return True
