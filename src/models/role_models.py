"""Role models: the role card, the roles a delivery contract names, who may hold a gate, and what
an agent tries to do in a programme."""

import hashlib
from enum import StrEnum
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.models.gate_models import GateClassType
from src.models.ledger_models import RungType

_NON_BLANK = r"\S"
_SLUG = r"^[a-z][a-z0-9-]{0,19}$"
"""The contract's naming pattern for roles; a programme slug follows the same rule."""


class ContractRoles(BaseModel):
    """The `roles` block of the delivery contract: the role names, never written in Mandate."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    core: tuple[str, ...] = Field(min_length=1)
    deciders: tuple[str, ...] = Field(min_length=1)
    optional: tuple[str, ...] = Field(default=())

    @property
    def names(self) -> frozenset[str]:
        return frozenset((*self.core, *self.deciders, *self.optional))


class RoleBudget(BaseModel):
    """What an agent in the role may spend."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    monthly_limit_cents: int = Field(gt=0)


class RoleCard(BaseModel):
    """A versioned definition of a role. A change is a new version, never an edit in place."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    role: str = Field(pattern=_SLUG, description="A role name from the delivery contract")
    version: int = Field(ge=1)
    responsibilities: tuple[str, ...] = Field(min_length=1)
    gates_held: tuple[GateClassType, ...] = Field(description="Gate classes the role decides")
    skills: tuple[str, ...] = Field(min_length=1, description="The skills bundle")
    tools: tuple[str, ...] = Field(min_length=1, description="Tools the role may use")
    environments: tuple[str, ...] = Field(min_length=1, description="Where the role may act")
    budget: RoleBudget

    @model_validator(mode="after")
    def _parts_are_not_blank(self) -> "RoleCard":
        for part in (self.responsibilities, self.skills, self.tools, self.environments):
            if any(not item.strip() for item in part):
                raise ValueError("a role card entry must not be blank")
        if len(set(self.gates_held)) != len(self.gates_held):
            raise ValueError("a gate class appears more than once")
        return self

    def digest(self) -> str:
        """Hex SHA-256 of the card, so a decision pins the exact version it was made on."""
        return hashlib.sha256(self.model_dump_json().encode()).hexdigest()


class HolderType(StrEnum):
    """What kind of thing claims to hold a gate."""

    PERSON = "person"
    ROLE_AGENT = "role_agent"
    DETERMINISTIC_CHECK = "deterministic_check"


class RefusalReasonType(StrEnum):
    """Why an agent's action or a gate claim was refused."""

    NOT_HIRED = "not_hired"
    OUTSIDE_ROLE = "outside_role"
    OUTSIDE_PROGRAMME = "outside_programme"
    CHECK_CANNOT_DECIDE = "check_cannot_decide"
    ROLE_HOLDS_NO_GATES = "role_holds_no_gates"
    SELF_DECISION = "self_decision"
    QUESTION_MISMATCH = "question_mismatch"
    NOT_A_HOLDER = "not_a_holder"
    ALREADY_DECIDED = "already_decided"
    GATE_CLASS_NOT_HELD = "gate_class_not_held"


class HiringProposal(BaseModel):
    """A proposal to place an agent in a role on a programme."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    proposal_id: UUID = Field(
        default_factory=uuid4,
        description="Unique per proposal, so a re-proposal is a new question and a new gate",
    )
    programme: str = Field(pattern=_SLUG)
    agent_id: str = Field(min_length=1, pattern=_NON_BLANK, description="The Paperclip agent")
    agent_name: str = Field(min_length=1, pattern=_NON_BLANK)
    proposer: str = Field(
        min_length=1, pattern=_NON_BLANK, description="Who proposed the hire; never its decider"
    )
    card: RoleCard
    card_commit: str = Field(pattern=r"^[0-9a-f]{40}$", description="Commit the card is kept at")
    reason: str = Field(min_length=1, pattern=_NON_BLANK, description="Why this agent, this role")
    rung: RungType = Field(description="The rung the hiring gate is decided at")


class RoleAssignment(BaseModel):
    """An agent hired into a role on a programme, as the ledger records it."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    agent_id: str
    programme: str
    role: str
    card_digest: str = Field(description="Digest of the role card the hire was decided on")


class AgentAction(BaseModel):
    """An agent acting as a role on a programme."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    agent_id: str = Field(min_length=1, pattern=_NON_BLANK)
    programme: str = Field(pattern=_SLUG)
    role: str = Field(pattern=_SLUG, description="The role the agent acts as")
    activity: str = Field(min_length=1, pattern=_NON_BLANK)


class GateHolderClaim(BaseModel):
    """Someone or something asking to hold a gate class on a programme."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    holder_id: str = Field(min_length=1, pattern=_NON_BLANK)
    holder_type: HolderType
    programme: str = Field(pattern=_SLUG)
    gate_class: GateClassType
