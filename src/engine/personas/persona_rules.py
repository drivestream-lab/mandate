"""Pure rules for personas: read a persona file, check a set of them, and decide what a
deployment must do. No IO.

Only the frontmatter is read. The body is the agent's text: it is hashed and carried exactly as
written, and nothing in it is ever taken as an instruction to Mandate (a body that looks like
frontmatter or like a command changes nothing here). A malformed or duplicate persona is refused
with the cause; there is no repair and no default.
"""

import hashlib
from collections.abc import Collection, Mapping

import yaml
from pydantic import ValidationError

from src.models.persona_models import (
    Persona,
    PersonaAgentEntry,
    PersonaAgentMap,
    PersonaDeployActionType,
    PersonaFrontmatter,
    PersonaStamp,
    persona_key,
)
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
    if frontmatter.role not in roles.names:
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


def read_persona_agent_map(text: str) -> PersonaAgentMap:
    """Read the role-to-agent mapping (YAML: `agents:` with role, stance and agent_id each)."""
    try:
        return PersonaAgentMap.model_validate(yaml.safe_load(text))
    except (yaml.YAMLError, ValidationError) as error:
        raise PersonaRefusedError("the persona-to-agent mapping is not readable") from error


def agent_for(persona: Persona, mapping: PersonaAgentMap) -> PersonaAgentEntry:
    """The agent the persona is mapped to. Mandate never creates one: no mapping is a refusal."""
    found = [
        entry
        for entry in mapping.agents
        if entry.role == persona.role and entry.stance is persona.stance
    ]
    if not found:
        raise PersonaRefusedError(f"{persona.key} is not mapped to any Paperclip agent")
    if len(found) > 1:
        raise PersonaRefusedError(f"{persona.key} is mapped to more than one Paperclip agent")
    return found[0]


def check_mapping(personas: Collection[Persona], mapping: PersonaAgentMap) -> None:
    """Refuse a mapping that names a persona that is not there, or one agent twice."""
    known = {persona.key for persona in personas}
    for entry in mapping.agents:
        if persona_key(entry.role, entry.stance) not in known:
            raise PersonaRefusedError(
                f"{persona_key(entry.role, entry.stance)} is mapped to an agent but has no persona file"
            )
    ids = [entry.agent_id for entry in mapping.agents]
    if len(set(ids)) != len(ids):
        raise PersonaRefusedError("one Paperclip agent is mapped to more than one persona")


def plan_deployment(
    persona: Persona,
    agent_id: str,
    recorded: PersonaStamp | None,
    recorded_agent_id: str | None,
    live_hash: str | None,
) -> PersonaDeployActionType:
    """What to do: the persona's version and hash are compared with the latest ledger entry for
    its role and stance, and the live instructions with the persona.

    - UNCHANGED: same version, same content, same agent, and the agent holds the text now.
    - RECORDED_ONLY: the agent already holds the text; only the ledger is missing it.
    - DEPLOYED: the agent is given the text, then it is recorded.
    Changed text under an old version, or an older version, is refused.
    """
    holds_it = live_hash == persona.content_hash
    if recorded is None:
        return (
            PersonaDeployActionType.RECORDED_ONLY if holds_it else PersonaDeployActionType.DEPLOYED
        )
    order = _compare_versions(persona.version, recorded.version)
    if order < 0:
        raise PersonaRefusedError(
            f"{persona.key} {persona.version} is older than the recorded {recorded.version}"
        )
    if order == 0 and persona.content_hash != recorded.content_hash:
        raise PersonaRefusedError(
            f"{persona.key} {persona.version} has changed text under the same version; "
            "raise the version"
        )
    if order == 0 and recorded_agent_id == agent_id:
        if holds_it:
            return PersonaDeployActionType.UNCHANGED
        return PersonaDeployActionType.DEPLOYED
    return PersonaDeployActionType.RECORDED_ONLY if holds_it else PersonaDeployActionType.DEPLOYED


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


def _compare_versions(left: str, right: str) -> int:
    """Semantic version precedence: -1, 0 or 1. Build metadata is ignored."""
    left_core, left_pre = _split(left)
    right_core, right_pre = _split(right)
    if left_core != right_core:
        return -1 if left_core < right_core else 1
    if left_pre == right_pre:
        return 0
    if not left_pre:
        return 1
    if not right_pre:
        return -1
    for a, b in zip(left_pre, right_pre, strict=False):
        if a == b:
            continue
        a_num, b_num = a.isdigit(), b.isdigit()
        if a_num and b_num:
            return -1 if int(a) < int(b) else 1
        if a_num != b_num:
            return -1 if a_num else 1
        return -1 if a < b else 1
    if len(left_pre) == len(right_pre):
        return 0
    return -1 if len(left_pre) < len(right_pre) else 1


def _split(version: str) -> tuple[tuple[int, int, int], tuple[str, ...]]:
    main = version.split("+", 1)[0]
    core, _, pre = main.partition("-")
    major, minor, patch = (int(part) for part in core.split("."))
    return (major, minor, patch), tuple(pre.split(".")) if pre else ()
