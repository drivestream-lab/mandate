"""A unit of work the runner is moving through its steps."""

import uuid

from sqlalchemy import Boolean, Column, ForeignKey, Index, TIMESTAMP, Text, UUID, func
from sqlalchemy.dialects.postgresql import JSONB

from src.database.postgres.schema.base_postgres_schema import PostgresBaseModel

RUNNER_SCHEMA = "runner"


class WorkItemSchema(PostgresBaseModel):
    """One work item, its current state, the contract it runs on and why it stopped.

    The contract tag and the commit it resolved to are set when the item starts and a trigger
    refuses any later change, so an item finishes on the workflow version it started on.
    """

    __tablename__ = "work_items"
    __table_args__ = (
        Index("work_items_initiative_id", "initiative_id", unique=True),
        {"schema": RUNNER_SCHEMA},
    )

    work_item_id = Column(UUID(as_uuid=True), nullable=False, unique=True, default=uuid.uuid4)
    state = Column(Text, nullable=False)
    contract_tag = Column(Text, nullable=False)
    contract_commit = Column(Text, nullable=False)
    stop_reason = Column(Text, nullable=True)
    stopped_by = Column(Text, nullable=True)
    programme = Column(Text, nullable=True)
    kind = Column(Text, nullable=True)
    initiative_id = Column(Text, nullable=True)
    brief = Column(Text, nullable=True)
    """The brief as written by the person: untrusted text, stored as data and never run."""
    lane_status = Column(Text, nullable=True)
    lane_node = Column(Text, nullable=True)
    lane_state = Column(JSONB, nullable=True)
    lane_updated_at = Column(TIMESTAMP(timezone=True), nullable=True)


class WorkItemArtifactSchema(PostgresBaseModel):
    """One artifact a step produced, attached to its work item."""

    __tablename__ = "work_item_artifacts"
    __table_args__ = {"schema": RUNNER_SCHEMA}

    work_item_id = Column(
        UUID(as_uuid=True),
        ForeignKey(f"{RUNNER_SCHEMA}.work_items.work_item_id"),
        nullable=False,
        index=True,
    )
    artifact_name = Column(Text, nullable=False)
    path = Column(Text, nullable=False)
    author = Column(Text, nullable=False)
    contract_version = Column(Text, nullable=False)
    schema_valid = Column(Boolean, nullable=False)
    recorded_at = Column(
        TIMESTAMP(timezone=True), nullable=False, server_default=func.clock_timestamp()
    )
