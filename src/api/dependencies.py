"""Getters FastAPI routes depend on; each resolves a business service from the container."""

from src.business_services.health.health_service import HealthService
from src.di.dependency_container import provide_service


def get_health_service() -> HealthService:
    return provide_service(HealthService)
