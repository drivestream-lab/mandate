"""The lane's typed data: the handoff envelope an agent writes, the facts Mandate computes about
a decision point, and the call options it offers. Agent-written text is only ever read through
these models; a field the models do not describe is a refusal, never a guess."""

from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, JsonValue
from pydantic.alias_generators import to_camel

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


class ReadinessFacts(_Frozen):
    """What Mandate computed about the PRD before a decision. The decider is shown these facts and
    never the raw files; an option that would break a hard rule is never offered."""

    promoted_prd_present: bool
    unanswered_blocking: int = Field(ge=0)
    candidates: tuple[int, ...] = ()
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


class PaperclipDocument(BaseModel):
    """An issue document as Paperclip lists it. Everything in it is untrusted agent text."""

    model_config = ConfigDict(
        frozen=True, extra="ignore", alias_generator=to_camel, populate_by_name=True
    )

    key: str
    body: str | None = None
    latest_body: str | None = None
    created_by_agent_id: str | None = None
    updated_by_agent_id: str | None = None
