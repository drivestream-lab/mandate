"""What the step runner decides after a turn ends or `check.py` has judged a step (design 5.1)."""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from src.models.lane_models import ForgeBaton


class TurnClassType(StrEnum):
    """How a member's ended turn is read before anything else (design 5.1)."""

    QUESTION = "question"
    """Runs no check and counts no attempt; it goes to the question router."""
    MALFORMED_QUESTION = "malformed-question"
    """Two or more questions in one message: a failed run, sent back as a failed attempt."""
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
    WALK_COMPLETE = "walk-complete"
    """The walk reached the last node policy lets it run: finished, not stopped by an outcome."""
    PERSON = "person"
    """A route back past a merged gate: it stops with a person."""


class StepRoute(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: StepRouteType
    target: str | None = Field(default=None, description="The node to go to, for ADVANCE and STOP")
    reason: str


class StepPosition(BaseModel):
    """Where the item is when `check.py` has judged a step: what the pin's rules need besides the
    result. Counts start at 1."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    attempt: int = Field(description="This run of the step, 1 for the first")
    round_number: int = Field(default=1, description="The loop's round, 1 for the first")
    extension_rounds: int = Field(default=0, description="Extra rounds the owner granted, once")
    looping: bool = Field(
        default=False, description="The judged outcome sends the loop round again (the pin's judge)"
    )
    merged_gates: frozenset[str] = frozenset()
    last_node: str = Field(description="The last node the lane may run; policy decides it")


class RoundLedger(BaseModel):
    """What a judge's manifest says of the loop's round (escalation.md, the round ledger)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    round_number: int = Field(ge=1)
    extension_rounds: int = Field(ge=0)


class StepManifest(BaseModel):
    """What the walk reads from the judged manifest at H: the forge baton (pull-request slots) and,
    for a loop's node, the round ledger."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    baton: ForgeBaton | None = None
    ledger: RoundLedger | None = None
