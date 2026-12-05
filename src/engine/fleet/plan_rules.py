"""Pure rules that turn the catalogue, the lane and the personas into the plan of agents.

The first rule that fails stops the plan, by name. The contract's names are unchanged; Mandate's
own are in FleetRefusalType. No IO.
"""

import hashlib
import json
import re
import uuid
from collections.abc import Collection, Mapping

from src.engine.fleet.lane_rules import HarnessProfile
from src.engine.personas.persona_rules import content_hash, PersonaRefusedError, parse_persona
from src.models.fleet_models import (
    Catalogue,
    CatalogueRole,
    CatalogueStance,
    FleetPlan,
    FleetRefusalType,
    FleetRefusedError,
    Lane,
    OnboardingStateType,
    PlannedAgent,
)
from src.models.gate_models import GateClassType
from src.models.persona_models import COORDINATOR_ROLE as COORDINATOR_AGENT_ROLE
from src.models.persona_models import PersonaStanceType
from src.models.provisioning_models import CompanySkill
from src.models.role_models import ContractRoles, RoleBudget, RoleCard

_NAMESPACE = uuid.UUID("6f1d3f0e-5b7a-4c1e-9a52-0d9c2a7b1e11")
COORDINATOR_ROLE = "delivery-coordinator"
"""Mandate's relay agent's setup key (unchanged, so the relay keeps its id, key and rights). It is
not a role of the contract."""
RELAY_NAME = "mandate-relay"
"""The relay's name in Paperclip: it carries and records for Mandate, and judges nothing."""


def catalogue_digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def setup_id(company_id: str, programme: str, *parts: str) -> uuid.UUID:
    """The same agent id for the same company, programme, role and stance, so a rerun finds its
    agents. Paperclip's agent ids are global, so the company is part of the id."""
    return uuid.uuid5(_NAMESPACE, "/".join((company_id, programme, *parts)))


def role_card(role: str, entry: CatalogueRole, lane: Lane) -> RoleCard:
    """The role's card: the catalogue's text, the skills the lane gives the role."""
    try:
        gates = tuple(GateClassType(name) for name in entry.card.gates_held)
    except ValueError as error:
        raise FleetRefusedError(
            FleetRefusalType.CARD_NOT_OF_ROLE, f"{role} holds a gate class that does not exist"
        ) from error
    return RoleCard(
        role=role,
        version=entry.card.version,
        responsibilities=entry.card.responsibilities,
        gates_held=gates,
        skills=tuple(sorted(lane.skills_of(role))) or ("none",),
        tools=entry.card.tools,
        environments=entry.card.environments,
        budget=RoleBudget(monthly_limit_cents=entry.card.budget_monthly_cents),
    )


def plan_fleet(
    programme: str,
    company_id: str,
    catalogue: Catalogue,
    catalogue_text_digest: str,
    lane: Lane,
    roles: ContractRoles,
    pinned_skills: frozenset[str],
    profile: HarnessProfile,
    persona_texts: Mapping[str, str],
) -> FleetPlan:
    """Check the catalogue against the lane and the pin, and plan every agent. Refuses by name."""
    for role in catalogue.roles:
        if role not in roles.names:
            raise FleetRefusedError(
                FleetRefusalType.UNKNOWN_ROLE, f"{role} is in the catalogue, not in the contract"
            )
    for role in lane.roles():
        if role not in catalogue.roles:
            raise FleetRefusedError(
                FleetRefusalType.NO_BASELINE_FOR_ROLE,
                f"the lane needs {role} and the catalogue has no entry for it",
            )
    allowed = pinned_skills & frozenset(profile.requirements_skills)
    shared = _shared_persona(catalogue, persona_texts)
    agents: list[PlannedAgent] = []
    cards: dict[str, RoleCard] = {}
    for role, entry in catalogue.roles.items():
        assigned: set[str] = set()
        cards[role] = _checked_card(role, entry, lane)
        for stance, setup in entry.stances.items():
            for skill in setup.skills_from_role:
                if skill not in lane.skills_of(role):
                    raise FleetRefusedError(
                        FleetRefusalType.SKILL_NOT_OF_ROLE,
                        f"{skill} is not a skill of {role} on the lane",
                    )
                if skill not in allowed:
                    raise FleetRefusedError(
                        FleetRefusalType.SKILL_NOT_PINNED,
                        f"{skill} is not in both the pin's skills and the profile's requirements",
                    )
            assigned.update(setup.skills_from_role)
            agents.append(
                _with_shared(
                    _planned(
                        programme,
                        company_id,
                        role,
                        entry,
                        stance,
                        cards[role],
                        persona_texts,
                        roles,
                    ),
                    shared,
                )
            )
        for skill in sorted(lane.skills_of(role) - assigned):
            raise FleetRefusedError(
                FleetRefusalType.ROLE_SKILL_UNASSIGNED,
                f"{skill} is a skill of {role} on the lane and no stance holds it",
            )
    if catalogue.coordinator is not None:
        # The delivery coordinator: planned like a role agent with no skill, so it is hired,
        # given its persona (with the shared one) and found by the roster like any other.
        spec = catalogue.coordinator
        entry = CatalogueRole(
            paperclip_role=spec.paperclip_role,
            runtime=spec.runtime,
            model=spec.model,
            adapter_config=spec.adapter_config,
            stances={
                PersonaStanceType.COORDINATOR: CatalogueStance(
                    persona=spec.persona, skills_from_role=()
                )
            },
            card=spec.card,
        )
        cards[COORDINATOR_AGENT_ROLE] = _checked_card(COORDINATOR_AGENT_ROLE, entry, lane)
        agents.append(
            _with_shared(
                _planned(
                    programme, company_id, COORDINATOR_AGENT_ROLE, entry,
                    PersonaStanceType.COORDINATOR, cards[COORDINATOR_AGENT_ROLE],
                    persona_texts, roles,
                ),
                shared,
            )
        )  # fmt: skip
    return FleetPlan(
        catalogue_version=catalogue.version,
        catalogue_digest=catalogue_text_digest,
        agents=tuple(agents),
        cards=cards,
        coordinator_name=f"{programme} {RELAY_NAME}",
        coordinator_setup_id=setup_id(company_id, programme, COORDINATOR_ROLE),
    )


def _shared_persona(
    catalogue: Catalogue, persona_texts: Mapping[str, str]
) -> tuple[str, str] | None:
    """(version, text) of the catalogue's shared persona, or None when it names none."""
    if catalogue.shared_persona is None:
        return None
    text = persona_texts.get(catalogue.shared_persona)
    if text is None:
        raise FleetRefusedError(
            FleetRefusalType.NO_BASELINE_FOR_ROLE,
            f"the shared persona {catalogue.shared_persona} is not there",
        )
    match = re.search(r"^version:\s*(\S+)\s*$", text, re.MULTILINE)
    if match is None or not text.startswith("---"):
        raise FleetRefusedError(
            FleetRefusalType.NO_BASELINE_FOR_ROLE,
            f"the shared persona {catalogue.shared_persona} has no version in its frontmatter",
        )
    return match.group(1), text


def _with_shared(agent: PlannedAgent, shared: tuple[str, str] | None) -> PlannedAgent:
    """The agent's persona with the shared persona appended: one text, one hash, and a version
    naming both, so a run is traceable to the exact words it was given."""
    if shared is None:
        return agent
    version, text = shared
    combined = f"{agent.persona_text.rstrip()}\n\n{text}"
    return agent.model_copy(
        update={
            "persona_text": combined,
            "persona_hash": content_hash(combined),
            "persona_version": f"{agent.persona_version}+shared.{version}",
        }
    )


def _checked_card(role: str, entry: CatalogueRole, lane: Lane) -> RoleCard:
    card = role_card(role, entry, lane)
    wanted = lane.gate_classes_of(role)
    if frozenset(gate.value for gate in card.gates_held) != wanted:
        raise FleetRefusedError(
            FleetRefusalType.CARD_NOT_OF_ROLE,
            f"the card of {role} holds {sorted(g.value for g in card.gates_held)}, "
            f"the lane has it decide {sorted(wanted)}",
        )
    return card


def _planned(
    programme: str,
    company_id: str,
    role: str,
    entry: CatalogueRole,
    stance: PersonaStanceType,
    card: RoleCard,
    persona_texts: Mapping[str, str],
    roles: ContractRoles,
) -> PlannedAgent:
    setup = entry.stances[stance]
    text = persona_texts.get(setup.persona)
    if text is None:
        raise FleetRefusedError(
            FleetRefusalType.NO_BASELINE_FOR_ROLE,
            f"{role} {stance.value} has no persona file {setup.persona}",
        )
    try:
        persona = parse_persona(setup.persona.rsplit("/", 1)[-1], text, roles)
    except PersonaRefusedError as error:
        raise FleetRefusedError(FleetRefusalType.NO_BASELINE_FOR_ROLE, str(error)) from error
    if persona.role != role or persona.stance is not stance:
        raise FleetRefusedError(
            FleetRefusalType.NO_BASELINE_FOR_ROLE,
            f"{setup.persona} is for {persona.key}, not {role}.{stance.value}",
        )
    return PlannedAgent(
        role=role,
        stance=stance,
        name=f"{programme} {role} {stance.value}",
        setup_id=setup_id(company_id, programme, role, stance.value),
        paperclip_role=entry.paperclip_role,
        runtime=entry.runtime,
        model=entry.model,
        adapter_config=entry.adapter_config,
        persona_file=setup.persona,
        persona_version=persona.version,
        persona_text=persona.content,
        persona_hash=persona.content_hash,
        skills=setup.skills_from_role,
        budget_monthly_cents=entry.card.budget_monthly_cents,
        rung=entry.card.rung,
        card_digest=card.digest(),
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
