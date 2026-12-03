"""Infrastructure services module for dependency injection."""

from injector import Binder, Module, provider, singleton

from src.database.postgres.connection_manager import PostgresConnectionManager
from src.database.redis.connection_manager import RedisConnectionManager
from src.business_services.programmes.programme_from_meta_service import RepositoryAccess
from src.engine.kernel.clock import Clock
from src.infra_services.attestation_service import AttestationService
from src.infra_services.github_app_service import GitHubAppService
from src.infra_services.github_forge_service import GitHubForgeService
from src.infra_services.temporal_lane_client_service import TemporalLaneClient
from src.infra_services.github_repository_access_service import GitHubRepositoryAccessService
from src.infra_services.paperclip_provisioning_service import PaperclipProvisioningService
from src.infra_services.paperclip_service import PaperclipService
from src.infra_services.postgres_service import PostgresService
from src.infra_services.redis_service import RedisService
from src.infra_services.system_clock_service import SystemClockService
from src.infra_services.telemetry_service import TelemetryService
from src.logging import get_logger

logger = get_logger()


class InfraModule(Module):
    """Register core infrastructure services."""

    def configure(self, binder: Binder) -> None:
        logger.info("Configuring infrastructure services module")
        binder.bind(PostgresConnectionManager, to=PostgresConnectionManager, scope=singleton)
        binder.bind(RedisConnectionManager, to=RedisConnectionManager, scope=singleton)
        binder.bind(PostgresService, to=PostgresService, scope=singleton)
        binder.bind(RedisService, to=RedisService, scope=singleton)
        binder.bind(TelemetryService, scope=singleton)
        binder.bind(PaperclipService, to=PaperclipService, scope=singleton)
        binder.bind(PaperclipProvisioningService, to=PaperclipProvisioningService, scope=singleton)
        binder.bind(GitHubAppService, to=GitHubAppService, scope=singleton)
        binder.bind(GitHubForgeService, to=GitHubForgeService, scope=singleton)
        binder.bind(TemporalLaneClient, to=TemporalLaneClient, scope=singleton)
        binder.bind(RepositoryAccess, to=GitHubRepositoryAccessService, scope=singleton)
        binder.bind(Clock, to=SystemClockService, scope=singleton)
        logger.debug("Infrastructure services module configured")

    @singleton
    @provider
    def attestations(self, github: GitHubAppService) -> AttestationService:
        return AttestationService(github.installation_token)
