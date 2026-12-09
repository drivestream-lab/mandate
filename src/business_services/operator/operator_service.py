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
from src.configs.programme_settings import ProgrammeSettings
from src.engine.intake.intake_rules import initiative_id
from src.models.initiative_models import IntakeBrief
from src.models.operator_models import (
    InitiativePositionView,
    IntakeRequest,
    LedgerEntryView,
    TriggerRequest,
)
from src.models.workflow_models import OperatorTrigger, OperatorTriggerType, ReadinessStateType


class OperatorService(BaseBusinessService):
    @inject
    def __init__(
        self, temporal: TemporalClientService, ledger: LedgerService, handoff: HandoffService
    ) -> None:
        super().__init__()
        self._temporal = temporal
        self._ledger = ledger
        self._handoff = handoff

    async def intake(self, request: IntakeRequest) -> InitiativePositionView:
        """The start trigger: the brief's initiative is started once and the start recorded; the
        workflow then opens its branch, desk, tree and first step (INT-01)."""
        programme = ProgrammeSettings.get_instance()
        readiness = await self._temporal.readiness(programme.name)
        if readiness is None or readiness.state is not ReadinessStateType.READY:
            state = readiness.state.value if readiness is not None else "never hired"
            raise TriggerRefusedError(f"{programme.name} is not ready ({state}); hire it first")
        initiative = initiative_id(programme.initiative_prefix, request.brief)
        brief = IntakeBrief(
            title=request.title,
            brief=request.brief,
            operator=request.operator,
            reason=request.reason,
        )
        await self._temporal.start_initiative(self._handoff.initiative_input(initiative, brief))
        return await self._send(
            programme.name,
            initiative,
            OperatorTrigger(
                trigger=OperatorTriggerType.START,
                operator=request.operator,
                reason=request.reason,
            ),
        )

    async def trigger(
        self, initiative: str, trigger: OperatorTriggerType, request: TriggerRequest
    ) -> InitiativePositionView:
        programme = self._handoff.initiative_input(initiative).programme
        if trigger is OperatorTriggerType.START:
            raise TriggerRefusedError(
                "an initiative starts from its brief: POST /api/v1/initiatives (intake)"
            )
        sent = OperatorTrigger(trigger=trigger, operator=request.operator, reason=request.reason)
        return await self._send(programme, initiative, sent)

    async def _send(
        self, programme: str, initiative: str, sent: OperatorTrigger
    ) -> InitiativePositionView:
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
                    payload=entry.payload,
                )
                for entry in entries
            ],
        )
