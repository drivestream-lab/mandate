"""Fixtures for the readiness journeys: the stack, a throwaway database and the board user."""

from collections.abc import AsyncIterator

import pytest

from src.infra_services.github_repository_access_service import GitHubRepositoryAccessService
from src.infra_services.paperclip_service import PaperclipService
from src.infra_services.postgres_service import PostgresService
from tests.journeys.journey_support import (
    AppCredentials,
    RunNamespace,
    repository_access_as_the_test_app,
)
from tests.journeys.make_a_prd_engineering_ready.support import Stage, open_stage
from tests.journeys.sign_a_gate.conftest import (
    BoardUser,
    author_token,
    github_app,
    mandate_token,
    sandbox_desk,
    signer_token,
)
from tests.journeys.test_agents.conftest import AgentDesk
from tests.journeys.hire_a_role.conftest import (
    agent_host,
    app_postgres,
    board_user,
    desk,
    mandate_identity,
    paperclip,
    throwaway_database,
)

__all__ = [
    "agent_host",
    "author_token",
    "github_app",
    "mandate_token",
    "sandbox_desk",
    "signer_token",
    "app_postgres",
    "board_user",
    "desk",
    "mandate_identity",
    "paperclip",
    "throwaway_database",
]


@pytest.fixture
async def repository_access(
    test_app_credentials: AppCredentials,
) -> AsyncIterator[GitHubRepositoryAccessService]:
    async with repository_access_as_the_test_app(test_app_credentials) as access:
        yield access


@pytest.fixture
async def stage(
    postgres: PostgresService,
    paperclip: PaperclipService,
    desk: AgentDesk,
    board_user: BoardUser,
    repository_access: GitHubRepositoryAccessService,
    test_app_credentials: AppCredentials,
    run_namespace: RunNamespace,
) -> Stage:
    """A readiness stage on the real stack, its PRD and outputs committed to a sandbox branch."""
    return await open_stage(
        postgres,
        paperclip,
        desk,
        board_user,
        repository_access,
        test_app_credentials,
        run_namespace,
    )
