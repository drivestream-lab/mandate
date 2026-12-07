"""Registering the sandbox programme enrols the ten hired personas in a real Paperclip company:
exact persona text, the catalogue's pinned skills only, each member reporting to its persona's
superior, least rights read back, the hires recorded, then switched on. A second registration
changes nothing."""

import json
from pathlib import Path

import pytest
import yaml

from src.business_services.programmes.programme_readiness_service import ProgrammeReadinessService
from src.engine.personas.persona_rules import parse_persona
from src.infra_services.github_repository_access_service import GitHubRepositoryAccessService
from src.infra_services.paperclip_company_client import company_client
from src.infra_services.postgres_service import PostgresService
from src.models.fleet_models import Catalogue, OnboardingStateType, RegisterProgrammeRequest
from tests.contract.paperclip.paperclip_stack import MandateIdentity
from src.models.ledger_models import StoredLedgerEntry
from src.models.role_models import RoleAssignment
from tests.journeys.enrol_a_fleet.support import (
    META_REPO,
    enrolment_service,
    fleet_settings,
)
from tests.journeys.hire_a_role.support import role_service
from tests.journeys.sign_a_gate.support import Services

pytestmark = pytest.mark.req("REQ-05")
_ROOT = Path(__file__).resolve().parents[3]
_PERSONAS = _ROOT / "personas"


def _shared_persona() -> str:
    """The team practice every agent is given after its own persona, as the catalogue names it."""
    return (_ROOT / _catalogue().team_practice).read_text(encoding="utf-8")


def _catalogue() -> Catalogue:
    return Catalogue.model_validate(
        yaml.safe_load((_ROOT / "fleet" / "catalogue.yaml").read_text(encoding="utf-8"))
    )


_HOLDER = "harness-user"


async def test_a_registered_programme_gets_its_fleet_checked_and_switched_on(
    mandate_identity: MandateIdentity,
    provisioner_key_file: Path,
    postgres: PostgresService,
    repository_access: GitHubRepositoryAccessService,
    tmp_path: Path,
) -> None:
    settings = fleet_settings(
        mandate_identity,
        provisioner_key_file,
        tmp_path / "coordinators",
    )
    service, paperclip, services = await enrolment_service(settings, postgres, repository_access)
    request = RegisterProgrammeRequest(
        meta_repo=META_REPO, paperclip_company_id=mandate_identity.company_id
    )
    try:
        record, runs = await service.register(request, _HOLDER)
        assert runs and record.state is OnboardingStateType.REGISTERING
        done = await service.run(record.onboarding_id)
        assert done.state is OnboardingStateType.READY, (done.reason, done.detail)
        hires = _hires()
        assert set(done.agent_ids) == {"delivery-coordinator", *hires}
        assert len(hires) == 10

        # Personas are the reviewed files, byte for byte; skills are the catalogue's, nothing
        # else; every member but the coordinator holds the least rights.
        for key, (persona_id, skills) in hires.items():
            agent_id = done.agent_ids[key]
            live = await paperclip.instructions(agent_id, "AGENTS.md")
            assert live is not None
            persona = (_PERSONAS / "library" / f"{persona_id}.md").read_text(encoding="utf-8")
            assert live.content == f"{persona.rstrip()}\n\n{_shared_persona()}"
            held = await paperclip.agent_skills(agent_id)
            assert {e.key.rsplit("/", 1)[-1] for e in held.entries if e.desired} == skills
            agent = await paperclip.agent(agent_id)
            assert agent is not None
            assert agent.status != "paused", "the fleet is switched on"
            assigns = key == "delivery-coordinator.coordinator"
            assert (
                agent.permissions.can_create_agents,
                agent.permissions.can_create_skills,
                agent.permissions.can_assign_tasks,
            ) == (False, False, assigns)
            granted = {g.permission_key for g in agent.access.grants}
            assert not granted & {
                "agents:configure",
                "skills:create",
                "agents:suggest-changes",
                "skills:suggest-changes",
            }
            assert ("tasks:assign" in granted) is assigns
            flags = (await paperclip.interactions(agent_id)).effective
            assert (flags.can_assign_tasks_to_agents, flags.can_configure_other_agents) == (
                assigns,
                False,
            )

        # The org follows the personas: each member reports to the persona it names.
        by_persona = {persona_id: done.agent_ids[key] for key, (persona_id, _) in hires.items()}
        for key, (persona_id, _) in hires.items():
            above = _reports_to(persona_id)
            member = await paperclip.agent(done.agent_ids[key])
            assert member is not None
            assert member.reports_to == by_persona.get(above), (persona_id, above)

        # The Delivery Coordinator assigns and nothing else; its key is stored and nowhere else.
        coordinator = await paperclip.agent(done.agent_ids["delivery-coordinator"])
        assert coordinator is not None
        assert coordinator.permissions.can_assign_tasks
        assert {g.permission_key for g in coordinator.access.grants} >= {"tasks:assign"}
        coordinator_flags = (await paperclip.interactions(coordinator.id)).effective
        assert (
            coordinator_flags.can_assign_tasks_to_agents,
            coordinator_flags.can_configure_other_agents,
        ) == (True, False)
        policy, _ = await paperclip.skill_policy(mandate_identity.company_id)
        assert policy.default_effect == "deny"
        programme = await service.programme(done.programme)
        assert programme is not None and programme.coordinator_key_file is not None
        key_file = Path(programme.coordinator_key_file)
        assert key_file.stat().st_mode & 0o777 == 0o600
        key = key_file.read_text(encoding="utf-8").strip()
        entries = [json.dumps(e.payload) for e in await _entries(services)]
        assert not any(key in text for text in entries)
        coordinator_client = company_client(settings, programme)
        await coordinator_client.initialize()
        try:
            assert (await coordinator_client.get_own_agent()).id == coordinator.id
            limits = await ProgrammeReadinessService(
                coordinator_client, repository_access
            ).mandate_agent_limits()
            assert limits == []
        finally:
            await coordinator_client.close()

        # The ledger: the states, one hire per agent, and fleet_enrolled last.
        types = await services.entry_types()
        assert types.count("fleet_enrolled") == 1
        assert types.count("fleet_state") == 3
        assert types.index("fleet_enrolled") > max(
            i for i, t in enumerate(types) if t == "decision"
        )
        assigned = await _assignments(services, {_HOLDER})
        assert sorted(a.role for a in assigned) == sorted(
            _frontmatter(persona_id)["role"] for persona_id, _ in hires.values()
        )

        # A second registration with no drift reconciles and changes nothing: no repair is
        # recorded, no new hire, no second fleet_enrolled, and the agents are the same agents.
        before = await services.entry_types()
        again, runs_again = await service.register(request, _HOLDER)
        assert again.onboarding_id == record.onboarding_id and runs_again
        assert (await service.run(again.onboarding_id)).state is OnboardingStateType.READY
        after = await services.entry_types()
        assert after.count("fleet_repaired") == 0
        assert after.count("fleet_enrolled") == before.count("fleet_enrolled") == 1
        assert after.count("decision") == before.count("decision")
        again_state = await service.state(done.programme)
        assert again_state is not None and again_state.agent_ids == done.agent_ids
    finally:
        await paperclip.close()


def _frontmatter(persona_id: str) -> dict[str, str]:
    text = (_PERSONAS / "library" / f"{persona_id}.md").read_text(encoding="utf-8")
    persona = parse_persona(f"{persona_id}.md", text)
    return {
        "role": persona.role,
        "stance": persona.stance.value,
        "reports_to": persona.reports_to,
    }


def _reports_to(persona_id: str) -> str:
    return _frontmatter(persona_id)["reports_to"]


def _hires() -> dict[str, tuple[str, set[str]]]:
    """The agent key of each hire of the catalogue (its persona's role and stance), with the
    persona and the skills the catalogue gives it."""
    found: dict[str, tuple[str, set[str]]] = {}
    for persona_id, setup in _catalogue().hires.items():
        info = _frontmatter(persona_id)
        found[f"{info['role']}.{info['stance']}"] = (persona_id, set(setup.skills))
    return found


async def _entries(services: Services) -> list[StoredLedgerEntry]:
    async with services.postgres.get_session() as session:
        return await services.repository.read_all(session)


async def _assignments(services: Services, holders: set[str]) -> tuple[RoleAssignment, ...]:
    return await role_service(services).assignments(frozenset(holders))
