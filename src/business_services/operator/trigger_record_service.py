"""Records an operator trigger in the ledger before the initiative workflow acts on it (OPS-02)."""

from injector import inject

from src.business_services.base_business_service import BaseBusinessService
from src.business_services.ledger.ledger_service import LedgerService
from src.configs.app_settings import AppSettings
from src.engine.ledger.idempotency_key import idempotency_key
from src.models.ledger_models import LedgerEntryDraft, LedgerEntryType, VersionStamp
from src.models.workflow_models import RecordedTrigger, TriggerRecord


class TriggerRecordService(BaseBusinessService):
    @inject
    def __init__(self, ledger: LedgerService) -> None:
        super().__init__()
        self._ledger = ledger
        self._release = AppSettings.get_instance().release

    async def record(self, record: TriggerRecord) -> RecordedTrigger:
        """One entry per trigger: the key is the initiative and the trigger's number in its
        workflow, so a retried activity writes once (LED-03)."""
        initiative = record.initiative
        draft = LedgerEntryDraft(
            idempotency_key=idempotency_key(
                initiative.programme,
                initiative.initiative,
                None,
                record.sequence,
                f"operator-{record.trigger.trigger.value}",
            ),
            entry_type=LedgerEntryType.OPERATOR_TRIGGER,
            programme=initiative.programme,
            initiative=initiative.initiative,
            actor=record.trigger.operator,
            version_stamp=VersionStamp(
                pin=initiative.pin,
                paperclip_build=initiative.paperclip_build,
                mandate_release=self._release,
            ),
            payload={"trigger": record.trigger.trigger.value, "reason": record.trigger.reason},
        )
        return RecordedTrigger(entry=await self._ledger.record(draft))
