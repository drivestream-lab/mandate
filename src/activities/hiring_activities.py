"""Activities for hiring: thin adapters over business services (ADR-001). A HireFailedError is a
cause, not a fault: it fails the activity without retries so the workflow shows it."""

from injector import inject
from temporalio import activity
from temporalio.exceptions import ApplicationError

from src.business_services.hiring.programme_hire_service import (
    HireFailedError,
    ProgrammeHireService,
)
from src.models.hiring_models import (
    HireReport,
    ProfileCheckReport,
    ReadinessReport,
    ToolAccessReport,
)
from src.models.workflow_models import (
    ActivityNameType,
    HireStepRequest,
    ProgrammeInput,
    ProgrammeTriggerRecord,
    ReadinessRecord,
    RecordedTrigger,
)


class HiringActivities:
    @inject
    def __init__(self, hire: ProgrammeHireService) -> None:
        self._hire = hire

    @activity.defn(name=ActivityNameType.RECORD_PROGRAMME_TRIGGER.value)
    async def record_programme_trigger(self, record: ProgrammeTriggerRecord) -> RecordedTrigger:
        return await self._hire.record_trigger(record)

    @activity.defn(name=ActivityNameType.HIRE_AGENTS.value)
    async def hire_agents(self, programme: ProgrammeInput) -> HireReport:
        try:
            return await self._hire.hire_agents(programme)
        except HireFailedError as error:
            raise ApplicationError(str(error), type="HireFailed", non_retryable=True) from error

    @activity.defn(name=ActivityNameType.SET_TOOL_ACCESS.value)
    async def set_tool_access(self, request: HireStepRequest) -> ToolAccessReport:
        try:
            return await self._hire.set_tool_access(request)
        except HireFailedError as error:
            raise ApplicationError(str(error), type="HireFailed", non_retryable=True) from error

    @activity.defn(name=ActivityNameType.CHECK_PROFILES.value)
    async def check_profiles(self, request: HireStepRequest) -> ProfileCheckReport:
        try:
            return await self._hire.check_profiles(request)
        except HireFailedError as error:
            raise ApplicationError(str(error), type="HireFailed", non_retryable=True) from error

    @activity.defn(name=ActivityNameType.CHECK_READINESS.value)
    async def check_readiness(self, request: HireStepRequest) -> ReadinessReport:
        try:
            return await self._hire.check_readiness(request)
        except HireFailedError as error:
            raise ApplicationError(str(error), type="HireFailed", non_retryable=True) from error

    @activity.defn(name=ActivityNameType.RECORD_READINESS.value)
    async def record_readiness(self, record: ReadinessRecord) -> RecordedTrigger:
        return await self._hire.record_readiness(record)
