"""A failure between create and pause leaves no agent on, and a run that was taken over stops
at its next step. Paperclip, GitHub and Postgres are real; one call of the real provisioning
client is made to fail, or to hand the enrolment to another run, to produce the condition."""

from pathlib import Path
from uuid import UUID, uuid4

import pytest

from src.database.postgres.repository.fleet.fleet_repository import FleetRepository
from src.engine.fleet.plan_rules import setup_id
from src.infra_services.github_repository_access_service import GitHubRepositoryAccessService
from src.infra_services.paperclip_provisioning_service import (
    PaperclipProvisioningService,
    ProvisioningError,
)
from src.infra_services.postgres_service import PostgresService
from src.models.fleet_models import OnboardingStateType, RegisterProgrammeRequest
from src.models.provisioning_models import CreatedAgent, CreateAgentRequest
from tests.contract.paperclip.paperclip_stack import MandateIdentity
from tests.journeys.enrol_a_fleet.support import (
    META_REPO,
    ProvisionerDesk,
    enrolment_service,
    fleet_settings,
)

pytestmark = pytest.mark.req("REQ-05")
_PROGRAMME = "mandate-sandbox"


class _SetupThatFails(PaperclipProvisioningService):
    async def finish_setup(self, company_id: str, request: CreateAgentRequest) -> None:
        raise ProvisioningError(500, "/agent-hires", "the setup could not be finished")


class _EnrolmentTakenOver(PaperclipProvisioningService):
    """Right after an agent is created, another run takes the enrolment over."""

    takeover: tuple[PostgresService, UUID] | None = None

    async def create_agent(self, company_id: str, request: CreateAgentRequest) -> CreatedAgent:
        created = await super().create_agent(company_id, request)
        if self.takeover is not None:
            postgres, onboarding_id = self.takeover
            async with postgres.transaction() as session:
                await FleetRepository().claim(session, onboarding_id, uuid4(), {})
            self.takeover = None
        return created


async def test_a_failure_between_create_and_pause_still_pauses_the_agent(
    mandate_identity: MandateIdentity,
    provisioner_desk: ProvisionerDesk,
    postgres: PostgresService,
    repository_access: GitHubRepositoryAccessService,
    tmp_path: Path,
) -> None:
    company = provisioner_desk.new_company("Mandate broken setup", "MBS")
    settings = fleet_settings(mandate_identity, provisioner_desk.provision(company), tmp_path / "c")
    service, paperclip, _ = await enrolment_service(
        settings, postgres, repository_access, provisioning=_SetupThatFails(settings)
    )
    try:
        record, _ = await service.register(
            RegisterProgrammeRequest(meta_repo=META_REPO, paperclip_company_id=company), "harness"
        )
        done = await service.run(record.onboarding_id)
        assert done.state is OnboardingStateType.FAILED
        assert done.reason == "paperclip-or-github-error"
        assert done.detail is not None and "paused 1" in done.detail
        agent_id = str(setup_id(company, _PROGRAMME, "delivery-coordinator"))
        coordinator = await paperclip.agent(agent_id)
        assert coordinator is not None, "the agent was created before the failure"
        assert coordinator.status == "paused"
        assert "manual" in coordinator.lifecycle_holds
    finally:
        await paperclip.close()


async def test_a_run_that_was_taken_over_stops_at_its_next_step(
    mandate_identity: MandateIdentity,
    provisioner_desk: ProvisionerDesk,
    postgres: PostgresService,
    repository_access: GitHubRepositoryAccessService,
    tmp_path: Path,
) -> None:
    company = provisioner_desk.new_company("Mandate taken over", "MTO")
    settings = fleet_settings(mandate_identity, provisioner_desk.provision(company), tmp_path / "c")
    old = _EnrolmentTakenOver(settings)
    service, paperclip, services = await enrolment_service(
        settings, postgres, repository_access, provisioning=old
    )
    try:
        record, _ = await service.register(
            RegisterProgrammeRequest(meta_repo=META_REPO, paperclip_company_id=company), "harness"
        )
        old.takeover = (postgres, record.onboarding_id)
        stopped = await service.run(record.onboarding_id)
        # The old run recorded nothing: the enrolment is still the other run's, provisioning.
        assert stopped.state is OnboardingStateType.PROVISIONING
        assert stopped.reason is None
        assert "fleet_enrolled" not in await services.entry_types()
        # It did not go on to the next agent.
        builder = setup_id(company, _PROGRAMME, "product-manager", "builder")
        assert await paperclip.agent(str(builder)) is None
    finally:
        await paperclip.close()
