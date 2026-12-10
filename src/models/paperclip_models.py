"""Paperclip's REST shapes, as Mandate reads them from the pinned build (ADR-002, ADR-006).

Each model names only the fields Mandate uses and ignores the rest, so a field Paperclip adds does
not break the client; a field Mandate needs that is missing does. Paperclip speaks camelCase.
"""

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, JsonValue
from pydantic.alias_generators import to_camel


class PaperclipModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="ignore")


class IssueStatusType(StrEnum):
    BACKLOG = "backlog"
    TODO = "todo"
    IN_PROGRESS = "in_progress"
    IN_REVIEW = "in_review"
    DONE = "done"
    BLOCKED = "blocked"
    CANCELLED = "cancelled"


class TreeControlModeType(StrEnum):
    PAUSE = "pause"
    RESUME = "resume"
    CANCEL = "cancel"
    RESTORE = "restore"


class ServerHealth(PaperclipModel):
    status: str
    commit: str


class Company(PaperclipModel):
    id: str
    name: str
    issue_prefix: str
    status: str


class AgentPermissions(PaperclipModel):
    can_assign_tasks: bool | None = None
    can_create_agents: bool | None = None
    can_create_skills: bool | None = None


class Agent(PaperclipModel):
    id: str
    company_id: str
    name: str
    role: str
    status: str
    title: str | None = None
    reports_to: str | None = None
    adapter_type: str | None = None
    adapter_config: dict[str, JsonValue] = Field(default_factory=dict[str, JsonValue])
    runtime_config: dict[str, JsonValue] = Field(default_factory=dict[str, JsonValue])
    budget_monthly_cents: int = 0
    permissions: AgentPermissions = Field(default_factory=AgentPermissions)
    metadata: dict[str, JsonValue] | None = None


class InteractionFlags(PaperclipModel):
    can_assign_tasks_to_agents: bool
    can_configure_other_agents: bool


class InteractionPermissions(PaperclipModel):
    agent_id: str
    effective: InteractionFlags


class CompanySkill(PaperclipModel):
    id: str
    key: str
    slug: str
    source_type: str
    source_ref: str | None = None


class AgentSkills(PaperclipModel):
    desired_skills: list[str]


class AiConnection(PaperclipModel):
    id: str
    grant_id: str | None = None
    provider: str
    method: str
    ownership: str
    status: str


class AgentRun(PaperclipModel):
    run_id: str
    agent_id: str
    status: str
    error: str | None = None
    error_code: str | None = None
    created_at: datetime | None = None
    scheduled_retry_at: datetime | None = Field(
        default=None, description="Set while Paperclip's own recovery will retry the run"
    )


class IssueRelation(PaperclipModel):
    id: str
    identifier: str | None = None


class Issue(PaperclipModel):
    id: str
    company_id: str
    identifier: str
    title: str
    description: str | None = None
    status: IssueStatusType
    parent_id: str | None = None
    assignee_agent_id: str | None = None
    created_at: datetime
    blocked_by: list[IssueRelation] = Field(
        default_factory=list[IssueRelation], description="Read on one issue's GET only"
    )


class IssueDraft(PaperclipModel):
    """What Mandate sends to open an issue; a child issue leaves parent_id unset."""

    title: str = Field(min_length=1)
    description: str | None = None
    status: IssueStatusType = IssueStatusType.TODO
    assignee_agent_id: str | None = None
    idempotency_key: str | None = Field(
        default=None, description="A top-level issue: Paperclip replays the first create"
    )
    block_parent_until_done: bool | None = Field(
        default=None, description="A child: Paperclip adds it to the parent's blockers"
    )


class Comment(PaperclipModel):
    id: str
    issue_id: str
    body: str
    author_type: str
    author_agent_id: str | None = None
    author_user_id: str | None = None
    created_at: datetime


class RunEvent(PaperclipModel):
    """One event of a heartbeat run, as GET /heartbeat-runs/:id/events lists it."""

    seq: int
    event_type: str
    created_at: datetime


class Watchdog(PaperclipModel):
    id: str
    issue_id: str
    watchdog_agent_id: str
    status: str
    instructions: str | None = None
    trigger_count: int
    last_triggered_at: datetime | None = None
    watchdog_issue_id: str | None = Field(default=None, description="Its open review issue")


class TreeHoldStatusType(StrEnum):
    ACTIVE = "active"
    RELEASED = "released"


class TreeHold(PaperclipModel):
    id: str
    root_issue_id: str
    mode: TreeControlModeType
    status: TreeHoldStatusType
    reason: str | None = None


class TreeHoldResult(PaperclipModel):
    hold: TreeHold


class ActivePauseHold(PaperclipModel):
    hold_id: str
    root_issue_id: str | None = None


class TreeControlState(PaperclipModel):
    active_pause_hold: ActivePauseHold | None = None


class InstructionsFileSummary(PaperclipModel):
    path: str
    content_hash: str
    is_entry_file: bool


class InstructionsBundle(PaperclipModel):
    agent_id: str
    mode: str
    entry_file: str
    files: list[InstructionsFileSummary]


class InstructionsFile(PaperclipModel):
    path: str
    content: str
    content_hash: str


class ToolInstall(PaperclipModel):
    id: str
    connection_id: str
    target_type: str
    target_id: str


class ToolConnection(PaperclipModel):
    id: str
    company_id: str
    name: str
    status: str
    enabled: bool
    transport: str | None = None
    config: dict[str, JsonValue] = Field(default_factory=dict[str, JsonValue])


class CatalogEntry(PaperclipModel):
    id: str
    tool_name: str
    status: str
    is_read_only: bool
    is_write: bool
    is_destructive: bool
    risk_level: str


class ConnectResult(PaperclipModel):
    connection_id: str
    catalog: list[CatalogEntry]


class ToolPolicy(PaperclipModel):
    id: str
    name: str
    policy_type: str
    enabled: bool
    priority: int
    selectors: dict[str, JsonValue] = Field(default_factory=dict[str, JsonValue])
    conditions: dict[str, JsonValue] | None = None


class AllowedTool(PaperclipModel):
    id: str
    connection_id: str
    tool_name: str


class EffectiveTools(PaperclipModel):
    """An agent's effective tool access: what its runs actually get (never the access preview)."""

    agent_id: str
    profiles: list["ToolProfile"]
    allowed_tools: list[AllowedTool]


class ToolProfileEntry(PaperclipModel):
    id: str
    selector_type: str
    effect: str
    connection_id: str | None = None
    catalog_entry_id: str | None = None
    tool_name: str | None = None


class ToolProfileBinding(PaperclipModel):
    id: str
    target_type: str
    target_id: str
    priority: int


class ToolProfile(PaperclipModel):
    id: str
    company_id: str
    profile_key: str
    name: str
    status: str
    default_action: str
    entries: list[ToolProfileEntry]
    bindings: list[ToolProfileBinding]


class TrustRule(PaperclipModel):
    """A standing "remember this action" rule; on a ceiling tool it is a hole in the ceiling."""

    id: str
    company_id: str
    selectors: dict[str, JsonValue] = Field(default_factory=dict[str, JsonValue])


class ApprovalStatusType(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    CANCELLED = "cancelled"
    REVISION_REQUESTED = "revision_requested"


class Approval(PaperclipModel):
    id: str
    company_id: str
    type: str
    status: ApprovalStatusType
    decided_at: datetime | None = None
    decided_by_user_id: str | None = None


class ActionRequest(PaperclipModel):
    id: str
    company_id: str
    status: str
