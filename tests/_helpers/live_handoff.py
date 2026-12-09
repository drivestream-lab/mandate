"""Builds the handoff path from its real services, without the database, for integration tests:
the GitHub Apps, desks in a temporary folder, the pinned check.py, and a worker on the existing
Temporal server with a unique task queue."""

import uuid
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from temporalio.worker import Worker

from src.activities.handoff_activities import HandoffActivities
from src.business_services.handoff.step_check_service import StepCheckService
from src.configs.base_settings import BaseSettings
from src.infra_services.check_runner_service import CheckRunnerService
from src.infra_services.desk_service import DeskService
from src.infra_services.github_app_service import GitHubAppService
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
    github = GitHubAppService()
    desks = DeskService()
    await temporal.initialize()
    await github.initialize()
    await desks.initialize()
    handoff = HandoffActivities(StepCheckService(desks, CheckRunnerService(), github))
    try:
        async with Worker(
            temporal.client,
            task_queue=temporal.task_queue,
            workflows=list(WORKFLOWS),
            activities=[handoff.run_step_check],
        ):
            yield temporal
    finally:
        await github.close()
        await temporal.close()
