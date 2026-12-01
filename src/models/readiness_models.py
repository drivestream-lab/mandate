"""Readiness models: the grounding report, product questions, differences and the stage's outputs.

A product question has exactly the fields of the delivery contract's question record, plus an id.
Everything the stage does is an event in the ledger, bound to the PRD version it was done on; the
state is whatever those events fold to. Mandate compares typed facts here and judges nothing.
"""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.models.paperclip_models import QuestionOption

_NON_BLANK = r"\S"
_COMMIT = r"^[0-9a-f]{40}$"
_DIGEST = r"^[0-9a-f]{64}$"


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class ProductQuestion(_Frozen):
    """A question in the contract's question format: asked of the PM, never answered by anyone else."""

    question_id: str = Field(min_length=1, pattern=_NON_BLANK)
    question: str = Field(min_length=1, pattern=_NON_BLANK)
    scenario: str = Field(min_length=1, pattern=_NON_BLANK)
    example: str = Field(min_length=1, pattern=_NON_BLANK)
    recommendation: str = Field(min_length=1, pattern=_NON_BLANK)
    raiser: str = Field(
        min_length=1, pattern=_NON_BLANK, description="The principal engineer agent"
    )
    blocks: bool = Field(description="Whether the PM confirmed that it blocks the stage")
    answer: str | None = None
    round: int = Field(ge=1)


QUESTION_RECORD_FIELDS: tuple[str, ...] = tuple(
    name for name in ProductQuestion.model_fields if name != "question_id"
)
"""The field names the delivery contract's question record must have: Mandate refuses a contract
whose question record differs."""


class CitationType(StrEnum):
    CODE = "code"
    SERVICE_CATALOGUE = "service_catalogue"
    PLATFORM_CONTRACT = "platform_contract"


class Citation(_Frozen):
    """What a claim rests on: code at a commit, the service catalogue or the platform contract."""

    type: CitationType
    repo: str = Field(min_length=1, pattern=_NON_BLANK)
    path: str = Field(min_length=1, pattern=_NON_BLANK)
    start_line: int | None = Field(default=None, ge=1)
    end_line: int | None = Field(default=None, ge=1)
    commit: str = Field(pattern=_COMMIT)

    @model_validator(mode="after")
    def _code_has_lines(self) -> "Citation":
        if self.type is CitationType.CODE and (
            self.start_line is None or self.end_line is None or self.end_line < self.start_line
        ):
            raise ValueError("a code citation names its first and last line")
        return self


class GroundedClaim(_Frozen):
    """A statement about what already exists, with what it rests on; none means it is refused."""

    statement: str = Field(min_length=1, pattern=_NON_BLANK)
    citations: tuple[Citation, ...] = ()


class Difference(_Frozen):
    """A place where the engineering-ready PRD departs from what the product PRD intended."""

    difference_id: str = Field(min_length=1, pattern=_NON_BLANK)
    intent: str = Field(min_length=1, pattern=_NON_BLANK)
    engineering_ready: str = Field(min_length=1, pattern=_NON_BLANK)
    raiser: str | None = Field(default=None, description="Set when it is listed")


class OutputType(StrEnum):
    GROUNDING_REPORT = "grounding-report"
    QUESTION_LOG = "question-log"
    ENGINEERING_READY_PRD = "engineering-ready-prd"
    IMPACT_PER_REPO = "impact-per-repo"
    CONTRACT_SEEDS = "contract-seeds"


class ReadinessOutput(_Frozen):
    """One output of the stage, bound to the PRD version it came from."""

    type: OutputType
    path: str = Field(min_length=1, pattern=_NON_BLANK)
    digest: str = Field(pattern=_DIGEST)
    prd_version: str = Field(pattern=_COMMIT)


class ReadinessEventType(StrEnum):
    STARTED = "started"
    QUESTION_RAISED = "question_raised"
    BLOCKING_PROPOSED = "blocking_proposed"
    BLOCKING_CONFIRMED = "blocking_confirmed"
    ANSWERED = "answered"
    REFUSED = "refused"
    ESCALATED = "escalated"
    GROUNDED = "grounded"
    DIFFERENCE_LISTED = "difference_listed"
    DIFFERENCE_CONFIRMED = "difference_confirmed"
    OUTPUTS_BOUND = "outputs_bound"
    FINISHED = "finished"


class ReadinessEvent(_Frozen):
    """One thing that happened in the stage, as it is written to the ledger."""

    type: ReadinessEventType
    prd_version: str = Field(pattern=_COMMIT)
    subject: str | None = None
    question: ProductQuestion | None = None
    options: tuple[QuestionOption, ...] = ()
    difference: Difference | None = None
    outputs: tuple[ReadinessOutput, ...] = ()
    flag: bool | None = None
    detail: str | None = None


class ReadinessMeasures(_Frozen):
    """How the stage went: rounds, questions per round and blocking questions."""

    rounds: int
    questions_per_round: tuple[int, ...]
    blocking_questions: int
    escalated_rounds: tuple[int, ...]


class QuestionState(_Frozen):
    """One question as the events fold it: the record, who proposed blocking and who decided."""

    question: ProductQuestion
    options: tuple[QuestionOption, ...]
    proposed_blocking: bool | None = None
    proposed_by: str | None = None
    confirmed_blocking: bool | None = None


class DifferenceState(_Frozen):
    difference: Difference
    confirmed: bool | None = None


class ReadinessState(_Frozen):
    """What the stage's events fold to, for one work item and one PRD version."""

    started: bool = False
    grounded: bool = False
    questions: tuple[QuestionState, ...] = ()
    differences: tuple[DifferenceState, ...] = ()
    outputs: tuple[ReadinessOutput, ...] = ()
    escalated_rounds: tuple[int, ...] = ()
    finished: bool = False
