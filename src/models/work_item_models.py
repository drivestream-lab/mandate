"""Work item models: the contract a work item is pinned to, its stop, and its artifacts."""

from datetime import datetime
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from src.models.lane_models import LaneState, LaneStatusType

_NON_BLANK = r"\S"


class WorkItemStateType(StrEnum):
    """Where a work item stands in the runner."""

    RUNNING = "running"
    STOPPED = "stopped"


class WorkItemStart(BaseModel):
    """What a work item is pinned to when it starts."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    work_item_id: UUID
    contract_tag: str = Field(min_length=1, pattern=_NON_BLANK, description="Pinned contract tag")
    contract_commit: str = Field(
        pattern=r"^[0-9a-f]{40}$", description="Commit the tag resolved to when the item started"
    )


class WorkItemRecord(BaseModel):
    """A stored work item."""

    model_config = ConfigDict(frozen=True, extra="forbid", from_attributes=True)

    work_item_id: UUID
    state: WorkItemStateType
    contract_tag: str
    contract_commit: str
    stop_reason: str | None
    stopped_by: str | None


class WorkItemStop(BaseModel):
    """Why a work item was stopped, and by whom."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    work_item_id: UUID
    reason: str = Field(min_length=1, pattern=_NON_BLANK, description="Why it was stopped")
    stopped_by: str = Field(min_length=1, pattern=_NON_BLANK, description="Who stopped it")


class NewWorkItemArtifact(BaseModel):
    """An artifact a step produced, as it is attached to its work item."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    work_item_id: UUID
    artifact_name: str = Field(min_length=1, pattern=_NON_BLANK)
    path: str = Field(min_length=1, pattern=_NON_BLANK)
    author: str = Field(min_length=1, pattern=_NON_BLANK, description="Who produced it")
    contract_version: str = Field(
        min_length=1, pattern=_NON_BLANK, description="Contract version it applies to"
    )
    schema_valid: bool = Field(description="False counts the artifact as missing")


class WorkItemArtifact(NewWorkItemArtifact):
    """A stored artifact."""

    model_config = ConfigDict(frozen=True, extra="forbid", from_attributes=True)

    recorded_at: datetime


class LaneRecord(BaseModel):
    """An item on the lane as stored: the walk state, its pin and the brief (untrusted text)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    state: LaneState
    status: LaneStatusType
    contract_tag: str
    contract_commit: str
    brief: str
