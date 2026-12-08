"""Paperclip models: what Mandate sends to Paperclip and reads back from it."""

from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel


class HealthStatusType(StrEnum):
    """What Paperclip's health report says about itself."""

    OK = "ok"
    STARTING = "starting"


class RunStatusType(StrEnum):
    """The states of a run in the pinned Paperclip release."""

    QUEUED = "queued"
    SCHEDULED_RETRY = "scheduled_retry"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    INTERRUPTED = "interrupted"
    FAILED = "failed"
    CANCELLED = "cancelled"
    TIMED_OUT = "timed_out"


class IssueStatusType(StrEnum):
    """The states of an issue in the pinned Paperclip release."""

    BACKLOG = "backlog"
    TODO = "todo"
    IN_PROGRESS = "in_progress"
    IN_REVIEW = "in_review"
    DONE = "done"
    BLOCKED = "blocked"
    CANCELLED = "cancelled"


class InteractionKindType(StrEnum):
    """The kinds of card an issue thread holds."""

    SUGGEST_TASKS = "suggest_tasks"
    ASK_USER_QUESTIONS = "ask_user_questions"
    REQUEST_CONFIRMATION = "request_confirmation"
    REQUEST_CHECKBOX_CONFIRMATION = "request_checkbox_confirmation"
    REQUEST_ITEM_VERDICTS = "request_item_verdicts"
    CONNECTION_INTENT = "connection_intent"
    SUGGEST_ROUTINE = "suggest_routine"
    PROPOSE_RESPONSIBILITY_BAR = "propose_responsibility_bar"
    PROPOSE_AUTOMATION = "propose_automation"
    PROPOSE_DASHBOARD_CHANGES = "propose_dashboard_changes"


class InteractionStatusType(StrEnum):
    """The states of a card in an issue thread."""

    PENDING = "pending"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    ANSWERED = "answered"
    CANCELLED = "cancelled"
    EXPIRED = "expired"
    FAILED = "failed"


class WakeSourceType(StrEnum):
    """Why an agent is woken; Mandate only wakes its agent on demand."""

    ON_DEMAND = "on_demand"


class WakeTriggerType(StrEnum):
    """How the wake was triggered."""

    MANUAL = "manual"


class ContinuationPolicyType(StrEnum):
    """What follows an answer; Mandate asks without waking anyone."""

    NONE = "none"


class ResolverPolicyType(StrEnum):
    """Who may answer a card. Mandate's questions are for people only, except readiness product
    questions, which a role agent hired as product manager may also answer; Mandate's own filter
    decides whose answer counts."""

    HUMAN_ONLY = "human_only"
    BOARD_OR_AGENTS = "board_or_agents"


class SelectionModeType(StrEnum):
    """How many options a question lets the holder pick."""

    SINGLE = "single"


class _PaperclipRecord(BaseModel):
    """A record read from Paperclip: camelCase on the wire, unknown fields ignored."""

    model_config = ConfigDict(
        alias_generator=to_camel, populate_by_name=True, frozen=True, extra="ignore"
    )


class PaperclipHealth(_PaperclipRecord):
    """What Paperclip reports about itself without credentials."""

    status: HealthStatusType
    commit: str | None = None


class PaperclipRun(_PaperclipRecord):
    """A run Mandate obtained by waking its own agent; every write happens inside one."""

    id: str
    agent_id: str
    status: RunStatusType


class PaperclipLabel(_PaperclipRecord):
    """A company label as it sits on an issue."""

    id: str
    name: str


class PaperclipIssue(_PaperclipRecord):
    """An issue as Paperclip holds it."""

    id: str
    identifier: str | None = None
    title: str
    description: str | None = None
    status: IssueStatusType
    project_id: str | None = None
    assignee_agent_id: str | None = None
    created_by_agent_id: str | None = None
    origin_run_id: str | None = None
    responsible_user_id: str | None = None
    labels: tuple["PaperclipLabel", ...] = ()


class PaperclipRunRecord(_PaperclipRecord):
    """One run on an issue, from the issue's run list. A run that was queued and cancelled has
    no start time: it never started."""

    run_id: str
    agent_id: str
    status: RunStatusType
    started_at: datetime | None = None
    finished_at: datetime | None = None
    created_at: datetime | None = None
    error: str | None = None
    error_code: str | None = None


class PaperclipActivity(_PaperclipRecord):
    """One entry of an issue's activity log: who did what, and what changed."""

    id: str
    actor_type: str
    actor_id: str
    action: str
    details: dict[str, object] = {}
    created_at: datetime


class PaperclipComment(_PaperclipRecord):
    """A comment on an issue."""

    id: str
    issue_id: str
    body: str
    author_agent_id: str | None = None
    author_type: str | None = None
    author_user_id: str | None = None
    created_at: datetime | None = None


class CardOption(_PaperclipRecord):
    id: str
    label: str = ""


class CardQuestion(_PaperclipRecord):
    id: str
    prompt: str = ""
    options: tuple[CardOption, ...] = ()


class CardPayload(_PaperclipRecord):
    title: str | None = None
    questions: tuple[CardQuestion, ...] = ()


class PaperclipCard(_PaperclipRecord):
    """An issue-thread interaction (a question card) as Paperclip holds it."""

    id: str
    kind: str
    status: str
    requested_resolver_policy: str | None = None
    title: str | None = None
    summary: str | None = None
    created_by_agent_id: str | None = None
    payload: CardPayload | None = None


class QuestionAnswer(_PaperclipRecord):
    """The options chosen for one question."""

    question_id: str
    option_ids: tuple[str, ...]
    other_text: str | None = None


class QuestionResult(_PaperclipRecord):
    """The recorded response to a question."""

    answers: tuple[QuestionAnswer, ...] = ()


class PaperclipQuestion(_PaperclipRecord):
    """A question card in an issue thread: what was asked, its status, and who answered."""

    id: str
    issue_id: str
    kind: InteractionKindType
    status: InteractionStatusType
    idempotency_key: str | None = None
    created_by_agent_id: str | None = None
    resolved_by_user_id: str | None = None
    resolved_by_agent_id: str | None = None
    result: QuestionResult | None = None


class AgentPermissions(_PaperclipRecord):
    """The permission flags on an agent record; they do not deny interactions or skills."""

    can_create_agents: bool = False


class PaperclipAgent(_PaperclipRecord):
    """An agent as Paperclip holds it."""

    id: str
    name: str
    status: str
    role: str
    lifecycle_state: str
    permissions: AgentPermissions = AgentPermissions()


class EffectiveInteractions(_PaperclipRecord):
    """What an agent may do to other agents' work once overrides are applied."""

    can_assign_tasks_to_agents: bool
    can_configure_other_agents: bool


class InteractionPermissions(_PaperclipRecord):
    """An agent's interaction permissions."""

    effective: EffectiveInteractions


class SkillPolicySubject(_PaperclipRecord):
    """Whom a skill-policy rule applies to."""

    type: str
    agent_ids: tuple[str, ...] = ()
    roles: tuple[str, ...] = ()


class SkillPolicyRule(_PaperclipRecord):
    """One rule of the company skill policy."""

    id: str
    priority: int = 0
    effect: str
    subject: SkillPolicySubject
    actions: tuple[str, ...] = ()
    resources: dict[str, object] | None = None


class SkillPolicy(_PaperclipRecord):
    """The company skill policy."""

    default_effect: str
    revision: int = 0
    materialized: bool = True
    rules: tuple[SkillPolicyRule, ...] = ()


class SkillDecision(_PaperclipRecord):
    """Paperclip's own answer on whether the calling agent may take a skill action."""

    allowed: bool
    action: str
    reason: str


class PaperclipProject(_PaperclipRecord):
    """A project as Paperclip holds it."""

    id: str
    name: str
    description: str | None = None


class QuestionOption(BaseModel):
    """One option of a question. A free-text option shows a text box; what the person types comes
    back as the answer's `otherText`."""

    model_config = ConfigDict(
        alias_generator=to_camel, populate_by_name=True, frozen=True, extra="forbid"
    )

    id: str = Field(min_length=1)
    label: str = Field(min_length=1)
    free_text: bool | None = None


class NewIssue(BaseModel):
    """An issue Mandate files, unassigned; it is assigned in a separate, recorded step."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    title: str = Field(min_length=1, max_length=240)
    description: str = ""
    project_id: str | None = None
    """The project to file it in (a desk, so its agent works in that repo's folder)."""
    parent_id: str | None = None
    """The initiative's issue: every task of an item is its child, so a person sees them all in
    one place."""


class NewQuestion(BaseModel):
    """A question Mandate opens on an issue; only a person can answer it."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    question_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    prompt: str = Field(min_length=1)
    options: tuple[QuestionOption, ...] = Field(min_length=2)
    addressee_user_id: str | None = None
    resolver_policy: ResolverPolicyType = ResolverPolicyType.HUMAN_ONLY


class PaperclipRequest(BaseModel):
    """A request body: camelCase on the wire, nothing unexpected, unset optionals left out."""

    model_config = ConfigDict(
        alias_generator=to_camel, populate_by_name=True, frozen=True, extra="forbid"
    )

    def to_json(self) -> str:
        return self.model_dump_json(by_alias=True, exclude_none=True)


class WakeupRequest(PaperclipRequest):
    """Wake Mandate's own agent to obtain a run."""

    source: WakeSourceType = WakeSourceType.ON_DEMAND
    trigger_detail: WakeTriggerType = WakeTriggerType.MANUAL
    reason: str
    idempotency_key: str


class IssueRequest(PaperclipRequest):
    """Create an issue."""

    title: str
    description: str
    idempotency_key: str
    project_id: str | None = None
    parent_id: str | None = None
    allow_duplicate: Literal[True] = True
    """Always sent. Without it the pinned Paperclip returns an existing open issue of the same
    title and parent made in the last 48 hours instead of filing this one (`recent_open_title`),
    so another item's issue would silently become this item's. A replay is matched by the
    idempotency key, which Paperclip honours either way."""


class DocumentRequest(PaperclipRequest):
    """Attach a document to an issue (a new key only; Mandate never rewrites a document)."""

    title: str
    format: str = "markdown"
    body: str
    change_summary: str | None = None


class IssueUpdateRequest(PaperclipRequest):
    """Rewrite an issue's description, and set its status when given (the initiative's summary)."""

    description: str
    status: IssueStatusType | None = None


class StatusRequest(PaperclipRequest):
    """Set an issue's status (Mandate hands a stopped step back to its agent as a todo)."""

    status: IssueStatusType


class AssignRequest(PaperclipRequest):
    """Assign an issue to an agent. An issue filed with no assignee is in the backlog, and
    Paperclip wakes an assignee only for an issue that is not in the backlog, so a backlog issue
    is handed over as a todo. The status is left out for any other issue, so a retry never
    resets work that has begun."""

    assignee_agent_id: str
    status: IssueStatusType | None = None


class CommentRequest(PaperclipRequest):
    """Add a comment."""

    body: str
    client_request_id: str


class LabelRequest(PaperclipRequest):
    """Create a company label."""

    name: str
    color: str


class QuestionSpec(PaperclipRequest):
    """One single-choice question."""

    id: str
    prompt: str
    selection_mode: SelectionModeType = SelectionModeType.SINGLE
    required: bool = True
    options: tuple[QuestionOption, ...]


class QuestionPayload(PaperclipRequest):
    """The body of a question card."""

    version: int = 1
    title: str
    questions: tuple[QuestionSpec, ...]


class QuestionRequest(PaperclipRequest):
    """Open a question card on an issue."""

    kind: InteractionKindType = InteractionKindType.ASK_USER_QUESTIONS
    continuation_policy: ContinuationPolicyType = ContinuationPolicyType.NONE
    resolver_policy: ResolverPolicyType = ResolverPolicyType.HUMAN_ONLY
    idempotency_key: str
    payload: QuestionPayload
    addressee_user_id: str | None = None


class NewProject(BaseModel):
    """A project Mandate creates for a programme."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = Field(min_length=1)
    description: str = ""


class ProjectRequest(PaperclipRequest):
    """Create a project."""

    name: str
    description: str


class CardAnswer(PaperclipRequest):
    question_id: str
    option_ids: tuple[str, ...] = ()
    other_text: str | None = None


class CardResponseRequest(PaperclipRequest):
    """Answer a question card (the board's or an eligible agent's response)."""

    answers: tuple[CardAnswer, ...]
    summary_markdown: str | None = None


class SkillEvaluationRequest(PaperclipRequest):
    """Ask Paperclip whether the calling agent may take a skill action."""

    action: str


class PaperclipDocument(_PaperclipRecord):
    """An issue document an agent attached. Its text is untrusted agent output; `latest_body` is
    what the pinned release serves for the current revision."""

    key: str
    title: str | None = None
    latest_body: str | None = None
    body: str | None = None
    created_by_agent_id: str | None = None
    updated_by_agent_id: str | None = None

    @property
    def text(self) -> str | None:
        return self.latest_body if self.latest_body is not None else self.body


class NewLabel(BaseModel):
    """A company label Mandate asks for."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    color: str
