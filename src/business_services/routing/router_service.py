"""The router's decision as an activity (RTE-02, RTE-03): the pure router over the pin the
deployment loaded, recorded in the ledger with the gates it passed."""

from injector import inject

from src.business_services.base_business_service import BaseBusinessService
from src.business_services.ledger.initiative_recorder import InitiativeRecorder
from src.business_services.pin.pin_service import PinService
from src.engine.routing.router import route
from src.models.initiative_models import RouteDecision
from src.models.ledger_models import LedgerEntryType
from src.models.workflow_models import RouteRequest


class RouterService(BaseBusinessService):
    @inject
    def __init__(self, pins: PinService, recorder: InitiativeRecorder) -> None:
        super().__init__()
        self._pins = pins
        self._recorder = recorder

    async def route(self, request: RouteRequest) -> RouteDecision:
        step = request.step
        decision = route(
            self._pins.pin, request.tree.lane.lane, step.node, request.outcome, request.rounds
        )
        await self._recorder.record(
            request.initiative,
            request.tree,
            LedgerEntryType.LANE_ROUTED,
            "lane-routed",
            "mandate",
            {
                "from": step.node,
                "outcome": request.outcome,
                "decision": decision.kind.value,
                "node": decision.node,
                "round": decision.round,
                "passed_gates": list(decision.passed_gates),
            },
            step=step.node,
            attempt=step.round,
        )
        return decision
