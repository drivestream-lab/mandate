"""Activities for intake and opening steps: thin adapters over business services (ADR-001)."""

from injector import inject
from temporalio import activity

from src.business_services.intake.intake_service import IntakeService
from src.models.initiative_models import InitiativeOpening, OpenStep
from src.models.workflow_models import (
    ActivityNameType,
    CloseInitiativeRequest,
    OpenInitiativeRequest,
    OpenStepRequest,
)


class IntakeActivities:
    @inject
    def __init__(self, intake: IntakeService) -> None:
        self._intake = intake

    @activity.defn(name=ActivityNameType.OPEN_INITIATIVE.value)
    async def open_initiative(self, request: OpenInitiativeRequest) -> InitiativeOpening:
        return await self._intake.open_initiative(request)

    @activity.defn(name=ActivityNameType.OPEN_STEP.value)
    async def open_step(self, request: OpenStepRequest) -> OpenStep:
        return await self._intake.open_step(request)

    @activity.defn(name=ActivityNameType.CLOSE_INITIATIVE.value)
    async def close_initiative(self, request: CloseInitiativeRequest) -> None:
        await self._intake.close_initiative(request)
