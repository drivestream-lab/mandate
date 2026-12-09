# pyright: reportUnknownMemberType=false
# The SDK's execute_update and execute_update_with_start_workflow overloads include one with an
# unresolved ParamSpec (`args: Unknown`), so every access to them reads as partially unknown; the
# overloads this file calls are fully typed. Only this check is relaxed, only in this file.
"""TemporalClientService: Mandate's Temporal client (ADR-003), on the existing server and namespace.

The API process sends updates (with update-with-start for a tool call) and reads positions; the
worker process runs the workflows and activities on this deployment's task queue.
"""

from injector import inject
from temporalio.client import (
    Client,
    WithStartWorkflowOperation,
    WorkflowHandle,
    WorkflowUpdateFailedError,
)
from temporalio.common import WorkflowIDConflictPolicy
from temporalio.contrib.pydantic import pydantic_data_converter
from temporalio.service import RPCError, RPCStatusCode

from src.configs.temporal_settings import TemporalSettings
from src.engine.workflow_rules import initiative_workflow_id, programme_workflow_id
from src.infra_services.base_infra_service import BaseInfraService
from src.models.tool_models import HandoffAnswer
from src.models.workflow_models import (
    InitiativeInput,
    InitiativePosition,
    OperatorTrigger,
    ProgrammeInput,
    ProgrammeReadiness,
    ProgrammeTrigger,
    ToolCall,
)
from src.workflows.initiative_workflow import InitiativeWorkflow
from src.workflows.programme_workflow import ProgrammeWorkflow


class TemporalNotOpenError(RuntimeError):
    """A call was made before initialize()."""


class InitiativeUpdateRefusedError(RuntimeError):
    """The initiative workflow refused the update (its validator or its handler)."""


class InitiativeWorkflowNotFoundError(LookupError):
    """No workflow runs for the initiative."""


class TemporalClientService(BaseInfraService):
    @inject
    def __init__(self) -> None:
        self._settings = TemporalSettings.get_instance()
        self._client: Client | None = None

    @property
    def task_queue(self) -> str:
        return self._settings.task_queue

    @property
    def client(self) -> Client:
        if self._client is None:
            raise TemporalNotOpenError("TemporalClientService is not open")
        return self._client

    async def initialize(self) -> None:
        self._client = await Client.connect(
            self._settings.address(),
            namespace=self._settings.namespace,
            data_converter=pydantic_data_converter,
        )

    async def close(self) -> None:
        self._client = None

    async def health_check(self) -> bool:
        try:
            return await self.client.service_client.check_health()
        except (RPCError, TemporalNotOpenError):
            return False

    async def start_initiative(self, initiative: InitiativeInput) -> None:
        """Start the initiative's workflow; an already running one is kept."""
        await self.client.start_workflow(
            InitiativeWorkflow.run,
            initiative,
            id=initiative_workflow_id(initiative.programme, initiative.initiative),
            task_queue=self.task_queue,
            id_conflict_policy=WorkflowIDConflictPolicy.USE_EXISTING,
        )

    async def send_tool_call(self, initiative: InitiativeInput, call: ToolCall) -> HandoffAnswer:
        """The tool call as an update-with-start: the workflow starts on first use."""
        start = WithStartWorkflowOperation(
            InitiativeWorkflow.run,
            initiative,
            id=initiative_workflow_id(initiative.programme, initiative.initiative),
            task_queue=self.task_queue,
            id_conflict_policy=WorkflowIDConflictPolicy.USE_EXISTING,
        )
        try:
            return await self.client.execute_update_with_start_workflow(
                InitiativeWorkflow.tool_call, call, start_workflow_operation=start
            )
        except WorkflowUpdateFailedError as error:
            raise InitiativeUpdateRefusedError(str(error.cause or error)) from error

    async def send_trigger(
        self, programme: str, initiative: str, trigger: OperatorTrigger
    ) -> InitiativePosition:
        try:
            return await self._handle(programme, initiative).execute_update(
                InitiativeWorkflow.operator_trigger, trigger
            )
        except WorkflowUpdateFailedError as error:
            raise InitiativeUpdateRefusedError(str(error.cause or error)) from error
        except RPCError as error:
            raise self._not_found(error, initiative) from error

    async def position(self, programme: str, initiative: str) -> InitiativePosition:
        try:
            return await self._handle(programme, initiative).query(InitiativeWorkflow.position)
        except RPCError as error:
            raise self._not_found(error, initiative) from error

    async def send_hire(
        self, programme: ProgrammeInput, trigger: ProgrammeTrigger
    ) -> ProgrammeReadiness:
        """The hire trigger as an update-with-start on the programme's workflow."""
        start = WithStartWorkflowOperation(
            ProgrammeWorkflow.run,
            programme,
            id=programme_workflow_id(programme.programme),
            task_queue=self.task_queue,
            id_conflict_policy=WorkflowIDConflictPolicy.USE_EXISTING,
        )
        try:
            return await self.client.execute_update_with_start_workflow(
                ProgrammeWorkflow.hire, trigger, start_workflow_operation=start
            )
        except WorkflowUpdateFailedError as error:
            raise InitiativeUpdateRefusedError(str(error.cause or error)) from error

    async def readiness(self, programme: str) -> ProgrammeReadiness | None:
        """The programme's readiness, or None when it was never hired."""
        handle = self.client.get_workflow_handle_for(
            ProgrammeWorkflow.run, programme_workflow_id(programme)
        )
        try:
            return await handle.query(ProgrammeWorkflow.readiness)
        except RPCError as error:
            if error.status is RPCStatusCode.NOT_FOUND:
                return None
            raise

    @staticmethod
    def _not_found(error: RPCError, initiative: str) -> Exception:
        if error.status is RPCStatusCode.NOT_FOUND:
            return InitiativeWorkflowNotFoundError(initiative)
        return error

    def _handle(
        self, programme: str, initiative: str
    ) -> WorkflowHandle[InitiativeWorkflow, InitiativePosition]:
        return self.client.get_workflow_handle_for(
            InitiativeWorkflow.run, initiative_workflow_id(programme, initiative)
        )
