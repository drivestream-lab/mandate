"""Reads a non-merge decision from where it was made. Pure: no IO, no clock.

A decision on a pull request is a holder's review on the current head: Approve or request
changes. Anything else (a comment, a stale review, someone who does not hold the decision) is no
decision yet. Kept for the voiding rules until the merge gate is rewired to the pin (R6b); the
reading of a Paperclip answer went with the questions that asked for it.
"""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from src.models.gate_models import GateClassType
from src.models.signoff_models import PullRequestSnapshot, ReviewStateType

APPROVE_OPTION = "approve"
REQUEST_CHANGES_OPTION = "request_changes"


class ReadDecision(BaseModel):
    """A holder's decision as read: who, which option and when (None when the source has no time)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    holder: str
    option_id: str
    decided_at: datetime | None


def decision_from_review(
    snapshot: PullRequestSnapshot, holders: frozenset[str]
) -> ReadDecision | None:
    """The latest verdict review by a holder on the current head, or None."""
    verdicts = {
        ReviewStateType.APPROVED: APPROVE_OPTION,
        ReviewStateType.CHANGES_REQUESTED: REQUEST_CHANGES_OPTION,
    }
    latest: ReadDecision | None = None
    for review in sorted(snapshot.reviews, key=lambda item: item.submitted_at):
        if (
            review.reviewer in holders
            and review.commit_id == snapshot.head_sha
            and review.state in verdicts
        ):
            latest = ReadDecision(
                holder=review.reviewer,
                option_id=verdicts[review.state],
                decided_at=review.submitted_at,
            )
    return latest


def decision_role(gate_class: GateClassType, gate_id: UUID) -> str:
    """The role a decision is recorded under: its class and its own gate.

    Two decisions of the same class on different gates are different roles, so one holder's
    word on one never stands in for another.
    """
    return f"{gate_class.value} decision {gate_id}"
