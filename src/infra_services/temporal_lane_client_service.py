"""Mandate's Temporal client for the lane: start an item's workflow, signal a resume, read why it
failed. It connects on first use, so the API starts without Temporal being up."""

from injector import NoInject, inject
from temporalio.client import Client, WorkflowFailureError
from temporalio.common import WorkflowIDReusePolicy
from temporalio.contrib.pydantic import pydantic_data_converter

from src.configs.runner_settings import RunnerSettings
from src.engine.workflows.lane_workflow import LaneInput, LaneWorkflow
from src.infra_services.base_infra_service import BaseInfraService
from src.models.lane_models import NewWorkItemRequest

WORKFLOW_ID_PREFIX = "lane-"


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

    async def resume(self, work_item_id: str) -> None:
        client = await self._ready()
        await client.get_workflow_handle(f"{WORKFLOW_ID_PREFIX}{work_item_id}").signal(
            LaneWorkflow.resume
        )

    async def failure(self, work_item_id: str) -> str | None:
        """Why the item's workflow failed (a refusal before the item was stored), or None."""
        client = await self._ready()
        handle = client.get_workflow_handle(f"{WORKFLOW_ID_PREFIX}{work_item_id}")
        description = await handle.describe()
        if description.status is None or description.status.name != "FAILED":
            return None
        try:
            await handle.result()
        except WorkflowFailureError as error:
            return str(error.cause)[:300]
        return None
