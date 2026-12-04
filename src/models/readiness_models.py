"""Readiness facts: the product question record of the pinned contract and what Mandate keeps of it.

The question record is run-readiness's `records.question` (prayog-skills v3.0.0-rc.6): question,
scenario, example, recommendation, options (each with an id, text, pros and cons), raiser,
blocks, answer, round and applies-to. Its text is written outside Mandate, so it stays marked untrusted
wherever Mandate keeps it, and only the typed fields (`blocks`, whether `answer` is empty) are
ever acted on.
"""

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

_NON_BLANK = r"\S"
_HEX_SHA256 = r"^[0-9a-f]{64}$"
_SHA = r"^[0-9a-f]{40}$"
_DIGITS = re.compile(r"^[0-9]+$")


_INITIATIVE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
QUESTION_FIELDS = (
    "question",
    "scenario",
    "example",
    "recommendation",
    "options",
    "raiser",
    "blocks",
    "answer",
    "round",
    "applies-to",
)
OPTION_FIELDS = ("id", "text", "pros", "cons")
"""The closed sets of names a refusal may use for a field: nothing else from the file is echoed."""


class ReadinessPaths(BaseModel):
    """The promoted PRD's path and the question record's path of ONE initiative, derived from the
    contract's artifact path templates (`prd`: docs/prd/{id}.md and `question-log`:
    docs/readiness/{id}/questions.md in rc.5). Both come from the one id, so they cannot name two
    initiatives."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    initiative: str
    prd_template: str
    questions_template: str

    @model_validator(mode="after")
    def _one_id_in_both(self) -> "ReadinessPaths":
        if not _INITIATIVE.match(self.initiative):
            raise ValueError("the initiative id is not a plain id")
        for template in (self.prd_template, self.questions_template):
            if template.count("{id}") != 1:
                raise ValueError("an artifact path template must hold {id} exactly once")
        return self

    @property
    def prd_path(self) -> str:
        return self.prd_template.replace("{id}", self.initiative)

    @property
    def questions_path(self) -> str:
        return self.questions_template.replace("{id}", self.initiative)


class QuestionOption(BaseModel):
    """One option of a question: run-readiness's "A/B/C each with text, pros, cons"."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(min_length=1, pattern=_NON_BLANK)
    text: str = Field(min_length=1, pattern=_NON_BLANK)
    pros: str = Field(min_length=1, pattern=_NON_BLANK)
    cons: str = Field(min_length=1, pattern=_NON_BLANK)


class ProductQuestion(BaseModel):
    """One row of questions.md, the contract's question record.

    Every value arrives as text from the file; `blocks` must be exactly true or false and `round`
    digits. `answer` may be empty: an empty answer on a `blocks: true` row is what holds the gate.
    """

    model_config = ConfigDict(frozen=True, extra="forbid", populate_by_name=True)

    question: str = Field(min_length=1, pattern=_NON_BLANK)
    scenario: str = Field(min_length=1, pattern=_NON_BLANK)
    example: str = Field(min_length=1, pattern=_NON_BLANK)
    recommendation: str = Field(min_length=1, pattern=_NON_BLANK)
    options: tuple[QuestionOption, ...] = Field(min_length=1)
    raiser: str = Field(min_length=1, pattern=_NON_BLANK)
    blocks: bool
    answer: str
    round: int = Field(ge=1)
    applies_to: str | None = Field(default=None, alias="applies-to")
    qid: str | None = None
    """The `Q{n}` heading id of an rc.6 question block; None for a record without headings."""

    @field_validator("blocks", mode="before")
    @classmethod
    def _blocks_is_true_or_false(cls, value: object) -> object:
        if value in ("true", "false"):
            return value == "true"
        if isinstance(value, bool):
            return value
        raise ValueError("blocks must be exactly true or false")

    @field_validator("round", mode="before")
    @classmethod
    def _round_is_digits(cls, value: object) -> object:
        if isinstance(value, str):
            if not _DIGITS.match(value):
                raise ValueError("round must be a whole number")
            return int(value)
        return value

    @model_validator(mode="after")
    def _option_ids_are_distinct(self) -> "ProductQuestion":
        ids = [option.id for option in self.options]
        if len(set(ids)) != len(ids):
            raise ValueError("an option id appears more than once")
        return self

    @property
    def is_unanswered_blocker(self) -> bool:
        """True for a `blocks: true` row whose answer is empty."""
        return self.blocks and not self.answer.strip()


class ReadinessFactsRecord(BaseModel):
    """What Mandate records, before the gate's sign drops the papers, about one promoted PRD.

    Tied to the promoted PRD's digest at the head it was read from, so a PRD that changed after
    the facts were recorded is not covered by them. `mark` says the question text is outside
    content: data only, never instructions.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    mark: Literal["untrusted"] = "untrusted"
    repo: str = Field(min_length=1, pattern=_NON_BLANK)
    initiative: str = Field(pattern=_INITIATIVE.pattern)
    head_sha: str = Field(pattern=_SHA, description="The commit the papers were read at")
    prd_path: str = Field(min_length=1, pattern=_NON_BLANK)
    prd_digest: str = Field(pattern=_HEX_SHA256)
    questions_path: str = Field(min_length=1, pattern=_NON_BLANK)
    questions_digest: str = Field(pattern=_HEX_SHA256)
    questions: tuple[ProductQuestion, ...] = Field(min_length=1)

    @property
    def unanswered_blocking(self) -> int:
        """How many `blocks: true` rows have an empty answer."""
        return sum(1 for question in self.questions if question.is_unanswered_blocker)

    @property
    def rounds(self) -> int:
        """The highest round any question was raised in."""
        return max(question.round for question in self.questions)


def facts_binding_problem(facts: ReadinessFactsRecord, paths: ReadinessPaths) -> str | None:
    """Why recorded facts are not those of this initiative's PRD and question record, or None."""
    if facts.initiative != paths.initiative:
        return "the recorded readiness facts are for another initiative"
    if facts.prd_path != paths.prd_path or facts.questions_path != paths.questions_path:
        return "the recorded readiness facts name other paths than this initiative's"
    return None
