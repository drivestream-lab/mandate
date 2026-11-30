"""Journey: the production container builds the step runner, and the gate poll is a Temporal
schedule that lives outside any work item's run and is not doubled by a restart.

Real Temporal and Postgres; settings come from the environment as in a deployment.
"""

from datetime import timedelta
from pathlib import Path

import pytest
from injector import Injector
from temporalio.client import Client, ScheduleActionStartWorkflow
from temporalio.contrib.pydantic import pydantic_data_converter

from src.business_services.runner.step_runner_service import StepRunnerService
from src.business_services.runner.walking_skeleton_runner_service import (
    WalkingSkeletonRunnerService,
)
from src.configs.base_settings import BaseSettings
from src.di.modules.business_services_module import BusinessServicesModule
from src.di.modules.config_module import ConfigModule
from src.di.modules.infra_module import InfraModule
from src.di.modules.repository_module import RepositoryModule
from src.di.modules.runner_module import RunnerModule
from src.engine.workflows.step_workflow import GatePollingWorkflow
from src.worker_main import poll_schedule_id, start_poll_schedules
from tests.contract.paperclip.paperclip_stack import MandateIdentity
from tests.journeys.journey_support import AppCredentials, StackAddresses

pytestmark = [pytest.mark.req("REQ-21"), pytest.mark.req("REQ-90")]


def test_the_production_container_builds_the_step_runner(
    monkeypatch: pytest.MonkeyPatch,
    database: str,
    mandate_identity: MandateIdentity,
    test_app_credentials: AppCredentials,
) -> None:
    folder: Path = test_app_credentials.private_key_path.parent
    for name, value in {
        "PAPERCLIP_BASE_URL": mandate_identity.base_url,
        "PAPERCLIP_COMPANY_ID": mandate_identity.company_id,
        "PAPERCLIP_AGENT_ID": mandate_identity.agent_id,
        "PAPERCLIP_TOKEN_FILE": str(mandate_identity.token_file),
        "GITHUB_APP_APP_ID_FILE": str(folder / "github-app-id"),
        "GITHUB_APP_INSTALLATION_ID_FILE": str(folder / "github-app-installation-id"),
        "GITHUB_APP_PRIVATE_KEY_FILE": str(test_app_credentials.private_key_path),
        "RUNNER_HIRING_HOLDERS": '["board-user"]',
    }.items():
        monkeypatch.setenv(name, value)
    BaseSettings.clear_instances()
    try:
        container = Injector(
            [
                ConfigModule(),
                InfraModule(),
                RepositoryModule(),
                BusinessServicesModule(),
                RunnerModule(),
            ]
        )

        steps = container.get(StepRunnerService)

        assert steps is container.get(StepRunnerService)
        assert isinstance(container.get(WalkingSkeletonRunnerService), WalkingSkeletonRunnerService)
    finally:
        BaseSettings.clear_instances()


async def test_the_gate_poll_is_one_schedule_outside_any_run_and_a_restart_keeps_it_one(
    journey_stack: StackAddresses,
) -> None:
    client = await Client.connect(
        journey_stack.temporal_address, data_converter=pydantic_data_converter
    )
    issue = "issue-polled-by-schedule"
    schedule_id = poll_schedule_id(issue)

    await start_poll_schedules(client, "poll-queue", (issue,), timedelta(minutes=5))
    await start_poll_schedules(client, "poll-queue", (issue,), timedelta(minutes=10))
    handle = client.get_schedule_handle(schedule_id)
    try:
        described = await handle.describe()
        listed = [s.id async for s in await client.list_schedules() if s.id == schedule_id]

        action = described.schedule.action
        assert isinstance(action, ScheduleActionStartWorkflow)
        assert action.workflow == GatePollingWorkflow.__name__
        assert action.task_queue == "poll-queue"
        assert [i.every for i in described.schedule.spec.intervals] == [timedelta(minutes=10)]
        assert listed == [schedule_id]
    finally:
        await handle.delete()
