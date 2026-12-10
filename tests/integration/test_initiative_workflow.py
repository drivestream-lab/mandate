"""The initiative workflow on the existing Temporal server (ADR-003). Settings from .env.verify.

Each test runs its own worker on a unique task queue in the configured namespace and terminates
its workflow at the end. A handoff runs the pinned check.py on a desk of the sandbox meta repo
(read App, nothing pushed). The trigger that is recorded needs the ledger database (POSTGRES_*).
"""

import uuid
from collections.abc import AsyncGenerator
from pathlib import Path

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
    InitiativeWorkflowNotFoundError,
    TemporalClientService,
)
from src.models.workflow_models import (
    InitiativeInput,
    OperatorTrigger,
    OperatorTriggerType,
    ToolCall,
    WorkflowStateType,
)
from src.models.tool_models import HandoffRefusalType, HandoffStatusType
from src.workflows.initiative_workflow import WORKFLOW_PATCHES
from src.workflows.workflow_registry import WORKFLOWS
from tests._helpers.live_handoff import live_handoff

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
        owner="drivestream-lab",
        meta_repo="mandate-sandbox-meta",
        base_branch="develop",
    )


async def _terminate(temporal: TemporalClientService, initiative: InitiativeInput) -> None:
    handle = temporal.client.get_workflow_handle(
        initiative_workflow_id(initiative.programme, initiative.initiative)
    )
    await handle.terminate(reason="integration test cleanup")


@pytest.mark.req("HND-02")
async def test_a_handoff_is_refused_without_an_open_step_and_never_starts_a_workflow(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    initiative = _initiative()
    async with live_handoff(tmp_path, monkeypatch) as temporal:
        call = ToolCall(
            tool="handoff",
            initiative=initiative.initiative,
            step="write-outline",
            handoff_path=f"docs/outline/{initiative.initiative}.md",
            agent_id="agent-1",
            issue_id="issue-1",
        )
        with pytest.raises(InitiativeWorkflowNotFoundError):
            await temporal.send_tool_call(initiative, call)
        await temporal.start_initiative(initiative)
        try:
            answer = await temporal.send_tool_call(initiative, call)
            assert answer.status is HandoffStatusType.REFUSED
            assert answer.refusal is HandoffRefusalType.NOT_ENTITLED
            position = await temporal.position(_PROGRAMME, initiative.initiative)
            assert position.state is WorkflowStateType.RUNNING
            assert position.tool_calls == 1 and position.open_step is None
            assert position.workflow_version == len(WORKFLOW_PATCHES)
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
