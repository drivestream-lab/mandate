"""Runner module: the step engine and the walking skeleton, wired for production."""

from datetime import timedelta
from importlib.metadata import PackageNotFoundError, version

from injector import Injector, Module, provider, singleton

from src.business_services.gates.sealed_call_service import DecidingRoleCallSource
from src.business_services.github.issue_copy_service import IssueCopyService
from src.business_services.intake.outline_intake_service import IntakeWiring
from src.business_services.ledger.ledger_append_service import LedgerAppendService
from src.business_services.readiness.readiness_service import ReadinessService, ReadinessWiring
from src.business_services.runner.gate_resume_service import StepStarter
from src.business_services.runner.assignment_watch_service import AssignmentWatchService
from src.business_services.runner.step_runner_service import StepRunnerService, StepWiring
from src.business_services.runner.walking_skeleton_runner_service import (
    SkeletonWiring,
    WalkingSkeletonRunnerService,
)
from src.configs.github_app_settings import GitHubAppSettings
from src.configs.runner_settings import RunnerSettings
from src.infra_services.attestation_service import AttestationService
from src.infra_services.github_app_service import GitHubAppService
from src.infra_services.postgres_service import PostgresService
from src.infra_services.temporal_step_starter_service import TemporalStepStarterService
from src.models.assignment_watch_models import StallPolicy
from src.models.gate_models import RoleBrief
from src.models.kernel_models import VersionStamp


class NoDecidingRoleSource:
    """The skeleton opens no gates in production: asking the deciding role is refused."""

    async def request_call(self, brief: RoleBrief) -> str | None:
        raise RuntimeError("no deciding role is wired in this deployment")


def _release() -> str:
    try:
        return version("mandate")
    except PackageNotFoundError:
        return "0.1.0"


def runner_stamp() -> VersionStamp:
    """The stamp on what the runner writes; the contract part is each item's own pin."""
    return VersionStamp(
        contract="pinned-per-work-item",
        block_versions=(),
        skills=(),
        rules="step-rules/1",
        agent_setup="paperclip-pinned",
        policy_revision="1",
        mandate_release=_release(),
    )


class RunnerModule(Module):
    """Binds what the runner needs beyond its services."""

    @singleton
    @provider
    def step_wiring(self) -> StepWiring:
        return StepWiring(
            stamp=runner_stamp(), holders=frozenset(RunnerSettings.get_instance().hiring_holders)
        )

    @singleton
    @provider
    def intake_wiring(self) -> IntakeWiring:
        settings = RunnerSettings.get_instance()
        return IntakeWiring(
            leads=frozenset(settings.outline_leads),
            holders=frozenset(settings.outline_holders),
            stamp=runner_stamp(),
        )

    @singleton
    @provider
    def readiness_wiring(self) -> ReadinessWiring:
        settings = RunnerSettings.get_instance()
        return ReadinessWiring(
            product_managers=frozenset(settings.product_managers),
            hiring_holders=frozenset(settings.hiring_holders),
            stamp=runner_stamp(),
        )

    @singleton
    @provider
    def attestations(self, github: GitHubAppService) -> AttestationService:
        return AttestationService(github.installation_token)

    @singleton
    @provider
    def walking_skeleton_runner(self, injector: Injector) -> WalkingSkeletonRunnerService:
        roles: DecidingRoleCallSource = NoDecidingRoleSource()
        wiring = SkeletonWiring(
            roles=roles,
            stamp=runner_stamp(),
            owner=GitHubAppSettings.get_instance().owner,
            skeletons=RunnerSettings.get_instance().walking_skeletons,
        )
        return injector.create_object(
            WalkingSkeletonRunnerService,
            additional_kwargs={"wiring": wiring, "readiness": injector.get(ReadinessService)},
        )

    @singleton
    @provider
    def step_runner(self, injector: Injector) -> StepRunnerService:
        return injector.create_object(
            StepRunnerService,
            additional_kwargs={"issue_copies": injector.get(IssueCopyService)},
        )

    @singleton
    @provider
    def step_starter(self) -> StepStarter:
        settings = RunnerSettings.get_instance()
        return TemporalStepStarterService(settings.temporal_address, settings.task_queue)

    @singleton
    @provider
    def stall_policy(self) -> StallPolicy:
        return StallPolicy(
            after=timedelta(seconds=RunnerSettings.get_instance().stall_after_seconds)
        )

    @singleton
    @provider
    def assignment_watch(self, injector: Injector) -> AssignmentWatchService:
        return injector.create_object(AssignmentWatchService)

    @singleton
    @provider
    def issue_copies(
        self, github: GitHubAppService, ledger: LedgerAppendService, postgres: PostgresService
    ) -> IssueCopyService:
        return IssueCopyService(github, ledger, postgres, runner_stamp())
