"""Fixtures for the assignment watch and issue copy journeys: the stack, a programme whose meta repo holds the role
cards, real GitHub access, and the people and agents that hire into roles."""

from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from src.business_services.programmes.programme_from_meta_service import ProgrammeFromMetaService
from src.infra_services.github_repository_access_service import GitHubRepositoryAccessService
from src.infra_services.paperclip_service import PaperclipService
from src.models.programme_models import Programme
from tests.journeys.hire_a_role.conftest import (
    agent_host,
    app_postgres,
    board_user,
    desk,
    mandate_identity,
    paperclip,
    throwaway_database,
)
from tests.journeys.onboard_a_programme.conftest import role_agents
from tests.journeys.journey_support import (
    SANDBOX_REPOS,
    AppCredentials,
    RunNamespace,
    SandboxGitHub,
    at_sandbox_pin,
    repository_access_as_the_test_app,
)
from tests.journeys.assignment_watch.support import META_REPO, commit_role_cards

__all__ = [
    "agent_host",
    "app_postgres",
    "board_user",
    "desk",
    "mandate_identity",
    "paperclip",
    "role_agents",
    "throwaway_database",
]

_FIXTURE = Path(__file__).resolve().parents[2] / "fixtures" / "onboard_a_programme"


@pytest.fixture(scope="session")
def meta_commit(
    test_app_credentials: AppCredentials,
    run_namespace: RunNamespace,
    sandbox_github: SandboxGitHub,
) -> str:
    """A run-branch commit of the meta repo with the programme configuration and every role card."""
    config = at_sandbox_pin(
        (_FIXTURE / "sandbox_meta_config" / "programme.yaml").read_bytes(),
        test_app_credentials.installation_token(SANDBOX_REPOS),
    )
    return commit_role_cards(test_app_credentials, run_namespace, config)


@pytest.fixture
async def repository_access(
    test_app_credentials: AppCredentials,
) -> AsyncIterator[GitHubRepositoryAccessService]:
    async with repository_access_as_the_test_app(test_app_credentials) as access:
        yield access


@pytest.fixture
async def programme(
    paperclip: PaperclipService,
    repository_access: GitHubRepositoryAccessService,
    meta_commit: str,
    role_agents: tuple[str, ...],
) -> Programme:
    return await ProgrammeFromMetaService(paperclip, repository_access).create_programme(
        META_REPO, meta_commit
    )
