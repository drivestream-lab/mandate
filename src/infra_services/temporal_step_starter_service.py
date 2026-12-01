"""Starts a work item's step workflow in Temporal at a node, once per run name unless that run failed."""

from datetime import timedelta
from uuid import UUID

from temporalio.client import Client
from temporalio.common import WorkflowIDReusePolicy
from temporalio.contrib.pydantic import pydantic_data_converter
from temporalio.exceptions import WorkflowAlreadyStartedError

from src.engine.workflows.step_workflow import StepWorkflow
from src.infra_services.base_infra_service import BaseInfraService
from src.models.programme_models import Programme
from src.models.step_models import StepWorkflowInput

_RUN_LIMIT = timedelta(days=30)


class TemporalStepStarterService(BaseInfraService):
    """Starts `StepWorkflow` on a task queue. A run name that is running or finished is not started
    again; one whose run failed may be started again."""

    def __init__(self, address: str, task_queue: str) -> None:
        super().__init__()
        self._address = address
        self._task_queue = task_queue
        self._client: Client | None = None

    async def initialize(self) -> None:
        """Connects on first use."""

    async def close(self) -> None:
        self._client = None

    async def health_check(self) -> bool:
        return self._client is not None

    async def start_at(
        self, programme: Programme, work_item_id: UUID, node: str, run_name: str
    ) -> bool:
        if self._client is None:
            self._client = await Client.connect(
                self._address, data_converter=pydantic_data_converter
            )
        try:
            await self._client.start_workflow(
                StepWorkflow.run,
                StepWorkflowInput(work_item_id=work_item_id, programme=programme, resume_at=node),
                id=run_name,
                task_queue=self._task_queue,
                execution_timeout=_RUN_LIMIT,
                id_reuse_policy=WorkflowIDReusePolicy.ALLOW_DUPLICATE_FAILED_ONLY,
            )
        except WorkflowAlreadyStartedError:
            return False
        return True
