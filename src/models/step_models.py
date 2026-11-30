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


class ArtifactKindType(StrEnum):
    """How an artifact is checked: a file at its path, or a pull request for the item and step."""

    FILE = "file"
    PULL_REQUEST = "pull_request"


class PullRequestRef(BaseModel):
    """A pull request the caller found for one work item at one step."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    item_id: str = Field(min_length=1)
    node: str = Field(min_length=1)
    repo: str = Field(min_length=1)
    number: int = Field(gt=0)


class WorkItemPin(BaseModel):
    """The contract tag and resolved commit a work item started on."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    tag: str = Field(min_length=1)
    commit: str = Field(pattern=r"^[0-9a-f]{40}$")


class ArtifactCheck(BaseModel):
    """What a step produced for one artifact: where it should be, and whether it is there and valid."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    artifact: str
    kind: ArtifactKindType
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
