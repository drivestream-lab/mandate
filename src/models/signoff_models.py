"""Signoff models: a pull request as read from GitHub, who holds a gate, and what the check says."""

import re
from datetime import datetime
from enum import StrEnum

from pydantic import AliasGenerator, BaseModel, ConfigDict, Field, field_validator, model_validator

from src.models.gate_models import PullRequestRef
from src.models.ledger_models import RungType

_NON_BLANK = r"\S"
CONTRACT_VERSION = "3"
"""The delivery-contract version Mandate reads; any other is a stop (ER-09)."""


def _serialised(name: str) -> str:
    """The contract spells fields with hyphens."""
    return name.replace("_", "-")


_SHA = r"^[0-9a-f]{40}$"

GATE_DECISION_CONTEXT = "mandate/gate-decision"
"""The name of the one required check on develop and main."""


class ReviewStateType(StrEnum):
    """The states GitHub reports for a pull request review."""

    APPROVED = "APPROVED"
    CHANGES_REQUESTED = "CHANGES_REQUESTED"
    COMMENTED = "COMMENTED"
    DISMISSED = "DISMISSED"
    PENDING = "PENDING"


class ReviewerKindType(StrEnum):
    """The kinds of account GitHub reports for a reviewer."""

    USER = "User"
    BOT = "Bot"
    ORGANIZATION = "Organization"
    MANNEQUIN = "Mannequin"


GOVERNED_BRANCHES = frozenset({"develop", "main"})
"""The lines every merge into which is a gate."""


class PullReview(BaseModel):
    """One review on a pull request."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    review_id: int
    reviewer: str = Field(min_length=1)
    reviewer_id: int | None = Field(
        default=None, description="GitHub's numeric account id; None when it was not read"
    )
    reviewer_kind: ReviewerKindType
    state: ReviewStateType
    commit_id: str = Field(pattern=_SHA)
    body: str
    submitted_at: datetime
    edited: bool = Field(
        description="True when the body was ever edited, by anyone, or the history could not be read"
    )


class PullRequestSnapshot(BaseModel):
    """What the check reads: the head, the labels, the ready state and every review."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    owner: str = Field(
        min_length=1,
        pattern=_NON_BLANK,
        description="The programme's organisation, owner of ref.repo",
    )
    ref: PullRequestRef
    base_ref: str = Field(min_length=1, description="The branch the pull request merges into")
    head_sha: str = Field(pattern=_SHA)
    labels: tuple[str, ...]
    is_draft: bool
    reviews: tuple[PullReview, ...]


class OpenPull(BaseModel):
    """An open pull request: its branch, head commit and labels, as listed."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    ref: PullRequestRef
    base_ref: str
    head_sha: str = Field(pattern=_SHA)
    labels: tuple[str, ...] = ()


class GateIdType(StrEnum):
    """The merge gates of the delivery contract (prayog-skills v3.0.0-rc.1). Until Mandate
    loads the contract itself these ids are fixed here; `outline` is advisory and not one."""

    PRD = "prd"
    SPEC = "spec"
    WAVE = "wave"
    RELEASE = "release"
    ROLLOUT = "rollout"
    CLOSURE = "closure"


GATE_UPSTREAM: dict[GateIdType, GateIdType | None] = {
    GateIdType.PRD: None,
    GateIdType.SPEC: GateIdType.PRD,
    GateIdType.WAVE: GateIdType.SPEC,
    GateIdType.RELEASE: GateIdType.WAVE,
    GateIdType.ROLLOUT: GateIdType.RELEASE,
    GateIdType.CLOSURE: None,
}
"""Each gate's `upstream` in the contract's merge_gates."""

EVIDENCE_GATES = frozenset({GateIdType.WAVE, GateIdType.RELEASE})
"""The gates the contract marks `evidence: required`."""

ADVISORY_GATE = "outline"
"""Named by sign-gate as an advisory decision; never a merge gate."""

_OWNER_NAME = r"^[^/\s]+/[^/\s]+$"


class GateRule(BaseModel):
    """A gate as the check knows it: its contract id, its rung and who holds it at that rung.

    The labels are derived from the id ({gate}/approved, {gate}/revised, {gate}/stale) and are
    never read to decide anything except that the approved one names the gate.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    gate: GateIdType
    branch: str = Field(min_length=1, description="The branch whose merge this gate decides")
    rung: RungType
    holders: frozenset[str] = Field(min_length=1, description="Logins that may sign this gate")
    artifact_paths: tuple[str, ...] = Field(
        min_length=1,
        description="The artifact paths the attestation must cover, as written in the attestation",
    )
    deciding_role: str | None = Field(
        default=None,
        pattern=_NON_BLANK,
        description="Who the ledger names for the deciding role's decision at L2 and L3, which "
        "Mandate's App carries out",
    )

    @property
    def approved_label(self) -> str:
        return f"{self.gate.value}/approved"

    @property
    def revised_label(self) -> str:
        return f"{self.gate.value}/revised"

    @property
    def stale_label(self) -> str:
        return f"{self.gate.value}/stale"

    @property
    def upstream(self) -> GateIdType | None:
        """The gate upstream of this one in the contract, or None."""
        return GATE_UPSTREAM[self.gate]

    @property
    def needs_readiness(self) -> bool:
        """True for the PRD gate: it needs a finished readiness stage, or the skeleton exemption."""
        return self.gate is GateIdType.PRD

    @property
    def needs_evidence(self) -> bool:
        """True where the contract requires run-signed evidence (wave and release)."""
        return self.gate in EVIDENCE_GATES


class AttestedUpstream(BaseModel):
    """An upstream pull request and the head the holder reviewed the signed artifact against."""

    model_config = ConfigDict(
        frozen=True, extra="forbid", alias_generator=AliasGenerator(serialization_alias=_serialised)
    )

    repo: str = Field(pattern=_OWNER_NAME, description="owner/name")
    pull_request: int = Field(gt=0)
    head: str = Field(pattern=_SHA)


class AttestationStamp(BaseModel):
    """The stamp of a v3 attestation: all eight fields, as the signer wrote them."""

    model_config = ConfigDict(
        frozen=True, extra="forbid", alias_generator=AliasGenerator(serialization_alias=_serialised)
    )

    contract_version: str = Field(pattern=_NON_BLANK)
    skill: str = Field(pattern=_NON_BLANK)
    skill_version: str = Field(pattern=_NON_BLANK)
    profile: str = Field(pattern=_NON_BLANK)
    kind: str = Field(pattern=_NON_BLANK)
    repo: str = Field(pattern=_OWNER_NAME, description="owner/name")
    role: str = Field(pattern=_NON_BLANK)
    model: str = Field(pattern=_NON_BLANK)

    @field_validator("contract_version")
    @classmethod
    def _version_three(cls, value: str) -> str:
        if value != CONTRACT_VERSION:
            raise ValueError(f"Mandate reads contract version {CONTRACT_VERSION} only")
        return value


class Attestation(BaseModel):
    """The record `records.attestation` of delivery-contract v3, read from an Approve body.

    Every field is required and no other may be added. Python names are snake_case; the contract
    spells them with hyphens, which `model_dump(by_alias=True)` writes and the reader requires.
    """

    model_config = ConfigDict(
        frozen=True, extra="forbid", alias_generator=AliasGenerator(serialization_alias=_serialised)
    )

    initiative: str = Field(min_length=1, pattern=_NON_BLANK)
    gate: str = Field(description="The merge-gate id, never a label")
    repo: str = Field(pattern=_OWNER_NAME, description="owner/name")
    pull_request: int = Field(gt=0)
    head: str = Field(pattern=_SHA)
    digests: dict[str, str] = Field(min_length=1, description="Hex SHA-256 by artifact path")
    artifact_paths: tuple[str, ...] = Field(min_length=1)
    upstream_heads: tuple[AttestedUpstream, ...] = Field(
        description="Each upstream pull request and the head reviewed against (empty if none)"
    )
    stamp: AttestationStamp

    @field_validator("pull_request", mode="before")
    @classmethod
    def _whole_number(cls, value: object) -> object:
        if isinstance(value, bool):
            raise ValueError("must be a whole number")
        if isinstance(value, str):
            if re.fullmatch(r"[1-9][0-9]*", value) is None:
                raise ValueError("must be a positive whole number")
            return int(value)
        return value

    @field_validator("gate")
    @classmethod
    def _merge_gate(cls, value: str) -> str:
        if value == ADVISORY_GATE:
            raise ValueError("outline is advisory and not a merge gate; it cannot be signed here")
        if value not in {gate.value for gate in GateIdType}:
            raise ValueError("is not a merge gate id of the contract")
        return value

    @model_validator(mode="after")
    def _paths_digests_and_upstreams_agree(self) -> "Attestation":
        if len(set(self.artifact_paths)) != len(self.artifact_paths):
            raise ValueError("artifact-paths names a path twice")
        if set(self.digests) != set(self.artifact_paths):
            raise ValueError("digests and artifact-paths do not name the same paths")
        if any(re.fullmatch(r"[0-9a-f]{64}", item) is None for item in self.digests.values()):
            raise ValueError("a digest must be a lowercase hex SHA-256")
        keys = [f"{item.repo.casefold()}#{item.pull_request}" for item in self.upstream_heads]
        if len(set(keys)) != len(keys):
            raise ValueError("upstream-heads names a pull request twice")
        return self


class SignoffReading(BaseModel):
    """A complete signoff on the current head: label, attested Approve and ready, by a holder."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    signer: str
    label: str
    head_sha: str
    review_id: int
    body_digest: str = Field(pattern=r"^[0-9a-f]{64}$", description="SHA-256 of the Approve body")
    signed_at: datetime
    attestation: Attestation


class GateDecisionStateType(StrEnum):
    """What Mandate posts on the head."""

    SUCCESS = "success"
    FAILURE = "failure"


class SignoffAssessment(BaseModel):
    """The result of reading a pull request against a gate: a signoff, or the reason for none."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    signoff: SignoffReading | None
    reason: str | None


class GateDecisionOutcome(BaseModel):
    """What the check posted on a head, and why."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    state: GateDecisionStateType
    head_sha: str
    reason: str
    signer: str | None


class EscalationNote(BaseModel):
    """Something the re-check could not settle and a person must look at."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    repo: str
    number: int | None
    reason: str


class RecheckReport(BaseModel):
    """What one pass over the open governed pull requests posted and escalated."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    outcomes: tuple[GateDecisionOutcome, ...]
    escalations: tuple[EscalationNote, ...]


MANDATE_ACTOR = "mandate[app]"
WORK_ITEM_PIN_ROLE = "work-item-pin"
"""The role under which the walking skeleton's work item is pinned in the ledger when filed."""
"""Who the ledger names for what Mandate itself records, such as a voided signoff. No GitHub
login can contain brackets, so no account can be mistaken for it."""


class ArtifactLink(BaseModel):
    """A pull request whose change makes another pull request's signoff stale.

    The caller passes the links it knows; nothing is discovered or stored here.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    upstream: PullRequestRef
    downstream: PullRequestRef


class DecisionLink(BaseModel):
    """A pull request holding a non-merge decision, and the merge pull request downstream of it."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    artifact: PullRequestRef
    downstream: PullRequestRef
    decision_role: str = Field(
        min_length=1,
        pattern=_NON_BLANK,
        description="The role this one decision is recorded under (it names the decision's gate)",
    )
    holder: str = Field(
        min_length=1,
        pattern=_NON_BLANK,
        description="Who holds this decision: only their word counts",
    )


class UpstreamHead(BaseModel):
    """The head an upstream pull request had when a downstream signoff was recorded."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    owner: str = Field(min_length=1, pattern=_NON_BLANK, description="Owner of upstream.repo")
    upstream: PullRequestRef
    head_sha: str = Field(pattern=_SHA)


class TreeEntry(BaseModel):
    """One entry of a git tree as GitHub lists it: a name, a mode, a type and an object id."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = Field(min_length=1)
    mode: str
    type: str
    sha: str = Field(pattern=r"^[0-9a-f]{40}$")
