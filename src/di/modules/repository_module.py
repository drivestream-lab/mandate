"""Repository module for dependency injection: every repository, bound explicitly."""

from injector import Binder, Module, singleton

from src.database.postgres.repository.fleet.fleet_repository import FleetRepository
from src.database.postgres.repository.gates.gate_repository import GateRepository
from src.database.postgres.repository.inbound.inbound_event_repository import (
    InboundEventRepository,
)
from src.database.postgres.repository.ledger.ledger_repository import LedgerRepository
from src.database.postgres.repository.outbox.outbox_repository import OutboxRepository
from src.database.postgres.repository.runner.work_item_repository import WorkItemRepository


class RepositoryModule(Module):
    """Bind each repository here when a capability adds one."""

    def configure(self, binder: Binder) -> None:
        binder.bind(LedgerRepository, to=LedgerRepository, scope=singleton)
        binder.bind(GateRepository, to=GateRepository, scope=singleton)
        binder.bind(InboundEventRepository, to=InboundEventRepository, scope=singleton)
        binder.bind(OutboxRepository, to=OutboxRepository, scope=singleton)
        binder.bind(WorkItemRepository, to=WorkItemRepository, scope=singleton)
        binder.bind(FleetRepository, to=FleetRepository, scope=singleton)
