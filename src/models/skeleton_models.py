"""Models of the walking skeleton's trusted configuration."""

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from src.models.gate_models import PullRequestRef


class TrustedSkeleton(BaseModel):
    """What the deployment says is a programme's walking skeleton: its work item and the one PRD
    pull request that stands for it. It comes from deployed configuration, never from a filed
    work item, so no filer can name its own item the skeleton."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    programme: str = Field(min_length=1, pattern=r"\S")
    work_item_id: UUID
    prd_pull: PullRequestRef
