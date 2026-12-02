"""Models for the sweep of Paperclip's assignments against the ledger, and for stalled steps."""

from datetime import datetime, timedelta

from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.models.kernel_models import VersionStamp

MIN_STALL_SECONDS = 30
"""The shortest time a step may be left unstarted before it is escalated. A shorter policy would
escalate steps that are merely waiting for Paperclip to wake the agent."""


ASSIGNMENT_ROLE = "step-assignment"
"""The ledger role of a record of a step's assignment."""
ASSIGN_OPTION = "assign"
"""The prefix of the choice that records an assignment: `assign:<agent id>`."""
ISSUE_EVIDENCE = "assigned-issue"
"""The kind of the evidence that names the Paperclip issue an assignment was made on."""


class AssignmentWatchWiring(BaseModel):
    """What the sweep is told besides its services: the stamp on the records it writes and the
    people whose hiring decisions count."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    stamp: VersionStamp
    holders: frozenset[str]


class StallPolicy(BaseModel):
    """How long an assigned step may go without a run before it is escalated."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    after: timedelta

    @field_validator("after")
    @classmethod
    def _not_below_the_minimum(cls, value: timedelta) -> timedelta:
        if value < timedelta(seconds=MIN_STALL_SECONDS):
            raise ValueError(f"the stall policy must be at least {MIN_STALL_SECONDS} seconds")
        return value


class RecordedAssignment(BaseModel):
    """What the ledger says about one step's assignment."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    step: str = Field(min_length=1, description="The ledger target: work item, node and visit")
    agent_id: str
    issue_id: str
    recorded_at: datetime


class AssignmentChange(BaseModel):
    """One entry of an issue's activity that set its assignee."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    agent_id: str
    actor_type: str
    actor_id: str


class AssignmentEscalation(BaseModel):
    """An assignment or a stall Mandate escalated, with why."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    issue_id: str
    agent_id: str
    reason: str


class AssignmentSweepReport(BaseModel):
    """What one sweep found. Only escalations recorded by this sweep are listed: one already in
    the ledger is not raised again."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    checked: int
    unexplained: tuple[AssignmentEscalation, ...] = ()
    stalled: tuple[AssignmentEscalation, ...] = ()
