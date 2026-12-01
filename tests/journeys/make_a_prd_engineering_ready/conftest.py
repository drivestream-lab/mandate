"""Fixtures for the readiness journeys: the stack, a throwaway database and the board user."""

from collections.abc import AsyncIterator

import pytest

from src.infra_services.github_repository_access_service import GitHubRepositoryAccessService
from tests.journeys.journey_support import AppCredentials, repository_access_as_the_test_app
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
