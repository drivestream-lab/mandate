"""Role models: the role card, the roles a delivery contract names, who may hold a gate, and what
an agent tries to do in a programme."""

import hashlib
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.models.gate_models import GateClassType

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


class RefusalReasonType(StrEnum):
    """Why an agent's action was refused."""

    NOT_HIRED = "not_hired"
    OUTSIDE_ROLE = "outside_role"
    OUTSIDE_PROGRAMME = "outside_programme"


class RoleAssignment(BaseModel):
    """An agent hired into a role on a programme, as the ledger records it."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    agent_id: str
    programme: str
    role: str
    card_digest: str | None = Field(
        default=None,
        description="Digest of the role card a hire made before the persona-first org was "
        "decided on; None for a hire of a persona, which has no card",
    )


class AgentAction(BaseModel):
    """An agent acting as a role on a programme."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    agent_id: str = Field(min_length=1, pattern=_NON_BLANK)
    programme: str = Field(pattern=_SLUG)
    role: str = Field(pattern=_SLUG, description="The role the agent acts as")
    activity: str = Field(min_length=1, pattern=_NON_BLANK)
