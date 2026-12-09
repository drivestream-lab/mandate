"""A worker for the initiative workflow on the existing Temporal server with a unique task queue,
without the database, for integration tests of the tool call's path: a workflow with no open step
answers a handoff itself, so no activity runs."""

import uuid
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from temporalio.worker import Worker

from src.configs.base_settings import BaseSettings
from src.infra_services.temporal_client_service import TemporalClientService
from src.workflows.workflow_registry import WORKFLOWS


@asynccontextmanager
async def live_handoff(
    directory: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncGenerator[TemporalClientService]:
    monkeypatch.setenv("TEMPORAL_TASK_QUEUE", f"mandate-integration-{uuid.uuid4().hex[:8]}")
    monkeypatch.setenv("DESK_ROOT", str(directory / "desks"))
    BaseSettings.clear_instances()
    temporal = TemporalClientService()
    await temporal.initialize()
    try:
        async with Worker(
            temporal.client, task_queue=temporal.task_queue, workflows=list(WORKFLOWS)
        ):
            yield temporal
    finally:
        await temporal.close()
