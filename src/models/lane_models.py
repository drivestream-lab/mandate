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
    title: str | None = None
    body_from: str | None = Field(default=None, validation_alias="body-from")
    body_path: str | None = None
    includable: tuple[str, ...] = ()

    def baton(self) -> "ForgeBaton":
        """The slots the forge reads; the pin's labels and actions are never taken from here."""
        return ForgeBaton(
            title=self.title,
            body_from=self.body_from or self.body_path,
            includable=self.includable,
        )


class ForgeBaton(BaseModel):
    """`handoff.forge` of the manifest the pin's validator accepted (check.py's `handoff.path`):
    the instance slots the skill fills, read at the head H only and never printed as a block
    (open-pr SKILL.md, Inputs 1; next-step.md rule 3). The pin owns action, draft and labels
    (open-pr NN2, `bad-forge`), so a key that is not a slot below, those included, is refused."""

    model_config = ConfigDict(frozen=True, extra="forbid", populate_by_name=True)

    title: str | None = None
    body_from: str | None = Field(default=None, validation_alias="body-from")
    comment_from: str | None = Field(default=None, validation_alias="comment-from")
    head_ref: str | None = None
    base_ref: str | None = None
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
    GATE = "gate"
    """A gate that does not merge: the decider records one of the gate's own outcomes."""
    AUTHORISE_ACTION = "authorise-action"
    MERGE_GATE = "merge-gate"
    """A blocking gate that merges: the decision is signed and settled at the gate's rung."""


class LaneFacts(_Frozen):
    """What Mandate computed before a decision, from the pin and the branch only: the node, the
    commit, which of the contract's artifacts exist for the item (by name, with their files), and
    the visits against the cap. The decider is shown these facts; nothing here names a node, an
    artifact or an outcome of the pin."""

    node: str
    committed_at: str = ""
    """The commit these facts were computed at: the branch tip when the decision was asked."""
    artifacts: dict[str, tuple[str, ...]] = Field(default_factory=dict)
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
    revise_labels: tuple[str, ...]
    """The pin's `revise_labels`: put on a pull request that already exists, never on a new one."""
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
    stored whole on the item's row. The pin is not in it: it is read per item from the row. Keys
    of rows stored by an earlier Mandate (rounds, modes) are ignored when read."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    work_item_id: str
    programme: str
    kind: str
    initiative_id: str
    branch: str
    item_issue_id: str
    node: str
    phase: str = "start"
    """Where the node's block stands; every block starts at `start`."""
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
    edges: dict[str, int] = Field(default_factory=dict)
    """How often each pin edge (`node>outcome`) was taken since the last person's decision."""
    person_after: str | None = None
    escalation: str | None = None
    """The card on the item's issue that asks a person how to go on, while the item waits on it."""
    decisions: list[str] = Field(default_factory=list)
    """What was decided on the item, in words a person reads (answers, signs, merges)."""
    awaiting_merge: bool = False
    """The gate is signed and its pull request is left for a person to merge."""
    coordinator_calls: int = 0
    """Escalations the delivery coordinator decided on this item (its authority counts them)."""
    person_decision: str | None = None
    """A person's own words from an escalation card: the next step's input."""
    """The item comment after which a person's words are the next step's input (a round limit)."""
    attempts: dict[str, int] = Field(default_factory=dict)
    """Retries per node after a failed outcome."""
    problems: dict[str, str] = Field(default_factory=dict)
    """Per node, why Mandate refused the last handoff; quoted to the agent on the retry."""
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
