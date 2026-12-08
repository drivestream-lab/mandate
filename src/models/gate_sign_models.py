"""What the sign step writes to the ledger and reads back (design w2-r6b-gate-wiring 3.4, 3.6).

One ledger entry per step. The entries are the only memory of a sign: a restart reads them, never
a clock of Mandate's own. Timeline anchors are GitHub's ids and server times.
"""

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

_SHA = r"^[0-9a-f]{40}$"


class GateStepType(StrEnum):
    """The steps a gate leaves in the ledger."""

    EVALUATED = "evaluated"
    DROP_COMMITTED = "drop-committed"
    SIGNING = "signing"
    SIGNED = "signed"
    RESTARTED = "restarted"
    APPROVE_RETRACTED = "approve-retracted"
    APPROVE_DISMISSED = "approve-dismissed"
    SIGN_ABANDONED = "sign-abandoned"
    RESUMING = "resuming"


class GateStep(BaseModel):
    """One step of the sign of one gate on one pull request.

    `head` is the head the step saw (H before the drop commit, H' after it). `epoch` is the epoch
    the entry was written in; an entry that advances the epoch carries the epoch it closes. The
    `once_key` is unique in the ledger: a second append with the same key is refused.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    repo: str = Field(min_length=1)
    pull_request: int = Field(gt=0)
    gate: str = Field(min_length=1)
    step: GateStepType
    head: str = Field(pattern=_SHA)
    epoch: int = Field(ge=0)
    once_key: str | None
    review_id: int | None = None
    body_digest: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    anchor_id: int = Field(ge=0, default=0)
    """The highest timeline event id GitHub showed when the step ran."""
    anchor_at: datetime | None = None
    """That event's `created_at` (GitHub's time), or the pull request's own `created_at`."""
    detail: str = ""


ADVANCING = frozenset(
    {
        GateStepType.RESTARTED,
        GateStepType.APPROVE_RETRACTED,
        GateStepType.APPROVE_DISMISSED,
        GateStepType.SIGN_ABANDONED,
    }
)
"""The steps that advance the epoch, each once-keyed on the epoch it closes."""

CLOSING = frozenset({GateStepType.APPROVE_DISMISSED, GateStepType.SIGN_ABANDONED})
"""The advances that close their head for good: Mandate never signs that head again."""


class ResumeType(StrEnum):
    FRESH = "fresh"
    CONTINUE = "continue"
    RESTART = "restart"


class ResumePoint(BaseModel):
    """Where a sign goes on: from step 1 (fresh or restart) or after the last recorded step."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: ResumeType
    after: GateStepType | None
    head: str | None
    reason: str


class SignActionType(StrEnum):
    ADOPT = "adopt"
    POST = "post"
    ABANDON = "abandon"


class SignAction(BaseModel):
    """What an interrupted sign does next (design 3.4 step 4)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: SignActionType
    review_id: int | None
    reason: str


class GateDecision(BaseModel):
    """The decider's decision as the ledger holds it, read from its decision record."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    head: str = Field(pattern=_SHA)
    approve: bool
    superseded_id: str | None
    drop: tuple[str, ...]
    accepted_risks: tuple[str, ...]


class SignOutcomeType(StrEnum):
    """What came of asking Mandate to sign a gate."""

    SIGNED = "signed"
    """The Approve is on H', every check is green."""
    REFUSED = "refused"
    """A rule refused before anything was applied (or what was applied was taken back)."""
    CHECK_FAILED = "check_failed"
    """Signed, then the full check failed; the Approve was taken back."""
    STOPPED_FOR_PERSON = "stopped_for_person"
    """The head is closed for good; a person is told, and Mandate signs only a new head."""


class SignOutcome(BaseModel):
    """The result of a sign: the state, why, the head signed and the notice a person is owed."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: SignOutcomeType
    reason: str
    head: str | None = None
    review_id: int | None = None
    notice: str | None = None


class MergeOutcomeType(StrEnum):
    MERGED = "merged"
    REFUSED = "refused"
    MERGE_REFUSED = "merge_refused"


class MergeOutcome(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: MergeOutcomeType
    reason: str
    merge_commit: str | None = None
