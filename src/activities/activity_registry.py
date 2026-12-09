"""Every activity the worker registers, by the name workflows call it with, built from the
container. The registry test checks each name in ActivityNameType is here; each handler's
@activity.defn takes its name from the same enum member."""

from collections.abc import Awaitable, Callable

from injector import Injector

from src.activities.handoff_activities import HandoffActivities
from src.activities.hiring_activities import HiringActivities
from src.activities.intake_activities import IntakeActivities
from src.models.hiring_models import (
    HireReport,
    ProfileCheckReport,
    ReadinessReport,
    ToolAccessReport,
)
from src.activities.operator_activities import OperatorActivities
from src.models.desk_models import CheckRun
from src.models.initiative_models import InitiativeOpening, OpenStep
from src.models.workflow_models import (
    ActivityNameType,
    CloseInitiativeRequest,
    HireStepRequest,
    OpenInitiativeRequest,
    OpenStepRequest,
    ProgrammeInput,
    ProgrammeTriggerRecord,
    ReadinessRecord,
    RecordedTrigger,
    StepCheckRequest,
    TriggerRecord,
)

type ActivityHandler = (
    Callable[[TriggerRecord], Awaitable[RecordedTrigger]]
    | Callable[[StepCheckRequest], Awaitable[CheckRun]]
    | Callable[[ProgrammeTriggerRecord], Awaitable[RecordedTrigger]]
    | Callable[[ProgrammeInput], Awaitable[HireReport]]
    | Callable[[HireStepRequest], Awaitable[ToolAccessReport]]
    | Callable[[HireStepRequest], Awaitable[ProfileCheckReport]]
    | Callable[[HireStepRequest], Awaitable[ReadinessReport]]
    | Callable[[ReadinessRecord], Awaitable[RecordedTrigger]]
    | Callable[[OpenInitiativeRequest], Awaitable[InitiativeOpening]]
    | Callable[[OpenStepRequest], Awaitable[OpenStep]]
    | Callable[[CloseInitiativeRequest], Awaitable[None]]
)


def activity_handlers(container: Injector) -> dict[ActivityNameType, ActivityHandler]:
    operator = container.get(OperatorActivities)
    handoff = container.get(HandoffActivities)
    hiring = container.get(HiringActivities)
    intake = container.get(IntakeActivities)
    return {
        ActivityNameType.RECORD_OPERATOR_TRIGGER: operator.record_operator_trigger,
        ActivityNameType.RUN_STEP_CHECK: handoff.run_step_check,
        ActivityNameType.RECORD_PROGRAMME_TRIGGER: hiring.record_programme_trigger,
        ActivityNameType.HIRE_AGENTS: hiring.hire_agents,
        ActivityNameType.SET_TOOL_ACCESS: hiring.set_tool_access,
        ActivityNameType.CHECK_PROFILES: hiring.check_profiles,
        ActivityNameType.CHECK_READINESS: hiring.check_readiness,
        ActivityNameType.RECORD_READINESS: hiring.record_readiness,
        ActivityNameType.OPEN_INITIATIVE: intake.open_initiative,
        ActivityNameType.OPEN_STEP: intake.open_step,
        ActivityNameType.CLOSE_INITIATIVE: intake.close_initiative,
    }
