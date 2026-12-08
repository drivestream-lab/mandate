"""Pure rules that turn the hiring list, the lane and the persona library into the plan of agents.

The first rule that fails stops the plan, by name. The contract's names are unchanged; Mandate's
own are in FleetRefusalType. No IO.
"""

import hashlib
import json
import re
import uuid
from collections.abc import Collection, Mapping
from dataclasses import dataclass

from pydantic import ValidationError

from src.engine.fleet.lane_rules import skill_roles as roles_of_skills
from src.engine.gates.plain_yaml import read_named_yaml
from src.engine.personas.persona_rules import PersonaRefusedError, content_hash, load_library
from src.models.contract_models import WorkflowDefinition
from src.models.fleet_models import (
    Catalogue,
    FleetPlan,
    FleetRefusalType,
    FleetRefusedError,
    Lane,
    OnboardingStateType,
    PlannedAgent,
    StanceSources,
)
from src.models.persona_models import COORDINATOR_ROLE as COORDINATOR_AGENT_ROLE
from src.models.persona_models import ORG_CEILING, Persona, PersonaStanceType
from src.models.provisioning_models import CompanySkill
from src.models.role_models import ContractRoles

_NAMESPACE = uuid.UUID("6f1d3f0e-5b7a-4c1e-9a52-0d9c2a7b1e11")
COORDINATOR_ROLE = "delivery-coordinator"
"""Mandate's relay agent's setup key (unchanged, so the relay keeps its id, key and rights). It is
not a role of the contract."""
RELAY_NAME = "mandate-relay"
"""The relay's name in Paperclip: it carries and records for Mandate, and judges nothing."""
LIBRARY_DIR = "personas/library/"
"""Where the persona library is, relative to the repo root; a hire is a file of it."""


@dataclass(frozen=True)
class HiredMember:
    """One member of the hiring list: its persona and the skills it holds."""

    persona: Persona
    skills: tuple[str, ...]

    @property
    def role(self) -> str:
        return self.persona.role

    @property
    def stance(self) -> PersonaStanceType:
        return self.persona.stance


def read_catalogue(text: str) -> Catalogue:
    """The hiring list as written: one plain YAML document in which no key repeats (a repeated
    hire is refused, never dropped), checked against the closed catalogue model."""
    reading = read_named_yaml(text, "the fleet catalogue")
    if reading.problem is not None:
        raise FleetRefusedError(FleetRefusalType.INPUTS_UNREADABLE, reading.problem)
    try:
        return Catalogue.model_validate(reading.document)
    except ValidationError as error:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in item['loc'])}: {item['msg']}"
            for item in error.errors()
        )
        raise FleetRefusedError(
            FleetRefusalType.INPUTS_UNREADABLE, f"the fleet catalogue does not load: {problems}"
        ) from error


def catalogue_digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def setup_id(company_id: str, programme: str, *parts: str) -> uuid.UUID:
    """The same agent id for the same company, programme and persona, so a rerun finds its
    agents. Paperclip's agent ids are global, so the company is part of the id."""
    return uuid.uuid5(_NAMESPACE, "/".join((company_id, programme, *parts)))


def hired_members(
    catalogue: Catalogue, persona_texts: Mapping[str, str]
) -> tuple[HiredMember, ...]:
    """The hiring list read against the persona library, in hiring order. Refuses by name a hire
    with no persona, a library that does not load, and a member whose superior is not hired."""
    library_files = {
        name.removeprefix(LIBRARY_DIR): text
        for name, text in persona_texts.items()
        if name.startswith(LIBRARY_DIR)
    }
    try:
        library = {persona.persona_id: persona for persona in load_library(library_files)}
    except PersonaRefusedError as error:
        raise FleetRefusedError(FleetRefusalType.PERSONA_REFUSED, str(error)) from error
    members: list[HiredMember] = []
    for persona_id, hire in catalogue.hires.items():
        persona = library.get(persona_id)
        if persona is None:
            raise FleetRefusedError(
                FleetRefusalType.NO_BASELINE_FOR_ROLE,
                f"{persona_id} is hired and the library has no persona of that name",
            )
        members.append(HiredMember(persona=persona, skills=hire.skills))
    for member in members:
        above = member.persona.reports_to
        if above != ORG_CEILING and above not in catalogue.hires:
            raise FleetRefusedError(
                FleetRefusalType.PERSONA_REFUSED,
                f"{member.persona.persona_id} reports to {above}, who is not hired",
            )
    return tuple(members)


def plan_fleet(
    programme: str,
    company_id: str,
    catalogue: Catalogue,
    catalogue_text_digest: str,
    lane: Lane,
    roles: ContractRoles,
    workflow: WorkflowDefinition,
    persona_texts: Mapping[str, str],
    sources: StanceSources,
) -> FleetPlan:
    """Check the hiring list against the lane and the pin, and plan every agent. Refuses by name."""
    members = hired_members(catalogue, persona_texts)
    for member in members:
        if member.role not in roles.names and member.role != COORDINATOR_AGENT_ROLE:
            raise FleetRefusedError(
                FleetRefusalType.UNKNOWN_ROLE,
                f"{member.persona.persona_id} has role {member.role}, which is not in the contract",
            )
    refuse_stances(members, sources)
    for member in members:
        if member.persona.model not in catalogue.models:
            raise FleetRefusedError(
                FleetRefusalType.UNKNOWN_MODEL,
                f"{member.persona.persona_id} names the model {member.persona.model}, which the "
                f"catalogue does not list ({', '.join(catalogue.models)})",
            )
    hired_roles = {member.role for member in members}
    for role in lane.roles():
        if role not in hired_roles:
            raise FleetRefusedError(
                FleetRefusalType.NO_BASELINE_FOR_ROLE,
                f"the lane needs {role} and nobody of that role is hired",
            )
    runs = roles_of_skills(workflow)
    held: set[tuple[str, str]] = set()
    for member in members:
        for skill in member.skills:
            if member.role not in runs.get(skill, frozenset()):
                raise FleetRefusedError(
                    FleetRefusalType.SKILL_NOT_OF_ROLE,
                    f"{skill} is not a skill of {member.role} in the pinned workflow",
                )
            held.add((member.role, skill))
    for role in lane.roles():
        for skill in sorted(lane.skills_of(role)):
            if (role, skill) not in held:
                raise FleetRefusedError(
                    FleetRefusalType.ROLE_SKILL_UNASSIGNED,
                    f"{skill} is a skill of {role} on the lane and no hire holds it",
                )
    shared = _shared_persona(catalogue, persona_texts)
    agents = tuple(
        _with_shared(_planned(programme, company_id, member, catalogue), shared)
        for member in members
    )
    return FleetPlan(
        catalogue_version=catalogue.version,
        catalogue_digest=catalogue_text_digest,
        agents=agents,
        coordinator_name=f"{programme} {RELAY_NAME}",
        coordinator_setup_id=setup_id(company_id, programme, COORDINATOR_ROLE),
    )


def refuse_stances(members: tuple[HiredMember, ...], sources: StanceSources) -> None:
    """Each member's stance must be one the contract gives its role (design 3.1), and exactly one
    member is the coordinator, who alone may assign work."""
    by_stance = {
        PersonaStanceType.BUILDER: sources.builders,
        PersonaStanceType.JUDGE: sources.judges,
        PersonaStanceType.OWNER: sources.owners,
        PersonaStanceType.DECIDER: sources.deciders,
    }
    for member in members:
        roles = by_stance.get(member.stance)
        if roles is not None and member.role not in roles:
            raise FleetRefusedError(
                FleetRefusalType.STANCE_NOT_OF_ROLE,
                f"{member.persona.persona_id} is a {member.stance.value} as {member.role}, and the "
                f"pinned contract gives {member.role} no such part",
            )
    coordinators = [
        m.persona.persona_id for m in members if m.stance is PersonaStanceType.COORDINATOR
    ]
    if len(coordinators) != 1:
        raise FleetRefusedError(
            FleetRefusalType.NOT_ONE_ASSIGNER,
            f"exactly one hire must be the coordinator, who alone assigns work; found {coordinators}",
        )


def _shared_persona(catalogue: Catalogue, persona_texts: Mapping[str, str]) -> tuple[str, str]:
    """(version, text) of the team practice appended to every member's persona."""
    text = persona_texts.get(catalogue.team_practice)
    if text is None:
        raise FleetRefusedError(
            FleetRefusalType.NO_BASELINE_FOR_ROLE,
            f"the team practice {catalogue.team_practice} is not there",
        )
    match = re.search(r"^version:\s*(\S+)\s*$", text, re.MULTILINE)
    if match is None or not text.startswith("---"):
        raise FleetRefusedError(
            FleetRefusalType.NO_BASELINE_FOR_ROLE,
            f"the team practice {catalogue.team_practice} has no version in its frontmatter",
        )
    return match.group(1), text


def _with_shared(agent: PlannedAgent, shared: tuple[str, str]) -> PlannedAgent:
    """The agent's persona with the team practice appended: one text, one hash, and a version
    naming both, so a run is traceable to the exact words it was given."""
    version, text = shared
    combined = f"{agent.persona_text.rstrip()}\n\n{text}"
    return agent.model_copy(
        update={
            "persona_text": combined,
            "persona_hash": content_hash(combined),
            "persona_version": f"{agent.persona_version}+shared.{version}",
        }
    )


def _planned(
    programme: str, company_id: str, member: HiredMember, catalogue: Catalogue
) -> PlannedAgent:
    persona = member.persona
    hire = catalogue.hires[persona.persona_id]
    return PlannedAgent(
        persona_id=persona.persona_id,
        title=persona.title,
        role=persona.role,
        stance=persona.stance,
        reports_to=persona.reports_to,
        name=f"{programme} {persona.persona_id}",
        setup_id=setup_id(company_id, programme, "hire", persona.persona_id),
        paperclip_role=hire.paperclip_role,
        runtime=catalogue.runtime,
        model=persona.model,
        adapter_config=catalogue.adapter_config,
        persona_file=f"{LIBRARY_DIR}{persona.file_name}",
        persona_version=persona.version,
        persona_text=persona.content,
        persona_hash=persona.content_hash,
        skills=member.skills,
        budget_monthly_cents=hire.budget_monthly_cents,
        rung=catalogue.rung,
    )


def input_digest(parts: Mapping[str, str]) -> str:
    """The digest of what an enrolment was asked on; the same inputs give the same digest."""
    return hashlib.sha256(
        json.dumps(dict(parts), sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def persona_held(planned_hash: str, planned_text: str, live_hash: str, live_text: str) -> bool:
    """True when the instructions Paperclip reads back are the persona, by hash and by text."""
    return live_hash == planned_hash and live_text == planned_text


def pinned_skill_keys(
    skills: Collection[CompanySkill], repo: str, commit: str, wanted: Collection[str]
) -> dict[str, str]:
    """The full key of each wanted skill, taken only from skills imported from the pinned
    repository at the pinned commit. A skill of the same slug from anywhere else is ignored, and
    two pinned skills of one slug, or none, are refused."""
    found: dict[str, list[str]] = {}
    for skill in skills:
        if skill.source_ref == commit and skill.source_locator is not None:
            if skill.source_locator.rstrip("/").lower().endswith(f"github.com/{repo}".lower()):
                found.setdefault(skill.slug, []).append(skill.key)
    keys: dict[str, str] = {}
    for slug in sorted(wanted):
        held = found.get(slug, [])
        if len(held) != 1:
            raise FleetRefusedError(
                FleetRefusalType.SKILL_NOT_PINNED,
                f"{slug} is held {len(held)} times from {repo} at {commit}; it must be once",
            )
        keys[slug] = held[0]
    return keys


def claimable(state: OnboardingStateType, age_seconds: float, stale_after_seconds: float) -> bool:
    """Whether a run may take the enrolment now. One that is provisioning is someone else's until
    it has gone stale (a crashed process); one that is ready is run again as a reconcile."""
    if state is OnboardingStateType.PROVISIONING:
        return age_seconds >= stale_after_seconds
    return True


def retry_wanted(
    state: OnboardingStateType, age_seconds: float, stale_after_seconds: float
) -> bool:
    """Whether registering the same inputs again should run the job again: when a person has
    something to retry, or the earlier run stopped without finishing."""
    if state in (
        OnboardingStateType.WAITING_FOR_HUMAN,
        OnboardingStateType.FAILED,
        OnboardingStateType.READY,
    ):
        return True
    return age_seconds >= stale_after_seconds
