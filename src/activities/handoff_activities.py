"""Activities for handoff: thin adapters over business services (ADR-001)."""

from injector import inject
from temporalio import activity

from src.business_services.handoff.step_check_service import StepCheckService
from src.models.desk_models import CheckRun
from src.models.workflow_models import ActivityNameType, StepCheckRequest


class HandoffActivities:
    @inject
    def __init__(self, checks: StepCheckService) -> None:
        self._checks = checks

    @activity.defn(name=ActivityNameType.RUN_STEP_CHECK.value)
    async def run_step_check(self, request: StepCheckRequest) -> CheckRun:
        return await self._checks.check(request)
