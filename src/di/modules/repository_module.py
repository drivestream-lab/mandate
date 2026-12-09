"""Repository bindings: each gets the runtime role's session factory."""

from injector import Module, provider, singleton

from src.database.postgres.repository.ledger_repository import LedgerRepository
from src.infra_services.postgres_service import PostgresService


class RepositoryModule(Module):
    @provider
    @singleton
    def ledger_repository(self, postgres_service: PostgresService) -> LedgerRepository:
        return LedgerRepository(postgres_service.session_factory())
