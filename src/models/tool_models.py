"""Mandate's MCP tools: who called (the gateway's forwarded headers), each tool's declaration with
its risk annotations and explicit gateway policy (HIR-03), and handoff's answer (HND-01)."""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class GatewayPolicyType(StrEnum):
    """The policy Mandate declares for a tool on Paperclip's gateway; registered in G3."""

    ALLOW = "allow"
    REQUIRE_APPROVAL = "require_approval"
    BLOCK = "block"


class ToolDeclaration(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    title: str
    description: str
    read_only: bool
    destructive: bool
    idempotent: bool
    open_world: bool
    gateway_policy: GatewayPolicyType


class CallerContext(BaseModel):
    """The x-paperclip-* headers the gateway forwards; trusted only behind the connector token."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    company_id: str | None = None
    agent_id: str | None = None
    issue_id: str | None = None
    run_id: str | None = None
    correlation_id: str | None = None
    gateway_session_id: str | None = None


class HandoffStatusType(StrEnum):
    ACCEPTED = "accepted"
    REFUSED = "refused"
    QUEUED = "queued"


class HandoffRefusalType(StrEnum):
    CHECK_FAILED = "check-failed"
    UNKNOWN_STEP = "unknown-step"
    HANDOFF_PATH_MISMATCH = "handoff-path-mismatch"
    UNKNOWN_INITIATIVE = "unknown-initiative"
    NOT_ENTITLED = "not-entitled"
    PATH_NOT_IN_PIN = "path-not-in-pin"
    MANIFEST_REFUSED = "manifest-refused"


class Finding(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    code: str
    message: str


class HandoffAnswer(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    status: HandoffStatusType
    refusal: HandoffRefusalType | None = None
    initiative: str
    step: str
    findings: list[Finding] = Field(default_factory=list[Finding])
    next_lines: list[str] = Field(default_factory=list[str])
    handoff_path: str | None = None


HANDOFF_TOOL = ToolDeclaration(
    name="handoff",
    title="Hand a finished step to Mandate",
    description=(
        "Hand your finished step to Mandate. Give the initiative id, the step (the workflow node "
        "you ran, for example write-outline) and the handoff path check.py printed (for example "
        "docs/outline/INIT-X.md), from the step issue you are assigned. Mandate re-runs check.py "
        "on the desk and answers status=accepted (Mandate commits your files, closes the step and "
        "opens the next: end your turn), or status=refused with a refusal type and findings to "
        "fix, or status=queued when the check cannot finish inside the tool timeout."
    ),
    read_only=False,
    destructive=False,
    idempotent=True,
    open_world=False,
    gateway_policy=GatewayPolicyType.ALLOW,
)


class AskStatusType(StrEnum):
    ASKED = "asked"
    REFUSED = "refused"


class AskRefusalType(StrEnum):
    NO_ASKING_STEP = "no-asking-step"
    NOT_THE_ASSIGNEE = "not-the-assignee"
    UNKNOWN_OWNER = "unknown-owner"
    OUTSIDE_INITIATIVE = "outside-initiative"


class AskAnswer(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    status: AskStatusType
    refusal: AskRefusalType | None = None
    initiative: str
    step: str
    owner: str
    owner_persona: str | None = Field(default=None, description="Who the question went to")
    question_issue_id: str | None = None
    question_identifier: str | None = None
    next_lines: list[str] = Field(default_factory=list[str])


ASK_TOOL = ToolDeclaration(
    name="ask",
    title="Ask an owner a question through Mandate",
    description=(
        "Ask a question, or ask for a confirmation or a hold, of the owner whose decision it is. "
        "Give the initiative id, your step (the workflow node you are running), the owner (a "
        "decision kind of the contract, for example shape or promote, or an owner persona, for "
        "example head-of-product), the full question body and the options. Mandate opens the "
        "question as a child of the issue you are working, assigned to the owner, and answers "
        "status=asked with the question's issue id and every question your issue still waits "
        "on; block your issue on all of them and end the turn. Asking the same open question "
        "again returns it. status=refused names why (not your issue, outside the initiative, "
        "or an owner that owns no decision)."
    ),
    read_only=False,
    destructive=False,
    idempotent=False,
    open_world=False,
    gateway_policy=GatewayPolicyType.ALLOW,
)


class AuthoriseDecisionType(StrEnum):
    AUTHORISE = "authorise"
    HOLD = "hold"


class AuthoriseStatusType(StrEnum):
    AUTHORISED = "authorised"
    HELD = "held"
    REFUSED = "refused"


class AuthoriseAnswer(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    status: AuthoriseStatusType
    initiative: str
    step: str
    reason: str | None = Field(default=None, description="Why a call was refused")
    next_lines: list[str] = Field(default_factory=list[str])


AUTHORISE_TOOL = ToolDeclaration(
    name="authorise",
    title="Authorise or hold an external action through Mandate",
    description=(
        "Authorise, or hold, the external action of the step you are assigned (for example "
        "opening the pull request at prd-pr-action), as the pin's authoriser. Give the "
        "initiative id, the step (the workflow node), the decision `authorise` or `hold`, and "
        "your reason. Mandate answers status=authorised (it runs the action with its own App and "
        "closes the step), status=held, or status=refused with the reason (not your step)."
    ),
    read_only=False,
    destructive=False,
    idempotent=True,
    open_world=True,
    gateway_policy=GatewayPolicyType.ALLOW,
)

MANDATE_TOOLS: tuple[ToolDeclaration, ...] = (HANDOFF_TOOL, ASK_TOOL, AUTHORISE_TOOL)
"""Every tool Mandate serves at /mcp; each carries its annotations and its gateway policy."""
