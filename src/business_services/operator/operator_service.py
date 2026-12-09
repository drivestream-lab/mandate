"""The operator's triggers and reads (OPS-02, OPS-03): start, pause, resume and stop act on the
initiative workflow, each recorded in the ledger with its reason before it takes effect; the
position joins the workflow's query answer and the initiative's ledger entries."""

from injector import inject

from src.business_services.base_business_service import BaseBusinessService
from src.business_services.handoff.handoff_service import HandoffService
from src.business_services.ledger.ledger_service import LedgerService
from src.exceptions.app_exceptions import InitiativeNotFoundError, TriggerRefusedError
from src.infra_services.temporal_client_service import (
    InitiativeUpdateRefusedError,
    InitiativeWorkflowNotFoundError,
    TemporalClientService,
)
from src.models.operator_models import InitiativePositionView, LedgerEntryView, TriggerRequest
from src.models.workflow_models import OperatorTrigger, OperatorTriggerType


class OperatorService(BaseBusinessService):
    @inject
    def __init__(
        self, temporal: TemporalClientService, ledger: LedgerService, handoff: HandoffService
    ) -> None:
        super().__init__()
        self._temporal = temporal
        self._ledger = ledger
        self._handoff = handoff

    async def trigger(
        self, initiative: str, trigger: OperatorTriggerType, request: TriggerRequest
    ) -> InitiativePositionView:
        programme = self._handoff.initiative_input(initiative).programme
        if trigger is OperatorTriggerType.START:
            await self._temporal.start_initiative(self._handoff.initiative_input(initiative))
        sent = OperatorTrigger(trigger=trigger, operator=request.operator, reason=request.reason)
        try:
            await self._temporal.send_trigger(programme, initiative, sent)
        except InitiativeUpdateRefusedError as error:
            raise TriggerRefusedError(str(error)) from error
        except InitiativeWorkflowNotFoundError as error:
            raise InitiativeNotFoundError(initiative) from error
        return await self.position(initiative)

    async def position(self, initiative: str) -> InitiativePositionView:
        programme = self._handoff.initiative_input(initiative).programme
        try:
            workflow = await self._temporal.position(programme, initiative)
        except InitiativeWorkflowNotFoundError as error:
            raise InitiativeNotFoundError(initiative) from error
        entries = await self._ledger.entries(initiative)
        return InitiativePositionView(
            workflow=workflow,
            ledger=[
                LedgerEntryView(
                    sequence=entry.sequence,
                    entry_type=entry.entry_type,
                    actor=entry.actor,
                    step=entry.step,
                    recorded_at=entry.recorded_at,
                    entry_hash=entry.entry_hash,
                )
                for entry in entries
            ],
        )
