"""The readiness question record: run-readiness's `records.question` with its options, read as
typed fields; anything missing or malformed is refused, and a blocking question with no answer
is what holds the PRD gate."""

import pytest

from src.engine.gates.readiness_rules import (
    MAX_QUESTIONS,
    read_questions,
    unanswered_blocking_question,
    unpromoted_prd,
)
from src.models.readiness_models import ProductQuestion

pytestmark = [pytest.mark.req("REQ-29"), pytest.mark.req("REQ-30")]

_RECORD = """\
question: Does payments own the timeout, or the caller?
scenario: caller retries after 2s
example: POST /charges times out at 3s
recommendation: B, payments owns the budget because one contract is simpler
options:
  - id: A
    text: caller owns the timeout
    pros: caller can fail fast
    cons: each caller invents a budget
  - id: B
    text: payments owns the timeout
    pros: one contract
    cons: payments must document the SLA
raiser: product-manager
blocks: {blocks}
answer: "{answer}"
round: 1
"""


def _questions(text: str) -> tuple[ProductQuestion, ...]:
    result = read_questions(text)
    assert not isinstance(result, str), result
    return result


def _record(blocks: str = "true", answer: str = "") -> str:
    return _RECORD.format(blocks=blocks, answer=answer)


def test_a_record_is_read_with_its_options_pros_and_cons() -> None:
    (question,) = _questions(_record())
    assert [option.id for option in question.options] == ["A", "B"]
    assert question.options[1].cons == "payments must document the SLA"
    assert question.blocks is True and question.round == 1 and question.answer == ""


def test_records_in_fenced_yaml_blocks_and_in_a_list_are_both_read() -> None:
    fenced = (
        f"# Questions\n\n```yaml\n{_record()}```\n\ntext\n\n```yaml\n{_record('false', 'B')}```\n"
    )
    assert [q.blocks for q in _questions(fenced)] == [True, False]
    listed = "- " + _record().replace("\n", "\n  ").rstrip() + "\n"
    assert len(_questions(listed)) == 1


def test_only_a_blocking_row_with_an_empty_answer_holds_the_gate() -> None:
    held = _questions(_record("true", ""))[0]
    answered = _questions(_record("true", "payments owns it"))[0]
    advisory = _questions(_record("false", ""))[0]
    blank = _questions(_record("true", "   "))[0]
    assert [q.is_unanswered_blocker for q in (held, answered, advisory, blank)] == [
        True,
        False,
        False,
        True,
    ]


@pytest.mark.parametrize(
    ("text", "cause"),
    [
        (_record().replace("options:", "choices:"), "row 1 is malformed"),
        (_record().replace("    cons: payments must document the SLA\n", ""), "options"),
        (_record(blocks="yes"), "blocks"),
        (_record().replace("round: 1", "round: first"), "round"),
        (_record().replace("raiser: product-manager", "raiser: pm\nextra: 1"), "extra"),
        (_record().replace("  - id: B", "  - id: A"), "more than once"),
        ("", "not exactly one YAML document"),
        ("just prose, no record", "not a mapping"),
        (_record() + "question: again\n", "not readable"),
        ("&a " + _record(), "anchor"),
        ("!!str " + _record(), "tag"),
    ],
)
def test_a_missing_or_malformed_record_is_refused_with_its_cause(text: str, cause: str) -> None:
    result = read_questions(text)
    assert isinstance(result, str) and cause in result, result


def test_more_questions_than_the_cap_are_refused() -> None:
    many = "\n".join(f"```yaml\n{_record()}```" for _ in range(MAX_QUESTIONS + 1))
    result = read_questions(many)
    assert isinstance(result, str) and "the cap is 10" in result


def test_the_refusals_use_the_skills_names_and_never_echo_question_text() -> None:
    held = unanswered_blocking_question(2)
    assert held.startswith("unanswered-blocking-question:") and "2 question(s)" in held
    assert unpromoted_prd("docs/prd/X.md", "gone").startswith("unpromoted-prd:")
    outcome = read_questions(_record(blocks="Does payments own the timeout"))
    assert isinstance(outcome, str) and "payments" not in outcome
