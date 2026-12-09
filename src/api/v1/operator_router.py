"""The operator API ingress, /api/v1 (OPS-01 to OPS-03): every call carries the operator token
(read from its secret file); a call without it is refused 401."""

import hmac

from fastapi import APIRouter, Depends, Header

from src.api.dependencies import get_operator_service, get_operator_token, get_programme_service
from src.business_services.hiring.programme_service import ProgrammeService
from src.business_services.operator.operator_service import OperatorService
from src.exceptions.app_exceptions import UnauthorizedError
from src.models.operator_models import (
    InitiativePositionView,
    IntakeRequest,
    ProgrammeReadinessView,
    TriggerRequest,
)
from src.models.workflow_models import OperatorTriggerType


async def require_operator(
    authorization: str = Header(default=""), token: str = Depends(get_operator_token)
) -> None:
    if not hmac.compare_digest(authorization.encode(), f"Bearer {token}".encode()):
        raise UnauthorizedError()


router = APIRouter(prefix="/api/v1", tags=["operator"], dependencies=[Depends(require_operator)])


@router.post("/initiatives")
async def start_intake(
    request: IntakeRequest, service: OperatorService = Depends(get_operator_service)
) -> InitiativePositionView:
    """The start trigger: the brief becomes an initiative (INT-01); the same brief, the same one."""
    return await service.intake(request)


@router.post("/initiatives/{initiative}/{trigger}")
async def trigger_initiative(
    initiative: str,
    trigger: OperatorTriggerType,
    request: TriggerRequest,
    service: OperatorService = Depends(get_operator_service),
) -> InitiativePositionView:
    return await service.trigger(initiative, trigger, request)


@router.get("/initiatives/{initiative}/position")
async def initiative_position(
    initiative: str, service: OperatorService = Depends(get_operator_service)
) -> InitiativePositionView:
    return await service.position(initiative)


@router.post("/programmes/{programme}/hire")
async def hire_programme(
    programme: str,
    request: TriggerRequest,
    service: ProgrammeService = Depends(get_programme_service),
) -> ProgrammeReadinessView:
    """Hire the programme from the pin's manifest; the answer does not wait for the hire."""
    return await service.hire(programme, request)


@router.get("/programmes/{programme}/readiness")
async def programme_readiness(
    programme: str, service: ProgrammeService = Depends(get_programme_service)
) -> ProgrammeReadinessView:
    return await service.readiness(programme)
