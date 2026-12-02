"""Reads the readiness question record and says what holds the PRD gate. Pure: no IO.

The rules are the pinned skills' own (prayog-skills v3.0.0-rc.5). Nothing here judges what a
question or an answer says; only typed fields and emptiness are read.
"""

import re

from pydantic import ValidationError

from src.engine.gates.plain_yaml import list_of, mapping_of, read_plain_yaml
from src.models.readiness_models import ProductQuestion

_SUBJECT = "the question record"
_FENCE = re.compile(r"^```[ \t]*ya?ml[ \t]*\n(.*?)^```[ \t]*$", re.DOTALL | re.MULTILINE)
MAX_QUESTIONS = 10
"""run-readiness: "Persist in `questions.md`. Cap **10**." A longer record is refused."""


def unpromoted_prd(prd_path: str, detail: str) -> str:
    """sign-gate: "At `prd`: refuse `unpromoted-prd` if `docs/prd/{id}.md` is missing"."""
    return f"unpromoted-prd: {prd_path} is not a promoted PRD on this head ({detail})"


def unanswered_blocking_question(count: int) -> str:
    """sign-gate: "Refuse `unanswered-blocking-question` if a question has `blocks: true` and
    empty `answer`". The text of the questions is never echoed."""
    return (
        f"unanswered-blocking-question: {count} question(s) with blocks: true have an empty "
        "answer in the recorded readiness facts"
    )


def read_questions(text: str) -> tuple[ProductQuestion, ...] | str:
    """The questions of a questions.md, or why it is refused.

    The file holds the contract's question records as YAML: fenced `yaml` blocks (each one
    record, or a list of records), or, with no fence, the whole text as one such document. A
    missing field, an unknown key, a repeated key, an anchor, a tag, a blocks value that is not
    exactly true or false, an option without text, pros or cons, no question at all, or more than
    the cap is refused.
    """
    blocks = _FENCE.findall(text) or [text]
    records: list[object] = []
    for block in blocks:
        read = read_plain_yaml(block, _SUBJECT, "question records")
        if read.problem is not None:
            return read.problem
        items = list_of(read.document)
        records.extend(items if items is not None else [read.document])
    if not records:
        return f"{_SUBJECT} holds no question"
    if len(records) > MAX_QUESTIONS:
        return f"{_SUBJECT} holds {len(records)} questions; the cap is {MAX_QUESTIONS}"
    questions: list[ProductQuestion] = []
    for index, record in enumerate(records, start=1):
        fields = mapping_of(record)
        if fields is None:
            return f"{_SUBJECT}: row {index} is not a mapping of fields"
        try:
            questions.append(ProductQuestion.model_validate(fields))
        except ValidationError as error:
            problems = sorted(
                {".".join(str(p) for p in e["loc"]) or str(e["msg"]) for e in error.errors()}
            )
            return f"{_SUBJECT}: row {index} is malformed in {', '.join(problems)}"
    return tuple(questions)
