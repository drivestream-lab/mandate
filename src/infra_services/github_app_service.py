"""GitHub App clients, one per role (forge, gate, read, held), ported from the earlier build.

Each client mints its installation token in this process from its App's key (ADR-005), caches it
until five minutes before expiry, and never reads a person's token or a CLI login: an empty or
failed token stops the work (ER-13). Every call names a repo, and a repo outside
GITHUB_SANDBOX_REPOS is refused before any request. The read role never writes.
"""

import base64
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Final

import httpx
import jwt
from injector import inject
from pydantic import JsonValue, TypeAdapter, ValidationError

from src.configs.github_settings import GitHubSettings
from src.engine.github.token_rules import assertion_claims, token_is_fresh
from src.infra_services.base_infra_service import BaseInfraService
from src.models.github_models import (
    CompareFile,
    Comparison,
    GitCommit,
    GitHubAppRoleType,
    GitObject,
    GitRef,
    InstallationRepositories,
    InstallationToken,
    PullRequest,
    Repository,
)

_ACCEPT: Final = "application/vnd.github+json"
_API_VERSION: Final = "2022-11-28"
_PAGE_SIZE: Final = 100
_FILE_MODE: Final = "100644"

JsonBody = dict[str, JsonValue]


class GitHubError(RuntimeError):
    """GitHub refused a call or answered in a shape Mandate does not know."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class EmptyTokenError(GitHubError):
    """An App answered without a token; Mandate stops rather than act as anyone else."""


class RepositoryNotAllowedError(GitHubError):
    """The repo is not one of the sandbox repos Mandate's Apps may act on."""


class ReadOnlyRoleError(GitHubError):
    """The read App was asked to write."""


class GitHubAppClient:
    """One App's client. Built by GitHubAppService; holds no person's credential."""

    def __init__(
        self,
        role: GitHubAppRoleType,
        app_dir: Path,
        settings: GitHubSettings,
        http: httpx.AsyncClient,
    ) -> None:
        self.role = role
        self._app_dir = app_dir
        self._settings = settings
        self._http = http
        self._token: InstallationToken | None = None

    # Token

    async def token(self) -> str:
        """A fresh installation token, minted in process; empty stops."""
        if self._token is None or not token_is_fresh(datetime.now(UTC), self._token.expires_at):
            self._token = await self._mint()
        return self._token.token.get_secret_value()

    async def _mint(self) -> InstallationToken:
        app_id = self._credential("github-app-id")
        installation = self._credential("github-app-installation-id")
        key = next(self._app_dir.glob("*.pem")).read_text(encoding="utf-8")
        assertion = jwt.encode(assertion_claims(app_id, int(time.time())), key, algorithm="RS256")
        response = await self._http.post(
            f"/app/installations/{installation}/access_tokens",
            headers={"Authorization": f"Bearer {assertion}", "Accept": _ACCEPT},
        )
        self._raise_for_status("POST", "access_tokens", response)
        minted = self._parse(InstallationToken, "access_tokens", response)
        if not minted.token.get_secret_value().strip():
            raise EmptyTokenError(f"the {self.role} App returned an empty token; stopping")
        return minted

    async def permissions(self) -> dict[str, str]:
        """The installation's permissions, as GitHub grants them with its token."""
        await self.token()
        assert self._token is not None
        return dict(self._token.permissions)

    def _credential(self, name: str) -> str:
        return (self._app_dir / name).read_text(encoding="utf-8").strip()

    # Reads

    async def installation_repositories(self) -> list[Repository]:
        """Every repo the installation reaches, all pages."""
        found: list[Repository] = []
        page = 1
        while True:
            response = await self._call(
                "GET",
                "/installation/repositories",
                params={"per_page": str(_PAGE_SIZE), "page": str(page)},
            )
            listing = self._parse(InstallationRepositories, "installation/repositories", response)
            found.extend(listing.repositories)
            if len(found) >= listing.total_count or not listing.repositories:
                return found
            page += 1

    async def repository(self, repo: str) -> Repository:
        return self._parse(Repository, repo, await self._call("GET", self._repo_path(repo)))

    async def branch_ref(self, repo: str, branch: str) -> GitRef | None:
        path = f"{self._repo_path(repo)}/git/ref/heads/{branch}"
        response = await self._call("GET", path, allow_missing=True)
        if response.status_code == 404:
            return None
        return self._parse(GitRef, path, response)

    async def open_pull_requests(self, repo: str, head_branch: str) -> list[PullRequest]:
        path = f"{self._repo_path(repo)}/pulls"
        response = await self._call(
            "GET", path, params={"state": "open", "head": f"{self._settings.owner}:{head_branch}"}
        )
        return self._parse(list[PullRequest], path, response)

    # Writes (every role but read)

    async def create_branch(self, repo: str, branch: str, sha: str) -> GitRef:
        self._require_writer()
        path = f"{self._repo_path(repo)}/git/refs"
        response = await self._call("POST", path, body={"ref": f"refs/heads/{branch}", "sha": sha})
        return self._parse(GitRef, path, response)

    async def delete_branch(self, repo: str, branch: str) -> None:
        self._require_writer()
        await self._call("DELETE", f"{self._repo_path(repo)}/git/refs/heads/{branch}")

    async def commit_files(
        self,
        repo: str,
        branch: str,
        parent: str,
        written: dict[str, bytes],
        deleted: list[str],
        message: str,
    ) -> str:
        """One commit on the branch, from `parent`, through the Git Data API: a blob per written
        file, a tree on the parent's, the commit, then a fast-forward of the branch (never a
        force). Returns the commit's sha."""
        self._require_writer()
        base = self._repo_path(repo)
        parent_commit = self._parse(
            GitCommit, base, await self._call("GET", f"{base}/git/commits/{parent}")
        )
        entries: list[JsonValue] = []
        for path, content in sorted(written.items()):
            blob = self._parse(
                GitObject,
                base,
                await self._call(
                    "POST",
                    f"{base}/git/blobs",
                    body={"content": base64.b64encode(content).decode(), "encoding": "base64"},
                ),
            )
            entries.append({"path": path, "mode": _FILE_MODE, "type": "blob", "sha": blob.sha})
        for path in sorted(deleted):
            entries.append({"path": path, "mode": _FILE_MODE, "type": "blob", "sha": None})
        tree = self._parse(
            GitObject,
            base,
            await self._call(
                "POST",
                f"{base}/git/trees",
                body={"base_tree": parent_commit.tree.sha, "tree": entries},
            ),
        )
        commit = self._parse(
            GitObject,
            base,
            await self._call(
                "POST",
                f"{base}/git/commits",
                body={"message": message, "tree": tree.sha, "parents": [parent]},
            ),
        )
        await self._call(
            "PATCH", f"{base}/git/refs/heads/{branch}", body={"sha": commit.sha, "force": False}
        )
        return commit.sha

    async def create_pull_request(
        self, repo: str, head: str, base_branch: str, title: str, body: str, draft: bool
    ) -> PullRequest:
        self._require_writer()
        path = f"{self._repo_path(repo)}/pulls"
        response = await self._call(
            "POST",
            path,
            body={"title": title, "head": head, "base": base_branch, "body": body, "draft": draft},
        )
        return self._parse(PullRequest, path, response)

    async def compare_files(self, repo: str, base: str, head: str) -> list[CompareFile]:
        path = f"{self._repo_path(repo)}/compare/{base}...{head}"
        return self._parse(Comparison, path, await self._call("GET", path)).files

    # Transport

    def _require_writer(self) -> None:
        if self.role is GitHubAppRoleType.READ:
            raise ReadOnlyRoleError("the read App never writes")

    def _repo_path(self, repo: str) -> str:
        if repo not in self._settings.allowed_repos():
            raise RepositoryNotAllowedError(f"{repo} is not a sandbox repo Mandate may act on")
        return f"/repos/{self._settings.owner}/{repo}"

    async def _call(
        self,
        method: str,
        path: str,
        params: dict[str, str] | None = None,
        body: JsonBody | None = None,
        allow_missing: bool = False,
    ) -> httpx.Response:
        headers = {
            "Authorization": f"Bearer {await self.token()}",
            "Accept": _ACCEPT,
            "X-GitHub-Api-Version": _API_VERSION,
        }
        response = await self._http.request(method, path, params=params, json=body, headers=headers)
        if not (allow_missing and response.status_code == 404):
            self._raise_for_status(method, path, response)
        return response

    @staticmethod
    def _raise_for_status(method: str, path: str, response: httpx.Response) -> None:
        if response.is_error:
            raise GitHubError(
                f"{method} {path} answered {response.status_code}: {response.text[:300]}",
                response.status_code,
            )

    @staticmethod
    def _parse[T](shape: type[T], path: str, response: httpx.Response) -> T:
        try:
            return TypeAdapter(shape).validate_json(response.content)
        except ValidationError as error:
            raise GitHubError(f"{path} answered an unknown shape: {error}") from error


class GitHubAppService(BaseInfraService):
    """Holds the four App clients; on start each mints a token, so a bad key stops the start."""

    @inject
    def __init__(self) -> None:
        self._settings = GitHubSettings.get_instance()
        self._http: httpx.AsyncClient | None = None
        self._clients: dict[GitHubAppRoleType, GitHubAppClient] = {}

    def client(self, role: GitHubAppRoleType) -> GitHubAppClient:
        if role not in self._clients:
            raise GitHubError("GitHubAppService is not open")
        return self._clients[role]

    async def initialize(self) -> None:
        self._http = httpx.AsyncClient(
            base_url=self._settings.api_url, timeout=self._settings.request_timeout_seconds
        )
        directories = {
            GitHubAppRoleType.FORGE: self._settings.forge_app_dir,
            GitHubAppRoleType.GATE: self._settings.gate_app_dir,
            GitHubAppRoleType.READ: self._settings.read_app_dir,
            GitHubAppRoleType.HELD: self._settings.held_app_dir,
        }
        self._clients = {
            role: GitHubAppClient(role, directory, self._settings, self._http)
            for role, directory in directories.items()
        }
        for app in self._clients.values():
            await app.token()

    async def close(self) -> None:
        self._clients = {}
        if self._http is not None:
            await self._http.aclose()
            self._http = None

    async def health_check(self) -> bool:
        try:
            for app in self._clients.values():
                await app.token()
        except (GitHubError, httpx.HTTPError):
            return False
        return bool(self._clients)
