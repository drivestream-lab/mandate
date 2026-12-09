"""The operator ingress's requests and answers (OPS-01 to OPS-03)."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, JsonValue

from src.models.ledger_models import LedgerEntryType
from src.models.workflow_models import InitiativePosition, ProgrammeReadiness


class TriggerRequest(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    operator: str = Field(
        min_length=1, description="Who sends the trigger, as the ledger names them"
    )
    reason: str = Field(min_length=1, description="Why; recorded with the trigger")


class IntakeRequest(BaseModel):
    """The start trigger (INT-01, OPS-03): the lead's brief becomes an initiative. The same brief
    sent twice names the same initiative."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    title: str = Field(min_length=1, max_length=120, description="A short title for the brief")
    brief: str = Field(min_length=1, max_length=20_000)
    operator: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class LedgerEntryView(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    sequence: int
    entry_type: LedgerEntryType
    actor: str
    step: str | None
    recorded_at: datetime
    entry_hash: str
    payload: dict[str, JsonValue] = Field(
        default_factory=dict[str, JsonValue], description="Ids and facts; never a secret (ADR-005)"
    )


class InitiativePositionView(BaseModel):
    """An initiative's position: the workflow's own answer (a Temporal query) and its ledger."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    workflow: InitiativePosition
    ledger: list[LedgerEntryView]


class ProgrammeReadinessView(BaseModel):
    """A programme's readiness: the programme workflow's own answer and its ledger entries."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    workflow: ProgrammeReadiness
    ledger: list[LedgerEntryView]
