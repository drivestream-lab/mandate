"""Fixtures for the lane journeys: Mandate's services over the real stack, a Temporal worker that
runs the production LaneWorkflow, and the scripted agents hired into the roles of the lane."""

import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path

import pytest_asyncio
from temporalio import activity
from temporalio.client import Client
from temporalio.contrib.pydantic import pydantic_data_converter
from temporalio.worker import Worker
from temporalio.worker.workflow_sandbox import SandboxedWorkflowRunner, SandboxRestrictions

from src.business_services.lane.decision_service import DecisionService
from src.business_services.lane.forge_service import ForgeService
from src.business_services.lane.lane_service import LaneService
from src.business_services.lane.output_service import AgentOutputService
from src.business_services.lane.pin_service import LanePinService
from src.business_services.lane.prd_gate_service import PrdGateService
from src.business_services.lane.step_service import StepService
from src.business_services.gates.sealed_call_service import SealedCallService
from src.business_services.ledger.ledger_append_service import LedgerAppendService
from src.business_services.release.merge_service import MergeService
from src.business_services.readiness.readiness_facts_service import ReadinessFactsService
from src.business_services.roles.role_service import HIRE_OPTION
from src.configs.github_app_settings import GitHubAppSettings
from src.configs.lane_settings import LaneSettings
from src.database.postgres.repository.ledger.ledger_repository import LedgerRepository
from src.database.postgres.repository.runner.work_item_repository import WorkItemRepository
from src.engine.workflows.lane_workflow import LaneWorkflow
from src.infra_services.github_app_service import GitHubAppService
from src.infra_services.github_forge_service import GitHubForgeService
from src.infra_services.github_repository_access_service import GitHubRepositoryAccessService
from src.infra_services.paperclip_service import PaperclipService
from src.infra_services.postgres_service import PostgresService
from src.models.assignment_watch_models import AssignmentWatchWiring
from src.models.programme_models import Programme
from src.models.workflow_activity_models import (
    ActivityNameType,
    LaneBlockResult,
    LaneIntakeInput,
    LaneReleasedResult,
    LaneRunInput,
    LaneStateInput,
    LaneStateResult,
    ActivityOutput,
)
from tests.journeys.assignment_watch.conftest import (
    agent_host,
    app_postgres,
    board_user,
    desk,
    mandate_identity,
    meta_commit,
    paperclip,
    programme,
    repository_access,
    role_agents,
    throwaway_database,
)
from tests.journeys.assignment_watch.support import META_REPO, decide_hire
from tests.journeys.hire_a_role.support import role_service
from tests.journeys.journey_support import (
    AppCredentials,
    RunNamespace,
    SandboxGitHub,
    StackAddresses,
    forge_secrets_folder,
)
from tests.journeys.sign_a_gate.conftest import BoardUser, github_app
from tests.journeys.sign_a_gate.support import STAMP, Services
from tests.journeys.test_agents.conftest import AgentDesk
from tests.journeys.walk_the_pm_lane.cleanup import revert_prds

__all__ = [
    "agent_host",
    "app_postgres",
    "board_user",
    "desk",
    "github_app",
    "mandate_identity",
    "meta_commit",
    "paperclip",
    "programme",
    "repository_access",
    "role_agents",
    "throwaway_database",
]

TASK_QUEUE_PREFIX = "lane-journey-"


class JourneyRoster:
    """Which hired scripted agent plays each role and stance: the journey's own roster."""

    def __init__(self, agents: dict[tuple[str, str], str]) -> None:
        self._agents = agents

    async def agent_id(self, programme: str, role: str, stance: str) -> str:
        return self._agents[(role, stance)]


class Lane:
    """Everything a lane journey drives: the service, its pieces, the Temporal client and worker."""

    def board_comment(self, issue_id: str, text: str) -> None:
        """A person at the board comments on an issue."""
        self.desk.comment(issue_id, text)

    def __init__(
        self,
        service: LaneService,
        settings: LaneSettings,
        services: Services,
        client: Client,
        queue: str,
        programme_slug: str,
        agents: dict[tuple[str, str], str],
        forge_github: GitHubForgeService,
        postgres: PostgresService,
        items: WorkItemRepository,
        paperclip: PaperclipService,
        desk: AgentDesk,
        steps: StepService,
    ) -> None:
        self.desk = desk
        self.steps = steps
        self.started: list[str] = []
        self.items = items
        self.paperclip = paperclip
        self.service = service
        self.settings = settings
        self.services = services
        self.client = client
        self.queue = queue
        self.slug = programme_slug
        self.agents = agents
        self.forge_github = forge_github
        self.postgres = postgres


@pytest_asyncio.fixture
async def forge_github() -> AsyncIterator[GitHubForgeService]:
    folder = forge_secrets_folder(Path.home())
    keys = sorted(folder.glob("*.pem"))
    settings = GitHubAppSettings(
        app_id_file=folder / "github-app-id",
        installation_id_file=folder / "github-app-installation-id",
        private_key_file=keys[0],
    )
    from tests.journeys.journey_support import signer_secrets_folder

    signer = signer_secrets_folder(Path.home())
    signer_settings = GitHubAppSettings(
        app_id_file=signer / "github-app-id",
        installation_id_file=signer / "github-app-installation-id",
        private_key_file=sorted(signer.glob("*.pem"))[0],
    )
    service = GitHubForgeService(settings, signer_settings)
    await service.initialize()
    try:
        yield service
    finally:
        await service.close()


def _activities(service: LaneService) -> list[Callable[..., Awaitable[ActivityOutput]]]:
    @activity.defn(name=ActivityNameType.LANE_INTAKE.value)
    async def intake(payload: LaneIntakeInput) -> LaneStateResult:
        state = await service.intake(
            payload.work_item_id, payload.programme, payload.request, payload.meta_repo
        )
        return LaneStateResult(state=state)

    @activity.defn(name=ActivityNameType.LANE_BEGIN_BLOCK.value)
    async def begin(payload: LaneStateInput) -> LaneBlockResult:
        return LaneBlockResult(plan=await service.begin_block(payload.state))

    @activity.defn(name=ActivityNameType.LANE_RUN_BLOCK.value)
    async def run(payload: LaneRunInput) -> LaneStateResult:
        return LaneStateResult(state=await service.run_block(payload.plan))

    @activity.defn(name=ActivityNameType.LANE_HOLD_RELEASED.value)
    async def released(payload: LaneStateInput) -> LaneReleasedResult:
        return LaneReleasedResult(released=await service.hold_released(payload.state))

    @activity.defn(name=ActivityNameType.LANE_RESUME.value)
    async def resume(payload: LaneStateInput) -> LaneStateResult:
        return LaneStateResult(state=await service.resume(payload.state))

    return [intake, begin, run, released, resume]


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


async def build_lane(
    challenger_env: dict[str, str],
    postgres: PostgresService,
    paperclip: PaperclipService,
    github_app: GitHubAppService,
    forge_github: GitHubForgeService,
    repository_access: GitHubRepositoryAccessService,
    programme: Programme,
    desk: AgentDesk,
    board_user: BoardUser,
    journey_stack: StackAddresses,
    run_namespace: RunNamespace,
    sandbox_github: SandboxGitHub,
    test_app_credentials: AppCredentials,
) -> AsyncIterator[Lane]:
    services = Services(postgres)
    items = WorkItemRepository()
    slug = programme.config.programme_slug
    agents: dict[tuple[str, str], str] = {}
    for role, stance, script, env in (
        ("product-manager", "builder", "lane_pm.py", {}),
        ("product-manager", "challenger", "lane_pm.py", challenger_env),
        ("intent-decider", "decider", "lane_decider.py", {"DECIDER_MODE": "lane"}),
    ):
        agent = _hired(desk, f"lane {role} {stance} {sorted(env.items())}", script, env)
        chosen = await decide_hire(
            services, programme, role, agent, desk, paperclip, board_user, HIRE_OPTION
        )
        assert chosen == HIRE_OPTION
        agents[(role, stance)] = agent
    settings = LaneSettings(
        human_window_seconds=6,
        answer_timeout_seconds=120,
        step_timeout_seconds=240,
        poll_seconds=1.0,
        branch_prefix=run_namespace.prefix,
        stamp_models=("scripted",),
    )
    wiring = AssignmentWatchWiring(stamp=STAMP, holders=frozenset({board_user.user_id}))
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
        settings,
    )
    forge = ForgeService(forge_github)
    facts = ReadinessFactsService(ledger)
    merges = MergeService(services.check, ledger)
    gate = PrdGateService(github_app, forge_github, forge, decisions, facts, merges, ledger)
    service = LaneService(
        paperclip,
        LanePinService(repository_access),
        decisions,
        steps,
        forge,
        forge_github,
        github_app,
        gate,
        JourneyRoster(agents),
        ledger,
        postgres,
        items,
        wiring,
        settings,
    )
    client = await Client.connect(
        journey_stack.temporal_address, data_converter=pydantic_data_converter
    )
    built = Lane(
        service, settings, services, client, f"{TASK_QUEUE_PREFIX}{uuid.uuid4().hex[:8]}",
        slug, agents, forge_github, postgres, items, paperclip, desk, steps,
    )  # fmt: skip
    try:
        yield built
    finally:
        # What the walk merged is taken back out of develop through the gate, never pushed.
        initiatives = [i for i in built.started if i]
        if initiatives:
            await revert_prds(
                initiatives, forge_github, github_app, services, sandbox_github, run_namespace,
                test_app_credentials.installation_token((META_REPO,)),
            )  # fmt: skip


@pytest_asyncio.fixture
async def lane(
    postgres: PostgresService,
    paperclip: PaperclipService,
    github_app: GitHubAppService,
    forge_github: GitHubForgeService,
    repository_access: GitHubRepositoryAccessService,
    programme: Programme,
    desk: AgentDesk,
    board_user: BoardUser,
    journey_stack: StackAddresses,
    run_namespace: RunNamespace,
    sandbox_github: SandboxGitHub,
    test_app_credentials: AppCredentials,
) -> AsyncIterator[Lane]:
    """The lane as the product manager of the pinned skills works it."""
    async for built in build_lane(
        {}, postgres, paperclip, github_app, forge_github, repository_access, programme,
        desk, board_user, journey_stack, run_namespace, sandbox_github, test_app_credentials,
    ):  # fmt: skip
        yield built


@pytest_asyncio.fixture
async def stuck_lane(
    postgres: PostgresService,
    paperclip: PaperclipService,
    github_app: GitHubAppService,
    forge_github: GitHubForgeService,
    repository_access: GitHubRepositoryAccessService,
    programme: Programme,
    desk: AgentDesk,
    board_user: BoardUser,
    journey_stack: StackAddresses,
    run_namespace: RunNamespace,
    sandbox_github: SandboxGitHub,
    test_app_credentials: AppCredentials,
) -> AsyncIterator[Lane]:
    """The same lane with a challenger that always needs input: readiness never settles."""
    async for built in build_lane(
        {"READINESS": "stuck"}, postgres, paperclip, github_app, forge_github,
        repository_access, programme, desk, board_user, journey_stack, run_namespace,
        sandbox_github, test_app_credentials,
    ):  # fmt: skip
        yield built


_HIRED: dict[tuple[str, str], str] = {}


def _hired(desk: AgentDesk, name: str, script: str, env: dict[str, str]) -> str:
    """One scripted agent per name for the whole run: hiring one per test starves Paperclip."""
    key = (desk.identity.company_id, name)
    if key not in _HIRED:
        _HIRED[key] = desk.hire(name, script, env)
    return _HIRED[key]
