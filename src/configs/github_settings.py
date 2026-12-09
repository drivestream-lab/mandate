"""GitHub settings (prefix GITHUB): where each App role's credential files are, never the values,
and the only repos Mandate's Apps may act on (ADR-005)."""

from pathlib import Path
from typing import Annotated, ClassVar

from pydantic import AfterValidator, Field, field_validator

from src.configs.base_settings import BaseSettings


class AppDirectoryError(ValueError):
    """An App directory is missing a credential file."""


def _app_directory(path: Path) -> Path:
    """An App directory holds github-app-id, github-app-installation-id and one private key."""
    for name in ("github-app-id", "github-app-installation-id"):
        file = path / name
        if not file.is_file() or not file.read_text(encoding="utf-8").strip():
            raise AppDirectoryError(f"{file} is missing or empty")
    if len(list(path.glob("*.pem"))) != 1:
        raise AppDirectoryError(f"{path} must hold exactly one private key (*.pem)")
    return path


AppDirectory = Annotated[Path, AfterValidator(_app_directory)]


class GitHubSettings(BaseSettings):
    PREFIX: ClassVar[str] = "GITHUB"

    owner: str = Field(min_length=1, description="The organisation the sandbox repos live in")
    sandbox_repos: str = Field(
        min_length=1, description="Comma-separated repos the Apps may act on, all mandate-sandbox*"
    )
    forge_app_dir: AppDirectory = Field(description="mandate-test-2: commits and pull requests")
    gate_app_dir: AppDirectory = Field(description="mandate-test: the gate")
    read_app_dir: AppDirectory = Field(description="mandate-test-3: agents' read-only reads")
    held_app_dir: AppDirectory = Field(description="mandate-test-4: an independent identity")
    api_url: str = Field(default="https://api.github.com")
    request_timeout_seconds: float = Field(default=30.0, gt=0)

    @field_validator("sandbox_repos")
    @classmethod
    def sandbox_only(cls, value: str) -> str:
        repos = [repo.strip() for repo in value.split(",") if repo.strip()]
        if not repos or any(not repo.startswith("mandate-sandbox") for repo in repos):
            raise ValueError("GITHUB_SANDBOX_REPOS may name mandate-sandbox repos only")
        return ",".join(repos)

    def allowed_repos(self) -> frozenset[str]:
        return frozenset(self.sandbox_repos.split(","))
