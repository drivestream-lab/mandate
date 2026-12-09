"""Activities for operator triggers: thin adapters over business services (ADR-001)."""

from injector import inject
from temporalio import activity

from src.business_services.operator.trigger_record_service import TriggerRecordService
from src.models.workflow_models import ActivityNameType, RecordedTrigger, TriggerRecord


class OperatorActivities:
    @inject
    def __init__(self, triggers: TriggerRecordService) -> None:
        self._triggers = triggers

    @activity.defn(name=ActivityNameType.RECORD_OPERATOR_TRIGGER.value)
    async def record_operator_trigger(self, record: TriggerRecord) -> RecordedTrigger:
        return await self._triggers.record(record)
