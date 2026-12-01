"""A work item moving along the pinned workflow as a Temporal workflow, and the scheduled poll.

The workflow only orders steps; each is a business-service activity called by name with a typed
payload, and what a step decides is the rules' business. It starts the item, opens each node
(a skill step becomes a Paperclip issue for the role's agent), then waits for the step's result
and moves along the outcome the pinned workflow defines. It ends where a gate or an external
action waits for its holder, at a stop node, or when the lead stops the item. A result the node
does not accept (wrong node, outcome not defined, artifacts missing) leaves the item where it
is. The poll runs one recheck of the open gates and one sweep, and is started by a Temporal
schedule, never inside a work item's run.
"""

from datetime import timedelta
from typing import TypeVar

from temporalio import workflow
from temporalio.common import RetryPolicy

with workflow.unsafe.imports_passed_through():
    from pydantic import BaseModel

    from src.models.step_models import (
        StepHandlerType,
        StepProgress,
        StepResultInput,
        StepRunStateType,
        StepWorkflowInput,
        StepWorkflowResult,
        StopRequest,
    )
    from src.models.workflow_activity_models import (
        ActivityNameType,
        AssignmentWatchInput,
        AssignmentWatchResult,
        FinishStepInput,
        OpenStepInput,
        ResumeStepInput,
        RecheckResult,
        SkeletonStepInput,
        StartStepInput,
        StepFinished,
        StepOpened,
        StopWorkItemInput,
        SweepResult,
        WorkItemStarted,
        WorkItemStopped,
    )

_Result = TypeVar("_Result", bound="BaseModel")
_STEP_TIMEOUT = timedelta(minutes=15)
_RETRIES = RetryPolicy(maximum_attempts=3, initial_interval=timedelta(seconds=1))
"""Every step is idempotent (CTR-11), so a step that failed in transit may run again."""


async def _call(name: ActivityNameType, argument: BaseModel, result: type[_Result]) -> _Result:
    return await workflow.execute_activity(
        name.value,
        argument,
        result_type=result,
        start_to_close_timeout=_STEP_TIMEOUT,
        retry_policy=_RETRIES,
    )


@workflow.defn
class StepWorkflow:
    """Takes one work item from its entrypoint to a gate, a stop or the lead's stop."""

    def __init__(self) -> None:
        self._results: list[StepResultInput] = []
        self._stop: StopRequest | None = None
        self._progress = StepProgress()

    @workflow.signal
    def submit_result(self, result: StepResultInput) -> None:
        self._results.append(result)

    @workflow.signal
    def stop(self, request: StopRequest) -> None:
        if self._stop is None:
            self._stop = request

    @workflow.query
    def progress(self) -> StepProgress:
        return self._progress

    @workflow.run
    async def run(self, start: StepWorkflowInput) -> StepWorkflowResult:
        if start.resume_at is not None:
            started = await _call(
                ActivityNameType.RESUME_WORK_ITEM,
                ResumeStepInput(
                    work_item_id=start.work_item_id,
                    programme=start.programme,
                    node=start.resume_at,
                ),
                WorkItemStarted,
            )
        else:
            assert start.entrypoint is not None
            started = await _call(
                ActivityNameType.START_WORK_ITEM,
                StartStepInput(
                    work_item_id=start.work_item_id,
                    programme=start.programme,
                    entrypoint=start.entrypoint,
                ),
                WorkItemStarted,
            )
        node = started.node
        trail = [node]
        visits: dict[str, int] = {node: started.visit - 1}
        resume_run = workflow.info().workflow_id if start.resume_at is not None else None
        while True:
            if self._stop is not None:
                await self._stop_item(start)
                return self._result(start, StepRunStateType.STOPPED, node, None, trail)
            visits[node] = visits.get(node, 0) + 1
            opened = await _call(
                ActivityNameType.OPEN_STEP,
                OpenStepInput(
                    work_item_id=start.work_item_id,
                    programme=start.programme,
                    node=node,
                    visit=visits[node],
                    resume_run=resume_run,
                ),
                StepOpened,
            )
            self._progress = StepProgress(
                node=node, visit=visits[node], issue_id=opened.issue_id, trail=tuple(trail)
            )
            if not opened.automatic:
                state = (
                    StepRunStateType.FINISHED
                    if opened.handler is StepHandlerType.NONE
                    else StepRunStateType.AWAITING_HOLDER
                )
                return self._result(start, state, node, opened.holder, trail)
            resume_run = None
            moved_to = await self._wait_for_the_step(start, node, visits[node], opened.issue_id)
            if moved_to is None:
                return self._result(start, StepRunStateType.STOPPED, node, None, trail)
            node = moved_to
            trail.append(node)

    async def _stop_item(self, start: StepWorkflowInput) -> None:
        if self._stop is not None:
            await _call(
                ActivityNameType.STOP_WORK_ITEM,
                StopWorkItemInput(
                    work_item_id=start.work_item_id,
                    programme=start.programme,
                    request=self._stop,
                ),
                WorkItemStopped,
            )

    async def _wait_for_the_step(
        self, start: StepWorkflowInput, node: str, visit: int, issue_id: str | None
    ) -> str | None:
        """Wait until a result for this very step takes it on, or the lead stops the item (None).

        A stop that arrives while a result is being taken wins: the next step is never opened."""
        while True:
            await workflow.wait_condition(lambda: bool(self._results) or self._stop is not None)
            if self._stop is not None:
                await self._stop_item(start)
                return None
            result = self._results.pop(0)
            if result.node != node:
                self._refuse(f"a result for {result.node} arrived while the item is at {node}")
                continue
            if result.issue_id != issue_id:
                self._refuse(f"a result for issue {result.issue_id} is not for the open step")
                continue
            finished = await _call(
                ActivityNameType.FINISH_STEP,
                FinishStepInput(
                    work_item_id=start.work_item_id,
                    programme=start.programme,
                    visit=visit,
                    result=result,
                ),
                StepFinished,
            )
            if finished.next_node is not None:
                return finished.next_node
            if self._stop is not None:
                continue
            self._progress = self._progress.model_copy(
                update={"missing": finished.missing, "last_refusal": finished.refused}
            )

    def _refuse(self, reason: str) -> None:
        self._progress = self._progress.model_copy(update={"last_refusal": reason})

    @staticmethod
    def _result(
        start: StepWorkflowInput,
        state: StepRunStateType,
        node: str,
        holder: str | None,
        trail: list[str],
    ) -> StepWorkflowResult:
        return StepWorkflowResult(
            work_item_id=start.work_item_id,
            state=state,
            node=node,
            holder=holder,
            trail=tuple(trail),
        )


@workflow.defn
class GatePollingWorkflow:
    """One recheck of the open gates and one sweep of the governed branches, on a schedule."""

    @workflow.run
    async def run(self, target: SkeletonStepInput) -> None:
        await _call(ActivityNameType.RECHECK_OPEN_GATES, target, RecheckResult)
        await _call(ActivityNameType.SWEEP_GOVERNED_BRANCHES, target, SweepResult)


@workflow.defn
class AssignmentWatchWorkflow:
    """One sweep of Paperclip's assignments against the ledger, on a schedule."""

    @workflow.run
    async def run(self, target: AssignmentWatchInput) -> None:
        await _call(ActivityNameType.SWEEP_STEP_ASSIGNMENTS, target, AssignmentWatchResult)
