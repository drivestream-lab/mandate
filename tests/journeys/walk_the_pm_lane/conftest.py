"""Fixtures for the lane journeys: Mandate's services over the real stack, a Temporal worker that
runs the production LaneWorkflow, and the scripted agents hired into the roles of the lane."""

import tempfile
import uuid
from collections.abc import AsyncIterator, Mapping
from pathlib import Path

import pytest_asyncio
from temporalio.client import Client
from temporalio.contrib.pydantic import pydantic_data_converter

from src.infra_services.paperclip_provisioning_service import PaperclipProvisioningService
from src.configs.fleet_settings import FleetSettings
from src.business_services.lane.lane_service import LaneService
from src.business_services.lane.step_service import StepService
from src.business_services.roles.role_service import HIRE_OPTION
from src.configs.github_app_settings import GitHubAppSettings
from src.configs.lane_settings import LaneSettings
from src.configs.pin_tree_settings import PinTreeSettings
from src.infra_services.pin_tree_service import PinTreeService
from src.database.postgres.repository.runner.work_item_repository import WorkItemRepository
from src.infra_services.github_app_service import GitHubAppService
from src.infra_services.github_forge_service import GitHubForgeService
from src.infra_services.github_repository_access_service import GitHubRepositoryAccessService
from src.infra_services.paperclip_service import PaperclipService
from src.infra_services.postgres_service import PostgresService
from src.models.programme_models import Programme
from src.models.provisioning_models import CreateDeskProjectRequest, DeskWorkspaceRequest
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
from tests.journeys.journey_support import (
    AppCredentials,
    RunNamespace,
    SandboxGitHub,
    StackAddresses,
    forge_secrets_folder,
)
from tests.journeys.sign_a_gate.conftest import BoardUser, github_app
from tests.journeys.sign_a_gate.support import Services
from tests.journeys.test_agents.conftest import AgentDesk
from tests.contract.paperclip.conftest import settings_for
from tests.contract.paperclip.paperclip_stack import MandateIdentity
from tests.journeys.walk_the_pm_lane.assembly import assemble, journey_settings
from tests.journeys.walk_the_pm_lane.cleanup import delete_branches, revert_prds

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


MANDATE_PIN_REPO = "drivestream-lab/prayog-skills"
MANDATE_PIN_COMMIT = "7a1dd092ed75bf2535e961219ac2644601017855"  # prayog-skills v3.0.0-rc.7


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
        holders: frozenset[str],
        paperclip_settings: dict[str, str],
        temporal: str,
        desk_root: Path,
        pin_tree: PinTreeSettings,
        on_failure: str,
    ) -> None:
        self.pin_tree = pin_tree
        self.desk_root = desk_root
        self.holders = holders
        self.paperclip_settings = paperclip_settings
        self.temporal = temporal
        self.on_failure = on_failure
        self.desk = desk
        self.steps = steps
        self.started: list[str] = []
        self.branches: list[str] = []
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
    mandate_identity: MandateIdentity,
    on_failure: str = "rerun",
    times: Mapping[str, float] | None = None,
) -> AsyncIterator[Lane]:
    hiring = Services(postgres)
    items = WorkItemRepository()
    slug = programme.config.programme_slug
    agents: dict[tuple[str, str], str] = {}
    for role, stance, script, env in (
        ("product-manager", "builder", "lane_pm.py", {}),
        ("product-manager", "judge", "lane_pm.py", challenger_env),
        ("intent-decider", "decider", "lane_decider.py", {"DECIDER_MODE": "lane"}),
    ):
        agent = _hired(desk, f"lane {role} {stance} {sorted(env.items())}", script, env)
        chosen = await decide_hire(
            hiring, programme, role, agent, desk, paperclip, board_user, HIRE_OPTION
        )
        assert chosen == HIRE_OPTION
        agents[(role, stance)] = agent
    settings = journey_settings(on_failure=on_failure, times=times)
    # The stack's Paperclip, with Mandate's own key as the provisioner's (as the fleet journeys
    # do): recovery reads and resets the step agents' runs through it.
    board = PaperclipProvisioningService(
        FleetSettings(
            paperclip_base_url=mandate_identity.base_url,
            provisioner_key_file=mandate_identity.token_file,
            coordinator_keys_dir=Path(tempfile.mkdtemp(prefix="lane-coordinators-")),
            catalogue_commit="a" * 40,
        )
    )
    await board.initialize()  # recovers a failed run: clear its error, reset its session
    await _desk_project(board, mandate_identity, slug, journey_stack.desk_root)
    # Mandate's own pin settings (what PIN_TREE_REPO and PIN_TREE_COMMIT would hold): the rc.7
    # release. Never the sandbox meta repo's pin: an item pinned to another commit must stop.
    pin_settings = PinTreeSettings(
        repo=MANDATE_PIN_REPO, commit=MANDATE_PIN_COMMIT,
        cache_dir=Path(tempfile.gettempdir()) / "mandate-journey-pin-cache",
    )  # fmt: skip
    service, steps, services = assemble(
        postgres, paperclip, github_app, forge_github, repository_access, agents, settings,
        frozenset({board_user.user_id}), board, journey_stack.desk_root,
        PinTreeService(pin_settings),
    )  # fmt: skip
    client = await Client.connect(
        journey_stack.temporal_address, data_converter=pydantic_data_converter
    )
    built = Lane(
        service, settings, services, client, f"{TASK_QUEUE_PREFIX}{uuid.uuid4().hex[:8]}",
        slug, agents, forge_github, postgres, items, paperclip, desk, steps,
        frozenset({board_user.user_id}), settings_dict(mandate_identity), journey_stack.temporal_address,
        journey_stack.desk_root, pin_settings, on_failure,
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
        # The item's work branch is `{kind}/{id}`, no longer under the run's prefix: this run's
        # own items' branches are deleted, so a later run can mint the same id.
        delete_branches(built.branches, test_app_credentials.installation_token((META_REPO,)))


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
    mandate_identity: MandateIdentity,
) -> AsyncIterator[Lane]:
    """The lane as the product manager of the pinned skills works it."""
    async for built in build_lane(
        {}, postgres, paperclip, github_app, forge_github, repository_access, programme,
        desk, board_user, journey_stack, run_namespace, sandbox_github, test_app_credentials,
        mandate_identity,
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
    mandate_identity: MandateIdentity,
) -> AsyncIterator[Lane]:
    """The same lane with a challenger that writes the pin's exhausted-loop paper every time: the pin's
    check.py fails it each run, and the failures go back to the member until max-attempts."""
    async for built in build_lane(
        {"READINESS": "stuck"}, postgres, paperclip, github_app, forge_github,
        repository_access, programme, desk, board_user, journey_stack, run_namespace,
        sandbox_github, test_app_credentials, mandate_identity, on_failure="person",
    ):  # fmt: skip
        yield built


BUSY_TIMES: dict[str, float] = {
    "step_timeout_seconds": 90,
    "block_timeout_seconds": 100,
    "block_attempts": 1,
    "desk_margin_seconds": 5,
    "desk_retry_seconds": 2,
    "desk_retry_max_seconds": 4,
}
"""The busy-desk journeys' times: the longest wait is one 100 s block attempt plus 5 s."""


@pytest_asyncio.fixture
async def busy_lane(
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
    mandate_identity: MandateIdentity,
) -> AsyncIterator[Lane]:
    """The lane with short step, block and desk times, so a busy desk reaches its limit in the run."""
    async for built in build_lane(
        {}, postgres, paperclip, github_app, forge_github, repository_access, programme,
        desk, board_user, journey_stack, run_namespace, sandbox_github, test_app_credentials,
        mandate_identity, times=BUSY_TIMES,
    ):  # fmt: skip
        yield built


async def _desk_project(
    board: PaperclipProvisioningService, identity: MandateIdentity, slug: str, root: Path
) -> None:
    """The meta repo's desk project, as onboarding makes it: the step issues are filed under it, and
    its workspace is the desk folder the host and the Paperclip container share."""
    company = identity.company_id
    if META_REPO in {p.name for p in await board.desk_projects(company)}:
        return
    await board.create_desk_project(
        company,
        CreateDeskProjectRequest(
            name=META_REPO,
            description=f"The shared desk of {META_REPO} for {slug}",
            workspace=DeskWorkspaceRequest(
                name=META_REPO,
                cwd=str(root / slug / META_REPO),
                repo_url=f"https://github.com/drivestream-lab/{META_REPO}.git",
                repo_ref="develop",
            ),
        ),
    )


def settings_dict(identity: MandateIdentity) -> dict[str, str]:
    """Mandate's Paperclip settings for a worker process: addresses and a token file path."""
    settings = settings_for(identity)
    return {
        "base_url": settings.base_url,
        "company_id": settings.company_id,
        "agent_id": settings.agent_id,
        **({"project_id": settings.project_id} if settings.project_id else {}),
        "token_file": str(settings.token_file),
    }


_HIRED: dict[tuple[str, str], str] = {}


def _hired(desk: AgentDesk, name: str, script: str, env: dict[str, str]) -> str:
    """One scripted agent per name for the whole run: hiring one per test starves Paperclip."""
    key = (desk.identity.company_id, name)
    if key not in _HIRED:
        _HIRED[key] = desk.hire(name, script, env)
    return _HIRED[key]
