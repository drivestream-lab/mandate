"""Models for moving a work item through the pinned workflow."""

from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.models.programme_models import Programme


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


class StopRequest(StopOrder):
    """A stop order and who gave it."""

    stopped_by: str = Field(min_length=1, pattern=r"\S", description="Who stopped it")


class StepRunStateType(StrEnum):
    """Where a step workflow ended: waiting for a gate decider or action owner, done, or stopped."""

    AWAITING_HOLDER = "awaiting_holder"
    FINISHED = "finished"
    STOPPED = "stopped"


class StepWorkflowInput(BaseModel):
    """What starts a work item at an entrypoint, or carries it on at a node once a gate on its path
    was decided (`resume_at`). Exactly one of the two is given."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    work_item_id: UUID
    programme: Programme
    entrypoint: str | None = Field(default=None, min_length=1)
    resume_at: str | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def _one_start(self) -> "StepWorkflowInput":
        if (self.entrypoint is None) == (self.resume_at is None):
            raise ValueError("give either an entrypoint or the node to resume at")
        return self


class StepResultInput(BaseModel):
    """What came back for a step: the outcome and the facts about what it produced.

    The caller supplies the facts (files found, files that failed their schema, pull requests,
    whether the gate's decision is recorded); the engine compares them with what the node must
    produce and takes the step only when nothing is missing.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    node: str = Field(min_length=1)
    issue_id: str = Field(min_length=1, description="The issue of the step this answers")
    author: str = Field(min_length=1, pattern=r"\S", description="The agent that did the step")
    outcome: str = Field(min_length=1)
    paths_found: tuple[str, ...] = ()
    paths_failing_schema: tuple[str, ...] = ()
    pull_requests: tuple[PullRequestRef, ...] = ()
    decision_recorded: bool = False


class StepProgress(BaseModel):
    """Where a work item is now, what is still missing and why the last result was refused."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    node: str | None = None
    visit: int = 0
    issue_id: str | None = None
    missing: tuple[str, ...] = ()
    last_refusal: str | None = None
    trail: tuple[str, ...] = ()


class StepWorkflowResult(BaseModel):
    """How a work item's step workflow ended."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    work_item_id: UUID
    state: StepRunStateType
    node: str
    holder: str | None
    trail: tuple[str, ...]


class GateResumeStateType(StrEnum):
    """What came of a decided gate: the item carried on, it had already, or nothing moved."""

    RESUMED = "resumed"
    ALREADY_RESUMED = "already_resumed"
    NOT_MOVED = "not_moved"


class GateResumeResult(BaseModel):
    """Where a decided gate sent its work item, and why when it sent it nowhere."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    state: GateResumeStateType
    node: str | None = None
    reason: str | None = None


class GateResumeTarget(BaseModel):
    """The work item and gate a merge belongs to, so that a finished merge carries the item on."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    programme: Programme
    work_item_id: UUID
    gate: str = Field(min_length=1)
