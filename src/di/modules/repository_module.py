"""Repository module for dependency injection."""

from injector import Binder, Module, singleton

from src.database.postgres.repository.gates.gate_repository import GateRepository
from src.database.postgres.repository.ledger.ledger_repository import LedgerRepository
from src.database.postgres.repository.runner.work_item_repository import WorkItemRepository


class RepositoryModule(Module):
    """Bind repositories here as product features add schema tables."""

    def configure(self, binder: Binder) -> None:
        binder.bind(GateRepository, to=GateRepository, scope=singleton)
        binder.bind(LedgerRepository, to=LedgerRepository, scope=singleton)
        binder.bind(WorkItemRepository, to=WorkItemRepository, scope=singleton)
