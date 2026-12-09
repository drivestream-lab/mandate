"""The one composition root both entry points use (ADR-001).

configure_container() first loads every settings class, so a process with a missing or empty
secret file stops before anything starts, and names the file. Then it builds the injector with
no auto-binding: a service no module binds cannot be built by accident.
"""

from injector import Injector

from src.business_services.base_business_service import BaseBusinessService
from src.business_services.github_front.github_front_service import GitHubFrontService
from src.business_services.handoff.handoff_service import HandoffService
from src.business_services.handoff.step_check_service import StepCheckService
from src.business_services.health.health_service import HealthService
from src.business_services.ledger.ledger_service import LedgerService
from src.business_services.operator.operator_service import OperatorService
from src.business_services.operator.trigger_record_service import TriggerRecordService
from src.business_services.pin.pin_service import PinService
from src.configs.app_settings import AppSettings
from src.configs.base_settings import BaseSettings
from src.configs.desk_settings import DeskSettings
from src.configs.github_settings import GitHubSettings
from src.configs.mcp_settings import McpSettings
from src.configs.operator_settings import OperatorSettings
from src.configs.paperclip_settings import PaperclipSettings
from src.configs.postgres_settings import PostgresSettings
from src.configs.programme_settings import ProgrammeSettings
from src.configs.temporal_settings import TemporalSettings
from src.di.modules.activities_module import ActivitiesModule
from src.di.modules.business_services_module import BusinessServicesModule
from src.di.modules.infra_module import InfraModule
from src.di.modules.repository_module import RepositoryModule
from src.infra_services.base_infra_service import BaseInfraService
from src.infra_services.check_runner_service import CheckRunnerService
from src.infra_services.desk_service import DeskService
from src.infra_services.github_app_service import GitHubAppService
from src.infra_services.github_mcp_upstream_service import GitHubMcpUpstreamService
from src.infra_services.paperclip_service import PaperclipService
from src.infra_services.postgres_service import PostgresService
from src.infra_services.temporal_client_service import TemporalClientService

SETTINGS_TYPES: tuple[type[BaseSettings], ...] = (
    AppSettings,
    OperatorSettings,
    PostgresSettings,
    PaperclipSettings,
    GitHubSettings,
    DeskSettings,
    TemporalSettings,
    McpSettings,
    ProgrammeSettings,
)
"""Every settings class; each is loaded at start, so each secret file is checked at start."""

INFRA_SERVICE_TYPES: tuple[type[BaseInfraService], ...] = (
    PostgresService,
    PaperclipService,
    GitHubAppService,
    DeskService,
    CheckRunnerService,
    TemporalClientService,
    GitHubMcpUpstreamService,
)
"""Opened in this order at start and closed in reverse; keep in step with InfraModule."""

BUSINESS_SERVICE_TYPES: tuple[type[BaseBusinessService], ...] = (
    PinService,
    HealthService,
    LedgerService,
    TriggerRecordService,
    StepCheckService,
    HandoffService,
    GitHubFrontService,
    OperatorService,
)
"""Started after the infra services, the pin first (a pin that does not load stops the start);
keep in step with BusinessServicesModule."""

_container: Injector | None = None


class ContainerNotConfiguredError(RuntimeError):
    """A service was asked for before configure_container() ran."""


def load_settings() -> None:
    """Load every settings class; raises on the first missing value or secret file."""
    for settings_type in SETTINGS_TYPES:
        settings_type.get_instance()


def configure_container() -> Injector:
    """Load the settings, then build the container once per process."""
    global _container
    if _container is None:
        load_settings()
        _container = Injector(
            [InfraModule(), RepositoryModule(), BusinessServicesModule(), ActivitiesModule()],
            auto_bind=False,
        )
    return _container


def get_container() -> Injector:
    if _container is None:
        raise ContainerNotConfiguredError("call configure_container() first")
    return _container


def provide_service[T](service_type: type[T]) -> T:
    return get_container().get(service_type)


def reset_container() -> None:
    """Forget the container and the loaded settings (tests and restarts only)."""
    global _container
    _container = None
    BaseSettings.clear_instances()


async def initialize_all_services() -> None:
    """Open infra services in order, then start business services."""
    container = get_container()
    for infra_type in INFRA_SERVICE_TYPES:
        await container.get(infra_type).initialize()
    for business_type in BUSINESS_SERVICE_TYPES:
        await container.get(business_type).initialize()


async def close_all_services() -> None:
    """Stop business services, then close infra services in reverse order."""
    container = get_container()
    for business_type in reversed(BUSINESS_SERVICE_TYPES):
        await container.get(business_type).close()
    for infra_type in reversed(INFRA_SERVICE_TYPES):
        await container.get(infra_type).close()
