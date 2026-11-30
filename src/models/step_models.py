"""Models for moving a work item through the pinned workflow."""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class StepHandlerType(StrEnum):
    """Who takes a node: a role agent, a gate's decider, an action's owner, or nobody (a stop)."""

    ROLE_AGENT = "role_agent"
    GATE_DECIDER = "gate_decider"
    ACTION_OWNER = "action_owner"
    NONE = "none"


class StepAssignment(BaseModel):
    """Who a node goes to, and whether it starts without a person's action."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    node: str
    handler: StepHandlerType
    holder: str | None = Field(description="The role, decider or owner; none for a stop")
    starts_automatically: bool


class WorkItemPin(BaseModel):
    """The contract tag and resolved commit a work item started on."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    tag: str = Field(min_length=1)
    commit: str = Field(min_length=40, max_length=40)


class ArtifactCheck(BaseModel):
    """What a step produced for one artifact: where it should be, and whether it is there and valid."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    artifact: str
    path: str
    present: bool
    valid: bool


class ArtifactReport(BaseModel):
    """The artifacts a node must produce; one that is absent or fails its check is missing."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    node: str
    checks: tuple[ArtifactCheck, ...]

    @property
    def missing(self) -> tuple[str, ...]:
        return tuple(c.artifact for c in self.checks if not (c.present and c.valid))


class StopOrder(BaseModel):
    """The lead's order to stop a work item; the reason is recorded."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    reason: str = Field(min_length=1, pattern=r"\S")
