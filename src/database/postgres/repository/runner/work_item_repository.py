"""Reads and writes a work item's pinned contract, stop and artifacts.

Every method runs in the caller's transaction.
"""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.database.postgres.schema.runner.work_item_schema import (
    WorkItemArtifactSchema,
    WorkItemSchema,
)
from src.models.lane_models import LaneState, LaneStatusType
from src.models.work_item_models import (
    LaneRecord,
    NewWorkItemArtifact,
    WorkItemArtifact,
    WorkItemRecord,
    WorkItemStart,
    WorkItemStateType,
    WorkItemStop,
)

_ITEMS = WorkItemSchema.__table__


class WorkItemRepository:
    """Data access for runner.work_items and runner.work_item_artifacts."""

    async def start(self, session: AsyncSession, start: WorkItemStart) -> None:
        """Insert the item running, pinned to its contract tag and commit.

        A second start of the same item fails on the unique work item id, and a trigger refuses
        any later change of the pin.
        """
        session.add(
            WorkItemSchema(
                work_item_id=start.work_item_id,
                state=WorkItemStateType.RUNNING,
                contract_tag=start.contract_tag,
                contract_commit=start.contract_commit,
            )
        )
        await session.flush()

    async def get(self, session: AsyncSession, work_item_id: UUID) -> WorkItemRecord | None:
        """The item, or None when it never started."""
        row = (
            await session.execute(
                select(WorkItemSchema).where(WorkItemSchema.work_item_id == work_item_id)
            )
        ).scalar_one_or_none()
        return None if row is None else WorkItemRecord.model_validate(row)

    async def stop(self, session: AsyncSession, stop: WorkItemStop) -> bool:
        """Stop a running item with its reason; False when it is unknown or already stopped."""
        result = await session.execute(
            update(_ITEMS)
            .where(
                _ITEMS.c.work_item_id == stop.work_item_id,
                _ITEMS.c.state == WorkItemStateType.RUNNING,
            )
            .values(
                state=WorkItemStateType.STOPPED,
                stop_reason=stop.reason,
                stopped_by=stop.stopped_by,
            )
            .returning(_ITEMS.c.id)
        )
        return result.first() is not None

    async def record_artifact(self, session: AsyncSession, artifact: NewWorkItemArtifact) -> None:
        """Attach an artifact to its item; an unknown item is refused by the foreign key."""
        session.add(WorkItemArtifactSchema(**artifact.model_dump()))
        await session.flush()

    async def artifacts(self, session: AsyncSession, work_item_id: UUID) -> list[WorkItemArtifact]:
        """The item's artifacts, oldest first."""
        rows = (
            await session.execute(
                select(WorkItemArtifactSchema)
                .where(WorkItemArtifactSchema.work_item_id == work_item_id)
                .order_by(WorkItemArtifactSchema.recorded_at, WorkItemArtifactSchema.id)
            )
        ).scalars()
        return [WorkItemArtifact.model_validate(row) for row in rows]

    async def start_lane(
        self,
        session: AsyncSession,
        start: WorkItemStart,
        state: LaneState,
        brief: str,
    ) -> None:
        """Insert an item on the lane, pinned, with its brief (untrusted, stored as data) and its
        first state. The initiative id must be unused: the column is unique."""
        session.add(
            WorkItemSchema(
                work_item_id=start.work_item_id,
                state=WorkItemStateType.RUNNING,
                contract_tag=start.contract_tag,
                contract_commit=start.contract_commit,
                programme=state.programme,
                kind=state.kind,
                initiative_id=state.initiative_id,
                brief=brief,
                lane_status=state.status.value,
                lane_node=state.node,
                lane_state=state.model_dump(mode="json"),
                lane_updated_at=datetime.now(UTC),
            )
        )
        await session.flush()

    async def save_lane(self, session: AsyncSession, state: LaneState) -> None:
        """Keep the walk's state on the item's row (the whole state, as the walk will resume it)."""
        await session.execute(
            update(_ITEMS)
            .where(_ITEMS.c.work_item_id == UUID(state.work_item_id))
            .values(
                lane_status=state.status.value,
                lane_node=state.node,
                lane_state=state.model_dump(mode="json"),
                lane_updated_at=datetime.now(UTC),
            )
        )

    async def lane(self, session: AsyncSession, work_item_id: UUID) -> LaneRecord | None:
        row = (
            await session.execute(select(_ITEMS).where(_ITEMS.c.work_item_id == work_item_id))
        ).first()
        if row is None or row.lane_state is None:
            return None
        return LaneRecord(
            state=LaneState.model_validate(row.lane_state),
            status=LaneStatusType(row.lane_status),
            contract_tag=row.contract_tag,
            contract_commit=row.contract_commit,
            brief=row.brief or "",
        )

    async def lane_by_initiative(
        self, session: AsyncSession, initiative_id: str
    ) -> LaneRecord | None:
        """The lane record of the item that holds this initiative id (the column is unique)."""
        row = (
            await session.execute(select(_ITEMS).where(_ITEMS.c.initiative_id == initiative_id))
        ).first()
        if row is None or row.lane_state is None:
            return None
        return LaneRecord(
            state=LaneState.model_validate(row.lane_state),
            status=LaneStatusType(row.lane_status),
            contract_tag=row.contract_tag,
            contract_commit=row.contract_commit,
            brief=row.brief or "",
        )

    async def initiative_taken(self, session: AsyncSession, initiative_id: str) -> bool:
        found = await session.execute(
            select(_ITEMS.c.id).where(_ITEMS.c.initiative_id == initiative_id)
        )
        return found.first() is not None
