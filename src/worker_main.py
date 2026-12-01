"""Temporal worker entrypoint: the registry of business-service activities.

Each ActivityNameType value maps to the activity that serves it. An activity resolves its
business service from the container when it runs and passes the payload through; a unit test
keeps the enum and the registry in step. `build_worker` registers the workflows and wraps each
registered handler as a Temporal activity under its name.
"""

import asyncio
import functools
import sys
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

from src.business_services.runner.assignment_watch_service import AssignmentWatchService
from src.business_services.runner.step_runner_service import StepRunnerService
from src.business_services.runner.walking_skeleton_runner_service import (
    WalkingSkeletonRunnerService,
)
from src.configs.runner_settings import RunnerSettings
from src.di.dependency_container import (
    close_all_services,
    configure_container,
    initialize_all_services,
    provide_service,
)
from src.di.wiring import WiringError, verify_wiring
from src.infra_services.attestation_service import AttestationService
from src.infra_services.github_app_service import GitHubAppService
from src.infra_services.paperclip_service import PaperclipService
from src.engine.workflows.step_workflow import (
    AssignmentWatchWorkflow,
    GatePollingWorkflow,
    StepWorkflow,
)
from src.engine.workflows.walking_skeleton_workflow import WalkingSkeletonWorkflow
from src.models.workflow_activity_models import (
    ActivityInput,
    ActivityNameType,
    ActivityOutput,
    AssignmentWatchInput,
    AssignmentWatchResult,
    CheckedGate,
    FileWorkItemInput,
    FinishStepInput,
    OpenStepInput,
    ResumeStepInput,
    StartStepInput,
    StepFinished,
    StepOpened,
    StopWorkItemInput,
    WorkItemStarted,
    WorkItemStopped,
    GateOpened,
    GateSettled,
    L0Refusal,
    RecheckResult,
    SeedReport,
    SkeletonGateInput,
    SkeletonStageInput,
    SkeletonStepInput,
    SweepResult,
    WorkItemFiled,
)

ActivityHandler = Callable[..., Awaitable[ActivityOutput]]
"""An activity takes its own input model (one argument) and returns its own output model."""


def _runner() -> WalkingSkeletonRunnerService:
    return provide_service(WalkingSkeletonRunnerService)


def _steps() -> StepRunnerService:
    return provide_service(StepRunnerService)


async def start_work_item(payload: StartStepInput) -> WorkItemStarted:
    return await _steps().start_work_item(
        payload.programme, payload.work_item_id, payload.entrypoint
    )


async def resume_work_item(payload: ResumeStepInput) -> WorkItemStarted:
    return await _steps().resume_work_item(payload.programme, payload.work_item_id, payload.node)


async def open_step(payload: OpenStepInput) -> StepOpened:
    return await _steps().open_step(
        payload.programme, payload.work_item_id, payload.node, payload.visit, payload.resume_run
    )


async def finish_step(payload: FinishStepInput) -> StepFinished:
    return await _steps().finish_step(
        payload.programme, payload.work_item_id, payload.visit, payload.result
    )


async def stop_work_item(payload: StopWorkItemInput) -> WorkItemStopped:
    return WorkItemStopped(
        stopped=await _steps().stop_for(payload.programme, payload.work_item_id, payload.request)
    )


async def sweep_step_assignments(payload: AssignmentWatchInput) -> AssignmentWatchResult:
    return AssignmentWatchResult(report=await provide_service(AssignmentWatchService).sweep())


async def file_work_item(payload: FileWorkItemInput) -> WorkItemFiled:
    return WorkItemFiled(issue_id=await _runner().file_work_item(payload.work_item))


async def seed_sweep_checkpoints(payload: SkeletonStepInput) -> SeedReport:
    return await _runner().seed_sweep_checkpoints(payload.issue_id)


async def open_gate(payload: SkeletonStageInput) -> GateOpened:
    return await _runner().open_gate(payload.issue_id, payload.stage)


async def check_unsigned_gate(payload: SkeletonStageInput) -> CheckedGate:
    return await _runner().check_unsigned_gate(payload.issue_id, payload.stage, payload.prd_gate_id)


async def settle_gate(payload: SkeletonGateInput) -> GateSettled:
    return await _runner().settle_gate(
        payload.issue_id, payload.stage, payload.gate_id, payload.prd_gate_id
    )


async def refuse_app_at_l0(payload: SkeletonStepInput) -> L0Refusal:
    return await _runner().refuse_app_at_l0(payload.issue_id)


async def recheck_open_gates(payload: SkeletonStepInput) -> RecheckResult:
    return await _runner().recheck_open_gates(payload.issue_id, payload.prd_gate_id)


async def sweep_governed_branches(payload: SkeletonStepInput) -> SweepResult:
    return await _runner().sweep_governed_branches(payload.issue_id)


ACTIVITY_REGISTRY: dict[ActivityNameType, ActivityHandler] = {
    ActivityNameType.FILE_WORK_ITEM: file_work_item,
    ActivityNameType.SEED_SWEEP_CHECKPOINTS: seed_sweep_checkpoints,
    ActivityNameType.OPEN_GATE: open_gate,
    ActivityNameType.CHECK_UNSIGNED_GATE: check_unsigned_gate,
    ActivityNameType.SETTLE_GATE: settle_gate,
    ActivityNameType.REFUSE_APP_AT_L0: refuse_app_at_l0,
    ActivityNameType.RECHECK_OPEN_GATES: recheck_open_gates,
    ActivityNameType.SWEEP_GOVERNED_BRANCHES: sweep_governed_branches,
    ActivityNameType.START_WORK_ITEM: start_work_item,
    ActivityNameType.RESUME_WORK_ITEM: resume_work_item,
    ActivityNameType.OPEN_STEP: open_step,
    ActivityNameType.FINISH_STEP: finish_step,
    ActivityNameType.STOP_WORK_ITEM: stop_work_item,
    ActivityNameType.SWEEP_STEP_ASSIGNMENTS: sweep_step_assignments,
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
    """A worker for the workflows and every registered activity, each under its own name."""
    return Worker(
        client,
        task_queue=task_queue,
        workflows=[
            WalkingSkeletonWorkflow,
            StepWorkflow,
            GatePollingWorkflow,
            AssignmentWatchWorkflow,
        ],
        workflow_runner=SandboxedWorkflowRunner(
            restrictions=SandboxRestrictions.default.with_passthrough_modules("pydantic")
        ),
        activities=[_activity(name, handler) for name, handler in ACTIVITY_REGISTRY.items()],
    )


def poll_schedule_id(issue_id: str) -> str:
    return f"poll-gates-{issue_id}"


async def start_poll_schedules(
    client: Client, task_queue: str, issue_ids: tuple[str, ...], every: timedelta
) -> None:
    """Make sure one schedule per polled issue runs the gate poll every interval, outside any run.

    A schedule that already exists is updated to the current interval, so a restart never doubles
    it; an overlapping run is skipped.
    """
    for issue_id in issue_ids:
        schedule_id = poll_schedule_id(issue_id)
        schedule = Schedule(
            action=ScheduleActionStartWorkflow(
                GatePollingWorkflow.run,
                SkeletonStepInput(issue_id=issue_id),
                id=f"{schedule_id}-run",
                task_queue=task_queue,
            ),
            spec=ScheduleSpec(intervals=[ScheduleIntervalSpec(every=every)]),
            policy=SchedulePolicy(overlap=ScheduleOverlapPolicy.SKIP),
        )
        try:
            await client.create_schedule(schedule_id, schedule)
        except ScheduleAlreadyRunningError:
            await client.get_schedule_handle(schedule_id).update(
                lambda _: ScheduleUpdate(schedule=schedule)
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
    """The worker entry point: start the poll schedules, then serve the workflows and activities."""
    settings = RunnerSettings.get_instance()
    verify_wiring(configure_container())
    await initialize_all_services()
    clients = (
        provide_service(PaperclipService),
        provide_service(GitHubAppService),
        provide_service(AttestationService),
    )
    for service in clients:
        await service.initialize()
    try:
        client = await Client.connect(
            settings.temporal_address, data_converter=pydantic_data_converter
        )
        await start_poll_schedules(
            client,
            settings.task_queue,
            settings.poll_issue_ids,
            timedelta(seconds=settings.poll_interval_seconds),
        )
        await start_assignment_watch(
            client,
            settings.task_queue,
            timedelta(seconds=settings.assignment_watch_interval_seconds),
        )
        async with build_worker(client, settings.task_queue):
            await asyncio.Event().wait()
    finally:
        for service in reversed(clients):
            await service.close()
        await close_all_services()


if __name__ == "__main__":
    try:
        asyncio.run(run_worker())
    except WiringError as refusal:
        sys.exit(f"worker refuses to start: {refusal}")
