"""An accepted handoff's facts as the initiative workflow keeps them (HND-01, HND-03, ADR-007)."""

from pydantic import BaseModel, ConfigDict, Field

from src.models.initiative_models import InitiativeTree, OpenStep
from src.models.tool_models import HandoffAnswer
from src.models.workflow_models import InitiativeInput, ToolCall


class HandoffModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class CommitPlan(HandoffModel):
    """The desk's changes the forge may commit, and those the pin does not allow."""

    written: tuple[str, ...]
    deleted: tuple[str, ...]
    refused: tuple[str, ...] = ()


class HandoffReview(HandoffModel):
    """check.py's answer and, when accepted, what follows: the outcome, the pin's next node for
    it, the commit, and the forge baton's PR title."""

    answer: HandoffAnswer
    outcome: str | None = None
    next_node: str | None = None
    plan: CommitPlan | None = None
    title: str | None = Field(default=None, description="handoff.forge.title, when given")


class HandoffReviewRequest(HandoffModel):
    initiative: InitiativeInput
    tree: InitiativeTree
    step: OpenStep
    call: ToolCall
    sequence: int = Field(ge=1, description="The call's number in the workflow")


class StepCommitRequest(HandoffModel):
    initiative: InitiativeInput
    tree: InitiativeTree
    step: OpenStep
    review: HandoffReview


class StepCommit(HandoffModel):
    sha: str | None = Field(description="The forge commit, or none when nothing changed")
    rechecked: bool


class FinishStepRequest(HandoffModel):
    """Close a step: its watchdog ends first, then it is done (WCH-01, finding K)."""

    initiative: InitiativeInput
    tree: InitiativeTree
    step: OpenStep
    reason: str = Field(min_length=1)
