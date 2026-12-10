"""Activity bindings: each activity class is a singleton over its business services."""

from injector import Binder, Module, singleton

from src.activities.handoff_activities import HandoffActivities
from src.activities.hiring_activities import HiringActivities
from src.activities.intake_activities import IntakeActivities
from src.activities.operator_activities import OperatorActivities


class ActivitiesModule(Module):
    def configure(self, binder: Binder) -> None:
        binder.bind(OperatorActivities, scope=singleton)
        binder.bind(HandoffActivities, scope=singleton)
        binder.bind(HiringActivities, scope=singleton)
        binder.bind(IntakeActivities, scope=singleton)
