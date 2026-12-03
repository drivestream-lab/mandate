"""POST /api/v1/programmes registers a programme and starts its fleet enrolment;
GET /api/v1/programmes/{programme} reads where it stands."""

import asyncio
from uuid import UUID

from fastapi import APIRouter, Request

from src.business_services.fleet.fleet_onboarding_service import (
    FleetOnboardingService,
    FleetRegistrationError,
)
from src.di.dependency_container import provide_service
from src.infra_services.github_app_service import GitHubAppService
from src.infra_services.paperclip_provisioning_service import PaperclipProvisioningService
from src.logging import get_logger
from src.models.auth_models import AuthContext
from src.models.fleet_models import (
    ProgrammeStateResponse,
    RegisterProgrammeRequest,
    RegisterProgrammeResponse,
)

logger = get_logger()
router = APIRouter(tags=["Programmes"])
_RUNNING: set[asyncio.Task[object]] = set()
"""The enrolments this process is running. A restart loses them: registering again resumes an enrolment that has been stale for FLEET_STALE_AFTER_SECONDS."""


async def _run(service: FleetOnboardingService, onboarding_id: UUID) -> object:
    try:
        return await service.run(onboarding_id)
    except Exception:
        logger.exception("Fleet enrolment crashed", onboarding_id=str(onboarding_id))
        raise


@router.post("/programmes", status_code=202, response_model=RegisterProgrammeResponse)
async def register_programme(
    body: RegisterProgrammeRequest, request: Request
) -> RegisterProgrammeResponse:
    auth = getattr(request.state, "auth", None)
    if not isinstance(auth, AuthContext):
        raise FleetRegistrationError("unauthorised", "no authenticated caller", 401)
    for client in (GitHubAppService, PaperclipProvisioningService):
        try:
            open_ = provide_service(client).is_initialised
        except Exception:  # its settings are not there at all: closed all the same
            open_ = False
        if not open_:
            raise FleetRegistrationError(
                "client-closed",
                f"{client.__name__} is not open on this API (its settings or credential file "
                "are missing at start-up); nothing was registered",
                503,
            )
    service = provide_service(FleetOnboardingService)
    record, runnable = await service.register(body, str(auth.user_id))
    if runnable:
        task = asyncio.create_task(_run(service, record.onboarding_id))
        _RUNNING.add(task)
        task.add_done_callback(_RUNNING.discard)
    return RegisterProgrammeResponse(
        onboarding_id=record.onboarding_id, programme=record.programme, state=record.state
    )


@router.get("/programmes/{programme}", response_model=ProgrammeStateResponse)
async def read_programme(programme: str) -> ProgrammeStateResponse:
    record = await provide_service(FleetOnboardingService).state(programme)
    if record is None:
        raise FleetRegistrationError("programme-unknown", programme, 404)
    return ProgrammeStateResponse(
        programme=record.programme,
        company_id=record.company_id,
        onboarding_id=record.onboarding_id,
        state=record.state,
        reason=record.reason,
        detail=record.detail,
        agent_ids=record.agent_ids,
        updated_at=record.updated_at,
    )
