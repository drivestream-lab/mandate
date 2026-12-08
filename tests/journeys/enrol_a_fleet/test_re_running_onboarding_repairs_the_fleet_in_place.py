"""Journeys: registering a ready programme again reconciles its fleet. Every agent that drifted
(name, runtime, model, persona, skills, flags, and the coordinator's runtime and connection) is put
back to the catalogue in place, with the same agent id, and the ledger says what drifted; a re-run
with no drift writes nothing. With no company-shared Claude account the run stops at
waiting_for_human with the agents paused.

The test stack cannot create a shared Claude account (Paperclip validates a key with the provider
and a subscription needs a sign-in), so the binding of agents to that account is proved by the pure
rules' unit tests and live at W2-22 on the probe."""

from pathlib import Path

import pytest

from src.infra_services.github_repository_access_service import GitHubRepositoryAccessService
from src.infra_services.postgres_service import PostgresService
from src.models.fleet_models import (
    FleetRepairedRecord,
    OnboardingStateType,
    RegisterProgrammeRequest,
)
from src.models.ledger_models import LedgerEntryType
from src.models.provisioning_models import (
    AgentFlagsRequest,
    InstructionsWrite,
    UpdateAgentRequest,
)
from tests.contract.paperclip.paperclip_stack import MandateIdentity
from tests.journeys.enrol_a_fleet.support import (
    ProvisionerDesk,
    META_REPO,
    catalogue_variant,
    catalogue_version_line,
    enrolment_service,
    fleet_settings,
)
from tests.journeys.sign_a_gate.support import Services

pytestmark = pytest.mark.req("REQ-05")
_HOLDER = "harness-user"


def _another_model() -> str:
    """A model the product reviewer's persona does not name (Opus), and the cheapest, so the
    drift is real and the agent is never moved to a costlier one."""
    return "claude-haiku-5-5"


async def _repairs(services: Services) -> list[FleetRepairedRecord]:
    async with services.postgres.get_session() as session:
        entries = await services.repository.read_all(session)
    return [
        FleetRepairedRecord.model_validate(e.payload)
        for e in entries
        if e.entry_type == LedgerEntryType.FLEET_REPAIRED
    ]


async def test_a_second_registration_puts_every_drifted_agent_back_in_place(
    mandate_identity: MandateIdentity,
    provisioner_desk: ProvisionerDesk,
    postgres: PostgresService,
    repository_access: GitHubRepositoryAccessService,
    tmp_path: Path,
) -> None:
    company = provisioner_desk.new_company("Mandate repairs", "MRP")
    settings = fleet_settings(
        mandate_identity, provisioner_desk.provision(company), tmp_path / "coordinators"
    )
    service, paperclip, services = await enrolment_service(settings, postgres, repository_access)
    request = RegisterProgrammeRequest(meta_repo=META_REPO, paperclip_company_id=company)
    try:
        record, _ = await service.register(request, _HOLDER)
        done = await service.run(record.onboarding_id)
        assert done.state is OnboardingStateType.READY, (done.reason, done.detail)
        ids = dict(done.agent_ids)
        builder, challenger, decider, coordinator = (
            ids["product-manager.builder"],
            ids["product-manager.judge"],
            ids["intent-decider.decider"],
            ids["delivery-coordinator"],
        )
        before = {k: await paperclip.agent(v) for k, v in ids.items()}
        names = {k: d.name for k, d in before.items() if d is not None}
        assert await _repairs(services) == []  # a new fleet reports no repair

        # Drift the way a person at the board would: a suffixed name, a different runtime, a
        # different model, a different persona, no skills, loosened flags, and a coordinator whose
        # command was changed.
        await paperclip.update_agent(
            builder, UpdateAgentRequest(name=f"{names['product-manager.builder']} 2")
        )
        await paperclip.update_agent(
            challenger, UpdateAgentRequest(adapter_config={"model": _another_model()})
        )
        persona = await paperclip.instructions(decider, "AGENTS.md")
        assert persona is not None
        await paperclip.write_instructions(
            decider,
            InstructionsWrite(
                path="AGENTS.md", content="drifted\n", base_revision_id=persona.revision_id
            ),
        )
        await paperclip.sync_skills(builder, ())
        await paperclip.set_flags(
            challenger,
            AgentFlagsRequest(
                can_create_agents=True, can_create_skills=False, can_assign_tasks=False
            ),
        )
        await paperclip.update_agent(
            coordinator, UpdateAgentRequest(adapter_config={"command": "false"})
        )
        # The coordinator persona reports to the board; someone hangs it under the relay (any member
        # of the tree would be a cycle, which Paperclip refuses).
        org_head = ids["delivery-coordinator.coordinator"]
        head_before = before["delivery-coordinator.coordinator"]
        assert head_before is not None and head_before.reports_to is None
        await paperclip.update_agent(org_head, UpdateAgentRequest(reports_to=coordinator))
        moved = await paperclip.agent(org_head)
        assert moved is not None and moved.reports_to == coordinator

        # Registering again repairs all of it, in place: the same agents, the same ids.
        again, runs = await service.register(request, _HOLDER)
        assert runs and again.onboarding_id == record.onboarding_id
        repaired = await service.run(again.onboarding_id)
        assert repaired.state is OnboardingStateType.READY, (repaired.reason, repaired.detail)
        assert dict(repaired.agent_ids) == ids
        head_after = await paperclip.agent(org_head)
        assert head_after is not None and head_after.reports_to is None

        after = {k: await paperclip.agent(v) for k, v in ids.items()}
        assert all(d is not None and d.id == ids[k] for k, d in after.items())
        assert {k: d.name for k, d in after.items() if d is not None} == names
        for key in (
            "product-manager.builder",
            "product-manager.judge",
            "intent-decider.decider",
        ):
            live = after[key]
            assert live is not None and live.status != "paused"
        challenger_now = after["product-manager.judge"]
        assert challenger_now is not None
        challenger_before = before["product-manager.judge"]
        assert challenger_before is not None
        assert challenger_now.adapter_config.get("model") == challenger_before.adapter_config.get(
            "model"
        )
        assert challenger_now.permissions.can_create_agents is False
        coordinator_now = after["delivery-coordinator"]
        assert coordinator_now is not None
        assert coordinator_now.adapter_type == "process"
        assert coordinator_now.adapter_config.get("command") == "true"
        assert "aiConnection" not in coordinator_now.runtime_config
        live_persona = await paperclip.instructions(decider, "AGENTS.md")
        assert live_persona is not None and live_persona.content != "drifted\n"
        held = await paperclip.agent_skills(builder)
        assert {e.key.rsplit("/", 1)[-1] for e in held.entries if e.desired} == {
            "write-outline",
            "write-prd",
        }

        # The ledger names what drifted, per agent, and never an id of an account or a credential.
        recorded = {r.agent_id: {i.field for i in r.drifted} for r in await _repairs(services)}
        assert recorded[builder] >= {"name", "skills"}
        assert recorded[challenger] >= {"model", "rights"}
        assert recorded[decider] == {"persona"}
        assert recorded[coordinator] == {"adapter-config.command"}
        assert len(await _repairs(services)) == 4

        # A third registration with nothing drifted records nothing and changes no agent.
        quiet, _ = await service.register(request, _HOLDER)
        assert (await service.run(quiet.onboarding_id)).state is OnboardingStateType.READY
        assert len(await _repairs(services)) == 4
        for key, agent_id in ids.items():
            agent = await paperclip.agent(agent_id)
            assert agent is not None and agent.id == agent_id
    finally:
        await paperclip.close()


async def test_with_no_shared_claude_account_the_run_waits_for_a_person_and_the_agents_stay_paused(
    mandate_identity: MandateIdentity,
    provisioner_desk: ProvisionerDesk,
    postgres: PostgresService,
    repository_access: GitHubRepositoryAccessService,
    tmp_path: Path,
) -> None:
    line = catalogue_version_line()
    variant = catalogue_variant(tmp_path, "waits", line, f"{line}-waits")
    company = provisioner_desk.new_company("Mandate waits", "MWS")
    settings = fleet_settings(
        mandate_identity,
        provisioner_desk.provision(company),
        tmp_path / "coordinators",
        catalogue_file=variant,
    ).model_copy(update={"require_shared_claude_account": True})
    service, paperclip, _ = await enrolment_service(settings, postgres, repository_access)
    request = RegisterProgrammeRequest(meta_repo=META_REPO, paperclip_company_id=company)
    try:
        record, _ = await service.register(request, _HOLDER)
        waiting = await service.run(record.onboarding_id)
        assert waiting.state is OnboardingStateType.WAITING_FOR_HUMAN
        assert waiting.reason == "create-company-shared-claude-account", (
            waiting.reason,
            waiting.detail,
        )
        for key in (
            "product-manager.builder",
            "product-manager.judge",
            "intent-decider.decider",
        ):
            agent = await paperclip.agent(waiting.agent_ids[key])
            assert agent is not None
            assert agent.status == "paused"
    finally:
        await paperclip.close()
