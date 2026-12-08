"""REVIEWERS models: the parsed file, what was read from GitHub for it, and the scope that lets
a role agent's recorded decision count."""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


_NON_BLANK = r"\S"


class ReviewerModeType(StrEnum):
    """Whether a line decides the merge or is only recorded."""

    BLOCKING = "blocking"
    ADVISORY = "advisory"


class ReviewerEntry(BaseModel):
    """One REVIEWERS line: a path pattern, one owner, a mode and an optional threshold."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    line: int = Field(ge=1)
    path: str = Field(min_length=1)
    owner: str = Field(min_length=2, description="@org/team or @login, as written")
    mode: ReviewerModeType
    threshold: int | None = Field(default=None, ge=1)

    @property
    def team_slug(self) -> str | None:
        """The team slug of an @org/team owner, lower case; None for an @login owner."""
        return self.owner.split("/", 1)[1].lower() if "/" in self.owner else None

    @property
    def needed(self) -> int:
        return self.threshold or 1


class RepositoryFile(BaseModel):
    """A path at a commit: what kind of entry it is, its blob and its bytes."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: str
    blob_sha: str
    content: bytes


class ChangedFiles(BaseModel):
    """The paths a pull request changes, renames and deletions included; `complete` is False
    unless the listing reached the count GitHub reports for the pull request."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    paths: tuple[str, ...]
    complete: bool


class Account(BaseModel):
    """A GitHub account by its numeric id, which a rename does not change."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    account_id: int = Field(ge=1)
    login: str = Field(min_length=1)


class CommitFact(BaseModel):
    """A commit's author, committer and message as GitHub resolved them. A None account that is
    not an App carrier is an identity GitHub could not resolve."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    author: Account | None
    committer: Account | None
    author_is_app: bool = False
    committer_is_app: bool = False
    message: str


class Authorship(BaseModel):
    """The opener and every commit of a pull request; `complete` is False when the commit list
    is shorter than GitHub says it is."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    opener: Account | None
    opener_is_app: bool = False
    commits: tuple[CommitFact, ...]
    complete: bool


class AuthorSet(BaseModel):
    """Who produced the change: accounts by id, role agents by id; `unresolved` names an
    identity that could not be resolved, which fails a blocking path closed."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    account_ids: frozenset[int]
    agent_ids: frozenset[str]
    unresolved: str | None = None
