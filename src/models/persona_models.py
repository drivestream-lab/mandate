"""Persona models: a versioned persona file, who it is deployed to, and what a deployment records.

A persona is text written for an agent. Mandate reads its frontmatter (role, stance, version) and
nothing else: the body is carried and hashed as it is, and is never read as an instruction to
Mandate.
"""

import re
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator

_SLUG = r"^[a-z][a-z0-9-]{0,19}$"
_HEX_SHA256 = r"^[0-9a-f]{64}$"
_SEMVER = re.compile(
    r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
    r"(?:-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$"
)


class PersonaStanceType(StrEnum):
    """Whether the persona does the work, challenges it or decides."""

    BUILDER = "builder"
    CHALLENGER = "challenger"
    DECIDER = "decider"
    COORDINATOR = "coordinator"


COORDINATOR_ROLE = "delivery-coordinator"
"""Mandate's own role: the delivery coordinator. It is not a role of the delivery contract; every
team reports to it, and it takes the delivery's operational calls."""


class PersonaFrontmatter(BaseModel):
    """The only part of a persona file Mandate reads. Any other key is refused."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    role: str = Field(pattern=_SLUG, description="A role name from the delivery contract")
    stance: PersonaStanceType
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

    role: str
    stance: PersonaStanceType
    version: str
    file_name: str = Field(min_length=1, description="The file in personas/ it was read from")
    content: str = Field(description="The whole file as written, which is what an agent is given")
    content_hash: str = Field(pattern=_HEX_SHA256, description="Hex SHA-256 of the content bytes")

    @property
    def key(self) -> str:
        """The persona's name: its role and stance."""
        return persona_key(self.role, self.stance)


def persona_key(role: str, stance: PersonaStanceType) -> str:
    return f"{role}.{stance.value}"
