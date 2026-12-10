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
from src.models.handoff_models import (
    AuthorisationRecord,
    FinishStepRequest,
    HandoffReview,
    HandoffReviewRequest,
    PullRequestRef,
    PullRequestRequest,
    StepCommit,
    StepCommitRequest,
)
from src.models.initiative_models import InitiativeOpening, OpenStep, RouteDecision, StepRecovery
from src.models.workflow_models import (
    ActivityNameType,
    CloseInitiativeRequest,
    HireStepRequest,
    LaneMoveRequest,
    OpenInitiativeRequest,
    OpenStepRequest,
    ProgrammeInput,
    ProgrammeTriggerRecord,
    ReadinessRecord,
    RouteRequest,
    StepRecoveryRequest,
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
    | Callable[[HandoffReviewRequest], Awaitable[HandoffReview]]
    | Callable[[StepCommitRequest], Awaitable[StepCommit]]
    | Callable[[FinishStepRequest], Awaitable[None]]
    | Callable[[RouteRequest], Awaitable[RouteDecision]]
    | Callable[[LaneMoveRequest], Awaitable[None]]
    | Callable[[AuthorisationRecord], Awaitable[None]]
    | Callable[[PullRequestRequest], Awaitable[PullRequestRef]]
    | Callable[[StepRecoveryRequest], Awaitable[StepRecovery]]
)


def activity_handlers(container: Injector) -> dict[ActivityNameType, ActivityHandler]:
    operator = container.get(OperatorActivities)
    handoff = container.get(HandoffActivities)
    hiring = container.get(HiringActivities)
    intake = container.get(IntakeActivities)
    return {
        ActivityNameType.RECORD_OPERATOR_TRIGGER: operator.record_operator_trigger,
        ActivityNameType.RUN_STEP_CHECK: handoff.run_step_check,
        ActivityNameType.REVIEW_HANDOFF: handoff.review_handoff,
        ActivityNameType.COMMIT_STEP: handoff.commit_step,
        ActivityNameType.FINISH_STEP: handoff.finish_step,
        ActivityNameType.RECORD_AUTHORISATION: handoff.record_authorisation,
        ActivityNameType.OPEN_PULL_REQUEST: handoff.open_pull_request,
        ActivityNameType.RECORD_PROGRAMME_TRIGGER: hiring.record_programme_trigger,
        ActivityNameType.HIRE_AGENTS: hiring.hire_agents,
        ActivityNameType.SET_TOOL_ACCESS: hiring.set_tool_access,
        ActivityNameType.CHECK_PROFILES: hiring.check_profiles,
        ActivityNameType.CHECK_READINESS: hiring.check_readiness,
        ActivityNameType.RECORD_READINESS: hiring.record_readiness,
        ActivityNameType.OPEN_INITIATIVE: intake.open_initiative,
        ActivityNameType.OPEN_STEP: intake.open_step,
        ActivityNameType.CLOSE_INITIATIVE: intake.close_initiative,
        ActivityNameType.ROUTE_STEP: intake.route_step,
        ActivityNameType.HOLD_LANE: intake.hold_lane,
        ActivityNameType.CLOSE_LANE: intake.close_lane,
        ActivityNameType.RECOVER_STEP: intake.recover_step,
    }
