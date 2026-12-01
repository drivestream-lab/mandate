"""Outline intake models: what a lead submits and what comes back."""

from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from src.models.step_models import GateResumeResult

_NON_BLANK = r"\S"


class OutlineSubmission(BaseModel):
    """An outline as the programme lead submits it."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    submitter: str = Field(min_length=1, pattern=_NON_BLANK)
    text: str = Field(min_length=1, pattern=_NON_BLANK)


class OutlineOutcomeType(StrEnum):
    """Where an outline stands."""

    RETURNED = "returned"
    ASKED = "asked"
    WAITING = "waiting"
    ACCEPTED = "accepted"
    DECLINED = "declined"


class OutlineIntakeResult(BaseModel):
    """What intake did with an outline. `gaps` names each missing section of a returned outline."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    outcome: OutlineOutcomeType
    gaps: tuple[str, ...] = ()
    initiative_id: str | None = None
    submitter: str | None = None
    work_item_id: UUID | None = None
    gate_id: UUID | None = None
    issue_id: str | None = None
    question_id: str | None = None
    resume: GateResumeResult | None = None
