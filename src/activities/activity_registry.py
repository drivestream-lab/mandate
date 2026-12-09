"""Every activity the worker registers, by the name workflows call it with, built from the
container. The registry test checks each name in ActivityNameType is here; each handler's
@activity.defn takes its name from the same enum member."""

from collections.abc import Awaitable, Callable

from injector import Injector

from src.activities.handoff_activities import HandoffActivities
from src.activities.operator_activities import OperatorActivities
from src.models.desk_models import CheckRun
from src.models.workflow_models import (
    ActivityNameType,
    RecordedTrigger,
    StepCheckRequest,
    TriggerRecord,
)

type ActivityHandler = (
    Callable[[TriggerRecord], Awaitable[RecordedTrigger]]
    | Callable[[StepCheckRequest], Awaitable[CheckRun]]
)


def activity_handlers(container: Injector) -> dict[ActivityNameType, ActivityHandler]:
    operator = container.get(OperatorActivities)
    handoff = container.get(HandoffActivities)
    return {
        ActivityNameType.RECORD_OPERATOR_TRIGGER: operator.record_operator_trigger,
        ActivityNameType.RUN_STEP_CHECK: handoff.run_step_check,
    }
