"""What the start-up wiring check found: the services it resolved and what the gate check holds."""

from pydantic import BaseModel, ConfigDict, Field

from src.models.reviewers_models import EnforcementProfileType


class WiringReport(BaseModel):
    """A deployment that started: every required service resolved and REVIEWERS is held."""

    model_config = ConfigDict(frozen=True)

    resolved: tuple[str, ...] = Field(description="Names of the services resolved, in order")
    reviewers_held: bool = Field(description="The gate check holds a REVIEWERS service")
    profile: EnforcementProfileType = Field(description="The gate check's enforcement profile")
