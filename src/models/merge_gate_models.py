"""What the rc.7 merge gate's pure rules read and decide (design w2-rc7-agent-org 5.4, 5.5, 10).

Every input is a plain value the caller read from GitHub, the pin's scripts or the ledger; the
rules judge only these. Gates, branches, attestation fields and labels come from the pinned
contract, never from here.
"""

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from src.models.pin_script_models import AttestRecord, CheckResult
from src.models.reviewers_models import ChangedFiles, ReviewerEntry
from src.models.signoff_models import ReviewStateType

_SHA = r"^[0-9a-f]{40}$"


class GateLabelStateType(StrEnum):
    """The contract's `derived_labels.gates` words, as sign-gate NN13 uses them. A pin whose list
    is not exactly these is refused (ER-09)."""

    APPROVED = "approved"
    REVISED = "revised"
    STALE = "stale"


class GateConditionType(StrEnum):
    """Each condition of mandate/gate-decision (design 5.5) and the pin-shape checks before it."""

    UNKNOWN_GATE = "unknown-gate"
    WRONG_BRANCH = "wrong-branch"
    GATE_APPROVE = "gate-approve"
    APPROVE_REVIVED = "approve-revived"
    ATTESTATION_FIELDS = "attestation-fields"
    RE_ATTEST = "re-attest"
    FACTS_HEAD = "facts-head"
    REVIEWERS = "reviewers"
    DIFF_SCOPE = "diff-scope"
    HOLD = "hold"
    UPSTREAM = "upstream"


class DropEntry(BaseModel):
    """One `drop:` path check.py printed, and whether the tree holds a symlink there."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    path: str
    is_symlink: bool


class DropScope(BaseModel):
    """The item a gate drops for, and the PRD its live PRD supersedes, if any."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    item_id: str = Field(min_length=1)
    superseded_id: str | None = None


class ReviewersAtBase(BaseModel):
    """REVIEWERS as parsed, the branch it was read from, and the repo role whose contract lines
    name each path's decider (`github.reviewers`)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    entries: tuple[ReviewerEntry, ...]
    read_from: str = Field(min_length=1)
    repo_role: str = Field(min_length=1)


class DiffStatusType(StrEnum):
    ADDED = "added"
    MODIFIED = "modified"
    REMOVED = "removed"
    RENAMED = "renamed"


class DiffEntry(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    path: str
    status: DiffStatusType


class DropCommit(BaseModel):
    """The pull request's head now, the drop commit H', its parent, the facts head H, and the
    H..H' diff."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    pull_head: str = Field(pattern=_SHA)
    drop_head: str = Field(pattern=_SHA)
    drop_parent: str = Field(pattern=_SHA)
    facts_head: str = Field(pattern=_SHA)
    changes: tuple[DiffEntry, ...]
    complete: bool
    """False unless the listing reached the count GitHub reports for H..H'."""


class SignCandidate(BaseModel):
    """What sign-gate refuses on before signing: the pull request and who made the change."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    is_draft: bool
    labels: tuple[str, ...]
    authors: frozenset[str]
    decider: str = Field(min_length=1)


class GateReview(BaseModel):
    """A review on the pull request, with the attestation its body carries, if it parsed."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    review_id: int
    reviewer: str = Field(min_length=1)
    state: ReviewStateType
    commit_id: str = Field(pattern=_SHA)
    submitted_at: datetime
    attestation: AttestRecord | None


class TimelineEvent(BaseModel):
    """One event of the pull request's issue timeline: GitHub's id and server time, and its type."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    event_id: int
    kind: str = Field(min_length=1)
    created_at: datetime


class PushScan(BaseModel):
    """Timeline events newer than a point, and whether the whole timeline was read."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    events: tuple[TimelineEvent, ...]
    complete: bool


class SignEntry(BaseModel):
    """The ledger's sign entry for a pull request and gate: the review Mandate posted on a head,
    and whether it still belongs to the current epoch (no advance came after it)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    review_id: int
    head: str = Field(pattern=_SHA)
    current: bool


class SpecUpstream(BaseModel):
    """The spec gate's upstream facts (design 5.5): the meta repo grounding names in `prd_source`,
    whether the attested PRD pull request is merged into meta's integration branch, and the head
    in that pull request's latest valid Approve attestation."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    prd_source_repo: str = Field(min_length=1)
    pull_request: int = Field(gt=0, description="The PRD pull request `merged` is about")
    merged: bool
    latest_attested_head: str | None


class GateDecisionFacts(BaseModel):
    """Everything mandate/gate-decision judges on head H' of one pull request."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    gate: str
    item_id: str = Field(min_length=1)
    superseded_id: str | None
    repo: str
    pull_request: int = Field(gt=0)
    base_ref: str
    head: str = Field(pattern=_SHA)
    gate_app: str = Field(min_length=1)
    reviews: tuple[GateReview, ...]
    re_attest: AttestRecord | None
    head_parent: str = Field(pattern=_SHA)
    facts_check: CheckResult | None
    reviewers: ReviewersAtBase
    changed: ChangedFiles
    drop: tuple[DropEntry, ...]
    adr_dir: str | None
    """The service repo's ADR directory from its profile layout (spec_lint.py:253), if any."""
    labels: tuple[str, ...]
    upstream: SpecUpstream | None
    sign_entry: SignEntry | None
    pushes_after_approve: PushScan
    """Timeline events after the gate App's latest Approve was submitted."""


class GateCondition(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    condition: GateConditionType
    reason: str


class GateVerdict(BaseModel):
    """Passed only with no failed condition; every failed one is named."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    failures: tuple[GateCondition, ...]

    @property
    def passed(self) -> bool:
        return not self.failures


class LabelChange(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    add: tuple[str, ...]
    remove: tuple[str, ...]
