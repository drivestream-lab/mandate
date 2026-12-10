"""An initiative's tree and steps as the initiative workflow keeps them (ADR-003, ADR-006, D26).

Temporal carries these with the pydantic data converter, so every field is a plain, deterministic
value. The workflow is the working state; Paperclip shows the same tree natively, and the ledger
records each move.
"""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class InitiativeModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class DeliverableKindType(StrEnum):
    """What a step declares it delivers (D5, F3): a file on the desk, a decision comment on the
    step's issue, or nothing."""

    FILE = "file"
    DECISION_COMMENT = "decision-comment"
    NONE = "none"


class IntakeBrief(InitiativeModel):
    """The lead's brief, as the start trigger carries it into intake (INT-01)."""

    title: str = Field(min_length=1, max_length=120)
    brief: str = Field(min_length=1, max_length=20_000)
    operator: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class IssueRef(InitiativeModel):
    issue_id: str = Field(min_length=1)
    identifier: str = Field(min_length=1)


class LaneIssue(IssueRef):
    """A lane of the initiative: its issue, its name in the pin and the persona that owns it."""

    lane: str = Field(min_length=1)
    owner: str = Field(min_length=1)


class InitiativeTree(InitiativeModel):
    """What intake made: the root issue, the lane issue, the branch and the desk."""

    root: IssueRef
    lane: LaneIssue
    repo: str = Field(min_length=1)
    branch: str = Field(min_length=1)
    desk: str = Field(min_length=1, description="The desk's path as the agents see it")


class InitiativeOpening(InitiativeModel):
    tree: InitiativeTree
    entry: str = Field(min_length=1, description="The pin node the lane starts at")


class OpenStep(IssueRef):
    """The step the lane is on: its node, round, issue, the persona and agent working it."""

    node: str = Field(min_length=1)
    round: int = Field(ge=1)
    persona: str = Field(min_length=1)
    agent_id: str = Field(min_length=1)
    deliverable: DeliverableKindType
    external_action: bool = Field(default=False, description="An action its owner authorises")


class LaneFacts(InitiativeModel):
    """The facts block Mandate writes into the lane issue's description (ADR-006)."""

    initiative: str
    lane: str
    owner: str
    root_issue_id: str
    desk: str
    branch: str
    current_step: str | None = None
    pull_request: str | None = None
    held_at: str | None = None
    closed: bool = False


class RouteKindType(StrEnum):
    """What the router does after a step (RTE-02, RTE-03)."""

    OPEN_STEP = "open-step"
    ESCALATE = "escalate"
    AUTHORISE = "authorise"
    RUN_ACTION = "run-action"
    HOLD_AT_GATE = "hold-at-gate"
    CLOSE_LANE = "close-lane"
    LEAVE_LANE = "leave-lane"


class RouteDecision(InitiativeModel):
    """The router's decision: its kind, the node it names, the node's round, and the
    non-blocking gates passed on the way."""

    kind: RouteKindType
    node: str
    round: int = 1
    passed_gates: tuple[str, ...] = ()


class StepRecoveryStageType(StrEnum):
    """How far Mandate has gone for a stuck step (WCH-02): nothing yet, woken once, escalated."""

    WATCHING = "watching"
    WOKEN = "woken"
    ESCALATED = "escalated"


class RecoveryActionType(StrEnum):
    NONE = "none"
    WAKE = "wake"
    ESCALATE = "escalate"


class StepRecovery(InitiativeModel):
    """What Mandate did for the open step when its bounded wait ran out."""

    action: RecoveryActionType
    cause: str = Field(description="Why the step is stuck, or why it is not")
