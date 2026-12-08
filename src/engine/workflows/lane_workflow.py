"""The PM lane as a Temporal workflow: one per work item, walking the pinned graph a block at a time.

The workflow only sequences: it asks for a block's plan (which posts the notice), waits the rest of
the policy window with a timer, then runs the block. Every side effect is in the activities, each
idempotent, and the walk's state is stored on the item's row, so a restarted worker resumes where
the item stands. It continues as new after every block, so the history stays small. A person who
stepped in or put the hold label on pauses the item; removing the label resumes it, and any other
pause waits for a `resume` signal.
"""

from datetime import datetime, timedelta

from temporalio import workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import ActivityError

with workflow.unsafe.imports_passed_through():
    from pydantic import BaseModel, ConfigDict

    from src.engine.fleet.desk_rules import DeskWaitType, desk_wait_decision
    from src.models.lane_models import LaneState, LaneStatusType, NewWorkItemRequest
    from src.models.workflow_activity_models import (
        ActivityNameType,
        LaneBlockResult,
        LaneFailInput,
        LaneFailResult,
        LaneIntakeInput,
        LaneReleasedResult,
        LaneRunInput,
        LaneStateInput,
        LaneStateResult,
    )

_SHORT = timedelta(minutes=5)
_HOLD_POLL = timedelta(seconds=5)
_HOLD_POLL_MAX = timedelta(seconds=60)
_MERGE_POLL_MAX = timedelta(seconds=15)
"""A pull request left to a person is read more often: the walk goes on soon after the merge."""
_WAITS_BEFORE_NEW_RUN = 120
"""A long wait for a person starts a new run now and then, so its history stays small."""
_HEARTBEAT = timedelta(seconds=45)
"""A worker killed hard stops beating; the block is tried again within this time."""
_RETRIES = RetryPolicy(maximum_attempts=3, initial_interval=timedelta(seconds=2))
_DESK_WAITS_BEFORE_NEW_RUN = 100
"""A wait for a busy desk starts a new run after this many retries, so its history stays small.
Per retry: 11 events (the block's activity: scheduled, started, completed; the timer: started,
fired; and three workflow-task events after each of the two), so about 1,100 events per run at 100
retries, against Temporal's limit of 51,200. Each retry also writes the stored `LaneState` twice
(in the block's input and in its result): about 10 KB each when measured on a typical state, and at
most about 25 KB (60 history lines, a 6,000-character finding per node), so about 2 MB per run
typically and 5 MB at most, against Temporal's 50 MB. The time already waited is carried, so the
bound still ends in the named stop."""
_ONCE = RetryPolicy(maximum_attempts=1)
"""A block that failed in a way the walk could not name is not tried again blindly: it stops."""


class LaneInput(BaseModel):
    """What a lane workflow starts with: a new item's request, or the state to carry on from."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    work_item_id: str
    programme: str = ""
    meta_repo: str = ""
    request: NewWorkItemRequest | None = None
    state: LaneState | None = None
    desk_waited_seconds: float = 0.0
    """The time already spent waiting for a busy desk, carried across a new run."""


@workflow.defn
class LaneWorkflow:
    """Walks one work item along the pinned workflow."""

    def __init__(self) -> None:
        self._resume = False

    @workflow.signal
    def resume(self) -> None:
        """A person resumed the item."""
        self._resume = True

    @workflow.run
    async def run(self, start: LaneInput) -> LaneState:
        try:
            return await self._walk(start)
        except ActivityError as error:
            # An activity ran out of attempts: the item is marked failed with the reason (on its
            # row and in the ledger) before the workflow ends, so it never stays `running`.
            await workflow.execute_activity(
                ActivityNameType.LANE_FAIL.value,
                LaneFailInput(work_item_id=start.work_item_id, reason=str(error.cause or error)),
                result_type=LaneFailResult,
                start_to_close_timeout=_SHORT,
                retry_policy=_RETRIES,
            )
            raise

    async def _walk(self, start: LaneInput) -> LaneState:
        state = start.state
        if state is None:
            assert start.request is not None
            state = (
                await workflow.execute_activity(
                    ActivityNameType.LANE_INTAKE.value,
                    LaneIntakeInput(
                        work_item_id=start.work_item_id,
                        programme=start.programme,
                        meta_repo=start.meta_repo,
                        request=start.request,
                    ),
                    result_type=LaneStateResult,
                    start_to_close_timeout=_SHORT,
                    heartbeat_timeout=_HEARTBEAT,
                    retry_policy=_ONCE,
                )
            ).state
        if state.status in (LaneStatusType.COMPLETE, LaneStatusType.FAILED):
            return state
        if state.status is LaneStatusType.WAITING_FOR_HUMAN:
            state = await self._wait_for_a_person(state)
            if state.status in (LaneStatusType.COMPLETE, LaneStatusType.FAILED):
                return state  # a person cancelled the item on its escalation card
        plan = (
            await workflow.execute_activity(
                ActivityNameType.LANE_BEGIN_BLOCK.value,
                LaneStateInput(state=state),
                result_type=LaneBlockResult,
                start_to_close_timeout=_SHORT,
                retry_policy=_RETRIES,
            )
        ).plan
        if plan.window_ends_at is not None:
            remaining = datetime.fromisoformat(plan.window_ends_at) - workflow.now()
            if remaining > timedelta(0):
                await workflow.sleep(remaining)
        clock = plan.clock
        waited = start.desk_waited_seconds
        pause = clock.desk_retry_seconds
        retries = 0
        while True:
            ran = await workflow.execute_activity(
                ActivityNameType.LANE_RUN_BLOCK.value,
                LaneRunInput(plan=plan),
                result_type=LaneStateResult,
                start_to_close_timeout=timedelta(seconds=clock.block_timeout_seconds),
                heartbeat_timeout=_HEARTBEAT,
                retry_policy=RetryPolicy(
                    maximum_attempts=clock.block_attempts, initial_interval=timedelta(seconds=2)
                ),
            )
            if ran.desk_busy is None:
                break
            # The block's desk was busy and nothing ran: wait on a durable timer (a restarted worker
            # resumes it) and run the block again, without spending an attempt, until no step can
            # still be holding the desk.
            if desk_wait_decision(True, waited, clock.desk_limit_seconds) is DeskWaitType.STOP_BUSY:
                reason = (
                    f"stop: the desk stayed busy for {int(waited)} seconds, longer than a block "
                    f"can hold it ({ran.desk_busy}); a person must look at it"
                )
                await workflow.execute_activity(
                    ActivityNameType.LANE_FAIL.value,
                    LaneFailInput(work_item_id=start.work_item_id, reason=reason),
                    result_type=LaneFailResult,
                    start_to_close_timeout=_SHORT,
                    retry_policy=_RETRIES,
                )
                return state.model_copy(
                    update={"status": LaneStatusType.FAILED, "waiting_reason": reason}
                )
            if retries >= _DESK_WAITS_BEFORE_NEW_RUN:
                workflow.continue_as_new(
                    LaneInput(
                        work_item_id=state.work_item_id, state=state, desk_waited_seconds=waited
                    )
                )
            await workflow.sleep(pause)
            waited += pause
            retries += 1
            pause = min(pause * 2, clock.desk_retry_max_seconds)
        state = ran.state
        if state.status in (LaneStatusType.COMPLETE, LaneStatusType.FAILED):
            return state
        workflow.continue_as_new(LaneInput(work_item_id=state.work_item_id, state=state))

    async def _wait_for_a_person(self, state: LaneState) -> LaneState:
        """Wait until a person resumes the item, or, for a hold, until the label is gone. The poll
        backs off, and after a while a new run takes over, so the history stays small."""
        # A hold is released when its label goes, an escalation when its card is answered, and a
        # pull request left to a person when it is merged.
        held = (
            (state.waiting_reason or "").startswith("held")
            or state.escalation is not None
            or state.awaiting_merge
        )
        interval = _HOLD_POLL
        ceiling = _MERGE_POLL_MAX if state.awaiting_merge else _HOLD_POLL_MAX
        for _ in range(_WAITS_BEFORE_NEW_RUN):
            if self._resume:
                break
            try:
                await workflow.wait_condition(lambda: self._resume, timeout=interval)
            except TimeoutError:
                interval = min(interval * 2, ceiling)
                if (
                    held
                    and (
                        await workflow.execute_activity(
                            ActivityNameType.LANE_HOLD_RELEASED.value,
                            LaneStateInput(state=state),
                            result_type=LaneReleasedResult,
                            start_to_close_timeout=_SHORT,
                            retry_policy=_RETRIES,
                        )
                    ).released
                ):
                    break
        else:
            workflow.continue_as_new(LaneInput(work_item_id=state.work_item_id, state=state))
        self._resume = False
        return (
            await workflow.execute_activity(
                ActivityNameType.LANE_RESUME.value,
                LaneStateInput(state=state),
                result_type=LaneStateResult,
                start_to_close_timeout=_SHORT,
                retry_policy=_RETRIES,
            )
        ).state
