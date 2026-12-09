"""The operator's programme trigger and read (OPS-03, HIR-06): hire the deployment's programme,
and read its readiness from the programme workflow's query and the programme's ledger entries."""

from injector import inject

from src.business_services.base_business_service import BaseBusinessService
from src.business_services.ledger.ledger_service import LedgerService
from src.configs.paperclip_settings import PINNED_PAPERCLIP_COMMIT
from src.configs.programme_settings import ProgrammeSettings
from src.exceptions.app_exceptions import ProgrammeNotFoundError
from src.infra_services.temporal_client_service import TemporalClientService
from src.models.operator_models import LedgerEntryView, ProgrammeReadinessView, TriggerRequest
from src.models.workflow_models import (
    ProgrammeInput,
    ProgrammeReadiness,
    ProgrammeTrigger,
    ReadinessStateType,
)


class ProgrammeService(BaseBusinessService):
    @inject
    def __init__(self, temporal: TemporalClientService, ledger: LedgerService) -> None:
        super().__init__()
        self._temporal = temporal
        self._ledger = ledger
        self._settings = ProgrammeSettings.get_instance()

    def _known(self, programme: str) -> None:
        if programme != self._settings.name:
            raise ProgrammeNotFoundError(programme)

    async def hire(self, programme: str, request: TriggerRequest) -> ProgrammeReadinessView:
        self._known(programme)
        await self._temporal.send_hire(
            ProgrammeInput(
                programme=programme,
                pin=self._settings.pin,
                paperclip_build=PINNED_PAPERCLIP_COMMIT,
            ),
            ProgrammeTrigger(operator=request.operator, reason=request.reason),
        )
        return await self.readiness(programme)

    async def readiness(self, programme: str) -> ProgrammeReadinessView:
        self._known(programme)
        workflow = await self._temporal.readiness(programme) or ProgrammeReadiness(
            programme=programme, state=ReadinessStateType.NOT_HIRED, hires=0
        )
        entries = await self._ledger.programme_entries(programme)
        return ProgrammeReadinessView(
            workflow=workflow,
            ledger=[
                LedgerEntryView(
                    sequence=entry.sequence,
                    entry_type=entry.entry_type,
                    actor=entry.actor,
                    step=entry.step,
                    recorded_at=entry.recorded_at,
                    entry_hash=entry.entry_hash,
                    payload=entry.payload,
                )
                for entry in entries
            ],
        )
