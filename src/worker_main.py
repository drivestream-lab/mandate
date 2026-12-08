"""Temporal worker entrypoint: the registry of business-service activities.

Each ActivityNameType value maps to the activity that serves it. An activity resolves its
business service from the container when it runs and passes the payload through; a unit test
keeps the enum and the registry in step. `build_worker` registers the workflows and wraps each
registered handler as a Temporal activity under its name.
"""

import asyncio
import functools
from collections.abc import Awaitable, Callable
from datetime import timedelta

from temporalio import activity
from temporalio.client import (
    Client,
    Schedule,
    ScheduleActionStartWorkflow,
    ScheduleAlreadyRunningError,
    ScheduleIntervalSpec,
    ScheduleOverlapPolicy,
    SchedulePolicy,
    ScheduleSpec,
    ScheduleUpdate,
)
from temporalio.contrib.pydantic import pydantic_data_converter
from temporalio.worker import Worker
from temporalio.worker.workflow_sandbox import SandboxedWorkflowRunner, SandboxRestrictions

from src.engine.fleet.desk_rules import DeskBusyError
from src.business_services.fleet.coordinator_binding_service import CoordinatorBindingService
from src.business_services.lane.lane_service import LaneService
from src.business_services.runner.assignment_watch_service import AssignmentWatchService
from src.configs.runner_settings import RunnerSettings
from src.di.dependency_container import (
    close_all_services,
    configure_container,
    get_container,
    initialize_all_services,
    provide_service,
)
from src.di.wiring import WiringScopeType, check_app_permissions, verify_wiring
from src.engine.workflows.assignment_watch_workflow import AssignmentWatchWorkflow
from src.engine.workflows.lane_workflow import LaneWorkflow
from src.infra_services.activity_heartbeat import with_heartbeat
from src.infra_services.github_app_service import GitHubAppService
from src.infra_services.github_forge_service import GitHubForgeService
from src.infra_services.paperclip_provisioning_service import PaperclipProvisioningService
from src.infra_services.paperclip_service import PaperclipService
from src.models.workflow_activity_models import (
    ActivityInput,
    ActivityNameType,
    ActivityOutput,
    AssignmentWatchInput,
    AssignmentWatchResult,
    LaneBlockResult,
    LaneFailInput,
    LaneFailResult,
    LaneIntakeInput,
    LaneReleasedResult,
    LaneRunInput,
    LaneStateInput,
    LaneStateResult,
)

ActivityHandler = Callable[..., Awaitable[ActivityOutput]]
"""An activity takes its own input model (one argument) and returns its own output model."""


async def sweep_step_assignments(payload: AssignmentWatchInput) -> AssignmentWatchResult:
    return AssignmentWatchResult(report=await provide_service(AssignmentWatchService).sweep())


async def lane_intake(payload: LaneIntakeInput) -> LaneStateResult:
    state = await with_heartbeat(
        provide_service(LaneService).intake(
            payload.work_item_id, payload.programme, payload.request, payload.meta_repo
        )
    )
    return LaneStateResult(state=state)


async def lane_begin_block(payload: LaneStateInput) -> LaneBlockResult:
    return LaneBlockResult(plan=await provide_service(LaneService).begin_block(payload.state))


async def lane_run_block(payload: LaneRunInput) -> LaneStateResult:
    try:
        state = await with_heartbeat(provide_service(LaneService).run_block(payload.plan))
    except DeskBusyError as busy:
        return LaneStateResult(state=payload.plan.state, desk_busy=str(busy) or "desk busy")
    return LaneStateResult(state=state)


async def lane_fail(payload: LaneFailInput) -> LaneFailResult:
    await provide_service(LaneService).fail(payload.work_item_id, payload.reason)
    return LaneFailResult()


async def lane_hold_released(payload: LaneStateInput) -> LaneReleasedResult:
    return LaneReleasedResult(
        released=await provide_service(LaneService).hold_released(payload.state)
    )


async def lane_resume(payload: LaneStateInput) -> LaneStateResult:
    return LaneStateResult(state=await provide_service(LaneService).resume(payload.state))


ACTIVITY_REGISTRY: dict[ActivityNameType, ActivityHandler] = {
    ActivityNameType.SWEEP_STEP_ASSIGNMENTS: sweep_step_assignments,
    ActivityNameType.LANE_INTAKE: lane_intake,
    ActivityNameType.LANE_BEGIN_BLOCK: lane_begin_block,
    ActivityNameType.LANE_RUN_BLOCK: lane_run_block,
    ActivityNameType.LANE_HOLD_RELEASED: lane_hold_released,
    ActivityNameType.LANE_RESUME: lane_resume,
    ActivityNameType.LANE_FAIL: lane_fail,
}


def registered_activity_names() -> frozenset[ActivityNameType]:
    """Names the worker registers an activity for."""
    return frozenset(ACTIVITY_REGISTRY)


def _activity(name: ActivityNameType, handler: ActivityHandler) -> ActivityHandler:
    """The handler as a Temporal activity under its name; a copy, so a worker can be built again."""

    @functools.wraps(handler)
    async def call(payload: ActivityInput) -> ActivityOutput:
        return await handler(payload)

    return activity.defn(name=name.value)(call)


def build_worker(client: Client, task_queue: str) -> Worker:
    """A worker for the workflow and every registered activity, each under its own name."""
    return Worker(
        client,
        task_queue=task_queue,
        workflows=[AssignmentWatchWorkflow, LaneWorkflow],
        workflow_runner=SandboxedWorkflowRunner(
            restrictions=SandboxRestrictions.default.with_passthrough_modules("pydantic")
        ),
        activities=[_activity(name, handler) for name, handler in ACTIVITY_REGISTRY.items()],
    )


ASSIGNMENT_WATCH_SCHEDULE_ID = "watch-step-assignments"


async def start_assignment_watch(client: Client, task_queue: str, every: timedelta) -> None:
    """Make sure one schedule sweeps the assignments every interval, outside any work item's run."""
    schedule = Schedule(
        action=ScheduleActionStartWorkflow(
            AssignmentWatchWorkflow.run,
            AssignmentWatchInput(),
            id=f"{ASSIGNMENT_WATCH_SCHEDULE_ID}-run",
            task_queue=task_queue,
        ),
        spec=ScheduleSpec(intervals=[ScheduleIntervalSpec(every=every)]),
        policy=SchedulePolicy(overlap=ScheduleOverlapPolicy.SKIP),
    )
    try:
        await client.create_schedule(ASSIGNMENT_WATCH_SCHEDULE_ID, schedule)
    except ScheduleAlreadyRunningError:
        await client.get_schedule_handle(ASSIGNMENT_WATCH_SCHEDULE_ID).update(
            lambda _: ScheduleUpdate(schedule=schedule)
        )


async def run_worker() -> None:
    """The worker entry point: start the assignment-watch schedule, then serve its workflow and activity."""
    settings = RunnerSettings.get_instance()
    verify_wiring(configure_container(), WiringScopeType.WORKER)
    await initialize_all_services()
    clients = (
        provide_service(PaperclipService),
        provide_service(PaperclipProvisioningService),
        provide_service(GitHubAppService),
        provide_service(GitHubForgeService),
    )
    for service in clients:
        await service.initialize()
    await check_app_permissions(get_container(), WiringScopeType.WORKER)
    try:
        client = await Client.connect(
            settings.temporal_address,
            namespace=settings.temporal_namespace,
            data_converter=pydantic_data_converter,
        )
        await start_assignment_watch(
            client,
            settings.task_queue,
            timedelta(seconds=settings.assignment_watch_interval_seconds),
        )
        paperclip = provide_service(PaperclipService)
        binding = (
            None
            if paperclip.is_initialised
            else asyncio.create_task(provide_service(CoordinatorBindingService).run())
        )
        try:
            async with build_worker(client, settings.task_queue):
                await asyncio.Event().wait()
        finally:
            if binding is not None:
                binding.cancel()
    finally:
        for service in reversed(clients):
            await service.close()
        await close_all_services()


if __name__ == "__main__":
    asyncio.run(run_worker())
