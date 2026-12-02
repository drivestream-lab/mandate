"""Runner module: what the assignment watch and the issue copies are told besides their services."""

from datetime import timedelta
from importlib.metadata import PackageNotFoundError, version

from injector import Binder, Module, provider, singleton

from src.business_services.github.issue_copy_service import IssueCopyService
from src.business_services.ledger.ledger_append_service import LedgerAppendService
from src.business_services.runner.assignment_watch_service import AssignmentWatchService
from src.configs.runner_settings import RunnerSettings
from src.infra_services.github_app_service import GitHubAppService
from src.infra_services.postgres_service import PostgresService
from src.models.assignment_watch_models import AssignmentWatchWiring, StallPolicy
from src.models.kernel_models import VersionStamp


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
    """Binds the assignment watch, its wiring and the issue copies."""

    def configure(self, binder: Binder) -> None:
        binder.bind(AssignmentWatchService, to=AssignmentWatchService, scope=singleton)

    @singleton
    @provider
    def assignment_watch_wiring(self) -> AssignmentWatchWiring:
        return AssignmentWatchWiring(
            stamp=runner_stamp(), holders=frozenset(RunnerSettings.get_instance().hiring_holders)
        )

    @singleton
    @provider
    def stall_policy(self) -> StallPolicy:
        return StallPolicy(
            after=timedelta(seconds=RunnerSettings.get_instance().stall_after_seconds)
        )

    @singleton
    @provider
    def issue_copies(
        self, github: GitHubAppService, ledger: LedgerAppendService, postgres: PostgresService
    ) -> IssueCopyService:
        return IssueCopyService(github, ledger, postgres, runner_stamp())
