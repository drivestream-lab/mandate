"""Reads and writes a work item's pinned contract, stop and artifacts.

Every method runs in the caller's transaction.
"""

from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.database.postgres.schema.runner.work_item_schema import (
    WorkItemArtifactSchema,
    WorkItemSchema,
)
from src.models.work_item_models import (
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
