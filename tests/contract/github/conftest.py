"""Fixtures for the GitHub contract tests: Mandate's repository access acting as the test App."""

from collections.abc import AsyncIterator

import pytest

from src.infra_services.github_repository_access_service import GitHubRepositoryAccessService
from tests.journeys.conftest import test_app_credentials as test_app_credentials
from tests.journeys.journey_support import AppCredentials, repository_access_as_the_test_app

__all__ = ["test_app_credentials"]


@pytest.fixture
async def repository_access(
    test_app_credentials: AppCredentials,
) -> AsyncIterator[GitHubRepositoryAccessService]:
    async with repository_access_as_the_test_app(test_app_credentials) as access:
        yield access
