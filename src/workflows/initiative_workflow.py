"""The initiative workflow skeleton (ADR-003): one per initiative, input in @workflow.init, a tool
call as an Update (sent with update-with-start) answered by check.py on the desk, operator triggers as Updates that are recorded in
the ledger by an activity before they take effect, and the position as a query.

Versioning: every change to this workflow's logic goes behind workflow.patched(<id>) with an id
from WORKFLOW_PATCHES, so running workflows replay on the code they started with.
"""

from datetime import timedelta

from temporalio import workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import ApplicationError

from src.engine.handoff_rules import handoff_answer
from src.engine.workflow_rules import TriggerRefusedError, state_after
from src.models.desk_models import CheckRun
from src.models.tool_models import HandoffAnswer
from src.models.workflow_models import (
    ActivityNameType,
    InitiativeInput,
    InitiativePosition,
    OperatorTrigger,
    OperatorTriggerType,
    RecordedTrigger,
    StepCheckRequest,
    ToolCall,
    TriggerRecord,
    WorkflowStateType,
)

TOOL_CALL_WAITS_WHILE_PAUSED = "tool-call-waits-while-paused"
"""A paused initiative runs no check: a tool call waits for resume, so the caller is answered
`queued` inside the gateway's timeout and the call goes on after resume (A4)."""
WORKFLOW_PATCHES: tuple[str, ...] = (TOOL_CALL_WAITS_WHILE_PAUSED,)
"""Patch ids in force, oldest first; workflow_version is how many are applied."""

_ACTIVITY_TIMEOUT = timedelta(seconds=30)
_CHECK_TIMEOUT = timedelta(minutes=5)
"""A first desk prepare clones the repo; the caller is answered `queued` long before this."""
_RETRY = RetryPolicy(maximum_attempts=5)


@workflow.defn(name="InitiativeWorkflow")
class InitiativeWorkflow:
    @workflow.init
    def __init__(self, initiative: InitiativeInput) -> None:
        self._input = initiative
        self._state = WorkflowStateType.RUNNING
        self._triggers: list[OperatorTriggerType] = []
        self._tool_calls = 0
        self._version = sum(1 for patch in WORKFLOW_PATCHES if workflow.patched(patch))

    @workflow.run
    async def run(self, initiative: InitiativeInput) -> InitiativePosition:
        await workflow.wait_condition(
            lambda: self._state is WorkflowStateType.STOPPED and workflow.all_handlers_finished()
        )
        return self.position()

    @workflow.update
    async def tool_call(self, call: ToolCall) -> HandoffAnswer:
        """handoff: check.py for the step on the desk, as an activity, and its typed answer."""
        self._tool_calls += 1
        if workflow.patched(TOOL_CALL_WAITS_WHILE_PAUSED):
            await workflow.wait_condition(lambda: self._state is not WorkflowStateType.PAUSED)
            if self._state is WorkflowStateType.STOPPED:
                raise ApplicationError(
                    "the initiative was stopped while the call waited", type="Stopped"
                )
        run = await workflow.execute_activity(
            ActivityNameType.RUN_STEP_CHECK.value,
            StepCheckRequest(initiative=self._input, step=call.step),
            result_type=CheckRun,
            start_to_close_timeout=_CHECK_TIMEOUT,
            retry_policy=_RETRY,
        )
        return handoff_answer(call.initiative, call.step, call.handoff_path, run)

    @tool_call.validator
    def validate_tool_call(self, call: ToolCall) -> None:
        if call.tool != "handoff":
            raise ValueError(f"{call.tool} is not a tool this workflow answers")
        if call.initiative != self._input.initiative:
            raise ValueError(f"the call names {call.initiative}, not {self._input.initiative}")
        if self._state is WorkflowStateType.STOPPED:
            raise ValueError("the initiative is stopped")

    @workflow.update
    async def operator_trigger(self, trigger: OperatorTrigger) -> InitiativePosition:
        try:
            next_state = state_after(self._state, trigger.trigger)
        except TriggerRefusedError as error:
            raise ApplicationError(str(error), type="TriggerRefused", non_retryable=True) from error
        await workflow.execute_activity(
            ActivityNameType.RECORD_OPERATOR_TRIGGER.value,
            TriggerRecord(
                initiative=self._input,
                trigger=trigger,
                sequence=len(self._triggers) + 1,
            ),
            result_type=RecordedTrigger,
            start_to_close_timeout=_ACTIVITY_TIMEOUT,
            retry_policy=_RETRY,
        )
        self._triggers.append(trigger.trigger)
        self._state = next_state
        return self.position()

    @operator_trigger.validator
    def validate_operator_trigger(self, trigger: OperatorTrigger) -> None:
        try:
            state_after(self._state, trigger.trigger)
        except TriggerRefusedError as error:
            raise ValueError(str(error)) from error

    @workflow.query
    def position(self) -> InitiativePosition:
        return InitiativePosition(
            programme=self._input.programme,
            initiative=self._input.initiative,
            state=self._state,
            triggers=list(self._triggers),
            tool_calls=self._tool_calls,
            workflow_version=self._version,
        )
