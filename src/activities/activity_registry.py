"""Every activity the worker registers, by the name workflows call it with, built from the
container. The registry test checks each name in ActivityNameType is here; each handler's
@activity.defn takes its name from the same enum member."""

from collections.abc import Awaitable, Callable

from injector import Injector

from src.activities.operator_activities import OperatorActivities
from src.models.workflow_models import ActivityNameType, RecordedTrigger, TriggerRecord

type ActivityHandler = Callable[[TriggerRecord], Awaitable[RecordedTrigger]]


def activity_handlers(container: Injector) -> dict[ActivityNameType, ActivityHandler]:
    operator = container.get(OperatorActivities)
    return {ActivityNameType.RECORD_OPERATOR_TRIGGER: operator.record_operator_trigger}
