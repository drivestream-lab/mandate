"""Infra bindings: every infra service is a singleton, and the list of them feeds health."""

from injector import Binder, Module, multiprovider, singleton

from src.business_services.health.health_service import InfraServices
from src.infra_services.check_runner_service import CheckRunnerService
from src.infra_services.desk_service import DeskService
from src.infra_services.github_app_service import GitHubAppService
from src.infra_services.github_mcp_upstream_service import GitHubMcpUpstreamService
from src.infra_services.paperclip_service import PaperclipService
from src.infra_services.postgres_service import PostgresService
from src.infra_services.temporal_client_service import TemporalClientService


class InfraModule(Module):
    def configure(self, binder: Binder) -> None:
        binder.bind(PostgresService, scope=singleton)
        binder.bind(PaperclipService, scope=singleton)
        binder.bind(GitHubAppService, scope=singleton)
        binder.bind(DeskService, scope=singleton)
        binder.bind(CheckRunnerService, scope=singleton)
        binder.bind(TemporalClientService, scope=singleton)
        binder.bind(GitHubMcpUpstreamService, scope=singleton)

    @multiprovider
    @singleton
    def infra_services(
        self,
        postgres_service: PostgresService,
        paperclip_service: PaperclipService,
        github_app_service: GitHubAppService,
        desk_service: DeskService,
        check_runner_service: CheckRunnerService,
        temporal_client_service: TemporalClientService,
        github_mcp_upstream_service: GitHubMcpUpstreamService,
    ) -> InfraServices:
        return [
            postgres_service,
            paperclip_service,
            github_app_service,
            desk_service,
            check_runner_service,
            temporal_client_service,
            github_mcp_upstream_service,
        ]
