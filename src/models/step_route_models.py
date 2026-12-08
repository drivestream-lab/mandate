"""What the step runner decides after a turn ends or `check.py` has judged a step (design 5.1)."""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class TurnClassType(StrEnum):
    """How a member's ended turn is read before anything else (design 5.1)."""

    QUESTION = "question"
    """Runs no check and counts no attempt; it goes to the question router."""
    STEP_END = "step-end"
    """The forge commits, then `check.py` judges the commit."""


class StepRouteType(StrEnum):
    ADVANCE = "advance"
    """Go to `target`, a node of the pinned workflow (it may be the same node again)."""
    FINDINGS = "back-to-member"
    """`check.py` said FAIL: the findings go back to the same member, within the attempt limit."""
    STOP = "walk-ends"
    """The pin's outcome leads to a stop node: the walk ends there."""
    ESCALATE = "escalate"
    """An attempt limit or a loop's round cap ran out (`on-exhausted: escalate`)."""
    PERSON = "person"
    """A route back past a merged gate: it stops with a person."""


class StepRoute(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: StepRouteType
    target: str | None = Field(default=None, description="The node to go to, for ADVANCE and STOP")
    reason: str
