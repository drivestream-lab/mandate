"""Business service bindings."""

from injector import Binder, Module, singleton

from src.business_services.health.health_service import HealthService
from src.business_services.ledger.ledger_service import LedgerService


class BusinessServicesModule(Module):
    def configure(self, binder: Binder) -> None:
        binder.bind(HealthService, scope=singleton)
        binder.bind(LedgerService, scope=singleton)
