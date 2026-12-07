"""What the work-items API reads and checks without GitHub: the item's row, and whether a
programme's fleet is ready. Used by the API process, which holds no GitHub or Paperclip access."""

from uuid import UUID

from injector import inject

from src.business_services.base_business_service import BaseBusinessService
from src.database.postgres.repository.fleet.fleet_repository import FleetRepository
from src.database.postgres.repository.runner.work_item_repository import WorkItemRepository
from src.infra_services.postgres_service import PostgresService
from src.models.fleet_models import OnboardingStateType
from src.models.lane_models import LaneState, LaneStatusType, WorkItemView


class WorkItemQueryService(BaseBusinessService):
    @inject
    def __init__(
        self, postgres: PostgresService, items: WorkItemRepository, fleet: FleetRepository
    ) -> None:
        super().__init__()
        self._postgres = postgres
        self._items = items
        self._fleet = fleet

    async def meta_repo_if_ready(self, programme: str) -> str | None:
        """The programme's meta repo when its fleet is ready, else None."""
        async with self._postgres.get_session() as session:
            record = await self._fleet.latest_onboarding(session, programme)
            if record is None or record.state is not OnboardingStateType.READY:
                return None
            known = await self._fleet.programme(session, programme)
        return None if known is None else known.meta_repo

    async def stored_state(self, work_item_id: UUID) -> LaneState | None:
        """The item's state as last stored, or None when it was never stored."""
        async with self._postgres.get_session() as session:
            stored = await self._items.lane(session, work_item_id)
        return None if stored is None else stored.state

    async def view(self, work_item_id: UUID) -> WorkItemView | None:
        async with self._postgres.get_session() as session:
            stored = await self._items.lane(session, work_item_id)
        if stored is None:
            return None
        s = stored.state
        return WorkItemView(
            work_item_id=str(work_item_id),
            status=stored.status if stored.status is not LaneStatusType.STARTING else s.status,
            programme=s.programme,
            initiative_id=s.initiative_id,
            node=s.node,
            waiting_reason=s.waiting_reason,
            pull_request=s.pr_number,
            history=s.history,
        )
