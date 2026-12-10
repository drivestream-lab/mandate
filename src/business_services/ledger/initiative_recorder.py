"""Records an initiative's acts in the ledger under the pin's version stamp (LED-02, ER-05). Every
entry carries payload.root_issue_id, so the initiative's tree can be found from its entries."""

from injector import inject
from pydantic import JsonValue

from src.business_services.base_business_service import BaseBusinessService
from src.business_services.ledger.ledger_service import LedgerService
from src.business_services.ledger.version_stamp import act_stamp
from src.business_services.pin.pin_service import PinService
from src.engine.ledger.idempotency_key import idempotency_key
from src.models.initiative_models import InitiativeTree
from src.models.ledger_models import LedgerEntryDraft, LedgerEntryType
from src.models.workflow_models import InitiativeInput


class InitiativeRecorder(BaseBusinessService):
    @inject
    def __init__(self, ledger: LedgerService, pins: PinService) -> None:
        super().__init__()
        self._ledger = ledger
        self._pins = pins

    async def record(
        self,
        initiative: InitiativeInput,
        tree: InitiativeTree,
        entry_type: LedgerEntryType,
        act: str,
        actor: str,
        payload: dict[str, JsonValue],
        step: str | None = None,
        attempt: int = 1,
        authoriser: str | None = None,
    ) -> None:
        await self._ledger.record(
            LedgerEntryDraft(
                idempotency_key=idempotency_key(
                    initiative.programme, initiative.initiative, step, attempt, act
                ),
                entry_type=entry_type,
                programme=initiative.programme,
                initiative=initiative.initiative,
                lane=tree.lane.lane,
                step=step,
                actor=actor,
                authoriser=authoriser,
                version_stamp=act_stamp(self._pins.pin, self._pins.manifest.manifest_hash),
                payload={"root_issue_id": tree.root.issue_id, **payload},
            )
        )
