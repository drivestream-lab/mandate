"""The four App clients against GitHub and the sandbox repos (ADR-005). GITHUB_* from .env.verify.

The forge App's one write is a throwaway branch on the first sandbox repo, deleted at the end.
"""

import uuid
from collections.abc import AsyncGenerator

import pytest

from src.configs.base_settings import BaseSettings
from src.configs.github_settings import GitHubSettings
from src.infra_services.github_app_service import (
    GitHubAppService,
    ReadOnlyRoleError,
    RepositoryNotAllowedError,
)
from src.models.github_models import GitHubAppRoleType


@pytest.fixture
async def github() -> AsyncGenerator[GitHubAppService]:
    BaseSettings.clear_instances()
    service = GitHubAppService()
    await service.initialize()
    yield service
    await service.close()


def _sandbox_repo() -> str:
    return sorted(GitHubSettings.get_instance().allowed_repos())[0]


@pytest.mark.parametrize("role", list(GitHubAppRoleType))
async def test_each_role_mints_its_token_and_reaches_the_sandbox_repos(
    github: GitHubAppService, role: GitHubAppRoleType
) -> None:
    # An installation may reach more than the sandbox (the gate App's is org-wide today); Mandate's
    # own repo guard is what keeps every call on the sandbox repos.
    app = github.client(role)
    assert await app.token()
    reachable = {repo.name for repo in await app.installation_repositories()}
    assert GitHubSettings.get_instance().allowed_repos() <= reachable
    assert await github.health_check()


async def test_a_repo_outside_the_sandbox_is_refused_before_any_call(
    github: GitHubAppService,
) -> None:
    with pytest.raises(RepositoryNotAllowedError):
        await github.client(GitHubAppRoleType.READ).repository("mandate")


async def test_the_read_app_never_writes(github: GitHubAppService) -> None:
    with pytest.raises(ReadOnlyRoleError):
        await github.client(GitHubAppRoleType.READ).delete_branch(_sandbox_repo(), "develop")


async def test_the_forge_app_creates_and_deletes_a_branch(github: GitHubAppService) -> None:
    repo = _sandbox_repo()
    forge = github.client(GitHubAppRoleType.FORGE)
    default = await forge.repository(repo)
    head = await forge.branch_ref(repo, default.default_branch)
    assert head is not None
    branch = f"mandate-contract/{uuid.uuid4().hex[:8]}"
    try:
        created = await forge.create_branch(repo, branch, head.object.sha)
        assert created.object.sha == head.object.sha
        assert await forge.open_pull_requests(repo, branch) == []
    finally:
        await forge.delete_branch(repo, branch)
