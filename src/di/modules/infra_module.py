"""Infra bindings: every infra service is a singleton, and the list of them feeds health."""

from injector import Binder, Module

from src.business_services.health.health_service import InfraServices


class InfraModule(Module):
    def configure(self, binder: Binder) -> None:
        binder.multibind(InfraServices, to=[])
