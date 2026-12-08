"""An enrolment stops at the first check that fails and leaves every agent paused: a refusal has
its name, and a runtime test that does not pass waits for a person."""

from pathlib import Path

import pytest

from src.database.postgres.repository.fleet.fleet_repository import FleetRepository
from src.infra_services.github_repository_access_service import GitHubRepositoryAccessService
from src.infra_services.postgres_service import PostgresService
from src.models.fleet_models import (
    OnboardingRecord,
    OnboardingStateType,
    ProgrammeRecord,
    RegisterProgrammeRequest,
)
from tests.contract.paperclip.paperclip_stack import MandateIdentity
from tests.journeys.enrol_a_fleet.support import (
    META_REPO,
    ProvisionerDesk,
    catalogue_variant,
    enrolment_service,
    fleet_settings,
)

pytestmark = pytest.mark.req("REQ-05")
_HOLDER = "harness-user"

_CASES = [
    ("no-baseline-for-role", "  architect:\n", "  astronaut:\n"),
    (
        "persona-refused",
        "  tech-lead:\n    paperclip_role: engineer\n    budget_monthly_cents: 2000\n  engineer:\n",
        "  engineer:\n",
    ),
    ("skill-not-of-role", "skills: [write-tests]", "skills: [write-tests, write-prd]"),
    ("role-skill-unassigned", "skills: [run-readiness]", "skills: []"),
]


@pytest.mark.parametrize(("refusal", "old", "new"), _CASES)
async def test_a_catalogue_the_lane_does_not_accept_is_refused_by_name_and_creates_nothing(
    refusal: str,
    old: str,
    new: str,
    mandate_identity: MandateIdentity,
    provisioner_key_file: Path,
    postgres: PostgresService,
    repository_access: GitHubRepositoryAccessService,
    tmp_path: Path,
) -> None:
    catalogue = catalogue_variant(tmp_path, "variant", old, new)
    settings = fleet_settings(
        mandate_identity, provisioner_key_file, tmp_path / "coordinators", catalogue
    )
    service, paperclip, services = await enrolment_service(settings, postgres, repository_access)
    try:
        record, _ = await service.register(
            RegisterProgrammeRequest(
                meta_repo=META_REPO, paperclip_company_id=mandate_identity.company_id
            ),
            _HOLDER,
        )
        done = await service.run(record.onboarding_id)
        assert done.state is OnboardingStateType.FAILED
        assert done.reason == refusal, (done.reason, done.detail)
        types = await services.entry_types()
        assert "fleet_enrolled" not in types and "decision" not in types
        assert done.agent_ids == {}
    finally:
        await paperclip.close()


async def test_a_pin_that_does_not_name_the_submodule_is_a_mismatch(
    mandate_identity: MandateIdentity,
    provisioner_key_file: Path,
    meta_commit_pinning_a_missing_tag: str,
    postgres: PostgresService,
    repository_access: GitHubRepositoryAccessService,
    tmp_path: Path,
) -> None:
    settings = fleet_settings(mandate_identity, provisioner_key_file, tmp_path / "coordinators")
    service, paperclip, _ = await enrolment_service(settings, postgres, repository_access)
    repository = FleetRepository()
    try:
        async with postgres.transaction() as session:
            await repository.save_programme(
                session,
                ProgrammeRecord(
                    programme="mandate-sandbox",
                    company_id=mandate_identity.company_id,
                    meta_repo=META_REPO,
                ),
            )
            from datetime import UTC, datetime
            from uuid import uuid4

            record = OnboardingRecord(
                onboarding_id=uuid4(),
                programme="mandate-sandbox",
                company_id=mandate_identity.company_id,
                meta_repo=META_REPO,
                input_digest="d" * 64,
                meta_commit=meta_commit_pinning_a_missing_tag,
                registered_by=_HOLDER,
                state=OnboardingStateType.REGISTERING,
                updated_at=datetime.now(UTC),
            )
            await repository.add_onboarding(session, record)
        done = await service.run(record.onboarding_id)
        assert (done.state, done.reason) == (OnboardingStateType.FAILED, "pin-mismatch")
    finally:
        await paperclip.close()


async def test_a_provisioner_holding_a_grant_nobody_named_is_refused(
    mandate_identity: MandateIdentity,
    provisioner_desk: ProvisionerDesk,
    provisioner_key_file: Path,
    postgres: PostgresService,
    repository_access: GitHubRepositoryAccessService,
    tmp_path: Path,
) -> None:
    provisioner_desk.grant_provisioner(mandate_identity.company_id, "users:invite")
    settings = fleet_settings(
        mandate_identity, provisioner_key_file, tmp_path / "coordinators", extra_grants=()
    )
    service, paperclip, _ = await enrolment_service(settings, postgres, repository_access)
    try:
        record, _ = await service.register(
            RegisterProgrammeRequest(
                meta_repo=META_REPO, paperclip_company_id=mandate_identity.company_id
            ),
            _HOLDER,
        )
        done = await service.run(record.onboarding_id)
        assert (done.state, done.reason) == (
            OnboardingStateType.FAILED,
            "unexpected-provisioner-grant",
        )
    finally:
        await paperclip.close()


async def test_a_runtime_that_is_not_ready_waits_for_a_person_and_resumes_nothing(
    mandate_identity: MandateIdentity,
    provisioner_desk: ProvisionerDesk,
    postgres: PostgresService,
    repository_access: GitHubRepositoryAccessService,
    tmp_path: Path,
) -> None:
    company = provisioner_desk.new_company("Mandate waiting", "MWT")
    key_file = provisioner_desk.provision(company)
    catalogue = catalogue_variant(
        tmp_path, "codex", "runtime: claude_local", "runtime: codex_local"
    )
    settings = fleet_settings(mandate_identity, key_file, tmp_path / "coordinators", catalogue)
    service, paperclip, services = await enrolment_service(settings, postgres, repository_access)
    request = RegisterProgrammeRequest(meta_repo=META_REPO, paperclip_company_id=company)
    try:
        record, _ = await service.register(request, _HOLDER)
        done = await service.run(record.onboarding_id)
        assert done.state is OnboardingStateType.WAITING_FOR_HUMAN, (done.reason, done.detail)
        assert done.reason == "adapter-test-not-passed"
        for agent_id in done.agent_ids.values():
            agent = await paperclip.agent(agent_id)
            assert agent is not None
            assert agent.status == "paused" and "manual" in agent.lifecycle_holds
        types = await services.entry_types()
        assert "fleet_enrolled" not in types and "decision" not in types

        again, runs = await service.register(request, _HOLDER)
        assert again.onboarding_id == record.onboarding_id and runs
        second = await service.run(again.onboarding_id)
        assert second.state is OnboardingStateType.WAITING_FOR_HUMAN
        assert second.agent_ids == done.agent_ids
    finally:
        await paperclip.close()
