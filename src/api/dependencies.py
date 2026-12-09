"""Getters FastAPI routes depend on; each resolves a business service from the container."""

from src.business_services.health.health_service import HealthService
from src.business_services.hiring.programme_service import ProgrammeService
from src.business_services.operator.operator_service import OperatorService
from src.configs.operator_settings import OperatorSettings
from src.di.dependency_container import provide_service


def get_health_service() -> HealthService:
    return provide_service(HealthService)


def get_operator_service() -> OperatorService:
    return provide_service(OperatorService)


def get_operator_token() -> str:
    return OperatorSettings.get_instance().token().get_secret_value()


def get_programme_service() -> ProgrammeService:
    return provide_service(ProgrammeService)
