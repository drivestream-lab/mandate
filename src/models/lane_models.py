"""The lane's typed data: the handoff envelope an agent writes, the facts Mandate computes about
a decision point, and the call options it offers. Agent-written text is only ever read through
these models; a field the models do not describe is a refusal, never a guess."""

from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, JsonValue

from src.models.role_output_models import CallStamp

_Text = Annotated[str, Field(min_length=1)]


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class HandoffArtifact(_Frozen):
    path: str | None
    digest: str | None = None


class HandoffForge(BaseModel):
    """handoff.forge: the instance slots a skill fills. The pin wins on action, draft and labels;
    unknown keys are kept out of the model on purpose and never read."""

    model_config = ConfigDict(frozen=True, extra="ignore", populate_by_name=True)

    action: str | None = None
    draft: bool | None = None
    apply_labels: tuple[str, ...] = ()
    remove_labels: tuple[str, ...] = ()
    title: str | None = None
    body_from: str | None = Field(default=None, validation_alias="body-from")
    body_path: str | None = None
    includable: tuple[str, ...] = ()


class Handoff(BaseModel):
    """The handoff envelope at the pinned contract (references/handoff-envelope.md). Only the
    required fields are checked; `signals` stays free-form because it is stage-specific."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    contract: _Text
    stage: _Text
    outcome: _Text
    artifact: HandoffArtifact
    blockers: tuple[str, ...]
    signals: dict[str, JsonValue]
    next_candidates: tuple[str, ...]
    human_checkpoint: bool
    external_action: bool
    forge: HandoffForge | None = None


class DecisionPointType(StrEnum):
    """The places the contract expects a human, which policy v0 hands to the deciding agent."""

    START_STEP = "start-step"
    ROUTE_OUTCOME = "route-outcome"
    OUTLINE_GATE = "outline-gate"
    AUTHORISE_ACTION = "authorise-action"
    SIGN_GATE = "sign-gate"


class CallOptionType(StrEnum):
    """The option ids Mandate offers; the ones with a value are built by `option_with`."""

    PROCEED = "proceed"
    REVISE = "revise"
    RIVAL_SHAPE = "rival-shape"
    ESCALATE = "escalate"
    SKIP = "skip"
    SIGN = "sign"
    PROMOTE = "promote"
    RED_TEAM_SKIP = "red-team: skip"


class ReadinessCall(_Frozen):
    """What run-readiness recommends, read from its report manifest (never from its prose): the
    latest candidate's handover, the red-team verdict, and what comes next (answer, revise, rival
    or promote), for which n."""

    handover: str
    red_team: str
    recommend: str
    n: int = Field(ge=1)


class PresentFiles(_Frozen):
    """Which of the item's papers exist on its branch, by name."""

    outline_present: bool
    outline_path: str | None
    prd_candidate_paths: tuple[str, ...]
    promoted_prd_path: str | None
    question_log_present: bool


class ReadinessFacts(_Frozen):
    """What Mandate computed about the PRD before a decision. The decider is shown these facts and
    never the raw files; an option that would break a hard rule is never offered."""

    promoted_prd_present: bool
    unanswered_blocking: int = Field(ge=0)
    prd_candidates: tuple[int, ...] = ()
    """The numbers of the PRD candidates that exist (docs/prd/{id}/{n}.md). It says nothing about
    the outline, which is `outline_present`."""
    outline_present: bool = False
    outline_path: str | None = None
    prd_candidate_paths: tuple[str, ...] = ()
    promoted_prd_path: str | None = None
    question_log_present: bool = False
    outline_dropped_by_contract: bool = False
    """True when the outline is absent because the contract drops it once write-prd has run
    (close.drop write-prd: [outline]); its absence is then expected, not a gap in the source chain."""
    committed_at: str = ""
    """The commit these facts were computed at: the branch tip when the decision was asked."""
    rounds_used: int = Field(ge=0)
    max_rounds: int = Field(ge=1)
    red_team_done: bool = False
    visits: int = Field(ge=0)
    visit_cap: int = Field(ge=1)


class ForgeCommitRequest(_Frozen):
    """One commit of agent output to the item's branch: only allowlisted paths, plus deletes."""

    work_item: _Text
    node: _Text
    visit: int = Field(ge=1)
    message: _Text
    files: dict[str, str] = Field(default_factory=dict)
    deletes: tuple[str, ...] = ()


class ForgePullRequestRequest(_Frozen):
    work_item: _Text
    title: _Text
    body: str
    labels: tuple[str, ...]
    head: _Text
    base: _Text = "develop"


class ForgeCommitResult(_Frozen):
    sha: str = Field(min_length=40, max_length=40)
    created: bool
    """False when the branch already carried this commit's trailer (a replay)."""


class ForgePullRequestResult(_Frozen):
    number: int = Field(ge=1)
    head_sha: str = Field(min_length=40, max_length=40)
    created: bool


class DecisionContext(_Frozen):
    """What identifies one decision point of one work item."""

    work_item_id: str
    programme: str
    node: str
    visit: int = Field(ge=1)
    ask: int = Field(default=1, ge=1)
    point: DecisionPointType
    item_issue_id: str
    decider_agent_id: str
    head_sha: str = Field(pattern=r"^[0-9a-f]{40}$")
    hold_label: str
    decider_role: str = Field(min_length=1)
    """The role that decides here: the decider the pin names on the gate this point leads to."""
    stamp_skill: str = Field(min_length=1)
    """The skill whose stamp the call carries: the same gate's `skill` in the pin."""
    skill_version: str = Field(min_length=1)
    """The pinned skills release, as the stamp writes it."""
    kind: str = Field(min_length=1)
    """The item's kind."""


class NoticePosted(_Frozen):
    comment_id: str
    posted_at: str
    """ISO time the notice was posted: the start of the window, never restarted on a resume."""


class HumanState(_Frozen):
    human_commented: bool
    held: bool
    read_at: str


class DecisionOutcomeType(StrEnum):
    ACTED = "acted"
    HUMAN = "human"
    ESCALATED = "escalated"
    REFUSED = "refused"


class DecisionOutcome(_Frozen):
    kind: DecisionOutcomeType
    option: str | None = None
    reason: str
    refusal: str | None = None
    decision_issue_id: str | None = None
    stamp: CallStamp | None = None


class LaneStatusType(StrEnum):
    """Where an item stands on the lane (the runner's own running/stopped state stays as it was)."""

    STARTING = "starting"
    RUNNING = "running"
    WAITING_FOR_HUMAN = "waiting_for_human"
    COMPLETE = "complete"
    FAILED = "failed"


MAX_HISTORY = 60
"""Transitions kept in the state; every one is also in the ledger."""


class LaneState(_Frozen):
    """Everything a walk needs to continue, small enough to carry through continue-as-new and
    stored whole on the item's row. The pin is not in it: it is read per item from the row."""

    work_item_id: str
    programme: str
    kind: str
    initiative_id: str
    branch: str
    item_issue_id: str
    node: str
    phase: str = "start"
    """`start` runs the node; `route` is the decision after run-readiness about where to go;
    `answer` is the PM's turn: Mandate's policy answers the open blocking questions, one a block."""
    answered: int = 0
    """How many questions the PM's turn has answered on this item (each is its own decision)."""
    meta_repo: str = ""
    skills_repo: str = ""
    skills_ref: str = ""
    profile: str = ""
    resumes: int = 0
    """How often a person resumed the item; each resume starts a fresh notice and window."""
    carried_forge: dict[str, str] = Field(default_factory=dict)
    """The title and body-from the latest handoff gave for the pull request."""
    status: LaneStatusType = LaneStatusType.RUNNING
    waiting_reason: str | None = None
    visits: dict[str, int] = Field(default_factory=dict)
    total_visits: int = 0
    rounds: dict[str, int] = Field(default_factory=dict)
    """Readiness question rounds used per candidate n."""
    attempts: dict[str, int] = Field(default_factory=dict)
    """Retries per node after a failed outcome."""
    problems: dict[str, str] = Field(default_factory=dict)
    """Per node, why Mandate refused the last handoff; quoted to the agent on the retry."""
    recommend: ReadinessCall | None = None
    """The validated readiness recommendation the route decision confirms; cleared once routed."""
    pending_mode: str | None = None
    """The write-prd mode the last call chose: `draft n=2`, `revise n=1` or `promote n=2`."""
    last_outcome: str | None = None
    pr_number: int | None = None
    carried_title: str | None = None
    history: tuple[str, ...] = ()


class BlockPlan(_Frozen):
    """What begin_block decided: the node, whether a person is given a window, and when it ends."""

    node: str
    point: DecisionPointType | None
    notice: NoticePosted | None = None
    window_ends_at: str | None = None
    state: LaneState


class WorkItemView(_Frozen):
    """What GET /api/v1/work-items/{id} says."""

    work_item_id: str
    status: LaneStatusType
    programme: str | None = None
    initiative_id: str | None = None
    node: str | None = None
    waiting_reason: str | None = None
    pull_request: int | None = None
    history: tuple[str, ...] = ()


class NewWorkItemRequest(_Frozen):
    programme: str = Field(min_length=1)
    kind: str = Field(min_length=1)
    brief: str = Field(min_length=1, max_length=20_000)


class AgentOutput(_Frozen):
    """What an agent left for a step, as read (untrusted text): the files by path, the handoff text,
    and where each came from."""

    files: dict[str, str] = Field(default_factory=dict)
    handoff_text: str | None = None
    sources: dict[str, str] = Field(default_factory=dict)


class StepEndType(StrEnum):
    DONE = "done"
    STALLED = "stalled"
    RUN_FAILED = "run_failed"


class StepResult(_Frozen):
    end: StepEndType
    issue_id: str
    agent_id: str
    output: AgentOutput | None = None
    detail: str = ""
