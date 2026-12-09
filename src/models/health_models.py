"""Health answers."""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class HealthStatusType(StrEnum):
    """Up or down, for the process or one dependency."""

    UP = "up"
    DOWN = "down"


class HealthResponse(BaseModel):
    """The process answers; each dependency it opened reports up or down."""

    model_config = ConfigDict(extra="forbid")

    status: HealthStatusType = Field(description="up only when every dependency is up")
    dependencies: dict[str, HealthStatusType] = Field(default_factory=dict)
