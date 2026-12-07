"""When the last write fails after the agents were resumed, nothing is left on: every agent is
paused again, the enrolment is failed, and the error still reaches the caller."""

import asyncio
from pathlib import Path

import pytest

from src.business_services.ledger.ledger_append_service import LedgerAppendService
from src.database.postgres.repository.ledger.ledger_repository import LedgerRepository
from src.infra_services.github_repository_access_service import GitHubRepositoryAccessService
from src.infra_services.paperclip_provisioning_service import PaperclipProvisioningService
from src.infra_services.postgres_service import PostgresService
from src.models.fleet_models import (
    FleetEnrolledRecord,
    OnboardingStateType,
    RegisterProgrammeRequest,
)
from src.models.kernel_models import VersionStamp
from src.models.ledger_models import StoredLedgerEntry
from tests.contract.paperclip.paperclip_stack import MandateIdentity
from tests.journeys.enrol_a_fleet.support import (
    META_REPO,
    ProvisionerDesk,
    enrolment_service,
    fleet_settings,
)

pytestmark = pytest.mark.req("REQ-05")


class _LedgerThatCannotRecordTheEnrolment(LedgerAppendService):
    """The real ledger, except that the last write of an enrolment fails (its own fault, not a
    Paperclip or GitHub stand-in)."""

    async def append_fleet_enrolled(
        self, record: FleetEnrolledRecord, stamp: VersionStamp
    ) -> StoredLedgerEntry:
        raise RuntimeError("the ledger cannot take the entry")


async def _paused(paperclip: PaperclipProvisioningService, agent_id: str) -> bool:
    for _ in range(90):
        agent = await paperclip.agent(agent_id)
        if agent is not None and agent.status == "paused" and "manual" in agent.lifecycle_holds:
            return True
        await asyncio.sleep(1)
    return False


async def test_a_ledger_that_fails_after_resume_leaves_every_agent_paused(
    mandate_identity: MandateIdentity,
    provisioner_desk: ProvisionerDesk,
    postgres: PostgresService,
    repository_access: GitHubRepositoryAccessService,
    tmp_path: Path,
) -> None:
    company = provisioner_desk.new_company("Mandate late failure", "MLF")
    key_file = provisioner_desk.provision(company)
    settings = fleet_settings(mandate_identity, key_file, tmp_path / "coordinators")
    failing = _LedgerThatCannotRecordTheEnrolment(postgres, LedgerRepository())
    service, paperclip, services = await enrolment_service(
        settings, postgres, repository_access, failing
    )
    try:
        record, _ = await service.register(
            RegisterProgrammeRequest(meta_repo=META_REPO, paperclip_company_id=company), "harness"
        )
        with pytest.raises(RuntimeError, match="cannot take the entry"):
            await service.run(record.onboarding_id)
        failed = await service.state(record.programme)
        assert failed is not None
        assert (failed.state, failed.reason) == (OnboardingStateType.FAILED, "unexpected-error")
        assert len(failed.agent_ids) == 5  # the relay, the coordinator and three role agents
        for agent_id in failed.agent_ids.values():
            assert await _paused(paperclip, agent_id), f"{agent_id} was left on"
        assert "fleet_enrolled" not in await services.entry_types()
    finally:
        await paperclip.close()
