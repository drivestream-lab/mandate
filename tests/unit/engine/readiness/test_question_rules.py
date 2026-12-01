"""The pure readiness rules: citations, who may answer, blocking, rounds and what holds the stage."""

import pytest

from src.engine.readiness.question_rules import (
    answer_refusal,
    citation_refusal,
    lines_refusal,
    current_round,
    finish_blockers,
    fold_events,
    measures,
    question_format_refusal,
    round_past_limit,
    uncited_claims,
)
from src.models.paperclip_models import QuestionOption
from src.models.readiness_models import (
    QUESTION_RECORD_FIELDS,
    Citation,
    CitationType,
    Difference,
    GroundedClaim,
    OutputType,
    ProductQuestion,
    ReadinessEvent,
    ReadinessEventType,
    ReadinessOutput,
)

PRD = "a" * 40
_OPTIONS = (
    QuestionOption(id="all", label="All followers"),
    QuestionOption(id="active", label="Active"),
)


def _question(question_id: str, round_number: int = 1) -> ProductQuestion:
    return ProductQuestion(
        question_id=question_id,
        question="Who gets notified?",
        scenario="A user posts",
        example="Followers see it",
        recommendation="Active followers",
        raiser="pe",
        blocks=True,
        round=round_number,
    )


def _event(kind: ReadinessEventType, **fields: object) -> ReadinessEvent:
    return ReadinessEvent.model_validate({"type": kind, "prd_version": PRD, **fields})


def _raised(question_id: str, round_number: int = 1) -> ReadinessEvent:
    return _event(
        ReadinessEventType.QUESTION_RAISED,
        question=_question(question_id, round_number),
        options=_OPTIONS,
    )


def _outputs() -> tuple[ReadinessOutput, ...]:
    return tuple(
        ReadinessOutput(type=kind, path=f"docs/{kind.value}.md", digest="b" * 64, prd_version=PRD)
        for kind in OutputType
    )


@pytest.mark.req("REQ-28")
def test_a_claim_without_a_citation_is_refused() -> None:
    cited = GroundedClaim(
        statement="follows exist",
        citations=(
            Citation(
                type=CitationType.CODE,
                repo="svc",
                path="a.py",
                start_line=1,
                end_line=3,
                commit="c" * 40,
            ),
        ),
    )
    assert uncited_claims((cited, GroundedClaim(statement="no event table"))) == ("no event table",)
    with pytest.raises(ValueError):
        Citation(type=CitationType.CODE, repo="svc", path="a.py", commit="c" * 40)


@pytest.mark.req("REQ-29")
def test_only_a_product_manager_answers_and_the_contract_format_must_match() -> None:
    people, agents = frozenset({"pm"}), frozenset({"pm-agent"})
    none = frozenset[str]()
    assert answer_refusal("pm", frozenset({"pe"}), people, agents) is None
    assert answer_refusal("pm-agent", frozenset({"pe"}), people, agents) is None
    assert answer_refusal("someone", none, people, agents) is not None
    assert answer_refusal("tech-lead-agent", none, people, agents) is not None
    assert answer_refusal(None, none, people, agents) is not None
    # The raiser, whoever proposed, and a principal engineer never decide, even when also a PM.
    assert answer_refusal("pm-agent", frozenset({"pm-agent"}), people, agents) is not None
    assert question_format_refusal(QUESTION_RECORD_FIELDS) is None
    assert question_format_refusal(("question",)) is not None


@pytest.mark.req("REQ-30")
def test_a_blocking_question_holds_the_stage_until_answered_and_rounds_past_the_limit_show() -> (
    None
):
    state = fold_events(
        (_event(ReadinessEventType.STARTED), _event(ReadinessEventType.GROUNDED), _raised("q1"))
    )
    assert any("q1 is open" in r for r in finish_blockers(state, PRD))
    unconfirmed = fold_events(
        (
            _raised("q1"),
            _event(ReadinessEventType.BLOCKING_PROPOSED, subject="q1", flag=False),
        )
    )
    assert unconfirmed.questions[0].question.blocks is True
    relaxed = fold_events(
        (_raised("q1"), _event(ReadinessEventType.BLOCKING_CONFIRMED, subject="q1", flag=False))
    )
    assert not any("q1" in r for r in finish_blockers(relaxed, PRD))
    answered = fold_events(
        (_raised("q1"), _event(ReadinessEventType.ANSWERED, subject="q1", detail="Active"))
    )
    assert answered.questions[0].question.answer == "Active"
    assert current_round(answered.questions) == 2
    assert not round_past_limit(3, 3) and round_past_limit(4, 3)


@pytest.mark.req("REQ-31")
@pytest.mark.req("REQ-32")
def test_the_stage_finishes_only_with_confirmed_differences_and_outputs_bound_to_the_prd() -> None:
    diff = Difference(difference_id="d1", intent="all followers", engineering_ready="active only")
    base = (
        _event(ReadinessEventType.STARTED),
        _event(ReadinessEventType.GROUNDED),
        _event(ReadinessEventType.DIFFERENCE_LISTED, difference=diff),
        _event(ReadinessEventType.OUTPUTS_BOUND, outputs=_outputs()),
    )
    assert finish_blockers(fold_events(base), PRD) == ("difference d1 is not confirmed by the PM",)
    confirmed = (*base, _event(ReadinessEventType.DIFFERENCE_CONFIRMED, subject="d1", flag=True))
    assert finish_blockers(fold_events(confirmed), PRD) == ()
    assert len(finish_blockers(fold_events(confirmed), "d" * 40)) == len(OutputType)


@pytest.mark.req("REQ-33")
def test_measures_count_rounds_questions_per_round_and_blocking_questions() -> None:
    state = fold_events(
        (
            _raised("q1"),
            _raised("q2"),
            _event(ReadinessEventType.BLOCKING_CONFIRMED, subject="q2", flag=False),
            _raised("q3", 2),
            _event(ReadinessEventType.ESCALATED, detail="2"),
        )
    )
    result = measures(state)
    assert (result.rounds, result.questions_per_round) == (2, (2, 1))
    assert result.blocking_questions == 2 and result.escalated_rounds == (2,)


@pytest.mark.req("REQ-28")
def test_a_citation_names_a_programme_repo_and_lines_within_the_file() -> None:
    cited = Citation(
        type=CitationType.CODE, repo="svc", path="a.py", start_line=2, end_line=3, commit="c" * 40
    )
    assert citation_refusal(cited, {"svc"}) is None
    assert citation_refusal(cited, {"other"}) is not None
    assert lines_refusal(cited, "one\ntwo\nthree\n") is None
    assert lines_refusal(cited, "one\ntwo\n") is not None


@pytest.mark.req("REQ-30")
def test_a_stage_that_finished_holds_only_while_nothing_new_blocks_it() -> None:
    finished = (
        _event(ReadinessEventType.STARTED),
        _event(ReadinessEventType.GROUNDED),
        _event(ReadinessEventType.OUTPUTS_BOUND, outputs=_outputs()),
        _event(ReadinessEventType.FINISHED),
    )
    assert finish_blockers(fold_events(finished), PRD) == ()
    reopened = fold_events((*finished, _raised("late")))
    assert reopened.finished
    assert any("late is open" in r for r in finish_blockers(reopened, PRD))


@pytest.mark.req("REQ-28")
def test_a_start_line_past_the_end_or_after_the_end_line_is_refused() -> None:
    plain = Citation(
        type=CitationType.SERVICE_CATALOGUE, repo="svc", path="c.md", start_line=5, commit="c" * 40
    )
    assert lines_refusal(plain, "one\ntwo\n") is not None
    assert lines_refusal(plain, "1\n2\n3\n4\n5\n") is None
    reversed_lines = Citation.model_construct(
        type=CitationType.PLATFORM_CONTRACT,
        repo="svc",
        path="c.md",
        start_line=3,
        end_line=2,
        commit="c" * 40,
    )
    assert lines_refusal(reversed_lines, "1\n2\n3\n") is not None
