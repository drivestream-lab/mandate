"""The scheduled sweep of Paperclip's assignments against the ledger, as a Temporal workflow.

The workflow only calls the sweep activity by name with a typed payload; what the sweep finds is
the assignment-watch service's business. It is started by a Temporal schedule, never inside a
work item's run.
"""

from datetime import timedelta

from temporalio import workflow
from temporalio.common import RetryPolicy

with workflow.unsafe.imports_passed_through():
    from src.models.workflow_activity_models import (
        ActivityNameType,
        AssignmentWatchInput,
        AssignmentWatchResult,
    )

_SWEEP_TIMEOUT = timedelta(minutes=15)
_RETRIES = RetryPolicy(maximum_attempts=3, initial_interval=timedelta(seconds=1))
"""The sweep is idempotent (escalations are recorded once per change), so it may run again."""


@workflow.defn
class AssignmentWatchWorkflow:
    """One sweep of Paperclip's assignments against the ledger, on a schedule."""

    @workflow.run
    async def run(self, target: AssignmentWatchInput) -> None:
        await workflow.execute_activity(
            ActivityNameType.SWEEP_STEP_ASSIGNMENTS.value,
            target,
            result_type=AssignmentWatchResult,
            start_to_close_timeout=_SWEEP_TIMEOUT,
            retry_policy=_RETRIES,
        )
