"""The initiative workflow skeleton (ADR-003): one per initiative, input in @workflow.init, a tool
call as an Update answered by check.py on the desk, operator triggers as Updates that are recorded in
the ledger by an activity before they take effect, and the position as a query.

Versioning: every change to this workflow's logic goes behind workflow.patched(<id>) with an id
from WORKFLOW_PATCHES, so running workflows replay on the code they started with.
"""

from datetime import timedelta

from temporalio import workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import ActivityError, ApplicationError

from src.engine.handoff_rules import handoff_answer
from src.engine.workflow_rules import TriggerRefusedError, state_after
from src.models.desk_models import CheckRun
from src.engine.handoff.entitlement_rules import handoff_refusal
from src.models.handoff_models import (
    FinishStepRequest,
    HandoffReview,
    HandoffReviewRequest,
    StepCommit,
    StepCommitRequest,
)
from src.models.initiative_models import (
    InitiativeOpening,
    InitiativeTree,
    OpenStep,
    RouteDecision,
    RouteKindType,
)
from src.models.tool_models import (
    Finding,
    HandoffAnswer,
    HandoffRefusalType,
    HandoffStatusType,
)
from src.models.workflow_models import (
    ActivityNameType,
    CloseInitiativeRequest,
    InitiativeInput,
    InitiativePosition,
    LaneMoveRequest,
    OpenInitiativeRequest,
    OpenStepRequest,
    OperatorTrigger,
    OperatorTriggerType,
    RecordedTrigger,
    RouteRequest,
    StepCheckRequest,
    ToolCall,
    TriggerRecord,
    WorkflowStateType,
)

TOOL_CALL_WAITS_WHILE_PAUSED = "tool-call-waits-while-paused"
"""A paused initiative runs no check: a tool call waits for resume, so the caller is answered
`queued` inside the gateway's timeout and the call goes on after resume (A4)."""
INITIATIVE_INTAKE = "initiative-intake"
"""An initiative started by intake opens its branch, desk, root and lane issues and its first
step (INT-01) before it takes any call."""
HANDOFF_END_TO_END = "handoff-end-to-end"
"""A handoff is reviewed for the open step only (entitlement, check.py, manifest, pin paths); an
accepted one is committed by the forge, the step closed and the lane moved on (HND-01 to HND-03)."""
LANE_ROUTER = "lane-router"
"""After a step closes, the router moves the lane by the pin (RTE-02, RTE-03)."""
WORKFLOW_PATCHES: tuple[str, ...] = (
    TOOL_CALL_WAITS_WHILE_PAUSED,
    INITIATIVE_INTAKE,
    HANDOFF_END_TO_END,
    LANE_ROUTER,
)
"""Patch ids in force, oldest first; workflow_version is how many are applied."""

_ACTIVITY_TIMEOUT = timedelta(seconds=30)
_CHECK_TIMEOUT = timedelta(minutes=5)
"""A first desk prepare clones the repo; the caller is answered `queued` long before this."""
_INTAKE_TIMEOUT = timedelta(minutes=5)
"""Intake clones the repo for a first desk."""
_RETRY = RetryPolicy(maximum_attempts=5)


@workflow.defn(name="InitiativeWorkflow")
class InitiativeWorkflow:
    @workflow.init
    def __init__(self, initiative: InitiativeInput) -> None:
        self._input = initiative
        self._state = WorkflowStateType.RUNNING
        self._triggers: list[OperatorTriggerType] = []
        self._tool_calls = 0
        self._tree: InitiativeTree | None = None
        self._open: OpenStep | None = None
        self._steps: list[OpenStep] = []
        self._accepted: list[HandoffReview] = []
        self._answered: dict[str, HandoffAnswer] = {}
        self._held: str | None = None
        self._version = sum(1 for patch in WORKFLOW_PATCHES if workflow.patched(patch))

    @workflow.run
    async def run(self, initiative: InitiativeInput) -> InitiativePosition:
        if initiative.intake is not None and workflow.patched(INITIATIVE_INTAKE):
            opening = await workflow.execute_activity(
                ActivityNameType.OPEN_INITIATIVE.value,
                OpenInitiativeRequest(initiative=initiative),
                result_type=InitiativeOpening,
                start_to_close_timeout=_INTAKE_TIMEOUT,
                retry_policy=_RETRY,
            )
            self._tree = opening.tree
            await self._open_step(opening.tree, opening.entry, None)
            if workflow.patched(HANDOFF_END_TO_END):
                await self._walk(opening.tree)
        await workflow.wait_condition(
            lambda: self._state is WorkflowStateType.STOPPED and workflow.all_handlers_finished()
        )
        if self._tree is not None:
            await workflow.execute_activity(
                ActivityNameType.CLOSE_INITIATIVE.value,
                CloseInitiativeRequest(
                    initiative=initiative, tree=self._tree, reason="the initiative was stopped"
                ),
                start_to_close_timeout=_ACTIVITY_TIMEOUT,
                retry_policy=_RETRY,
            )
        return self.position()

    async def _walk(self, tree: InitiativeTree) -> None:
        """The lane's loop: each accepted handoff is committed, its step closed, and the lane
        moved on, until the initiative stops."""
        while True:
            await workflow.wait_condition(
                lambda: bool(self._accepted) or self._state is WorkflowStateType.STOPPED
            )
            if self._state is WorkflowStateType.STOPPED:
                return
            await workflow.wait_condition(lambda: self._state is not WorkflowStateType.PAUSED)
            review = self._accepted.pop(0)
            step = self._open
            if step is None:
                continue
            try:
                await workflow.execute_activity(
                    ActivityNameType.COMMIT_STEP.value,
                    StepCommitRequest(initiative=self._input, tree=tree, step=step, review=review),
                    result_type=StepCommit,
                    start_to_close_timeout=_CHECK_TIMEOUT,
                    retry_policy=_RETRY,
                )
            except ActivityError as error:
                self._held = f"the forge commit of {step.node} failed: {error.cause or error}"
                continue
            await self._finish(tree, step, f"Handed off and committed: {review.outcome}.")
            self._open = None
            if review.outcome is not None and workflow.patched(LANE_ROUTER):
                await self._route(tree, step, review.outcome)

    async def _route(self, tree: InitiativeTree, step: OpenStep, outcome: str) -> None:
        """Move the lane where the pin says: open the next step, hold, or close the lane."""
        rounds: dict[str, int] = {}
        for opened in self._steps:
            rounds[opened.node] = rounds.get(opened.node, 0) + 1
        decision = await workflow.execute_activity(
            ActivityNameType.ROUTE_STEP.value,
            RouteRequest(
                initiative=self._input, tree=tree, step=step, outcome=outcome, rounds=rounds
            ),
            result_type=RouteDecision,
            start_to_close_timeout=_ACTIVITY_TIMEOUT,
            retry_policy=_RETRY,
        )
        passed = (
            f"Passed the non-blocking gate(s) {', '.join(decision.passed_gates)}; their visit "
            "comes with the gates wave."
            if decision.passed_gates
            else None
        )
        if decision.kind in (RouteKindType.OPEN_STEP, RouteKindType.AUTHORISE):
            await self._open_step(tree, decision.node, passed)
            return
        if decision.kind is RouteKindType.CLOSE_LANE:
            await self._move_lane(
                ActivityNameType.CLOSE_LANE, tree, decision, f"{step.node} ended {outcome}"
            )
            return
        reasons = {
            RouteKindType.HOLD_AT_GATE: f"the blocking gate {decision.node} decides next",
            RouteKindType.ESCALATE: (
                f"{decision.node} ran {decision.round} rounds, its cap: its owner decides"
            ),
            RouteKindType.LEAVE_LANE: f"{decision.node} is the next lane's; it opens later",
            RouteKindType.RUN_ACTION: f"{decision.node} runs without authorisation",
        }
        self._held = reasons[decision.kind]
        await self._move_lane(ActivityNameType.HOLD_LANE, tree, decision, self._held)

    async def _move_lane(
        self,
        activity_name: ActivityNameType,
        tree: InitiativeTree,
        decision: RouteDecision,
        reason: str,
    ) -> None:
        await workflow.execute_activity(
            activity_name.value,
            LaneMoveRequest(initiative=self._input, tree=tree, decision=decision, reason=reason),
            start_to_close_timeout=_ACTIVITY_TIMEOUT,
            retry_policy=_RETRY,
        )

    async def _finish(self, tree: InitiativeTree, step: OpenStep, reason: str) -> None:
        await workflow.execute_activity(
            ActivityNameType.FINISH_STEP.value,
            FinishStepRequest(initiative=self._input, tree=tree, step=step, reason=reason),
            start_to_close_timeout=_ACTIVITY_TIMEOUT,
            retry_policy=_RETRY,
        )

    @workflow.update
    async def tool_call(self, call: ToolCall) -> HandoffAnswer:
        """handoff: reviewed for the open step on the desk, as an activity; an accepted one is
        queued for the lane's loop, and the same call again gets the same answer."""
        self._tool_calls += 1
        sequence = self._tool_calls
        if workflow.patched(TOOL_CALL_WAITS_WHILE_PAUSED):
            await workflow.wait_condition(lambda: self._state is not WorkflowStateType.PAUSED)
            if self._state is WorkflowStateType.STOPPED:
                raise ApplicationError(
                    "the initiative was stopped while the call waited", type="Stopped"
                )
        if workflow.patched(HANDOFF_END_TO_END):
            return await self._review(call, sequence)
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

    async def _review(self, call: ToolCall, sequence: int) -> HandoffAnswer:
        step = self._open
        tree = self._tree
        if step is not None and step.issue_id in self._answered:
            return self._answered[step.issue_id]
        refusal = handoff_refusal(step, call)
        if step is None or tree is None:
            return HandoffAnswer(
                status=HandoffStatusType.REFUSED,
                refusal=HandoffRefusalType.NOT_ENTITLED,
                initiative=call.initiative,
                step=call.step,
                findings=[Finding(code="not-entitled", message=refusal or "no open step")],
            )
        review = await workflow.execute_activity(
            ActivityNameType.REVIEW_HANDOFF.value,
            HandoffReviewRequest(
                initiative=self._input, tree=tree, step=step, call=call, sequence=sequence
            ),
            result_type=HandoffReview,
            start_to_close_timeout=_CHECK_TIMEOUT,
            retry_policy=_RETRY,
        )
        if review.answer.status is HandoffStatusType.ACCEPTED and self._open == step:
            self._answered[step.issue_id] = review.answer
            self._accepted.append(review)
        return review.answer

    async def _open_step(self, tree: InitiativeTree, node: str, note: str | None) -> OpenStep:
        """Open the pin's node under the lane: its next round when it ran before."""
        round_number = 1 + sum(1 for step in self._steps if step.node == node)
        opened = await workflow.execute_activity(
            ActivityNameType.OPEN_STEP.value,
            OpenStepRequest(
                initiative=self._input, tree=tree, node=node, round=round_number, note=note
            ),
            result_type=OpenStep,
            start_to_close_timeout=_ACTIVITY_TIMEOUT,
            retry_policy=_RETRY,
        )
        self._open = opened
        self._steps.append(opened)
        return opened

    @workflow.query
    def position(self) -> InitiativePosition:
        return InitiativePosition(
            programme=self._input.programme,
            initiative=self._input.initiative,
            state=self._state,
            triggers=list(self._triggers),
            tool_calls=self._tool_calls,
            workflow_version=self._version,
            tree=self._tree,
            open_step=self._open,
            steps=list(self._steps),
            held=self._held,
        )
