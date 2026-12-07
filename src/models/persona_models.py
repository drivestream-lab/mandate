"""Persona models: the frontmatter of a persona file, the persona as read, and the org it sits in.

A persona is the agent: a job description written for it. Mandate reads its frontmatter and
nothing else: the body is carried and hashed as it is, and is never read as an instruction to
Mandate. The frontmatter is closed: a key that is not listed is refused, and so is a missing one.
"""

import re
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator

_SLUG = r"^[a-z][a-z0-9-]{0,19}$"
_PERSONA_ID = r"^[a-z][a-z0-9-]{0,39}$"
_MODEL = r"^claude-(haiku|sonnet|opus)-[0-9]+(-[0-9]+)*$"
_HEX_SHA256 = r"^[0-9a-f]{64}$"
_SEMVER = re.compile(
    r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
    r"(?:-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$"
)

COORDINATOR_ROLE = "delivery-coordinator"
"""Mandate's own role: the delivery coordinator. It is not a role of the delivery contract; it
takes the delivery's operational calls."""

ORG_CEILING = "board"
"""What a persona reports to when no persona is above it: the people running the programme."""


class PersonaStanceType(StrEnum):
    """What a member does in the delivery (design 3.1)."""

    BUILDER = "builder"
    JUDGE = "judge"
    OWNER = "owner"
    DECIDER = "decider"
    COORDINATOR = "coordinator"


class DisciplineType(StrEnum):
    """The craft a member practises."""

    PRODUCT = "product"
    ENGINEERING = "engineering"
    QUALITY = "quality"
    PLATFORM = "platform"
    OPERATIONS = "operations"
    SECURITY = "security"
    DELIVERY = "delivery"


class LevelType(StrEnum):
    """How senior the member is."""

    MID = "mid"
    SENIOR = "senior"
    LEAD = "lead"
    PRINCIPAL = "principal"
    HEAD = "head"


class PersonaFrontmatter(BaseModel):
    """The only part of a persona file Mandate reads. Any other key is refused, any missing one too."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    title: str = Field(min_length=1, pattern=r"\S", description="The job title")
    discipline: DisciplineType
    level: LevelType
    role: str = Field(pattern=_SLUG, description="A role name from the delivery contract")
    stance: PersonaStanceType
    reports_to: str = Field(
        pattern=_PERSONA_ID, description="Another persona's file name without .md, or the ceiling"
    )
    model: str = Field(pattern=_MODEL, description="A Haiku, Sonnet or Opus model")
    version: str = Field(description="Semantic version of the persona text")

    @field_validator("version", mode="before")
    @classmethod
    def _semver(cls, value: object) -> str:
        if not isinstance(value, str) or _SEMVER.match(value) is None:
            raise ValueError("version must be a semantic version such as 0.1.0")
        return value


class Persona(BaseModel):
    """A persona file as read: its frontmatter and the file's exact text with its hash."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    persona_id: str = Field(pattern=_PERSONA_ID, description="The file name without .md")
    title: str
    discipline: DisciplineType
    level: LevelType
    role: str
    stance: PersonaStanceType
    reports_to: str
    model: str
    version: str
    file_name: str = Field(min_length=1, description="The file in the library it was read from")
    content: str = Field(description="The whole file as written, which is what an agent is given")
    content_hash: str = Field(pattern=_HEX_SHA256, description="Hex SHA-256 of the content bytes")

    @property
    def key(self) -> str:
        """The agent's key in a fleet and its roster: its role and stance."""
        return persona_key(self.role, self.stance)


def persona_key(role: str, stance: PersonaStanceType) -> str:
    return f"{role}.{stance.value}"
