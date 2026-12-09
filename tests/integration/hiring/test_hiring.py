"""Hiring the configured company's agents from the pin's manifest, on 3190 (HIR-01): one agent per
persona with its model, the pin's skills, rights by skill and its override layer; recorded with
the manifest hash; a second hire changes nothing; a missing persona's agent is created."""

import uuid

import pytest

from src.business_services.hiring.hiring_manifest_service import HiringManifestService
from src.business_services.hiring.hiring_service import HiringService
from src.business_services.hiring.programme_hire_service import ProgrammeHireService
from src.business_services.ledger.ledger_service import LedgerService
from src.configs.paperclip_settings import PINNED_PAPERCLIP_COMMIT
from src.configs.programme_settings import ProgrammeSettings
from src.engine.hiring.persona_rules import ENTRY_FILE, content_hash, instructions_for
from src.infra_services.paperclip_service import PaperclipService
from src.models.ledger_models import LedgerEntryType
from src.models.workflow_models import ProgrammeInput
from tests._helpers.live_container import live_container


@pytest.mark.req("HIR-01")
async def test_the_programme_is_hired_from_the_manifest() -> None:
    async with live_container() as container:
        settings = ProgrammeSettings.get_instance()
        programme = ProgrammeInput(
            programme=settings.name, pin=settings.pin, paperclip_build=PINNED_PAPERCLIP_COMMIT
        )
        paperclip = container.get(PaperclipService)
        loaded = container.get(HiringManifestService).load()
        hire = container.get(ProgrammeHireService)

        report = await hire.hire_agents(programme)
        assert report.manifest_hash == loaded.manifest_hash
        assert {a.persona for a in report.agents} == set(loaded.manifest.personas)
        by_persona = {a.persona: a for a in report.agents}
        for persona, spec in loaded.manifest.personas.items():
            agent = await paperclip.agent(by_persona[persona].agent_id)
            assert agent.name == f"{settings.name} {persona}"
            assert agent.adapter_config["model"] == spec.model
            superior = spec.reports_to
            assert agent.reports_to == (None if superior is None else by_persona[superior].agent_id)
            assert not agent.permissions.can_assign_tasks, "askers ask through ask (G3-07)"
            interactions = await paperclip.interaction_permissions(agent.id)
            assert not interactions.effective.can_assign_tasks_to_agents
            skills = (await paperclip.agent_skills(agent.id)).desired_skills
            assert sorted(k.rsplit("/", 1)[1] for k in skills) == sorted(spec.skills)
            held = await paperclip.instructions_file(agent.id, ENTRY_FILE)
            assert held.content_hash == content_hash(instructions_for(loaded, persona))

        hired = [
            e
            for e in await container.get(LedgerService).programme_entries(settings.name)
            if e.entry_type is LedgerEntryType.AGENT_HIRED
            and e.version_stamp.hiring_manifest_hash == loaded.manifest_hash
        ]
        assert {str(e.payload["persona"]) for e in hired} == set(loaded.manifest.personas)

        again = await hire.hire_agents(programme)
        assert all(not a.created and not a.changed for a in again.agents)


@pytest.mark.req("HIR-01")
async def test_a_missing_persona_is_created() -> None:
    async with live_container() as container:
        paperclip = container.get(PaperclipService)
        loaded = container.get(HiringManifestService).load()
        probe = f"g3-probe-{uuid.uuid4().hex[:8]}"
        hired = await container.get(HiringService).hire_persona(
            loaded, probe, "quality-engineer", None
        )
        try:
            assert hired.created
            agent = await paperclip.agent(hired.agent_id)
            assert agent.name == f"{probe} quality-engineer"
            assert agent.adapter_config["model"] == "claude-haiku-5-5"
            assert agent.permissions.can_assign_tasks is False
            held = await paperclip.instructions_file(agent.id, ENTRY_FILE)
            assert held.content_hash == content_hash(instructions_for(loaded, "quality-engineer"))
        finally:
            await paperclip.terminate_agent(hired.agent_id)
