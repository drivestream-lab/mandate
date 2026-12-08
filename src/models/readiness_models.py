"""The paths of one initiative's readiness papers, derived from the pinned contract.

Mandate does not parse the question record: check.py judges it at the facts head."""

import re

from pydantic import BaseModel, ConfigDict, model_validator

_NON_BLANK = r"\S"
_HEX_SHA256 = r"^[0-9a-f]{64}$"
_SHA = r"^[0-9a-f]{40}$"
_DIGITS = re.compile(r"^[0-9]+$")


_INITIATIVE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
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
    def questions_path(self) -> str:
        return self.questions_template.replace("{id}", self.initiative)
