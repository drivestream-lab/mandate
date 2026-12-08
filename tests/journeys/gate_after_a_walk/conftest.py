"""Fixtures for the gate journeys: one real work item walked to the prd gate and left there.

The walk is the lane's own (scripted agents, real Paperclip, Temporal, Postgres and the sandbox
meta repo); the decider escalates the sign decision, so the pull request is open and unsigned and
the journey signs it with `MergeGateService`. The builder App's token (environment
`MANDATE_JOURNEY_AUTHOR_TOKEN`, minted by the swarm script) plays the people and the other login
that act on the pull request; a missing token fails the run at once.
"""

import os
from collections.abc import AsyncIterator

import pytest
import pytest_asyncio

from src.infra_services.github_app_service import GitHubAppService
from src.infra_services.github_forge_service import GitHubForgeService
from src.infra_services.github_repository_access_service import GitHubRepositoryAccessService
from src.infra_services.paperclip_service import PaperclipService
from src.infra_services.postgres_service import PostgresService
from src.models.programme_models import Programme
from tests.contract.paperclip.paperclip_stack import MandateIdentity
from tests.journeys.gate_after_a_walk.gate_walk import GateWalk, walk_to_the_gate
from tests.journeys.journey_support import (
    SANDBOX_REPOS,
    AppCredentials,
    RunNamespace,
    SandboxGitHub,
    StackAddresses,
)
from tests.journeys.sign_a_gate.conftest import BoardUser
from tests.journeys.test_agents.conftest import AgentDesk
from tests.journeys.walk_the_pm_lane.conftest import (
    agent_host,
    app_postgres,
    board_user,
    build_lane,
    desk,
    forge_github,
    github_app,
    mandate_identity,
    meta_commit,
    paperclip,
    programme,
    repository_access,
    role_agents,
    throwaway_database,
)

__all__ = [
    "agent_host",
    "app_postgres",
    "board_user",
    "desk",
    "forge_github",
    "github_app",
    "mandate_identity",
    "meta_commit",
    "paperclip",
    "programme",
    "repository_access",
    "role_agents",
    "throwaway_database",
]


@pytest.fixture
def builder_token() -> str:
    value = os.environ.get("MANDATE_JOURNEY_AUTHOR_TOKEN", "").strip()
    if not value:
        pytest.fail(
            "MANDATE_JOURNEY_AUTHOR_TOKEN is not set: run the journey under the swarm role that "
            "supplies it (see tests/journeys/README.md)",
            pytrace=False,
        )
    return value


@pytest_asyncio.fixture
async def gate_walk(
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
    builder_token: str,
) -> AsyncIterator[GateWalk]:
    """A work item at its prd gate: the pull request open on the sandbox meta repo, unsigned."""
    async for built in build_lane(
        {}, postgres, paperclip, github_app, forge_github, repository_access, programme,
        desk, board_user, journey_stack, run_namespace, sandbox_github, test_app_credentials,
        mandate_identity, decider_mode="escalate_first_visit",
    ):  # fmt: skip
        walk = await walk_to_the_gate(
            built, github_app, repository_access,
            test_app_credentials.installation_token(SANDBOX_REPOS), builder_token, builder_token,
        )  # fmt: skip
        try:
            yield walk
        finally:
            walk.pull.close_extra()
