"""POST /api/v1/work-items takes a brief and starts the lane for it; GET reads where it stands.

The brief is a person's text: it is stored as data and passed to agents marked as data. The
programme must have a ready fleet, and the kind must be the one this lane walks; the pin is read
and the initiative id is minted by the worker as the item's first step, so GET answers `starting`
until the item is stored. POST .../resume lets a person resume an item that is waiting."""

from uuid import UUID, uuid4

from fastapi import APIRouter

from src.business_services.lane.work_item_query_service import WorkItemQueryService
from src.di.dependency_container import provide_service
from src.exceptions.app_exceptions import BaseAppException, NotFoundError
from src.infra_services.temporal_lane_client_service import (
    LaneClosedError,
    LaneUnknownError,
    LaneWorkflowStateType,
    TemporalLaneClient,
)
from src.models.lane_models import (
    LaneStatusType,
    NewWorkItemRequest,
    WorkItemView,
)

router = APIRouter(tags=["Work items"])


class WorkItemRefusedError(BaseAppException):
    def __init__(self, code: str, detail: str, status_code: int = 422) -> None:
        super().__init__(code=code, message=detail, status_code=status_code)


@router.post("/work-items", status_code=202, response_model=WorkItemView)
async def create_work_item(body: NewWorkItemRequest) -> WorkItemView:
    meta_repo = await provide_service(WorkItemQueryService).meta_repo_if_ready(body.programme)
    if meta_repo is None:
        raise WorkItemRefusedError(
            "programme-not-ready", f"{body.programme} has no ready fleet", 409
        )
    work_item_id = str(uuid4())
    await provide_service(TemporalLaneClient).start(work_item_id, body.programme, meta_repo, body)
    return WorkItemView(
        work_item_id=work_item_id, status=LaneStatusType.STARTING, programme=body.programme
    )


@router.get("/work-items/{work_item_id}", response_model=WorkItemView)
async def read_work_item(work_item_id: UUID) -> WorkItemView:
    view = await provide_service(WorkItemQueryService).view(work_item_id)
    if view is not None:
        return view
    client = provide_service(TemporalLaneClient)
    state = await client.state_of(str(work_item_id))
    if state is LaneWorkflowStateType.RUNNING:
        return WorkItemView(work_item_id=str(work_item_id), status=LaneStatusType.STARTING)
    if state is LaneWorkflowStateType.FAILED:
        return WorkItemView(
            work_item_id=str(work_item_id),
            status=LaneStatusType.FAILED,
            waiting_reason=await client.failure(str(work_item_id)),
        )
    raise NotFoundError("work item", work_item_id)


@router.post("/work-items/{work_item_id}/resume", status_code=202)
async def resume_work_item(work_item_id: UUID) -> dict[str, str]:
    try:
        await provide_service(TemporalLaneClient).resume(str(work_item_id))
    except LaneUnknownError as error:
        raise NotFoundError("work item", work_item_id) from error
    except LaneClosedError as error:
        # A failed item is revived from its stored state; one that ended otherwise cannot be.
        stored = await provide_service(WorkItemQueryService).stored_state(work_item_id)
        if stored is None or stored.status is not LaneStatusType.FAILED:
            raise WorkItemRefusedError(
                "work-item-closed", f"{work_item_id} has ended; it cannot be resumed", 409
            ) from error
        try:
            await provide_service(TemporalLaneClient).revive(stored)
        except LaneClosedError as again:
            raise WorkItemRefusedError(
                "work-item-closed", f"{work_item_id} has ended; it cannot be resumed", 409
            ) from again
        return {"work_item_id": str(work_item_id), "resume": "revived"}
    return {"work_item_id": str(work_item_id), "resume": "sent"}
