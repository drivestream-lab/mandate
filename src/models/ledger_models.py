"""The ledger's entries (ADR-011): what the writer supplies, what is sealed and what is stored."""

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, JsonValue

GENESIS_HASH = "0" * 64
"""The previous hash of the first entry of a chain."""


class LedgerEntryType(StrEnum):
    """What an entry records. Each later component adds the acts it records."""

    OPERATOR_TRIGGER = "operator-trigger"
    PERSONA_OVERRIDE_APPLIED = "persona-override-applied"
    PROGRAMME_TRIGGER = "programme-trigger"
    AGENT_HIRED = "agent-hired"
    TOOL_ACCESS_SET = "tool-access-set"
    PROFILE_DRIFT_REMOVED = "profile-drift-removed"
    MODEL_CHECKED = "model-checked"
    READINESS_RECORDED = "readiness-recorded"
    QUESTION_ASKED = "question-asked"
    QUESTION_ANSWERED = "question-answered"
    INITIATIVE_OPENED = "initiative-opened"
    STEP_OPENED = "step-opened"
    INITIATIVE_CLOSED = "initiative-closed"
    HANDOFF_ACCEPTED = "handoff-accepted"
    HANDOFF_REFUSED = "handoff-refused"
    FORGE_COMMIT = "forge-commit"
    STEP_FINISHED = "step-finished"
    LANE_ROUTED = "lane-routed"
    LANE_HELD = "lane-held"
    LANE_CLOSED = "lane-closed"
    AUTHORISATION = "authorisation"
    PULL_REQUEST_OPENED = "pull-request-opened"
    STEP_WOKEN = "step-woken"
    STEP_ESCALATED = "step-escalated"


class VersionStamp(BaseModel):
    """The versions an act ran under (ER-05). A part not in force yet is None, never guessed."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    pin: str = Field(min_length=1, description="The prayog-skills tag and commit")
    paperclip_build: str = Field(min_length=1, description="The Paperclip build's commit")
    mandate_release: str = Field(min_length=1, description="Mandate's own release")
    hiring_manifest_hash: str | None = Field(default=None)
    policy_version: str | None = Field(default=None)
    model: str | None = Field(default=None)


class LedgerEntryDraft(BaseModel):
    """An act as its writer describes it, before it is linked into the chain."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    idempotency_key: str = Field(min_length=1, description="One entry per key (LED-03)")
    entry_type: LedgerEntryType
    programme: str = Field(min_length=1)
    initiative: str | None = Field(default=None)
    lane: str | None = Field(default=None)
    step: str | None = Field(default=None)
    actor: str = Field(min_length=1, description="An agent id, an App, or a person's identity")
    authoriser: str | None = Field(default=None)
    approval_id: str | None = Field(default=None)
    version_stamp: VersionStamp
    payload: dict[str, JsonValue] = Field(default_factory=dict)


class SealedLedgerEntry(LedgerEntryDraft):
    """A draft linked to the entry before it, with its own hash."""

    previous_hash: str = Field(min_length=64, max_length=64)
    entry_hash: str = Field(min_length=64, max_length=64)


class StoredLedgerEntry(SealedLedgerEntry):
    """An entry as the database holds it: the sequence and time are the database's."""

    sequence: int
    recorded_at: datetime


class ChainProblemType(StrEnum):
    HASH_MISMATCH = "hash-mismatch"
    FORK = "fork"
    BAD_START = "bad-start"
    UNREACHABLE_ENTRY = "unreachable-entry"
    SEQUENCE_ORDER = "sequence-order"
    HEAD_MISMATCH = "head-mismatch"


class ChainProblem(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    problem: ChainProblemType
    sequence: int | None
    detail: str


class ChainVerification(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    entries_checked: int
    problems: tuple[ChainProblem, ...]

    @property
    def intact(self) -> bool:
        return not self.problems
