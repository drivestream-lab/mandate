"""Pure rules for personas: read a persona file and check a library of them. No IO.

Only the frontmatter is read. The body is the agent's text: it is hashed and carried exactly as
written, and nothing in it is ever taken as an instruction to Mandate (a body that looks like
frontmatter or like a command changes nothing here). A malformed or duplicate persona, a
`reports_to` that names nobody, or a reporting cycle is refused with the cause; there is no
repair and no default.
"""

import hashlib
from collections.abc import Mapping

from pydantic import ValidationError

from src.engine.gates.plain_yaml import mapping_of, read_named_yaml
from src.models.persona_models import (
    COORDINATOR_ROLE,
    ORG_CEILING,
    Persona,
    PersonaFrontmatter,
    PersonaStanceType,
)

_FENCE = "---"
_SUFFIX = ".md"
PERSONA_ENTRY_FILE = "AGENTS.md"
"""The file in a Paperclip agent's instructions bundle that holds the persona."""


class PersonaRefusedError(ValueError):
    """A persona or a library is refused; the message is the cause."""


def content_hash(content: str) -> str:
    """Hex SHA-256 of the content as UTF-8, which is the hash Paperclip keeps for the file."""
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def parse_persona(file_name: str, content: str) -> Persona:
    """Read one persona file: frontmatter checked, body untouched. Its id is the file name."""
    if not file_name.endswith(_SUFFIX):
        raise PersonaRefusedError(f"{file_name}: a persona file name ends in {_SUFFIX}")
    frontmatter = _frontmatter(file_name, content)
    return Persona(
        persona_id=file_name.removesuffix(_SUFFIX),
        title=frontmatter.title,
        discipline=frontmatter.discipline,
        level=frontmatter.level,
        role=frontmatter.role,
        stance=frontmatter.stance,
        reports_to=frontmatter.reports_to,
        model=frontmatter.model,
        version=frontmatter.version,
        file_name=file_name,
        content=content,
        content_hash=content_hash(content),
    )


def load_library(files: Mapping[str, str]) -> tuple[Persona, ...]:
    """Every persona of a library, in file name order. Any malformed or duplicate persona, any
    `reports_to` that is neither a persona of the library nor the org ceiling, and any reporting
    cycle refuses the whole library, so a deployment never runs on half of one."""
    personas: dict[str, Persona] = {}
    keys: dict[str, str] = {}
    for file_name in sorted(files):
        persona = parse_persona(file_name, files[file_name])
        earlier = keys.get(persona.key)
        if earlier is not None:
            raise PersonaRefusedError(f"{file_name}: {persona.key} is already defined by {earlier}")
        keys[persona.key] = file_name
        personas[persona.persona_id] = persona
    for persona in personas.values():
        if persona.reports_to != ORG_CEILING and persona.reports_to not in personas:
            raise PersonaRefusedError(
                f"{persona.file_name}: reports_to {persona.reports_to} is not a persona of the "
                f"library and not {ORG_CEILING}"
            )
    for persona in personas.values():
        _refuse_cycle(persona, personas)
    return tuple(personas.values())


def _refuse_cycle(start: Persona, personas: Mapping[str, Persona]) -> None:
    seen = [start.persona_id]
    above = start.reports_to
    while above != ORG_CEILING:
        if above in seen:
            raise PersonaRefusedError(
                f"{start.file_name}: reporting cycle {' -> '.join([*seen, above])}"
            )
        seen.append(above)
        above = personas[above].reports_to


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
    reading = read_named_yaml("\n".join(lines[1:closing]), f"{file_name}: the frontmatter")
    if reading.problem is not None:
        raise PersonaRefusedError(reading.problem)
    loaded = mapping_of(reading.document)
    if loaded is None:
        raise PersonaRefusedError(f"{file_name}: the frontmatter must be a mapping")
    try:
        frontmatter = PersonaFrontmatter.model_validate(loaded)
    except ValidationError as error:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in item['loc']) or 'frontmatter'}: {item['msg']}"
            for item in error.errors()
        )
        raise PersonaRefusedError(f"{file_name}: {problems}") from error
    if (frontmatter.stance is PersonaStanceType.COORDINATOR) != (
        frontmatter.role == COORDINATOR_ROLE
    ):
        raise PersonaRefusedError(
            f"{file_name}: the {COORDINATOR_ROLE} role holds the coordinator stance and no other "
            f"role may (role {frontmatter.role}, stance {frontmatter.stance.value})"
        )
    return frontmatter
