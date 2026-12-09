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

from src.models.hiring_models import (
    HireReport,
    ProfileCheckReport,
    ReadinessReport,
    ToolAccessReport,
)
from src.models.workflow_models import (
    ActivityNameType,
    HireStepRequest,
    HireStepResult,
    ProgrammeInput,
    ProgrammeReadiness,
    ProgrammeTrigger,
    ProgrammeTriggerRecord,
    ReadinessRecord,
    ReadinessStateType,
    RecordedTrigger,
)

PROGRAMME_PATCHES: tuple[str, ...] = ()

_RECORD_TIMEOUT = timedelta(seconds=30)
_HIRE_TIMEOUT = timedelta(minutes=10)
_READINESS_TIMEOUT = timedelta(minutes=20)
"""The test-opens wait on real agent runs (HiringSettings.model_check_timeout_seconds)."""
_RETRY = RetryPolicy(maximum_attempts=3)
_STEPS = ("agents", "tool-access", "profiles", "readiness")
"""The hire's steps, in order; the readiness names the one that failed."""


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
            state = await self._hire()
            self._hires += 1
            await workflow.execute_activity(
                ActivityNameType.RECORD_READINESS.value,
                ReadinessRecord(
                    programme=self._input,
                    hire=self._hires,
                    run_id=workflow.info().run_id,
                    manifest_hash=self._manifest_hash,
                    ready=state is ReadinessStateType.READY,
                    causes=[f"{s.step}: {s.detail}" for s in self._steps if not s.passed],
                ),
                result_type=RecordedTrigger,
                start_to_close_timeout=_RECORD_TIMEOUT,
                retry_policy=_RETRY,
            )
            self._state = state

    async def _hire(self) -> ReadinessStateType:
        """The hire's steps in order; the first that fails ends the hire not ready, with its cause."""
        try:
            report = await workflow.execute_activity(
                ActivityNameType.HIRE_AGENTS.value,
                self._input,
                result_type=HireReport,
                start_to_close_timeout=_HIRE_TIMEOUT,
                retry_policy=_RETRY,
            )
            self._manifest_hash = report.manifest_hash
            created = sum(1 for a in report.agents if a.created)
            self._passed("agents", f"{len(report.agents)} agents hired ({created} created)")
            request = HireStepRequest(
                programme=self._input,
                manifest_hash=report.manifest_hash,
                agent_ids={a.persona: a.agent_id for a in report.agents},
            )
            tools = await workflow.execute_activity(
                ActivityNameType.SET_TOOL_ACCESS.value,
                request,
                result_type=ToolAccessReport,
                start_to_close_timeout=_HIRE_TIMEOUT,
                retry_policy=_RETRY,
            )
            self._passed(
                "tool-access", f"{len(tools.connections)} connections, {len(tools.changes)} changes"
            )
            request = request.model_copy(
                update={"connections": {k.value: v for k, v in tools.connections.items()}}
            )
            profiles = await workflow.execute_activity(
                ActivityNameType.CHECK_PROFILES.value,
                request,
                result_type=ProfileCheckReport,
                start_to_close_timeout=_HIRE_TIMEOUT,
                retry_policy=_RETRY,
            )
            if profiles.causes:
                self._failed("profiles", "; ".join(profiles.causes))
                return ReadinessStateType.NOT_READY
            self._passed(
                "profiles", f"every effective profile as declared ({len(profiles.removed)} removed)"
            )
            readiness = await workflow.execute_activity(
                ActivityNameType.CHECK_READINESS.value,
                request,
                result_type=ReadinessReport,
                start_to_close_timeout=_READINESS_TIMEOUT,
                retry_policy=_RETRY,
            )
        except ActivityError as error:
            self._steps.append(
                HireStepResult(step=self._next_step(), passed=False, detail=_cause(error))
            )
            return ReadinessStateType.NOT_READY
        ready = True
        for step, checks in (("models", readiness.models), ("apps", readiness.apps)):
            failed = [f"{c.subject}: {c.detail}" for c in checks if not c.passed]
            if failed:
                self._failed(step, "; ".join(failed))
                ready = False
            else:
                self._passed(step, f"{len(checks)} checked")
        return ReadinessStateType.READY if ready else ReadinessStateType.NOT_READY

    def _failed(self, step: str, detail: str) -> None:
        self._steps.append(HireStepResult(step=step, passed=False, detail=detail[:2000]))

    def _passed(self, step: str, detail: str) -> None:
        self._steps.append(HireStepResult(step=step, passed=True, detail=detail))

    def _next_step(self) -> str:
        return _STEPS[len(self._steps)] if len(self._steps) < len(_STEPS) else "hire"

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
