"""Activities for intake, the tree and the router: thin adapters over business services (ADR-001)."""

from injector import inject
from temporalio import activity

from src.business_services.intake.intake_service import IntakeService
from src.business_services.routing.router_service import RouterService
from src.business_services.routing.step_recovery_service import StepRecoveryService
from src.models.initiative_models import InitiativeOpening, OpenStep, RouteDecision, StepRecovery
from src.models.workflow_models import (
    ActivityNameType,
    CloseInitiativeRequest,
    LaneMoveRequest,
    OpenInitiativeRequest,
    OpenStepRequest,
    RouteRequest,
    StepRecoveryRequest,
)


class IntakeActivities:
    @inject
    def __init__(
        self, intake: IntakeService, router: RouterService, recovery: StepRecoveryService
    ) -> None:
        self._intake = intake
        self._router = router
        self._recovery = recovery

    @activity.defn(name=ActivityNameType.OPEN_INITIATIVE.value)
    async def open_initiative(self, request: OpenInitiativeRequest) -> InitiativeOpening:
        return await self._intake.open_initiative(request)

    @activity.defn(name=ActivityNameType.OPEN_STEP.value)
    async def open_step(self, request: OpenStepRequest) -> OpenStep:
        return await self._intake.open_step(request)

    @activity.defn(name=ActivityNameType.CLOSE_INITIATIVE.value)
    async def close_initiative(self, request: CloseInitiativeRequest) -> None:
        await self._intake.close_initiative(request)

    @activity.defn(name=ActivityNameType.ROUTE_STEP.value)
    async def route_step(self, request: RouteRequest) -> RouteDecision:
        return await self._router.route(request)

    @activity.defn(name=ActivityNameType.HOLD_LANE.value)
    async def hold_lane(self, request: LaneMoveRequest) -> None:
        await self._intake.hold_lane(request)

    @activity.defn(name=ActivityNameType.CLOSE_LANE.value)
    async def close_lane(self, request: LaneMoveRequest) -> None:
        await self._intake.close_lane(request)

    @activity.defn(name=ActivityNameType.RECOVER_STEP.value)
    async def recover_step(self, request: StepRecoveryRequest) -> StepRecovery:
        return await self._recovery.recover(request)
