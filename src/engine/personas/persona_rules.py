"""Pure rules for personas: read a persona file and check a set of them. No IO.

Only the frontmatter is read. The body is the agent's text: it is hashed and carried exactly as
written, and nothing in it is ever taken as an instruction to Mandate (a body that looks like
frontmatter or like a command changes nothing here). A malformed or duplicate persona is refused
with the cause; there is no repair and no default.
"""

import hashlib
from collections.abc import Mapping

import yaml
from pydantic import ValidationError

from src.models.persona_models import COORDINATOR_ROLE, Persona, PersonaFrontmatter
from src.models.role_models import ContractRoles

_FENCE = "---"
PERSONA_ENTRY_FILE = "AGENTS.md"
"""The file in a Paperclip agent's instructions bundle that holds the persona."""


class PersonaRefusedError(ValueError):
    """A persona or a deployment is refused; the message is the cause."""


def content_hash(content: str) -> str:
    """Hex SHA-256 of the content as UTF-8, which is the hash Paperclip keeps for the file."""
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def parse_persona(file_name: str, content: str, roles: ContractRoles) -> Persona:
    """Read one persona file: frontmatter checked, body untouched."""
    frontmatter = _frontmatter(file_name, content)
    if frontmatter.role not in roles.names and frontmatter.role != COORDINATOR_ROLE:
        raise PersonaRefusedError(
            f"{file_name}: role {frontmatter.role} is not a role in the delivery contract"
        )
    return Persona(
        role=frontmatter.role,
        stance=frontmatter.stance,
        version=frontmatter.version,
        file_name=file_name,
        content=content,
        content_hash=content_hash(content),
    )


def load_personas(files: Mapping[str, str], roles: ContractRoles) -> tuple[Persona, ...]:
    """Every persona of a directory, in file name order. Any malformed or duplicate persona
    refuses the whole set, so a deployment never runs on half a directory."""
    personas: dict[str, Persona] = {}
    for file_name in sorted(files):
        persona = parse_persona(file_name, files[file_name], roles)
        earlier = personas.get(persona.key)
        if earlier is not None:
            raise PersonaRefusedError(
                f"{file_name}: {persona.key} is already defined by {earlier.file_name}"
            )
        personas[persona.key] = persona
    return tuple(personas.values())


def _frontmatter(file_name: str, content: str) -> PersonaFrontmatter:
    lines = content.split("\n")
    if lines[0].rstrip("\r") != _FENCE:
        raise PersonaRefusedError(f"{file_name}: the file must start with a --- frontmatter fence")
    closing = next(
        (index for index, line in enumerate(lines[1:], start=1) if line.rstrip("\r") == _FENCE),
        None,
    )
    if closing is None:
        raise PersonaRefusedError(f"{file_name}: the frontmatter is not closed by a --- line")
    try:
        loaded = yaml.safe_load("\n".join(lines[1:closing]))
    except yaml.YAMLError as error:
        raise PersonaRefusedError(f"{file_name}: the frontmatter is not valid YAML") from error
    if not isinstance(loaded, dict):
        raise PersonaRefusedError(f"{file_name}: the frontmatter must be a mapping")
    try:
        return PersonaFrontmatter.model_validate(loaded)
    except ValidationError as error:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in item['loc']) or 'frontmatter'}: {item['msg']}"
            for item in error.errors()
        )
        raise PersonaRefusedError(f"{file_name}: {problems}") from error
