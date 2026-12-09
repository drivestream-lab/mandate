"""Infra bindings: every infra service is a singleton, and the list of them feeds health."""

from injector import Binder, Module, multiprovider, singleton

from src.business_services.health.health_service import InfraServices
from src.infra_services.postgres_service import PostgresService


class InfraModule(Module):
    def configure(self, binder: Binder) -> None:
        binder.bind(PostgresService, scope=singleton)

    @multiprovider
    @singleton
    def infra_services(self, postgres_service: PostgresService) -> InfraServices:
        return [postgres_service]
