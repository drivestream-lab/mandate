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
        "docs/outline/INIT-X.md). Mandate re-runs check.py on the desk and answers "
        "status=accepted, or status=refused with a refusal type and findings to fix, or "
        "status=queued when the check cannot finish inside the tool timeout."
    ),
    read_only=False,
    destructive=False,
    idempotent=True,
    open_world=False,
    gateway_policy=GatewayPolicyType.ALLOW,
)

MANDATE_TOOLS: tuple[ToolDeclaration, ...] = (HANDOFF_TOOL,)
"""Every tool Mandate serves at /mcp; each carries its annotations and its gateway policy."""
