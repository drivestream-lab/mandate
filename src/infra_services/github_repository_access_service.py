"""Reads programme repositories through Mandate's GitHub App client.

The seam the programme services use: a file's text at a ref, the commit a ref names, and whether
a repository can be read. Every failure becomes a RepositoryAccessError carrying GitHub's answer.
"""

from injector import inject

from src.business_services.programmes.programme_from_meta_service import RepositoryAccessError
from src.infra_services.base_infra_service import BaseInfraService
from src.infra_services.github_app_service import GitHubAppService, GitHubError


class GitHubRepositoryAccessService(BaseInfraService):
    """RepositoryAccess backed by GitHubAppService."""

    @inject
    def __init__(self, github: GitHubAppService) -> None:
        self._github = github

    async def initialize(self) -> None:
        """The GitHub client is initialised by its own owner."""

    async def close(self) -> None:
        """Nothing is held here."""

    async def health_check(self) -> bool:
        return await self._github.health_check()

    async def read_file(self, repo: str, path: str, ref: str) -> str:
        try:
            return await self._github.read_file_text(repo, path, ref)
        except GitHubError as error:
            raise RepositoryAccessError(f"{repo}/{path} at {ref}: {error}") from error

    async def resolve_commit(self, repo: str, ref: str) -> str:
        try:
            return await self._github.resolve_commit(repo, ref)
        except GitHubError as error:
            raise RepositoryAccessError(f"{repo}@{ref} cannot be resolved: {error}") from error

    async def check_access(self, repo: str) -> None:
        try:
            await self._github.read_repository(repo)
        except GitHubError as error:
            raise RepositoryAccessError(f"{repo}: {error}") from error

    async def read_submodule_commit(self, repo: str, path: str, ref: str) -> str:
        try:
            entry = await self._github.read_repository_file(repo, path, ref)
        except GitHubError as error:
            raise RepositoryAccessError(f"{repo}/{path} at {ref}: {error}") from error
        if entry.kind != "submodule":
            raise RepositoryAccessError(f"{repo}/{path} at {ref} is not a submodule")
        return entry.blob_sha
