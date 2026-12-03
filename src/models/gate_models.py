"""Gate models: the brief a gate shows, the gate classes, and a call sealed for a gate."""

from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from src.models.ledger_models import EvidenceReference

_NON_BLANK = r"\S"


class GateClassType(StrEnum):
    """The kinds of gate a brief is written for."""

    INTENT = "intent"
    DESIGN = "design"
    VERIFICATION = "verification"
    HOUSEKEEPING = "housekeeping"


BLIND_FIRST_GATES = frozenset({GateClassType.INTENT, GateClassType.DESIGN})
"""Gates where the deciding role's call stays out of the brief until the holder has signed."""


class UntrustedSourceType(StrEnum):
    """Where content from outside the programme was found."""

    ISSUE_TEXT = "issue_text"
    COMMENT = "comment"
    CODE = "code"
    COMMIT_MESSAGE = "commit_message"
    AGENT_OUTPUT = "agent_output"


class UntrustedItem(BaseModel):
    """Content written by an account outside the programme.

    It travels with its mark, the raw text exactly as written, and any summary derived from it
    (which carries the mark too). Nothing reads instructions out of it.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    mark: Literal["untrusted"] = "untrusted"
    source: UntrustedSourceType
    author: str = Field(min_length=1)
    reference: str = Field(min_length=1, description="Where it lives, such as an issue URL")
    raw: str
    summary: str | None = None

    @field_validator("author", "reference")
    @classmethod
    def _single_line_and_inert(cls, value: str) -> str:
        if any(ord(char) < 32 or ord(char) == 127 or char in "\u2028\u2029" for char in value):
            raise ValueError("must be one line with no control characters")
        return value


class AuthoredText(BaseModel):
    """Text as read from GitHub with the account that wrote it, before anyone decides if it is
    from outside the programme. The author is the GitHub account of the issue, comment or pull
    request, never a name inside the text or a commit's author field."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    source: UntrustedSourceType
    author: str = Field(min_length=1)
    reference: str = Field(min_length=1)
    text: str


class CodeFile(BaseModel):
    """One changed file of a pull request; `patch` is None where GitHub shows none (binary, or
    too large)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    filename: str = Field(min_length=1)
    patch: str | None = None


class UnreadContent(BaseModel):
    """Something that could not be read or was left out, and whose it is (the account, or
    `(not read)` when the account is unknown). It is stated in the brief, never dropped."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    source: UntrustedSourceType
    account: str = Field(min_length=1)
    reference: str = Field(min_length=1)
    what: str = Field(min_length=1)


class GitHubContent(BaseModel):
    """Everything read from GitHub for a gate before deciding what is outside.

    `code_accounts` are the GitHub accounts behind a pull request's code: its own account and
    the author and committer account of every commit (`ghost` for a null account). The code is
    outside when any of them is."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    texts: tuple[AuthoredText, ...] = ()
    files: tuple[CodeFile, ...] = ()
    code_accounts: tuple[str, ...] = ()
    code_reference: str | None = None
    unread: tuple[UnreadContent, ...] = ()


class OutsideContentRequest(BaseModel):
    """Which GitHub content a gate's brief should be checked for outside text, and who counts as
    inside. An empty `role_logins` means everything is outside."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    repo: str = Field(min_length=1)
    issue_number: int | None = Field(default=None, gt=0)
    pull_number: int | None = Field(default=None, gt=0)
    role_logins: tuple[str, ...] = ()


class BriefOption(BaseModel):
    """One option put to the holder, with what choosing it would change."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    option_id: str = Field(min_length=1, pattern=_NON_BLANK)
    description: str = Field(min_length=1, pattern=_NON_BLANK)
    impact: str = Field(min_length=1, pattern=_NON_BLANK)


class GateBrief(BaseModel):
    """What a gate's brief says, before any deciding-role call is considered."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    gate_class: GateClassType
    title: str = Field(min_length=1, pattern=_NON_BLANK)
    what_is_decided: str = Field(min_length=1, pattern=_NON_BLANK)
    options: tuple[BriefOption, ...] = Field(min_length=1)
    recommendation: str = Field(min_length=1, description="The option_id the author recommends")
    recommendation_reason: str = Field(min_length=1, pattern=_NON_BLANK)
    head_sha: str = Field(pattern=r"^[0-9a-f]{40}$", description="The commit the evidence is for")
    evidence: tuple[EvidenceReference, ...]
    after_signoff: str = Field(min_length=1, pattern=_NON_BLANK)
    untrusted: tuple[UntrustedItem, ...] = ()

    def for_deciding_role(self) -> "RoleBrief":
        """The brief as the deciding role may see it: no recommendation, no reason for it."""
        return RoleBrief(
            gate_class=self.gate_class,
            title=self.title,
            what_is_decided=self.what_is_decided,
            options=self.options,
            head_sha=self.head_sha,
            evidence=self.evidence,
            after_signoff=self.after_signoff,
            untrusted=self.untrusted,
        )

    @model_validator(mode="after")
    def _recommendation_is_an_option(self) -> "GateBrief":
        ids = [option.option_id for option in self.options]
        if len(set(ids)) != len(ids):
            raise ValueError("an option appears more than once")
        if self.recommendation not in ids:
            raise ValueError("the recommendation is not one of the options")
        return self


class RoleBrief(BaseModel):
    """What the deciding role is shown: the gate's content without the author's recommendation.

    The role makes its own blind call, so neither the recommended option nor the author's
    reason for it reaches it.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    gate_class: GateClassType
    title: str
    what_is_decided: str
    options: tuple[BriefOption, ...]
    head_sha: str
    evidence: tuple[EvidenceReference, ...]
    after_signoff: str
    untrusted: tuple[UntrustedItem, ...] = ()


class PullRequestRef(BaseModel):
    """The pull request a brief is posted on."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    repo: str = Field(min_length=1, description="The repository name, without its owner")
    number: int = Field(gt=0)

    def qualified(self, owner: str) -> str:
        """owner/name, folded to lower case as GitHub compares it."""
        return f"{owner}/{self.repo}".casefold()

    def key(self, owner: str) -> str:
        """The pull request as one string: owner/name#number."""
        return f"{self.qualified(owner)}#{self.number}"


class SealedCall(BaseModel):
    """Which gate's call was sealed, and the hash of the sealing entry. The call itself is in
    the ledger entry, never here."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    gate_id: UUID
    sealed_entry_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class OpenedGate(BaseModel):
    """A gate that has been opened: its id, the sealed call and where the brief was posted."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    gate_id: UUID
    sealed: SealedCall
    brief_body: str
