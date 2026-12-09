"""GET /health: the process answers, with each opened dependency up or down."""

from fastapi import APIRouter, Depends

from src.api.dependencies import get_health_service
from src.business_services.health.health_service import HealthService
from src.models.health_models import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health")
async def health(service: HealthService = Depends(get_health_service)) -> HealthResponse:
    return await service.health()
