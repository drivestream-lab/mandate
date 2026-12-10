"""What the initiative workflow takes, answers and shows (ADR-003). Temporal carries these with
the pydantic data converter, so every field is a plain, deterministic value."""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from src.models.initiative_models import (
    InitiativeTree,
    IntakeBrief,
    OpenStep,
    RouteDecision,
    StepRecoveryStageType,
)
from src.models.ledger_models import StoredLedgerEntry
from src.models.tool_models import AuthoriseDecisionType


class ActivityNameType(StrEnum):
    """Every activity a workflow calls, by name; the worker registers each (registry test)."""

    RECORD_OPERATOR_TRIGGER = "record_operator_trigger"
    RUN_STEP_CHECK = "run_step_check"
    RECORD_PROGRAMME_TRIGGER = "record_programme_trigger"
    HIRE_AGENTS = "hire_agents"
    SET_TOOL_ACCESS = "set_tool_access"
    CHECK_PROFILES = "check_profiles"
    CHECK_READINESS = "check_readiness"
    RECORD_READINESS = "record_readiness"
    OPEN_INITIATIVE = "open_initiative"
    OPEN_STEP = "open_step"
    CLOSE_INITIATIVE = "close_initiative"
    REVIEW_HANDOFF = "review_handoff"
    COMMIT_STEP = "commit_step"
    FINISH_STEP = "finish_step"
    ROUTE_STEP = "route_step"
    HOLD_LANE = "hold_lane"
    CLOSE_LANE = "close_lane"
    RECORD_AUTHORISATION = "record_authorisation"
    OPEN_PULL_REQUEST = "open_pull_request"
    RECOVER_STEP = "recover_step"


class WorkflowStateType(StrEnum):
    RUNNING = "running"
    PAUSED = "paused"
    STOPPED = "stopped"


class OperatorTriggerType(StrEnum):
    START = "start"
    PAUSE = "pause"
    RESUME = "resume"
    STOP = "stop"


class WorkflowModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class InitiativeInput(WorkflowModel):
    """The initiative workflow's input, taken in @workflow.init."""

    programme: str = Field(min_length=1)
    initiative: str = Field(min_length=1)
    pin: str = Field(min_length=1, description="The pin tag and commit the initiative runs on")
    paperclip_build: str = Field(min_length=1)
    owner: str = Field(min_length=1, description="The GitHub owner of the programme repos")
    meta_repo: str = Field(min_length=1)
    base_branch: str = Field(min_length=1)
    intake: IntakeBrief | None = Field(
        default=None, description="The brief an intake started the initiative with (INT-01)"
    )
    step_recovery_seconds: int = Field(
        default=600, ge=60, description="The bounded wait before a stuck step is woken (WCH-02)"
    )


class OpenInitiativeRequest(WorkflowModel):
    """Intake's outward work: the branch, the desk, the root and lane issues (INT-01)."""

    initiative: InitiativeInput


class CloseInitiativeRequest(WorkflowModel):
    """Close the initiative's tree in Paperclip: every open issue under the root is cancelled."""

    initiative: InitiativeInput
    tree: InitiativeTree
    reason: str = Field(min_length=1)


class OpenStepRequest(WorkflowModel):
    """Open a step of the pin under the lane, for the persona the pin names (RTE-02)."""

    initiative: InitiativeInput
    tree: InitiativeTree
    node: str = Field(min_length=1)
    round: int = Field(ge=1)
    note: str | None = None


class RouteRequest(WorkflowModel):
    """Where the lane goes after a step's outcome (RTE-02): decided from the pin."""

    initiative: InitiativeInput
    tree: InitiativeTree
    step: OpenStep
    outcome: str = Field(min_length=1)
    rounds: dict[str, int]


class StepRecoveryRequest(WorkflowModel):
    """A bounded wait on the open step ran out: look at it, and wake or escalate it if stuck."""

    initiative: InitiativeInput
    tree: InitiativeTree
    step: OpenStep
    stage: StepRecoveryStageType


class LaneMoveRequest(WorkflowModel):
    """Hold the lane at a node, or close it, with the reason; the lane facts follow."""

    initiative: InitiativeInput
    tree: InitiativeTree
    decision: RouteDecision
    reason: str = Field(min_length=1)


class ToolCall(WorkflowModel):
    """A tool call from an agent, sent as an Update on the initiative's workflow."""

    tool: str = Field(min_length=1)
    initiative: str = Field(min_length=1)
    step: str = Field(min_length=1)
    handoff_path: str | None = None
    agent_id: str | None = None
    issue_id: str | None = None
    run_id: str | None = None


class AuthoriseCall(WorkflowModel):
    """The authoriser's decision on an external action, from the gateway (HND-04)."""

    initiative: str = Field(min_length=1)
    step: str = Field(min_length=1)
    decision: AuthoriseDecisionType
    reason: str = Field(min_length=1)
    agent_id: str | None = None
    issue_id: str | None = None
    run_id: str | None = None
    gateway_session_id: str | None = None


class StepCheckRequest(WorkflowModel):
    """What the check activity runs: check.py for the step on the initiative's desk."""

    initiative: InitiativeInput
    step: str = Field(min_length=1)


class OperatorTrigger(WorkflowModel):
    trigger: OperatorTriggerType
    operator: str = Field(min_length=1)
    reason: str | None = None


class TriggerRecord(WorkflowModel):
    """What the record activity is given: the trigger, its place in the workflow and the stamp."""

    initiative: InitiativeInput
    trigger: OperatorTrigger
    sequence: int = Field(ge=1, description="The trigger's number in this workflow, for its key")


class InitiativePosition(WorkflowModel):
    programme: str
    initiative: str
    state: WorkflowStateType
    triggers: list[OperatorTriggerType]
    tool_calls: int
    workflow_version: int
    tree: InitiativeTree | None = None
    open_step: OpenStep | None = None
    steps: list[OpenStep] = Field(
        default_factory=list[OpenStep], description="Every step opened, in order"
    )
    held: str | None = Field(default=None, description="Why the lane is held, when it is")


class RecordedTrigger(WorkflowModel):
    entry: StoredLedgerEntry


class ReadinessStateType(StrEnum):
    """A programme's hire, as the programme workflow shows it (HIR-06)."""

    NOT_HIRED = "not-hired"
    HIRING = "hiring"
    READY = "ready"
    NOT_READY = "not-ready"


class ProgrammeInput(WorkflowModel):
    """The programme workflow's input, taken in @workflow.init."""

    programme: str = Field(min_length=1)
    pin: str = Field(min_length=1)
    paperclip_build: str = Field(min_length=1)


class ProgrammeTrigger(WorkflowModel):
    """A hire trigger from the operator ingress (OPS-03)."""

    operator: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class ProgrammeTriggerRecord(WorkflowModel):
    programme: ProgrammeInput
    trigger: ProgrammeTrigger
    sequence: int = Field(ge=1)


class HireStepResult(WorkflowModel):
    """One step of a hire as the workflow keeps it: what it found, or why it failed."""

    step: str = Field(min_length=1)
    passed: bool
    detail: str


class ProgrammeReadiness(WorkflowModel):
    programme: str
    state: ReadinessStateType
    hires: int = Field(description="How many hires have run")
    manifest_hash: str | None = None
    steps: list[HireStepResult] = Field(default_factory=list[HireStepResult])


class HireStepRequest(WorkflowModel):
    """A hire step after the agents: the programme, the manifest hash the hire started on and the
    agent id per persona."""

    programme: ProgrammeInput
    manifest_hash: str = Field(min_length=64, max_length=64)
    agent_ids: dict[str, str]
    connections: dict[str, str] = Field(
        default_factory=dict[str, str], description="Mandate's connection id by key, once set"
    )


class ReadinessRecord(WorkflowModel):
    """The end of a hire, recorded in the ledger: ready or not, and every cause (HIR-06)."""

    programme: ProgrammeInput
    hire: int = Field(ge=1, description="The hire's number in the programme workflow")
    run_id: str = Field(min_length=1, description="The programme workflow run's id")
    manifest_hash: str | None
    ready: bool
    causes: list[str]
