"""Dependency injection container for mandate."""

from typing import Any, Optional, Type, TypeVar

from injector import Injector, Module

from src.configs.app_settings import AppSettings
from src.business_services.base_business_service import BaseBusinessService
from src.infra_services.base_infra_service import BaseInfraService
from src.infra_services.postgres_service import PostgresService
from src.infra_services.redis_service import RedisService
from src.infra_services.telemetry_service import TelemetryService
from src.logging import get_logger

T = TypeVar("T")
_injector: Optional[Injector] = None
logger = get_logger()

# Postgres first — business services depend on session factory from PostgresService.
_INFRA_SERVICE_TYPES: tuple[type[BaseInfraService], ...] = (
    PostgresService,
    RedisService,
    TelemetryService,
)

_BUSINESS_SERVICE_TYPES: tuple[type[BaseBusinessService], ...] = ()


def container_modules() -> list[Module]:
    """Every module of the container, in the order they are bound."""
    from src.di.modules.business_services_module import BusinessServicesModule
    from src.di.modules.config_module import ConfigModule
    from src.di.modules.infra_module import InfraModule
    from src.di.modules.repository_module import RepositoryModule
    from src.di.modules.runner_module import RunnerModule

    return [
        ConfigModule(),
        InfraModule(),
        RepositoryModule(),
        BusinessServicesModule(),
        RunnerModule(),
    ]


def configure_container() -> Injector:
    settings = AppSettings.get_instance()
    global _injector
    if _injector is None:
        logger.info("Configuring DI container", environment=str(settings.environment))
        # No auto-binding: a service that no module binds cannot be built by accident.
        _injector = Injector(container_modules(), auto_bind=False)
        logger.info("DI container configured successfully")
    return _injector


async def _close_service(injector: Injector, service_type: Type[Any]) -> None:
    try:
        await injector.get(service_type).close()
    except Exception as e:
        logger.warning("Error closing service", service_type=service_type.__name__, error=str(e))


async def initialize_all_services() -> None:
    logger.info("Initializing all application services")
    injector = get_container()
    for service_type in _INFRA_SERVICE_TYPES:
        await injector.get(service_type).initialize()
    for service_type in _BUSINESS_SERVICE_TYPES:
        await injector.get(service_type).initialize()
    logger.info("All application services initialized successfully")


async def close_all_services() -> None:
    logger.info("Closing all application services")
    injector = get_container()
    for service_type in reversed(_BUSINESS_SERVICE_TYPES):
        await _close_service(injector, service_type)
    for service_type in reversed(_INFRA_SERVICE_TYPES):
        await _close_service(injector, service_type)
    logger.info("All application services closed")


def get_container() -> Injector:
    global _injector
    if _injector is None:
        raise RuntimeError("Call configure_container() first")
    return _injector


def reset_container() -> None:
    global _injector
    _injector = None


def provide_service(cls: Type[T]) -> T:
    if _injector is None:
        configure_container()
    return get_container().get(cls)
