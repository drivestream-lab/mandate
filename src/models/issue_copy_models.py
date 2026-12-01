"""Issue copy models: a work item as the GitHub issue that mirrors it, one way."""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

_NON_BLANK = r"\S"
_PLAIN_ID = r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$"


class IssueStateType(StrEnum):
    """Where a work item stands, derived from what happened and never set by hand."""

    PLANNED = "planned"
    IN_PROGRESS = "in-progress"
    IN_REVIEW = "in-review"
    DONE = "done"
    STOPPED = "stopped"


class IssueCopyItem(BaseModel):
    """What the issue copy of one work item shows. The match key is initiative and id together."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    initiative: str = Field(pattern=_PLAIN_ID, description="The initiative the item belongs to")
    item_id: str = Field(pattern=_PLAIN_ID, description="The work item id within the initiative")
    title: str = Field(min_length=1, max_length=240, pattern=_NON_BLANK)
    kind: str | None = Field(
        default=None, min_length=1, description="A kind the contract names, when one is known"
    )
    attributes: tuple[str, ...] = Field(default=(), description="Attributes the contract names")
    gate: str | None = Field(default=None, description="The gate label the item is waiting on")
    hold: bool = Field(default=False, description="Whether the item carries the hold label")
    state: IssueStateType

    @property
    def key(self) -> str:
        return f"{self.initiative}/{self.item_id}"


class IssueSnapshot(BaseModel):
    """An issue as GitHub holds it."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    number: int
    title: str
    body: str
    open: bool
    labels: frozenset[str]
    author: str
    url: str


class IssueWrite(BaseModel):
    """What an issue should say after a sync."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    title: str
    body: str
    labels: frozenset[str]
    open: bool


class IssueCopy(BaseModel):
    """The outcome of one sync."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    repo: str
    number: int
    url: str
    created: bool = Field(description="True only when this call made the issue")
    updated: bool = Field(description="True when GitHub was changed to match Mandate")
