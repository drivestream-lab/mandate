"""Putting the lane's services together the way the container does, over this run's real clients,
and a Temporal worker for the production LaneWorkflow. Shared by the fixtures and by the worker
process the restart journey kills."""

import tempfile
from collections.abc import Awaitable, Callable, Mapping
from pathlib import Path

from temporalio import activity
from temporalio.client import Client
from temporalio.worker import Worker
from temporalio.worker.workflow_sandbox import SandboxedWorkflowRunner, SandboxRestrictions

from src.engine.fleet.desk_rules import DeskBusyError
from src.business_services.gates.sealed_call_service import SealedCallService
from src.business_services.lane.decision_service import DecisionService
from src.business_services.lane.forge_service import ForgeService
from src.configs.desk_settings import DeskSettings
from src.infra_services.desk_service import DeskService
from src.infra_services.pin_scripts_service import SubprocessPinScripts
from src.infra_services.pin_tree_service import PinTreeService
from src.business_services.lane.lane_service import LaneService
from src.business_services.lane.output_service import AgentOutputService
from src.business_services.lane.pin_service import LanePinService
from src.business_services.lane.prd_gate_service import PrdGateService
from src.business_services.lane.step_service import StepService
from src.business_services.ledger.ledger_append_service import LedgerAppendService
from src.business_services.gates.gate_decision_check_service import GateDecisionCheckService
from src.business_services.gates.gate_facts_reader import GateFactsReader
from src.business_services.gates.gate_item_service import GateItemService
from src.business_services.gates.merge_gate_service import MergeGateService
from src.infra_services.gate_checkout_service import GateCheckoutService
from src.configs.lane_settings import LaneSettings
from src.database.postgres.repository.ledger.ledger_repository import LedgerRepository
from src.database.postgres.repository.runner.work_item_repository import WorkItemRepository
from src.engine.workflows.lane_workflow import LaneWorkflow
from src.infra_services.activity_heartbeat import with_heartbeat
from src.infra_services.github_app_service import GitHubAppService
from src.infra_services.github_forge_service import GitHubForgeService
from src.infra_services.github_repository_access_service import GitHubRepositoryAccessService
from src.infra_services.paperclip_provisioning_service import PaperclipProvisioningService
from src.infra_services.paperclip_service import PaperclipService
from src.infra_services.postgres_service import PostgresService
from src.models.assignment_watch_models import AssignmentWatchWiring
from src.models.workflow_activity_models import (
    ActivityNameType,
    ActivityOutput,
    LaneBlockResult,
    LaneFailInput,
    LaneFailResult,
    LaneIntakeInput,
    LaneReleasedResult,
    LaneRunInput,
    LaneStateInput,
    LaneStateResult,
)
from tests.journeys.hire_a_role.support import role_service
from src.engine.lane.lane_rules import LaneRefusedError
from tests.journeys.sign_a_gate.support import STAMP, Services


META_PROFILE = "meta-pm"
"""The pin's profile whose desk is the meta repo's (the sandbox meta repo is `meta-pm`)."""


class JourneyRoster:
    """Which hired scripted agent plays each role and stance: the journey's own roster."""

    def __init__(self, agents: dict[tuple[str, str], str]) -> None:
        self._agents = agents

    async def agent_id(self, programme: str, role: str, stance: str) -> str:
        found = self._agents.get((role, stance))
        if found is None:
            raise LaneRefusedError(f"the journey hired no {role} {stance}")
        return found


_AUTHORITY = Path(__file__).resolve().parents[3] / "policy" / "delivery-authority.yaml"


def journey_authority(approval: str = "window", on_failure: str = "rerun") -> Path:
    """Mandate's delivery-authority policy with only the merge approval changed, so a journey can
    walk the merge it tests (`window`: Mandate merges after the notice and its window; `person`:
    the walk waits for a person's merge). Everything else is the real policy."""
    text = _AUTHORITY.read_text("utf-8")
    assert "  approval: person\n" in text, "the policy's merge approval line moved"
    path = Path(tempfile.mkdtemp(prefix="lane-authority-")) / "delivery-authority.yaml"
    assert "  on_failure: rerun\n" in text, "the policy's failure route line moved"
    text = text.replace("  approval: person\n", f"  approval: {approval}\n")
    path.write_text(text.replace("  on_failure: rerun\n", f"  on_failure: {on_failure}\n"), "utf-8")
    return path


def journey_settings(
    approval: str = "window", on_failure: str = "rerun", times: Mapping[str, float] | None = None
) -> LaneSettings:
    """The journeys' lane settings; `times` overrides the step, block and desk times of one run."""
    return LaneSettings.model_validate(
        {
            "human_window_seconds": 6,
            "answer_timeout_seconds": 120,
            "step_timeout_seconds": 240,
            "poll_seconds": 1.0,
            "stamp_models": ("scripted",),
            "authority_policy_file": journey_authority(approval, on_failure),
            **(times or {}),
        }
    )


def gate_services(
    postgres: PostgresService,
    repository_access: GitHubRepositoryAccessService,
    forge: ForgeService,
    ledger: LedgerAppendService,
    pin_trees: PinTreeService,
) -> tuple[MergeGateService, GateDecisionCheckService]:
    """The merge gate and its check, built the way the worker builds them."""
    items = GateItemService(
        postgres, WorkItemRepository(), LanePinService(repository_access), LedgerRepository()
    )
    scripts, checkouts = SubprocessPinScripts(), GateCheckoutService()
    reader = GateFactsReader(scripts, pin_trees, checkouts)
    checks = GateDecisionCheckService(reader, ledger, items)
    merges = MergeGateService(scripts, pin_trees, checkouts, ledger, forge, checks, reader, items)
    return merges, checks


def assemble(
    postgres: PostgresService,
    paperclip: PaperclipService,
    github_app: GitHubAppService,
    forge_github: GitHubForgeService,
    repository_access: GitHubRepositoryAccessService,
    agents: dict[tuple[str, str], str],
    settings: LaneSettings,
    holders: frozenset[str],
    board: PaperclipProvisioningService,
    desk_root: Path,
    pin_tree: PinTreeService,
) -> tuple[LaneService, StepService, Services]:
    services = Services(postgres)
    wiring = AssignmentWatchWiring(stamp=STAMP, holders=holders)
    repository = LedgerRepository()
    ledger = LedgerAppendService(postgres, repository)
    decisions = DecisionService(
        paperclip, ledger, SealedCallService(postgres, ledger, repository), wiring, settings
    )
    steps = StepService(
        paperclip,
        ledger,
        role_service(services),
        AgentOutputService(paperclip, None),
        wiring,
        board,
        settings,
    )
    forge = ForgeService(forge_github)
    pins = LanePinService(repository_access)
    merges, _checks = gate_services(postgres, repository_access, forge, ledger, pin_tree)
    gate = PrdGateService(github_app, forge_github, decisions, merges, ledger)
    service = LaneService(
        paperclip,
        pins,
        decisions,
        steps,
        forge,
        forge_github,
        github_app,
        gate,
        JourneyRoster(agents),
        ledger,
        postgres,
        WorkItemRepository(),
        wiring,
        DeskService(DeskSettings(root=desk_root, meta_profile=META_PROFILE)),
        pin_tree,
        SubprocessPinScripts(),
        settings,
    )
    return service, steps, services


def _activities(service: LaneService) -> list[Callable[..., Awaitable[ActivityOutput]]]:
    @activity.defn(name=ActivityNameType.LANE_INTAKE.value)
    async def intake(payload: LaneIntakeInput) -> LaneStateResult:
        state = await with_heartbeat(
            service.intake(
                payload.work_item_id, payload.programme, payload.request, payload.meta_repo
            )
        )
        return LaneStateResult(state=state)

    @activity.defn(name=ActivityNameType.LANE_BEGIN_BLOCK.value)
    async def begin(payload: LaneStateInput) -> LaneBlockResult:
        return LaneBlockResult(plan=await service.begin_block(payload.state))

    @activity.defn(name=ActivityNameType.LANE_RUN_BLOCK.value)
    async def run(payload: LaneRunInput) -> LaneStateResult:
        try:
            state = await with_heartbeat(service.run_block(payload.plan))
        except DeskBusyError as busy:
            return LaneStateResult(state=payload.plan.state, desk_busy=str(busy) or "desk busy")
        return LaneStateResult(state=state)

    @activity.defn(name=ActivityNameType.LANE_HOLD_RELEASED.value)
    async def released(payload: LaneStateInput) -> LaneReleasedResult:
        return LaneReleasedResult(released=await service.hold_released(payload.state))

    @activity.defn(name=ActivityNameType.LANE_RESUME.value)
    async def resume(payload: LaneStateInput) -> LaneStateResult:
        return LaneStateResult(state=await service.resume(payload.state))

    @activity.defn(name=ActivityNameType.LANE_FAIL.value)
    async def fail(payload: LaneFailInput) -> LaneFailResult:
        await service.fail(payload.work_item_id, payload.reason)
        return LaneFailResult()

    return [intake, begin, run, released, resume, fail]


def make_worker(client: Client, queue: str, service: LaneService) -> Worker:
    """A worker for the production LaneWorkflow over this journey's service."""
    return Worker(
        client,
        task_queue=queue,
        workflows=[LaneWorkflow],
        workflow_runner=SandboxedWorkflowRunner(
            restrictions=SandboxRestrictions.default.with_passthrough_modules("pydantic")
        ),
        activities=_activities(service),
    )
