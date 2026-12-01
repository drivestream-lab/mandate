"""Carries a work item on once a gate on its path is decided.

A step workflow ends where a gate waits for its decider. When the decision is recorded (an
advisory gate's intent decision, or a merge gate's signoff once the merge is done), this service
asks the runner where the gate's outcome for that decision leads in the pinned workflow and starts
the item again at that node. The restarted run goes through the same pin, readiness, permission
and ledger-before-Paperclip checks as any step. An outcome the gate does not define moves nothing
and is recorded. The start is keyed by the decision, and the ledger shows the item resumed only
once the run opened its next step, so a decision seen twice resumes once and a run that failed
is tried again.
"""

from typing import Protocol
from uuid import UUID

from injector import inject

from src.business_services.base_business_service import BaseBusinessService
from src.business_services.runner.step_runner_service import StepRunnerService
from src.models.programme_models import Programme
from src.models.step_models import GateResumeResult, GateResumeStateType

PASS_OUTCOME = "pass"
"""The outcome Mandate takes for a gate whose decision was an acceptance."""
DECLINED_OUTCOME = "declined"
"""The outcome Mandate takes for a declined decision; a gate that does not define it moves nothing."""


class StepStarter(Protocol):
    """Starts a work item's step run at a node under a name; False when that name is running or
    finished (a run that failed may be started again)."""

    async def start_at(
        self, programme: Programme, work_item_id: UUID, node: str, run_name: str
    ) -> bool: ...


def resume_run_name(work_item_id: UUID, gate: str, decision: str) -> str:
    """The one name of the run a gate decision starts, so the same decision starts one run."""
    return f"step-engine-{work_item_id}-after-{gate}-{decision}"


class GateResumeService(BaseBusinessService):
    """Moves a work item along a decided gate's outcome."""

    @inject
    def __init__(self, runner: StepRunnerService, starter: StepStarter) -> None:
        super().__init__()
        self._runner = runner
        self._starter = starter

    async def resume(
        self,
        programme: Programme,
        work_item_id: UUID,
        gate: str,
        outcome: str,
        decision: str,
    ) -> GateResumeResult:
        """Start the item at the node the gate's outcome leads to. `decision` names the recorded
        decision (a gate id or a merge commit) the resume is keyed by."""
        node = await self._runner.node_after_gate(programme, work_item_id, gate, outcome, decision)
        if node is None:
            return GateResumeResult(
                state=GateResumeStateType.NOT_MOVED,
                reason=f"{gate} has no way on for the outcome {outcome}",
            )
        run = resume_run_name(work_item_id, gate, decision)
        if await self._runner.was_resumed(run):
            return GateResumeResult(state=GateResumeStateType.ALREADY_RESUMED, node=node)
        started = await self._starter.start_at(programme, work_item_id, node, run)
        state = GateResumeStateType.RESUMED if started else GateResumeStateType.ALREADY_RESUMED
        return GateResumeResult(state=state, node=node)
