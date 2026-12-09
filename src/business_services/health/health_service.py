"""Health: the process is up, the pin is loaded, and each infra resource it opened answers."""

from injector import inject

from src.business_services.base_business_service import BaseBusinessService
from src.business_services.pin.pin_service import PinService
from src.infra_services.base_infra_service import BaseInfraService
from src.models.health_models import HealthResponse, HealthStatusType

InfraServices = list[BaseInfraService]
"""Every infra service the process opened, multibound in the infra module."""


class HealthService(BaseBusinessService):
    @inject
    def __init__(self, infra_services: InfraServices, pin: PinService) -> None:
        super().__init__()
        self._infra_services = infra_services
        self._pin = pin

    async def health(self) -> HealthResponse:
        dependencies = {
            type(service).__name__: (
                HealthStatusType.UP if await service.health_check() else HealthStatusType.DOWN
            )
            for service in self._infra_services
        }
        dependencies["PinService"] = (
            HealthStatusType.UP if await self._pin.health_check() else HealthStatusType.DOWN
        )
        status = (
            HealthStatusType.UP
            if all(value is HealthStatusType.UP for value in dependencies.values())
            else HealthStatusType.DOWN
        )
        return HealthResponse(status=status, dependencies=dependencies)
