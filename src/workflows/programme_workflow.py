"""The programme workflow (ADR-003, ADR-009): one per programme. A hire trigger from the operator
ingress is recorded in the ledger before it takes effect; the workflow then hires, step by step
as activities, and keeps the programme's readiness as a query. Triggers that arrive while a hire
runs are coalesced into one more hire.

Versioning: every change to this workflow's logic goes behind workflow.patched(<id>) with an id
from PROGRAMME_PATCHES, so running workflows replay on the code they started with.
"""

from datetime import timedelta

from temporalio import workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import ActivityError, ApplicationError

from src.models.hiring_models import HireReport
from src.models.workflow_models import (
    ActivityNameType,
    HireStepResult,
    ProgrammeInput,
    ProgrammeReadiness,
    ProgrammeTrigger,
    ProgrammeTriggerRecord,
    ReadinessStateType,
    RecordedTrigger,
)

PROGRAMME_PATCHES: tuple[str, ...] = ()

_RECORD_TIMEOUT = timedelta(seconds=30)
_HIRE_TIMEOUT = timedelta(minutes=10)
_RETRY = RetryPolicy(maximum_attempts=3)


@workflow.defn(name="ProgrammeWorkflow")
class ProgrammeWorkflow:
    @workflow.init
    def __init__(self, programme: ProgrammeInput) -> None:
        self._input = programme
        self._state = ReadinessStateType.NOT_HIRED
        self._triggers = 0
        self._pending = 0
        self._hires = 0
        self._manifest_hash: str | None = None
        self._steps: list[HireStepResult] = []

    @workflow.run
    async def run(self, programme: ProgrammeInput) -> ProgrammeReadiness:
        while True:
            await workflow.wait_condition(lambda: self._pending > 0)
            self._pending = 0
            self._state = ReadinessStateType.HIRING
            self._steps = []
            self._state = await self._hire()
            self._hires += 1

    async def _hire(self) -> ReadinessStateType:
        try:
            report = await workflow.execute_activity(
                ActivityNameType.HIRE_AGENTS.value,
                self._input,
                result_type=HireReport,
                start_to_close_timeout=_HIRE_TIMEOUT,
                retry_policy=_RETRY,
            )
        except ActivityError as error:
            self._steps.append(HireStepResult(step="agents", passed=False, detail=_cause(error)))
            return ReadinessStateType.NOT_READY
        self._manifest_hash = report.manifest_hash
        created = sum(1 for a in report.agents if a.created)
        self._steps.append(
            HireStepResult(
                step="agents",
                passed=True,
                detail=f"{len(report.agents)} agents hired ({created} created)",
            )
        )
        return ReadinessStateType.NOT_READY

    @workflow.update
    async def hire(self, trigger: ProgrammeTrigger) -> ProgrammeReadiness:
        """Record the trigger, then ask for a hire; the answer does not wait for the hire."""
        self._triggers += 1
        await workflow.execute_activity(
            ActivityNameType.RECORD_PROGRAMME_TRIGGER.value,
            ProgrammeTriggerRecord(programme=self._input, trigger=trigger, sequence=self._triggers),
            result_type=RecordedTrigger,
            start_to_close_timeout=_RECORD_TIMEOUT,
            retry_policy=_RETRY,
        )
        self._pending += 1
        if self._state is not ReadinessStateType.HIRING:
            self._state = ReadinessStateType.HIRING
        return self.readiness()

    @workflow.query
    def readiness(self) -> ProgrammeReadiness:
        return ProgrammeReadiness(
            programme=self._input.programme,
            state=self._state,
            hires=self._hires,
            manifest_hash=self._manifest_hash,
            steps=list(self._steps),
        )


def _cause(error: ActivityError) -> str:
    cause = error.cause
    if isinstance(cause, ApplicationError):
        return f"{cause.type}: {cause.message}"[:500]
    return str(cause or error)[:500]
