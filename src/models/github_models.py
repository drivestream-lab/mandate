"""GitHub shapes Mandate reads, and the App roles it acts as (ADR-005)."""

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, SecretStr


class GitHubAppRoleType(StrEnum):
    FORGE = "forge"
    GATE = "gate"
    READ = "read"
    HELD = "held"


class GitHubModel(BaseModel):
    model_config = ConfigDict(extra="ignore")


class InstallationToken(GitHubModel):
    token: SecretStr
    expires_at: datetime
    permissions: dict[str, str] = Field(default_factory=dict[str, str])


class Repository(GitHubModel):
    name: str
    default_branch: str


class InstallationRepositories(GitHubModel):
    total_count: int
    repositories: list[Repository]


class GitObject(GitHubModel):
    sha: str


class GitRef(GitHubModel):
    object: GitObject


class PullHead(GitHubModel):
    sha: str


class GitTreeRef(GitHubModel):
    sha: str


class GitCommit(GitHubModel):
    sha: str
    tree: GitTreeRef


class PullRequest(GitHubModel):
    number: int
    title: str
    head: PullHead
    html_url: str


class CompareFile(GitHubModel):
    filename: str
    status: str


class Comparison(GitHubModel):
    files: list[CompareFile]
