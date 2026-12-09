"""The initiative workflow on the existing Temporal server (ADR-003). TEMPORAL_* from .env.verify.

Each test runs its own worker on a unique task queue in the configured namespace and terminates
its workflow at the end. The trigger that is recorded needs the ledger database (POSTGRES_*).
"""

import uuid
from collections.abc import AsyncGenerator

import pytest
from temporalio.worker import Worker

from src.activities.activity_registry import activity_handlers
from src.configs.paperclip_settings import PINNED_PAPERCLIP_COMMIT
from src.di.dependency_container import (
    configure_container,
    initialize_all_services,
    close_all_services,
    reset_container,
)
from src.engine.workflow_rules import initiative_workflow_id
from src.infra_services.temporal_client_service import (
    InitiativeUpdateRefusedError,
    TemporalClientService,
)
from src.models.workflow_models import (
    InitiativeInput,
    OperatorTrigger,
    OperatorTriggerType,
    ToolCall,
    ToolCallStatusType,
    WorkflowStateType,
)
from src.workflows.workflow_registry import WORKFLOWS

_PROGRAMME = "mandate-sandbox"


@pytest.fixture
async def temporal(monkeypatch: pytest.MonkeyPatch) -> AsyncGenerator[TemporalClientService]:
    monkeypatch.setenv("TEMPORAL_TASK_QUEUE", f"mandate-integration-{uuid.uuid4().hex[:8]}")
    reset_container()
    service = TemporalClientService()
    await service.initialize()
    yield service
    await service.close()
    reset_container()


def _initiative() -> InitiativeInput:
    return InitiativeInput(
        programme=_PROGRAMME,
        initiative=f"INIT-TEMPORAL-{uuid.uuid4().hex[:6].upper()}",
        pin="v3.0.0-rc.7@7a1dd09",
        paperclip_build=PINNED_PAPERCLIP_COMMIT,
    )


async def _terminate(temporal: TemporalClientService, initiative: InitiativeInput) -> None:
    handle = temporal.client.get_workflow_handle(
        initiative_workflow_id(initiative.programme, initiative.initiative)
    )
    await handle.terminate(reason="integration test cleanup")


async def test_a_tool_call_starts_the_workflow_by_update_with_start(
    temporal: TemporalClientService,
) -> None:
    initiative = _initiative()
    async with Worker(temporal.client, task_queue=temporal.task_queue, workflows=list(WORKFLOWS)):
        try:
            call = ToolCall(tool="handoff", initiative=initiative.initiative, step="write-outline")
            answer = await temporal.send_tool_call(initiative, call)
            assert answer.status is ToolCallStatusType.RECEIVED
            again = await temporal.send_tool_call(initiative, call)
            assert again.status is ToolCallStatusType.RECEIVED
            position = await temporal.position(_PROGRAMME, initiative.initiative)
            assert position.state is WorkflowStateType.RUNNING
            assert position.tool_calls == 2
            assert position.workflow_version == 0
            with pytest.raises(InitiativeUpdateRefusedError):
                await temporal.send_tool_call(
                    initiative, call.model_copy(update={"initiative": "INIT-OTHER"})
                )
        finally:
            await _terminate(temporal, initiative)


async def test_a_trigger_that_does_not_apply_is_refused_before_anything_is_recorded(
    temporal: TemporalClientService,
) -> None:
    initiative = _initiative()
    async with Worker(temporal.client, task_queue=temporal.task_queue, workflows=list(WORKFLOWS)):
        try:
            await temporal.start_initiative(initiative)
            with pytest.raises(InitiativeUpdateRefusedError, match="does not apply"):
                await temporal.send_trigger(
                    _PROGRAMME,
                    initiative.initiative,
                    OperatorTrigger(trigger=OperatorTriggerType.RESUME, operator="integration"),
                )
        finally:
            await _terminate(temporal, initiative)


async def test_pause_resume_and_stop_are_recorded_then_applied() -> None:
    """Needs the whole container (the ledger database): runs under make verify."""
    container = configure_container()
    await initialize_all_services()
    try:
        temporal = container.get(TemporalClientService)
        initiative = _initiative()
        async with Worker(
            temporal.client,
            task_queue=temporal.task_queue,
            workflows=list(WORKFLOWS),
            activities=list(activity_handlers(container).values()),
        ):
            await temporal.start_initiative(initiative)
            for trigger, state in (
                (OperatorTriggerType.PAUSE, WorkflowStateType.PAUSED),
                (OperatorTriggerType.RESUME, WorkflowStateType.RUNNING),
                (OperatorTriggerType.STOP, WorkflowStateType.STOPPED),
            ):
                position = await temporal.send_trigger(
                    _PROGRAMME,
                    initiative.initiative,
                    OperatorTrigger(trigger=trigger, operator="integration"),
                )
                assert position.state is state
    finally:
        await close_all_services()
        reset_container()
