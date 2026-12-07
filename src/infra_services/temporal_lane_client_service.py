"""Mandate's Temporal client for the lane: start an item's workflow, signal a resume, read why it
failed. It connects on first use, so the API starts without Temporal being up."""

from injector import NoInject, inject
from enum import StrEnum

from temporalio.client import Client, RPCError, RPCStatusCode, WorkflowFailureError
from temporalio.common import WorkflowIDReusePolicy
from temporalio.contrib.pydantic import pydantic_data_converter
from temporalio.exceptions import FailureError

from src.configs.runner_settings import RunnerSettings
from src.engine.workflows.lane_workflow import LaneInput, LaneWorkflow
from src.infra_services.base_infra_service import BaseInfraService
from src.models.lane_models import LaneState, LaneStatusType, NewWorkItemRequest

WORKFLOW_ID_PREFIX = "lane-"


class LaneWorkflowStateType(StrEnum):
    RUNNING = "running"
    FAILED = "failed"
    CLOSED = "closed"
    UNKNOWN = "unknown"


class LaneUnknownError(Exception):
    """Temporal has no workflow for this work item id."""


class LaneClosedError(Exception):
    """The item's workflow has ended, so there is nothing to resume."""


class TemporalLaneClient(BaseInfraService):
    """Starts and signals lane workflows, one per work item."""

    @inject
    def __init__(self, settings: NoInject[RunnerSettings | None] = None) -> None:
        self._settings = settings if settings is not None else RunnerSettings.get_instance()
        self._client: Client | None = None

    async def initialize(self) -> None:
        """Nothing to do: the connection is made when first needed."""

    async def close(self) -> None:
        self._client = None

    async def health_check(self) -> bool:
        return True

    async def _ready(self) -> Client:
        if self._client is None:
            self._client = await Client.connect(
                self._settings.temporal_address,
                namespace=self._settings.temporal_namespace,
                data_converter=pydantic_data_converter,
            )
        return self._client

    async def start(
        self, work_item_id: str, programme: str, meta_repo: str, request: NewWorkItemRequest
    ) -> None:
        """Start the item's workflow; the same item id never starts a second one."""
        client = await self._ready()
        await client.start_workflow(
            LaneWorkflow.run,
            LaneInput(
                work_item_id=work_item_id,
                programme=programme,
                meta_repo=meta_repo,
                request=request,
            ),
            id=f"{WORKFLOW_ID_PREFIX}{work_item_id}",
            task_queue=self._settings.task_queue,
            id_reuse_policy=WorkflowIDReusePolicy.REJECT_DUPLICATE,
        )

    async def state_of(self, work_item_id: str) -> LaneWorkflowStateType:
        """Where the item's workflow is: running, failed, closed (ended without failing), or
        unknown when Temporal has no workflow for the id."""
        client = await self._ready()
        try:
            description = await client.get_workflow_handle(
                f"{WORKFLOW_ID_PREFIX}{work_item_id}"
            ).describe()
        except RPCError as error:
            if error.status is RPCStatusCode.NOT_FOUND:
                return LaneWorkflowStateType.UNKNOWN
            raise
        name = "" if description.status is None else description.status.name
        if name == "RUNNING":
            return LaneWorkflowStateType.RUNNING
        return LaneWorkflowStateType.FAILED if name == "FAILED" else LaneWorkflowStateType.CLOSED

    async def resume(self, work_item_id: str) -> None:
        """Tell a waiting item to go on; an item whose workflow has ended cannot be resumed."""
        state = await self.state_of(work_item_id)
        if state is LaneWorkflowStateType.UNKNOWN:
            raise LaneUnknownError(work_item_id)
        if state is not LaneWorkflowStateType.RUNNING:
            raise LaneClosedError(work_item_id)
        client = await self._ready()
        await client.get_workflow_handle(f"{WORKFLOW_ID_PREFIX}{work_item_id}").signal(
            LaneWorkflow.resume
        )

    async def revive(self, state: LaneState) -> None:
        """Start a failed item's workflow again from its stored state (the node, visits, branch
        and history it had), so a failure that was not the item's own (a host that slept, a
        network that dropped) does not end the walk. Only a workflow that failed is replaced."""
        if await self.state_of(state.work_item_id) is not LaneWorkflowStateType.FAILED:
            raise LaneClosedError(state.work_item_id)
        client = await self._ready()
        revived = state.model_copy(
            update={
                "status": LaneStatusType.RUNNING,
                "waiting_reason": None,
                "attempts": {k: v for k, v in state.attempts.items() if k != state.node},
                "resumes": state.resumes + 1,
                "phase": "start",
            }
        )
        await client.start_workflow(
            LaneWorkflow.run,
            LaneInput(
                work_item_id=state.work_item_id,
                programme=state.programme,
                meta_repo=state.meta_repo,
                state=revived,
            ),
            id=f"{WORKFLOW_ID_PREFIX}{state.work_item_id}",
            task_queue=self._settings.task_queue,
            id_reuse_policy=WorkflowIDReusePolicy.ALLOW_DUPLICATE_FAILED_ONLY,
        )

    async def failure(self, work_item_id: str) -> str | None:
        """Why the item's workflow failed (a refusal before the item was stored), or None."""
        client = await self._ready()
        handle = client.get_workflow_handle(f"{WORKFLOW_ID_PREFIX}{work_item_id}")
        if await self.state_of(work_item_id) is not LaneWorkflowStateType.FAILED:
            return None
        try:
            await handle.result()
        except WorkflowFailureError as error:
            # The workflow's failure wraps the activity's, which wraps Mandate's own refusal:
            # the innermost cause is the reason a person can act on.
            cause: BaseException | None = error.cause
            while isinstance(cause, FailureError) and cause.cause is not None:
                cause = cause.cause
            return str(cause)[:300]
        return None
