"""Business service bindings."""

from injector import Binder, Module, singleton

from src.business_services.health.health_service import HealthService


class BusinessServicesModule(Module):
    def configure(self, binder: Binder) -> None:
        binder.bind(HealthService, scope=singleton)
