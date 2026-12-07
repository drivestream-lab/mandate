"""Reads the readiness question record and says what holds the PRD gate. Pure: no IO.

The rules are the pinned skills' own (prayog-skills v3.0.0-rc.6). Nothing here judges what a
question or an answer says; only typed fields and emptiness are read.
"""

import re
from typing import NamedTuple

from pydantic import ValidationError

from src.engine.gates.plain_yaml import list_of, mapping_of, read_plain_yaml
from src.engine.gates.digest_rules import file_digest
from src.models.readiness_models import (
    OPTION_FIELDS,
    QUESTION_FIELDS,
    ProductQuestion,
    ReadinessFactsRecord,
    ReadinessPaths,
    facts_binding_problem,
)

_SUBJECT = "the question record"
_FENCE = re.compile(r"^```[ \t]*ya?ml[ \t]*\n(.*?)^```[ \t]*$", re.DOTALL | re.MULTILINE)
MAX_BYTES = 32_768
"""The question record is kept whole in the append-only ledger, so a longer file is refused."""
_OUTSIDE_OK = re.compile(r"^\s*(#.*)?$")
_BLOCKS_AS_A_FIELD = re.compile(r"^[\s>*_|-]*blocks[\s*_]*[:|]", re.IGNORECASE)
"""`blocks` written as a field name or a table label, in any shape (`**blocks:**`, `Blocks:`,
`| blocks |`); a question's prose that merely uses the word is not one."""
_QUESTION_BLOCK = re.compile(r"^##[ \t]+(Q\d+)\b.*?$(.*?)(?=^##[ \t]+Q\d+\b|\Z)", re.M | re.S)
"""rc.6 run-readiness's literal shape: one `## Q{n} of {total} — title` block per question, the
same pattern as the pin's own `prayog_manifest.question_blocks`."""
_BLOCK_FIELD = re.compile(r"^-[ \t]*([a-z_-]+):[ \t]*(.*)$", re.M)
_BLOCK_OPTION = re.compile(r"^[ \t]+-[ \t]*([A-E]):[ \t]*(.*)$", re.M)
_PROS_CONS = re.compile(r"^(.*?)\s*\bPros?:\s*(.*?)\s*\bCons?:\s*(.*)$", re.S)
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


def stale_facts(questions_path: str) -> str:
    """The head's question record is not the one the facts were recorded from."""
    return (
        f"stale readiness facts: {questions_path} changed after the facts were recorded; "
        "record them again"
    )


def _problem_names(error: ValidationError) -> str:
    """Field names for a refusal: only the nine question fields and the four option fields. A key
    from the file that is not one of them is counted, never echoed."""
    named: set[str] = set()
    unknown = 0
    for item in error.errors():
        loc = [str(part) for part in item["loc"]]
        if not loc:
            named.add(str(item["msg"]))
        elif loc[0] in QUESTION_FIELDS and len(loc) == 1:
            named.add(loc[0])
        elif loc[0] == "options" and len(loc) >= 3 and loc[2] in OPTION_FIELDS:
            named.add(f"options.{loc[2]}")
        elif loc[0] == "options" and len(loc) <= 2:
            named.add("options")
        else:
            unknown += 1
    parts = sorted(named)
    if unknown:
        parts.append(f"{unknown} unknown key(s)")
    return ", ".join(parts)


def read_questions(text: str) -> tuple[ProductQuestion, ...] | str:
    """The questions of a questions.md, or why it is refused.

    The persisted form is the contract's question record as YAML (records.question; rc.5's
    tests/fixtures/records/question.yaml is a YAML mapping). run-readiness: "Each row uses
    `records.question`. Persist in `questions.md`." and, for the chat form, "Persist the same
    fields in `questions.md`". The file is either one plain YAML document (a record or a list of
    records) or fenced `yaml` blocks (each one record or a list) with nothing else but blank lines
    and markdown headings outside them: anything else, such as a `blocks:` line or a table
    outside a fence, would be ignored, so it is refused. In rc.6's `## Q{n}` form, a line that
    names blocks in any other shape than a block's own `- blocks:` field (`**blocks:**`,
    `Blocks:`, a table row) would be ignored too, so it is refused. A missing field, an unknown key, a
    repeated key, an anchor or tag, a blocks value that is not exactly true or false, an option
    without text, pros or cons, no question, more than the cap of rows, or more than the byte cap
    is refused. Only the skill's field names ever appear in a reason.
    """
    if len(text.encode("utf-8")) > MAX_BYTES:
        return f"{_SUBJECT} is longer than {MAX_BYTES} bytes"
    if _QUESTION_BLOCK.search(text):
        return _read_question_blocks(text)
    blocks = _FENCE.findall(text)
    if blocks:
        outside = _FENCE.sub("", text)
        if any(not _OUTSIDE_OK.match(line) for line in outside.splitlines()):
            return f"{_SUBJECT} has content outside its fenced yaml records"
    else:
        blocks = [text]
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
            return f"{_SUBJECT}: row {index} is malformed in {_problem_names(error)}"
    return tuple(questions)


def _read_question_blocks(text: str) -> tuple[ProductQuestion, ...] | str:
    """rc.6's `## Q{n}` blocks: `- field: value` lines and `  - A: text. Pros: ... Cons: ...`
    options. Only the skill's field names ever appear in a reason."""
    questions: list[ProductQuestion] = []
    for line in text.splitlines():
        field = _BLOCK_FIELD.match(line)
        if _BLOCKS_AS_A_FIELD.match(line) and (field is None or field.group(1).lower() != "blocks"):
            return f"{_SUBJECT} names blocks outside a question's `- blocks:` field"
    found = _QUESTION_BLOCK.findall(text)
    if len(found) > MAX_QUESTIONS:
        return f"{_SUBJECT} holds {len(found)} questions; the cap is {MAX_QUESTIONS}"
    for qid, body in found:
        fields: dict[str, object] = {}
        for match in _BLOCK_FIELD.finditer(body):
            key = match.group(1).lower()
            if key in fields:
                return f"{_SUBJECT}: {qid} repeats a field"
            fields[key] = match.group(2).strip()
        options: list[dict[str, str]] = []
        for match in _BLOCK_OPTION.finditer(body):
            split = _PROS_CONS.match(match.group(2).strip())
            if split is None:
                return f"{_SUBJECT}: {qid} option {match.group(1)} lacks Pros and Cons"
            options.append(
                {
                    "id": match.group(1),
                    "text": split.group(1).rstrip(" ."),
                    "pros": split.group(2).rstrip(" ."),
                    "cons": split.group(3).strip().rstrip("."),
                }
            )
        if fields.get("options") not in ("", None):
            return f"{_SUBJECT}: {qid} options must be listed under `- options:`"
        fields["options"] = options
        fields["qid"] = qid
        fields.setdefault("answer", "")
        unknown = [k for k in fields if k not in (*QUESTION_FIELDS, "qid")]
        if unknown:
            return f"{_SUBJECT}: {qid} has {len(unknown)} unknown field(s)"
        try:
            questions.append(ProductQuestion.model_validate(fields))
        except ValidationError as error:
            return f"{_SUBJECT}: {qid} is malformed in {_problem_names(error)}"
    return tuple(questions)


def answer_question(text: str, qid: str, answer: str) -> str | None:
    """questions.md with `qid`'s empty `- answer:` line filled, or None when that question is not
    there or is already answered. Only the one line changes."""
    for match in _QUESTION_BLOCK.finditer(text):
        if match.group(1) != qid:
            continue
        body_start = match.start(2)
        body = match.group(2)
        line = re.search(r"^-[ \t]*answer:[ \t]*(.*)$", body, re.M)
        if line is None or line.group(1).strip():
            return None
        start, end = body_start + line.start(), body_start + line.end()
        return text[:start] + f"- answer: {answer}" + text[end:]
    return None


def facts_to_record(
    repo: str, head: str, paths: ReadinessPaths, prd_digest: str, questions_text: str
) -> ReadinessFactsRecord | str:
    """The facts to append for this initiative at this head, or why nothing is recorded. The PRD
    and question record paths both come from the one initiative id."""
    questions = read_questions(questions_text)
    if isinstance(questions, str):
        return questions
    return ReadinessFactsRecord(
        repo=repo,
        initiative=paths.initiative,
        head_sha=head,
        prd_path=paths.prd_path,
        prd_digest=prd_digest,
        questions_path=paths.questions_path,
        questions_digest=file_digest(questions_text.encode("utf-8")),
        questions=questions,
    )


class HeadQuestions(NamedTuple):
    """The question record as it is on the head right now: its digest and its text."""

    digest: str
    text: str


def readiness_refusal(
    facts: ReadinessFactsRecord | None,
    paths: ReadinessPaths,
    prd_digest: str,
    on_head: HeadQuestions | None,
) -> str | None:
    """Why the PRD gate cannot pass on readiness, or None.

    `facts` are the latest recorded for this repository, PRD path and PRD digest; `on_head` is the
    question record if it is still on the head, None once the sign has dropped it. sign-gate: "At
    `prd`: refuse `unpromoted-prd` if `docs/prd/{id}.md` is missing. Refuse
    `unanswered-blocking-question` if a question has `blocks: true` and empty `answer`." While
    the record is on the head it must be the one the facts were recorded from; a changed record
    that has such a question is refused with that name, any other change as stale facts. Once
    dropped, the ledger facts stand.
    """
    if facts is None:
        return (
            f"no readiness facts are recorded for {paths.prd_path} at digest {prd_digest}; "
            "they are recorded from the head before the sign drops the readiness papers"
        )
    problem = facts_binding_problem(facts, paths)
    if problem is not None:
        return problem
    if facts.prd_digest != prd_digest:
        return f"no readiness facts are recorded for {paths.prd_path} at digest {prd_digest}"
    if on_head is not None and on_head.digest != facts.questions_digest:
        now = read_questions(on_head.text)
        if not isinstance(now, str):
            held = sum(1 for question in now if question.is_unanswered_blocker)
            if held:
                return unanswered_blocking_question(held)
        return stale_facts(paths.questions_path)
    if facts.unanswered_blocking:
        return unanswered_blocking_question(facts.unanswered_blocking)
    return None
